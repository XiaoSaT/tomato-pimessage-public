"""Find Pi by its terminal tab title and map the host HWND to a virtual desktop."""

from contextlib import ExitStack, contextmanager
import ctypes as c
from ctypes import wintypes as w
from dataclasses import dataclass
import logging
import re
import time
from typing import Optional, Tuple

from native_desktops import DesktopError, Guid, HR, OUT_PTR, PTR, REF_GUID, check, interface, invoke, owned

VDM_CLASS = Guid.from_string("aa509086-5ca9-4c25-8f95-589d3c07b48a")
VDM_IID = Guid.from_string("a5cd92ff-29be-454c-8d04-d82879fb3f1b")
UIA_CLASS = Guid.from_string("e22ad333-b25f-460c-83d0-0581107395c9")  # CUIAutomation8
UIA_IID = Guid.from_string("34723aff-0c9d-49d0-9896-7ab52df8cd8a")  # IUIAutomation2
SELECT_ITEM_IID = Guid.from_string("a8efa66a-0fda-421a-9194-38021f3578ea")
TERMINAL = "CASCADIA_HOSTING_WINDOW_CLASS"
XAML_BRIDGES = {"Windows.UI.Composition.DesktopWindowContentBridge", "Microsoft.UI.Content.DesktopChildSiteBridge"}
HOST_CLASSES = {TERMINAL, "ConsoleWindowClass", "VirtualConsoleClass"}
PI_TITLE = re.compile(r"^(?:π|pi|pipro)(?:\s+[-–—]\s+|$)\s*(.*)$", re.IGNORECASE)


@dataclass(frozen=True)
class PiTarget:
    hwnd: int
    pid: int
    desktop: str
    title: str
    tab: Optional[Tuple[int, ...]] = None  # UIA RuntimeId, not the tab's position or title
    strict_title: bool = False  # Message jumps must still be to the matched session.

    @property
    def label(self):
        match = PI_TITLE.fullmatch(self.title)
        return (match[1] or "Pi") if match else self.title


@dataclass(frozen=True)
class PiJump:
    current: str
    tab_selected: bool
    focused: bool


class VariantValue(c.Union):
    _fields_ = [("int32", c.c_int32), ("record", PTR * 2)]


class Variant(c.Structure):
    _fields_ = [("vt", c.c_ushort), ("reserved", c.c_ushort * 3), ("value", VariantValue)]


def bind(dll, name, result, *args):
    call = getattr(dll, name)
    call.restype, call.argtypes = result, args
    return call


class PiWindows:
    def __init__(self):
        self.enum_callback = c.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
        user = c.WinDLL("user32", use_last_error=True)
        self.enum_windows = bind(user, "EnumWindows", w.BOOL, self.enum_callback, w.LPARAM)
        self.enum_children = bind(user, "EnumChildWindows", w.BOOL, w.HWND, self.enum_callback, w.LPARAM)
        self.is_visible = bind(user, "IsWindowVisible", w.BOOL, w.HWND)
        self.window_title = bind(user, "GetWindowTextW", c.c_int, w.HWND, w.LPWSTR, c.c_int)
        self.window_class = bind(user, "GetClassNameW", c.c_int, w.HWND, w.LPWSTR, c.c_int)
        self.window_pid = bind(user, "GetWindowThreadProcessId", w.DWORD, w.HWND, c.POINTER(w.DWORD))
        self.is_minimized = bind(user, "IsIconic", w.BOOL, w.HWND)
        self.show_async = bind(user, "ShowWindowAsync", w.BOOL, w.HWND, c.c_int)
        self.focus_window = bind(user, "SetForegroundWindow", w.BOOL, w.HWND)
        self.foreground = bind(user, "GetForegroundWindow", w.HWND)
        self.flash = bind(user, "FlashWindow", w.BOOL, w.HWND, w.BOOL)
        ole = c.WinDLL("ole32")
        self.initialize = bind(ole, "CoInitializeEx", HR, PTR, c.c_uint32)
        self.uninitialize = bind(ole, "CoUninitialize", None)
        self.create_instance = bind(ole, "CoCreateInstance", HR, REF_GUID, PTR, c.c_uint32, REF_GUID, OUT_PTR)
        auto = c.WinDLL("oleaut32")
        self.bstr_len = bind(auto, "SysStringLen", c.c_uint32, PTR)
        self.bstr_free = bind(auto, "SysFreeString", None, PTR)
        self.array_lower = bind(auto, "SafeArrayGetLBound", HR, PTR, c.c_uint32, c.POINTER(c.c_long))
        self.array_upper = bind(auto, "SafeArrayGetUBound", HR, PTR, c.c_uint32, c.POINTER(c.c_long))
        self.array_element = bind(auto, "SafeArrayGetElement", HR, PTR, c.POINTER(c.c_long), c.POINTER(c.c_int32))
        self.array_free = bind(auto, "SafeArrayDestroy", HR, PTR)

    @contextmanager
    def apartment(self):
        check(self.initialize(None, 0), "CoInitializeEx")
        try:
            yield
        finally:
            self.uninitialize()

    @contextmanager
    def create(self, clsid, iid):
        out = PTR()
        check(self.create_instance(c.byref(clsid), None, 1, c.byref(iid), c.byref(out)), "CoCreateInstance")
        with owned(out, "CoCreateInstance") as obj:
            yield obj

    def window_info(self, hwnd):
        # Windows reports WS_VISIBLE even on a different (DWM-cloaked) desktop.
        cls = c.create_unicode_buffer(128)
        if not self.is_visible(hwnd) or not self.window_class(hwnd, cls, len(cls)) or cls.value not in HOST_CLASSES:
            return None
        pid = w.DWORD()
        if not self.window_pid(hwnd, c.byref(pid)):
            return None
        title = c.create_unicode_buffer(4096)
        self.window_title(hwnd, title, len(title))
        return pid.value, cls.value, title.value.strip()

    def windows(self):
        handles = []

        @self.enum_callback
        def collect(hwnd, _):
            handles.append(hwnd)
            return True

        if not self.enum_windows(collect, 0):
            raise c.WinError(c.get_last_error())
        for hwnd in handles:
            if info := self.window_info(hwnd):
                yield hwnd, info

    @staticmethod
    def desktop_id(manager, hwnd):
        guid = Guid()
        check(invoke(manager, 4, HR, (w.HWND, REF_GUID), hwnd, c.byref(guid)), "GetWindowDesktopId")
        return str(guid)

    @contextmanager
    def automation(self):
        with self.create(UIA_CLASS, UIA_IID) as uia:
            # Keep an unresponsive terminal provider from stalling a refresh for seconds.
            invoke(uia, 61, HR, (w.DWORD,), 500)  # put_ConnectionTimeout
            invoke(uia, 63, HR, (w.DWORD,), 500)  # put_TransactionTimeout
            yield uia

    def tab_roots(self, hwnd):
        # The top-level UIA tree omits tabs when Terminal is on another virtual
        # desktop. Its XAML content bridge still exposes the tab strip.
        roots = []

        @self.enum_callback
        def collect(child, _):
            name = c.create_unicode_buffer(128)
            if self.window_class(child, name, len(name)) and name.value in XAML_BRIDGES:
                roots.append(child)
            return True

        self.enum_children(hwnd, collect, 0)
        return [*roots, hwnd]

    @contextmanager
    def tab_elements(self, uia, hwnd):
        variant = Variant(3)  # VT_I4
        variant.value.int32 = 50019  # UIA_TabItemControlTypeId
        with interface(uia, 6, "ElementFromHandle", (w.HWND,), (hwnd,)) as root:
            with interface(uia, 23, "CreatePropertyCondition", (c.c_int, Variant), (30003, variant)) as condition:
                with interface(root, 6, "FindAll(TabItem)", (c.c_int, PTR), (4, condition)) as items:
                    count = c.c_int()
                    check(invoke(items, 3, HR, (c.POINTER(c.c_int),), c.byref(count)), "get_Length")
                    yield (interface(items, 4, "GetElement", (c.c_int,), (i,)) for i in range(count.value))

    def tab_title(self, tab):
        raw = PTR()
        check(invoke(tab, 23, HR, (OUT_PTR,), c.byref(raw)), "get_CurrentName")
        if not raw.value:
            return ""
        try:
            return c.wstring_at(raw, self.bstr_len(raw)).strip()
        finally:
            self.bstr_free(raw)

    def tab_id(self, tab):
        array, start, end = PTR(), c.c_long(), c.c_long()
        check(invoke(tab, 4, HR, (OUT_PTR,), c.byref(array)), "GetRuntimeId")
        if not array.value:
            raise DesktopError("pi_gone")
        try:
            check(self.array_lower(array, 1, c.byref(start)), "SafeArrayGetLBound")
            check(self.array_upper(array, 1, c.byref(end)), "SafeArrayGetUBound")
            if not 1 <= end.value - start.value + 1 <= 64:
                raise DesktopError("pi_gone")
            values = []
            for index in range(start.value, end.value + 1):
                value = c.c_int32()
                check(self.array_element(array, c.byref(c.c_long(index)), c.byref(value)), "SafeArrayGetElement")
                values.append(value.value)
            return tuple(values)
        finally:
            self.array_free(array)

    def read_tabs(self, uia, hwnd):
        for root in self.tab_roots(hwnd):
            tabs = {}
            try:
                with self.tab_elements(uia, root) as elements:
                    for item in elements:
                        with item as tab:
                            name = self.tab_title(tab)
                            if PI_TITLE.fullmatch(name):
                                tabs[self.tab_id(tab)] = name
            except DesktopError:
                logging.debug("Could not read Terminal tabs", exc_info=True)
            if tabs:
                return tabs
        return {}

    def find(self, known_ids):
        results = []
        with self.apartment(), ExitStack() as stack:
            manager = stack.enter_context(self.create(VDM_CLASS, VDM_IID))
            try:
                uia = stack.enter_context(self.automation())
            except DesktopError:
                uia = None  # The active tab's window title still works.
                logging.debug("UI Automation not available", exc_info=True)
            for hwnd, (pid, cls, title) in self.windows():
                try:
                    desktop = self.desktop_id(manager, hwnd)
                except DesktopError:
                    continue  # A window can close during enumeration.
                if desktop not in known_ids:
                    continue
                tabs = self.read_tabs(uia, hwnd) if cls == TERMINAL and uia is not None else {}
                results.extend(PiTarget(hwnd, pid, desktop, name, tab) for tab, name in tabs.items())
                if PI_TITLE.fullmatch(title) and title not in tabs.values():
                    results.append(PiTarget(hwnd, pid, desktop, title))
        return results

    def find_tab(self, target, select=False):
        with self.automation() as uia:
            for root in self.tab_roots(target.hwnd):
                try:
                    with self.tab_elements(uia, root) as elements:
                        for item in elements:
                            with item as tab:
                                name = self.tab_title(tab)
                                if (not PI_TITLE.fullmatch(name) or (target.strict_title and name != target.title)
                                        or self.tab_id(tab) != target.tab):
                                    continue
                                if select:
                                    with interface(tab, 14, "GetCurrentPatternAs(SelectionItem)", (c.c_int, REF_GUID),
                                                   (10010, c.byref(SELECT_ITEM_IID))) as pattern:
                                        check(invoke(pattern, 3, HR, ()), "SelectionItem.Select")
                                return True
                except DesktopError:
                    logging.debug("Could not access Terminal tab", exc_info=True)
        return False

    def valid_host(self, target):
        info = self.window_info(target.hwnd)
        if info is None or info[0] != target.pid:
            return False
        _, cls, title = info
        return cls == TERMINAL if target.tab is not None else title == target.title != ""

    def jump(self, desktops, target):
        hwnd = target.hwnd
        with self.apartment(), self.create(VDM_CLASS, VDM_IID) as manager:
            if not self.valid_host(target):
                raise DesktopError("pi_gone")
            if target.tab is not None:
                try:
                    present = self.find_tab(target)
                except DesktopError as exc:
                    raise DesktopError("pi_gone", exc.detail) from exc
                if not present:
                    raise DesktopError("pi_gone")
            desktop = self.desktop_id(manager, hwnd)
            # The terminal may have been moved since refresh; always use its live GUID.
            current = desktops.switch_to(desktop)
            if not self.valid_host(target) or self.desktop_id(manager, hwnd) != current:
                return PiJump(current, False, False)
            if self.is_minimized(hwnd):
                self.show_async(hwnd, 9)  # SW_RESTORE
                deadline = time.monotonic() + 0.4
                while self.is_minimized(hwnd) and time.monotonic() < deadline:
                    time.sleep(0.03)
            tab_selected = target.tab is None
            if not tab_selected:
                try:
                    tab_selected = self.find_tab(target, select=True)
                except DesktopError:
                    logging.debug("Could not select Terminal tab", exc_info=True)
            if target.strict_title and not tab_selected:
                return PiJump(current, False, False)
            if not self.valid_host(target) or self.desktop_id(manager, hwnd) != current:
                return PiJump(current, False, False)
            self.focus_window(hwnd)
            # Foreground activation crosses GUI thread input queues and may be asynchronous.
            deadline = time.monotonic() + 0.25
            while self.foreground() != hwnd and time.monotonic() < deadline:
                time.sleep(0.025)
            focused = self.foreground() == hwnd
            if not focused:
                self.flash(hwnd, True)
            return PiJump(current, tab_selected, focused)
