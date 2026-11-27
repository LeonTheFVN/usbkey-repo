# USB Key Login (hobby project)

A Windows lock-screen sign-in helper: while an enrolled USB drive is attached, the lock screen
fills in your account password from a key stored on that drive, so signing in takes one click
instead of typing.

> **Read this first.**
> This is a hobby project, built by adapting Microsoft's sample credential provider. It has not
> been reviewed or audited by anyone. It runs inside Windows' logon process, so a bug can break
> or lock you out of sign-in. It is **not** a security product. Try it in a virtual machine with
> a throwaway account before you put it on a real machine, and make sure you have another way
> to sign in and a restore point first.

## What it does

- A **credential provider** (a DLL loaded by the Windows lock screen) adds a "USB Key Login" tile.
- `usbkey.py` **enrolls** drives. Each drive gets its own random 256-bit key, saved as
  `unlock.key` in the drive's root folder. Your account password is encrypted with AES-256-GCM
  under that key and stored on the computer as `C:\ProgramData\UsbKeyLogin\keys\<name>.blob`.
- At the lock screen, the DLL scans attached drives for `unlock.key` files and tries each one
  against each stored blob. On a match it fills in the password, makes the tile the default and
  asks Windows to sign in. In my testing Windows still waited for a click on **Sign in**.
- **Revoking** a drive deletes its blob, so its `unlock.key` no longer opens anything. Other
  drives are unaffected.
- The normal **Password** sign-in option always stays available next to the tile.

## Security model and limits

- **Whoever has the computer plus an attached enrolled drive can sign in as you.** Treat the drive
  like a house key and don't leave it attached when you walk away.
- The scan accepts removable **and fixed** drives (never the Windows drive), so a permanently
  attached external disk can act as the switch. That is convenient, and it also means leaving
  that disk attached leaves the computer unlocked.
- Copying `unlock.key` copies the key. No software can prevent copying a file. If a drive is
  lost, revoke it with `usbkey.py`.
- Blobs live on the computer, so lock the folder down to administrators and SYSTEM (the lock
  screen runs as SYSTEM and can still read it). In an administrator Command Prompt:

  ```
  icacls C:\ProgramData\UsbKeyLogin /inheritance:r
  icacls C:\ProgramData\UsbKeyLogin /grant:r "SYSTEM:(OI)(CI)F" "Administrators:(OI)(CI)F"
  ```
- Install `usbkey.py` somewhere only administrators can write (for example under
  `C:\Program Files`) and run it as administrator, since it handles your password.
- The password is decrypted in memory inside the logon process, and wiped afterwards.
- Only passwords for **local sign-in** are handled. Use your account password, not a Windows
  Hello PIN: a PIN can't be submitted this way.

## Requirements

- Windows 11, x64
- Visual Studio with the **Desktop development with C++** workload (the project file is set to
  the v145 toolset, so retarget it if your Visual Studio is different)
- Python 3 and the `cryptography` package (`pip install cryptography`)

## Build

1. Open `src\SampleV2CredentialProvider.sln` in Visual Studio.
2. Choose **Release** and **x64**.
3. **Build > Build Solution**. The result is
   `src\x64\Release\SampleV2CredentialProvider.dll`.

Always build **before** you copy the DLL, and restart before copying a new build over an old one,
because the lock screen keeps the old DLL loaded.

## Install (try it in a VM first)

1. Create a **restore point**, and check that you can sign in with your account password
   (not only a PIN).
2. In an administrator Command Prompt:

   ```
   mkdir C:\ProgramData\UsbKeyLogin\keys
   copy /Y path\to\SampleV2CredentialProvider.dll C:\Windows\System32\
   ```
3. Double-click `src\register.reg` and approve it.
4. Lock the screen. A "USB Key Login (test)" option should appear. With nothing enrolled it
   says `Stick check: NOT FOUND`, which is correct at this stage.
5. Optional: choose which account the tile uses, by putting a name in
   `C:\ProgramData\UsbKeyLogin\account.txt`. The names Windows reports are written to
   `C:\ProgramData\UsbKeyLogin\log.txt`. Without `account.txt`, the first account is used.
6. In an administrator terminal, run `python tools\usbkey.py`, choose **1** (Enroll), and follow
   the prompts.
7. Lock the screen again with the drive attached.

## `usbkey.py` options

1. Enroll a drive (creates its key and stores the encrypted password)
2. Update the stored password for enrolled drives that are attached
3. Revoke a key (deletes its blob and, if the drive is attached, its `unlock.key`)
4. List enrolled keys and test attached drives

## If sign-in breaks

- Use the normal **Password** option, or your account's other sign-in options.
- Boot into safe mode, which usually skips third-party providers, and delete
  `C:\Windows\System32\SampleV2CredentialProvider.dll`.
- Or boot another operating system, delete that DLL from the Windows drive, and restart.
- Or restore the restore point from before the install.
- `src\Unregister.reg` removes the registry entries.

## Known issues

- Windows still asks for a click on **Sign in** even though the code requests auto sign-in.
- The tile is named "USB Key Login (test)".
- Account selection is a substring match against the account name, so a short name can match
  more than one account.
- The log file grows forever and contains account names (never passwords).
- The provider still uses Microsoft's sample GUID, so it will clash with Microsoft's own sample
  if both are registered. Generate your own before using this as the basis for anything.
- The drive key is not tied to a specific drive, so a copy of the file works on any drive.
- Tested only on Windows 11, in a virtual machine and on one laptop.

## Credits and license

Based on the V2 Credential Provider sample from Microsoft's `Windows-classic-samples`
repository. Files derived from it keep Microsoft's copyright notices, and their license applies
to them (see the license in that repository). `UsbKey.h` and `tools/usbkey.py` are original to
this project.

The original parts of this project (`UsbKey.h`, `tools/usbkey.py` and my changes) are released under the MIT License, see `LICENSE`. Files derived from Microsoft's sample remain under Microsoft's MIT license and copyright notices.
