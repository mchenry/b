"""What the bubble can notice. No screenshots, keystrokes, or message text."""
import ctypes
import json
import math
import os
import re
import struct
import subprocess
import threading
import time
import urllib.parse
import urllib.request
from collections import deque
from datetime import datetime

import CoreLocation
import objc
import Quartz
from AppKit import NSEvent, NSRunningApplication, NSWorkspace
from ApplicationServices import (
    AXIsProcessTrusted, AXUIElementCopyAttributeValue,
    AXUIElementCreateApplication, AXUIElementSetMessagingTimeout)
from Foundation import NSDistributedNotificationCenter, NSObject

import almanac

WEATHER_CODES = {
    0: "clear", 1: "mostly clear", 2: "partly cloudy", 3: "overcast", 45: "fog",
    48: "freezing fog", 51: "light drizzle", 53: "drizzle", 55: "heavy drizzle",
    56: "freezing drizzle", 57: "freezing drizzle", 61: "light rain", 63: "rain",
    65: "heavy rain", 66: "freezing rain", 67: "freezing rain", 71: "light snow",
    73: "snow", 75: "heavy snow", 77: "snow grains", 80: "showers", 81: "showers",
    82: "violent showers", 85: "snow showers", 86: "heavy snow showers",
    95: "thunderstorm", 96: "thunderstorm with hail", 99: "thunderstorm with hail"}


def _ax(element, attribute):
    err, value = AXUIElementCopyAttributeValue(element, attribute, None)
    return value if err == 0 else None


def clean_title(app, title, config):
    """The title if it is allowed to leave this module, otherwise None."""
    if not title:
        return None
    low = title.lower()
    if app.lower() in {a.lower() for a in config.get("private_titles") or []}:
        return None
    if any(w.lower() in low for w in config.get("private_words") or []):
        return None
    title = re.sub(r"\S+@\S+", "(address)", title)
    title = re.sub(r"\d{5,}", "(number)", title)
    return title[:120]


def match_app(text, known):
    """The known app name that a notification banner starts with, or None.
    Banner text also holds the message, so nothing else is ever returned."""
    low = (text or "").lower()
    hits = [k for k in known
            if low.startswith(k.lower()) and not low[len(k):len(k) + 1].isalnum()]
    return max(hits, key=len) if hits else None


# --- microphone in use (CoreAudio) --------------------------------------------
class _Address(ctypes.Structure):
    _fields_ = [("selector", ctypes.c_uint32), ("scope", ctypes.c_uint32),
                ("element", ctypes.c_uint32)]


def _fourcc(code):
    return int.from_bytes(code.encode(), "big")


try:
    _audio = ctypes.CDLL(
        "/System/Library/Frameworks/CoreAudio.framework/CoreAudio")
except OSError:
    _audio = None


def _audio_u32(obj, selector):
    address = _Address(_fourcc(selector), _fourcc("glob"), 0)
    value, size = ctypes.c_uint32(0), ctypes.c_uint32(4)
    err = _audio.AudioObjectGetPropertyData(
        ctypes.c_uint32(obj), ctypes.byref(address), ctypes.c_uint32(0), None,
        ctypes.byref(size), ctypes.byref(value))
    return value.value if err == 0 else 0


def mic_in_use():
    if _audio is None:
        return False
    device = _audio_u32(1, "dIn ")          # default input device
    return bool(device and _audio_u32(device, "gone"))   # running somewhere


class SongListener(NSObject):
    """Hears the "now playing" announcements Music and Spotify broadcast. They
    come only when a song starts or stops, so the first may take a while."""

    @objc.python_method
    def begin(self):
        self.song = None
        center = NSDistributedNotificationCenter.defaultCenter()
        for name in ("com.apple.Music.playerInfo",
                     "com.spotify.client.PlaybackStateChanged"):
            center.addObserver_selector_name_object_(self, "changed:", name, None)
        return self

    def changed_(self, note):
        info = note.userInfo() or {}
        title, artist = info.get("Name"), info.get("Artist")
        if title and info.get("Player State") == "Playing":
            self.song = (f"{title} by {artist}" if artist else str(title))[:100]
        else:
            self.song = None


def days_since_restart():
    size, raw = ctypes.c_size_t(16), ctypes.create_string_buffer(16)
    if ctypes.CDLL(None).sysctlbyname(b"kern.boottime", raw, ctypes.byref(size),
                                      None, ctypes.c_size_t(0)):
        return None
    return int((time.time() - struct.unpack_from("q", raw.raw)[0]) / 86400)


class Locator(NSObject):
    """Approximate position from macOS Location Services. Create it on the main
    thread. `spot` is (latitude, longitude) rounded to about 10 km, or None."""

    @objc.python_method
    def begin(self, on_fix):
        self.on_fix, self.spot, self.asked = on_fix, None, 0
        self.manager = CoreLocation.CLLocationManager.alloc().init()
        self.manager.setDelegate_(self)
        self.manager.setDesiredAccuracy_(3000)
        self.manager.requestWhenInUseAuthorization()
        self.refresh()
        return self

    @objc.python_method
    def refresh(self):
        """Ask again every half hour, since laptops travel."""
        if time.time() - self.asked > 1800:
            self.asked = time.time()
            self.manager.startUpdatingLocation()

    def locationManager_didUpdateLocations_(self, manager, places):
        manager.stopUpdatingLocation()
        where = places[-1].coordinate()
        spot = (round(where.latitude, 1), round(where.longitude, 1))
        if spot != self.spot:
            self.spot = spot
            self.on_fix()

    def locationManagerDidChangeAuthorization_(self, manager):
        if manager.authorizationStatus() >= 3:           # just allowed
            manager.startUpdatingLocation()

    def locationManager_didFailWithError_(self, manager, error):
        # Code 0 is "not found yet"; code 1 is "not allowed (yet)".
        if error.code() == 1 and manager.authorizationStatus() == 2:
            print("location is turned off for Python, so there is no weather")


class Senses:
    def __init__(self, config):
        self.config = config
        self.on = config.get("senses") or {}
        self.app, self.app_since = None, time.time()
        self.switches = deque()
        self.weather = None
        self.sun = None
        self.songs = (SongListener.alloc().init().begin()
                      if self.on.get("song", True) else None)
        self.battery = None
        self.seen_banners = set()
        self.known_apps = self._installed_apps()
        self.pointer_at, self.pointer_moves = None, deque(maxlen=15)
        self.key_counts = deque(maxlen=15)
        self.check_now = threading.Event()
        self.locator = None
        if (self.on.get("weather", True)
                and str(config.get("location") or "").lower() == "auto"):
            self.locator = Locator.alloc().init().begin(self.check_now.set)
        threading.Thread(target=self._slow_loop, daemon=True).start()

    @staticmethod
    def _installed_apps():
        names = set()
        for folder in ("/Applications", "/System/Applications",
                       "/System/Applications/Utilities",
                       os.path.expanduser("~/Applications")):
            if os.path.isdir(folder):
                names |= {n[:-4] for n in os.listdir(folder) if n.endswith(".app")}
        return names

    def ignored(self, app):
        return (app or "").lower() in {
            a.lower() for a in self.config.get("ignore_apps") or []}

    # -- slow senses, off the main thread --
    def _slow_loop(self):
        while True:
            if self.on.get("battery", True):
                self.battery = self._read_battery()
            place = self.locator.spot if self.locator else self.config.get("location")
            if self.on.get("weather", True) and place:
                try:
                    report = self._read_weather(place)
                    self.sun = report.pop("sun", None)
                    self.weather = report
                except Exception as e:
                    print(f"weather unavailable: {e}")
            self.check_now.wait(600)
            self.check_now.clear()

    @staticmethod
    def _read_battery():
        try:
            out = subprocess.run(["pmset", "-g", "batt"], capture_output=True,
                                 text=True, timeout=5).stdout
        except Exception:
            return None
        level = re.search(r"(\d+)%", out)
        if not level:
            return None
        return {"percent": int(level[1]), "plugged_in": "AC Power" in out}

    @staticmethod
    def _read_weather(place):
        """`place` is "City, Region" or a (latitude, longitude) pair."""
        def get(url, **query):
            with urllib.request.urlopen(
                    url + "?" + urllib.parse.urlencode(query), timeout=10) as r:
                return json.load(r)
        if isinstance(place, tuple):
            latitude, longitude = place
        else:
            city, _, region = (p.strip() for p in place.partition(","))
            found = get("https://geocoding-api.open-meteo.com/v1/search",
                        name=city, count=10).get("results") or []
            if not found:
                raise ValueError(f"no such place: {place}")
            spot = next((f for f in found if region and region.lower() in
                         (f.get("admin1", "").lower(), f.get("country", "").lower())),
                        found[0])
            latitude, longitude = spot["latitude"], spot["longitude"]
        report = get("https://api.open-meteo.com/v1/forecast",
                     latitude=latitude, longitude=longitude,
                     current="temperature_2m,weather_code,wind_speed_10m",
                     daily="sunrise,sunset", timezone="auto", forecast_days=1,
                     temperature_unit="fahrenheit", wind_speed_unit="mph")
        now, day = report["current"], report["daily"]

        def clock(stamp):
            return datetime.fromisoformat(stamp).strftime("%-I:%M %p")
        return {"sky": WEATHER_CODES.get(now["weather_code"], "strange"),
                "temperature_f": round(now["temperature_2m"]),
                "wind_mph": round(now["wind_speed_10m"]),
                "sun": {"sunrise": clock(day["sunrise"][0]),
                        "sunset": clock(day["sunset"][0])}}

    # -- quick senses, called on the main thread --
    @staticmethod
    def idle_seconds():
        return Quartz.CGEventSourceSecondsSinceLastEventType(
            Quartz.kCGEventSourceStateHIDSystemState, Quartz.kCGAnyInputEventType)

    def _title(self, running):
        if not AXIsProcessTrusted():
            return None
        element = AXUIElementCreateApplication(running.processIdentifier())
        AXUIElementSetMessagingTimeout(element, 0.3)
        window = _ax(element, "AXFocusedWindow")
        title = _ax(window, "AXTitle") if window is not None else None
        return clean_title(running.localizedName() or "", str(title or ""),
                           self.config)

    def new_notification(self):
        """App name for a banner that just appeared ("an app" if unsure)."""
        if not self.on.get("notifications", True) or not AXIsProcessTrusted():
            return None
        centers = NSRunningApplication.runningApplicationsWithBundleIdentifier_(
            "com.apple.notificationcenterui")
        if not centers:
            return None
        root = AXUIElementCreateApplication(centers[0].processIdentifier())
        AXUIElementSetMessagingTimeout(root, 0.3)
        banners, todo, looked = {}, [root], 0
        while todo and looked < 80:
            node = todo.pop()
            looked += 1
            if _ax(node, "AXSubrole") in ("AXNotificationCenterBanner",
                                          "AXNotificationCenterAlert"):
                text = str(_ax(node, "AXDescription") or "")
                banners[hash(text)] = match_app(text, self.known_apps)
            else:
                todo.extend(_ax(node, "AXChildren") or [])
        fresh = [app for key, app in banners.items()
                 if key not in self.seen_banners]
        self.seen_banners = set(banners)
        fresh = [app for app in fresh if not self.ignored(app)]
        return (fresh[0] or "an app") if fresh else None

    def pointer_mood(self):
        """How lively the pointer has been for half a minute. Only distances are
        kept, never where it was or what it clicked."""
        p = NSEvent.mouseLocation()
        if self.pointer_at:
            self.pointer_moves.append(math.dist(self.pointer_at, (p.x, p.y)))
        self.pointer_at = p.x, p.y
        if len(self.pointer_moves) < 5:
            return None
        average = sum(self.pointer_moves) / len(self.pointer_moves)
        return ("sitting perfectly still" if average < 3 else
                "wandering about" if average < 350 else "racing around wildly")

    def typing_mood(self):
        """How fast keys are being pressed. macOS supplies a running count of key
        presses; which keys they were is not available here."""
        self.key_counts.append((time.time(), Quartz.CGEventSourceCounterForEventType(
            Quartz.kCGEventSourceStateHIDSystemState, Quartz.kCGEventKeyDown)))
        (t0, n0), (t1, n1) = self.key_counts[0], self.key_counts[-1]
        if t1 - t0 < 20:
            return None
        rate = (n1 - n0) / (t1 - t0)
        return ("furiously" if rate >= 5 else "steadily" if rate > 0.3 else "not at all")

    def look(self):
        """Update the app timers and return the facts allowed by config."""
        now = time.time()
        if self.locator:
            self.locator.refresh()
        running = NSWorkspace.sharedWorkspace().frontmostApplication()
        app = str(running.localizedName() or "") if running else ""
        if app and app != self.app:
            if self.app is not None:
                self.switches.append(now)
            self.app, self.app_since = app, now
        while self.switches and now - self.switches[0] > 120:
            self.switches.popleft()

        facts = {}
        hidden = self.ignored(app)
        if app and not hidden and self.on.get("app", True):
            facts["app"] = app
        if app and not hidden and self.on.get("window_title", True):
            title = self._title(running)
            if title:
                facts["window_title"] = title
        if self.on.get("time", True):
            facts["time"] = datetime.now().strftime("%A %B %-d, %-I:%M %p")
        if self.on.get("activity", True):
            facts["minutes_in_this_app"] = int((now - self.app_since) / 60)
            facts["app_switches_last_2_min"] = len(self.switches)
        if self.battery and self.on.get("battery", True):
            facts["battery"] = self.battery
        if self.weather and self.on.get("weather", True):
            facts["weather"] = self.weather
        today = almanac.special_day(datetime.now().date())
        if today and self.on.get("special_days", True):
            facts["today_is"] = today
        if self.on.get("sky", True):
            facts["moon"] = almanac.moon()
            facts.update(self.sun or {})
        pointer = self.pointer_mood() if self.on.get("pointer", True) else None
        if pointer:
            facts["mouse_pointer"] = pointer
        typing = self.typing_mood() if self.on.get("typing", True) else None
        if typing:
            facts["typing"] = typing
        if self.songs and self.songs.song:
            facts["song_playing"] = self.songs.song
        if self.on.get("computer", True):
            facts["open_apps"] = sum(
                a.activationPolicy() == 0
                for a in NSWorkspace.sharedWorkspace().runningApplications())
            up = days_since_restart()
            if up:
                facts["days_since_restart"] = up
        return facts
