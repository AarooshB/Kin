"""Kin must not interpret its own voice, nor silence people over it."""
import time
import unittest

import numpy as np

from engine.echo import FRAME, Guard, unspoken
from engine.speech import voiced

rng = np.random.default_rng(2)


def voice(seconds, pitch):
    """Something with the changing pitch and loudness of speech."""
    t = np.arange(int(seconds * 16000)) / 16000
    phase = 2 * np.pi * np.cumsum(pitch * (1 + 0.2 * np.sin(5 * t + pitch) + 0.1 * np.sin(1.7 * pitch * t))) / 16000
    wave = sum(np.sin(k * phase + k * k) / k for k in range(1, 25)) + 0.3 * rng.normal(0, 1, len(t))
    return wave * (0.4 + abs(np.sin(7 * t + pitch))) * 3000


def pcm(samples):
    return samples.clip(-32768, 32767).astype("<i2").tobytes()


class TestEcho(unittest.TestCase):
    def listen(self, mic, sound, mic_role="me", device="guest"):
        """Feed a microphone while `sound` plays. Returns what was let through."""
        guard, heard, found = Guard(), [], None
        there = np.interp(np.arange(int(len(sound) * 1.378125)) / 1.378125, np.arange(len(sound)), sound)
        guard.played(device, 100, pcm(there))
        for i in range(0, len(mic) - 959, 960):
            now = 100 + (i + 960) / 16000
            heard.append(np.frombuffer(guard.hear(mic_role, pcm(mic[i:i + 960]), now), "<i2"))
            found = found or guard.check(mic_role, now)
        return guard, np.concatenate(heard).astype(float), found

    def test_other_device_in_the_room(self):
        sound = voice(4, 170)
        mic = rng.normal(0, 15, 6 * 16000)
        mic[4000:4000 + len(sound)] += 0.2 * sound
        guard, heard, found = self.listen(mic, sound)
        self.assertTrue(guard.path("me", "guest").leaks)
        self.assertAlmostEqual(found, 100.25, delta=0.05)
        # Once the leak is known the rest of it is silent.
        self.assertLess(np.abs(heard[int(3.4 * 16000):]).max(), 80)

    def test_louder_person_is_kept(self):
        sound, person = voice(5, 170), voice(1, 110)
        mic = rng.normal(0, 15, 7 * 16000)
        mic[4000:4000 + len(sound)] += 0.1 * sound
        mic[4 * 16000:5 * 16000] += person
        _, heard, _ = self.listen(mic, sound)
        kept = heard[4 * 16000:5 * 16000]
        self.assertGreater(np.sqrt(np.mean(kept ** 2)), 0.9 * np.sqrt(np.mean(person ** 2)))

    def test_separate_homes(self):
        sound, person = voice(4, 170), 0.3 * voice(6, 120)
        mic = person + rng.normal(0, 15, len(person))
        guard, heard, found = self.listen(mic, sound)
        self.assertIs(guard.path("me", "guest").leaks, False)
        self.assertIsNone(found)
        np.testing.assert_array_equal(heard, np.frombuffer(pcm(mic), "<i2")[:len(heard)])

    def test_waits_only_until_it_knows(self):
        guard = Guard()
        guard.played("guest", 100, pcm(voice(4, 170)))
        self.assertTrue(guard.unsure("me", 100.5, now=101))
        self.assertFalse(guard.unsure("me", 99.5, now=101))     # Was already talking
        self.assertFalse(guard.unsure("guest", 100.5, now=101))
        self.assertFalse(guard.unsure("me", 100.5, now=105))

    def test_own_words(self):
        played = "I can't come home tomorrow. I've got work. I'll come on Saturday."
        self.assertEqual(unspoken("I can't come home tomorrow, I got work", played), "")
        self.assertEqual(unspoken("Okay, see you on Sunday then", played), "Okay, see you on Sunday then")
        self.assertEqual(unspoken("നാളെ വരാൻ പറ്റില്ല", "നാളെ വരാൻ പറ്റില്ല. ജോലി ഉണ്ട്."), "")
        # Ordinary words that both people happen to use are not an echo.
        for heard, played in (("നാളെ വീട്ടിൽ വരാൻ പറ്റില്ല ജോലി ഉണ്ട്", "എക്സാം കഴിഞ്ഞിട്ട് ഞാൻ വീട്ടിൽ വരും."),
                              ("I will come home on Sunday", played), ("Come home", played)):
            self.assertEqual(unspoken(heard, played), heard)

    def test_stray_words_in_a_shared_room(self):
        guard = Guard()
        now = time.monotonic()
        guard.played("guest", now - 1, pcm(voice(4, 170)), "നാളെ വിളിക്കാം.")
        self.assertEqual(guard.own_words("me", "Stop.", now - 0.5), "Stop.")
        guard.path("me", "guest").leaks = True
        self.assertEqual(guard.own_words("me", "Stop.", now - 0.5), "")
        self.assertEqual(guard.own_words("me", "Please stop talking now", now - 0.5), "Please stop talking now")
        self.assertEqual(guard.own_words("me", "The fifth cap in September", now - 9, sure=0.2), "")

    def test_breath_is_not_a_word(self):
        breath = rng.normal(0, 1, 16000) * np.hanning(16000) * 0.03
        self.assertEqual(voiced(breath), 0)
        self.assertGreater(voiced(voice(0.4, 140) / 32768), 3)
        self.assertEqual(voiced(np.zeros(FRAME)), 0)
