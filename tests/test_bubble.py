import math
import os
import random
import sys
import time
import unittest
from datetime import datetime
from unittest import mock

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from brain import Triggers, Writer, tidy
from drift import Chase, Drift, Lick
from hotkey import parse
from senses import clean_title, match_app
from voice import strip_tags

with open(os.path.join(ROOT, "config.yaml"), encoding="utf-8") as f:
    CONFIG = yaml.safe_load(f)
NOON = datetime(2026, 12, 28, 12).timestamp()
FACTS = {"app": "Safari", "minutes_in_this_app": 3, "app_switches_last_2_min": 0,
         "battery": {"percent": 80, "plugged_in": False}}


class Privacy(unittest.TestCase):
    def test_titles(self):
        self.assertEqual(clean_title("Safari", "Otters", CONFIG), "Otters")
        self.assertIsNone(clean_title("Mail", "Re: hello", CONFIG))
        self.assertIsNone(clean_title("Safari", "My BANK login", CONFIG))
        self.assertEqual(clean_title("Safari", "To pat@example.com 6505551234", CONFIG),
                         "To (address) (number)")

    def test_banner_yields_only_an_app_name(self):
        known = {"Mail", "Slack", "Calendar", "Microsoft Teams"}
        self.assertEqual(match_app("Slack, Pat, lunch?", known), "Slack")
        self.assertIsNone(match_app("Pat Smith, secret stuff", known))
        self.assertIsNone(match_app("Mailing list secrets", known))


class Timing(unittest.TestCase):
    def setUp(self):
        self.t = Triggers(CONFIG, now=NOON)
        self.t.next_chatter = NOON + 1e6

    def check(self, after=600, idle=0, note=None, **facts):
        return self.t.check({**FACTS, **facts}, idle, note, now=NOON + after)

    def test_silence(self):
        flat = {"percent": 5, "plugged_in": False}
        self.assertIsNone(self.check(after=60, battery=flat))         # cooldown
        self.assertIsNone(self.check(idle=400, battery=flat))         # nobody there
        self.assertIsNone(self.check(after=12 * 3600, battery=flat))  # midnight
        self.assertIsNone(self.check())                               # dull moment

    def test_events(self):
        flat = {"percent": 15, "plugged_in": False}
        self.assertEqual(self.check(battery=flat)[0], "battery_low")
        self.assertIsNone(self.check(battery=flat))                   # only once
        self.assertEqual(self.check(minutes_in_this_app=61)[0], "long_haul")
        self.assertIsNone(self.check(minutes_in_this_app=62))         # only once
        self.assertEqual(self.check(app_switches_last_2_min=12)[0], "flapping")
        self.check(idle=700)
        self.assertEqual(self.check()[0], "welcome_back")
        with mock.patch("random.random", return_value=0.1):
            self.assertEqual(self.check(note="Slack"), ("notification", "Slack"))
        self.t.next_chatter = NOON
        self.assertEqual(self.check()[0], "chatter")


class Floating(unittest.TestCase):
    def test_stays_in_box_moves_gently_and_gets_home(self):
        box, home = (0, 0, 1236, 600), (1226, 10)
        for seed in range(100):
            random.seed(seed)
            d, last, spread = Drift(home, box, 45, home), home, 0
            for _ in range(20 * 120):
                x, y = d.step(1 / 20)
                self.assertTrue(0 <= x <= 1236 and 0 <= y <= 600)
                self.assertLess(abs(x - last[0]) + abs(y - last[1]), 6)
                spread, last = max(spread, home[0] - x), (x, y)
                if d.done:
                    break
            self.assertTrue(d.done, f"seed {seed} never got home")
            self.assertEqual(last, home)
            self.assertGreater(spread, 100)

    def test_without_a_home_it_ends_where_it_is(self):
        d = Drift((50, 50), (0, 0, 500, 500), 1)
        for _ in range(25):
            end = d.step(1 / 20)
        self.assertTrue(d.done)
        self.assertNotEqual(end, (50, 50))


class Hunting(unittest.TestCase):
    SCREEN = (0, 0, 1536, 960)

    def hunt(self, pointer, start=(800, 500), seconds=15):
        c, last = Chase(start, self.SCREEN, seconds), start
        for i in range(20 * 60):
            at = c.step(1 / 20, pointer(i / 20))
            self.assertLess(abs(at[0] - last[0]) + abs(at[1] - last[1]), 22)
            last = at
            if c.caught or c.escaped:
                return c
        self.fail("the chase never ended")

    def test_catches_a_still_pointer_anywhere(self):
        for spot in ((100, 100), (0, 0), (1536, 960), (1536, 0), (700, 959)):
            self.assertTrue(self.hunt(lambda t: spot).caught, spot)

    def test_gives_up(self):
        fast = self.hunt(lambda t: (768 + 700 * math.cos(t * 3), 480 + 400 * math.sin(t * 3)),
                         seconds=5)
        self.assertTrue(fast.escaped or fast.caught)
        self.assertTrue(self.hunt(lambda t: (3000, 500)).escaped)     # other display


class Licking(unittest.TestCase):
    def test_every_lick_lands_inside_its_bounds(self):
        for seed in range(200):
            random.seed(seed)
            area = (100, 20, 1300, 700)
            start = random.uniform(100, 1300), random.uniform(20, 700)
            lick = Lick(start, area, 5)
            x0, y0, x1, y1 = lick.bounds()
            numbers, last = set(), start
            for _ in range(20 * 30):
                x, y, number = lick.step(1 / 20)
                self.assertLess(math.dist((x, y), last), 60)          # no jumps
                last = x, y
                if number is not None:
                    numbers.add(number)
                    self.assertTrue(x0 <= x <= x1 and y0 <= y <= y1)
                if lick.done:
                    break
            self.assertTrue(lick.done)
            self.assertEqual(numbers, set(range(5)))


class Shortcut(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(parse("cmd+b"), (11, 0x100))
        self.assertEqual(parse("Ctrl + Cmd + B"), (11, 0x1100))
        for bad in ("b", "cmd+", "hyper+b"):
            with self.assertRaises(ValueError):
                parse(bad)


class Words(unittest.TestCase):
    def test_text(self):
        self.assertEqual(tidy('<think>hm</think> "[giggles] *Hi* there"'),
                         "[giggles] Hi there")
        self.assertEqual(strip_tags("[gasps] Oh [giggles] , no!"), "Oh, no!")

    def test_absurdity_ratio(self):
        random.seed(1)
        w = Writer.__new__(Writer)
        w.config = CONFIG
        absurd = sum(w.pick_mode("chatter") == "absurd" for _ in range(5000)) / 5000
        self.assertAlmostEqual(absurd, 0.8, delta=0.03)
        self.assertEqual(w.pick_mode("battery_low"), "useful")


if __name__ == "__main__":
    unittest.main()
