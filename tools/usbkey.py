import os, re, sys, getpass, subprocess
import ctypes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

AAD = b"login-v1"
KEYS = r"C:\ProgramData\UsbKeyLogin\keys"
ACCOUNT_FILE = r"C:\ProgramData\UsbKeyLogin\account.txt"
SWITCH_FILE = r"C:\ProgramData\UsbKeyLogin\disabled"
HIDE_FILE = r"C:\ProgramData\UsbKeyLogin\hide"

def key_path(letter):
    return letter.strip().rstrip(":\\/").upper() + ":\\unlock.key"

def account_folder(name):
    """Folder name for an account: its user name (without DOMAIN\\), unsafe characters become _.
    The lock screen DLL builds the same name, so keep the two in step."""
    user = name.split("\\")[-1].strip()
    out = re.sub(r"[^A-Za-z0-9._ -]", "_", user)
    return "_" if out in ("", ".", "..") else out

def keys_dir(folder=None):
    if folder is None:
        folder = account_folder(current_account())
    return os.path.join(KEYS, folder)

def blob_path(label, folder=None):
    return os.path.join(keys_dir(folder), label + ".blob")

def encrypt(key, secret):
    nonce = os.urandom(12)
    return nonce + AESGCM(key).encrypt(nonce, secret, AAD)

def try_decrypt(key, blob):
    try:
        return AESGCM(key).decrypt(blob[:12], blob[12:], AAD)
    except Exception:
        return None

def labels(folder=None):
    """Names of the enrolled keys of the account being edited (or of the given folder)."""
    if folder is None and not current_account():
        return []
    d = keys_dir(folder)
    if not os.path.isdir(d):
        return []
    return [f[:-5] for f in sorted(os.listdir(d)) if f.endswith(".blob")]

def all_folders():
    os.makedirs(KEYS, exist_ok=True)
    return [f for f in sorted(os.listdir(KEYS)) if os.path.isdir(os.path.join(KEYS, f))]

def find_label(key):
    """Name of the key of the account being edited that this unlock.key opens, or None."""
    for label in labels():
        with open(blob_path(label), "rb") as f:
            if try_decrypt(key, f.read()) is not None:
                return label
    return None

def find_owner(key):
    """(folder, label) of any account's key that this unlock.key opens, or None."""
    for folder in all_folders():
        for label in labels(folder):
            with open(blob_path(label, folder), "rb") as f:
                if try_decrypt(key, f.read()) is not None:
                    return folder, label
    return None

def drive_note(key):
    lab = find_label(key)
    if lab:
        return "   <- enrolled as '%s'" % lab
    owner = find_owner(key)
    if owner:
        return "   <- enrolled for %s as '%s'" % owner
    return "   <- has an old unlock.key"

def migrate_flat():
    """Version 1 kept every blob directly in keys\\. Move them into the chosen account's folder."""
    if not current_account():
        return
    os.makedirs(KEYS, exist_ok=True)
    flat = [f for f in os.listdir(KEYS) if f.endswith(".blob") and os.path.isfile(os.path.join(KEYS, f))]
    if not flat:
        return
    dest = keys_dir()
    os.makedirs(dest, exist_ok=True)
    for f in flat:
        os.replace(os.path.join(KEYS, f), os.path.join(dest, f))
    print("Moved %d existing key(s) into the folder of %s." % (len(flat), current_account()))

def ask_password():
    p1 = getpass.getpass("Password of %s: " % account_text())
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

def hide_on():
    return os.path.exists(HIDE_FILE)

def hide_menu():
    print("Master hide is " + ("ON" if hide_on() else "OFF") + " (applies to every account).")
    print("ON: the option only shows with an enrolled drive attached and no failed sign-in.")
    print("Insert the drive BEFORE the lock screen appears. Keep it OFF while testing.")
    c = input("Type on or off (Enter to keep): ").strip().lower()
    try:
        if c == "on":
            with open(HIDE_FILE, "w") as f:
                f.write("on\n")
            print("Master hide ON.")
        elif c == "off":
            if hide_on():
                os.remove(HIDE_FILE)
            print("Master hide OFF.")
    except OSError as e:
        print("Could not change it (%s). Run the tool as administrator." % e)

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
    return current_account() or "(no account chosen yet)"

def choose_account():
    names = local_accounts()
    cur = current_account()
    print("Accounts on this computer:")
    for i, n in enumerate(names, 1):
        print("  %d) %s%s" % (i, n, "   <- currently editing" if n.lower() == cur.lower() else ""))
    print("  c) type a name yourself (for example a domain account)")
    print("Currently editing: " + account_text())
    c = input("Choose a number or c (Enter to keep it): ").strip().lower()
    if not c:
        return
    if c == "c":
        name = input("Account name (exactly as on the lock screen): ").strip()
        if not name:
            return
    elif c.isdigit() and 1 <= int(c) <= len(names):
        name = names[int(c) - 1]
    else:
        print("Nothing changed.")
        return
    with open(ACCOUNT_FILE, "w", encoding="utf-8") as f:
        f.write(name + "\n")
    migrate_flat()
    print("Now editing the keys of %s (%d enrolled)." % (name, len(labels())))
    print("Enroll drives with option 1; each account keeps its own password.")

def ensure_account():
    """Every key belongs to one account, so make the user pick it. False = cancelled."""
    if current_account():
        return True
    print("No account has been chosen yet. Choose the account these keys are for.\n")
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
    if len(letters) == 1:
        # Only one choice: no need for the select-and-continue steps.
        l = letters[0]
        note = ""
        if l in keys:
            note = drive_note(keys[l])
        print("\nDrive: %s%s" % (drive_description(l), note))
        if input("Press Enter to %s it, or n to cancel: " % action).strip().lower() in ("n", "no"):
            return []
        return [l]
    while True:
        print("\nAttached drives:")
        for i, l in enumerate(letters, 1):
            note = ""
            if l in keys:
                note = drive_note(keys[l])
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
            owner = find_owner(existing)
            if owner:
                print("%s: already enrolled for %s as '%s'. Skipped (a drive belongs to one account;"
                      " switch to that account with option 5 and revoke it there first)." % ((letter,) + owner))
                continue
            ans = input("%s: has an unlock.key that is not enrolled (revoked or dead). Replace it? (y/n): " % letter)
            if ans.strip().lower() != "y":
                continue
        todo.append(letter)
    if not todo:
        return
    names = []
    for letter in todo:
        base = re.sub(r"[^A-Za-z0-9-]", "", drive_label(letter)) or "Drive" + letter
        label, n = base, 2
        while os.path.exists(blob_path(label)) or label in names:
            label = "%s-%d" % (base, n)
            n += 1
        names.append(label)
    print()
    secret = ask_password()
    if secret is None:
        return
    done = []
    os.makedirs(keys_dir(), exist_ok=True)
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
        print("No attached drive has a key enrolled for %s." % account_text())
        return
    picked = pick_drives("update", only=[x[0] for x in found])
    chosen = [x for x in found if x[0] in picked]
    if not chosen:
        print("Nothing selected.")
        return
    print()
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
    if not ensure_account():
        return
    ls = labels()
    if not ls:
        print("Nothing enrolled for %s." % account_text())
        return
    picked = []
    attached = drives()
    one = None
    if len(attached) == 1:
        try:
            with open(key_path(attached[0]), "rb") as f:
                one = find_label(f.read())
        except OSError:
            one = None
    if one:
        # One attached drive that is enrolled: a single question is enough.
        print("\nDrive: %s   <- enrolled as '%s'" % (drive_description(attached[0]), one))
        a = input("Revoke it? (Enter = yes, n = cancel, o = pick another enrolled key by name): ").strip().lower()
        if a in ("n", "no"):
            print("Nothing was changed.")
            return
        if a != "o":
            os.remove(blob_path(one))
            try:
                os.remove(key_path(attached[0]))
                print("Revoked '%s' and removed its unlock.key from %s." % (one, attached[0]))
            except OSError:
                print("Revoked '%s', but could not delete its unlock.key on %s." % (one, attached[0]))
            return
    else:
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
                print("%s: that drive's key is not enrolled for %s. Skipped." % (letter, account_text()))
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
    # which attached drive opens which key
    attached, dead = {}, []
    for letter, k in drive_keys():
        owner = find_owner(k)
        if owner:
            attached[owner] = letter
        else:
            dead.append(letter)
    cur = account_folder(current_account()).lower() if current_account() else None
    shown = False
    for f in all_folders():
        ls = labels(f)
        if not ls:
            continue
        shown = True
        print("\n%s%s\n" % (f, "   <- currently editing" if f.lower() == cur else ""))
        for label in ls:
            where = attached.get((f, label))
            print("* %s  (%s)" % (label, "attached as %s:" % where if where else "not attached"))
    if not shown:
        print("\nNo keys enrolled yet.")
    for letter in dead:
        print("\n%s:  has an unlock.key that is NOT enrolled (revoked or dead key)" % letter)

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

try:
    migrate_flat()
except OSError as e:
    print("Could not move the old keys (%s). Run the tool as administrator." % e)

while True:
    print("\nCurrently editing: %s's keys" % (current_account() or "(no account chosen yet)"))
    print("1) Enroll a drive\n2) Update password for an enrolled drive\n3) Revoke a key\n4) List and test\n5) Switch the account you are editing")
    print("6) Master toggle, decides whether the key login option appears or not (currently %s)" % ("OFF" if is_off() else "ON"))
    print("7) Master hide, only show the option when a key is attached (currently %s)" % ("ON" if hide_on() else "OFF"))
    print("8) Quit")
    c = input("Choose: ").strip()
    if c == "1": enroll()
    elif c == "2": update_password()
    elif c == "3": revoke()
    elif c == "4": status()
    elif c == "5": choose_account()
    elif c == "6": switch_menu()
    elif c == "7": hide_menu()
    elif c == "8": break