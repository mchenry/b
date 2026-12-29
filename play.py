"""Physical play: being thrown, sitting on windows, and hide and seek.

Each game has step(dt), which returns the new centre of the bubble, and `done`.
Coordinates are macOS screen points with the origin at the bottom left."""
import math
import random

import Quartz


class Throw:
    """Flies, falls and bounces inside `box` (min x, min y, max x, max y)."""

    def __init__(self, start, velocity, box, gravity=700):
        self.x, self.y = start
        speed = math.hypot(*velocity)
        limit = min(1.0, 2600 / max(speed, 1))        # keep it visible
        self.vx, self.vy = velocity[0] * limit, velocity[1] * limit
        self.box, self.gravity = box, gravity
        self.bounces, self.bumped = 0, False
        self.fell = False                      # off a window, not thrown
        self.t, self.done = 0.0, False

    def step(self, dt):
        self.t += dt
        self.bumped = False
        self.vy -= self.gravity * dt
        self.vx *= 1 - 0.25 * dt
        self.x += self.vx * dt
        self.y += self.vy * dt
        x0, y0, x1, y1 = self.box
        if not x0 <= self.x <= x1:
            self.x = min(max(self.x, x0), x1)
            self.vx *= -0.8
            self._bump(abs(self.vx))
        if not y0 <= self.y <= y1:
            floor = self.y < y0
            self.y = min(max(self.y, y0), y1)
            self.vy *= -0.72
            self._bump(abs(self.vy))
            if floor:
                self.vx *= 0.85
                if abs(self.vy) < 70:
                    self.vy = 0.0
                    self.done = abs(self.vx) < 40
        self.done = self.done or self.t > 9
        return self.x, self.y

    def _bump(self, speed):
        if speed > 90:
            self.bounces += 1
            self.bumped = True


def window_frame(number, primary_height):
    """(x, bottom, width, height) of a window, or None once it is gone. Reads
    only the position: never the title or contents."""
    found = Quartz.CGWindowListCopyWindowInfo(
        Quartz.kCGWindowListOptionIncludingWindow, number) or []
    if not found or not found[0].get("kCGWindowIsOnscreen"):
        return None
    b = found[0]["kCGWindowBounds"]
    return b["X"], primary_height - b["Y"] - b["Height"], b["Width"], b["Height"]


def front_window(pid):
    """The number of an app's frontmost ordinary window, or None."""
    options = (Quartz.kCGWindowListOptionOnScreenOnly
               | Quartz.kCGWindowListExcludeDesktopElements)
    for w in Quartz.CGWindowListCopyWindowInfo(options, 0) or []:
        b = w.get("kCGWindowBounds") or {}
        if (w.get("kCGWindowOwnerPID") == pid and w.get("kCGWindowLayer") == 0
                and b.get("Width", 0) > 300 and b.get("Height", 0) > 150):
            return w["kCGWindowNumber"]
    return None


class Perch:
    """Sits on a window's top edge and rides along. `frame` is a function giving
    the window's (x, bottom, width, height), or None once it has gone."""

    def __init__(self, start, frame, radius, ceiling, seconds=40):
        self.x, self.y = start
        self.frame, self.radius, self.ceiling = frame, radius, ceiling
        self.left, self.along = seconds, random.uniform(0.45, 0.85)
        self.seated = self.fell = self.done = False

    def step(self, dt):
        window = self.frame()
        if window is None:
            self.fell = self.done = True
            return self.x, self.y
        x, bottom, w, h = window
        # With no room above the window, sit a little way down its top edge.
        tx = x + w * self.along
        ty = min(bottom + h + self.radius - 5, self.ceiling - self.radius)
        away = math.dist((tx, ty), (self.x, self.y))
        if self.seated:
            part = min(1.0, 14 * dt)                   # cling, with a slight lag
            self.left -= dt
            self.done = self.left <= 0
        else:
            part = min(1.0, max(260, away * 2.2) * dt / max(away, 1e-6))
            self.seated = away < 6
        self.x += (tx - self.x) * part
        self.y += (ty - self.y) * part
        return self.x, self.y


class Peek:
    """Hide and seek along the edges of `screen` (min x, min y, max x, max y).
    He ducks when the pointer comes near; call `find` if he is clicked."""

    def __init__(self, screen, radius, rounds=5):
        self.screen, self.radius, self.rounds = screen, radius, rounds
        self.out, self.state, self.wait = 0.0, "hidden", 0.6
        self.pointer = (-1e6, -1e6)
        self.found = self.done = False
        self.choose()
        self.x, self.y = self.place()

    def choose(self):
        x0, y0, x1, y1 = self.screen
        self.edge = random.choice(("left", "right", "bottom"))
        self.along = (random.uniform(x0 + 150, x1 - 150) if self.edge == "bottom"
                      else random.uniform(y0 + 150, y1 - 250))

    def place(self):
        """Fully hidden at out = 0, about two thirds showing at out = 1."""
        x0, y0, x1, _ = self.screen
        depth = -(self.radius + 14) + self.out * (self.radius * 1.35 + 14)
        return {"left": (x0 + depth, self.along), "right": (x1 - depth, self.along),
                "bottom": (self.along, y0 + depth)}[self.edge]

    def find(self):
        self.found = self.done = True

    def step(self, dt):
        self.wait -= dt
        near = math.dist(self.pointer, (self.x, self.y)) < 150
        if self.state == "hidden":
            self.out = max(0.0, self.out - 5 * dt)
            if self.wait <= 0 and self.out == 0:
                if self.rounds == 0:
                    self.done = True
                else:
                    self.rounds -= 1
                    self.choose()
                    self.state, self.wait = "peeking", random.uniform(3, 5)
        else:
            if self.state == "peeking":
                self.out = min(1.0, self.out + 1.6 * dt)
            if near and self.state == "peeking" and self.out > 0.3:
                self.state, self.wait = "spotted", 0.45     # a moment to click him
            elif self.wait <= 0:
                self.state, self.wait = "hidden", random.uniform(0.8, 2)
        self.x, self.y = self.place()
        return self.x, self.y


class Petting:
    """Tells stroking and tickling from the pointer just passing over."""

    def __init__(self):
        self.last, self.rubbed, self.seconds = None, 0.0, 0.0

    def feel(self, dt, pointer, distance, radius, pressed):
        """Returns "petted", "tickled" or None."""
        last, self.last = self.last, pointer
        if pressed or distance > radius + 6 or last is None:
            self.rubbed = max(0.0, self.rubbed - 700 * dt)
            if self.rubbed == 0:
                self.seconds = 0.0
            return None
        moved = math.dist(last, pointer)
        self.rubbed += moved
        if moved < 1:
            self.rubbed = max(0.0, self.rubbed - 200 * dt)
            return None
        self.seconds += dt
        if self.rubbed < 650 or self.seconds < 0.8:
            return None
        speed = self.rubbed / self.seconds
        self.rubbed = self.seconds = 0.0
        return "tickled" if speed > 900 else "petted"
