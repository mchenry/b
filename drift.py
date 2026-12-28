"""How the bubble moves: slow floats, pointer chases, and licking the screen."""
import math
import random


class Drift:
    """Wanders inside `box` (min x, min y, max x, max y) for `seconds`, then
    heads to `home`. With no home it simply finishes where it is."""

    def __init__(self, start, box, seconds, home=None, speed=65):
        self.x, self.y = start
        self.box, self.left, self.home, self.speed = box, seconds, home, speed
        self.vx = self.vy = 0.0
        self.done = False
        # A chase can end outside the box; ease back in rather than jump.
        self.limits = (min(box[0], self.x), min(box[1], self.y),
                       max(box[2], self.x), max(box[3], self.y))
        self.pick_target()

    def pick_target(self):
        x0, y0, x1, y1 = self.box
        self.target = random.uniform(x0, x1), random.uniform(y0, y1)

    def step(self, dt):
        """Advance and return the new (x, y)."""
        self.left -= dt
        going_home = self.left <= 0
        if going_home:
            if self.home is None:
                self.done = True
                return self.x, self.y
            self.target = self.home
        dx, dy = self.target[0] - self.x, self.target[1] - self.y
        distance = math.hypot(dx, dy)
        if going_home and distance < 1.5:
            self.done = True
            self.x, self.y = self.home
            return self.x, self.y
        if not going_home and distance < 60:
            self.pick_target()
        # Ease toward the wanted velocity, which makes the path curve; slow down
        # on arrival at home.
        pace = min(self.speed, distance * 1.2 + 4) if going_home else self.speed
        ease = min(1.0, dt * (3 if going_home else 0.9))
        self.vx += (dx / max(distance, 1e-6) * pace - self.vx) * ease
        self.vy += (dy / max(distance, 1e-6) * pace - self.vy) * ease
        x0, y0, x1, y1 = self.limits
        self.x = min(max(self.x + self.vx * dt, x0), x1)
        self.y = min(max(self.y + self.vy * dt, y0), y1)
        return self.x, self.y


class Lick:
    """A plan of several licks near `start`. Tracks the tip of the tongue, which
    stays inside `area` (min x, min y, max x, max y)."""

    def __init__(self, start, area, count=5):
        x0, y0, x1, y1 = area

        def inside(x, y):
            return min(max(x, x0), x1), min(max(y, y0), y1)
        middle = inside(min(max(start[0], x0 + 130), x1 - 130),
                        min(max(start[1], y0 + 100), y1 - 100))
        self.moves, here = [], start                # from, to, seconds, number, bend
        for number in range(count):
            a = inside(middle[0] + random.uniform(-130, 130),
                       middle[1] + random.uniform(-90, 60))
            angle = math.radians(random.uniform(55, 125)) * random.choice((1, 1, -1))
            length = random.uniform(120, 200)
            b = inside(a[0] + length * math.cos(angle), a[1] + length * math.sin(angle))
            unhurried = max(1.0 if number == 0 else 0.45, math.dist(here, a) / 450)
            self.moves.append((here, a, unhurried, None, 0))
            self.moves.append((a, b, random.uniform(0.9, 1.3), number,
                               random.uniform(-22, 22)))
            here = b
        self.t, self.done = 0.0, False

    def bounds(self):
        """Every place a lick can reach, as min x, min y, max x, max y."""
        spots = [p for a, b, _, number, _ in self.moves if number is not None
                 for p in (a, b)]
        xs, ys = [p[0] for p in spots], [p[1] for p in spots]
        return min(xs) - 22, min(ys) - 22, max(xs) + 22, max(ys) + 22

    def step(self, dt):
        """Advance; returns x, y, and the number of the lick (None = in the air)."""
        self.t += dt
        while self.moves and self.t > self.moves[0][2]:
            self.t -= self.moves[0][2]
            last = self.moves.pop(0)
        if not self.moves:
            self.done = True
            return (*last[1], None)
        a, b, seconds, number, bend = self.moves[0]
        p = self.t / seconds
        p = p * p * (3 - 2 * p)                      # start and stop gently
        side = bend * math.sin(math.pi * p)
        length = max(1.0, math.dist(a, b))
        return (a[0] + (b[0] - a[0]) * p - (b[1] - a[1]) / length * side,
                a[1] + (b[1] - a[1]) * p + (b[0] - a[0]) / length * side, number)


class Chase:
    """Hunts the pointer in little lunges until it is `caught` or `escaped`.
    Works with the centre of the bubble; `screen` is min x, min y, max x, max y."""
    REACH = 26                               # close enough to bite
    MOUTH = 22                               # the mouth is this far below centre
    EDGE = 15                                # may hang off the screen, but not vanish

    def __init__(self, start, screen, seconds=15, speed=210):
        self.x, self.y = start
        self.screen, self.left, self.speed = screen, seconds, speed
        self.vx = self.vy = self.t = 0.0
        self.distance = math.inf
        self.caught = self.escaped = False

    def step(self, dt, pointer):
        """Advance toward `pointer` and return the new (x, y)."""
        self.t += dt
        self.left -= dt
        x0, y0, x1, y1 = self.screen
        px, py = pointer
        on_screen = x0 <= px <= x1 and y0 <= py <= y1
        tx = min(max(px, x0 + self.EDGE), x1 - self.EDGE)
        ty = min(max(py + self.MOUTH, y0 + self.EDGE), y1 - self.EDGE)
        dx, dy = tx - self.x, ty - self.y
        self.distance = math.hypot(dx, dy)
        if on_screen and self.distance < self.REACH:
            self.caught = True
        elif self.left <= 0:
            self.escaped = True
        else:
            pace = self.speed * (0.6 + 0.6 * abs(math.sin(self.t * 2.2)))
            ease = min(1.0, dt * 4)
            self.vx += (dx / max(self.distance, 1e-6) * pace - self.vx) * ease
            self.vy += (dy / max(self.distance, 1e-6) * pace - self.vy) * ease
            self.x += self.vx * dt
            self.y += self.vy * dt
        return self.x, self.y
