#!/usr/bin/env python3
"""A toothy soap bubble that floats on the desktop and comments on things.

  ./run.sh                     start it
  ./run.sh --look              print what it can see right now, then exit
  ./run.sh --say poked         write and speak one line without the window
  ./run.sh --draw out.png      render the character to a file
"""
import argparse
import fcntl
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
    NSDragOperationCopy, NSDragOperationNone,
    NSEvent, NSFloatingWindowLevel, NSFont, NSFontAttributeName,
    NSForegroundColorAttributeName, NSGradient, NSGraphicsContext, NSMenu,
    NSMenuItem, NSPanel, NSPasteboard, NSPasteboardNameDrag, NSPasteboardTypeFileURL,
    NSScreen, NSStatusBar, NSStringDrawingUsesLineFragmentOrigin,
    NSTextField, NSVariableStatusItemLength, NSView, NSWindowCollectionBehaviorCanJoinAllSpaces,
    NSWindowCollectionBehaviorFullScreenAuxiliary,
    NSWindowStyleMaskBorderless, NSWindowStyleMaskNonactivatingPanel, NSWorkspace)
from Foundation import (
    NSAffineTransform, NSDate, NSMakePoint, NSMakeRect, NSMakeSize, NSObject,
    NSRunLoop, NSRunLoopCommonModes, NSTimer, NSURL)
from PyObjCTools import AppHelper

from brain import EVENTS, HERE, Triggers, Writer
from costumes import BEHIND, OVER, UNDER, color, oval, wear
from drift import Chase, Drift, Lick
from happenings import Diary, MacWatcher, screen_kept_awake
from hotkey import HotKeys
from memory import Memory
from play import Peek, Perch, Petting, Throw, front_window, window_frame
from senses import Senses, clean_title, mic_in_use
from smear import Smear
from talk import Ear, parse_reminder
from voice import Voice, strip_tags

WIDTH, HEIGHT = 300, 330
CX, CY, R = 215, 78, 52                      # resting centre and radius
FPS = 20
LICK_LEAN = 11                               # he holds this tilt while licking
TONGUE = 60                                  # reach of the tongue from his centre
TIP_X = CX + TONGUE * math.sin(math.radians(LICK_LEAN))
TIP_Y = CY - TONGUE * math.cos(math.radians(LICK_LEAN))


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
            self.show_text = True            # draw the speech balloon
            self.cx, self.cy = CX, CY
            self.scale = self.scale_to = 1.0
            self.shaking = False             # about to burst
            self.tongue = self.tongue_to = 0.0       # 0 in, 1 fully out
            self.settled = False             # sitting on something, so no bobbing
            self.dozing = False
            self.listening = False           # the microphone is open
            self.bliss = 0.0                 # seconds of happy closed eyes left
            self.force_text = False          # a message that must be seen
            self.path = []                   # recent (time, x, y) while dragged
            self.costume = None              # the disguise he has on
            self.lost, self.lost_for = None, 0.0     # one flying off, and since when
        return self

    def drawRect_(self, _):
        if self.pop is not None:
            self.draw_pop()
            return
        x, y = self.cx, self.cy + (
            6 * self.scale * math.sin(self.t * (0.8 if self.dozing else 1.6))
            * (0 if self.settled else 1 - self.tongue))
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
        wear(BEHIND, self.costume, self.t, jaw)
        self.draw_body(R + jiggle, R - jiggle, jaw)
        self.draw_mouth(jaw)
        wear(UNDER, self.costume, self.t, jaw)
        if self.tongue > 0.05:
            self.draw_tongue()
        self.draw_eyes()
        wear(OVER, self.costume, self.t, jaw)
        NSGraphicsContext.restoreGraphicsState()
        if self.lost:
            self.draw_lost_costume(x, y)
        if self.dozing:
            self.draw_snores(x, y)
        if self.listening:
            self.draw_listening(x, y)
        if self.text and (self.show_text or self.force_text):
            self.draw_balloon()

    @objc.python_method
    def draw_lost_costume(self, x, y):
        """The disguise tumbling up, over and away."""
        p = self.lost_for
        NSGraphicsContext.saveGraphicsState()
        turn = NSAffineTransform.transform()
        turn.translateXBy_yBy_(x - 110 * p, y + 210 * p - 230 * p * p)
        turn.rotateByDegrees_(200 * p)
        turn.scaleBy_(1 - 0.5 * p)
        turn.concat()
        for layer in (BEHIND, UNDER, OVER):
            wear(layer, self.lost, self.t, 0)
        NSGraphicsContext.restoreGraphicsState()

    @objc.python_method
    def lose_costume(self):
        self.lost, self.lost_for, self.costume = self.costume, 0.0, None

    @objc.python_method
    def draw_snores(self, x, y):
        for i in range(3):
            p = (self.t * 0.28 + i / 3) % 1
            NSAttributedString.alloc().initWithString_attributes_("Z", {
                NSFontAttributeName: NSFont.boldSystemFontOfSize_(11 + 13 * p),
                NSForegroundColorAttributeName: color(
                    122, 126, 200, math.sin(math.pi * p))
            }).drawAtPoint_((x + 22 + 26 * p + 4 * math.sin(p * 9), y + 34 + 62 * p))

    @objc.python_method
    def draw_listening(self, x, y):
        """A pulsing red ring whenever the microphone is open."""
        ring = R + 7 + 3 * math.sin(self.t * 6)
        circle = oval(x, y, ring, ring)
        circle.setLineWidth_(3)
        color(235, 70, 80, 0.9).setStroke()
        circle.stroke()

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
        happy = self.bliss > 0 and not self.dozing
        blink = blink or self.dozing or happy
        curve = 6 if happy else -4                     # ^ ^ rather than u u
        for ex, ey, size in ((-27, 12, 9.5), (25, 11, 7.5)):     # mismatched
            ex, ey = ex + look, ey + up
            if blink:
                color(24, 20, 48).setStroke()
                lid = NSBezierPath.bezierPath()
                lid.moveToPoint_((ex - size, ey + 1))
                lid.curveToPoint_controlPoint1_controlPoint2_(
                    (ex + size, ey + 1), (ex - 4, ey + curve), (ex + 4, ey + curve))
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
        if self.costume:                               # clear of the hat
            y = min(y + 32, HEIGHT - h - 4)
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
        self.path = [(time.time(), start.x, start.y)]

    def mouseDragged_(self, _):
        if self.drag:
            sx, sy, ox, oy, moved = self.drag
            p = NSEvent.mouseLocation()
            moved = moved or math.hypot(p.x - sx, p.y - sy) > 4
            self.drag = (sx, sy, ox, oy, moved)
            self.path = self.path[-20:] + [(time.time(), p.x, p.y)]
            if moved:
                self.window().setFrameOrigin_((ox + p.x - sx, oy + p.y - sy))

    def mouseUp_(self, _):
        drag, self.drag = self.drag, None
        if not drag or not self.owner:
            return
        if drag[4]:
            vx, vy = self.flick()
            if math.hypot(vx, vy) > 700 and hasattr(self.owner, "thrown"):
                self.owner.thrown((vx, vy))
            else:
                self.owner.settle_here()
        elif hasattr(self.owner, "clicked"):
            self.owner.clicked()
        else:
            self.owner.snooze_(None)

    @objc.python_method
    def flick(self):
        """Speed of the hand over the last tenth of a second."""
        now = time.time()
        recent = [p for p in self.path if now - p[0] < 0.12]
        if len(recent) < 2:
            return 0.0, 0.0
        span = max(0.02, recent[-1][0] - recent[0][0])
        return ((recent[-1][1] - recent[0][1]) / span,
                (recent[-1][2] - recent[0][2]) / span)

    # Files dropped on him. Only their names are read; the files stay put.
    def draggingEntered_(self, info):
        return self.draggingUpdated_(info)

    def draggingUpdated_(self, info):
        p = info.draggingLocation()
        near = math.dist((p.x, p.y), (self.cx, self.cy)) < R + 45
        return (NSDragOperationCopy if near and hasattr(self.owner, "feed")
                else NSDragOperationNone)

    def performDragOperation_(self, info):
        urls = info.draggingPasteboard().readObjectsForClasses_options_([NSURL], None)
        names = [str(u.lastPathComponent()) for u in urls or [] if u.isFileURL()]
        if names:
            self.owner.feed(names)
        return bool(names)

    def rightMouseDown_(self, event):
        if self.owner:
            NSMenu.popUpContextMenu_withEvent_forView_(self.owner.menu, event, self)


class FreePanel(NSPanel):
    """macOS normally keeps windows below the menu bar. His has empty space above
    him for the balloon, so that would stop him reaching the top of the screen."""

    def constrainFrameRect_toScreen_(self, frame, _screen):
        return frame


def make_panel(frame, view):
    """A see-through window that floats above everything on every desktop."""
    panel = FreePanel.alloc().initWithContentRect_styleMask_backing_defer_(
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
        self.game = None                               # Throw, Perch or Peek
        self.act = None                                # when his impression ends
        self.role = self.unmasked = None               # who he is; who he just was
        self.unsaid = None                             # the role he has yet to perform
        self.petting, self.petted_at = Petting(), 0
        self.begging, self.begging_until = False, 0    # wants the file being dragged
        self.button_down, self.drag_count = False, 0
        self.playing = config.get("play") or {}
        self.watcher, self.diary = MacWatcher(), Diary(config)
        self.ear, self.chat = Ear(), []
        self.floating = config.get("floating") or {}
        self.plan_float()

        area = NSScreen.mainScreen().visibleFrame()
        frame = NSMakeRect(area.origin.x + area.size.width - WIDTH - 10,
                           area.origin.y + 10, WIDTH, HEIGHT)
        self.view = BubbleView.alloc().initWithFrame_(NSMakeRect(0, 0, WIDTH, HEIGHT))
        self.view.owner = self
        self.view.show_text = bool(config.get("text_bubbles", True))
        self.view.registerForDraggedTypes_([NSPasteboardTypeFileURL])
        self.panel = make_panel(frame, self.view)

        self.build_menu(config.get("name", "Blorp"))
        self.home = (frame.origin.x, frame.origin.y)
        self.panel.orderFrontRegardless()
        for interval, action in ((1 / FPS, "animate:"), (2.0, "sense:")):
            timer = NSTimer.timerWithTimeInterval_target_selector_userInfo_repeats_(
                interval, self, action, None, True)
            # Common modes keep him moving while a menu or window is open.
            NSRunLoop.currentRunLoop().addTimer_forMode_(timer, NSRunLoopCommonModes)
        self.hotkeys = None
        for combo, press, release in (
                (config.get("hotkey"), self.do_something, None),
                (config.get("talk_hotkey"), self.talk_pressed, self.talk_released)):
            if combo:
                try:
                    self.hotkeys = self.hotkeys or HotKeys()
                    self.hotkeys.add(combo, press, release)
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
        add("Talk to him…", "ask:")
        add("Float around", "float:")
        add("Chase my pointer", "chase:")
        add("Split into little bubbles", "split:")
        add("Lick the screen", "lick:")
        add("Sit on a window", "perch:")
        add("Hide and seek", "hide:")
        add("Come and be fed", "snack:")
        add("Do an impression", "perform:")
        add("Wipe the screen clean", "clean:")
        self.snooze_item = add("Pop (snooze)", "snooze:")
        self.mute_item = add("Mute voice", "mute:")
        self.mute_item.setState_(int(self.muted))
        self.text_item = add("Show text bubbles", "text:")
        self.text_item.setState_(int(self.view.show_text))
        self.menu.addItem_(NSMenuItem.separatorItem())
        add("What can you see?", "show:")
        add("What do you remember?", "recall:")
        add("Cancel all reminders", "unremind:")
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
            self.watch_for_snacks()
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
        v.bliss = max(0.0, v.bliss - 1 / FPS)
        self.tend_act()
        if v.pop is None and not v.drag:
            if self.game:
                self.tend_game()
            if not self.game or v.settled:
                self.feel_petting()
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
                self.undress()
                return
        if self.clear_at and time.time() > self.clear_at:
            v.text, self.clear_at = "", None
        if not v.dozing or int(v.t * FPS) % 3 == 0:    # snoring needs few frames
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
        happening = (self.watcher.look() if self.playing.get("react_to_mac", True)
                     else None)
        if self.tell_notices():
            return
        if self.asleep_until:
            if time.time() < self.asleep_until:
                return
            self.wake()
        self.tend_nap()
        if (self.next_float and time.time() > self.next_float
                and not self.occupied() and self.senses.idle_seconds() < 300 and not self.on_a_call()):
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
        if (happening and time.time() - self.triggers.last_spoke > 45
                and not self.triggers.quiet_now() and not self.on_a_call()):
            self.summoned_until = time.time() + 10
            self.speak(*happening)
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
                (f.get("lick_chance", 0.2), self.start_lick),
                (f.get("perch_chance", 0.2), self.start_perch),
                (f.get("hide_chance", 0.1), self.start_hide),
                (f.get("impression_chance", 0.2), self.start_impression))

    @objc.python_method
    def occupied(self):
        return bool(self.drift or self.chase or self.lick or self.game
                    or self.act or self.begging or self.view.listening or self.splitting())

    # -- games: throwing, sitting on windows, hide and seek --
    @objc.python_method
    def stop_game(self):
        """End whatever he was doing by himself, so something new can start."""
        self.game, self.begging, self.begging_until = None, False, 0
        if self.act:                                   # let him finish his line
            self.act, self.summoned_until = None, time.time() + 10
        self.view.settled = self.view.dozing = False
        self.view.gaze, self.view.hunger = None, 0.0

    @objc.python_method
    def edges(self, inset=0):
        f = (self.panel.screen() or NSScreen.mainScreen()).visibleFrame()
        return (f.origin.x + inset, f.origin.y + inset,
                f.origin.x + f.size.width - inset, f.origin.y + f.size.height - inset)

    @objc.python_method
    def move_center(self, x, y):
        self.panel.setFrameOrigin_((x - CX, y - CY))

    @objc.python_method
    def come_inside(self):
        """Go home, or just far enough in for the whole balloon to show."""
        origin, box = self.panel.frame().origin, self.roaming_box()
        home = self.home if self.rests() else (
            min(max(origin.x, box[0]), box[2]), min(max(origin.y, box[1]), box[3]))
        self.drift = Drift((origin.x, origin.y), box, 0, home)

    @objc.python_method
    def remark(self, event, detail=None):
        """Speak about a game, unless it is a quiet hour."""
        if not self.triggers.quiet_now():
            self.summoned_until = time.time() + 10
            self.speak(event, detail)

    @objc.python_method
    def thrown(self, velocity):
        self.stop_chase()
        self.stop_lick()
        self.stop_game()
        self.drift = None
        self.game = Throw(self.center(), velocity, self.edges(R))

    @objc.python_method
    def start_perch(self):
        if self.splitting():
            self.rejoin()
            return
        app = NSWorkspace.sharedWorkspace().frontmostApplication()
        number = front_window(app.processIdentifier()) if app else None
        self.start_float()                             # floats if nothing to sit on
        if number is None:
            return
        self.drift = None
        tall = NSScreen.screens()[0].frame().size.height
        self.game = Perch(self.center(), lambda: window_frame(number, tall), R,
                          self.edges()[3], self.floating.get("perch_seconds", 40))

    @objc.python_method
    def start_hide(self):
        if self.splitting():
            self.rejoin()
            return
        self.start_float()
        self.drift = None
        self.game = Peek(self.edges(), R)
        self.move_center(self.game.x, self.game.y)

    @objc.python_method
    def tend_game(self):
        """One animation step of whichever game is on."""
        game, v = self.game, self.view
        if isinstance(game, Peek):
            p = NSEvent.mouseLocation()
            game.pointer = p.x, p.y
        self.move_center(*game.step(1 / FPS))
        if isinstance(game, Perch):
            v.settled = game.seated
        if isinstance(game, Throw) and game.bumped:
            v.scale = 0.84                             # squash, then spring back
        if not game.done:
            return
        self.stop_game()
        if isinstance(game, Throw):
            self.come_inside()
            if not game.fell:                          # he already spoke about that
                self.remark("thrown", str(game.bounces))
        elif isinstance(game, Peek):
            self.come_inside()
            self.remark("found" if game.found else "hide_won")
        elif game.fell:
            self.game = Throw(self.center(), (random.uniform(-160, 160), 120),
                              self.edges(R))
            self.game.fell = True
            self.remark("fell")
        else:
            self.come_inside()

    @objc.python_method
    def clicked(self):
        if isinstance(self.game, Peek):
            self.game.find()
        elif self.view.costume:
            self.unmask()
        else:
            self.snooze_(None)

    # -- impressions --
    @objc.python_method
    def start_impression(self):
        """Slide in from the side in a disguise and perform."""
        if self.splitting():
            self.rejoin()
            return
        self.start_float()
        self.role = role = self.writer.pick_role()
        if not role:
            return                                     # an empty cast: just float
        box, v = self.roaming_box(), self.view
        side = random.choice((-1, 1))
        stage = random.uniform(40, min(280, box[2] - box[0]))
        height = random.uniform(box[1], box[3])
        self.panel.setAlphaValue_(0.0)
        self.panel.orderOut_(None)
        start = (box[0] - WIDTH if side < 0 else box[2] + WIDTH - 120, height)
        self.panel.setFrameOrigin_(start)
        self.drift = Drift(start, box, 0, (
            box[0] + stage if side < 0 else box[2] - stage, height), speed=240)
        v.costume, v.lost = role["costume"], None
        self.act = time.time() + 45                    # shorter once he has spoken
        self.unsaid = role

    @objc.python_method
    def speak_as(self, role):
        if self.utter("impression", lambda facts: self.writer.impress(role, facts),
                      still=lambda: self.view.costume and self.role is role):
            return
        self.act = time.time() + 12                    # nothing to say: just pose

    @objc.python_method
    def tend_act(self):
        v = self.view
        if v.lost:
            v.lost_for += 1 / FPS
            if v.lost_for > 1:
                v.lost = None
        if self.unmasked and not self.busy:
            who, self.unmasked = self.unmasked, None
            self.remark("unmasked", who)
        if self.unsaid and not self.busy:              # any earlier remark is over
            role, self.unsaid = self.unsaid, None
            self.speak_as(role)
        if self.act and not self.busy:
            self.act = min(self.act, time.time() + 6)  # bask in it for a moment
            if time.time() > self.act:
                self.act = None
                if self.rests():                       # otherwise he fades out in it
                    v.lose_costume()
                    self.come_inside()

    @objc.python_method
    def unmask(self):
        """Clicked while disguised: the costume flies off."""
        who = self.role["who"] if self.role else "somebody famous"
        self.act = self.unsaid = None
        self.view.lose_costume()
        self.view.scale = 0.86
        self.view.text, self.view.talking = "", False
        self.voice.stop()                              # caught mid-sentence
        self.summoned_until = time.time() + 12
        self.unmasked = who

    @objc.python_method
    def undress(self):
        self.act = self.unmasked = self.unsaid = None
        self.view.costume = self.view.lost = None

    # -- petting and feeding --
    @objc.python_method
    def feel_petting(self):
        if (not self.playing.get("petting", True) or self.chase or self.see_through
                or self.splitting() or self.view.dozing):
            return
        p = NSEvent.mouseLocation()
        touch = self.petting.feel(1 / FPS, (p.x, p.y), self.pointer_distance(), R,
                                  NSEvent.pressedMouseButtons() != 0)
        if not touch:
            return
        self.view.bliss = 2.5
        self.summoned_until = max(self.summoned_until, time.time() + 3)
        if touch == "tickled":
            self.view.scale = 0.88                     # a wriggle
        if time.time() - self.petted_at > 25:
            self.petted_at = time.time()
            self.remark(touch)

    @objc.python_method
    def watch_for_snacks(self):
        """Turn up, mouth open, when a file is being dragged. This sees only that
        a file is on the move, not which one."""
        v, now = self.view, time.time()
        pressed = bool(NSEvent.pressedMouseButtons() & 1)
        board = NSPasteboard.pasteboardWithName_(NSPasteboardNameDrag)
        if pressed and not self.button_down:
            self.drag_count = board.changeCount()
        elif pressed and not v.drag and board.changeCount() != self.drag_count:
            self.drag_count = board.changeCount()
            if (NSPasteboardTypeFileURL in (board.types() or []) and not self.occupied()
                    and not self.on_a_call()
                    and random.random() < self.playing.get("come_for_files", 0.5)):
                self.beg()
        self.button_down = pressed
        if not self.begging:
            return
        if not pressed and now > self.begging_until:
            self.stop_game()
            self.summoned_until = now + 1
            return
        p = NSEvent.mouseLocation()
        x, y = self.center()
        away = max(1.0, math.dist((x, y), (p.x, p.y)))
        v.gaze = (p.x - x) / away, (p.y - y) / away
        v.hunger = max(0.35, min(1.0, 1.3 - away / 260))

    @objc.python_method
    def beg(self, seconds=0):
        """Wait near the pointer with an open mouth."""
        self.stop_chase()
        self.stop_lick()
        self.stop_game()
        self.drift = None
        if not self.panel.isVisible():
            p, box = NSEvent.mouseLocation(), self.roaming_box()
            side = 190 if p.x < (box[0] + box[2] + WIDTH) / 2 else -190
            self.panel.setFrameOrigin_((
                min(max(p.x + side - CX, box[0]), box[2]),
                min(max(p.y - CY, box[1]), box[3])))
        self.let_clicks_through(False)
        self.begging, self.begging_until = True, time.time() + seconds

    @objc.python_method
    def feed(self, names):
        names = [clean_title("", n, self.config) or "a secret file" for n in names]
        menu = ", ".join(names[:3])
        if len(names) > 3:
            menu += f" and {len(names) - 3} more"
        self.stop_game()
        self.view.chewing = 7.0
        self.remark("fed", menu)

    # -- naps --
    @objc.python_method
    def tend_nap(self):
        """Doze when nobody is around, and wake with a start."""
        away = self.senses.idle_seconds()
        if self.view.dozing:
            if away > 3600:
                self.stop_game()                       # nobody is coming; fade away
            elif away < 20:
                self.stop_game()
                self.view.scale = 1.14
                self.summoned_until = time.time() + 4
                if random.random() < 0.5 and not self.on_a_call():
                    self.remark("startled")
        elif (300 < away < 3600 and self.playing.get("nap", True) and not self.busy
              and not self.occupied() and not self.on_a_call()
              and not screen_kept_awake()):            # such as by a film
            if not self.panel.isVisible():
                self.panel.setFrameOrigin_(self.home)
            self.view.dozing = True

    # -- messages that matter: reminders and meetings --
    @objc.python_method
    def tell_notices(self):
        if self.busy:
            return False
        reminder = self.memory.due_reminder()
        if reminder:
            what = reminder["what"]
            if self.speak("reminder_due", what, urgent=True):
                self.memory.drop_reminder(reminder)
                return True
        meeting = self.diary.look()
        return bool(meeting and self.speak("meeting_soon", meeting, urgent=True))

    # -- talking with him --
    @objc.python_method
    def talk_pressed(self):
        """Hold to speak. A quick tap opens the typing window instead."""
        self.held_since = time.time()
        if self.on_a_call():                           # never record a call
            return
        try:
            self.ear.open()
        except Exception as e:
            print(f"no microphone: {e}", file=sys.stderr)
            return
        if self.asleep_until:
            self.wake()
        self.view.listening = True

    @objc.python_method
    def talk_released(self):
        held = time.time() - getattr(self, "held_since", 0)
        self.view.listening = False
        recording = self.ear.close()
        self.summoned_until = time.time() + 12
        if held < 0.4:
            self.ask_(None)
        elif recording:
            threading.Thread(target=self.understand, args=(recording,),
                             daemon=True).start()

    @objc.python_method
    def understand(self, recording):
        try:
            words = self.writer.transcribe(recording)
        except Exception as e:
            print(f"could not make out the words: {e}", file=sys.stderr)
            return
        if words:
            AppHelper.callAfter(self.hear, words)

    @objc.python_method
    def hear(self, words):
        """Respond to something said or typed."""
        wish = parse_reminder(words)
        if wish and wish[0]:
            when, what = wish
            self.memory.remind(when, what)
            clock = time.strftime("%-I:%M %p", time.localtime(when))
            if time.strftime("%j", time.localtime(when)) != time.strftime("%j"):
                clock += time.strftime(" on %A", time.localtime(when))
            self.speak("reminder_set", f"{what}, at {clock}", urgent=True)
            return
        if wish:
            words += (" (You need a time for a reminder, and they gave none you "
                      "understood. Ask them to say something like: remind me about "
                      "the oven in 20 minutes.)")

        def answer(facts):
            line = self.writer.reply(words, facts, self.chat)
            self.chat = self.chat[-5:] + [(words, line)]
            return line
        self.utter("reply", answer, urgent=True)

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
        self.stop_game()
        self.undress()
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
        self.stop_game()
        self.undress()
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
        self.come_inside()                             # carrying the prize
        if not self.triggers.quiet_now():
            self.speak(event)

    @objc.python_method
    def stop_chase(self):
        self.chase, self.view.gaze, self.view.hunger = None, None, 0.0

    @objc.python_method
    def settle_here(self):
        """Dropped by hand: this is home now."""
        self.stop_lick()
        self.stop_game()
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
                      or self.lick or self.game or self.act or self.begging
                      or self.view.dozing or self.view.listening
                      or time.time() < self.summoned_until)
        alpha = self.panel.alphaValue() if self.panel.isVisible() else 0.0
        if wanted and alpha < 1:
            self.panel.setAlphaValue_(min(1.0, alpha + 2 / FPS))
            self.panel.orderFrontRegardless()
        elif not wanted and self.panel.isVisible():
            self.panel.setAlphaValue_(max(0.0, alpha - 1 / FPS))
            if alpha <= 1 / FPS:
                self.panel.orderOut_(None)
                self.undress()

    @objc.python_method
    def on_a_call(self):
        return bool((self.config.get("quiet") or {}).get("when_mic_in_use", True)
                    and self.ear.stream is None and mic_in_use())

    # -- speaking --
    @objc.python_method
    def speak(self, event, detail=None, urgent=False):
        """Remark on an event. True if he is going to."""
        fallback = f"{detail}!" if urgent and detail else None
        return self.utter(event, lambda facts: self.writer.write(event, facts, detail),
                          fallback, urgent)

    @objc.python_method
    def utter(self, label, compose, fallback=None, urgent=False, still=None):
        """Say whatever `compose(facts)` returns. Urgent things wake him, and show
        as text if they can't be heard. `still()` says if it is worth saying yet."""
        silent = self.muted and not self.view.show_text
        if self.busy or (silent and not urgent):
            return False                               # busy, or no way to say it
        self.busy = True
        if urgent:
            if self.asleep_until:
                self.wake()
            self.summoned_until = time.time() + 15
        self.triggers.spoke()
        facts = self.facts or self.senses.look()
        threading.Thread(target=self.work, args=(label, compose, facts, fallback, urgent,
                                                 still or (lambda: True)),
                         daemon=True).start()
        return True

    @objc.python_method
    def work(self, label, compose, facts, fallback, urgent, still):
        """Off the main thread: write the line, voice it, play it."""
        try:
            try:
                line = compose(facts)
            except Exception as e:
                if not fallback:
                    raise
                print(f"writing failed, saying it plainly: {e}", file=sys.stderr)
                line = fallback
            path = None
            if not self.muted and not self.on_a_call():
                try:
                    path = self.voice.synthesize(line)
                except Exception as e:
                    print(f"voice failed, showing text only: {e}", file=sys.stderr)
            if self.asleep_until or not still():       # popped while thinking
                if path:
                    os.remove(path)
                return
            words = strip_tags(line)
            print(f"[{label}] {line}", flush=True)
            AppHelper.callAfter(self.show_line, words, bool(path),
                                label in ("reminder_due", "meeting_soon")
                                or (urgent and not path))
            if path:
                self.voice.play(path)
            linger = 4 if path else 3 + len(words) / 14
            AppHelper.callAfter(self.line_done, linger + (6 if urgent else 0))
        except Exception as e:
            print(f"could not speak: {e}", file=sys.stderr)
        finally:
            self.busy = False

    @objc.python_method
    def show_line(self, words, talking, force_text=False):
        self.view.force_text = force_text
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
        minutes = (self.config.get("timing") or {}).get("snooze", 5)
        self.asleep_until = time.time() + minutes * 60
        self.voice.stop()
        self.drift, self.summoned_until = None, 0
        self.stop_chase()
        self.clean_up()
        self.stop_game()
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

    def text_(self, _):
        self.view.show_text = not self.view.show_text
        self.text_item.setState_(int(self.view.show_text))
        self.view.setNeedsDisplay_(True)

    def ask_(self, _):
        """A small window for typing to him."""
        name = self.config.get("name", "Blorp")
        alert = NSAlert.alloc().init()
        alert.setMessageText_(f"Say something to {name}")
        alert.setInformativeText_("Ask anything, or try: remind me about the oven "
                                  "in 20 minutes")
        field = NSTextField.alloc().initWithFrame_(NSMakeRect(0, 0, 300, 24))
        alert.setAccessoryView_(field)
        alert.addButtonWithTitle_("Say it")
        alert.addButtonWithTitle_("Never mind")
        alert.window().setInitialFirstResponder_(field)
        previous = NSWorkspace.sharedWorkspace().frontmostApplication()
        NSApplication.sharedApplication().activateIgnoringOtherApps_(True)
        said = alert.runModal() == 1000 and str(field.stringValue()).strip()
        if previous:
            previous.activateWithOptions_(0)           # back to what they were doing
        if said:
            if self.asleep_until:
                self.wake()
            self.summoned_until = time.time() + 12
            self.hear(said[:500])

    def perch_(self, _):
        if self.asleep_until:
            self.wake()
        self.start_perch()

    def hide_(self, _):
        if self.asleep_until:
            self.wake()
        self.start_hide()

    def snack_(self, _):
        if self.asleep_until:
            self.wake()
        if self.splitting():
            self.rejoin()
        else:
            self.beg(20)

    def perform_(self, _):
        if self.asleep_until:
            self.wake()
        self.start_impression()

    def unremind_(self, _):
        self.memory.drop_reminder()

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
        lock = open(os.path.join(HERE, ".running"), "w")
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            sys.exit("He is already running. Look for the bubbles in the menu bar.")
        signal.signal(signal.SIGINT, signal.SIG_DFL)
        bubble = Bubble.alloc().init()
        bubble.setup(config)
        AppHelper.runEventLoop()


if __name__ == "__main__":
    main()
