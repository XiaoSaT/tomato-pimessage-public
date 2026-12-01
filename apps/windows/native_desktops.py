"""Minimal desktop COM binding for Windows 11 25H2 (build 26200).

Interface IDs and slot order cross-checked against Ciantic/VirtualDesktopAccessor
(src/interfaces.rs). The desktop service is undocumented; do not use at an
unknown Windows build or fall back to a different interface with these slots.
"""

from contextlib import contextmanager
import ctypes as c
import sys
import time
import uuid


PTR = c.c_void_p
OUT_PTR = c.POINTER(PTR)
HR = c.c_int32
UINT = c.c_uint32


class Guid(c.Structure):
    _fields_ = [("data1", c.c_uint32), ("data2", c.c_uint16), ("data3", c.c_uint16), ("data4", c.c_ubyte * 8)]

    @classmethod
    def from_string(cls, value):
        return cls.from_buffer_copy(uuid.UUID(value).bytes_le)

    def __str__(self):
        return str(uuid.UUID(bytes_le=bytes(self)))


REF_GUID = c.POINTER(Guid)
IMMERSIVE_SHELL = Guid.from_string("c2f03a33-21f5-47fa-b4bb-156362a2f239")
SERVICE_PROVIDER = Guid.from_string("6d5140c1-7436-11ce-8034-00aa006009fa")
DESKTOP_SERVICE = Guid.from_string("c5e0cdca-7b6e-41b2-9fc4-d93975cc467b")
DESKTOP_MANAGER = Guid.from_string("53f5ca0b-158f-4124-900c-057158060b27")
DESKTOP_IID = Guid.from_string("3f07f4be-b107-441a-af0f-39d82529072c")


class DesktopError(Exception):
    def __init__(self, code, detail=""):
        super().__init__(detail or code)
        self.code = code
        self.detail = detail


def check(result, operation):
    if result < 0:
        raise DesktopError("native_error", f"{operation}: 0x{result & 0xFFFFFFFF:08X}")


def invoke(obj, slot, result_type, arg_types, *args):
    vtable = c.cast(obj, c.POINTER(c.POINTER(PTR)))[0]
    return c.WINFUNCTYPE(result_type, PTR, *arg_types)(vtable[slot])(obj, *args)


@contextmanager
def owned(out, operation):
    if not out.value:
        raise DesktopError("native_error", f"{operation}: null interface")
    try:
        yield out
    finally:
        invoke(out, 2, UINT, ())  # IUnknown::Release


@contextmanager
def interface(obj, slot, operation, input_types=(), inputs=()):
    out = PTR()
    check(invoke(obj, slot, HR, (*input_types, OUT_PTR), *inputs, c.byref(out)), operation)
    with owned(out, operation):
        yield out


class WindowsDesktops:
    def __init__(self):
        build = sys.getwindowsversion().build if sys.platform == "win32" else 0
        if build != 26200:
            raise DesktopError("unsupported_build", f"Windows build {build}; expected 26200 (Windows 11 25H2)")
        ole = c.WinDLL("ole32")
        self.initialize = ole.CoInitializeEx
        self.initialize.argtypes = [PTR, UINT]
        self.initialize.restype = HR
        self.uninitialize = ole.CoUninitialize
        self.uninitialize.argtypes = []
        self.uninitialize.restype = None
        self.create_instance = ole.CoCreateInstance
        self.create_instance.argtypes = [REF_GUID, PTR, UINT, REF_GUID, OUT_PTR]
        self.create_instance.restype = HR
        strings = c.WinDLL("combase")
        self.string_buffer = strings.WindowsGetStringRawBuffer
        self.string_buffer.argtypes = [PTR, c.POINTER(UINT)]
        self.string_buffer.restype = PTR
        self.delete_string = strings.WindowsDeleteString
        self.delete_string.argtypes = [PTR]
        self.delete_string.restype = HR

    @contextmanager
    def manager(self):
        # COM interfaces belong to the request thread; don't share their pointers.
        check(self.initialize(None, 0), "CoInitializeEx")  # COINIT_MULTITHREADED
        try:
            provider = PTR()
            check(self.create_instance(c.byref(IMMERSIVE_SHELL), None, 4, c.byref(SERVICE_PROVIDER), c.byref(provider)),
                  "CoCreateInstance(ImmersiveShell)")  # CLSCTX_LOCAL_SERVER
            with owned(provider, "ImmersiveShell") as shell:
                with interface(shell, 3, "QueryService(VirtualDesktopManagerInternal)",
                               (REF_GUID, REF_GUID), (c.byref(DESKTOP_SERVICE), c.byref(DESKTOP_MANAGER))) as manager:
                    yield manager
        finally:
            self.uninitialize()

    @staticmethod
    def desktop_id(desktop):
        result = Guid()
        check(invoke(desktop, 4, HR, (REF_GUID,), c.byref(result)), "IVirtualDesktop.GetId")
        return str(result)

    def desktop_name(self, desktop):
        value = PTR()
        status = invoke(desktop, 5, HR, (OUT_PTR,), c.byref(value))
        try:
            if status < 0 or not value.value:
                return ""
            length = UINT()
            raw = self.string_buffer(value, c.byref(length))
            return c.wstring_at(raw, length.value) if raw and length.value else ""
        finally:
            if value.value:
                self.delete_string(value)

    def current(self, manager):
        with interface(manager, 6, "GetCurrentDesktop") as desktop:
            return self.desktop_id(desktop)

    @staticmethod
    def count(array):
        count = UINT()
        check(invoke(array, 3, HR, (c.POINTER(UINT),), c.byref(count)), "IObjectArray.GetCount")
        return count.value

    @staticmethod
    def item(array, index):
        return interface(array, 4, "IObjectArray.GetAt", (UINT, REF_GUID), (index, c.byref(DESKTOP_IID)))

    def snapshot(self):
        desks = []
        with self.manager() as manager:
            with interface(manager, 7, "GetDesktops") as array:
                for index in range(self.count(array)):
                    with self.item(array, index) as desktop:
                        desks.append({"id": self.desktop_id(desktop), "name": self.desktop_name(desktop)})
            current = self.current(manager)
        return {"desktops": desks, "current": current}

    def switch_to(self, target):
        with self.manager() as manager:
            if self.current(manager) == target:
                return target
            # Resolve the GUID in a fresh desktop list. A stale card must never
            # jump to a different desktop now occupying its old ordinal.
            with interface(manager, 7, "GetDesktops") as array:
                for index in range(self.count(array)):
                    with self.item(array, index) as desktop:
                        if self.desktop_id(desktop) == target:
                            check(invoke(manager, 9, HR, (PTR,), desktop), "SwitchDesktop")
                            break
                else:
                    raise DesktopError("desktop_gone")
            deadline = time.monotonic() + 1.2
            while True:
                if self.current(manager) == target:
                    return target
                if time.monotonic() >= deadline:
                    raise DesktopError("switch_unconfirmed")
                time.sleep(0.05)
