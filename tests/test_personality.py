import json
import os
import random
import stat
import sys
import tempfile
import unittest
from datetime import date, datetime, timezone
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import brain
from almanac import moon, special_day
from brain import FORMATS, Writer, split_note
from memory import Memory

NOON = datetime(2026, 12, 28, 12).timestamp()
FACTS = {"app": "Excel", "time": "noon", "battery": {"percent": 50}, "moon": "full moon",
         "open_apps": 9, "sunset": "4:39 PM", "days_since_restart": 3}


def writer():
    w = Writer.__new__(Writer)
    w.config, w.memory = {}, Memory(None)
    return w


class Remembering(unittest.TestCase):
    def test_survives_restart_privately_and_can_be_erased(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "memory.json")
            m = Memory(path)
            m.add_line("[giggles] Hi", "reaction", "I ate a semicolon")
            life = m.life()
            m.save()
            self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)
            again = Memory(path)
            self.assertEqual(again.life(), life)
            self.assertIn("semicolon", again.some_notes()[0])
            again.forget()
            self.assertEqual(Memory(path).data["notes"], [])

    def test_damaged_file_is_kept(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "memory.json")
            with open(path, "w") as f:
                f.write("{oops")
            with mock.patch("builtins.print"):
                self.assertEqual(Memory(path).data["lines"], [])
            self.assertTrue(os.path.exists(path + ".damaged"))

    def test_limits(self):
        m = Memory(None)
        for i in range(100):
            m.add_line(f"line {i}", "reaction", chr(97 + i % 26) * (i + 4) + " z" * 200)
        self.assertEqual((len(m.data["lines"]), len(m.data["notes"])), (30, 40))
        self.assertEqual(len(m.data["notes"][0]["note"]), 120)

    def test_near_duplicate_notes_are_dropped(self):
        m = Memory(None)
        for note in ("I once tried to marry a very shiny paperclip.",
                     "I tried to marry a shiny paperclip once",
                     "A pigeon owes me three buttons"):
            m.add_line("x", "reaction", note)
        self.assertEqual(len(m.data["notes"]), 2)

    def test_visits(self):
        m = Memory(None)
        for i in range(4):
            m.visit("Excel", NOON + i * 600)
            m.visit("Excel", NOON + i * 600 + 5)          # a quick flip: not counted
        self.assertEqual(m.visit_facts("Excel", NOON)["times_opened_this_app_today"], 4)
        m.visit("Excel", NOON + 8 * 86400)
        self.assertEqual(len(m.data["visits"]), 1)        # old days are dropped

    def test_mood_changes_but_nemesis_stays(self):
        m = Memory(None)
        first, later = m.life(NOON), m.life(NOON + 5 * 3600)
        self.assertNotEqual(first["mood"], later["mood"])
        self.assertEqual(first["nemesis"], later["nemesis"])


class Almanac(unittest.TestCase):
    def test_days(self):
        self.assertEqual(special_day(date(2026, 11, 26)), "Thanksgiving")
        self.assertEqual(special_day(date(2027, 1, 25)), "Bubble Wrap Appreciation Day")
        self.assertEqual(special_day(date(2026, 3, 14)), "Pi Day")
        self.assertIsNone(special_day(date(2026, 12, 28)))

    def test_moon(self):
        self.assertEqual(moon(datetime(2024, 4, 8, 18, tzinfo=timezone.utc)), "new moon")
        self.assertEqual(moon(datetime(2025, 3, 14, 7, tzinfo=timezone.utc)), "full moon")


class Variety(unittest.TestCase):
    def test_formats_fit_the_facts_and_rotate(self):
        w = writer()
        for _ in range(400):
            form = w.pick_format(FACTS)
            self.assertNotIn(form, ("forecast", "song_critic", "celebration", "crowd",
                                 "mess"))
            self.assertNotIn(form, w.memory.data["formats"])
            w.memory.add_line("x", form)
        self.assertTrue(w.pick_format({}))

    def test_antics_get_their_own_format(self):
        w = writer()
        for event, form in brain.EVENT_FORMATS.items():
            self.assertEqual((w.pick_mode(event), w.pick_format(FACTS, event)),
                             ("absurd", form))
            self.assertIn("Goal:", w.build_prompt(event, FACTS, "3", form))

    def test_facts_are_a_small_mix(self):
        for form in list(FORMATS) + ["useful"]:
            kept = Writer.pick_facts(FACTS, "battery_low", form)
            self.assertIn("battery", kept)
            self.assertLessEqual(len(kept), 7)
            if form in brain.APP_FORMATS:
                self.assertIn("app", kept)

    def test_note_is_never_spoken(self):
        for reply in ("[giggles] Hi!\nREMEMBER: I ate a comma",
                      "[giggles] Hi!\n**REMEMBER:** I ate a comma",
                      "[giggles] Hi! [REMEMBER]: I ate a comma"):
            line, note = split_note(reply)
            self.assertEqual((line.strip(), note), ("[giggles] Hi!", "I ate a comma"))
        self.assertEqual(split_note("I remember soup"), ("I remember soup", None))

    def test_about_me_ignores_comments(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(brain, "HERE", d):
            self.assertEqual(brain.read_about_me(), "")
            path = os.path.join(d, "about_me.md")
            for text, want in (("<!-- a\nb -->\n", ""), ("<!-- a -->\nLikes tea", "Likes tea")):
                with open(path, "w") as f:
                    f.write(text)
                self.assertEqual(brain.read_about_me(), want)

    def test_own_lines(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(brain, "HERE", d):
            w = writer()
            self.assertIsNone(w.pick_own_line("chatter"))            # no file
            with open(os.path.join(d, "my_lines.md"), "w") as f:
                f.write("<!-- [hello] not this -->\n[welcome_back] [giggles] You!\n\n"
                        "[whispers] Any time\n[battery_low]\n")
            self.assertEqual(brain.own_lines("welcome_back"), (["[giggles] You!"], []))
            self.assertEqual(brain.own_lines("chatter"), ([], ["[whispers] Any time"]))
            self.assertEqual(brain.own_lines("battery_low"), ([], []))
            w.config = {"own_lines": 1}
            self.assertEqual(w.write("welcome_back", {}), "[giggles] You!")
            self.assertIsNone(w.pick_own_line("welcome_back"))       # just used
            w.config = {"own_lines": 0}
            self.assertIsNone(w.pick_own_line("chatter"))

    def test_shipped_files(self):
        examples = brain.read_lines("examples.md")
        self.assertGreaterEqual(len(examples), 30)
        self.assertTrue(all(e.startswith("[") for e in examples))

    def test_prompts_build_for_everything(self):
        w = writer()
        w.memory.add_line("x", "reaction", "a grudge")
        for form in list(FORMATS) + ["useful"]:
            for seed in range(20):
                random.seed(seed)
                self.assertIn("Goal:", w.build_prompt("notification", FACTS, "Slack", form))
        json.dumps(w.memory.data)


if __name__ == "__main__":
    unittest.main()
