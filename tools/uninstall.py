"""
USB Key Login: uninstall.

Puts the computer back to the state before the first setup:
  - removes the credential provider's registry entries,
  - deletes the provider DLL from System32 (at the next restart, if Windows has it locked),
  - deletes C:\\ProgramData\\UsbKeyLogin (enrolled keys, log, account.txt, the tool copy),
  - deletes the "USB Key Tool" shortcut from the usual places,
  - optionally deletes unlock.key from attached drives.

Afterwards you sign in with your normal Windows password, as before.
It does not remove Python or the 'cryptography' package, and it leaves this repository alone.
"""
import ctypes
import os
import shutil
import stat
import struct
import sys
import winreg

# Must match the GUID in src\register.reg and src\guid.h. Change it here if you change it there.
PROVIDER_GUID = "{421d22b9-feb5-4987-b8b8-43c689d6f5a0}"
# Registered by the first version, which still used Microsoft's sample GUID. Cleaned up too.
LEGACY_GUIDS = ["{5fd3d285-0dd9-4362-8855-e0abaacd4af6}"]
DLL_NAME = "SampleV2CredentialProvider.dll"

BASE = r"C:\ProgramData\UsbKeyLogin"
SHORTCUT_NAME = "USB Key Tool.lnk"
MOVEFILE_DELAY_UNTIL_REBOOT = 0x4



def is_admin():
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def relaunch_as_admin():
    args = " ".join('"%s"' % a for a in [os.path.abspath(__file__)] + sys.argv[1:])
    rc = ctypes.windll.shell32.ShellExecuteW(None, "runas", sys.executable, args, None, 1)
    return rc > 32


def dll_path():
    return os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", DLL_NAME)


def shortcut_paths():
    paths = [
        os.path.join(r"C:\ProgramData\Microsoft\Windows\Start Menu\Programs", SHORTCUT_NAME),
        os.path.join(r"C:\Users\Public\Desktop", SHORTCUT_NAME),
    ]
    profile = os.environ.get("USERPROFILE")
    if profile:
        paths.append(os.path.join(profile, "Desktop", SHORTCUT_NAME))
    return [p for p in paths if os.path.isfile(p)]


def attached_key_files():
    """unlock.key files on removable/fixed drives, never the Windows drive."""
    found = []
    mask = ctypes.windll.kernel32.GetLogicalDrives()
    sysdrive = os.environ.get("SystemDrive", "C:")[0].upper()
    for i in range(26):
        if not (mask >> i) & 1:
            continue
        letter = chr(65 + i)
        if letter == sysdrive:
            continue
        if ctypes.windll.kernel32.GetDriveTypeW(letter + ":\\") in (2, 3):
            p = letter + ":\\unlock.key"
            if os.path.isfile(p):
                found.append(p)
    return found


def delete_registry_keys():
    """Remove the provider registration (64-bit registry view, children before parents)."""
    access = winreg.KEY_WOW64_64KEY
    for guid in [PROVIDER_GUID] + LEGACY_GUIDS:
        cp_key = (r"SOFTWARE\Microsoft\Windows\CurrentVersion\Authentication"
                  r"\Credential Providers" + "\\" + guid)
        clsid_key = r"SOFTWARE\Classes\CLSID" + "\\" + guid
        for sub in (cp_key, clsid_key + r"\InprocServer32", clsid_key):
            try:
                winreg.DeleteKeyEx(winreg.HKEY_LOCAL_MACHINE, sub, access, 0)
                print("  removed HKLM\\" + sub)
            except FileNotFoundError:
                pass


def delete_dll(path):
    if not os.path.isfile(path):
        print("  (already gone) " + path)
        return False
    try:
        os.remove(path)
        print("  deleted " + path)
        return False
    except OSError:
        # Windows still has it loaded: let Windows delete it during the next restart.
        if ctypes.windll.kernel32.MoveFileExW(path, None, MOVEFILE_DELAY_UNTIL_REBOOT):
            print("  " + path + " is in use. It will be deleted at the next restart.")
            return True
        print("  Could not delete " + path + ". Delete it by hand after a restart.")
        return True


def _clear_readonly(func, path, _exc):
    os.chmod(path, stat.S_IWRITE)
    func(path)


def delete_data_folder():
    if not os.path.isdir(BASE):
        print("  (already gone) " + BASE)
        return
    shutil.rmtree(BASE, onerror=_clear_readonly)
    print("  deleted " + BASE)


def leftovers(pending_dll):
    """Everything this project put on the computer that is still there. Empty = clean.
    A DLL that is scheduled for deletion at the restart is reported separately."""
    left = []
    access = winreg.KEY_READ | winreg.KEY_WOW64_64KEY
    for guid in [PROVIDER_GUID] + LEGACY_GUIDS:
        for sub in (r"SOFTWARE\Microsoft\Windows\CurrentVersion\Authentication\Credential Providers" + "\\" + guid,
                    r"SOFTWARE\Classes\CLSID" + "\\" + guid):
            try:
                winreg.CloseKey(winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, sub, 0, access))
                left.append("registry key HKLM\\" + sub)
            except OSError:
                pass
    if os.path.isfile(dll_path()) and not pending_dll:
        left.append(dll_path())
    if os.path.isdir(BASE):
        left.append(BASE)
    left.extend(shortcut_paths())
    return left


def ask(prompt):
    return input(prompt).strip().lower()


def main():
    print("USB Key Login: uninstall\n")
    if struct.calcsize("P") != 8:
        print("Please run this with 64-bit Python, so the right System32 and registry are used.")
        return
    if not is_admin():
        print("Administrator rights are needed. Asking Windows for them ...")
        if not relaunch_as_admin():
            print("Windows did not give administrator rights. Nothing was changed.")
            input("Press Enter to close.")
        return
    if os.path.abspath(__file__).lower().startswith(BASE.lower()):
        print("Run this from your downloaded copy of the repository, not from inside " + BASE)
        print("(that folder is about to be deleted).")
        return

    dll = dll_path()
    shortcuts = shortcut_paths()
    keyfiles = attached_key_files()

    print("This will:")
    print("  - remove the credential provider registration from the registry")
    print("  - delete " + dll)
    print("  - delete " + BASE + " (enrolled keys, log, account.txt, tool copy)")
    for s in shortcuts:
        print("  - delete the shortcut " + s)
    print()
    print("After this you sign in with your normal Windows password, as before.")
    print("Make sure you know it. Passwords are not recoverable from the keys.")
    if ask("\nType yes to continue: ") != "yes":
        print("Cancelled. Nothing was changed.")
        return

    print("\n1/4 Registry")
    delete_registry_keys()
    print("2/4 Provider DLL")
    pending = delete_dll(dll)
    print("3/4 Data folder")
    delete_data_folder()
    print("4/4 Shortcuts")
    if not shortcuts:
        print("  (none found in the usual places; delete a shortcut you put elsewhere by hand)")
    for s in shortcuts:
        os.remove(s)
        print("  deleted " + s)

    if keyfiles:
        print("\nThese drives still hold an unlock.key. It no longer opens anything now,")
        print("but you can remove it:")
        for k in keyfiles:
            print("  " + k)
        if ask("Delete these unlock.key files? (y/n): ") == "y":
            for k in keyfiles:
                try:
                    os.remove(k)
                    print("  deleted " + k)
                except OSError as e:
                    print("  could not delete %s (%s)" % (k, e))

    repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    print("\nChecking that nothing is left ...")
    left = leftovers(pending)
    if left:
        print("These are still there:")
        for item in left:
            print("  " + item)
        print("\nDo not delete the repository folder yet. Run this uninstall again, or remove those by hand.")
    elif pending:
        print("Everything is gone except the DLL, which Windows deletes during the next restart.")
        print("\nRestart the computer. After that you are free to delete this folder:")
        print("  " + repo)
    else:
        print("Nothing is left: registry, DLL, data folder and shortcuts are all gone.")
        print("\nYou are now free to delete this folder:")
        print("  " + repo)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print("\nUninstall failed: %s" % e)
        print("It is safe to run it again.")
    if is_admin():
        input("\nPress Enter to finish.")
