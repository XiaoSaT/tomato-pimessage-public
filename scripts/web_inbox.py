"""Local, read-only Tomato PiMessage inbox. Python standard library at runtime."""
from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
from dataclasses import dataclass
from getpass import getpass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import stat
import sys
from tempfile import NamedTemporaryFile
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

HOST = "127.0.0.1"
PORT = 8788
ASSETS = Path(__file__).resolve().parents[1] / "apps" / "web"
TOKEN = re.compile(r"[A-Za-z0-9_-]{32,128}")
ROUTES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/styles.css": ("styles.css", "text/css; charset=utf-8"),
    "/inbox.js": ("inbox.js", "text/javascript; charset=utf-8"),
    "/icon.svg": ("icon.svg", "image/svg+xml"),
}


class InboxError(Exception):
    def __init__(self, status: int, code: str):
        super().__init__(code)
        self.status, self.code = status, code


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def server_url(value):
    if not isinstance(value, str):
        raise ValueError("invalid_https_url")
    value = value.strip()
    if re.search(r"[\s?#\\\x00-\x1f\x7f]", value):
        raise ValueError("invalid_https_url")
    url = urlsplit(value)
    port = url.port
    if (url.scheme != "https" or not url.hostname or url.username is not None or port == 0 or
            url.path not in ("", "/", "/pi-notify", "/pi-notify/")):
        raise ValueError("invalid_https_url")
    return f"https://{url.netloc}/pi-notify/"


def upstream(base, route, *, token=None, body=None):
    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    if body is not None:
        headers["Content-Type"] = "application/json"
    request = Request(base + route, data=json.dumps(body).encode() if body is not None else None, headers=headers)
    try:
        with build_opener(NoRedirect()).open(request, timeout=8) as response:
            payload = response.read(1024 * 1024 + 1)
            if len(payload) > 1024 * 1024:
                raise InboxError(502, "invalid_response")
            result = json.loads(payload)
            if not isinstance(result, dict):
                raise InboxError(502, "invalid_response")
            return result
    except HTTPError as exc:
        exc.close()
        if exc.code in (401, 403):
            raise InboxError(401, "authorization_rejected") from None
        if exc.code == 429:
            raise InboxError(503, "rate_limited") from None
        raise InboxError(502, "upstream_unavailable") from None
    except (OSError, ValueError):
        raise InboxError(502, "upstream_unavailable") from None


@dataclass(frozen=True)
class Credential:
    base: str
    token: str

    @staticmethod
    def path():
        if os.name == "nt":
            return Path(os.environ["LOCALAPPDATA"]) / "TomatoPiMessage" / "web-inbox.dpapi"
        parent = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
        return parent / "tomato-pimessage" / "web-inbox.json"

    @staticmethod
    def require_private(path, *, directory=False):
        info = path.lstat()
        type_check = stat.S_ISDIR if directory else stat.S_ISREG
        if not type_check(info.st_mode):
            raise ValueError("unsafe credential path")
        if os.name != "nt" and (info.st_uid != os.getuid() or info.st_mode & 0o077):
            raise ValueError("unsafe credential permissions")

    @staticmethod
    def protect(value: bytes, *, decrypt=False):
        if os.name != "nt":
            return value  # POSIX relies on an owner-only directory and file.

        class Blob(ctypes.Structure):
            _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_ubyte))]

        buf = (ctypes.c_ubyte * len(value)).from_buffer_copy(value)
        inp, out = Blob(len(value), buf), Blob()
        crypt = ctypes.WinDLL("crypt32", use_last_error=True)
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        transform = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
        transform.argtypes = [ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.c_void_p,
                              ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(Blob)]
        transform.restype = wintypes.BOOL
        kernel.LocalFree.argtypes = [ctypes.c_void_p]
        kernel.LocalFree.restype = ctypes.c_void_p
        if not transform(ctypes.byref(inp), None, None, None, None, 0x1, ctypes.byref(out)):
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            return ctypes.string_at(out.data, out.size)
        finally:
            kernel.LocalFree(out.data)

    @classmethod
    def load(cls):
        try:
            path = cls.path()
            cls.require_private(path.parent, directory=True)
            cls.require_private(path)
            with path.open("rb") as file:
                value = file.read(16385)
            if len(value) > 16384 or not value:
                raise ValueError("invalid credential file")
            data = json.loads(cls.protect(value, decrypt=True))
            if not isinstance(data, dict) or not isinstance(data.get("token"), str) or not TOKEN.fullmatch(data["token"]):
                raise ValueError("invalid credential")
            base, token = server_url(data.get("base")), data["token"]
        except FileNotFoundError:
            raise InboxError(401, "not_paired") from None
        except (OSError, ValueError, KeyError, RuntimeError):
            raise InboxError(500, "credential_unavailable") from None
        return cls(base, token)

    def save(self):
        protected = self.protect(json.dumps({"base": self.base, "token": self.token}).encode("utf-8"))
        path = self.path()
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.require_private(path.parent, directory=True)
        with NamedTemporaryFile(dir=path.parent, delete=False) as file:
            tmp = Path(file.name)
            try:
                file.write(protected)
            except BaseException:
                file.close()
                tmp.unlink(missing_ok=True)
                raise
        try:
            os.replace(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)


def fetch_history(credential, after):
    return upstream(credential.base, f"v1/events?after={after}&limit=100", token=credential.token)


def history(after):
    return fetch_history(Credential.load(), after)


def pair(value, code):
    base = server_url(value)
    if not re.fullmatch(r"[A-Za-z0-9_-]{24}", code):
        raise InboxError(400, "invalid_pairing_code")
    paired = upstream(base, "v1/pair", body={"code": code})
    token = paired.get("token")
    if paired.get("role") != "subscriber" or not isinstance(token, str) or not TOKEN.fullmatch(token):
        raise InboxError(502, "invalid_response")
    try:
        Credential(base, token).save()
    except (OSError, ValueError, RuntimeError):
        raise InboxError(500, "credential_save_failed_ask_admin_to_revoke") from None
    print("Tomato PiMessage Web paired. Restart the inbox and clear the site's stored data if switching servers.")


def make_server(port=PORT, load_page=history):
    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            self.request.settimeout(12)
            super().setup()

        def log_message(self, *args):
            pass  # Do not log requests or message content.

        def send_body(self, status, mime, body):
            self.send_response(status)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Cross-Origin-Resource-Policy", "same-origin")
            self.send_header("Content-Security-Policy", "default-src 'none'; img-src 'self'; style-src 'self'; "
                             "script-src 'self'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'")
            self.end_headers()
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError, TimeoutError):
                pass

        def send_json(self, status, data):
            self.send_body(status, "application/json; charset=utf-8", json.dumps(data).encode())

        def do_GET(self):
            host = f"{HOST}:{self.server.server_port}"
            if self.headers.get_all("Host") != [host]:
                return self.send_json(403, {"error": "local_only"})
            path, _, params = self.path.partition("?")
            if path in ROUTES and not params:
                name, mime = ROUTES[path]
                return self.send_body(200, mime, (ASSETS / name).read_bytes())
            if path != "/api/events":
                return self.send_json(404, {"error": "not_found"})
            # Require a header set only by the inbox. Cross-origin scripts cannot
            # send it without a successful preflight, which this server never permits.
            if (self.headers.get("X-Pi-Inbox") != "1" or
                    self.headers.get("Sec-Fetch-Site") not in (None, "same-origin") or
                    self.headers.get("Origin") not in (None, f"http://{host}")):
                return self.send_json(403, {"error": "local_only"})
            cursor = re.fullmatch(r"after=([0-9]{1,16})", params) if params else None
            after = int(cursor[1]) if cursor else 0
            if params and (not cursor or after > 9007199254740991):
                return self.send_json(400, {"error": "invalid_cursor"})
            try:
                return self.send_json(200, load_page(after))
            except InboxError as error:
                return self.send_json(error.status, {"error": error.code})

    return ThreadingHTTPServer((HOST, port), Handler)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", nargs="?", choices=("serve", "pair"), default="serve")
    parser.add_argument("--port", type=int, default=PORT)
    parser.add_argument("--url", help="HTTPS server origin (only used by pair)")
    args = parser.parse_args()
    if args.command == "pair":
        if not sys.stdin.isatty():
            parser.error("Pairing requires an interactive terminal. Do not pass a pairing code as an argument.")
        try:
            base = server_url(args.url or input("HTTPS server address: "))
            pair(base, getpass("One-time pairing code: ").strip())
        except Exception as error:
            reason = error.code if isinstance(error, InboxError) else type(error).__name__
            sys.exit(f"Tomato PiMessage Web pairing failed ({reason}). No credentials logged.")
    else:
        if args.url is not None:
            parser.error("--url is only used by pair")
        if not 1 <= args.port <= 65535:
            parser.error("--port must be between 1 and 65535")
        with make_server(args.port) as server:
            print(f"Tomato PiMessage Web: http://{HOST}:{args.port}/", flush=True)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass


if __name__ == "__main__":
    main()
