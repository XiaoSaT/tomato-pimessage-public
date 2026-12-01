"""Resolve a notification to its live local Pi session, never just its project name."""

from dataclasses import dataclass, replace
import ctypes as c
from ctypes import wintypes as w
import hashlib
import json
import os
from pathlib import Path
import re
import time

from native_desktops import DesktopError, WindowsDesktops
from notify_store import HASH_ID, event_origin, int_in
from pi_windows import PiWindows, bind

PID_FILE = re.compile(r"([1-9][0-9]{0,9})\.json")
UNIX_EPOCH_FILETIME_MS = 11644473600000
FRESHNESS_MS = 10000  # The extension publishes every two seconds.

JUMP_ERRORS = {
    "origin_missing": "找不到原消息的会话标识，未切换桌面。",
    "session_not_running": "找不到这条消息对应的本机 Pi 会话。它可能已关闭，或来自另一台电脑。",
    "session_ambiguous": "有多个无法区分的 Pi 会话或终端，未切换桌面。",
    "window_unavailable": "已找到对应会话，但无法识别它的终端窗口，未切换桌面。",
    "pi_gone": "Pi 窗口刚刚关闭或切换了会话，未能定位，请重试。",
    "desktop_gone": "目标虚拟桌面已经变化，请重试。",
    "switch_unconfirmed": "Windows 尚未确认桌面已切换。",
    "unsupported_build": "当前 Windows 版本不支持本工具的虚拟桌面切换。",
}


def digest(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class Presence:
    pid: int
    instance: str
    project: str
    session: str
    label_hash: str


def presence_record(row, pid, now, creation_time):
    if not isinstance(row, dict) or row.get("version") != 1 or row.get("pid") != pid:
        return None
    ts = row.get("updatedAt")
    if not int_in(ts, now-FRESHNESS_MS, now+2000) or creation_time > ts:
        return None
    project, session, label = (row.get(key) for key in ("projectId", "sessionId", "labelHash"))
    instance = row.get("instanceId")
    if not isinstance(instance, str) or not (1 <= len(instance) <= 80):
        return None
    if not all(isinstance(value, str) and HASH_ID.fullmatch(value) for value in (project, session, label)):
        return None
    return Presence(pid, instance, project, session, label)


def live_presence():
    """Read only local heartbeat metadata. No session transcript or terminal text."""
    agent = Path(os.environ.get("PI_CODING_AGENT_DIR") or Path.home() / ".pi" / "agent")
    root = Path(os.environ.get("TOMATO_PIMESSAGE_CONFIG_DIR") or agent / "tomato-pimessage") / "presence"
    kernel = c.WinDLL("kernel32")
    open_process = bind(kernel,"OpenProcess",w.HANDLE,w.DWORD,w.BOOL,w.DWORD)
    wait = bind(kernel,"WaitForSingleObject",w.DWORD,w.HANDLE,w.DWORD)
    close = bind(kernel,"CloseHandle",w.BOOL,w.HANDLE)
    get_times = bind(kernel,"GetProcessTimes",w.BOOL,w.HANDLE,*([c.POINTER(w.FILETIME)]*4))
    now = int(time.time()*1000)
    found = []
    for path in root.glob("*.json"):
        match = PID_FILE.fullmatch(path.name)
        if not match:
            continue
        try:
            if path.is_symlink() or now - path.stat().st_mtime*1000 > FRESHNESS_MS:
                continue
            with path.open("rb") as file:
                data = file.read(8193)
            if len(data) > 8192:
                continue
            row = json.loads(data)
            if not isinstance(row, dict) or not int_in(row.get("updatedAt"), now-FRESHNESS_MS, now+2000):
                continue
        except (OSError, ValueError):
            continue
        pid = int(match[1])
        if pid > 0xFFFFFFFF:
            continue
        handle = open_process(0x101000, False, pid)  # SYNCHRONIZE | PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            continue
        try:
            times = [w.FILETIME() for _ in range(4)]
            if wait(handle, 0) != 0x102 or not get_times(handle, *(c.byref(t) for t in times)):
                continue
            start = ((times[0].dwHighDateTime << 32) + times[0].dwLowDateTime)//10000 - UNIX_EPOCH_FILETIME_MS
            record = presence_record(row, pid, now, start)
            if record is not None:
                found.append(record)
        finally:
            close(handle)
    return found


def local_match(origin, records):
    matches = [r for r in records if (r.project, r.session) == origin]
    if not matches:
        raise DesktopError("session_not_running")
    if len(matches) != 1 or sum(r.label_hash == matches[0].label_hash for r in records) != 1:
        raise DesktopError("session_ambiguous")
    return matches[0]


def resolve_target(origin, desktops, pi, read_live=live_presence):
    record = local_match(origin, read_live())
    state = desktops.snapshot()
    targets = [t for t in pi.find({item["id"] for item in state["desktops"]}) if digest(t.label) == record.label_hash]
    if not targets:
        raise DesktopError("window_unavailable")
    if len(targets) != 1:
        raise DesktopError("session_ambiguous")
    # Do not use a stale tab label after the terminal or the Pi session changes.
    if local_match(origin, read_live()) != record:
        raise DesktopError("window_unavailable")
    return replace(targets[0], strict_title=True)


def jump_message(row, *, desktops=None, pi=None):
    cached = event_origin(row)
    if not cached:
        raise DesktopError("origin_missing")
    origin = cached["projectId"], cached["sessionId"]
    backend, windows = desktops or WindowsDesktops(), pi or PiWindows()
    target = resolve_target(origin, backend, windows)
    return windows.jump(backend, target)
