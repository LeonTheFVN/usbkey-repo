r"""
Maintainer tool: refreshes the checksum list inside setup_tool.py.

Run it from your finished copy of the repository, after changing any file:
    python tools\update_hashes.py
It hashes everything in src\ (except build output) plus tools\usbkey.py and tools\uninstall.py,
writes the list into tools\setup_tool.py, and prints the README table rows for the files that
need administrator rights. setup_tool.py cannot list its own hash, so that one is only in the
README table.
"""
import hashlib
import os

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
SETUP = os.path.join(ROOT, "tools", "setup_tool.py")
TEXT_EXTENSIONS = {".h", ".cpp", ".py", ".reg", ".vcxproj", ".filters", ".def", ".rc", ".sln",
                   ".md", ".txt"}
HASHED_EXTENSIONS = TEXT_EXTENSIONS | {".bmp"}
SKIP_DIRS = {"x64", "debug", "release", ".vs", "ipch"}
EXTRA_FILES = ["tools/usbkey.py", "tools/uninstall.py"]
README_ROWS = ["tools/setup_tool.py", "tools/uninstall.py", "tools/usbkey.py",
               "src/register.reg", "src/Unregister.reg"]


def file_sha256(path):
    with open(path, "rb") as f:
        data = f.read()
    if os.path.splitext(path)[1].lower() in TEXT_EXTENSIONS:
        data = data.replace(b"\r\n", b"\n")
    return hashlib.sha256(data).hexdigest()


def collect():
    rels = []
    for folder, dirs, files in os.walk(os.path.join(ROOT, "src")):
        dirs[:] = [d for d in dirs if d.lower() not in SKIP_DIRS and not d.startswith("SampleV2.")]
        for name in files:
            if os.path.splitext(name)[1].lower() in HASHED_EXTENSIONS:
                full = os.path.join(folder, name)
                rels.append(os.path.relpath(full, ROOT).replace(os.sep, "/"))
    rels += EXTRA_FILES
    return sorted(set(rels))


def main():
    hashes = {rel: file_sha256(os.path.join(ROOT, *rel.split("/"))) for rel in collect()}
    lines = ["EXPECTED_HASHES = {"]
    lines += ['    "%s": "%s",' % (rel, h) for rel, h in sorted(hashes.items())]
    lines.append("}")
    with open(SETUP, "r", encoding="utf-8", newline="") as f:
        text = f.read()
    begin, end = "# BEGIN HASHES\n", "# END HASHES"
    i, j = text.index(begin) + len(begin), text.index(end)
    text = text[:i] + "\n".join(lines) + "\n" + text[j:]
    with open(SETUP, "w", encoding="utf-8", newline="") as f:
        f.write(text)
    print("Wrote %d checksums into tools/setup_tool.py\n" % len(hashes))
    print("README table rows (hash of the files as they are on disk):")
    for rel in README_ROWS:
        with open(os.path.join(ROOT, *rel.split("/")), "rb") as f:
            h = hashlib.sha256(f.read()).hexdigest()
        print("| `%s` | `%s` |" % (rel, h))


if __name__ == "__main__":
    main()
