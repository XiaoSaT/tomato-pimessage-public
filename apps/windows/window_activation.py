"""Route an inbox launch to the existing window in this Windows login session."""
from contextlib import contextmanager
import ctypes as c
from ctypes import wintypes as w
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
import time

from notify_store import MAX_SEQ, data_path

MUTEX = r"Local\TomatoPiMessage.NativeInbox.Window"
REQUEST_TTL_MS = 15000


def windows_session(pid):
    session = w.DWORD()
    fn = c.WinDLL('kernel32', use_last_error=True).ProcessIdToSessionId
    fn.argtypes, fn.restype = (w.DWORD, c.POINTER(w.DWORD)), w.BOOL
    if not fn(pid, c.byref(session)):
        raise c.WinError(c.get_last_error())
    return session.value


@contextmanager
def window_owner():
    kernel = c.WinDLL('kernel32', use_last_error=True)
    create = kernel.CreateMutexW
    create.argtypes, create.restype = (w.LPVOID, w.BOOL, w.LPCWSTR), w.HANDLE
    wait = kernel.WaitForSingleObject
    wait.argtypes, wait.restype = (w.HANDLE, w.DWORD), w.DWORD
    release = kernel.ReleaseMutex
    close = kernel.CloseHandle
    for fn in (release, close):
        fn.argtypes, fn.restype = (w.HANDLE,), w.BOOL
    mutex = create(None, False, MUTEX)
    if not mutex:
        raise c.WinError(c.get_last_error())
    owned = False
    try:
        result = wait(mutex, 0)
        owned = result in (0, 0x80)  # acquired, or recovered from a crashed window
        if not owned and result != 0x102:  # WAIT_TIMEOUT means another process owns it
            raise c.WinError(c.get_last_error())
        yield owned
    finally:
        if owned:
            release(mutex)
        close(mutex)


def allow_foreground(pid):
    try:
        if pid != os.getpid() and windows_session(pid) == windows_session(os.getpid()):
            fn = c.WinDLL('user32').AllowSetForegroundWindow
            fn.argtypes, fn.restype = (w.DWORD,), w.BOOL
            fn(pid)
    except OSError:
        pass  # The existing window can still restore and flash its taskbar entry.


def raise_window(root):
    if root.state() in ('iconic', 'withdrawn'):
        root.deiconify()
    root.lift()
    user = c.WinDLL('user32')
    ancestor = user.GetAncestor
    ancestor.argtypes, ancestor.restype = (w.HWND, w.UINT), w.HWND
    hwnd = ancestor(root.winfo_id(), 2)  # GA_ROOT: Tk's outer toplevel frame
    foreground = user.SetForegroundWindow
    foreground.argtypes, foreground.restype = (w.HWND,), w.BOOL
    if hwnd and not foreground(hwnd):
        flash = user.FlashWindow
        flash.argtypes, flash.restype = (w.HWND, w.BOOL), w.BOOL
        flash(hwnd, True)


def valid_seq(seq):
    return seq is None or type(seq) is int and 1 <= seq <= MAX_SEQ


class Activation:
    """An atomic, short-lived mailbox in the user's local app-data directory."""

    def __init__(self, directory, now=lambda: time.time_ns() // 1_000_000):
        self.directory = Path(directory)
        self.now = now
        self.owner = self.directory / 'owner.pid'
        self.request = self.directory / 'activate.json'
        self.claimed = self.directory / 'activate.claimed'

    @classmethod
    def for_session(cls):
        return cls(data_path().parent / 'window-activation' / str(windows_session(os.getpid())))

    def write(self, target, value):
        self.directory.mkdir(parents=True, exist_ok=True)
        tmp = None
        try:
            with NamedTemporaryFile(dir=self.directory, delete=False) as file:
                tmp = Path(file.name)
                file.write(value)
            os.replace(tmp, target)
        finally:
            if tmp is not None:
                tmp.unlink(missing_ok=True)

    @contextmanager
    def registered(self):
        self.write(self.owner, str(os.getpid()).encode('ascii'))
        try:
            yield
        finally:
            self.owner.unlink(missing_ok=True)

    def post(self, seq):
        if not valid_seq(seq):
            raise ValueError('invalid inbox activation')
        try:
            with self.owner.open('rb') as file:
                raw = file.read(11)
            if raw.isdigit() and 0 < int(raw) < 2**32:
                allow_foreground(int(raw))
        except OSError:
            pass  # The owner may still be starting.
        self.write(self.request, json.dumps([self.now(), seq]).encode('ascii'))

    def take(self):
        # Rename before reading so a newer click can be published concurrently.
        try:
            if not self.request.exists():
                return False, None
            self.request.replace(self.claimed)
        except OSError:
            return False, None
        try:
            with self.claimed.open('rb') as file:
                value = json.loads(file.read(129))
            if isinstance(value, list) and len(value) == 2:
                stamp, seq = value
                if type(stamp) is int and 0 <= self.now() - stamp <= REQUEST_TTL_MS and valid_seq(seq):
                    return True, seq
        except (OSError, ValueError, RecursionError):
            pass
        finally:
            try:
                self.claimed.unlink(missing_ok=True)
            except OSError:
                pass
        return False, None
