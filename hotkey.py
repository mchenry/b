"""System-wide keyboard shortcuts (Carbon hot keys; they need no permission).

macOS hands us only these combinations, never any other keystroke. While one is
registered, other apps do not receive it."""
import ctypes
from ctypes import POINTER, byref, c_int32, c_uint32, c_ulong, c_void_p

KEYS = dict(a=0, s=1, d=2, f=3, h=4, g=5, z=6, x=7, c=8, v=9, b=11, q=12, w=13,
            e=14, r=15, y=16, t=17, o=31, u=32, i=34, p=35, l=37, j=38, k=40,
            n=45, m=46, space=49)
MODIFIERS = dict(cmd=0x100, command=0x100, shift=0x200, option=0x800, alt=0x800,
                 ctrl=0x1000, control=0x1000)


def parse(combo):
    """"ctrl+cmd+b" -> (key code, modifier mask)."""
    *mods, key = [p.strip().lower() for p in str(combo).split("+")]
    if key not in KEYS or not mods or any(m not in MODIFIERS for m in mods):
        raise ValueError(f"unknown shortcut {combo!r}; try something like ctrl+cmd+b")
    mask = 0
    for m in mods:
        mask |= MODIFIERS[m]
    return KEYS[key], mask


class EventType(ctypes.Structure):
    _fields_ = [("kind_class", c_uint32), ("kind", c_uint32)]


class HotKeyID(ctypes.Structure):
    _fields_ = [("signature", c_uint32), ("id", c_uint32)]


_Handler = ctypes.CFUNCTYPE(c_int32, c_void_p, c_void_p, c_void_p)


def four(code):
    return int.from_bytes(code, "big")


KEYBOARD, PRESSED, RELEASED = four(b"keyb"), 5, 6
DIRECT, HOTKEY_ID = four(b"----"), four(b"hkid")


class HotKeys:
    """All of the bubble's shortcuts. Keep a reference for as long as they live."""

    def __init__(self):
        self.actions = {}                            # id -> (press, release)
        self.carbon = lib = ctypes.CDLL(
            "/System/Library/Frameworks/Carbon.framework/Carbon")
        lib.GetApplicationEventTarget.restype = c_void_p
        lib.InstallEventHandler.argtypes = [
            c_void_p, _Handler, c_ulong, POINTER(EventType), c_void_p, c_void_p]
        lib.RegisterEventHotKey.argtypes = [
            c_uint32, c_uint32, HotKeyID, c_void_p, c_uint32, POINTER(c_void_p)]
        lib.GetEventParameter.argtypes = [
            c_void_p, c_uint32, c_uint32, c_void_p, c_ulong, c_void_p, c_void_p]
        lib.GetEventKind.argtypes = [c_void_p]
        lib.GetEventKind.restype = c_uint32
        self.handler = _Handler(self._happened)      # must not be collected
        self.target = lib.GetApplicationEventTarget()
        kinds = (EventType * 2)(EventType(KEYBOARD, PRESSED),
                                EventType(KEYBOARD, RELEASED))
        if lib.InstallEventHandler(self.target, self.handler, 2, kinds, None, None):
            raise OSError("macOS refused to listen for shortcuts")

    def _happened(self, _next, event, _data):
        which = HotKeyID()
        self.carbon.GetEventParameter(event, DIRECT, HOTKEY_ID, None,
                                      ctypes.sizeof(which), None, byref(which))
        press, release = self.actions.get(which.id, (None, None))
        action = press if self.carbon.GetEventKind(event) == PRESSED else release
        if action:
            action()
        return 0

    def add(self, combo, press, release=None):
        code, mask = parse(combo)
        number, ref = len(self.actions) + 1, c_void_p()
        err = self.carbon.RegisterEventHotKey(
            code, mask, HotKeyID(four(b"bubl"), number), self.target, 0, byref(ref))
        if err:
            raise OSError(f"macOS refused the shortcut {combo} (error {err})")
        self.actions[number] = press, release
        return number
