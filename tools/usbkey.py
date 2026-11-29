import os, re, sys, getpass, subprocess
import ctypes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

AAD = b"login-v1"
KEYS = r"C:\ProgramData\UsbKeyLogin\keys"
ACCOUNT_FILE = r"C:\ProgramData\UsbKeyLogin\account.txt"
SWITCH_FILE = r"C:\ProgramData\UsbKeyLogin\disabled"

def key_path(letter):
    return letter.strip().rstrip(":\\/").upper() + ":\\unlock.key"

def blob_path(label):
    return os.path.join(KEYS, label + ".blob")

def encrypt(key, secret):
    nonce = os.urandom(12)
    return nonce + AESGCM(key).encrypt(nonce, secret, AAD)

def try_decrypt(key, blob):
    try:
        return AESGCM(key).decrypt(blob[:12], blob[12:], AAD)
    except Exception:
        return None

def labels():
    os.makedirs(KEYS, exist_ok=True)
    return [f[:-5] for f in sorted(os.listdir(KEYS)) if f.endswith(".blob")]

def find_label(key):
    for label in labels():
        with open(blob_path(label), "rb") as f:
            if try_decrypt(key, f.read()) is not None:
                return label
    return None

def ask_password():
    p1 = getpass.getpass("Account password: ")
    p2 = getpass.getpass("Again: ")
    if not p1 or p1 != p2:
        print("Passwords did not match.")
        return None
    return p1.encode()

def is_off():
    return os.path.exists(SWITCH_FILE)

def set_switch(turn_off):
    """Master switch for every account. Off = no USB option on the lock screen."""
    try:
        if turn_off:
            with open(SWITCH_FILE, "w") as f:
                f.write("off\n")
        elif is_off():
            os.remove(SWITCH_FILE)
    except OSError as e:
        print("Could not change the switch (%s). Run the tool as administrator." % e)
        return False
    return True

def switch_menu():
    print("Key login option is " + ("OFF" if is_off() else "ON") + ".")
    c = input("Type on or off (Enter to keep): ").strip().lower()
    if c == "off":
        if set_switch(True):
            print("Switched OFF.")
    elif c == "on":
        if set_switch(False):
            print("Switched ON.")

def local_accounts():
    """Names of the enabled local accounts on this computer."""
    try:
        out = subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             "Get-LocalUser | Where-Object Enabled | Select-Object -ExpandProperty Name"],
            capture_output=True, text=True, timeout=60).stdout
        return [l.strip() for l in out.splitlines() if l.strip()]
    except Exception:
        return []

def current_account():
    try:
        with open(ACCOUNT_FILE, "r", encoding="utf-8-sig") as f:
            return f.readline().strip()
    except OSError:
        return ""

def account_text():
    return current_account() or "not chosen yet (the first account on the lock screen is used)"

def choose_account():
    names = local_accounts()
    cur = current_account()
    print("Accounts on this computer:")
    for i, n in enumerate(names, 1):
        print("  %d) %s%s" % (i, n, "   <- current" if n.lower() == cur.lower() else ""))
    print("  c) type a name yourself (for example a domain account)")
    print("  0) no choice: use the first account on the lock screen")
    print("Currently: " + account_text())
    c = input("Choose a number, c, 0, or Enter to keep it: ").strip().lower()
    if not c:
        return
    if c == "0":
        name = ""
    elif c == "c":
        name = input("Account name (exactly as on the lock screen): ").strip()
        if not name:
            return
    elif c.isdigit() and 1 <= int(c) <= len(names):
        name = names[int(c) - 1]
    else:
        print("Nothing changed.")
        return
    if name:
        with open(ACCOUNT_FILE, "w", encoding="utf-8") as f:
            f.write(name + "\n")
        print("The lock screen tile will now sign in to: " + name)
        print("Stored passwords must be for this account. Use option 2 if they are not.")
    else:
        try:
            os.remove(ACCOUNT_FILE)
        except OSError:
            pass
        print("The lock screen tile will use the first account.")

def ensure_account():
    """The stored password belongs to one account, so make the user pick it. False = cancelled."""
    if current_account():
        return True
    print("No account has been chosen for the lock screen yet. Choose one now.\n")
    choose_account()
    if current_account():
        return True
    print("No account chosen. Nothing was changed.")
    return False

def drive_description(letter):
    """'E:  SanDisk (removable, 14.5 GB)' for the drive list."""
    root = letter + ":\\"
    label = ctypes.create_unicode_buffer(261)
    ok = ctypes.windll.kernel32.GetVolumeInformationW(root, label, 261, None, None, None, None, 0)
    name = label.value if ok and label.value else "no label"
    total, free, avail = ctypes.c_ulonglong(0), ctypes.c_ulonglong(0), ctypes.c_ulonglong(0)
    size = ""
    if ctypes.windll.kernel32.GetDiskFreeSpaceExW(root, ctypes.byref(avail), ctypes.byref(total),
                                                  ctypes.byref(free)):
        size = ", %.1f GB" % (total.value / 1e9)
    kind = "removable" if ctypes.windll.kernel32.GetDriveTypeW(root) == 2 else "fixed"
    return "%s:  %s (%s%s)" % (letter, name, kind, size)

def drive_label(letter):
    """The volume name of a drive, or ''."""
    label = ctypes.create_unicode_buffer(261)
    ok = ctypes.windll.kernel32.GetVolumeInformationW(letter + ":\\", label, 261, None, None, None, None, 0)
    return label.value if ok else ""

def pick_drives(action, blank="cancel", only=None):
    """Show the attached drives; the user selects one or more. Returns a list of letters ([] = cancelled).
    only = restrict the list to these letters."""
    letters = [l for l in drives() if only is None or l in only]
    if not letters:
        print("No removable or external drives are attached. Plug one in and try again.")
        return []
    keys = dict(drive_keys())
    chosen = []
    while True:
        print("\nAttached drives:")
        for i, l in enumerate(letters, 1):
            note = ""
            if l in keys:
                lab = find_label(keys[l])
                note = ("   <- enrolled as '%s'" % lab) if lab else "   <- has an old unlock.key"
            print("  %s %d) %s%s" % ("*" if l in chosen else " ", i, drive_description(l), note))
        c = input("Number or letter selects/unselects a drive (* = selected), a = all, "
                  "c = continue, Enter = %s: " % blank).strip()
        if not c:
            return []
        if c.lower() == "a" and "A" not in letters:
            chosen = list(letters)
            continue
        if c.lower() in ("c", "done") and "C" not in letters:
            if chosen:
                return chosen
            print("Nothing selected yet.")
            continue
        letter = None
        if c.isdigit() and 1 <= int(c) <= len(letters):
            letter = letters[int(c) - 1]
        else:
            cand = c.rstrip(":\\/").upper()
            if len(cand) == 1 and cand in letters:
                letter = cand
        if letter is None:
            print("That is not one of the attached drives.")
            continue
        if letter in chosen:
            chosen.remove(letter)
        else:
            chosen.append(letter)

def enroll():
    if not ensure_account():
        return
    picked = pick_drives("enroll")
    if not picked:
        return
    todo = []
    for letter in picked:
        kp = key_path(letter)
        if os.path.exists(kp):
            try:
                with open(kp, "rb") as f:
                    existing = f.read()
            except OSError:
                print("%s: could not read the existing unlock.key. Skipped." % letter)
                continue
            current = find_label(existing)
            if current:
                print("%s: already enrolled as '%s'. Skipped (revoke it first, or use option 2)." % (letter, current))
                continue
            ans = input("%s: has an unlock.key that is not enrolled (revoked or dead). Replace it? (y/n): " % letter)
            if ans.strip().lower() != "y":
                continue
        todo.append(letter)
    if not todo:
        return
    names = []
    for letter in todo:
        suggestion = re.sub(r"[^A-Za-z0-9-]", "", drive_label(letter))
        while True:
            hint = "Enter for '%s'; " % suggestion if suggestion else ""
            raw = input("Name for the key on %s (%sletters, digits, dashes): " % (letter, hint)).strip()
            label = re.sub(r"[^A-Za-z0-9-]", "", raw or suggestion)
            if not label:
                print("Name is empty.")
            elif os.path.exists(blob_path(label)) or label in names:
                print("Name already used.")
            else:
                names.append(label)
                break
    print("\nThis password will be used to sign in to the account: " + account_text())
    if input("Right account? (y = continue, n = cancel, then use option 5): ").strip().lower() != "y":
        return
    secret = ask_password()
    if secret is None:
        return
    done = []
    for letter, label in zip(todo, names):
        key = AESGCM.generate_key(bit_length=256)
        try:
            with open(key_path(letter), "wb") as f:
                f.write(key)
        except OSError as e:
            print("%s: could not write the key to that drive (%s). Not enrolled." % (letter, e))
            continue
        with open(blob_path(label), "wb") as f:
            f.write(encrypt(key, secret))
        done.append("%s as '%s'" % (letter, label))
    print("Enrolled: " + (", ".join(done) or "none"))

def update_password():
    if not ensure_account():
        return
    found = []
    for letter, k in drive_keys():
        label = find_label(k)
        if label:
            found.append((letter, k, label))
    if not found:
        print("No enrolled drives attached.")
        return
    picked = pick_drives("update", only=[x[0] for x in found])
    chosen = [x for x in found if x[0] in picked]
    if not chosen:
        print("Nothing selected.")
        return
    print("\nThis password will be used to sign in to: " + account_text())
    secret = ask_password()
    if secret is None:
        return
    done = []
    for letter, key, label in chosen:
        with open(blob_path(label), "rb") as f:
            if try_decrypt(key, f.read()) == secret:
                print("  '%s' already has this password." % label)
                continue
        tmp = blob_path(label) + ".tmp"
        with open(tmp, "wb") as f:
            f.write(encrypt(key, secret))
        os.replace(tmp, blob_path(label))   # never leaves a half-written blob
        done.append(label)
    print("Updated:", ", ".join(done) or "none")
    left = [l for l in labels() if l not in [x[2] for x in chosen]]
    if left:
        print("Not updated (not attached or not chosen):", ", ".join(left))

def revoke():
    ls = labels()
    if not ls:
        print("Nothing enrolled.")
        return
    picked = pick_drives("revoke", "choose from the enrolled keys instead")
    if picked:
        plan = []
        for letter in picked:
            kp = key_path(letter)
            try:
                with open(kp, "rb") as f:
                    key = f.read()
            except OSError:
                print("%s: no unlock.key on that drive. Skipped." % letter)
                continue
            label = find_label(key)
            if not label:
                print("%s: that drive's key is not enrolled. Skipped." % letter)
                continue
            plan.append((letter, label, kp))
        if not plan:
            return
        print("\nThese keys will be revoked:")
        for letter, label, _ in plan:
            print("  %s  '%s'" % (letter, label))
        if input("Revoke them? (y/n): ").strip().lower() != "y":
            print("Nothing was changed.")
            return
        for letter, label, kp in plan:
            os.remove(blob_path(label))
            try:
                os.remove(kp)
                print("Revoked '%s' and removed its unlock.key from %s." % (label, letter))
            except OSError:
                print("Revoked '%s', but could not delete its unlock.key on %s." % (label, letter))
        return
    for i, l in enumerate(ls, 1):
        print(" ", i, l)
    c = input("Number to revoke (Enter to cancel): ").strip()
    if c.isdigit() and 1 <= int(c) <= len(ls):
        os.remove(blob_path(ls[int(c) - 1]))
        print("Revoked. That key no longer works. Option 1 can replace its unlock.key.")

def drives():
    """Letters of removable/fixed drives, never the Windows drive."""
    out = []
    mask = ctypes.windll.kernel32.GetLogicalDrives()
    sysdrive = os.environ.get("SystemDrive", "C:")[0].upper()
    for i in range(26):
        if not (mask >> i) & 1:
            continue
        letter = chr(65 + i)
        if letter == sysdrive:
            continue
        if ctypes.windll.kernel32.GetDriveTypeW(letter + ":\\") in (2, 3):  # removable, fixed
            out.append(letter)
    return out

def drive_keys():
    """(letter, key) for every attached drive that has an unlock.key."""
    found = []
    for letter in drives():
        try:
            with open(letter + ":\\unlock.key", "rb") as f:
                k = f.read()
        except OSError:
            continue
        if len(k) == 32:
            found.append((letter, k))
    return found

def status():
    print("Lock-screen option:", "OFF" if is_off() else "ON")
    print("Lock screen account:", account_text())
    print("Enrolled keys:", ", ".join(labels()) or "none")
    found = drive_keys()
    if not found:
        print("No unlock.key files found on attached drives.")
    attached = set()
    for letter, k in found:
        label = find_label(k)
        if label:
            attached.add(label)
            print("  %s:  valid, enrolled as '%s'" % (letter, label))
        else:
            print("  %s:  NOT enrolled (revoked or dead key)" % letter)
    missing = [l for l in labels() if l not in attached]
    if missing:
        print("Enrolled but not attached now:", ", ".join(missing))

# Command line: usbkey.py on | off | toggle   (run as administrator)
if len(sys.argv) > 1:
    arg = sys.argv[1].lower().lstrip("-/")
    if arg in ("on", "off", "toggle"):
        turn_off = (not is_off()) if arg == "toggle" else (arg == "off")
        if set_switch(turn_off):
            print("Lock-screen option is now " + ("OFF" if turn_off else "ON") + ".")
    else:
        print("Usage: usbkey.py [on | off | toggle]")
    sys.exit(0)

while True:
    print("\n1) Enroll a drive\n2) Update password for an enrolled drive\n3) Revoke a key\n4) List and test\n5) Choose the account for the lock screen\n6) Master toggle, decides whether the key login option appears or not\n7) Quit")
    c = input("Choose: ").strip()
    if c == "1": enroll()
    elif c == "2": update_password()
    elif c == "3": revoke()
    elif c == "4": status()
    elif c == "5": choose_account()
    elif c == "6": switch_menu()
    elif c == "7": break