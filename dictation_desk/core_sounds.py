"""Short retro synth cues for Core."""

from array import array
import math
import subprocess
import sys

from .providers import config_dir, write_config


RATE = 24_000
CUES = {
    "tap": ((740, 0.035), (990, 0.04)),
    "start": ((440, 0.044), (660, 0.056)),
    "stop": ((660, 0.044), (440, 0.056)),
    "ready": ((523, 0.042), (659, 0.042), (1047, 0.074)),
}


def sound_enabled():
    try:
        return (config_dir() / "core-sounds").read_text().strip() != "off"
    except OSError:
        return True


def set_sound_enabled(enabled):
    write_config("core-sounds", "on" if enabled else "off")


def synthesize(cue):
    samples = array("h")
    for frequency, duration in CUES[cue]:
        for index in range(round(RATE * duration)):
            elapsed = index / RATE
            envelope = min(elapsed / 0.004, (duration - elapsed) / 0.019, 1.0)
            angle = math.tau * frequency * elapsed
            tone = math.sin(angle) + 0.17 * math.sin(3 * angle)
            samples.append(round(3900 * envelope * tone))
    if sys.byteorder != "little":
        samples.byteswap()
    return samples.tobytes()


def play(cue):
    try:
        subprocess.run(
            ["pw-play", "--raw", "--rate", str(RATE), "--channels", "1", "--format", "s16",
             "--latency", "20ms", "--media-role", "Notification", "-"],
            input=synthesize(cue), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            timeout=0.65, check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        pass
