"""
USB Key Login: tool setup.

Run this once (double-click it, or `python setup_tool.py`). It will:
  1. ask for administrator rights if it does not have them,
  2. install the `cryptography` package if it is missing,
  3. copy usbkey.py to C:\\ProgramData\\UsbKeyLogin\\UsbKeyTool,
  4. lock C:\\ProgramData\\UsbKeyLogin so only administrators and SYSTEM can change it,
  5. ask where to put a shortcut, and create one that always runs the tool as administrator.

At the end it asks whether to do the lock-screen part too (automatic: build the DLL with
Visual Studio, copy it to System32, register it, then lock the screen and check that it loaded)
or to show you the manual steps (see the README).
"""
import base64
import ctypes
import glob
import os
import shutil
import subprocess
import sys
import time

BASE = r"C:\ProgramData\UsbKeyLogin"
KEYS = os.path.join(BASE, "keys")
TOOL_DIR = os.path.join(BASE, "UsbKeyTool")
TOOL = os.path.join(TOOL_DIR, "usbkey.py")
SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "usbkey.py")
START_MENU = r"C:\ProgramData\Microsoft\Windows\Start Menu\Programs"
SHORTCUT_NAME = "USB Key Tool.lnk"


def is_admin():
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def relaunch_as_admin():
    """Start this same script again with a UAC prompt. Returns True if Windows accepted it."""
    args = " ".join('"%s"' % a for a in [os.path.abspath(__file__)] + sys.argv[1:])
    rc = ctypes.windll.shell32.ShellExecuteW(None, "runas", sys.executable, args, None, 1)
    return rc > 32


def python_exe():
    """python.exe (with a console), even if this script was started by pythonw.exe."""
    exe = sys.executable
    if os.path.basename(exe).lower() == "pythonw.exe":
        exe = os.path.join(os.path.dirname(exe), "python.exe")
    return exe


def ensure_cryptography():
    try:
        import cryptography  # noqa: F401
        print("  cryptography is installed.")
    except ImportError:
        print("  Installing the 'cryptography' package ...")
        subprocess.check_call([python_exe(), "-m", "pip", "install", "cryptography"])


def install_tool():
    os.makedirs(KEYS, exist_ok=True)
    os.makedirs(TOOL_DIR, exist_ok=True)
    if not os.path.isfile(SRC):
        raise FileNotFoundError("usbkey.py must be in the same folder as this script: " + SRC)
    if os.path.abspath(SRC).lower() != os.path.abspath(TOOL).lower():
        shutil.copyfile(SRC, TOOL)
    print("  Tool installed at " + TOOL)


def lock_down():
    """Only SYSTEM and Administrators may touch the folder (SIDs, so any Windows language works)."""
    # Grant first, then remove inheritance, so there is never a moment with nobody allowed.
    subprocess.run(["icacls", BASE, "/grant:r", "*S-1-5-18:(OI)(CI)F", "*S-1-5-32-544:(OI)(CI)F"],
                   check=True, capture_output=True)
    subprocess.run(["icacls", BASE, "/inheritance:r"], check=True, capture_output=True)
    print("  " + BASE + " is now limited to administrators and SYSTEM.")


def set_run_as_admin_flag(lnk_path):
    """Tick 'Run as administrator' on a .lnk file (the RunAsUser bit of its LinkFlags)."""
    with open(lnk_path, "rb") as f:
        data = bytearray(f.read())
    if data[:4] != b"L\x00\x00\x00":
        raise ValueError("Not a shortcut file: " + lnk_path)
    data[0x15] |= 0x20
    with open(lnk_path, "wb") as f:
        f.write(data)


def powershell_command(script):
    """Encode a PowerShell script so no quoting of paths can go wrong."""
    return base64.b64encode(script.encode("utf-16-le")).decode("ascii")


def make_shortcut(folder):
    lnk = os.path.join(folder, SHORTCUT_NAME)

    def q(s):
        return s.replace("'", "''")

    script = (
        "$s = (New-Object -ComObject WScript.Shell).CreateShortcut('%s');"
        "$s.TargetPath = '%s';"
        "$s.Arguments = '%s';"
        "$s.WorkingDirectory = '%s';"
        "$s.Description = 'Enroll, update and revoke USB login keys';"
        "$s.Save()"
    ) % (q(lnk), q(python_exe()), q('"' + TOOL + '"'), q(TOOL_DIR))
    subprocess.run(["powershell", "-NoProfile", "-EncodedCommand", powershell_command(script)],
                   check=True, capture_output=True)
    set_run_as_admin_flag(lnk)
    return lnk


def ask_destination():
    print()
    print("Where should the shortcut go?")
    print("  - Press Enter for the Start menu (then press the Windows key and type 'USB Key').")
    print("  - Or type a folder path, for example your Desktop folder.")
    while True:
        answer = input("Shortcut folder: ").strip().strip('"')
        folder = answer or START_MENU
        if os.path.isdir(folder):
            return folder
        print("That folder does not exist. Try again.")


def provider_state():
    """(dll_installed, registered) for the credential provider."""
    import winreg
    dll = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32",
                       "SampleV2CredentialProvider.dll")
    key = (r"SOFTWARE\Microsoft\Windows\CurrentVersion\Authentication\Credential Providers"
           r"\{421d22b9-feb5-4987-b8b8-43c689d6f5a0}")
    try:
        winreg.CloseKey(winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key, 0,
                                       winreg.KEY_READ | winreg.KEY_WOW64_64KEY))
        registered = True
    except OSError:
        registered = False
    return os.path.isfile(dll), registered


def print_next_steps():
    """The tool alone does nothing at the lock screen. Say which provider steps are still open."""
    try:
        dll_ok, reg_ok = provider_state()
    except Exception:
        dll_ok = reg_ok = False
    print("\nREMINDER: the lock-screen part is a separate step.")
    if dll_ok and reg_ok:
        print("  The provider DLL is installed and registered. Lock the screen (Win + L) to see")
        print("  the 'USB Key Login' tile, then enroll a drive with the USB Key Tool shortcut.")
        return
    print("  Still to do:")
    n = 1
    if not dll_ok:
        print("  %d. Copy SampleV2CredentialProvider.dll into C:\\Windows\\System32" % n)
        print("     (build it first, see the README).")
        n += 1
    if not reg_ok:
        print("  %d. Double-click src\\register.reg and approve it." % n)
        n += 1
    print("  %d. Lock the screen (Win + L), then enroll a drive with the USB Key Tool shortcut." % n)


DLL_NAME = "SampleV2CredentialProvider.dll"
LOG = os.path.join(BASE, "log.txt")


def system32_dll():
    return os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", DLL_NAME)


def detect_visual_studio():
    """Ask Microsoft's vswhere tool where the newest Visual Studio with MSBuild is installed."""
    vswhere = os.path.join(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
                           "Microsoft Visual Studio", "Installer", "vswhere.exe")
    if not os.path.isfile(vswhere):
        return ""
    try:
        out = subprocess.run(
            [vswhere, "-latest", "-products", "*", "-requires", "Microsoft.Component.MSBuild",
             "-property", "installationPath"],
            capture_output=True, text=True).stdout.strip().splitlines()
        return out[0].strip() if out else ""
    except Exception:
        return ""


def msbuild_in(path):
    """MSBuild.exe inside a Visual Studio folder (or the exe itself if that was typed)."""
    path = path.strip().strip('"')
    if os.path.isfile(path) and os.path.basename(path).lower() == "msbuild.exe":
        return path
    for pattern in (r"MSBuild\*\Bin\amd64\MSBuild.exe", r"MSBuild\*\Bin\MSBuild.exe"):
        hits = sorted(glob.glob(os.path.join(path, pattern)))
        if hits:
            return hits[-1]
    return None


def ask_msbuild():
    print("\nVisual Studio builds the DLL. This means the full Visual Studio, not Visual Studio Code.")
    detected = detect_visual_studio()
    if detected:
        print("  Found: " + detected)
        prompt = "Press Enter to use it, or type another Visual Studio folder: "
    else:
        print("  Could not find it automatically.")
        prompt = ("Type the folder Visual Studio is installed in\n"
                  "(for example C:\\Program Files\\Microsoft Visual Studio\\18\\Community),\n"
                  "or press Enter to give up: ")
    while True:
        answer = input(prompt).strip().strip('"')
        path = answer or detected
        if not path:
            return None
        msbuild = msbuild_in(path)
        if msbuild:
            return msbuild
        print("  No MSBuild.exe found there. Is the 'Desktop development with C++' workload installed?")


def find_solution():
    guess = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                         "..", "src", "SampleV2CredentialProvider.sln"))
    if os.path.isfile(guess):
        return guess
    print("\nI could not find src\\SampleV2CredentialProvider.sln next to the tools folder.")
    while True:
        answer = input("Type the full path to SampleV2CredentialProvider.sln (Enter to give up): ")
        answer = answer.strip().strip('"')
        if not answer:
            return None
        if os.path.isfile(answer):
            return answer
        print("  That file does not exist.")


def build_dll(sln):
    """Returns the path of the built DLL, or None."""
    dll = os.path.join(os.path.dirname(sln), "x64", "Release", DLL_NAME)
    if os.path.isfile(dll):
        if input("\nA built DLL already exists. Build it again? (y/n): ").strip().lower() != "y":
            return dll
    msbuild = ask_msbuild()
    if not msbuild:
        print("No Visual Studio, so no build.")
        return dll if os.path.isfile(dll) else None
    print("\nBuilding (this can take a minute) ...\n")
    rc = subprocess.run([msbuild, sln, "/p:Configuration=Release", "/p:Platform=x64",
                         "/m", "/v:minimal", "/nologo"]).returncode
    if rc != 0 or not os.path.isfile(dll):
        print("\nThe build failed. If the message mentions the platform toolset (v145), open the")
        print("solution in Visual Studio once and accept its offer to retarget, then run this again.")
        return None
    print("\nBuild finished.")
    return dll


def lock_screen_check():
    if input("\nLock the screen now to check that the new login option appears? (y/n): "
             ).strip().lower() != "y":
        print("Lock the screen yourself (Win + L) and look for 'USB Key Login (test)'.")
        return
    size = os.path.getsize(LOG) if os.path.isfile(LOG) else 0
    print("Locking in 3 seconds. Sign back in with your password, then return to this window.")
    time.sleep(3)
    ctypes.windll.user32.LockWorkStation()
    input("Press Enter after you have signed back in: ")
    try:
        with open(LOG, "rb") as f:
            f.seek(size)
            new = f.read().decode("utf-8", "replace")
    except OSError:
        new = ""
    if "GetCredentialCount" in new:
        print("The lock screen loaded the provider: the 'USB Key Login (test)' option is available.")
        print("Next, enroll a drive with the USB Key Tool shortcut.")
    else:
        print("The lock screen did not report in. Restart the computer and lock again.")
        print("If it still does not appear, see 'If sign-in breaks' in the README.")


def auto_install():
    print("\nAutomatic mode will build the DLL, copy it into C:\\Windows\\System32 and register it.")
    print("It runs inside the Windows logon process, so be sure you have a way in without it:")
    print("a restore point (or a virtual machine snapshot) and a second administrator account.")
    if input("Type yes to continue: ").strip().lower() != "yes":
        print("Cancelled.")
        print_next_steps()
        return
    sln = find_solution()
    if not sln:
        print_next_steps()
        return
    dll = build_dll(sln)
    if not dll:
        print_next_steps()
        return
    print("\nCopying the DLL into System32 ...")
    try:
        shutil.copyfile(dll, system32_dll())
    except OSError as e:
        print("Could not copy it (%s)." % e)
        print("An older copy is probably loaded by Windows. Restart the computer, then run")
        print("this setup again and choose automatic mode.")
        return
    reg = os.path.join(os.path.dirname(sln), "register.reg")
    print("Registering it ...")
    if not os.path.isfile(reg) or subprocess.run(["reg", "import", reg, "/reg:64"],
                                                 capture_output=True).returncode != 0:
        print("Registering failed. Double-click src\\register.reg yourself and approve it.")
        return
    dll_ok, reg_ok = provider_state()
    if not (dll_ok and reg_ok):
        print("The DLL or its registration is still missing. Check the steps in the README.")
        return
    print("Installed and registered.")
    lock_screen_check()


def provider_menu():
    try:
        dll_ok, reg_ok = provider_state()
    except Exception:
        dll_ok = reg_ok = False
    if dll_ok and reg_ok:
        print("\nThe lock-screen DLL is already installed and registered.")
        if input("Rebuild it and install the new build (for example after an update)? (y/n): "
                 ).strip().lower() == "y":
            auto_install()
        else:
            print_next_steps()
        return
    print("\nThe lock-screen part (the provider DLL) is still to do.")
    print("  a = automatic: build it, copy it, register it, then check that it loads")
    print("  m = manual: I will show you the steps and you do them yourself")
    if input("Choose a or m: ").strip().lower() == "a":
        auto_install()
    else:
        print_next_steps()


def main():
    print("USB Key Login: tool setup\n")
    if not is_admin():
        print("Administrator rights are needed. Asking Windows for them ...")
        if not relaunch_as_admin():
            print("Windows did not give administrator rights. Nothing was changed.")
            input("Press Enter to close.")
        return

    print("1/4 Checking Python packages")
    ensure_cryptography()
    print("2/4 Installing the tool")
    install_tool()
    print("3/4 Locking the folder")
    lock_down()
    print("4/4 Creating the shortcut")
    lnk = make_shortcut(ask_destination())
    print("\nDone. Shortcut created: " + lnk)
    print("It always runs as administrator.")
    provider_menu()


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print("\nSetup failed: %s" % e)
        print("Nothing here is harmful to repeat; you can run the setup again.")
    if is_admin():
        input("\nPress Enter to close.")
