"""ElevenLabs speech, played with afplay (same approach as docent)."""
import os
import re
import subprocess
import tempfile

from elevenlabs.client import ElevenLabs

from brain import read_key


def strip_tags(text):
    """Remove [emotion] tags for the speech balloon."""
    out = re.sub(r"\[[^\]\n]*\]", "", text or "")
    out = re.sub(r"\s{2,}", " ", out)
    return re.sub(r"\s+([,.!?;:])", r"\1", out).strip()


class Voice:
    def __init__(self, config):
        self.v = config.get("voice") or {}
        self.client = None
        self.player = None

    def synthesize(self, text):
        """Return the path of a temporary mp3."""
        if self.client is None:
            self.client = ElevenLabs(
                api_key=read_key("ELEVENLABS_API_KEY", "elevenlabs_key.txt"),
                timeout=30)
        audio = b"".join(self.client.text_to_speech.convert(
            voice_id=self.v["id"], text=text,
            model_id=self.v.get("model", "eleven_v4_turbo"),
            output_format=self.v.get("output_format", "mp3_44100_128")))
        with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as f:
            f.write(audio)
            return f.name

    def play(self, path):
        """Play to the end (or until stop) and delete the file."""
        try:
            self.player = subprocess.Popen(
                ["afplay", "-v", str(self.v.get("volume", 0.7)), path])
            self.player.wait()
        finally:
            self.player = None
            os.remove(path)

    def stop(self):
        player = self.player
        if player:
            player.terminate()
