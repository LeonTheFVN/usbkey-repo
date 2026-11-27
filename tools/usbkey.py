import os, re, getpass
import ctypes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

AAD = b"login-v1"
KEYS = r"C:\ProgramData\UsbKeyLogin\keys"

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

def enroll():
    kp = key_path(input("Drive letter of the drive to enroll: "))
    if os.path.exists(kp):
        try:
            with open(kp, "rb") as f:
                existing = f.read()
        except OSError:
            print("Could not read the existing unlock.key.")
            return
        current = find_label(existing)
        if current:
            print("That drive is already enrolled as '%s'. Revoke it first, or use option 2." % current)
            return
        ans = input("That drive has an unlock.key that is not enrolled (revoked or dead). Replace it? (y/n): ")
        if ans.strip().lower() != "y":
            return
    label = re.sub(r"[^A-Za-z0-9-]", "", input("Name for this key (letters, digits, dashes): "))
    if not label or os.path.exists(blob_path(label)):
        print("Name is empty or already used.")
        return
    secret = ask_password()
    if secret is None:
        return
    key = AESGCM.generate_key(bit_length=256)
    try:
        with open(kp, "wb") as f:
            f.write(key)
    except OSError as e:
        print("Could not write the key to that drive (%s). Nothing was enrolled." % e)
        return
    with open(blob_path(label), "wb") as f:
        f.write(encrypt(key, secret))
    print("Enrolled as '%s'." % label)

def update_password():
    found = []
    for letter, k in drive_keys():
        label = find_label(k)
        if label:
            found.append((letter, k, label))
    if not found:
        print("No enrolled drives attached.")
        return
    for letter, _, label in found:
        print("  %s:  %s" % (letter, label))
    c = input("Update all of these (a), or type one drive letter: ").strip()
    if c.lower() == "a":
        chosen = found
    else:
        chosen = [x for x in found if x[0] == c.rstrip(":\\/").upper()]
    if not chosen:
        print("Nothing selected.")
        return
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
    d = input("Drive letter of the key to revoke (Enter to choose from a list): ").strip()
    if d:
        kp = key_path(d)
        try:
            with open(kp, "rb") as f:
                key = f.read()
        except OSError:
            print("No unlock.key on that drive.")
            return
        label = find_label(key)
        if not label:
            print("That drive's key is not enrolled.")
            return
        os.remove(blob_path(label))
        try:
            os.remove(kp)
            print("Revoked '%s' and removed its unlock.key from the drive." % label)
        except OSError:
            print("Revoked '%s', but could not delete its unlock.key." % label)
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

while True:
    print("\n1) Enroll a drive\n2) Update password for an enrolled drive\n3) Revoke a key\n4) List and test\n5) Quit")
    c = input("Choose: ").strip()
    if c == "1": enroll()
    elif c == "2": update_password()
    elif c == "3": revoke()
    elif c == "4": status()
    elif c == "5": break