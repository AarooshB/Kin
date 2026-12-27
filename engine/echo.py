"""Keep Kin from interpreting its own voice.

Two devices in one room hear each other. The Mac's microphone picks up the
Malayalam that the phone is playing, and a recognizer that expects English
turns it into English sentences nobody said. The browser can only remove what
its own device plays, so the server compares each microphone with everything
that was played. Audio stays in memory for a few seconds."""
from collections import deque
from dataclasses import dataclass, field
import time

import numpy as np

RATE = 16000
FRAME = 320                 # 20 ms
BAND = 250, 4000            # Hz. Small speakers and phone microphones share this
SURE = 18                   # How far the best alignment stands out in a real leak
SLACK = 0.4, 2.5            # Seconds the sound may come before or after its due time


@dataclass
class Sound:
    """One translated piece as it is played on a device."""
    device: str
    start: float
    samples: np.ndarray     # 16 kHz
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
    MARGIN = 2.5            # A person is louder than the leak by this much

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

    def played(self, device, start, pcm):
        voice = np.frombuffer(pcm[:len(pcm) // 2 * 2], "<i2").astype(np.float32)
        count = int(len(voice) * RATE / 22050)
        if count > FRAME:
            samples = np.interp(np.arange(count) * 22050 / RATE, np.arange(len(voice)), voice)
            self.sounds.append(Sound(device, start, samples.astype(np.float32)))

    def path(self, mic, device):
        # Browsers already remove most of what their own device plays.
        return self.paths.setdefault((mic, device), Path(leaks=False if mic == device else None))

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
                if np.sqrt(np.mean(block[i:i + FRAME] ** 2)) < limit:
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
            if clear >= SURE:
                new = not path.leaks
                path.leaks, path.misses = True, 0
                path.lag = begin + best / RATE - sound.start
                there, here = levels(ref), levels(mic[best:best + len(ref)])
                size = min(len(there), len(here))
                loud = there[:size] > 0.3 * there.max(initial=1)
                gain = float(np.median(here[:size][loud] / there[:size][loud])) if loud.any() else 0
                path.gain = gain if new else max(gain, path.gain * 0.7)
                sound.done.add(role)
                if new:
                    found = min(found or now, sound.start + path.lag)
            elif finished or length >= 2.8:
                sound.done.add(role)
                path.misses += 1
                if path.leaks is None and length >= 2 or path.misses >= 3:
                    path.leaks = False
        return found

    def unsure(self, role, began, now=None):
        """Speech began after a sound did. Nobody knows yet whether this
        microphone hears that sound. Waiting a moment is better than saying something invented."""
        now = now or time.monotonic()
        return any(self.path(role, s.device).leaks is None and role not in s.done
                   and s.start < began and now <= s.end + 0.8 for s in self.near(now))
