"""Things that happen to the Mac or in the calendar, worth a remark."""
import ctypes
import os
import subprocess
import time
from datetime import datetime

from AppKit import NSApplication, NSScreen
from Foundation import NSDate

from senses import _audio, _Address, _audio_u32, _fourcc, clean_title

try:
    _power = ctypes.CDLL("/System/Library/Frameworks/IOKit.framework/IOKit")
    _power.IOPSGetTimeRemainingEstimate.restype = ctypes.c_double
except (OSError, AttributeError):
    _power = None

WHERE = {"bltn": "the built-in speakers", "blue": "something wireless",
         "blea": "something wireless", "usb ": "something plugged in by USB",
         "hdmi": "a television or monitor", "dprt": "a monitor", "airp": "AirPlay"}


def on_wall_power():
    # -2 means "unlimited time remaining", in other words plugged in.
    return _power is None or _power.IOPSGetTimeRemainingEstimate() == -2.0


def output_volume():
    """0 to 1, or None if this output has no volume control."""
    if _audio is None:
        return None
    address = _Address(_fourcc("vmvc"), _fourcc("outp"), 0)
    value, size = ctypes.c_float(0), ctypes.c_uint32(4)
    err = _audio.AudioObjectGetPropertyData(
        ctypes.c_uint32(_audio_u32(1, "dOut")), ctypes.byref(address),
        ctypes.c_uint32(0), None, ctypes.byref(size), ctypes.byref(value))
    return value.value if err == 0 else None


def output_kind():
    """What sort of thing the sound comes out of; never the device's name."""
    if _audio is None:
        return None
    kind = _audio_u32(_audio_u32(1, "dOut"), "tran").to_bytes(4, "big")
    return WHERE.get(kind.decode("latin-1"), "somewhere new")


_awake = [0.0, False]                         # when last checked, and the answer


def screen_kept_awake():
    """True while something, such as a playing film, stops the screen sleeping."""
    if time.time() - _awake[0] > 60:
        try:
            out = subprocess.run(["pmset", "-g", "assertions"], capture_output=True,
                                 text=True, timeout=3).stdout
        except (OSError, subprocess.SubprocessError):
            out = ""
        _awake[:] = time.time(), any(
            line.split() == ["PreventUserIdleDisplaySleep", "1"]
            for line in out.splitlines())
    return _awake[1]


class MacWatcher:
    """Compares the Mac with a moment ago. Call `look` every couple of seconds."""

    def __init__(self):
        self.before, self.loudness, self.looked = None, None, time.time()

    @staticmethod
    def snapshot():
        style = NSApplication.sharedApplication().effectiveAppearance().name()
        try:
            disks = len(os.listdir("/Volumes"))
        except OSError:
            disks = 0
        return {"power": on_wall_power(), "sound": output_kind(),
                "screens": len(NSScreen.screens()), "disks": disks,
                "dark": "Dark" in str(style), "volume": output_volume()}

    def look(self, now=None, state=None):
        """The most interesting change as (event, detail), or None."""
        now = time.time() if now is None else now
        state = state or self.snapshot()
        gap, self.looked = now - self.looked, now
        old, self.before = self.before, state
        if old is None:
            self.loudness = state["volume"]
            return None
        if gap > 90:                                   # the timers were asleep too
            self.loudness = state["volume"]
            return "mac_woke", None
        if state["power"] != old["power"]:
            return ("plugged_in" if state["power"] else "unplugged"), None
        if state["screens"] != old["screens"]:
            return ("screen_added" if state["screens"] > old["screens"]
                    else "screen_removed"), None
        if state["sound"] != old["sound"]:
            self.loudness = state["volume"]
            return "sound_moved", state["sound"]
        if state["disks"] > old["disks"]:
            return "disk_added", None
        if state["dark"] != old["dark"]:
            return ("went_dark" if state["dark"] else "went_light"), None
        loud = state["volume"]
        if loud is None or self.loudness is None:
            self.loudness = loud
        elif loud == old["volume"] and abs(loud - self.loudness) >= 0.25:   # settled
            louder, self.loudness = loud > self.loudness, loud
            return ("volume_up" if louder else "volume_down"), None
        return None


class Diary:
    """Announces calendar events shortly before they start."""

    def __init__(self, config):
        self.config = config
        settings = config.get("calendar") or {}
        self.minutes = settings.get("minutes_before", 5)
        self.told, self.checked, self.store = set(), 0, None
        if not settings.get("enabled", True):
            return
        import EventKit
        self.kit = EventKit
        status = EventKit.EKEventStore.authorizationStatusForEntityType_(
            EventKit.EKEntityTypeEvent)
        # macOS may shut down a program that asks for the calendar without being
        # an app that says why, so only ask when started as Blorp.app.
        if status == 0 and os.environ.get("BUBBLE_APP"):
            self.store = EventKit.EKEventStore.alloc().init()
            self.store.requestFullAccessToEventsWithCompletion_(lambda ok, err: None)
        elif status == 3:
            self.store = EventKit.EKEventStore.alloc().init()

    def upcoming(self):
        """[(key, title, start time)] for events starting soon."""
        if self.store is None or self.kit.EKEventStore.authorizationStatusForEntityType_(
                self.kit.EKEntityTypeEvent) != 3:
            return []
        soon = self.store.predicateForEventsWithStartDate_endDate_calendars_(
            NSDate.date(), NSDate.dateWithTimeIntervalSinceNow_(self.minutes * 60), None)
        return [(f"{e.eventIdentifier()}{e.startDate()}", str(e.title() or ""),
                 e.startDate().timeIntervalSince1970())
                for e in self.store.eventsMatchingPredicate_(soon) or []
                if not e.isAllDay()]

    def look(self, now=None):
        """The detail of a "meeting_soon" event, or None. Checks twice a minute."""
        now = time.time() if now is None else now
        if now - self.checked < 30:
            return None
        self.checked = now
        for key, title, start in self.upcoming():
            if key in self.told or start < now:
                continue
            self.told.add(key)
            name = clean_title("", title, self.config) or "something private"
            clock = datetime.fromtimestamp(start).strftime("%-I:%M %p")
            minutes = max(1, round((start - now) / 60))
            plural = "" if minutes == 1 else "s"
            return f"{name}, in {minutes} minute{plural}, at {clock}"
        return None
