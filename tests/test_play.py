import math
import os
import random
import sys
import unittest
from datetime import datetime
from types import SimpleNamespace
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from brain import EVENT_FORMATS, EVENTS, NOTICES, Triggers, Writer
from happenings import MacWatcher
from memory import Memory
from play import Peek, Perch, Petting, Throw
from talk import RATE, parse_reminder, to_wav

BOX = (52, 52, 1484, 880)
STATE = {"power": True, "sound": "the built-in speakers", "screens": 1, "disks": 1,
         "dark": False, "volume": 0.5}


class Games(unittest.TestCase):
    def test_throw_bounces_and_settles_inside(self):
        for seed in range(100):
            random.seed(seed)
            t = Throw((700, 500), (random.uniform(-5000, 5000),
                                   random.uniform(-5000, 5000)), BOX)
            for _ in range(20 * 10):
                x, y = t.step(1 / 20)
                self.assertTrue(BOX[0] <= x <= BOX[2] and BOX[1] <= y <= BOX[3])
                if t.done:
                    break
            self.assertTrue(t.done)
            self.assertGreater(t.bounces, 0)

    def test_perch_rides_and_falls(self):
        window = [(300, 200, 700, 400)]
        p = Perch((900, 100), lambda: window[0], 52, 930, seconds=3)
        for _ in range(100):
            if p.seated:
                break
            p.step(1 / 20)
        self.assertTrue(p.seated)
        self.assertAlmostEqual(p.y, 200 + 400 + 47, delta=7)
        window[0] = (400, 250, 700, 400)
        for _ in range(20):
            p.step(1 / 20)
        self.assertAlmostEqual(p.y, 697, delta=2)              # came along
        window[0] = None
        p.step(1 / 20)
        self.assertTrue(p.fell and p.done)

    def test_perch_on_a_full_screen_window_stays_visible_then_leaves(self):
        p = Perch((900, 100), lambda: (0, 0, 1536, 930), 52, 930, seconds=1)
        for _ in range(200):
            p.step(1 / 20)
            if p.done:
                break
        self.assertTrue(p.done and not p.fell)
        self.assertAlmostEqual(p.y, 878, delta=2)

    def play_peek(self, pointer):
        random.seed(3)
        g, most = Peek((0, 0, 1536, 930), 52), 0
        for _ in range(20 * 90):
            g.pointer = pointer(g)
            g.step(1 / 20)
            most = max(most, g.out)
            if g.done:
                return g, most
        self.fail("never ended")

    def test_hide_and_seek(self):
        g, most = self.play_peek(lambda g: (768, 465))
        self.assertTrue(g.done and not g.found and most == 1)
        g, most = self.play_peek(lambda g: (g.x, g.y))         # ducks every time
        self.assertLess(most, 1)
        g.find()
        self.assertTrue(g.found)

    def stroke(self, speed, seconds=4, pressed=False):
        p, x, way, felt = Petting(), 0.0, 1, []
        for _ in range(int(20 * seconds)):
            x += way * speed / 20
            if abs(x) > 40:
                way, x = -way, math.copysign(40, x)
            felt.append(p.feel(1 / 20, (x, 0), abs(x), 52, pressed))
        return [f for f in felt if f]

    def test_petting(self):
        self.assertEqual(set(self.stroke(500)), {"petted"})
        self.assertEqual(self.stroke(500, pressed=True), [])
        self.assertEqual(self.stroke(0), [])
        p = Petting()                                          # just passing over
        self.assertFalse(any(p.feel(1 / 20, (x, 0), abs(x), 52, False)
                             for x in range(-600, 600, 60)))


class Happenings(unittest.TestCase):
    def changes(self, *states):
        w, now = MacWatcher(), 1000.0
        w.looked, seen = now, []
        for state in states:
            now += state.pop("gap", 2)
            seen.append(w.look(now, {**STATE, **state}))
        return seen

    def test_changes(self):
        self.assertEqual(self.changes({}, {}), [None, None])
        self.assertEqual(self.changes({}, {"power": False}, {"power": False}),
                         [None, ("unplugged", None), None])
        self.assertEqual(self.changes({}, {"screens": 2})[1], ("screen_added", None))
        self.assertEqual(self.changes({}, {"sound": "AirPlay"})[1],
                         ("sound_moved", "AirPlay"))
        self.assertEqual(self.changes({}, {"disks": 2}, {"disks": 1})[1:],
                         [("disk_added", None), None])
        self.assertEqual(self.changes({}, {"dark": True})[1], ("went_dark", None))
        self.assertEqual(self.changes({}, {"gap": 600, "dark": True})[1],
                         ("mac_woke", None))

    def test_volume_waits_until_it_settles(self):
        v = [{"volume": x} for x in (0.5, 0.6, 0.7, 0.8, 0.8, 0.8)]
        self.assertEqual(self.changes(*v), [None] * 4 + [("volume_up", None), None])
        self.assertEqual(self.changes({"volume": None}, {"volume": 0.9}), [None, None])

    def test_typing_frenzy_once(self):
        noon = datetime(2026, 12, 28, 12).timestamp()
        t = Triggers({}, now=noon)
        t.next_chatter = noon + 1e6
        fast = {"app": "Pages", "typing": "furiously"}
        self.assertEqual(t.check(fast, 0, now=noon + 600), ("typing_frenzy", None))
        self.assertIsNone(t.check(fast, 0, now=noon + 1200))


class Reminders(unittest.TestCase):
    NOW = datetime(2026, 12, 28, 16, 30).timestamp()

    def test_parsing(self):
        for text, clock, what in (
                ("remind me about the oven in 20 minutes", "28 16:50", "the oven"),
                ("In half an hour, remind me to call Sam.", "28 17:00", "call Sam"),
                ("Remind me at 5:15 pm to leave", "28 17:15", "leave"),
                ("remind me to stretch at 6", "28 18:00", "stretch"),
                ("remind me to stretch at 3", "29 15:00", "stretch"),
                ("remind me at 9 am to vote", "29 09:00", "vote"),
                ("Remind me in an hour and a half to feed the cat", "28 18:00",
                 "feed the cat"),
                ("set a reminder in 90 seconds", "28 16:31", None)):
            when, got = parse_reminder(text, self.NOW)
            self.assertEqual(datetime.fromtimestamp(when).strftime("%d %H:%M"), clock, text)
            if what:
                self.assertEqual(got, what)
        self.assertEqual(parse_reminder("remind me to buy milk", self.NOW), (None, None))
        self.assertIsNone(parse_reminder("what is a duck?", self.NOW))

    def test_kept_until_told(self):
        m = Memory(None)
        m.remind(200, "later")
        m.remind(100, "oven")
        self.assertIsNone(m.due_reminder(50))
        m.forget()                                             # not the reminders
        first = m.due_reminder(300)
        self.assertEqual(first["what"], "oven")
        m.drop_reminder(first)
        self.assertEqual(m.due_reminder(300)["what"], "later")
        self.assertIn("later", m.describe())

    def writer(self, says):
        w = Writer.__new__(Writer)
        w.config, w.memory, w.persona = {"own_lines": 1}, Memory(None), "persona"
        answer = SimpleNamespace(choices=[SimpleNamespace(
            message=SimpleNamespace(content=says))])
        w.client = mock.Mock()
        w.client.chat.completions.create.return_value = answer
        return w

    def test_the_message_always_gets_through(self):
        w = self.writer("[gasps] The time has come!")
        self.assertIn("the oven", w.write("reminder_due", {}, "the oven"))
        self.assertIn("Budget chat", w.write(
            "meeting_soon", {}, "Budget chat, in 5 minutes, at 4:30 PM"))
        w = self.writer("[gasps] Your Oven calls!")
        self.assertEqual(w.write("reminder_due", {}, "the oven"), "[gasps] Your Oven calls!")

    def test_every_event_is_ready(self):
        w = self.writer("x")
        for event in EVENTS:
            form = w.pick_format({"app": "Pages"}, event)
            prompt = w.build_prompt(event, {"app": "Pages"}, "THING", form)
            self.assertIn("Goal:", prompt)
            if event in NOTICES:
                self.assertEqual(EVENT_FORMATS[event], "notice")
                self.assertIn("THING", prompt)

    def test_recordings(self):
        import numpy
        self.assertIsNone(to_wav([]))
        self.assertIsNone(to_wav([numpy.zeros((RATE, 1), "int16")]))
        wav = to_wav([numpy.full((RATE, 1), 3000, "int16")])
        self.assertEqual(wav.read(4), b"RIFF")


if __name__ == "__main__":
    unittest.main()
