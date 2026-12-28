#!/usr/bin/env python3
"""A toothy soap bubble that floats on the desktop and comments on things.

  ./run.sh                     start it
  ./run.sh --look              print what it can see right now, then exit
  ./run.sh --say poked         write and speak one line without the window
  ./run.sh --draw out.png      render the character to a file
"""
import argparse
import json
import math
import os
import random
import signal
import sys
import threading
import time

import objc
import yaml
from AppKit import (
    NSAlert, NSApplication, NSApplicationActivationPolicyAccessory,
    NSAttributedString,
    NSBackingStoreBuffered, NSBezierPath, NSBitmapImageFileTypePNG, NSColor,
    NSEvent, NSFloatingWindowLevel, NSFont, NSFontAttributeName,
    NSForegroundColorAttributeName, NSGradient, NSGraphicsContext, NSMenu,
    NSMenuItem, NSPanel,
    NSScreen, NSStatusBar, NSStringDrawingUsesLineFragmentOrigin,
    NSVariableStatusItemLength, NSView, NSWindowCollectionBehaviorCanJoinAllSpaces,
    NSWindowCollectionBehaviorFullScreenAuxiliary,
    NSWindowStyleMaskBorderless, NSWindowStyleMaskNonactivatingPanel)
from Foundation import (
    NSAffineTransform, NSDate, NSMakePoint, NSMakeRect, NSMakeSize, NSObject,
    NSRunLoop, NSTimer)
from PyObjCTools import AppHelper

from brain import EVENTS, HERE, Triggers, Writer
from drift import Chase, Drift, Lick
from hotkey import HotKey
from memory import Memory
from senses import Senses, mic_in_use
from smear import Smear
from voice import Voice, strip_tags

WIDTH, HEIGHT = 300, 330
CX, CY, R = 215, 78, 52                      # resting centre and radius
FPS = 20
LICK_LEAN = 11                               # he holds this tilt while licking
TONGUE = 60                                  # reach of the tongue from his centre
TIP_X = CX + TONGUE * math.sin(math.radians(LICK_LEAN))
TIP_Y = CY - TONGUE * math.cos(math.radians(LICK_LEAN))


def color(r, g, b, a=1.0):
    return NSColor.colorWithSRGBRed_green_blue_alpha_(r / 255, g / 255, b / 255, a)


def oval(x, y, rx, ry):
    return NSBezierPath.bezierPathWithOvalInRect_(
        NSMakeRect(x - rx, y - ry, rx * 2, ry * 2))


class BubbleView(NSView):
    def initWithFrame_(self, frame):
        self = objc.super(BubbleView, self).initWithFrame_(frame)
        if self is not None:
            self.text = ""
            self.talking = False
            self.pop = None                  # seconds since popped, while popping
            self.t = 0.0
            self.owner = None
            self.drag = None
            self.gaze = None                 # direction to look while hunting
            self.hunger = 0.0                # 0 to 1: mouth opens near the prey
            self.chewing = 0.0               # seconds of chewing left
            self.cx, self.cy = CX, CY
            self.scale = self.scale_to = 1.0
            self.shaking = False             # about to burst
            self.tongue = self.tongue_to = 0.0       # 0 in, 1 fully out
        return self

    def drawRect_(self, _):
        if self.pop is not None:
            self.draw_pop()
            return
        x, y = self.cx, self.cy + (
            6 * self.scale * math.sin(self.t * 1.6) * (1 - self.tongue))
        if self.shaking:
            x, y = x + random.uniform(-4, 4), y + random.uniform(-3, 3)
        jiggle = 1.5 * math.sin(self.t * 2.3)
        jaw = 0.0
        if self.talking:                     # two rhythms, so it looks like speech
            jaw = 13 * abs(math.sin(self.t * 9) * math.sin(self.t * 3.7 + 1))
        elif self.chewing > 0:
            jaw = 7 * abs(math.sin(self.t * 7))
        else:
            jaw = 19 * self.hunger
        lean = 11 + 4 * math.sin(self.t * 0.9) + (jaw * 0.4 if self.talking else 0)

        jaw = max(jaw, 9 * self.tongue)
        lean += (LICK_LEAN - lean) * self.tongue       # steady, so the tip is too
        NSGraphicsContext.saveGraphicsState()
        turn = NSAffineTransform.transform()
        turn.translateXBy_yBy_(x, y)
        turn.scaleBy_(self.scale)
        turn.rotateByDegrees_(lean)
        turn.concat()
        self.draw_body(R + jiggle, R - jiggle, jaw)
        self.draw_mouth(jaw)
        if self.tongue > 0.05:
            self.draw_tongue()
        self.draw_eyes()
        NSGraphicsContext.restoreGraphicsState()
        if self.text:
            self.draw_balloon()

    @objc.python_method
    def draw_pop(self):
        p = min(1.0, self.pop / 0.35)
        color(150, 160, 225, 1 - p).setFill()
        for i in range(12):
            a = i * math.tau / 12
            d = R * self.scale * (0.8 + 1.0 * p) * (0.82 if i % 2 else 1)
            size = (5 * (1 - p) + 1) * max(0.6, self.scale)
            oval(self.cx + d * math.cos(a), self.cy + d * math.sin(a),
                 size, size).fill()

    # The character is drawn around (0, 0); drawRect_ places and tilts it.
    @objc.python_method
    def draw_body(self, rx, ry, jaw):
        body = oval(0, -jaw / 2, rx, ry + jaw / 2)       # stretches as the jaw drops
        NSGradient.alloc().initWithColors_([
            color(196, 196, 238, 0.93), color(150, 150, 212, 0.95),
            color(112, 118, 190, 0.97), color(140, 172, 232, 0.97),
        ]).drawInBezierPath_relativeCenterPosition_(body, NSMakePoint(0.1, 0.25))
        color(176, 200, 246, 0.95).setStroke()
        body.setLineWidth_(1.5)
        body.stroke()

        shine = NSBezierPath.bezierPath()                # window-light on the dome
        shine.moveToPoint_((-30, 27))
        shine.curveToPoint_controlPoint1_controlPoint2_((26, 33), (-18, 50), (14, 52))
        shine.curveToPoint_controlPoint1_controlPoint2_((-30, 27), (12, 29), (-12, 34))
        NSGradient.alloc().initWithStartingColor_endingColor_(
            color(255, 255, 255, 0.05), color(255, 255, 255, 0.95)
        ).drawInBezierPath_angle_(shine, 90)
        color(255, 255, 255, 0.6).setFill()
        oval(38, 22, 2.5, 4.5).fill()
        oval(43, 12, 1.5, 3).fill()

    @objc.python_method
    def draw_eyes(self):
        blink = (self.t % 4.3) < 0.15
        look, up = 2 * math.sin(self.t * 0.7), 0
        if self.gaze:
            blink, look, up = False, 5 * self.gaze[0], 4 * self.gaze[1]
        for ex, ey, size in ((-27, 12, 9.5), (25, 11, 7.5)):     # mismatched
            ex, ey = ex + look, ey + up
            if blink:
                color(24, 20, 48).setStroke()
                lid = NSBezierPath.bezierPath()
                lid.moveToPoint_((ex - size, ey + 1))
                lid.curveToPoint_controlPoint1_controlPoint2_(
                    (ex + size, ey + 1), (ex - 4, ey - 4), (ex + 4, ey - 4))
                lid.setLineWidth_(2.5)
                lid.stroke()
                continue
            color(10, 10, 20).setFill()
            oval(ex, ey, size, size).fill()
            color(44, 66, 150, 0.75).setFill()
            oval(ex, ey - size * 0.45, size * 0.55, size * 0.4).fill()
            color(255, 255, 255).setFill()
            oval(ex + size * 0.35, ey + size * 0.4, size * 0.2, size * 0.2).fill()

    @objc.python_method
    def draw_tongue(self):
        tip = -16 - (TONGUE - 16) * self.tongue
        tongue = NSBezierPath.bezierPath()
        tongue.moveToPoint_((-10, -13))
        tongue.curveToPoint_controlPoint1_controlPoint2_(
            (0, tip - 12), (-12, tip + 12), (-17, tip - 12))
        tongue.curveToPoint_controlPoint1_controlPoint2_(
            (10, -13), (17, tip - 12), (12, tip + 12))
        tongue.closePath()
        NSGradient.alloc().initWithStartingColor_endingColor_(
            color(255, 150, 178), color(214, 84, 124)).drawInBezierPath_angle_(tongue, 90)
        color(176, 58, 98).setStroke()
        tongue.setLineWidth_(1.2)
        tongue.stroke()
        crease = NSBezierPath.bezierPath()
        crease.moveToPoint_((0, -18))
        crease.lineToPoint_((0, tip + 4))
        color(176, 58, 98, 0.6).setStroke()
        crease.stroke()
        color(255, 255, 255, 0.6).setFill()
        oval(-5, tip - 3, 2, 4).fill()

    @objc.python_method
    def draw_mouth(self, jaw):
        """A grin filling the lower half. The top teeth stay put and the bottom
        row drops with the jaw; closed, the two rows interlock."""
        mouth = NSBezierPath.bezierPath()
        mouth.moveToPoint_((-46, 1))
        mouth.curveToPoint_controlPoint1_controlPoint2_((46, 1), (-20, -9), (20, -9))
        mouth.curveToPoint_controlPoint1_controlPoint2_(
            (0, -46 - jaw), (44, -28 - jaw * 0.6), (24, -46 - jaw))
        mouth.curveToPoint_controlPoint1_controlPoint2_(
            (-46, 1), (-24, -46 - jaw), (-44, -28 - jaw * 0.6))
        NSGraphicsContext.saveGraphicsState()
        mouth.addClip()
        color(38, 28, 74).setFill()
        mouth.fill()

        bite = [(-50, -6), (-40, -22), (-34, -7), (-22, -36), (-13, -9), (1, -44),
                (9, -10), (19, -33), (28, -8), (38, -24), (50, -5)]
        for row, edge, drop in (("top", 20, 0), ("bottom", -90, 2.6 + jaw)):
            teeth = NSBezierPath.bezierPath()
            teeth.moveToPoint_((-60, edge))
            for bx, by in bite:
                teeth.lineToPoint_((bx, by - drop))
            teeth.lineToPoint_((60, edge))
            teeth.closePath()
            shade = color(255, 255, 255), color(226, 224, 246)
            if row == "bottom":
                shade = shade[::-1]
            NSGradient.alloc().initWithStartingColor_endingColor_(
                *shade).drawInBezierPath_angle_(teeth, 90)
        NSGraphicsContext.restoreGraphicsState()

    @objc.python_method
    def draw_balloon(self):
        label = NSAttributedString.alloc().initWithString_attributes_(self.text, {
            NSFontAttributeName: NSFont.systemFontOfSize_(14),
            NSForegroundColorAttributeName: color(40, 26, 66)})
        limit = WIDTH - 44
        size = label.boundingRectWithSize_options_(
            NSMakeSize(limit, 150), NSStringDrawingUsesLineFragmentOrigin).size
        w, h = math.ceil(size.width) + 28, min(170, math.ceil(size.height) + 20)
        x, y = WIDTH - w - 6, 150 - R * (1 - self.scale)
        balloon = NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
            NSMakeRect(x, y, w, h), 14, 14)
        tail = NSBezierPath.bezierPath()
        tail.moveToPoint_((CX - 12, y + 1))
        tail.lineToPoint_((CX + 10, y + 1))
        tail.lineToPoint_((CX + 2, y - 11))
        tail.closePath()
        color(255, 255, 255, 0.97).setFill()
        color(150, 130, 200).setStroke()
        for shape in (balloon, tail):
            shape.setLineWidth_(2.5)
            shape.stroke()
        balloon.fill()
        tail.fill()
        label.drawWithRect_options_(NSMakeRect(x + 14, y + 10, w - 28, h - 20),
                                    NSStringDrawingUsesLineFragmentOrigin)

    # -- mouse: drag to move, click to pop, right-click for the menu --
    def acceptsFirstMouse_(self, _):
        return True

    def mouseDown_(self, _):
        start, origin = NSEvent.mouseLocation(), self.window().frame().origin
        self.drag = (start.x, start.y, origin.x, origin.y, False)

    def mouseDragged_(self, _):
        if self.drag:
            sx, sy, ox, oy, moved = self.drag
            p = NSEvent.mouseLocation()
            moved = moved or math.hypot(p.x - sx, p.y - sy) > 4
            self.drag = (sx, sy, ox, oy, moved)
            if moved:
                self.window().setFrameOrigin_((ox + p.x - sx, oy + p.y - sy))

    def mouseUp_(self, _):
        drag, self.drag = self.drag, None
        if not drag or not self.owner:
            return
        if drag[4]:
            self.owner.settle_here()
        else:
            self.owner.snooze_(None)

    def rightMouseDown_(self, event):
        if self.owner:
            NSMenu.popUpContextMenu_withEvent_forView_(self.owner.menu, event, self)


def make_panel(frame, view):
    """A see-through window that floats above everything on every desktop."""
    panel = NSPanel.alloc().initWithContentRect_styleMask_backing_defer_(
        frame, NSWindowStyleMaskBorderless | NSWindowStyleMaskNonactivatingPanel,
        NSBackingStoreBuffered, False)
    panel.setOpaque_(False)
    panel.setBackgroundColor_(NSColor.clearColor())
    panel.setHasShadow_(False)
    panel.setLevel_(NSFloatingWindowLevel)
    panel.setHidesOnDeactivate_(False)
    panel.setCollectionBehavior_(
        NSWindowCollectionBehaviorCanJoinAllSpaces
        | NSWindowCollectionBehaviorFullScreenAuxiliary)
    panel.setContentView_(view)
    return panel


class Mini:
    """One little bubble from a split. Click pops it; drag moves it."""

    def __init__(self, center, area, seconds, angle, menu):
        scale = random.uniform(0.28, 0.5)
        self.half = (R + 24) * scale + 4             # half the window's size
        self.menu, self.gone, self.popped = menu, False, False
        self.view = BubbleView.alloc().initWithFrame_(
            NSMakeRect(0, 0, 2 * self.half, 2 * self.half))
        self.view.owner = self
        self.view.cx = self.view.cy = self.half
        self.view.scale = self.view.scale_to = scale
        self.view.t = random.uniform(0, 100)         # so they don't blink together
        x, y, w, h = area
        self.box = (x + self.half, y + self.half, x + w - self.half, y + h - self.half)
        self.drift = Drift(center, self.box, seconds, speed=random.uniform(45, 90))
        self.drift.vx, self.drift.vy = 330 * math.cos(angle), 330 * math.sin(angle)
        self.panel = make_panel(NSMakeRect(
            center[0] - self.half, center[1] - self.half,
            2 * self.half, 2 * self.half), self.view)
        self.panel.orderFrontRegardless()

    def center(self):
        origin = self.panel.frame().origin
        return origin.x + self.half, origin.y + self.half

    def step(self, dt, talking, rejoin=None):
        """Drift, or fly to `rejoin`. Sets `gone` once popped or absorbed."""
        v = self.view
        v.t += dt
        v.talking = talking
        if v.pop is not None:
            v.pop += dt
            self.gone = v.pop > 0.35
        elif not v.drag:
            if rejoin:
                x, y = self.center()
                away = math.dist((x, y), rejoin)
                self.gone = away < 22
                part = min(1.0, max(away * 2.5, 150) * dt / max(away, 1e-6))
                x, y = x + (rejoin[0] - x) * part, y + (rejoin[1] - y) * part
            else:
                x, y = self.drift.step(dt)
            self.panel.setFrameOrigin_((x - self.half, y - self.half))
        if self.gone:
            self.panel.orderOut_(None)
        else:
            v.setNeedsDisplay_(True)

    # What a BubbleView asks of its owner:
    def settle_here(self):
        self.drift = Drift(self.center(), self.box, self.drift.left)

    def snooze_(self, _):
        if self.view.pop is None:
            self.view.pop, self.popped = 0.0, True


class Bubble(NSObject):
    @objc.python_method
    def setup(self, config):
        self.config = config
        self.senses = Senses(config)
        self.triggers = Triggers(config)
        self.memory = Memory(os.path.join(HERE, "memory.json"))
        self.writer = Writer(config, self.memory)
        self.voice = Voice(config)
        self.muted = not (config.get("voice") or {}).get("enabled", True)
        self.busy = False
        self.asleep_until = 0
        self.facts = {}
        self.clear_at = None
        self.drift = None
        self.chase = None
        self.see_through = False
        self.minis, self.popped = [], 0
        self.split_at = self.rejoin_at = None
        self.lick, self.smear, self.smears = None, None, []
        self.summoned_until = 0
        self.floating = config.get("floating") or {}
        self.plan_float()

        area = NSScreen.mainScreen().visibleFrame()
        frame = NSMakeRect(area.origin.x + area.size.width - WIDTH - 10,
                           area.origin.y + 10, WIDTH, HEIGHT)
        self.view = BubbleView.alloc().initWithFrame_(NSMakeRect(0, 0, WIDTH, HEIGHT))
        self.view.owner = self
        self.panel = make_panel(frame, self.view)

        self.build_menu(config.get("name", "Blorp"))
        self.home = (frame.origin.x, frame.origin.y)
        self.panel.orderFrontRegardless()
        for interval, action in ((1 / FPS, "animate:"), (2.0, "sense:")):
            NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
                interval, self, action, None, True)
        self.hotkey = None
        if config.get("hotkey"):
            try:
                self.hotkey = HotKey(config["hotkey"], self.do_something)
            except (OSError, ValueError) as e:
                print(f"no keyboard shortcut: {e}", file=sys.stderr)
        self.speak("hello")

    @objc.python_method
    def build_menu(self, name):
        self.menu = NSMenu.alloc().init()
        self.menu.setAutoenablesItems_(False)

        def add(title, action):
            item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(title, action, "")
            item.setTarget_(self)
            self.menu.addItem_(item)
            return item
        add("Say something", "poke:")
        add("Float around", "float:")
        add("Chase my pointer", "chase:")
        add("Split into little bubbles", "split:")
        add("Lick the screen", "lick:")
        add("Wipe the screen clean", "clean:")
        self.snooze_item = add("Pop (snooze)", "snooze:")
        self.mute_item = add("Mute voice", "mute:")
        self.mute_item.setState_(int(self.muted))
        self.menu.addItem_(NSMenuItem.separatorItem())
        add("What can you see?", "show:")
        add("What do you remember?", "recall:")
        add("Allow window titles and notifications…", "permit:")
        self.menu.addItem_(NSMenuItem.separatorItem())
        add(f"Quit {name}", "quit:")
        self.status = NSStatusBar.systemStatusBar().statusItemWithLength_(
            NSVariableStatusItemLength)
        self.status.button().setTitle_("🫧")
        self.status.setMenu_(self.menu)

    # -- timers --
    def animate_(self, _):
        v = self.view
        if not self.asleep_until:
            self.fade()
        if self.smears:                                # these outlast his visits
            self.tend_smears()
        if not self.panel.isVisible():
            return
        v.tongue += (v.tongue_to - v.tongue) * 0.35
        if self.lick and not v.drag and v.pop is None:
            self.keep_licking()
        v.scale += (v.scale_to - v.scale) * 0.2
        if v.pop is None:
            self.tend_split()
        else:
            for mini in self.minis:                    # they burst along with him
                mini.step(1 / FPS, False)
        v.chewing = max(0.0, v.chewing - 1 / FPS)
        if self.chase and v.pop is None:
            self.hunt()
        elif self.see_through and self.pointer_distance() > R + 25:
            self.let_clicks_through(False)
        if self.drift and not v.drag and v.pop is None:
            self.panel.setFrameOrigin_(self.drift.step(1 / FPS))
            if self.drift.done:
                self.drift = None
        v.t += 1 / FPS
        if v.pop is not None:
            v.pop += 1 / FPS
            if v.pop > 0.35:
                v.pop = None
                self.panel.orderOut_(None)
                self.panel.setFrameOrigin_(self.home)
                for mini in self.minis:
                    mini.panel.orderOut_(None)
                self.minis = []
                return
        if self.clear_at and time.time() > self.clear_at:
            v.text, self.clear_at = "", None
        v.setNeedsDisplay_(True)

    def sense_(self, _):
        previous = self.facts.get("app")
        self.facts = self.senses.look()
        app = self.facts.get("app")
        if app and (self.config.get("senses") or {}).get("app_visits", True):
            if app != previous:
                self.memory.visit(app)
            self.facts.update(self.memory.visit_facts(app))
        notification = self.senses.new_notification()
        if self.asleep_until:
            if time.time() < self.asleep_until:
                return
            self.wake()
        if (self.next_float and time.time() > self.next_float and not self.drift
                and not self.chase and not self.splitting() and not self.lick
                and self.senses.idle_seconds() < 300 and not self.on_a_call()):
            start, roll = self.start_float, random.random()
            if self.triggers.may_speak() and not self.busy:
                for chance, antic in self.antics():
                    if roll < chance:
                        start = antic
                        break
                    roll -= chance
            start()
        if self.busy:
            return
        event = self.triggers.check(self.facts, self.senses.idle_seconds(),
                                    notification)
        if event and not self.on_a_call():
            self.speak(*event)

    @objc.python_method
    def antics(self):
        """(how often, what) for outings that aren't a plain float."""
        f = self.floating
        return ((f.get("chase_chance", 0.35), self.start_chase),
                (f.get("split_chance", 0.2), self.start_split),
                (f.get("lick_chance", 0.2), self.start_lick))

    # -- floating --
    @objc.python_method
    def plan_float(self):
        low, high = self.floating.get("every") or (8, 20)
        self.next_float = (time.time() + 60 * random.uniform(low, high)
                           if self.floating.get("enabled", True) else None)

    @objc.python_method
    def roaming_box(self, screen=None):
        """Where the window may go and still show its whole balloon."""
        area = (screen or self.panel.screen() or NSScreen.mainScreen()).visibleFrame()
        x, y = area.origin.x, area.origin.y
        return x, y, x + area.size.width - WIDTH, y + area.size.height - HEIGHT

    @objc.python_method
    def start_float(self):
        if self.splitting():
            self.rejoin()                              # one thing at a time
            return
        self.stop_chase()
        self.stop_lick()
        self.plan_float()
        box = self.roaming_box()
        origin = self.panel.frame().origin
        start, home = (origin.x, origin.y), self.home
        if not self.rests():
            home = None                                # fades away where it ends
            if not self.panel.isVisible():             # and turns up anywhere
                start = random.uniform(box[0], box[2]), random.uniform(box[1], box[3])
                self.panel.setFrameOrigin_(start)
        self.drift = Drift(start, box, self.floating.get("seconds", 45), home)

    # -- licking the screen --
    @objc.python_method
    def start_lick(self):
        if self.splitting():
            self.rejoin()
            return
        self.start_float()                             # picks a place if hidden
        self.drift = None
        origin, box = self.panel.frame().origin, self.roaming_box()
        self.lick = Lick((origin.x + TIP_X, origin.y + TIP_Y),
                         (box[0] + TIP_X, box[1] + TIP_Y, box[2] + TIP_X, box[3] + TIP_Y),
                         random.randint(4, 6))
        x0, y0, x1, y1 = self.lick.bounds()
        x0, y0, x1, y1 = x0 - 25, y0 - 70, x1 + 25, y1 + 25       # room for drips
        self.smear = Smear((x0, y0, x1 - x0, y1 - y0),
                           self.floating.get("smear_seconds", 45), make_panel)
        self.smears.append(self.smear)
        self.smear.panel.orderWindow_relativeTo_(-1, self.panel.windowNumber())
        self.licking = None
        self.view.tongue_to = 0.55
        if not self.triggers.quiet_now():
            self.speak("licked")

    @objc.python_method
    def keep_licking(self):
        """One animation step: the body follows the tip of the tongue."""
        x, y, number = self.lick.step(1 / FPS)
        self.panel.setFrameOrigin_((x - TIP_X, y - TIP_Y))
        if number != self.licking and self.licking is not None:
            self.smear.lift(self.licking)
        self.licking = number
        self.view.tongue_to = 0.55 if number is None else 1.0
        if number is not None:
            self.smear.add(number, x, y)
        if self.lick.done:
            self.stop_lick()
            origin = self.panel.frame().origin
            if self.rests():
                self.drift = Drift((origin.x, origin.y), self.roaming_box(), 0, self.home)
            self.summoned_until = time.time() + 3      # admire the work

    @objc.python_method
    def stop_lick(self):
        self.lick, self.view.tongue_to = None, 0.0
        if self.smear:
            self.smear.finished, self.smear = True, None

    @objc.python_method
    def tend_smears(self):
        p = NSEvent.mouseLocation()
        for smear in self.smears:
            smear.step(1 / FPS, (p.x, p.y))
        wiped = any(s.wiped for s in self.smears)
        self.smears = [s for s in self.smears if not s.gone]
        if wiped and not (self.busy or self.asleep_until or self.lick
                          or self.triggers.quiet_now() or self.on_a_call()):
            self.summoned_until = time.time() + 10
            self.speak("wiped")

    @objc.python_method
    def clean_up(self):
        self.stop_lick()
        for smear in self.smears:
            smear.remove()
        self.smears = []

    # -- splitting into little bubbles --
    @objc.python_method
    def splitting(self):
        return bool(self.minis or self.split_at)

    @objc.python_method
    def start_split(self):
        if self.splitting():
            self.rejoin()
            return
        self.start_float()                             # picks a place if hidden
        self.drift = None
        self.view.shaking = True
        self.split_at = time.time() + 1.2              # wobble first

    @objc.python_method
    def rejoin(self):
        if self.minis:
            self.rejoin_at = time.time()

    @objc.python_method
    def burst(self):
        """The moment of splitting. He becomes one of the crowd."""
        seconds = self.floating.get("split_seconds", 25)
        others = max(1, min(12, int(self.floating.get("split_count", 7)) - 1))
        f = (self.panel.screen() or NSScreen.mainScreen()).visibleFrame()
        area = f.origin.x, f.origin.y, f.size.width, f.size.height
        spin = random.uniform(0, math.tau)
        self.minis = [Mini(self.center(), area, 1e9, spin + i * math.tau / others,
                           self.menu) for i in range(others)]
        self.popped, self.split_at = 0, None
        self.rejoin_at = time.time() + seconds
        self.view.shaking, self.view.scale_to = False, 0.55
        origin = self.panel.frame().origin
        self.drift = Drift((origin.x, origin.y), self.roaming_box(), seconds, speed=45)
        if not self.triggers.quiet_now():
            self.speak("split")

    @objc.python_method
    def tend_split(self):
        """One animation step of a split, from wobble to reunion."""
        if self.split_at and time.time() > self.split_at:
            self.burst()
        if not self.minis:
            return
        together = time.time() > self.rejoin_at
        if together:
            self.drift = None                          # hold still for them
        for mini in self.minis:
            mini.step(1 / FPS, self.view.talking, self.center() if together else None)
        for mini in [m for m in self.minis if m.gone]:
            self.minis.remove(mini)
            self.popped += mini.popped
            if not mini.popped:
                self.view.scale = min(1.15, self.view.scale + 0.12)       # gulp
                self.view.scale_to = min(0.95, self.view.scale_to + 0.06)
        if self.minis:
            return
        self.view.scale_to = 1.0
        origin = self.panel.frame().origin
        self.drift = Drift((origin.x, origin.y), self.roaming_box(), 0,
                           self.home) if self.rests() else None
        self.summoned_until = time.time() + (10 if self.popped else 2)
        if self.popped and not self.triggers.quiet_now():
            self.speak("rejoined", str(self.popped))

    # -- chasing the pointer --
    @objc.python_method
    def center(self):
        origin = self.panel.frame().origin
        return origin.x + CX, origin.y + CY

    @objc.python_method
    def pointer_distance(self):
        p = NSEvent.mouseLocation()
        return math.dist(self.center(), (p.x, p.y))

    @objc.python_method
    def let_clicks_through(self, through):
        """While he is on top of the pointer, clicks must reach what is beneath."""
        self.see_through = through
        self.panel.setIgnoresMouseEvents_(through)

    @objc.python_method
    def start_chase(self):
        if self.splitting():
            self.rejoin()
            return
        self.stop_lick()
        self.plan_float()
        self.drift = None
        p = NSEvent.mouseLocation()
        screen = next((s for s in NSScreen.screens()
                       if s.frame().origin.x <= p.x <= s.frame().origin.x + s.frame().size.width
                       and s.frame().origin.y <= p.y <= s.frame().origin.y + s.frame().size.height),
                      NSScreen.mainScreen())
        if not self.panel.isVisible():             # turn up a little way off
            box = self.roaming_box(screen)
            spots = [(random.uniform(box[0], box[2]), random.uniform(box[1], box[3]))
                     for _ in range(30)]
            self.panel.setFrameOrigin_(min(spots, key=lambda s: abs(
                math.dist((s[0] + CX, s[1] + CY), (p.x, p.y)) - 420)))
        f = screen.frame()
        self.chase = Chase(
            self.center(), (f.origin.x, f.origin.y, f.origin.x + f.size.width,
                            f.origin.y + f.size.height),
            self.floating.get("chase_seconds", 15))
        self.view.chewing = 0.0
        self.let_clicks_through(True)

    @objc.python_method
    def hunt(self):
        """One animation step of the chase."""
        p, v, chase = NSEvent.mouseLocation(), self.view, self.chase
        x, y = chase.step(1 / FPS, (p.x, p.y))
        self.panel.setFrameOrigin_((x - CX, y - CY))
        away = max(1.0, math.dist((x, y), (p.x, p.y)))
        v.gaze = (p.x - x) / away, (p.y - y) / away
        v.hunger = max(0.0, min(1.0, 1 - (chase.distance - Chase.REACH) / 160))
        if not (chase.caught or chase.escaped):
            return
        event = "pointer_caught" if chase.caught else "pointer_escaped"
        self.stop_chase()
        if event == "pointer_caught":
            v.chewing = 7.0                        # until his remark is ready
        # Carry the prize home, or just far enough in for the balloon to show.
        origin, box = self.panel.frame().origin, self.roaming_box()
        home = self.home if self.rests() else (
            min(max(origin.x, box[0]), box[2]), min(max(origin.y, box[1]), box[3]))
        self.drift = Drift((origin.x, origin.y), box, 0, home)
        if not self.triggers.quiet_now():
            self.speak(event)

    @objc.python_method
    def stop_chase(self):
        self.chase, self.view.gaze, self.view.hunger = None, None, 0.0

    @objc.python_method
    def settle_here(self):
        """Dropped by hand: this is home now."""
        self.stop_lick()
        origin = self.panel.frame().origin
        self.home, self.drift = (origin.x, origin.y), None

    @objc.python_method
    def rests(self):
        return self.floating.get("rest_on_screen", True)

    @objc.python_method
    def fade(self):
        """Fade in or out; only matters when it doesn't rest on screen."""
        wanted = bool(self.rests() or self.drift or self.view.text or self.view.drag
                      or self.chase or self.view.chewing or self.splitting()
                      or self.lick
                      or time.time() < self.summoned_until)
        alpha = self.panel.alphaValue() if self.panel.isVisible() else 0.0
        if wanted and alpha < 1:
            self.panel.setAlphaValue_(min(1.0, alpha + 2 / FPS))
            self.panel.orderFrontRegardless()
        elif not wanted and self.panel.isVisible():
            self.panel.setAlphaValue_(max(0.0, alpha - 1 / FPS))
            if alpha <= 1 / FPS:
                self.panel.orderOut_(None)

    @objc.python_method
    def on_a_call(self):
        return (self.config.get("quiet") or {}).get("when_mic_in_use", True) \
            and mic_in_use()

    # -- speaking --
    @objc.python_method
    def speak(self, event, detail=None):
        if self.busy:
            return
        self.busy = True
        self.triggers.spoke()
        facts = self.facts or self.senses.look()
        threading.Thread(target=self.work, args=(event, facts, detail),
                         daemon=True).start()

    @objc.python_method
    def work(self, event, facts, detail):
        """Off the main thread: write the line, voice it, play it."""
        try:
            line = self.writer.write(event, facts, detail)
            path = None
            if not self.muted and not self.on_a_call():
                try:
                    path = self.voice.synthesize(line)
                except Exception as e:
                    print(f"voice failed, showing text only: {e}", file=sys.stderr)
            if self.asleep_until:                      # popped while thinking
                if path:
                    os.remove(path)
                return
            words = strip_tags(line)
            print(f"[{event}] {line}", flush=True)
            AppHelper.callAfter(self.show_line, words, bool(path))
            if path:
                self.voice.play(path)
            AppHelper.callAfter(self.line_done, 4 if path else 3 + len(words) / 14)
        except Exception as e:
            print(f"could not speak: {e}", file=sys.stderr)
        finally:
            self.busy = False

    @objc.python_method
    def show_line(self, words, talking):
        self.view.text, self.view.talking, self.clear_at = words, talking, None
        self.view.chewing = 0.0

    @objc.python_method
    def line_done(self, linger):
        self.view.talking = False
        self.clear_at = time.time() + linger

    @objc.python_method
    def wake(self):
        self.asleep_until = 0
        self.snooze_item.setTitle_("Pop (snooze)")
        self.view.pop = None
        self.view.scale = self.view.scale_to = 1.0
        self.panel.setAlphaValue_(1.0)
        self.panel.orderFrontRegardless()

    # -- menu actions --
    @objc.python_method
    def do_something(self):
        """The keyboard shortcut: half the time a remark, otherwise an outing."""
        roll = 0 if self.busy else random.random()
        if roll >= 0.5:
            self.poke_(None)
            return
        if self.asleep_until:
            self.wake()
        allowed = [antic for chance, antic in self.antics() if chance > 0]
        if roll < 0.125 or not allowed:
            self.start_float()
        else:
            random.choice(allowed)()

    def poke_(self, _):
        if self.asleep_until:
            self.wake()
        self.summoned_until = time.time() + 10         # show up while thinking
        self.speak("poked")

    def float_(self, _):
        if self.asleep_until:
            self.wake()
        self.start_float()

    def chase_(self, _):
        if self.asleep_until:
            self.wake()
        self.start_chase()

    def lick_(self, _):
        if self.asleep_until:
            self.wake()
        self.start_lick()

    def clean_(self, _):
        self.clean_up()

    def split_(self, _):
        if self.asleep_until:
            self.wake()
        self.start_split()

    def snooze_(self, _):
        if self.asleep_until:
            self.wake()
            return
        minutes = (self.config.get("timing") or {}).get("snooze", 30)
        self.asleep_until = time.time() + minutes * 60
        self.voice.stop()
        self.drift, self.summoned_until = None, 0
        self.stop_chase()
        self.clean_up()
        self.split_at, self.view.shaking = None, False
        for mini in self.minis:
            mini.snooze_(None)
        self.view.chewing = 0.0
        self.let_clicks_through(False)
        self.view.text, self.view.talking, self.view.pop = "", False, 0.0
        self.snooze_item.setTitle_("Wake up")

    def mute_(self, _):
        self.muted = not self.muted
        self.mute_item.setState_(int(self.muted))
        if self.muted:
            self.voice.stop()

    def show_(self, _):
        self.dialog("What I can see right now", self.describe_facts())

    def recall_(self, _):
        if self.dialog("What I remember", self.memory.describe(), "Forget everything"):
            self.memory.forget()

    @objc.python_method
    def describe_facts(self):
        def plain(value):
            if isinstance(value, dict):
                return ", ".join(f"{k.replace('_', ' ')} {v}" for k, v in value.items())
            return value
        return "\n".join(f"{k.replace('_', ' ')}: {plain(v)}"
                         for k, v in self.facts.items())

    @objc.python_method
    def dialog(self, title, text, extra=None):
        """Show text in a window; True if the extra button was clicked."""
        alert = NSAlert.alloc().init()
        alert.setMessageText_(title)
        alert.setInformativeText_(text)
        alert.addButtonWithTitle_("OK")
        if extra:
            alert.addButtonWithTitle_(extra)
        NSApplication.sharedApplication().activateIgnoringOtherApps_(True)
        return alert.runModal() == 1001

    def permit_(self, _):
        from ApplicationServices import (
            AXIsProcessTrustedWithOptions, kAXTrustedCheckOptionPrompt)
        AXIsProcessTrustedWithOptions({kAXTrustedCheckOptionPrompt: True})

    def quit_(self, _):
        self.voice.stop()
        AppHelper.stopEventLoop()


def draw(path):
    """Render talking bubble, for checking the artwork without a window."""
    view = BubbleView.alloc().initWithFrame_(NSMakeRect(0, 0, WIDTH, HEIGHT))
    view.t, view.talking = 0.6, True
    view.text = ("Look at the green grid animal! I bet it tastes like spicy "
                 "magnets! Also, maybe save it before it runs away.")
    rep = view.bitmapImageRepForCachingDisplayInRect_(view.bounds())
    view.cacheDisplayInRect_toBitmapImageRep_(view.bounds(), rep)
    rep.representationUsingType_properties_(
        NSBitmapImageFileTypePNG, {}).writeToFile_atomically_(path, True)


def main():
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--look", action="store_true")
    p.add_argument("--say", choices=sorted(EVENTS))
    p.add_argument("--draw", metavar="PNG")
    args = p.parse_args()
    with open(os.path.join(HERE, "config.yaml"), encoding="utf-8") as f:
        config = yaml.safe_load(f)

    app = NSApplication.sharedApplication()
    app.setActivationPolicy_(NSApplicationActivationPolicyAccessory)
    if args.draw:
        draw(args.draw)
    elif args.look:
        senses = Senses(config)
        NSRunLoop.currentRunLoop().runUntilDate_(      # let battery/weather load
            NSDate.dateWithTimeIntervalSinceNow_(8))
        print(json.dumps(senses.look(), indent=2, ensure_ascii=False))
        print("microphone in use:", mic_in_use())
    elif args.say:
        memory = Memory(os.path.join(HERE, "memory.json"))
        line = Writer(config, memory).write(args.say, Senses(config).look(), "Calendar")
        print(line)
        voice = Voice(config)
        voice.play(voice.synthesize(line))
    else:
        signal.signal(signal.SIGINT, signal.SIG_DFL)
        bubble = Bubble.alloc().init()
        bubble.setup(config)
        AppHelper.runEventLoop()


if __name__ == "__main__":
    main()
