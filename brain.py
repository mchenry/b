"""When to speak (Triggers) and what to say (Writer)."""
import json
import os
import random
import re
import sys
import time
from datetime import datetime

import yaml
from openai import OpenAI

from costumes import COSTUMES
from memory import Memory

HERE = os.path.dirname(os.path.abspath(__file__))
LUMEN_URL = "https://lumen.ncsa.illinois.edu/v1"

# Events that always carry a real suggestion, whatever the absurdity dial says.
USEFUL_EVENTS = {"battery_low", "long_haul"}

EVENTS = {
    "hello": "You have just appeared on the desktop.",
    "chatter": "Nothing special happened. You just felt like talking.",
    "poked": "The person asked you to say something.",
    "new_app": "The person just switched to this app.",
    "flapping": "The person is bouncing between apps very quickly.",
    "long_haul": "The person has been in the same app for a very long time.",
    "welcome_back": "The person just came back after being away.",
    "battery_low": "The battery is getting low and nothing is plugged in.",
    "notification": "A notification just popped up from: {detail}. You did not see what it says.",
    "pointer_caught": "You chased the mouse pointer across the screen and just bit it. You are chewing.",
    "pointer_escaped": "You chased the mouse pointer across the screen but it got away.",
    "split": "You just burst into a crowd of small copies of yourself, all floating around and talking at once.",
    "licked": "You are licking the person's screen all over and leaving slobbery smears on it.",
    "wiped": "You had licked the screen, and the person just wiped off your smears with the mouse pointer.",
    "rejoined": "Your small copies have merged back into one of you, but the person popped {detail} of them first.",
    "fed": "The person just fed you a file called {detail}. You only pretended to eat it; the file is fine. You are chewing.",
    "petted": "The person is stroking you gently with the mouse pointer and you love it.",
    "tickled": "The person is tickling you with the mouse pointer and you cannot cope.",
    "thrown": "The person threw you across the screen and you bounced {detail} times.",
    "fell": "You were sitting on top of a window and it vanished, so you fell off.",
    "found": "You were playing hide and seek at the edge of the screen and the person found you.",
    "hide_won": "You were playing hide and seek at the edge of the screen and nobody caught you.",
    "unmasked": "You were disguised as {detail}, doing an impression, and the person clicked you and knocked the disguise off.",
    "startled": "You were fast asleep and the person came back and woke you.",
    "typing_frenzy": "The person is typing extremely fast. You cannot see what they type.",
    "mac_woke": "The computer just woke up from sleep.",
    "plugged_in": "The charger was just plugged in.",
    "unplugged": "The charger was just unplugged.",
    "screen_added": "A second screen was just connected, so your world got bigger.",
    "screen_removed": "A screen was just disconnected, so part of your world is gone.",
    "sound_moved": "Sound now comes out of {detail}.",
    "disk_added": "A disk or drive was just connected.",
    "went_dark": "The computer just switched to dark mode.",
    "went_light": "The computer just switched to light mode.",
    "volume_up": "The person turned the volume up a lot.",
    "volume_down": "The person turned the volume down a lot.",
    "meeting_soon": "The person's calendar says something is about to start: {detail}.",
    "reminder_set": "The person asked you for a reminder and you have written it down: {detail}.",
    "reminder_due": "It is time for the reminder the person asked for: {detail}.",
}
# These carry a message that has to get through.
NOTICES = {"meeting_soon", "reminder_set", "reminder_due"}


# Kinds of nonsense: name -> (fact it needs or None, instructions).
FORMATS = {
    "reaction": (None, "React to one fact with cheerful misunderstanding."),
    "fake_fact": (None, "State a completely false fact as if it were common knowledge."),
    "invention": (None, "Pitch a terrible invention that solves something nobody minded."),
    "tiny_poem": (None, "Recite a very short rhyming poem, two lines."),
    "conspiracy": (None, "Reveal a harmless conspiracy among apps, icons or household objects."),
    "question": (None, "Ask the person one absurd question that needs no answer."),
    "forecast": ("weather", "Give a dramatic, nonsensical forecast based on the real weather."),
    "review": ("app", "Review the current app like a restaurant or hotel, with a star rating."),
    "confession": (None, "Confess to something ridiculous you did while nobody was looking."),
    "announcement": (None, "Make an official announcement in a grand voice about something tiny."),
    "nature_film": ("app", "Narrate the current app as an animal in a nature documentary."),
    "life_update": (None, "Share news about your own hobby or nemesis."),
    "song_critic": ("song_playing", "Give a baffling opinion about the song that is playing."),
    "celebration": ("today_is", "Celebrate today's special day completely wrongly."),
    "rumour": (None, "Pass on gossip about the moon, the sun, the clock or the battery."),
    "pointer": ("mouse_pointer", "Talk about the mouse pointer as a small creature you "
                                 "long to eat, befriend, or both."),
    # These need facts that never exist, so only their own events use them.
    "moment": ("(event only)", "React to what just happened to you or the computer. "
               "Make that the whole joke."),
    "notice": ("(event only)", ""),
    "mess": ("(licking events only)", "Talk about your licking as an artist, food critic "
             "or cleaner would. Just this once you may say what it tastes like."),
    "crowd": ("(split events only)", "Talk about being several of yourself at once."),
    "business_idea": (None, "Propose a doomed business the two of you should start."),
}
# These need to know the app; other formats hear about it only sometimes, or every
# line ends up being about whatever window is open.
EVENT_FORMATS = {"pointer_caught": "pointer", "pointer_escaped": "pointer",
                 "split": "crowd", "rejoined": "crowd",
                 "licked": "mess", "wiped": "mess"}
EVENT_FORMATS.update({event: "moment" for event in (
    "fed", "petted", "tickled", "thrown", "fell", "found", "hide_won", "startled", "unmasked",
    "typing_frenzy", "mac_woke", "plugged_in", "unplugged", "screen_added",
    "screen_removed", "sound_moved", "disk_added", "went_dark", "went_light",
    "volume_up", "volume_down")})
EVENT_FORMATS.update({event: "notice" for event in NOTICES})
APP_FORMATS = {"reaction", "review", "nature_film", "useful"}
IMPRESSIONS = {
    "straight": "Say that line exactly, word for word, then add one short sentence of "
                "your own that gives you away as a toothy bubble.",
    "mangled": "Get that line badly but recognizably wrong, as if you half remember it, "
               "and be proud of it.",
    "applied": "Bend that line so it is about something in the desktop facts, still "
               "recognizable, as if they had been talking about that all along.",
}
VOICE_TAGS = ["excited", "whispers", "giggles", "gasps", "deadpan", "mischievously",
              "dreamily", "proudly", "conspiratorially", "delighted", "sighs",
              "bursting with joy", "very seriously", "cackles"]
# A random ingredient pushes each line somewhere new.
SPARKS = """soup, a trombone, moss, a lighthouse, gravy, a tax form for ducks, velvet,
a trampoline, buttons, an accordion, a suspicious turnip, bagpipes, a submarine,
marmalade, a doorbell, wallpaper, a very small horse, bees with briefcases, a canoe,
pudding, thunder in a jar, a librarian, socks, an escalator, a haunted toaster,
jellyfish, a parade, cement, a wig, the alphabet, a ladder to nowhere, geese, custard,
a cardboard castle, an unpaid parking ticket, magnets, a yodelling contest, yarn,
a polite volcano, a museum gift shop, elbows, a raccoon notary, lost luggage, fog,
a trophy, a harmonica, a wheelbarrow, breakfast, a map drawn wrong, lemons"""
SPARKS = [s.strip() for s in SPARKS.replace("\n", " ").split(",")]
EVENT_FACTS = {"battery_low": ("battery",), "long_haul": ("minutes_in_this_app",),
               "flapping": ("app_switches_last_2_min",)}


def read_notes(filename):
    """A text file without its <!-- comments --> ("" if missing or empty)."""
    path = os.path.join(HERE, filename)
    if not os.path.exists(path):
        return ""
    with open(path, encoding="utf-8") as f:
        return re.sub(r"<!--.*?(-->|\Z)", "", f.read(), flags=re.S).strip()


def read_about_me():
    return read_notes("about_me.md")[:1500]


def read_lines(filename):
    return [s.strip() for s in read_notes(filename).splitlines() if s.strip()]


def own_lines(event):
    """The person's lines for this moment: (written for it, for any time)."""
    fitting, general = [], []
    for line in read_lines("my_lines.md"):
        tag = re.match(r"\[\s*(\w+)\s*\]\s*", line)
        if tag and tag[1].lower() in EVENTS:
            if tag[1].lower() == event and line[tag.end():]:
                fitting.append(line[tag.end():])
        elif event in ("chatter", "poked", "hello"):
            general.append(line)
    return fitting, general


def read_cast():
    """The people in impressions.yaml, leaving out any entry that can't be used."""
    path, cast = os.path.join(HERE, "impressions.yaml"), []
    if not os.path.exists(path):
        return cast
    try:
        with open(path, encoding="utf-8") as f:
            entries = yaml.safe_load(f) or []
    except yaml.YAMLError as e:
        print(f"impressions.yaml: {e}", file=sys.stderr)
        return cast
    for r in entries if isinstance(entries, list) else []:
        good = (isinstance(r, dict) and r.get("who") and r.get("lines")
                and isinstance(r["lines"], list) and r.get("costume") in COSTUMES)
        if good:
            cast.append({**r, "who": str(r["who"]), "lines": [str(s) for s in r["lines"]]})
        else:
            print(f"impressions.yaml: skipped {r!r:.80}", file=sys.stderr)
    return cast


def split_note(text):
    """Separate a reply into its spoken line and the REMEMBER note, if any."""
    parts = re.split(r"[\s*_\[(]*\bREMEMBER\b[\s*_\])]*:", text or "", maxsplit=1)
    note = parts[1].strip(" \n*_\"“”[]()").split("\n")[0] if len(parts) > 1 else ""
    return parts[0], note or None


def read_key(env, filename):
    """docent's convention: environment, then a key file. Looks here first, then
    in ../docent so one key serves both."""
    if os.environ.get(env):
        return os.environ[env].strip()
    for folder in (HERE, os.path.join(HERE, "..", "docent")):
        path = os.path.join(folder, filename)
        if os.path.exists(path):
            with open(path) as f:
                return f.read().strip()
    raise SystemExit(f"Set {env} or create {filename}")


class Triggers:
    def __init__(self, config, now=None):
        t = config.get("timing") or {}
        self.gap = t.get("min_gap", 4) * 60
        self.chat_range = (t.get("chatter_min", 10) * 60, t.get("chatter_max", 25) * 60)
        self.long_haul = t.get("long_haul", 60)
        self.hours = (config.get("quiet") or {}).get("hours") or []
        now = time.time() if now is None else now
        self.last_spoke = now
        self.next_chatter = now + random.uniform(*self.chat_range)
        self.was_away = False
        self.last_app = None
        self.hauled = None
        self.battery_warned = self.frenzied = False

    def quiet_hour(self, hour):
        if len(self.hours) != 2:
            return False
        start, end = self.hours
        return start <= hour < end if start <= end else hour >= start or hour < end

    def quiet_now(self):
        return self.quiet_hour(datetime.now().hour)

    def may_speak(self):
        return not self.quiet_now() and time.time() - self.last_spoke >= self.gap

    def spoke(self, now=None):
        now = time.time() if now is None else now
        self.last_spoke = now
        self.next_chatter = now + random.uniform(*self.chat_range)

    def check(self, facts, idle, notification=None, now=None):
        """The event worth speaking about right now as (event, detail), or None."""
        now = time.time() if now is None else now
        app, last = facts.get("app"), self.last_app
        self.last_app = app
        if idle > 300:                      # nobody there: say nothing
            self.was_away = self.was_away or idle > 600
            return None
        if self.quiet_hour(datetime.fromtimestamp(now).hour):
            return None
        if now - self.last_spoke < self.gap:
            return None

        battery = facts.get("battery") or {}
        low = battery.get("percent", 100) <= 20 and not battery.get("plugged_in")
        if not low:
            self.battery_warned = False
        elif not self.battery_warned:
            self.battery_warned = True
            return "battery_low", None
        if self.was_away:
            self.was_away = False
            return "welcome_back", None
        if notification and random.random() < 0.5:
            return "notification", notification
        if facts.get("minutes_in_this_app", 0) < self.long_haul:
            self.hauled = None
        elif self.hauled != app:
            self.hauled = app
            return "long_haul", None
        if facts.get("app_switches_last_2_min", 0) >= 10:
            return "flapping", None
        if facts.get("typing") != "furiously":
            self.frenzied = False
        elif not self.frenzied:
            self.frenzied = True
            return "typing_frenzy", None
        if app and last and app != last and random.random() < 0.25:
            return "new_app", None
        if now >= self.next_chatter:
            return "chatter", None
        return None


def letters(text):
    return re.sub(r"[^a-z]", "", text.lower())


def tidy(text):
    """Keep only the spoken line from a model reply."""
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S)
    text = re.sub(r"[*_`#]", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text.strip('"“” ')


class Writer:
    def __init__(self, config, memory=None):
        self.config = config
        self.memory = memory or Memory(None)
        self.client = OpenAI(base_url=LUMEN_URL, timeout=30, max_retries=1,
                             api_key=read_key("LUMEN_API_KEY", "lumen_key.txt"))
        with open(os.path.join(HERE, "persona.md"), encoding="utf-8") as f:
            self.persona = f.read().replace("{name}", config.get("name", "Blorp"))
        self.cast, self.waiting = read_cast(), []      # who hasn't had a turn yet

    def pick_mode(self, event):
        if event in USEFUL_EVENTS:
            return "useful"
        if event in EVENT_FORMATS:
            return "absurd"
        return "absurd" if random.random() < self.config.get("absurdity", 0.8) else "useful"

    def pick_format(self, facts, event="chatter"):
        """A kind of nonsense that suits the facts and wasn't used lately."""
        if event in EVENT_FORMATS:
            return EVENT_FORMATS[event]
        # Something just happened: usually react to it, or it would look ignored.
        if event not in ("chatter", "poked") and random.random() < 0.6:
            return "reaction"
        used = self.memory.data["formats"]
        return random.choice([
            name for name, (needs, _) in FORMATS.items()
            if name not in used and (needs is None or facts.get(needs))])

    @staticmethod
    def pick_facts(facts, event, form):
        """A few facts at a time keeps the lines from all sounding alike."""
        keep = {"time"} | set(EVENT_FACTS.get(event, ()))
        app_facts = {"app", "window_title", "times_opened_this_app_today",
                     "minutes_in_this_app"}
        if form in APP_FORMATS or event == "new_app" or random.random() < 0.2:
            keep |= {"app", "window_title"}
            app_facts = set()
        keep.add(FORMATS.get(form, (None,))[0])
        extras = [k for k in facts if k not in keep | app_facts]
        keep |= set(random.sample(extras, min(3, len(extras))))
        return {k: v for k, v in facts.items() if k in keep}

    def build_prompt(self, event, facts, detail, form):
        life = self.memory.life()
        some = json.dumps(self.pick_facts(facts, event, form), ensure_ascii=False)
        parts = [f"What happened: {EVENTS[event].format(detail=detail)}",
                 f"Desktop facts: {some}"]
        if random.random() < 0.6:
            parts.append(f"Your mood is {life['mood']}. Let it colour your tone; "
                         "never announce it or repeat that description.")
        if form == "life_update" or random.random() < 0.25:
            parts.append(f"Your hobby: {life['hobby']}. Your nemesis: {life['nemesis']}.")
        notes = self.memory.some_notes()
        if notes and random.random() < 0.5:
            parts.append("Things you remember about your own life. You may bring one "
                         "back as a running joke:\n- " + "\n- ".join(notes))
        about = read_about_me()
        if about and random.random() < 0.4:
            parts.append("What the person told you about themselves. Use at most one "
                         f"detail, kindly:\n{about}")
        if form == "useful":
            parts.append("Goal: stay in character, but include one small, genuinely "
                         "sensible suggestion that fits the facts.")
        elif form == "notice":
            parts.append("Goal: deliver this message with far too much drama. What it is "
                         "about and any time must be said clearly and correctly, even if "
                         "that means saying a name or number.")
        else:
            parts.append("Goal: be purely absurd and give no real advice. "
                         + FORMATS[form][1])
            if random.random() < 0.7:
                parts.append(f"Work this in somehow: {random.choice(SPARKS)}.")
        parts.append("Use one or two of the facts at most; none is fine.")
        used = " ".join(self.memory.data["lines"][-6:])
        tag = random.choice([t for t in VOICE_TAGS if f"[{t}]" not in used])
        parts.append(f"Begin with the voice tag [{tag}]. Do not open the sentence with "
                     "\"Look at\", \"Behold\", \"Attention\" or \"I have decided\".")
        recent = self.memory.data["lines"][-8:]
        if recent:
            parts.append("Your recent lines. Use a different joke, opening, subject "
                         "and voice tag:\n- " + "\n- ".join(recent))
        if form != "useful" and random.random() < 0.4:
            parts.append("After your line, add a second line that starts with REMEMBER: "
                         "and gives, in 15 words or fewer, one thing about YOUR OWN life "
                         "worth recalling later, such as a grudge, a snack or a scheme. "
                         "Never put anything about the person or a window title there.")
            known = [n["note"] for n in self.memory.data["notes"][-6:]]
            if known:
                parts.append("Make it nothing like these:\n- " + "\n- ".join(known))
        return "\n\n".join(parts)

    def system_prompt(self):
        examples = read_lines("examples.md")
        if not examples:
            return self.persona
        return (self.persona + "\nThis is exactly how you sound. Notice the timing: "
                "plain everyday words, a calm setup, then a short turn nobody expected. "
                "One idea per line, and the last words are the joke.\n- "
                + "\n- ".join(random.sample(examples, min(9, len(examples))))
                + "\nWrite new lines in that voice. Never reuse those jokes, subjects "
                "or phrases.\n")

    def pick_own_line(self, event):
        """Sometimes one of the person's own lines, if not used recently."""
        fitting, general = own_lines(event)
        chance = self.config.get("own_lines", 0.15)
        said = self.memory.data["lines"]
        for lines, odds in ((fitting, min(1, chance * 3)), (general, chance)):
            fresh = [line for line in lines if line not in said]
            if fresh and random.random() < odds:
                return random.choice(fresh)
        return None

    def write(self, event, facts, detail=None, mode=None, form=None):
        if form is None:
            own = None if event in NOTICES else self.pick_own_line(event)
            if own:
                self.memory.add_line(own, "own_line")
                return own
            useful = (mode or self.pick_mode(event)) == "useful"
            form = "useful" if useful else self.pick_format(facts, event)
        reply = self.client.chat.completions.create(
            model=self.config.get("chat_model", "gemma-4-31b-it"), temperature=1.0,
            max_tokens=2000,
            messages=[{"role": "system", "content": self.system_prompt()},
                      {"role": "user",
                       "content": self.build_prompt(event, facts, detail, form)}])
        spoken, note = split_note(reply.choices[0].message.content)
        line = tidy(spoken)
        if not line:
            raise RuntimeError("the model returned an empty line")
        if event in NOTICES and detail:
            subject = detail.split(", ")[0]
            core = re.sub(r"^(the|a|an|my) ", "", subject.lower())
            if core not in line.lower():
                line += f" I mean: {subject}."         # the message must get through
        self.memory.add_line(line, form, note)
        return line

    def pick_role(self):
        """Somebody to impersonate; everyone gets a turn before anyone repeats."""
        if not self.waiting:
            self.waiting = random.sample(self.cast, len(self.cast))
        return self.waiting.pop() if self.waiting else None

    def impress(self, role, facts, style=None):
        """A line in disguise: the famous words straight, mangled, or bent to fit
        whatever is going on."""
        style = style or random.choices(list(IMPRESSIONS), (4, 3, 3))[0]
        quote, tag = random.choice(role["lines"]), f"[{role.get('voice') or 'grandly'}]"
        some = {k: facts[k] for k in ("app", "time", "weather", "battery") if k in facts}
        prompt = (
            f"You have put on a terrible disguise and are pretending to be {role['who']}. "
            "You are certain nobody can tell. Their famous line is:\n"
            f"{quote}\n\n{IMPRESSIONS[style]}\n\n"
            f"How they talk: {role.get('manner', 'grandly')}. This is a performance, so "
            "the rule against quoting does not apply to that one line. Quote nothing "
            "else they said, and be silly rather than unkind about them.\n"
            f"Begin with {tag}. 30 words at most.\n"
            f"Desktop facts: {json.dumps(some, ensure_ascii=False)}")
        plain = f"{tag} {quote}"
        try:                                           # he is on stage, so be quick
            reply = self.client.with_options(
                timeout=12, max_retries=0).chat.completions.create(
                model=self.config.get("chat_model", "gemma-4-31b-it"), temperature=1.0,
                max_tokens=2000,
                messages=[{"role": "system", "content": self.system_prompt()},
                          {"role": "user", "content": prompt}])
            line = tidy(split_note(reply.choices[0].message.content)[0])
        except Exception as e:
            print(f"impression failed, using the famous line: {e}", file=sys.stderr)
            line = ""
        if not line:
            line = plain
        elif not line.startswith(tag):                 # the accent is half the joke
            line = f"{tag} " + re.sub(r"^\[[^\]]*\]\s*", "", line)
        if style == "straight" and letters(quote) not in letters(line):
            line = plain                               # "exactly" has to mean it
        self.memory.add_line(line, "impression")
        return line

    def reply(self, words, facts, history=()):
        """Answer something the person said. `history` is [(them, you), ...]."""
        messages = [{"role": "system", "content": self.system_prompt()}]
        for them, you in list(history)[-6:]:
            messages += [{"role": "user", "content": them},
                         {"role": "assistant", "content": you}]
        some = {k: facts[k] for k in ("app", "time", "weather", "battery") if k in facts}
        messages.append({"role": "user", "content": (
            f"The person says to you: {words}\n\n"
            f"Desktop facts, if they help: {json.dumps(some, ensure_ascii=False)}\n"
            f"Your mood is {self.memory.life()['mood']}.\n"
            "Answer them directly and ridiculously, in 40 words or fewer, starting with "
            "a voice tag. If they asked something real, the true answer has to be in "
            "there somewhere; if you don't know it, admit that absurdly.")})
        reply = self.client.chat.completions.create(
            model=self.config.get("chat_model", "gemma-4-31b-it"), temperature=1.0,
            max_tokens=2000, messages=messages)
        line = tidy(split_note(reply.choices[0].message.content)[0])
        if not line:
            raise RuntimeError("the model returned an empty line")
        self.memory.add_line(line, "reply")
        return line

    def transcribe(self, recording):
        """The words in a wav file (docent's speech model)."""
        return self.client.audio.transcriptions.create(
            model=self.config.get("speech_model", "granite-speech-4.1-2b-plus"),
            file=recording).text.strip()
