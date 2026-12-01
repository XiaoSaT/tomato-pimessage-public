"""Windows AppUserModelID, native toast and hidden single-instance launcher."""

import base64
from contextlib import contextmanager
import ctypes as c
from ctypes import wintypes as w
import os
from pathlib import Path
import subprocess
import sys
import unicodedata
import uuid
from xml.etree.ElementTree import Element, SubElement, tostring

from notify_store import KINDS, ROOT

APP_ID = "TomatoPiMessage.NativeInbox"
SCHEME = "tomato-pimessage-inbox"
MUTEX = r"Local\TomatoPiMessage.NativeInbox.Watcher"
SCRIPT = ROOT / "native_inbox.py"
TOAST_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
[void][Windows.UI.Notifications.ToastNotificationManager,Windows.UI.Notifications,ContentType=WindowsRuntime]
[void][Windows.UI.Notifications.ToastNotification,Windows.UI.Notifications,ContentType=WindowsRuntime]
[void][Windows.Data.Xml.Dom.XmlDocument,Windows.Data.Xml.Dom.XmlDocument,ContentType=WindowsRuntime]
$n = [Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($env:PI_INBOX_TOAST_APP)
$setting = $n.Setting
if ($null -ne $setting -and "$setting" -ne 'Enabled') { 'disabled'; exit 0 }
$xml = [Windows.Data.Xml.Dom.XmlDocument]::new()
$xml.LoadXml($env:PI_INBOX_TOAST_XML)
$t = [Windows.UI.Notifications.ToastNotification]::new($xml)
$t.Tag = $env:PI_INBOX_TOAST_TAG
$t.Group = 'TomatoPiMessage'
$t.ExpirationTime = [DateTimeOffset]::Now.AddHours(4)
$n.Show($t)
'accepted'
"""


def pythonw():
    return Path(sys.executable).with_name("pythonw.exe")


def set_app_identity():
    """Give the taskbar a stable identity independent of the Python interpreter."""
    shell = c.WinDLL("shell32")
    set_id = shell.SetCurrentProcessExplicitAppUserModelID
    set_id.argtypes = [w.LPCWSTR]
    set_id.restype = c.c_long
    return set_id(APP_ID) == 0


def register_toasts():
    import winreg

    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"Software\Classes\AppUserModelId\{APP_ID}") as key:
        winreg.SetValueEx(key, "DisplayName", 0, winreg.REG_SZ, "Tomato PiMessage")
    uri = rf"Software\Classes\{SCHEME}"
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, uri) as key:
        winreg.SetValueEx(key, "", 0, winreg.REG_SZ, "URL: Tomato PiMessage local inbox")
        winreg.SetValueEx(key, "URL Protocol", 0, winreg.REG_SZ, "")
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, uri + r"\shell\open\command") as key:
        winreg.SetValueEx(key, "", 0, winreg.REG_SZ, f'"{pythonw()}" -B "{SCRIPT}" --uri "%1"')


def plain(text):
    return "".join(ch for ch in text if unicodedata.category(ch) not in {"Cc", "Cs"})[:120]


def toast_xml(title, body, seq=None):
    uri = SCHEME + (f":message/{seq}" if seq is not None else ":inbox")
    toast = Element("toast", {"activationType": "protocol", "launch": uri})
    binding = SubElement(SubElement(toast, "visual"), "binding", {"template": "ToastGeneric"})
    SubElement(binding, "text").text = plain(title)
    SubElement(binding, "text").text = plain(body)
    return tostring(toast, encoding="unicode")


def send(title, body, seq=None, tag=None):
    shell = Path(os.environ["SystemRoot"], "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
    command = base64.b64encode(TOAST_SCRIPT.encode("utf-16-le")).decode("ascii")
    try:
        result = subprocess.run([str(shell), "-NoProfile", "-NonInteractive", "-EncodedCommand", command],
                                env={**os.environ, "PI_INBOX_TOAST_APP": APP_ID, "PI_INBOX_TOAST_XML": toast_xml(title, body, seq),
                                     "PI_INBOX_TOAST_TAG": tag or uuid.uuid4().hex[:14]},
                                capture_output=True, timeout=10, creationflags=subprocess.CREATE_NO_WINDOW)
    except (OSError, subprocess.SubprocessError):
        return "toast_unavailable"
    code = result.stdout.strip()
    if result.returncode != 0 or code not in (b"accepted", b"disabled"):
        return "toast_unavailable"
    return "" if code == b"accepted" else "toast_disabled"


def send_events(events):
    latest = events[-1]
    project = latest["project"] or "未命名项目"
    label = KINDS[latest["kind"]]
    title = f"Tomato PiMessage · {label}" if len(events) == 1 else f"Tomato PiMessage · {len(events)} 条新消息"
    body = project if len(events) == 1 else f"最新：{project} · {label}"
    return send(title, body, latest["seq"], latest["eventId"][-14:])


@contextmanager
def single_watcher():
    kernel = c.WinDLL("kernel32", use_last_error=True)
    create = kernel.CreateMutexW
    create.argtypes, create.restype = [w.LPVOID, w.BOOL, w.LPCWSTR], w.HANDLE
    close = kernel.CloseHandle
    close.argtypes, close.restype = [w.HANDLE], w.BOOL
    handle = create(None, False, MUTEX)
    error = c.get_last_error()
    if not handle:
        raise c.WinError(error)
    try:
        yield error != 183  # ERROR_ALREADY_EXISTS
    finally:
        close(handle)


def watcher_present():
    kernel = c.WinDLL("kernel32")
    open_mutex = kernel.OpenMutexW
    open_mutex.argtypes, open_mutex.restype = [w.DWORD, w.BOOL, w.LPCWSTR], w.HANDLE
    close = kernel.CloseHandle
    close.argtypes, close.restype = [w.HANDLE], w.BOOL
    handle = open_mutex(0x100000, False, MUTEX)  # SYNCHRONIZE
    if handle:
        close(handle)
    return bool(handle)


def launch(*args):
    return subprocess.Popen([str(pythonw()), "-B", str(SCRIPT), *args], cwd=ROOT, stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            creationflags=subprocess.CREATE_NO_WINDOW | subprocess.DETACHED_PROCESS)


def ensure_watcher():
    if not watcher_present():
        launch("--watch")
