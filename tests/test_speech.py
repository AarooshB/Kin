"""Real models on Apple silicon. Only synthesized speech is used."""
import unittest
import numpy as np
from engine.speech import Interpreter, TO_COMMON, TO_MALAYALAM

class TestSpeech(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = Interpreter()
        cls.engine.warmup()

    def test_transliteration(self):
        original = "ഞാൻ നാളെ വീട്ടിൽ വരും"
        self.assertEqual(original.translate(TO_COMMON).translate(TO_MALAYALAM),original)

    def test_translation(self):
        for src, dst, words, expected in [
            ("en","ml","Have you eaten breakfast?", "രാവിലെ"),
            ("en","hi","Have you eaten breakfast?", "नाश्ता"),
            ("ml","en","നീ എപ്പോഴാണ് വീട്ടിലേക്ക് വരുന്നത്?", "coming home"),
            ("hi","en","मैं ठीक हूँ।", "fine"),
        ]:
            with self.subTest(src=src,dst=dst):
                self.assertIn(expected,self.engine.translate(words,src,dst).lower())

    def test_real_audio(self):
        for src, dst, words, expected in [
            ("en","ml","I will call you tomorrow.", "നാളെ"),
            ("ml","en","ഞാൻ നാളെ വിളിക്കാം.", "tomorrow"),
            ("ml","en","എനിക്ക് സുഖമാണ്.", "fine|well|okay|good"),
            ("en","hi","I will call you tomorrow.", "कल"),
            ("hi","en","आप कैसे हैं?", "how are you"),
        ]:
            with self.subTest(src=src,dst=dst,phrase=words):
                audio = self.engine.sample(words,src)
                result = self.engine.process(audio,src,dst)
                print(src, dst, result.heard,"→",result.translated,round(result.elapsed,3),"s",flush=True)
                self.assertRegex(result.translated.lower(),expected)
                self.assertGreater(len(result.audio),8000)
                self.assertGreater(np.abs(np.frombuffer(result.audio,dtype="<i2")).max(),1000)

    def test_cross_talk(self):
        for src, actual, sentence in [
            ("ml", "en", "I will call you tomorrow."),
            ("hi", "en", "How are you today?"),
            ("en", "ml", "നീ എപ്പോഴാണ് വീട്ടിലേക്ക് വരുന്നത്?"),
            ("en", "hi", "आप कैसे हैं?"),
        ]:
            with self.subTest(src=src,actual=actual):
                pcm = self.engine.sample(sentence,actual)
                self.assertFalse(self.engine.recognize(pcm, src))

    def test_silence(self):
        for lang in ("ml","hi","en"):
            self.assertFalse(self.engine.recognize(bytes(64000),lang))

    def test_unsupported_pair(self):
        with self.assertRaises(ValueError):
            self.engine.translate("test","hi","ml")

    def test_background(self):
        rng = np.random.default_rng(7)
        for noise in [rng.normal(0, 1500, 16000), 1800*np.sin(np.arange(16000)*0.17)]:
            pcm = bytes(3200) + noise.astype('<i2').tobytes() + bytes(9600)
            for lang in ('en','ml','hi'):
                self.assertEqual(self.engine.recognize(pcm, lang), '')

    def test_spoken_hindi(self):
        for words, meaning in [('खाना खा लिया?', 'eaten|did you eat'),
                               ('आज मैं नहीं आ सकता।', "can't come|cannot come|can not come|not coming today"),
                               ('कल फोन करना', 'call (me )?tomorrow')]:
            with self.subTest(words=words):
                result = self.engine.process(self.engine.sample(words, 'hi'), 'hi', 'en')
                self.assertRegex(result.translated.lower(), meaning, result.heard)

    def test_guest_call_meaning(self):
        for lang, line, anchors in [
            ('ml', 'നാളെ രാവിലെ വിളിച്ചാൽ മതി', ['call', 'tomorrow', 'morning']),
            ('ml', 'ഇന്ന് വരാൻ പട്ടില്ല്', ["can.t|cannot|unable|not coming", 'today']),
            ('ml', 'ഞാൻ പറഞ്ഞത് മനസ്സിലായോ', ['understand', 'said']),
            ('ml', 'ഇന്നലെ മഴ പെയ്തതുകൊണ്ട് ഞാൻ പുറത്തു പോയില്ല', ['yesterday', 'rain', "not|n.t"]),
            ('ml', 'നീ എന്തെടുക്കുവാ', ['what are you doing']),
            ('hi', 'वो कल नहीं आएगी.', ['she', "not|n.t", 'tomorrow']),
            ('en', "I won't be able to come today.", ['ഇന്ന്', 'വരാൻ', 'പറ്റില്ല|കഴിയില്ല']),
            ('en', 'What time are you coming tomorrow?', ['നാളെ', 'മണി|സമയ|ടൈം', 'വര']),
            ('en', "I didn't say that.", ['പറ', 'ല്ല']),
        ]:
            with self.subTest(line=line):
                output = self.engine.translate(line, lang, 'ml' if lang == 'en' else 'en')
                for anchor in anchors:
                    self.assertRegex(output.lower(), anchor)

    def test_conversation_meaning(self):
        from engine.conversation import Turn
        def turn(text):
            translated = self.engine.translate(text, "en", "ml")
            return Turn("en", text, translated, 100)
        river = turn("We were walking along the river.")
        money = turn("Where did the money go?")
        shore = self.engine.translate("We sat on the bank.", "en", "ml", (river,))
        self.assertRegex(shore, "കരയിൽ|തീരത്ത്|കടവത്ത്")
        self.assertNotRegex(shore, "ബാങ്ക്|പുഴയിലൂടെ")
        self.assertIn("ബാങ്ക", self.engine.translate("I went to the bank.", "en", "ml", (money,)))
        bus = turn("When is the bus coming?")
        answer = self.engine.translate("അഞ്ചിന്", "ml", "en", (bus,))
        self.assertRegex(answer.lower(), "at five|five o|at 5")
        self.assertNotIn("bus", answer.lower())

    def test_conversation_is_not_recited(self):
        # Kin once answered new lines with sentences from earlier in the call.
        from engine.conversation import Turn
        earlier = [("en", "I went to the doctor this morning. He said everything is fine."),
                   ("ml", "I can't come home tomorrow. I have work. I'll come on Saturday."),
                   ("ml", "It rained heavily here yesterday. The power went out. I couldn't sleep all night.")]
        history = tuple(Turn(who, text, self.engine.translate(text, "en", "ml"), 9e9) for who, text in earlier)
        for line, wanted in (("The UN also hopes to finalize a fund to help countries", "യു|ഫണ്ട്|രാജ്യ"),
                             ("Soon, officers equipped with riot", "ഓഫീസ|റിയോട്ട്|പോലീസ"),
                             ("My flight got cancelled", "ഫ്ലൈറ്റ്")):
            reply = self.engine.translate(line, "en", "ml", history)
            with self.subTest(line=line, reply=reply):
                self.assertRegex(reply, wanted)
                self.assertNotRegex(reply, "മഴ|ശനി|ഉറങ്ങ|ഡോക്ട")

    def test_breath_is_silence(self):
        rng = np.random.default_rng(0)
        for lang in ("en", "ml", "hi"):
            for _ in range(5):
                breath = np.convolve(rng.normal(0, 1, 14000), np.ones(4) / 4, "same") * np.hanning(14000) * 900
                self.assertEqual(self.engine.recognize(breath.astype("<i2").tobytes(), lang), "")

    def test_garbled_fragments(self):
        self.assertEqual(self.engine.translate("ക്ക താ ലാ ങ്ങ ങ്ങ", "ml", "en"), "")
        self.assertEqual(self.engine.translate("the the the the the", "en", "ml"), "")
