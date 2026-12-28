"""One system-wide keyboard shortcut (Carbon hot key; needs no permission).

macOS hands us only this combination, never any other keystroke. While it is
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


class _EventType(ctypes.Structure):
    _fields_ = [("kind_class", c_uint32), ("kind", c_uint32)]


class _HotKeyID(ctypes.Structure):
    _fields_ = [("signature", c_uint32), ("id", c_uint32)]


_Handler = ctypes.CFUNCTYPE(c_int32, c_void_p, c_void_p, c_void_p)
KEYBOARD, PRESSED = int.from_bytes(b"keyb", "big"), 5


class HotKey:
    """Keep a reference to this object for as long as the shortcut should live."""

    def __init__(self, combo, action):
        code, mask = parse(combo)
        self.carbon = lib = ctypes.CDLL(
            "/System/Library/Frameworks/Carbon.framework/Carbon")
        lib.GetApplicationEventTarget.restype = c_void_p
        lib.InstallEventHandler.argtypes = [
            c_void_p, _Handler, c_ulong, POINTER(_EventType), c_void_p, c_void_p]
        lib.RegisterEventHotKey.argtypes = [
            c_uint32, c_uint32, _HotKeyID, c_void_p, c_uint32, POINTER(c_void_p)]

        def pressed(_next, _event, _data):
            action()
            return 0
        self.handler = _Handler(pressed)             # must not be collected
        self.target, self.ref = lib.GetApplicationEventTarget(), c_void_p()
        err = lib.InstallEventHandler(
            self.target, self.handler, 1, byref(_EventType(KEYBOARD, PRESSED)),
            None, None)
        err = err or lib.RegisterEventHotKey(
            code, mask, _HotKeyID(int.from_bytes(b"bubl", "big"), 1),
            self.target, 0, byref(self.ref))
        if err:
            raise OSError(f"macOS refused the shortcut {combo} (error {err})")
