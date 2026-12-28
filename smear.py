"""The mess left by licking the screen. It is only a picture floating on top:
clicks go through it, and nothing underneath is touched."""
import math
import random

import objc
from AppKit import NSBezierPath, NSColor, NSView
from Foundation import NSMakeRect

RUB = 24                                     # how wide the pointer wipes


def _rgba(r, g, b, a):
    return NSColor.colorWithSRGBRed_green_blue_alpha_(r / 255, g / 255, b / 255, a)


class SmearView(NSView):
    def initWithFrame_(self, frame):
        self = objc.super(SmearView, self).initWithFrame_(frame)
        if self is not None:
            self.strokes = {}                # number -> [(x, y) or None if wiped]
            self.crumbs = []                 # (x, y, radius)
            self.drips = []                  # [x, y, length, final length]
        return self

    @objc.python_method
    def trace(self, points, dx=0.0, dy=0.0):
        """One path for a stroke, broken wherever it has been wiped."""
        path, drawing = NSBezierPath.bezierPath(), False
        for p in points:
            if p is None:
                drawing = False
            elif drawing:
                path.lineToPoint_((p[0] + dx, p[1] + dy))
            else:
                path.moveToPoint_((p[0] + dx, p[1] + dy))
                drawing = True
        path.setLineCapStyle_(1)
        path.setLineJoinStyle_(1)
        return path

    def drawRect_(self, _):
        for points in self.strokes.values():
            for width, shade in ((30, _rgba(120, 130, 165, 0.16)),
                                 (23, _rgba(175, 190, 205, 0.30))):
                film = self.trace(points)
                film.setLineWidth_(width)
                shade.setStroke()
                film.stroke()
            for dx, width, shade in (
                    (-10, 1.6, _rgba(95, 100, 135, 0.35)),
                    (-6, 2.4, _rgba(255, 255, 255, 0.55)),
                    (-1, 1.2, _rgba(95, 100, 135, 0.22)),
                    (4, 1.8, _rgba(255, 255, 255, 0.40)),
                    (9, 1.6, _rgba(95, 100, 135, 0.30))):
                streak = self.trace(points, dx, dx * 0.25)
                streak.setLineWidth_(width)
                shade.setStroke()
                streak.stroke()
        for x, y, length, _final in self.drips:
            run = NSBezierPath.bezierPath()
            run.moveToPoint_((x, y))
            run.lineToPoint_((x, y - length))
            run.setLineWidth_(5)
            run.setLineCapStyle_(1)
            _rgba(150, 165, 195, 0.45).setStroke()
            run.stroke()
            _rgba(150, 165, 195, 0.60).setFill()
            NSBezierPath.bezierPathWithOvalInRect_(
                NSMakeRect(x - 4.5, y - length - 5, 9, 10)).fill()
            _rgba(255, 255, 255, 0.8).setFill()
            NSBezierPath.bezierPathWithOvalInRect_(
                NSMakeRect(x - 2.5, y - length, 2.5, 3)).fill()
        _rgba(110, 82, 58, 0.6).setFill()
        for x, y, r in self.crumbs:
            NSBezierPath.bezierPathWithOvalInRect_(
                NSMakeRect(x - r, y - r, 2 * r, 1.6 * r)).fill()


class Smear:
    FADE = 6                                 # seconds spent fading at the end

    def __init__(self, frame, seconds, make_panel):
        """`frame` is x, y, width, height on the screen."""
        self.x, self.y, w, h = frame
        self.view = SmearView.alloc().initWithFrame_(NSMakeRect(0, 0, w, h))
        self.panel = make_panel(NSMakeRect(*frame), self.view)
        self.panel.setIgnoresMouseEvents_(True)
        self.left, self.finished = seconds, False
        self.total = self.rubbed = 0
        self.gone = self.wiped = False
        self.last_pointer = None

    def add(self, stroke, x, y):
        """The tongue is touching this spot on the screen."""
        x, y = x - self.x, y - self.y
        self.view.strokes.setdefault(stroke, []).append((x, y))
        self.total += 1
        if random.random() < 0.16:
            self.view.crumbs.append((x + random.uniform(-10, 10),
                                     y + random.uniform(-6, 6), random.uniform(1, 2.6)))
        self.view.setNeedsDisplay_(True)

    def lift(self, stroke):
        """The tongue left the screen, so that lick starts to drip."""
        points = [p for p in self.view.strokes.get(stroke, []) if p]
        for x, y in random.sample(points, min(2, len(points))):
            self.view.drips.append([x, y - 8, 0.0, random.uniform(12, 42)])

    def step(self, dt, pointer):
        changed = False
        for drip in self.view.drips:
            if drip[2] < drip[3]:
                drip[2] = min(drip[3], drip[2] + 9 * dt)
                changed = True
        changed = self.wipe(pointer) or changed
        if self.finished:
            self.left -= dt
            self.panel.setAlphaValue_(max(0.0, min(1.0, self.left / self.FADE)))
            self.wiped = self.rubbed >= 0.85 * max(1, self.total)
            if self.left <= 0 or self.wiped:
                self.remove()
        if changed and not self.gone:
            self.view.setNeedsDisplay_(True)

    def wipe(self, pointer):
        """Clean along the pointer's path since the last step, if it moved."""
        here = pointer[0] - self.x, pointer[1] - self.y
        before, self.last_pointer = self.last_pointer or here, here
        travel = math.dist(before, here)
        if travel < 2:
            return False
        steps = min(60, int(travel / 12) + 1)
        path = [(before[0] + (here[0] - before[0]) * i / steps,
                 before[1] + (here[1] - before[1]) * i / steps)
                for i in range(steps + 1)]

        def near(x, y):
            return any(math.dist((x, y), q) < RUB for q in path)
        v, changed = self.view, False
        for points in v.strokes.values():
            for i, p in enumerate(points):
                if p and near(*p):
                    points[i], changed = None, True
                    self.rubbed += 1
        if changed or v.drips or v.crumbs:
            before_count = len(v.drips) + len(v.crumbs)
            v.crumbs = [c for c in v.crumbs if not near(c[0], c[1])]
            v.drips = [d for d in v.drips if not near(d[0], d[1] - d[2] / 2)]
            changed = changed or len(v.drips) + len(v.crumbs) != before_count
        return changed

    def remove(self):
        self.gone = True
        self.panel.orderOut_(None)
