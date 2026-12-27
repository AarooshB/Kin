"""Keep Kin from interpreting its own voice.

Two devices in one room hear each other. The Mac's microphone picks up the
Malayalam that the phone is playing, and a recognizer that expects English
turns it into English sentences nobody said. The browser can only remove what
its own device plays, so the server compares each microphone with everything
that was played. Audio stays in memory for a few seconds."""
from collections import deque
from dataclasses import dataclass, field
from difflib import SequenceMatcher
import re
import time
import unicodedata

import numpy as np

RATE = 16000
FRAME = 320                 # 20 ms
BAND = 250, 4000            # Hz. Small speakers and phone microphones share this
SURE = 18                   # How far the best alignment stands out in a real leak
FAIR = 11                   # Enough when two sounds in a row agree on the delay
SLACK = 0.4, 2.5            # Seconds the sound may come before or after its due time


@dataclass
class Sound:
    """One translated piece as it is played on a device."""
    device: str
    start: float
    samples: np.ndarray     # 16 kHz
    text: str = ""
    done: set = field(default_factory=set)      # Microphones it was looked for in

    @property
    def end(self):
        return self.start + len(self.samples) / RATE


@dataclass
class Path:
    """What is known about sound travelling from a device to a microphone."""
    leaks: bool = None      # None until a piece has been long enough to tell
    lag: float = 0
    gain: float = 0
    misses: int = 0
    hint: float = None      # Where a match that was not clear enough was found
    open: int = 0           # Frames to let through after a louder voice


def plain(word):
    return "".join(c for c in word.casefold() if c.isalnum() or unicodedata.category(c)[0] == "M")


def unspoken(heard, played):
    """Empty if `heard` is a stretch of what was just played. People use the
    same words as each other, so it takes several of them in the same order."""
    said, known = ([plain(w) for w in text.split()] for text in (heard, played))
    said, known = [w for w in said if w], [w for w in known if w]
    if len(said) < 3:
        return heard
    # Endings are often misheard, so words only need to be alike.
    best = 0
    for start in range(len(known) - 2):
        there = known[start:start + len(said)]
        same = sum(SequenceMatcher(None, a, b, autojunk=False).ratio() > 0.75 for a, b in zip(said, there))
        best = max(best, same)
    return "" if best >= max(3, 0.8 * len(said)) else heard


def align(mic, ref):
    """Compare phases only. Returns how clearly one delay stands out, and it."""
    size = 1 << int(np.ceil(np.log2(len(mic) + len(ref))))
    cross = np.fft.rfft(mic, size) * np.conj(np.fft.rfft(ref, size))
    weight, freq = np.abs(cross), np.fft.rfftfreq(size, 1 / RATE)
    cross = np.where((freq > BAND[0]) & (freq < BAND[1]), cross / (weight + 1e-3 * weight.max() + 1e-9), 0)
    wave = np.fft.irfft(cross, size)[:max(1, len(mic) - len(ref) // 2)]
    best = int(np.argmax(np.abs(wave)))
    return abs(wave[best]) / (np.sqrt(np.mean(wave ** 2)) + 1e-12), best


def levels(samples):
    frames = samples[:len(samples) // FRAME * FRAME].reshape(-1, FRAME)
    return np.sqrt(np.mean(frames ** 2, axis=1)) if len(frames) else np.zeros(0)


class Guard:
    KEEP = 14               # Seconds of each microphone to remember
    MARGIN = 2              # A person is louder than the leak by this much
    TRACE = 0.02            # What is left of a device's own sound
    OPEN = 15               # Frames to keep listening after that, 300 ms

    def __init__(self):
        self.mics = {}      # role: recent frames
        self.sounds = deque(maxlen=24)
        self.paths = {}     # (microphone, device): Path
        self.checked = {}

    def forget(self, role):
        """A device left. It may come back somewhere else."""
        self.mics.pop(role, None)
        self.paths = {key: path for key, path in self.paths.items() if role not in key}
        self.sounds = deque((s for s in self.sounds if s.device != role), maxlen=24)

    def played(self, device, start, pcm, text=""):
        voice = np.frombuffer(pcm[:len(pcm) // 2 * 2], "<i2").astype(np.float32)
        count = int(len(voice) * RATE / 22050)
        if count > FRAME:
            samples = np.interp(np.arange(count) * 22050 / RATE, np.arange(len(voice)), voice)
            self.sounds.append(Sound(device, start, samples.astype(np.float32), text))

    def path(self, mic, device):
        # Browsers remove most of what their own device plays. Expect a trace.
        own = Path(leaks=True, lag=0.2, gain=self.TRACE)
        return self.paths.setdefault((mic, device), own if mic == device else Path())

    def near(self, now):
        """Sounds that a microphone could be hearing now."""
        return [s for s in self.sounds if s.start - 0.1 <= now <= s.end + SLACK[1]]

    def hear(self, role, pcm, now=None):
        """Take microphone audio and return it without what was leaked."""
        now = now or time.monotonic()
        block = np.frombuffer(pcm, "<i2").astype(np.float32)
        kept = self.mics.setdefault(role, deque())
        if kept and now - kept[-1][0] > 0.5:
            kept.clear()        # The microphone was off, so the times no longer line up
        kept.append((now, block))
        while kept and now - kept[0][0] > self.KEEP:
            kept.popleft()
        out = None
        for sound in self.near(now):
            path = self.path(role, sound.device)
            if not path.leaks:
                continue
            for i in range(0, len(block), FRAME):
                at = int((now - (len(block) - i) / RATE - sound.start - path.lag) * RATE)
                # Rooms ring on after a sound and delays wander a little.
                part = sound.samples[max(0, at - 4000):max(0, at + 2400)]
                if len(part) < FRAME:
                    continue
                limit = self.MARGIN * path.gain * levels(part).max(initial=0)
                path.open = self.OPEN if np.sqrt(np.mean(block[i:i + FRAME] ** 2)) >= limit else path.open - 1
                if path.open <= 0:
                    out = block.copy() if out is None else out
                    out[i:i + FRAME] = 0
        return pcm if out is None else out.astype("<i2").tobytes()

    def check(self, role, now=None):
        """Look for each recent sound in this microphone. When a new leak is
        found, return when it started. Speech that began later is not real."""
        now = now or time.monotonic()
        kept = self.mics.get(role)
        found = None
        if not kept or not self.sounds or now - self.checked.get(role, 0) < 0.3:
            return None
        self.checked[role] = now
        for sound in list(self.sounds):
            length = min(now - sound.start, len(sound.samples) / RATE)
            finished = now >= sound.end + 0.6
            if role in sound.done or length < 1.2 or not (finished or length >= 1.6):
                continue
            blocks = [b for at, b in kept if at >= sound.start - SLACK[0]]
            if not blocks:
                continue
            begin = next(at for at, b in kept if at >= sound.start - SLACK[0]) - len(blocks[0]) / RATE
            mic = np.concatenate(blocks)
            if len(mic) < RATE:
                continue
            ref = sound.samples[:int(length * RATE)]
            path = self.path(role, sound.device)
            clear, best = align(mic, ref)
            lag = begin + best / RATE - sound.start
            again = clear >= FAIR and path.hint is not None and abs(lag - path.hint) < 0.2
            if clear >= SURE or (finished and again):
                new = not path.leaks
                floor = self.TRACE if role == sound.device else 0
                path.leaks, path.misses = True, 0
                path.lag = lag
                there, here = levels(ref), levels(mic[best:best + len(ref)])
                size = min(len(there), len(here))
                loud = there[:size] > 0.3 * there.max(initial=1)
                gain = float(np.median(here[:size][loud] / there[:size][loud])) if loud.any() else 0
                path.gain = max(floor, gain if new else max(gain, path.gain * 0.7))
                sound.done.add(role)
                if new:
                    found = min(found or now, sound.start + path.lag)
            elif finished or length >= 2.8:
                sound.done.add(role)
                path.misses += 1
                path.hint = lag if clear >= FAIR else None
                if path.leaks is None and length >= 2 or path.misses >= 3:
                    path.leaks, path.gain = role == sound.device, self.TRACE
        return found

    def shared(self, role):
        """Another device in this room can be heard by this microphone."""
        return any(mic == role != device and path.leaks for (mic, device), path in list(self.paths.items()))

    def own_words(self, role, heard, began, sure=1.0):
        """Leave out what a loudspeaker said while this was being heard. It
        works when the leak is too faint or noisy to compare the sound."""
        now = time.monotonic()
        close = [s for s in list(self.sounds) if s.text and s.start < now and s.end + 1.2 > began]
        if self.shared(role) and (sure < 0.6 or len(heard.split()) < 3 and any(s.device != role for s in close)):
            # In a shared room a stray word during playback is hardly ever
            # real, nor is English that sounds more like another language.
            return ""
        return unspoken(heard, " ".join(s.text for s in close)) if close else heard

    def unsure(self, role, began, now=None):
        """Speech began after a sound did. Nobody knows yet whether this
        microphone hears that sound. Waiting a moment is better than saying something invented."""
        now = now or time.monotonic()
        return any(self.path(role, s.device).leaks is None and role not in s.done
                   and s.start < began and now <= s.end + 0.8 for s in self.near(now))
