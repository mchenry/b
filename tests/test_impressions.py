import os
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import brain
from brain import IMPRESSIONS, Writer, read_cast
from costumes import COSTUMES
from memory import Memory

ROLE = {"who": "Hamlet", "costume": "hamlet", "voice": "British accent",
        "lines": ["To be, or not to be, that is the question."]}


def writer(says):
    w = Writer.__new__(Writer)
    w.config, w.memory, w.persona = {}, Memory(None), "persona"
    w.cast, w.waiting, w.client = [], [], mock.Mock()
    create = w.client.with_options.return_value.chat.completions.create
    if isinstance(says, Exception):
        create.side_effect = says
    else:
        create.return_value = SimpleNamespace(choices=[SimpleNamespace(
            message=SimpleNamespace(content=says))])
    return w


class Impressions(unittest.TestCase):
    def test_the_supplied_cast_is_usable(self):
        cast = read_cast()
        self.assertGreaterEqual(len(cast), 1)
        for role in cast:
            self.assertIn(role["costume"], COSTUMES)

    def test_bad_entries_are_skipped(self):
        text = ("- {who: A, costume: pirate, lines: [Arr]}\n- {who: B}\n- nonsense\n"
                "- {who: C, costume: tuxedo, lines: [Hi]}\n")
        for content, expected in ((text, ["A"]), ("who: [", []), ("", [])):
            with mock.patch("builtins.open", mock.mock_open(read_data=content)), \
                    mock.patch.object(brain.sys, "stderr"):
                self.assertEqual([r["who"] for r in read_cast()], expected)

    def test_everyone_gets_a_turn(self):
        w = writer("x")
        self.assertIsNone(w.pick_role())
        w.cast = [{"who": n} for n in "abcde"]
        self.assertEqual({w.pick_role()["who"] for _ in range(5)}, set("abcde"))
        self.assertIsNotNone(w.pick_role())

    def test_straight_lines_are_really_straight(self):
        plain = "[British accent] To be, or not to be, that is the question."
        good = "[British accent] To be or not to be; that is the question! I have teeth."
        self.assertEqual(writer(good).impress(ROLE, {}, "straight"), good)
        self.assertEqual(writer("[British accent] To bee!").impress(ROLE, {}, "straight"),
                         plain)

    def test_the_accent_is_always_there(self):
        for says in ("To bee or not to bee!", "[giggles] To bee or not to bee!"):
            self.assertEqual(writer(says).impress(ROLE, {}, "mangled"),
                             "[British accent] To bee or not to bee!")

    def test_failure_falls_back_to_the_famous_line(self):
        for says in (RuntimeError("down"), ""):
            with mock.patch.object(brain.sys, "stderr"):
                for style in IMPRESSIONS:
                    self.assertEqual(writer(says).impress(ROLE, {}, style),
                                     f"[British accent] {ROLE['lines'][0]}")


if __name__ == "__main__":
    unittest.main()
