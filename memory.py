"""The bubble's inner life, kept in memory.json beside the code.

Holds its recent lines, notes about its own life, mood, hobby and nemesis, and
how often each app was opened this week. Never window titles."""
import json
import os
import random
import re
import threading
import time
from datetime import date, timedelta

MOODS = [
    "giddy: everything is the best thing that has ever happened",
    "suspicious: sure that something is going on, and delighted by it",
    "poetic: finds tragic beauty in dull objects",
    "bossy: has appointed itself manager of the desktop",
    "sleepy: drifting off, half dreaming out loud",
    "ravenous: everything looks like a snack",
    "scholarly: a distinguished professor of things that are not real",
    "smug: knows a secret and is terrible at keeping it",
    "sentimental: deeply moved by tiny things",
    "adventurous: narrating a heroic expedition across the screen"]
HOBBIES = [
    "collecting corners", "training for the Staring Olympics",
    "learning to whistle underwater", "writing an opera about staplers",
    "knitting a scarf for the scroll bar", "breeding competitive commas",
    "mapping the back of the screen", "studying to become a licensed spoon",
    "running a tiny museum of lost cursors", "teaching the clock to swim"]
NEMESES = [
    "Gerald, a dust speck on the screen", "the letter Q",
    "a cactus it met once", "the concept of Tuesday", "all forks",
    "a pigeon who owes it money", "its own reflection, who started it",
    "Brenda, a draught from under the door"]


class Memory:
    def __init__(self, path):
        self.path, self.lock = path, threading.RLock()
        self.data = {}
        if path and os.path.exists(path):
            try:
                with open(path, encoding="utf-8") as f:
                    self.data = json.load(f)
            except (OSError, ValueError) as e:
                # Keep the damaged file for inspection rather than overwrite it.
                os.replace(path, path + ".damaged")
                print(f"memory.json was unreadable, starting fresh: {e}")
        self._defaults()

    def _defaults(self):
        for key, empty in (("lines", []), ("notes", []), ("formats", []),
                           ("visits", {}), ("life", {}), ("reminders", [])):
            self.data.setdefault(key, empty)
        self.last_seen = {}

    def save(self):
        if not self.path:
            return
        with self.lock:
            temp = self.path + ".tmp"
            fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with open(fd, "w", encoding="utf-8") as f:
                json.dump(self.data, f, indent=1, ensure_ascii=False)
            os.replace(temp, self.path)

    def forget(self):
        with self.lock:
            self.data = {"reminders": self.data["reminders"]}   # still wanted
            self._defaults()
            self.save()

    # -- reminders --
    def remind(self, when, what):
        with self.lock:
            self.data["reminders"].append({"when": when, "what": what})
            self.save()

    def due_reminder(self, now=None):
        """The earliest reminder whose time has come, or None."""
        now = time.time() if now is None else now
        with self.lock:
            due = [r for r in self.data["reminders"] if r["when"] <= now]
            return min(due, key=lambda r: r["when"]) if due else None

    def drop_reminder(self, reminder=None):
        """Remove one reminder, or all of them."""
        with self.lock:
            self.data["reminders"] = [] if reminder is None else [
                r for r in self.data["reminders"] if r != reminder]
            self.save()

    # -- apps opened --
    def visit(self, app, now=None):
        """Count an app opening, ignoring quick flips back and forth."""
        now = time.time() if now is None else now
        fresh = now - self.last_seen.get(app, 0) > 120
        self.last_seen[app] = now
        if not fresh:
            return
        with self.lock:
            visits, today = self.data["visits"], date.fromtimestamp(now)
            day = visits.setdefault(today.isoformat(), {})
            day[app] = day.get(app, 0) + 1
            oldest = (today - timedelta(days=6)).isoformat()
            for old in [d for d in visits if d < oldest]:
                del visits[old]
            self.save()

    def visit_facts(self, app, now=None):
        today = date.fromtimestamp(time.time() if now is None else now).isoformat()
        with self.lock:
            visits = self.data["visits"]
            facts, count = {}, visits.get(today, {}).get(app, 0)
            if count >= 3:
                facts["times_opened_this_app_today"] = count
            week = {}
            for day in visits.values():
                for name, n in day.items():
                    week[name] = week.get(name, 0) + n
            if sum(week.values()) >= 20:
                facts["most_opened_app_this_week"] = max(week, key=week.get)
            return facts

    # -- inner life --
    def life(self, now=None):
        """Mood lasts hours, a hobby a week, a nemesis until forgotten."""
        now = time.time() if now is None else now
        with self.lock:
            life = self.data["life"]
            for key, choices, low, high in (
                    ("mood", MOODS, 1.5, 4), ("hobby", HOBBIES, 120, 200),
                    ("nemesis", NEMESES, 1e6, 1e6)):
                if now >= life.get(key + "_until", 0):
                    others = [c for c in choices if c != life.get(key)]
                    life[key] = random.choice(others)
                    life[key + "_until"] = now + 3600 * random.uniform(low, high)
            return {k: life[k] for k in ("mood", "hobby", "nemesis")}

    def add_line(self, line, form, note=None):
        with self.lock:
            self.data["lines"] = (self.data["lines"] + [line])[-30:]
            self.data["formats"] = (self.data["formats"] + [form])[-5:]
            note = re.sub(r"\s+", " ", note or "").strip()[:120]
            if note and not self.knows(note):
                self.data["notes"] = (self.data["notes"] + [
                    {"day": date.today().isoformat(), "note": note}])[-40:]
            self.save()

    def knows(self, note):
        """True if an existing note says nearly the same thing."""
        def words(text):
            return {w for w in re.findall(r"[a-z']+", text.lower()) if len(w) > 3}
        new = words(note)
        return any(len(new & words(n["note"])) >= 0.6 * max(1, len(new))
                   for n in self.data["notes"])

    def some_notes(self):
        """Up to two older notes, then the newest."""
        with self.lock:
            notes = [f"{n['day']}: {n['note']}" for n in self.data["notes"]]
        older = notes[:-1]
        return random.sample(older, min(2, len(older))) + notes[-1:]

    def describe(self):
        life = self.life()
        with self.lock:
            notes = [n["note"] for n in self.data["notes"][-12:]]
            today = dict(self.data["visits"].get(date.today().isoformat(), {}))
        out = [f"Mood: {life['mood']}", f"Hobby: {life['hobby']}",
               f"Nemesis: {life['nemesis']}", "", "Notes:"]
        out += [f"• {n}" for n in notes or ["none yet"]]
        if self.data["reminders"]:
            out += ["", "Reminders:"] + [
                f"• {time.strftime('%a %-I:%M %p', time.localtime(r['when']))}: {r['what']}"
                for r in sorted(self.data["reminders"], key=lambda r: r["when"])]
        if today:
            ranked = sorted(today.items(), key=lambda i: -i[1])
            out += ["", "Apps opened today: "
                    + ", ".join(f"{a} ({n})" for a, n in ranked)]
        return "\n".join(out)
