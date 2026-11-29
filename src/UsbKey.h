#pragma once
#include <windows.h>
#include <sddl.h>
#include <bcrypt.h>
#include <vector>
#include <string>
#include <cstring>
#pragma comment(lib, "bcrypt.lib")
#pragma comment(lib, "advapi32.lib")

inline bool UsbReadFileBytes(const wchar_t* path, std::vector<BYTE>& out)
{
    HANDLE h = CreateFileW(path, GENERIC_READ, FILE_SHARE_READ, nullptr,
        OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, nullptr);
    if (h == INVALID_HANDLE_VALUE) return false;
    LARGE_INTEGER size;
    bool ok = GetFileSizeEx(h, &size) && size.QuadPart > 0 && size.QuadPart < 4096;
    if (ok)
    {
        out.resize((size_t)size.QuadPart);
        DWORD read = 0;
        ok = ReadFile(h, out.data(), (DWORD)out.size(), &read, nullptr) && read == out.size();
    }
    CloseHandle(h);
    return ok;
}

// Master switch: while this file exists the lock-screen option is off for every account.
// It is created and removed by the tool, and the folder only lets administrators write to it.
inline bool UsbDisabled()
{
    return GetFileAttributesW(L"C:\\ProgramData\\UsbKeyLogin\\disabled") != INVALID_FILE_ATTRIBUTES;
}

// Hide mode: while this file exists the tile is only shown when an enrolled drive is attached and the
// last sign-in attempt with it did not fail. Otherwise Windows shows only its normal sign-in options.
inline bool UsbHideMode()
{
    return GetFileAttributesW(L"C:\\ProgramData\\UsbKeyLogin\\hide") != INVALID_FILE_ATTRIBUTES;
}

// Set when a sign-in with the drive was rejected, cleared on success or when the drive is gone.
// Lives as long as the lock screen process, so a wrong stored password is not retried in a loop.
inline bool& UsbSignInFailed()
{
    static bool failed = false;
    return failed;
}

// blob layout (same as the Python script): nonce(12) + ciphertext + tag(16), AAD = "login-v1"
inline bool UsbDecryptBlob(const std::vector<BYTE>& key, const std::vector<BYTE>& blob,
    std::vector<BYTE>& plain)
{
    if (key.size() != 32 || blob.size() < 12 + 16) return false;

    BCRYPT_ALG_HANDLE hAlg = nullptr;
    BCRYPT_KEY_HANDLE hKey = nullptr;
    bool ok = false;

    if (BCryptOpenAlgorithmProvider(&hAlg, BCRYPT_AES_ALGORITHM, nullptr, 0) == 0)
    {
        if (BCryptSetProperty(hAlg, BCRYPT_CHAINING_MODE, (PUCHAR)BCRYPT_CHAIN_MODE_GCM,
            sizeof(BCRYPT_CHAIN_MODE_GCM), 0) == 0 &&
            BCryptGenerateSymmetricKey(hAlg, &hKey, nullptr, 0, (PUCHAR)key.data(),
                (ULONG)key.size(), 0) == 0)
        {
            ULONG ctLen = (ULONG)(blob.size() - 12 - 16);
            static BYTE aad[] = { 'l','o','g','i','n','-','v','1' };

            BCRYPT_AUTHENTICATED_CIPHER_MODE_INFO info;
            BCRYPT_INIT_AUTH_MODE_INFO(info);
            info.pbNonce = (PUCHAR)blob.data();
            info.cbNonce = 12;
            info.pbAuthData = aad;
            info.cbAuthData = sizeof(aad);
            info.pbTag = (PUCHAR)(blob.data() + 12 + ctLen);
            info.cbTag = 16;

            plain.assign(ctLen, 0);
            ULONG got = 0;
            ok = (BCryptDecrypt(hKey, (PUCHAR)(blob.data() + 12), ctLen, &info,
                nullptr, 0, plain.data(), ctLen, &got, 0) == 0);
            if (!ok)
            {
                SecureZeroMemory(plain.data(), plain.size());
                plain.clear();
            }
        }
    }
    if (hKey) BCryptDestroyKey(hKey);
    if (hAlg) BCryptCloseAlgorithmProvider(hAlg, 0);
    return ok;
}

// The lock screen names a Microsoft account like MicrosoftAccount\\someone@mail.com, but the computer
// knows it by its local account name (for example morga). The SID is the same for both, so look the
// local name up from it. Returns "COMPUTER\\name", or "" if the lookup fails.
inline std::wstring UsbAccountFromSid(const wchar_t* sidText)
{
    std::wstring out;
    if (!sidText) return out;
    PSID sid = nullptr;
    if (!ConvertStringSidToSidW(sidText, &sid)) return out;
    wchar_t name[256] = {}, domain[256] = {};
    DWORD cchName = 256, cchDomain = 256;
    SID_NAME_USE use;
    if (LookupAccountSidW(nullptr, sid, name, &cchName, domain, &cchDomain, &use))
    {
        out = domain;
        if (!out.empty()) out += L"\\";
        out += name;
    }
    LocalFree(sid);
    return out;
}

// Each account has its own folder of blobs: keys\\<folder>\\*.blob. The folder name is the user
// name without DOMAIN\\, with every character outside A-Z a-z 0-9 . _ space - replaced by _.
// usbkey.py builds the same name, so keep the two in step.
inline std::wstring UsbAccountFolder(const wchar_t* qualified)
{
    std::wstring out;
    if (!qualified) return out;
    const wchar_t* slash = wcsrchr(qualified, L'\\');
    std::wstring name(slash ? slash + 1 : qualified);
    size_t a = 0, b = name.size();
    while (a < b && (name[a] == L' ' || name[a] == L'\t')) a++;
    while (b > a && (name[b - 1] == L' ' || name[b - 1] == L'\t')) b--;
    for (size_t i = a; i < b; i++)
    {
        wchar_t c = name[i];
        bool ok = (c >= L'A' && c <= L'Z') || (c >= L'a' && c <= L'z') || (c >= L'0' && c <= L'9') ||
            c == L'.' || c == L'_' || c == L' ' || c == L'-';
        if (ok)
        {
            out += c;
        }
        else
        {
            out += L'_';
            if (c >= 0xD800 && c <= 0xDBFF && i + 1 < b && name[i + 1] >= 0xDC00 && name[i + 1] <= 0xDFFF) i++;
        }
    }
    if (out.empty() || out == L"." || out == L"..") out = L"_";
    return out;
}

// True if this account has at least one enrolled key.
inline bool UsbAccountHasKeys(const wchar_t* qualified)
{
    std::wstring dir = L"C:\\ProgramData\\UsbKeyLogin\\keys\\" + UsbAccountFolder(qualified) + L"\\";
    WIN32_FIND_DATAW fd;
    HANDLE h = FindFirstFileW((dir + L"*.blob").c_str(), &fd);
    if (h == INVALID_HANDLE_VALUE) return false;
    FindClose(h);
    return true;
}

// Finds every unlock.key on removable/fixed drives (never the Windows drive), then tries
// each key against every enrolled blob of the given account. True on the first match.
inline bool UsbTryUnlock(const wchar_t* qualified, std::vector<BYTE>& plain)
{
    if (UsbDisabled()) return false;   // switched off: touch no drive, decrypt nothing
    wchar_t sysDir[MAX_PATH] = {};
    GetSystemDirectoryW(sysDir, MAX_PATH);

    std::vector<std::vector<BYTE>> keys;
    DWORD mask = GetLogicalDrives();
    for (int i = 0; i < 26; i++)
    {
        if (!(mask & (1u << i))) continue;
        wchar_t letter = (wchar_t)(L'A' + i);
        if ((letter | 0x20) == (sysDir[0] | 0x20)) continue;
        wchar_t root[4] = { letter, L':', L'\\', 0 };
        UINT t = GetDriveTypeW(root);
        if (t != DRIVE_REMOVABLE && t != DRIVE_FIXED) continue;
        std::wstring p = std::wstring(root) + L"unlock.key";
        std::vector<BYTE> k;
        if (UsbReadFileBytes(p.c_str(), k) && k.size() == 32) keys.push_back(k);
    }
    if (keys.empty()) return false;

    std::wstring dir = L"C:\\ProgramData\\UsbKeyLogin\\keys\\" + UsbAccountFolder(qualified) + L"\\";
    WIN32_FIND_DATAW fd;
    HANDLE h = FindFirstFileW((dir + L"*.blob").c_str(), &fd);
    bool found = false;
    if (h != INVALID_HANDLE_VALUE)
    {
        do
        {
            if (fd.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY) continue;
            std::vector<BYTE> blob;
            if (!UsbReadFileBytes((dir + fd.cFileName).c_str(), blob)) continue;
            for (size_t i = 0; i < keys.size(); i++)
            {
                if (UsbDecryptBlob(keys[i], blob, plain)) { found = true; break; }
            }
        } while (!found && FindNextFileW(h, &fd));
        FindClose(h);
    }
    for (size_t i = 0; i < keys.size(); i++) SecureZeroMemory(keys[i].data(), keys[i].size());
    return found;
}

// True only if an enrolled drive is present. The password is wiped at once and never shown.
inline bool UsbKeyCheck(const wchar_t* qualified)
{
    try
    {
        std::vector<BYTE> plain;
        bool ok = UsbTryUnlock(qualified, plain);
        if (!plain.empty()) SecureZeroMemory(plain.data(), plain.size());
        return ok;
    }
    catch (...)
    {
        return false;
    }
}

// Decrypts the stored password into a wide string. Caller wipes and frees it with CoTaskMemFree.
inline bool UsbKeyGetPassword(const wchar_t* qualified, PWSTR* ppwsz)
{
    *ppwsz = nullptr;
    try
    {
        std::vector<BYTE> plain;
        if (!UsbTryUnlock(qualified, plain) || plain.empty()) return false;

        int n = MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS,
            (LPCCH)plain.data(), (int)plain.size(), nullptr, 0);
        PWSTR out = (n > 0) ? (PWSTR)CoTaskMemAlloc(((size_t)n + 1) * sizeof(wchar_t)) : nullptr;
        if (out)
        {
            MultiByteToWideChar(CP_UTF8, 0, (LPCCH)plain.data(), (int)plain.size(), out, n);
            out[n] = L'\0';
        }
        SecureZeroMemory(plain.data(), plain.size());
        if (!out) return false;
        *ppwsz = out;
        return true;
    }
    catch (...)
    {
        return false;
    }
}

// One shared flag: auto sign-in is attempted once per failure, never in a loop.
inline bool& UsbAutoTried()
{
    static bool tried = false;
    return tried;
}

inline void UsbLog(const char* msg)
{
    HANDLE h = CreateFileW(L"C:\\ProgramData\\UsbKeyLogin\\log.txt", FILE_APPEND_DATA,
        FILE_SHARE_READ, nullptr, OPEN_ALWAYS, FILE_ATTRIBUTE_NORMAL, nullptr);
    if (h == INVALID_HANDLE_VALUE) return;
    DWORD w = 0;
    WriteFile(h, msg, (DWORD)strlen(msg), &w, nullptr);
    WriteFile(h, "\r\n", 2, &w, nullptr);
    CloseHandle(h);
}

inline void UsbLogW(const wchar_t* msg)
{
    if (!msg) { UsbLog("(null)"); return; }
    char buf[512];
    int n = WideCharToMultiByte(CP_UTF8, 0, msg, -1, buf, sizeof(buf), nullptr, nullptr);
    if (n > 0) UsbLog(buf);
}

// Account to sign in, read from account.txt (plain text, first line). Empty = first account.
// The file is UTF-8 (a BOM is tolerated). Only the first line is used.
inline std::wstring UsbWantedAccount()
{
    std::vector<BYTE> b;
    if (!UsbReadFileBytes(L"C:\\ProgramData\\UsbKeyLogin\\account.txt", b)) return L"";
    size_t start = 0;
    if (b.size() >= 3 && b[0] == 0xEF && b[1] == 0xBB && b[2] == 0xBF) start = 3;
    while (start < b.size() && (b[start] == ' ' || b[start] == '\t')) start++;
    size_t end = start;
    while (end < b.size() && b[end] != '\r' && b[end] != '\n') end++;
    while (end > start && (b[end - 1] == ' ' || b[end - 1] == '\t')) end--;
    if (end == start) return L"";
    int n = MultiByteToWideChar(CP_UTF8, 0, (LPCCH)(b.data() + start), (int)(end - start), nullptr, 0);
    if (n <= 0) return L"";
    std::wstring out((size_t)n, L'\0');
    MultiByteToWideChar(CP_UTF8, 0, (LPCCH)(b.data() + start), (int)(end - start), &out[0], n);
    return out;
}

// Exact match, ignoring case, against either the full "DOMAIN\user" name Windows reports
// or just the user part. "ann" no longer matches "joanna".
inline bool UsbAccountMatches(const wchar_t* qualified, const std::wstring& want)
{
    if (!qualified || want.empty()) return false;
    if (lstrcmpiW(qualified, want.c_str()) == 0) return true;
    const wchar_t* slash = wcsrchr(qualified, L'\\');
    return slash != nullptr && lstrcmpiW(slash + 1, want.c_str()) == 0;
}
