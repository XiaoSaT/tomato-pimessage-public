"""Audit visible working files, the staging index, or an exact Git snapshot."""
import argparse
from binascii import crc32
from fnmatch import fnmatchcase
from ipaddress import IPv4Address
import os
from pathlib import Path
import re
from struct import Struct
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
ICON = "apps/windows/app.ico"
ICO_ENTRY = Struct("<BBBBHHII")
ALLOWED = (
    ICON, ".env.example", ".githooks/pre-commit",
    ".dockerignore", ".gitattributes", ".gitignore", ".npmrc", "README.md", "LICENSE", "THIRD_PARTY_NOTICES.md",
    "package*.json", "tsconfig.json", "requirements-test.txt", "config/config.default.json",
    "config/pimessage.example.json", "config/server.example.json",
    "docs/*.md", "deploy/Dockerfile", "deploy/compose.yml", "deploy/Caddyfile.example",
    "apps/web/index.html", "apps/web/inbox.js", "apps/web/styles.css", "apps/web/icon.svg", "apps/web/tests/*.py",
    "apps/windows/*.py", "packages/*/package.json", "packages/*/src/*.ts", "packages/*/tests/*.test.ts",
    "services/notify-server/package.json", "services/notify-server/src/*.ts", "services/notify-server/tests/*.test.ts",
    "tests/e2e/*.test.ts", "tests/fixtures/events.json", "scripts/*.py", "scripts/*.mjs",
)
LOCAL_OUTPUT = {".git", ".logs", "node_modules", "dist", "__pycache__", ".pytest_cache"}
PUBLIC_HOSTS = {
    "127.0.0.1", "localhost", "example.com", "github.com", "registry.npmjs.org", "opencollective.com",
    "feross.org", "www.patreon.com", "www.w3.org",
}
URL = re.compile(r"\b(?:https?|wss?)://([a-z0-9.-]+)", re.I)
IP = re.compile(r"(?<![\w.])\d{1,3}(?:\.\d{1,3}){3}(?![\w.])")
EMAIL = re.compile(r"\b[\w.%+\-]+@([\w.\-]+\.[A-Za-z]{2,})\b")
SECRETS = (
    ("private key material", re.compile(r"-----BEGIN (?:[A-Z]+ )*PRIVATE KEY-----")),
    ("token-like value", re.compile(r"\b(?:github_pat_[A-Za-z0-9_]{18,}|gh[pousr]_[A-Za-z0-9_]{20,}|sk-[A-Za-z0-9_-]{16,}|AKIA[A-Z0-9]{16})\b")),
    ("literal credential", re.compile(r'''["']?(?:token|password|api[_-]?key)["']?\s*[:=]\s*["'][A-Za-z0-9_./+=-]{24,}["']''', re.I)),
    ("Windows absolute path", re.compile(r"\b[A-Z]:[\\/]\w[^\s`\"']{3,}")),
    ("absolute user path", re.compile(r"(?<![\w~/])/(?:Users|home)/[\w.-]+")),
)


def check(text):
    for name, pattern in SECRETS:
        if pattern.search(text):
            yield name
    for host in URL.findall(text):
        host = host.lower().rstrip(".")
        if "." in host and host not in PUBLIC_HOSTS and not host.endswith((".example.com", ".example", ".invalid")):
            yield "unreviewed external host"
    for domain in EMAIL.findall(text):
        domain = domain.casefold()
        if domain != "example.com" and not domain.endswith((".example.com", ".example", ".invalid")):
            yield "unreviewed email address"
    for candidate in IP.findall(text):
        try:
            addr = IPv4Address(candidate)
        except ValueError:
            continue
        if not addr.is_loopback and not addr.is_unspecified:
            yield "non-loopback IPv4 address"
    folded = text.casefold()
    for marker in os.environ.get("TOMATO_PIMESSAGE_RELEASE_DENY", "").splitlines():
        if marker.strip() and marker.strip().casefold() in folded:
            yield "migration-specific private marker"


def png_icon_frame(frame, size):
    if not frame.startswith(b"\x89PNG\r\n\x1a\n"):
        return False
    offset, chunks = 8, []
    while offset + 12 <= len(frame):
        length = int.from_bytes(frame[offset:offset+4], "big")
        end = offset + length + 12
        kind = frame[offset+4:offset+8]
        if end > len(frame) or crc32(frame[offset+4:end-4]) != int.from_bytes(frame[end-4:end], "big"):
            return False
        if kind == b"IHDR":
            dimensions = size.to_bytes(4, "big") * 2
            if offset != 8 or frame[offset+8:end-4] != dimensions + b"\x08\x06\x00\x00\x00":
                return False
        elif kind == b"IEND":
            return not length and end == len(frame) and chunks[:1] == [b"IHDR"] and b"IDAT" in chunks
        elif kind != b"IDAT":
            return False  # No text or other metadata in the shipped icon.
        chunks.append(kind)
        offset = end
    return False


def valid_windows_icon(data):
    if not 6 <= len(data) <= 256 * 1024 or not data.startswith(b"\x00\x00\x01\x00"):
        return False
    count = int.from_bytes(data[4:6], "little")
    end = 6 + count * ICO_ENTRY.size
    if not 1 <= count <= 32 or end > len(data):
        return False
    sizes = []
    for width, height, color, reserved, planes, depth, length, offset in ICO_ENTRY.iter_unpack(data[6:end]):
        size = width or 256
        if (width != height or color or reserved or planes != 1 or depth != 32 or not 16 <= size <= 256
                or size in sizes or offset != end or offset + length > len(data)
                or not png_icon_frame(data[offset:offset+length], size)):
            return False
        sizes.append(size)
        end += length
    return end == len(data) and {16, 32, 48, 256}.issubset(sizes)


def git(*args):
    return subprocess.check_output(["git", "-c", "safe.directory=" + ROOT.as_posix(), *args],
                                   cwd=ROOT, stderr=subprocess.DEVNULL)


def public_path(name):
    parts = name.casefold().split("/")
    private = any(p in {".local", ".private", "data", "outbox", "presence", "config.json"}
                  or (p.startswith(".env") and name != ".env.example")
                  or p.startswith("config.local.") or ".secret." in p or p.endswith(".local.json") for p in parts)
    return not private and any(fnmatchcase(name, pattern) for pattern in ALLOWED)


def entries(staged=False, ref=None):
    if staged or ref is not None:
        if staged:
            rows = git("ls-files", "--stage", "-z")
        else:
            tree = git("rev-parse", "--verify", "--end-of-options", ref + "^{tree}").decode("ascii").strip()
            rows = git("ls-tree", "-r", "-z", tree)
        for record in filter(None, rows.split(b"\0")):
            meta, file = record.split(b"\t", 1)
            name = file.decode("utf-8")
            mode, a, b = meta.decode("ascii").split(" ")
            oid = a if staged else b
            regular = mode in ("100644", "100755") and (b == "0" if staged else a == "blob")
            yield name, regular, (lambda value=oid: git("cat-file", "blob", value))
    else:
        if (ROOT / ".git").exists():
            names = git("ls-files", "--cached", "--others", "--exclude-standard", "-z").split(b"\0")
            paths = (ROOT / entry.decode("utf-8") for entry in sorted(set(names)) if entry)
        else:
            def exported():
                for folder, dirs, files in os.walk(ROOT, followlinks=False):
                    dirs[:] = sorted(set(dirs) - LOCAL_OUTPUT)
                    for name in sorted(files):
                        yield Path(folder) / name
            paths = exported()
        for file in paths:
            name = file.relative_to(ROOT).as_posix()
            regular = file.is_file() and not file.is_symlink() and file.resolve() == file
            yield name, regular, file.read_bytes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument("--staged", action="store_true", help="audit exact staged blobs (including forced adds)")
    scope.add_argument("--ref", help="audit every file in one commit or tree")
    options = parser.parse_args()
    count, failures = 0, []
    try:
        for name, regular, get in entries(options.staged, options.ref):
            if not public_path(name):
                failures.append((name, "not on the source allowlist"))
                continue
            if not regular:
                failures.append((name, "not a regular file"))
                continue
            try:
                data = get()
                if name == ICON:
                    if not valid_windows_icon(data):
                        failures.append((name, "invalid Windows icon or embedded metadata"))
                else:
                    text = data.decode("utf-8")
                    if "\0" in text:
                        raise ValueError("binary")
                    failures.extend((name, message) for message in sorted(set(check(name + "\n" + text))))
                count += 1
            except (OSError, ValueError, subprocess.CalledProcessError):
                failures.append((name, "not readable public source"))
    except (OSError, ValueError, subprocess.CalledProcessError):
        failures.append(("<source tree>", "could not enumerate files"))
    for relative, message in failures:
        print(f"{relative}: {message}", file=sys.stderr)
    print(f"Release audit: {count} files reviewed; {len(failures)} finding(s).")
    return bool(failures)


if __name__ == "__main__":
    raise SystemExit(main())
