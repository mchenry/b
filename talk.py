"""Listening to the person, and understanding "remind me"."""
import io
import re
import time
import wave
from datetime import datetime, timedelta

RATE = 16000                                 # what the speech model expects
LONGEST = 30                                 # seconds

NUMBERS = {w: n for n, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen "
    "fourteen fifteen sixteen seventeen eighteen nineteen twenty".split())}
NUMBERS.update({"a": 1, "an": 1, "a couple of": 2, "a few": 3, "twenty-five": 25,
                "thirty": 30, "forty": 40, "forty-five": 45, "fifty": 50, "sixty": 60,
                "ninety": 90})
_NUMBER = "|".join(sorted(map(re.escape, NUMBERS), key=len, reverse=True))
_DELAY = re.compile(
    rf"\bin (half an hour|(?:(\d+(?:\.\d+)?)|({_NUMBER})) ?"
    r"(second|sec|minute|min|hour|hr)s?( and a half)?)\b", re.I)
_CLOCK = re.compile(r"\bat (\d{1,2})(?::(\d{2}))? ?([ap])?\.?(?:m\b\.?)?", re.I)
_SECONDS = {"s": 1, "m": 60, "h": 3600}


def parse_reminder(text, now=None):
    """(when, what) for "remind me about the oven in 20 minutes" and the like;
    (None, None) if there is no time in it; None if it isn't a reminder at all."""
    now = time.time() if now is None else now
    asked = re.search(r"\bremind(?:er)?\b(?: me)?", text, re.I)
    if not asked:
        return None
    delay, clock = _DELAY.search(text), _CLOCK.search(text)
    if delay:
        if delay[1].lower() == "half an hour":
            seconds = 1800
        else:
            amount = float(delay[2]) if delay[2] else NUMBERS[delay[3].lower()]
            unit = _SECONDS[delay[4][0].lower()]
            seconds = amount * unit + (unit / 2 if delay[5] else 0)
        when, span = now + seconds, delay.span()
    elif clock and int(clock[1]) < 24 and int(clock[2] or 0) < 60:
        hour, minute = int(clock[1]), int(clock[2] or 0)
        half = (clock[3] or "").lower()
        if half and 1 <= hour <= 12:
            hour = hour % 12 + (12 if half == "p" else 0)
        today = datetime.fromtimestamp(now)
        due = today.replace(hour=hour, minute=minute, second=0, microsecond=0)
        # "at 3" with no am or pm means whichever 3 o'clock comes next, except
        # that nobody means the small hours of the night.
        vague = not half and hour <= 12
        while due <= today or (vague and due.hour < 7):
            due += timedelta(hours=12 if vague else 24)
        when, span = due.timestamp(), clock.span()
    else:
        return None, None
    what = " ".join((text[:asked.start()] + " " + text[asked.end():]).split())
    phrase = " ".join(text[span[0]:span[1]].split())
    what = re.sub(re.escape(phrase), " ", what, flags=re.I)
    what = re.sub(r"\s+", " ", what).strip(" ,.!?")
    what = re.sub(r"^(please|hey|ok|okay|can you|could you)[ ,]+", "", what, flags=re.I)
    what = re.sub(r"^(to|about|that|of|for)\b ?", "", what, flags=re.I).strip(" ,.!?")
    return when, what[:100] or "the thing"


class Ear:
    """Records only between `open` and `close`. Nothing is written to disk."""

    def __init__(self):
        self.stream, self.chunks, self.opened = None, [], 0

    def open(self):
        import sounddevice
        self.chunks, self.opened = [], time.time()

        def hear(data, _frames, _time, _status):
            if len(self.chunks) * len(data) < RATE * LONGEST:
                self.chunks.append(data.copy())
        self.stream = sounddevice.InputStream(
            samplerate=RATE, channels=1, dtype="int16", callback=hear)
        self.stream.start()

    def close(self):
        """Stop the microphone and return a wav file, or None if too quiet."""
        stream, self.stream = self.stream, None
        if stream is None:
            return None
        stream.stop()
        stream.close()
        return to_wav(self.chunks)


def to_wav(chunks):
    import numpy
    if not chunks:
        return None
    audio = numpy.concatenate(chunks)[:, 0]
    loudest = float(numpy.abs(audio.astype("float32")).max()) if len(audio) else 0
    if len(audio) < RATE * 0.4 or loudest < 200:
        return None
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(audio.tobytes())
    out.seek(0)
    out.name = "words.wav"
    return out
