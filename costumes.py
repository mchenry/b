"""Terrible disguises, drawn around (0, 0) on top of a bubble of radius 52.

Each costume is up to three functions: what goes behind him, what covers his face
but not his eyes, and what goes on top of everything. `jaw` is how far his mouth has
dropped, so things hanging below it can move along."""
import math

from AppKit import NSBezierPath, NSColor
from Foundation import NSMakeRect


def color(r, g, b, a=1.0):
    return NSColor.colorWithSRGBRed_green_blue_alpha_(r / 255, g / 255, b / 255, a)


def oval(x, y, rx, ry):
    return NSBezierPath.bezierPathWithOvalInRect_(
        NSMakeRect(x - rx, y - ry, rx * 2, ry * 2))


def trace(*steps, closed=True):
    """A path: (x, y) is a corner, (x, y, c1x, c1y, c2x, c2y) a curve to (x, y)."""
    path = NSBezierPath.bezierPath()
    path.moveToPoint_(steps[0])
    for step in steps[1:]:
        if len(step) == 2:
            path.lineToPoint_(step)
        else:
            path.curveToPoint_controlPoint1_controlPoint2_(
                step[:2], step[2:4], step[4:])
    if closed:
        path.closePath()
    return path


def paint(path, fill, line=None, width=1.5):
    if fill:
        fill.setFill()
        path.fill()
    if line:
        line.setStroke()
        path.setLineWidth_(width)
        path.setLineJoinStyle_(1)
        path.setLineCapStyle_(1)
        path.stroke()


INK = 24, 22, 36
BONE = 240, 236, 222


def skull(x, y, size):
    s = size / 10
    paint(oval(x, y + 2 * s, 10 * s, 9 * s), color(*BONE), color(120, 112, 96), 1)
    paint(trace((x - 5 * s, y - 4 * s), (x + 5 * s, y - 4 * s), (x + 4 * s, y - 12 * s),
                (x - 4 * s, y - 12 * s)), color(*BONE), color(120, 112, 96), 1)
    for dx in (-4, 4):
        paint(oval(x + dx * s, y + 1 * s, 2.8 * s, 3.2 * s), color(*INK))
    paint(trace((x, y - 2 * s), (x + 1.6 * s, y - 5 * s), (x - 1.6 * s, y - 5 * s)),
          color(*INK))
    for dx in (-1.6, 1.6):
        paint(trace((x + dx * s, y - 8 * s), (x + dx * s, y - 12 * s), closed=False),
              None, color(*INK), 0.8)


# -- Hamlet: ruff, velvet cap with a feather, and a small friend --
def hamlet_behind(t, jaw):
    for i in range(13):
        a = math.radians(192 + i * 13)
        paint(oval(57 * math.cos(a), -jaw / 2 + (57 + jaw / 2) * math.sin(a), 11, 11),
              color(250, 250, 252), color(186, 186, 206), 1.2)


def hamlet_over(t, jaw):
    sway = 4 * math.sin(t * 2)
    feather = trace((30, 46), (74 + sway, 78, 44, 74, 62 + sway, 90),
                    (30, 46, 74 + sway, 62, 52, 50))
    paint(feather, color(214, 60, 70), color(140, 28, 44), 1.2)
    paint(trace((33, 48), (68 + sway, 76, 44, 64, 56, 72), closed=False), None,
          color(140, 28, 44), 1)
    cap = trace((-44, 30), (-50, 54, -58, 34, -60, 48), (30, 64, -34, 74, 4, 76),
                (45, 30, 52, 56, 52, 40), (-44, 30, 22, 44, -22, 44))
    paint(cap, color(44, 36, 66), color(*INK))
    paint(trace((-44, 31), (45, 31, -22, 45, 22, 45), closed=False), None,
          color(206, 168, 72), 4)
    skull(66, -26 + 2 * math.sin(t * 1.4), 12)


# -- Sherlock Holmes: deerstalker and a pipe --
def sherlock_over(t, jaw):
    tweed, dark = color(150, 112, 74), color(92, 64, 40)
    paint(trace((-38, 32), (-72, 24, -52, 36, -66, 34), (-42, 24, -62, 16, -50, 18)),
          tweed, dark)
    paint(trace((38, 32), (72, 24, 52, 36, 66, 34), (42, 24, 62, 16, 50, 18)),
          tweed, dark)
    dome = trace((-46, 28), (0, 72, -46, 56, -26, 72), (46, 28, 26, 72, 46, 56),
                 (-46, 28, 22, 40, -22, 40))
    paint(dome, tweed, dark)
    for bend in (-24, 0, 24):                                    # the check
        paint(trace((bend, 36), (bend * 0.35, 70, bend * 1.1, 52, bend * 0.8, 62),
                    closed=False), None, color(92, 64, 40, 0.6), 1.5)
    paint(trace((-42, 48), (42, 48, -20, 58, 20, 58), closed=False), None,
          color(92, 64, 40, 0.6), 1.5)
    for side in (-1, 1):
        paint(trace((0, 72), (side * 16, 80), (side * 14, 66)), tweed, dark, 1.2)
    paint(oval(0, 72, 4, 4), dark)
    paint(trace((22, -22 - jaw / 2), (58, -36, 38, -28 - jaw / 2, 48, -42), closed=False),
          None, color(70, 42, 26), 5)
    paint(trace((50, -18), (70, -18), (67, -40, 72, -28, 72, -36), (53, -40, 64, -45, 56, -45)),
          color(112, 62, 34), color(60, 34, 20))
    for i in range(3):
        p = (t * 0.35 + i / 3) % 1
        r = 3 + 6 * p
        paint(oval(60 + 5 * math.sin(p * 7), -12 + 46 * p, r, r),
              color(225, 225, 235, 0.75 * (1 - p)))


# -- Dracula: cape with a tall collar, widow's peak, bow tie --
def dracula_behind(t, jaw):
    for side in (-1, 1):
        x = lambda v: side * v
        paint(trace((x(8), -58 - jaw), (x(62), -44 - jaw / 2), (x(76), 50, x(58), -10, x(66), 24),
                    (x(38), 14, x(60), 40, x(46), 28)), color(28, 22, 40), color(*INK))
        paint(trace((x(20), -50 - jaw), (x(56), -36 - jaw / 2), (x(69), 38, x(54), -8, x(60), 18),
                    (x(36), 8, x(56), 30, x(44), 20)), color(170, 24, 44))


def dracula_over(t, jaw):
    paint(trace((-50, 16), (0, 58, -48, 46, -26, 58), (50, 16, 26, 58, 48, 46),
                (22, 38, 44, 30, 34, 40), (0, 22, 12, 36, 6, 30),
                (-22, 38, -6, 30, -12, 36), (-50, 16, -34, 40, -44, 30)),
          color(26, 24, 38), color(12, 10, 20))
    paint(trace((-26, 47), (10, 52, -14, 53, -2, 54), closed=False), None,
          color(120, 124, 170, 0.8), 2.5)
    y = -52 - jaw
    for side in (-1, 1):
        paint(trace((0, y), (side * 18, y + 9), (side * 18, y - 9)),
              color(200, 30, 50), color(110, 10, 26), 1.2)
    paint(oval(0, y, 4.5, 4.5), color(150, 18, 38))


# -- Napoleon: the hat, worn sideways, and epaulettes --
def napoleon_behind(t, jaw):
    for side in (-1, 1):
        for i in range(6):
            x = side * (42 + i * 5)
            paint(trace((x, -30), (x + side * 2, -47 - 2 * math.sin(t * 3 + i)),
                        closed=False), None, color(196, 148, 40), 3)
        paint(oval(side * 54, -29, 18, 7), color(232, 190, 76), color(150, 108, 24), 1.2)


def napoleon_over(t, jaw):
    paint(trace((-78, 22), (0, 82, -58, 40, -44, 82), (78, 22, 44, 82, 58, 40),
                (-78, 22, 36, 44, -36, 44)), color(34, 32, 48), color(*INK))
    paint(trace((-78, 22), (78, 22, -36, 44, 36, 44), closed=False), None,
          color(224, 186, 84), 3.5)
    for r, shade in ((10, (206, 44, 56)), (7, (250, 250, 250)), (3.8, (48, 76, 170))):
        paint(oval(0, 58, r, r), color(*shade))
    paint(trace((0, 48), (0, 38), closed=False), None, color(224, 186, 84), 3)


# -- Einstein: hair in every direction and a great mustache --
def einstein_behind(t, jaw):
    points = []
    for i in range(35):
        a = math.radians(-22 + i * 224 / 34)
        r = (76 + 5 * math.sin(i * 2.7) + 2 * math.sin(t * 3 + i)) if i % 2 else 58
        points.append((r * math.cos(a), r * math.sin(a)))
    paint(trace(*points), color(244, 244, 248), color(178, 180, 198), 1.4)


def einstein_over(t, jaw):
    for x, tilt in ((-27, 3), (25, -3)):
        paint(trace((x - 13, 25 - tilt), (x + 13, 25 + tilt, x - 6, 35, x + 6, 35),
                    (x - 13, 25 - tilt, x + 5, 28, x - 5, 28)),
              color(236, 236, 242), color(178, 180, 198), 1)
    twitch = 1.5 * math.sin(t * 5)
    paint(trace((0, -1), (32, -9 + twitch, 12, 6, 26, 4), (22, -18, 34, -14, 28, -18),
                (0, -14, 14, -20, 6, -18), (-22, -18, -6, -18, -14, -20),
                (-32, -9 + twitch, -28, -18, -34, -14), (0, -1, -26, 4, -12, 6)),
          color(240, 240, 246), color(170, 172, 190), 1.4)
    for x in (-20, -10, 10, 20):
        paint(trace((x * 0.8, -3), (x, -15), closed=False), None,
              color(190, 192, 208), 1)


# -- A detective from a black-and-white film: fedora and a turned-up collar --
def noir_over(t, jaw):
    drop = jaw
    for side in (-1, 1):
        x = lambda v: side * v
        paint(trace((x(2), -56 - drop), (x(56), -40 - drop / 2), (x(66), -2), (x(42), -20),
                    (x(20), -48 - drop, x(40), -34 - drop / 2, x(30), -42 - drop)),
              color(192, 164, 118), color(112, 90, 58))
    paint(trace((-40, 32), (-30, 72, -42, 54, -42, 70), (2, 66, -18, 74, -8, 66),
                (32, 70, 12, 66, 22, 74), (42, 32, 44, 66, 42, 50)),
          color(96, 98, 112), color(46, 46, 58))
    paint(trace((-41, 32), (42, 32), (43, 43), (-41, 43)), color(30, 30, 42))
    paint(trace((-72, 26), (70, 34, -40, 46, 40, 44), (-72, 26, 40, 20, -40, 14)),
          color(112, 114, 130), color(46, 46, 58))


# -- Pirate captain: three-cornered hat and an eye patch --
def pirate_over(t, jaw):
    for end in ((2, 34), (50, 6)):                               # strap, clear of the good eye
        paint(trace((26, 14), end, closed=False), None, color(*INK), 3)
    paint(trace((13, 20), (39, 17), (36, 2, 40, 8, 40, 4), (16, 4, 28, -4, 20, -2)),
          color(*INK), color(60, 56, 80), 1)
    paint(trace((-70, 32), (-34, 66, -56, 40, -50, 62), (0, 80, -22, 66, -12, 80),
                (34, 66, 12, 80, 22, 66), (70, 32, 50, 62, 56, 40),
                (-70, 32, 34, 24, -34, 24)), color(40, 34, 52), color(*INK))
    paint(trace((-70, 32), (70, 32, -34, 24, 34, 24), closed=False), None,
          color(222, 180, 72), 4)
    for side in (-1, 1):
        paint(trace((-side * 13, 41), (side * 13, 53), closed=False), None, color(*BONE), 3)
    skull(0, 52, 9)
    paint(oval(-54, -14, 6, 8), None, color(236, 190, 70), 3)


# -- A ghost: a bedsheet that isn't quite long enough --
def ghost_under(t, jaw):
    hem, steps = -9, [(-58, -10)]
    steps.append((0, 60, -66, 32, -40, 60))
    steps.append((58, -10, 40, 60, 66, 32))
    for i in range(5):
        x = 58 - (i + 1) * 23.2
        sway = 3 * math.sin(t * 2 + i)
        steps.append((x, hem, x + 18, hem - 13 + sway, x + 6, hem - 13 + sway))
    paint(trace(*steps), color(250, 250, 255, 0.97), color(178, 182, 214))
    for x0, y0, x1, y1 in ((-40, 38, -48, 6), (4, 50, 0, 10), (42, 36, 48, 6)):
        paint(trace((x0, y0), (x1, y1, x0 - 4, y0 - 10, x1, y1 + 12), closed=False),
              None, color(206, 210, 232), 1.5)
    for x, y, r in ((-27, 12, 14), (25, 11, 12)):                # eye holes
        paint(oval(x, y, r, r), color(150, 152, 208), color(150, 154, 190), 1.2)


BEHIND = {"hamlet": hamlet_behind, "dracula": dracula_behind,
          "napoleon": napoleon_behind, "einstein": einstein_behind}
UNDER = {"ghost": ghost_under}
OVER = {"hamlet": hamlet_over, "sherlock": sherlock_over, "dracula": dracula_over,
        "napoleon": napoleon_over, "einstein": einstein_over, "noir": noir_over,
        "pirate": pirate_over}
COSTUMES = sorted({*BEHIND, *UNDER, *OVER})


def wear(layer, name, t, jaw):
    """Draw one layer (BEHIND, UNDER or OVER) of a costume, if it has it."""
    if name in layer:
        layer[name](t, jaw)
