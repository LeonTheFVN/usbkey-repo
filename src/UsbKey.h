#pragma once
#include <windows.h>
#include <bcrypt.h>
#include <vector>
#include <string>
#include <cstring>
#pragma comment(lib, "bcrypt.lib")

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

// Finds every unlock.key on removable/fixed drives (never the Windows drive), then tries
// each key against every enrolled blob in the keys folder. True on the first match.
inline bool UsbTryUnlock(std::vector<BYTE>& plain)
{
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

    std::wstring dir = L"C:\\ProgramData\\UsbKeyLogin\\keys\\";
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
inline bool UsbKeyCheck()
{
    try
    {
        std::vector<BYTE> plain;
        bool ok = UsbTryUnlock(plain);
        if (!plain.empty()) SecureZeroMemory(plain.data(), plain.size());
        return ok;
    }
    catch (...)
    {
        return false;
    }
}

// Decrypts the stored password into a wide string. Caller wipes and frees it with CoTaskMemFree.
inline bool UsbKeyGetPassword(PWSTR* ppwsz)
{
    *ppwsz = nullptr;
    try
    {
        std::vector<BYTE> plain;
        if (!UsbTryUnlock(plain) || plain.empty()) return false;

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
inline std::wstring UsbWantedAccount()
{
    std::vector<BYTE> b;
    if (!UsbReadFileBytes(L"C:\\ProgramData\\UsbKeyLogin\\account.txt", b)) return L"";
    std::string s((const char*)b.data(), b.size());
    while (!s.empty() && (s.back() == '\r' || s.back() == '\n' || s.back() == ' ')) s.pop_back();
    return std::wstring(s.begin(), s.end());   // plain ASCII names only
}
