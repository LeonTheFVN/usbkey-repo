# USB Key Login (hobby project)

A Windows lock-screen sign-in helper: while an enrolled USB drive is attached, the lock screen
fills in your account password from a key stored on that drive, so signing in takes one click
instead of typing.

> **Read this first.**
> This is a hobby project, built by adapting Microsoft's sample credential provider. It has not
> been reviewed or audited by anyone. It runs inside Windows' logon process, so a bug can break
> or lock you out of sign-in. It is **not** a security product. Try it in a virtual machine with
> a throwaway account before you put it on a real machine.
>
> **Official repository:** <https://github.com/LeonTheFVN/usbkey-repo>. This project installs code
> into the Windows logon process, so only use a copy you got from there. The setup tool checks the
> files for you (see "Verifying the files").

> **Before you install**
> - Keep a way in that doesn't depend on this project: a **second administrator account** with a
>   password you know, and a restore point (or a virtual machine snapshot).
> - Run every command that touches `C:\ProgramData` or `C:\Windows\System32` from an
>   **administrator** Command Prompt. If you create `C:\ProgramData\UsbKeyLogin` from a normal
>   prompt, its permissions will be too loose. The setup tool below does this for you.
> - **If you change your Windows password, run the USB Key Tool's option 2 straight away.**
>   Otherwise the tile keeps submitting the old password, and repeated wrong attempts can trigger
>   your account's lockout policy.
> - The drive scan runs while the lock screen loads. A sleeping or failing drive can make the
>   lock screen slow to appear.
> - There is no prebuilt DLL on purpose: this code runs inside the Windows logon process, so
>   build it yourself from source.

## What it does

- A **credential provider** (a DLL loaded by the Windows lock screen) adds a "USB Key Login" tile.
- The **USB Key Tool** (`tools/usbkey.py`) enrolls drives. Each drive gets its own random 256-bit
  key, saved as `unlock.key` in the drive's root folder. Your account password is encrypted with
  AES-256-GCM under that key and stored on the computer as
  `C:\ProgramData\UsbKeyLogin\keys\<account>\<name>.blob`. Every account has its own folder
  of keys and its own password.
- At the lock screen, the DLL scans attached drives for `unlock.key` files and tries each one
  against the stored blobs. On a match it fills in that account's password, makes the tile the
  default and asks Windows to sign in. In my testing Windows still waited for a click on **Sign in**.
- **Several drives** can be enrolled at once from a drive list, each with its own key. Any one of
  them opens the tile.
- **Revoking** a drive deletes its blob, so its `unlock.key` no longer opens anything. Other
  drives are unaffected.
- **Several accounts** can each have their own drives and password. The tool edits one account at
  a time ("Currently editing" at the top of the menu; option 5 switches). A drive belongs to one
  account. The tile signs in to the account whose drive is attached.
- A **master toggle** can switch the feature off, and **master hide** can keep the tile out of
  sight, for every account at once, without removing anything.
- The normal **Password** sign-in option always stays available next to the tile.
- Everything stays on your computer. See [Privacy](#privacy-nothing-leaves-your-computer).

## What's in the repository

| Path | What it is |
| --- | --- |
| `src\` | The Visual Studio project for the credential provider DLL |
| `tools\setup_tool.py` | One-run setup: installs the tool, locks its folder, makes the shortcut, and can build, install and update the DLL for you |
| `tools\usbkey.py` | The USB Key Tool (menu for enrolling, updating and revoking drives) |
| `tools\uninstall.py` | Puts the computer back to the state before the first setup |
| `tools\update_hashes.py` | For maintainers: refreshes the checksum list inside `setup_tool.py` after a change |

## Quick start (recommended)

1. **Install Python 3** from <https://www.python.org/downloads/>. In the installer, tick
   **"Add python.exe to PATH"** before you click Install.
2. **Install Visual Studio Community** (free) from <https://visualstudio.microsoft.com/>. This is
   the full Visual Studio, not Visual Studio Code. In its installer, tick the workload
   **Desktop development with C++**.
3. **Get the code.** Click the green **Code** button on this page, then **Download ZIP**.
   Right-click the ZIP, choose **Extract All**, and extract it to a new folder such as
   `C:\usbkey`.
4. **Run the setup.** Double-click `tools\setup_tool.py` (or run `python tools\setup_tool.py`
   in a Command Prompt). It first checks the repository's files against built-in SHA-256
   checksums, **before** it asks for administrator rights, and prints
   `Sha256 codes match. You may proceed without worry.` (if they do not match, it warns you
   and tells you to get the official copy). Then click Yes on the administrator prompt. It will:
   - install the `cryptography` Python package if it is missing,
   - copy the tool to `C:\ProgramData\UsbKeyLogin\UsbKeyTool` and limit that folder to
     administrators and SYSTEM,
   - ask where to put a shortcut. Press **Enter** for the Start menu, or type a folder path
     such as your Desktop folder.
5. **Choose how to install the lock-screen part.**
   - **a (automatic):** after you type `yes`, it finds Visual Studio (or asks you to point to
     it), builds the DLL, copies it into `C:\Windows\System32`, registers it, and offers to lock
     the screen so it can confirm that the new login option loaded.
   - **m (manual):** it prints the steps that are still missing; see "Manual setup" below.
6. **Enroll a drive.** Press the Windows key, type `USB Key`, open **USB Key Tool**, choose
   **1** and follow the prompts. The first time, it asks which account the keys are for, and the
   password you enter must be that account's.
7. Lock the screen (Win + L) with the drive attached. The tile says `Stick check: OK` and fills
   in your password. Click **Sign in**.

**Updating.** After downloading a newer version, run `tools\setup_tool.py` again. Since the DLL
is already installed, it asks whether to rebuild and install the new build. Answer `y`. If it says
the old DLL is still in use, restart the computer and run it once more.

## Verifying the files

When you run `tools\setup_tool.py`, it first compares every source file, `usbkey.py` and
`uninstall.py` with SHA-256 checksums built into the tool. This happens **before** the
administrator prompt, so a modified copy is flagged while it still has no special rights. A clean copy prints:

```
Sha256 codes match. You may proceed without worry.
```

A modified or incomplete copy prints `Sha256 codes DO NOT MATCH`, lists the files that differ,
strongly recommends getting the official repo instead, and only continues if you type a
confirmation phrase. Line endings are ignored, so a Git checkout on Windows still matches.

You can also check by hand. The SHA-256 hashes of the files that need administrator rights, as
they are in the **Download ZIP** archive, are below. In PowerShell, from the folder you
extracted the ZIP into:

```
Get-FileHash tools\setup_tool.py, tools\uninstall.py, tools\usbkey.py, src\register.reg, src\Unregister.reg -Algorithm SHA256
```

| File | SHA-256 |
| --- | --- |
| `tools/setup_tool.py` | `794cccdffc04402108d7fb479b53a794e31a5a944032335ab9248b3143cee4b8` |
| `tools/uninstall.py` | `721c2b033bd04db84e2d9fe7d48c97013f961949a6116aecd7c75d864532e926` |
| `tools/usbkey.py` | `36eadd5538c6b2f7039493d38ae0ee34982a3c0e09604b1b7c6be43ca70effe2` |
| `src/register.reg` | `4e0a52e607535adf2dcb21b803f1becc95bf50e66b3d08cad5933790b0608938` |
| `src/Unregister.reg` | `99e574623b840689726e885b15114f76b7652d7f9d85346cc6e191968704a4b5` |

What this does and does not tell you:

- It shows that your copy is complete and unchanged: not corrupted, not repackaged, not edited
  by someone else, as long as you got it from the official repository.
- It is **not** protection against a modified fork. Whoever changes the code can change the
  check and the hashes as well, and the license allows forks. The check helps you notice
  accidental or unannounced changes. The safeguard against malicious copies is where you
  download from: <https://github.com/LeonTheFVN/usbkey-repo>.
- If you want to be sure, read the scripts. They are short.
- The DLL is not listed: a build is not byte-for-byte reproducible. You build it yourself from the
  source that was just checked.
- These values are refreshed whenever one of those files changes. If a hash does not match, check
  that your copy is the latest download first.

## The USB Key Tool

The tool handles your password, so it is **administrator protected**:

- Its files live in `C:\ProgramData\UsbKeyLogin`, which only administrators and SYSTEM can
  change or read.
- The shortcut the setup creates is set to **Run as administrator**. Searching for "USB Key" in
  Windows and opening it starts the tool as administrator straight away.
- If you instead open `usbkey.py` directly from a folder, the menu appears, but without
  administrator rights it cannot reach the protected folder. Choosing any option makes it fail
  and close again. Use the shortcut, or start it from an administrator Command Prompt.

Options:

1. Enroll one or more drives (creates a key for each and stores the encrypted password)
2. Update the stored password on enrolled drives that are attached
3. Revoke drives (deletes the blob and, if the drive is attached, its `unlock.key`)
4. List every account with its enrolled keys, which of them are attached, and the toggle states
5. Switch the account you are editing (pick from the accounts on the computer; each has its own keys and password)
6. Master toggle, decides whether the key login option appears or not (shows its current state)
7. Master hide, only show the option when a key is attached (shows its current state)
8. Quit

**Choosing drives.** Enrolling, updating and revoking show a list of the attached drives with their
letter, label, type and size. Sizes use the manufacturer's units (a "2 TB" drive shows about
2000 GB; Windows Explorer counts in binary and shows about 1.8 TB for the same drive). Type a number or
a drive letter to select or unselect a drive (selected ones get a `*`), `a` selects all (update
only lists enrolled drives), `c` continues with the selection, and Enter cancels.

### The master toggle

Option 6 switches the key login option on or off for **every** account. When it is off, the lock
screen shows no USB option at all, no drive is read and nothing is decrypted. Your drives and
keys stay exactly as they are, and turning it on again brings everything back. It takes effect
the next time the lock screen appears. Only administrators can change it.

From an administrator Command Prompt you can also run `python usbkey.py on`, `off` or `toggle`.

### Master hide

Option 7 is a different thing from the master toggle. The master toggle switches the whole feature
off. Master hide leaves it on but keeps it out of sight: the USB option is only shown while an
enrolled drive is attached **and** the last sign-in with it did not fail. With no drive, or after a
rejected sign-in (for example an out-of-date password), the lock screen shows only your normal
password or PIN option. That is the cleaner failsafe, and nobody walking past sees that a USB
sign-in exists.

- Leave master hide **off** while testing, so you can see the option appear. Turn it on when you are
  happy with it.
- Insert the drive **before** the lock screen appears. With master hide on, plugging it in later does
  not bring the option back until the lock screen is shown again (Win + L).
- Unplugging the drive clears a failure, so the next time you insert it, it gets a fresh try.
- Master hide is a convenience, not a lock: anyone with administrator rights can switch it off.

## Manual setup

Use this if you chose **m**, or if you prefer to see every step.

**Build**

1. Open `src\SampleV2CredentialProvider.sln` in Visual Studio. If it offers to retarget the
   project, accept: the project file asks for the newest toolset (v145).
2. Set the toolbar dropdowns to **Release** and **x64**.
3. **Build > Build Solution**. The result is `src\x64\Release\SampleV2CredentialProvider.dll`.

**Install** (in an **administrator** Command Prompt: Start, type `cmd`, right-click, Run as
administrator)

```
mkdir C:\ProgramData\UsbKeyLogin\keys
copy /Y "C:\usbkey\src\x64\Release\SampleV2CredentialProvider.dll" C:\Windows\System32\
```

Use your own path to the DLL. The second line should say `1 file(s) copied`; "Access is denied"
means the window is not running as administrator. Then double-click `src\register.reg` and approve
it, and lock the screen (Win + L). A **USB Key Login (test)** option should appear. With nothing
enrolled it says `Stick check: NOT FOUND`, which is correct at this stage.

If you set things up by hand, also lock the data folder down yourself (the setup tool does this
for you):

```
icacls C:\ProgramData\UsbKeyLogin /grant:r "*S-1-5-18:(OI)(CI)F" "*S-1-5-32-544:(OI)(CI)F"
icacls C:\ProgramData\UsbKeyLogin /inheritance:r
```

**Choosing the account.** Use the tool's option 5. It saves the account you are editing to
`C:\ProgramData\UsbKeyLogin\account.txt` (one line, ignoring case), and its keys live in
`C:\ProgramData\UsbKeyLogin\keys\<username>\`. At the lock screen that account is also the
preferred tile when no enrolled drive is attached. If a name matches no account on the computer,
no tile is shown for it and the normal sign-in works.

## Uninstall

Run `tools\uninstall.py` from your copy of the repository (double-click it, or
`python tools\uninstall.py`) and click Yes on the administrator prompt. It lists what it will
remove and waits for you to type `yes`. It then:

- removes the provider's registry entries,
- deletes the DLL from System32 (at the next restart, if Windows still has it loaded),
- deletes `C:\ProgramData\UsbKeyLogin` (enrolled keys, log, `account.txt`, the tool copy),
- deletes the "USB Key Tool" shortcut from the Start menu and Desktop,
- offers to delete `unlock.key` from attached drives.
- finally checks that nothing is left (registry, DLL, data folder, shortcuts). If all is gone it says
  you are free to delete the repository folder, and prints its path. If something remains, or the DLL
  waits for a restart, it says so and tells you not to delete the folder yet.

Afterwards you sign in with your normal Windows password, exactly as before, and the repository
is back to the "set up for the first time" state. It leaves Python and the `cryptography`
package installed. Run `uninstall.py` from the downloaded folder, not from inside
`C:\ProgramData\UsbKeyLogin`, because that folder is deleted.

## Privacy: nothing leaves your computer

This project does not collect, send or store your account name or password anywhere but your own
computer. There is no server, no account, no telemetry and no update check.

- **Where things live.** Your password is encrypted (AES-256-GCM) and kept in
  `C:\ProgramData\UsbKeyLogin\keys\`, in a folder only administrators and SYSTEM can open.
  The key that decrypts it is the `unlock.key` file on your drive. Both stay with you.
- **No network code.** The lock-screen DLL and the USB Key Tool contain no networking at all. You
  don't have to take my word for it: search `src\` and `tools\` for `socket`, `http`, `urllib`,
  `winhttp` or `wininet` and you will find nothing that connects anywhere. The only link in the
  code is the official repository address, which is printed on screen and never opened.
- **The one download.** `setup_tool.py` runs `pip install cryptography` if that package is
  missing. That fetches a well-known library from PyPI. Nothing about you is sent beyond what pip
  itself does. You can install it yourself first with `python -m pip install cryptography`.
- **The log.** `log.txt` records what the lock screen did and the account names it saw. It never
  contains a password, and it stays on the computer.
- **Check it yourself.** All the code is in this repository and short enough to read. The
  checksums let you confirm that what you run is what is published here. To be sure, run it in a
  virtual machine first, and block its network if you like. It works the same offline.

The honest limit: this is about what the project does, not about what it cannot do. Anyone who
has both your computer and an enrolled drive can sign in as you. See the next section.

## Security model and limits

- **Whoever has the computer plus an attached enrolled drive can sign in as you.** Treat the drive
  like a house key and don't leave it attached when you walk away.
- **The drive must be attached before the lock screen loads.** The lock screen looks for the drive
  once, when it appears. If it isn't there at that moment, the key is not used, and plugging it
  in afterwards does nothing until the lock screen is shown again (Win + L).
- The scan accepts removable **and fixed** drives (never the Windows drive), so a permanently
  attached external disk can act as the switch. That is convenient, and it also means leaving
  that disk attached leaves the computer unlocked.
- Copying `unlock.key` copies the key. No software can prevent copying a file. If a drive is
  lost, revoke it with the USB Key Tool.
- The encrypted blobs live on the computer, in a folder only administrators and SYSTEM can access
  (the lock screen runs as SYSTEM and can still read it).
- The master toggle hides the option on the lock screen. It is not encryption: the keys stay on
  the drive and on the computer, and anyone with administrator rights can switch it back on.
- The password is decrypted in memory inside the logon process, and wiped afterwards.
- **Why administrator rights, and why the folder is locked.** The USB Key Tool, its data folder
  and the lock-screen DLL are all things a sign-in depends on. If an ordinary program running as
  you could change them, it could read the encrypted password, swap the keys, change which account
  the tile signs in to, or replace the tool with a fake. So installing needs administrator rights,
  the data folder only allows administrators and SYSTEM, and the tool's shortcut always starts it
  as administrator. The password and its key are also kept in two places (the blob on the computer,
  `unlock.key` on the drive), so stealing only one of them is not enough. The limit: malware that
  already runs **as administrator** can undo all of this. Nothing here protects against that.
- Only your account **password** is handled, never a Windows Hello PIN or fingerprint. For a
  **Microsoft account**, enter your Microsoft account password (the one you use to sign in online),
  not the PIN. This worked on the one Microsoft-account laptop I tested. If Windows is set to allow
  only Windows Hello sign-in (a "passwordless" setting under Settings, Accounts, Sign-in options),
  the password sign-in may be unavailable, and then this tile cannot sign you in.

## If sign-in breaks

- Use the normal **Password** option, or your account's other sign-in options, or your second
  administrator account.
- Boot into safe mode, which usually skips third-party providers, and run `tools\uninstall.py`,
  or delete `C:\Windows\System32\SampleV2CredentialProvider.dll` by hand.
- Or boot another operating system, delete that DLL from the Windows drive, and restart.
- Or restore the restore point from before the install.
- `src\Unregister.reg` removes the registry entries.

## Known issues

- Windows still asks for a click on **Sign in** even though the code requests auto sign-in.
- The tile is named "USB Key Login (test)".
- A drive belongs to one account. To move it to another account, revoke it first, then enroll it
  there.
- The user name is used for the key folder, without the domain, so two accounts with the same name
  on different domains would share one. Names with unusual characters are stored with `_` in
  their place.
- When someone is signed in and the screen is locked, the tile is only offered if that person is the
  chosen account. Another account's locked session shows the normal sign-in only.
- After you switch to another account on the sign-in screen, its tile is not offered until that
  account has signed in once (while another account is signed in, only that account's tile is
  considered). The first sign-in uses the normal password; after that, locking and unlocking uses
  the key. This also means a stranger switching to your account at the keyboard does not get
  the key tile.
- The log file grows forever and contains account names (never passwords).
- If you change the provider's GUID, change it in `src\guid.h`, `src\register.reg`,
  `src\Unregister.reg`, `tools\setup_tool.py` and `tools\uninstall.py`.
- The drive key is not tied to a specific drive, so a copy of the file works on any drive.
- The data folder path `C:\ProgramData\UsbKeyLogin` is built into the DLL, so a Windows
  installation that is not on drive `C:` is not supported.
- Windows 11 x64 only. Tested in a virtual machine and on one laptop.

## Credits and license

Based on the V2 Credential Provider sample from Microsoft's `Windows-classic-samples`
repository. Files derived from it keep Microsoft's copyright notices and remain under Microsoft's
MIT license. The original parts of this project (`UsbKey.h`, the tools in `tools\` and my
changes) are released under the MIT License, see `LICENSE`.

**Forks and copies.** The MIT license lets anyone copy and change this project, including
publishing their own version, and it requires them to keep the copyright notice in `LICENSE` and
Microsoft's notices. Software can't enforce that, so here is how to tell the original from a copy:
- The official repository is <https://github.com/LeonTheFVN/usbkey-repo>. Check the address
  before you run anything from a copy.
- A GitHub fork says "forked from" under its name, and the commit history with its dates shows
  where the code came from.
- The built-in checksums only prove that a copy matches *its own* list. Someone who changes the
  code can change the list too, so they do not prove who published it.
- Whatever version you run, read the code before you run it as administrator.


**The Dragon of Wisdom, Creator of all**

Built for anyone looking for a Windows 11 USB key login, flash drive lock screen unlock, custom V2 Credential Provider, or local physical key authentication (a hobby-grade alternative to typing your password, not a replacement for Windows Hello). This means that anyone not trusting third party online providers for USB keys or just don't want to pay for them; here is a free alternative for you off-gridders... and, you know, normal people. This project turns any storage USB you can get your hands on into a secret key for you laptop so you don't have to type that pesky password every time. (Some tasty keywords) (Also, if you've made it this far in the README.... what are you doing with your life? Play videogames, eat fast food, eat some cake for the love of whoever! Anything besides spending 30 minutes reading this entire README and still not understanding it (I can relate, no matter how sad that may be). As always, live long and prosper. (I don't know why i said that, i haven't seen Star Trek nor have i said it any time before... :3 )

....

.....

.....

Why are you still reading this?...

.....

Oh right, i forgot to close the parentheses... parenthisise? parenthasis?... Nevermind. Here, as a reward to congratulating you on reaching this far, brave scholar, you will be rewarded a.... parenthiseas....? I can't spell it, okay! Take it, just take the damn thing! )
