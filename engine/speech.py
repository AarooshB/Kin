"""Offline speech, phrase translation and playback. Call from a single worker."""
import re
import time
import unicodedata
from dataclasses import dataclass

import numpy as np

from . import meaning
from .listen import Listener
from .meaning import repeats, sentences
from .conversation import conversational, everyday, normalize_speech, topic
from .quality import choose
from .assets import MODELS, VOICES

TAGS = {"en": "eng_Latn", "ml": "mal_Mlym", "hi": "hin_Deva"}
# IndicTrans2 uses the shared 0x00..0x5e portion of the Indic blocks.
# Chillu letters such as ൻ and ൾ must remain in Malayalam even in the model.
TO_COMMON = {0xD00+i: 0x900+i for i in range(0x5f)}
TO_MALAYALAM = {v: k for k, v in TO_COMMON.items()}


def history_tokens(text, lang, tokenizer):
    text = normalize_speech(text, lang)
    if text[-1:] not in ".!?।":
        text += "."
    if lang == "ml":
        text = text.translate(TO_COMMON)
    return tokenizer.encode(re.sub(r"([.!?।,;:])", r" \1 ", text), out_type=str)


def encode(encoder, mel):
    """The Whisper encoder without its requirement for a 30 second input."""
    import mlx.nn as nn
    x = nn.gelu(encoder.conv2(nn.gelu(encoder.conv1(mel))))
    x = x + encoder._positional_embedding[:x.shape[1]]
    for block in encoder.blocks:
        x, _, _ = block(x)
    return encoder.ln_post(x)


def tighten(pcm):
    """The voices open and close every line with about a quarter second of
    silence. Without it the listener hears the first word that much sooner."""
    loud = np.flatnonzero(np.abs(np.frombuffer(pcm, "<i2").astype(np.int32)) > 64)
    if not len(loud):
        return pcm
    # At 22050 Hz keep 20 ms before the first sound and 120 ms after the last,
    # which is the breath between two pieces played one after the other.
    return pcm[max(0, loud[0] - 441) * 2:(loud[-1] + 2646) * 2]


def voiced(audio):
    """Count 20 ms steps that repeat at the pitch of a voice. Every spoken word
    has some. Breath, wind and taps have none, yet are heard as "you" or "hey"."""
    if len(audio) < 960:
        return 0
    frames = np.lib.stride_tricks.sliding_window_view(audio, 640)[::320]
    frames = frames - frames.mean(axis=1, keepdims=True)
    repeat = np.fft.irfft(np.abs(np.fft.rfft(frames, 2048)) ** 2)[:, :230]
    power = repeat[:, 0] / 640
    lags = np.arange(40, 230)       # 70 to 400 Hz
    match = (repeat[:, 40:] / (repeat[:, :1] * (1 - lags / 640) + 1e-9)).max(axis=1)
    return int(np.sum((match > 0.6) & (power > max((60 / 32768) ** 2, power.max() * 0.02))))


@dataclass
class Translation:
    heard: str
    translated: str
    audio: bytes
    elapsed: float
    complete: bool = True       # The line does not break off in mid-thought
    draft: str = ""             # Not passed on yet. It speeds up the next attempt


class Interpreter:
    def __init__(self):
        from piper_tts import PiperVoice
        self.listener = Listener()
        self.voices = {lang: PiperVoice.load(MODELS / "voices" / (name + ".onnx"))
                       for lang, name in VOICES.items()}
        self.meaning = None
        self.sure = 1.0              # How much the last line sounded like English
        # MLX keeps freed buffers for reuse without a limit. Phrases of every
        # length would let that grow to the size of the models themselves.
        import mlx.core as mx
        mx.set_cache_limit(2**29)
        if meaning.available():
            self.meaning = meaning.Interpreter()
        else:
            self.load_compact()

    def load_compact(self):
        """Phrase translation for Macs without room for the conversation model."""
        import ctranslate2
        import sentencepiece as sp
        self.models = {}
        self.full = {}
        for pair in ("en-indic", "indic-en"):
            path = MODELS / pair
            large = MODELS / (pair + "-1b")
            if (large / "model.bin").exists():
                self.full[pair] = ctranslate2.Translator(
                    str(large), device="cpu", compute_type="int8", intra_threads=6)
            self.models[pair] = (
                ctranslate2.Translator(str(path), device="cpu", compute_type="int8", intra_threads=5),
                sp.SentencePieceProcessor(model_file=str(path / "model.SRC")),
                sp.SentencePieceProcessor(model_file=str(path / "model.TGT")),
            )

    def translate(self, text, src, dst, context=None, cancelled=None, said="", draft=""):
        if (src == "en") == (dst == "en") or src not in TAGS or dst not in TAGS:
            raise ValueError("Select English with Malayalam or Hindi")
        if not self.meaning:
            return self.translate_compact(text, src, dst, context[-2:] if context else None)
        text = unicodedata.normalize("NFC", text).strip()
        if not text or re.fullmatch(r"(\S+)(?:\s+\1){4,}[.!?]?", text, re.I):
            return ""
        # Checked wording for common questions, with no model time. Short
        # answers such as "No" depend on what was asked.
        if src == "en" and len(text.split()) > 2 and not said:
            spoken = conversational(text, src, dst, None)
            if spoken:
                return spoken
        return everyday(self.meaning.translate(text, src, dst, context or (), cancelled, said, draft), dst)

    def translate_compact(self, text, src, dst, context=None):
        pair, opposite = ("en-indic", "indic-en") if src == "en" else ("indic-en", "en-indic")
        model, encoder, decoder = self.models[pair]
        text = normalize_speech(text, src)
        if not text or re.fullmatch(r"(\S+)(?:\s+\1){4,}[.!?]?", text, re.I):
            return ""
        turns = context if isinstance(context, tuple) else ()
        sense = context if isinstance(context, str) else None
        if turns and turns[-1].speaker != src:
            sense = topic(turns[-1].english)
        spoken = conversational(text, src, dst, sense)
        if spoken is not None:
            return spoken
        original = text
        if src == "ml":
            # This CTC recognizer emits no punctuation. Keep yes/no questions
            # as questions, rather than translating them as statements.
            question = re.search(r"(?:^| )(?:എവിടെ|എപ്പോൾ|എപ്പോഴാണ്|എന്ത്|ആര്|എങ്ങനെ|എത്ര|എന്താ)(?: |$)", text)
            if text.endswith("ോ") or (text[-1] not in ".!?" and question):
                text += "?"
            text = text.translate(TO_COMMON)
        text = re.sub(r"(?<!\d)([.,])|([.,])(?!\d)|([!?।;:])", r" \g<0> ", text)
        pieces = [TAGS[src], TAGS[dst], *encoder.encode(text, out_type=str)]

        def render(tokens):
            line = decoder.decode(tokens).strip()
            if dst == "ml":
                line = line.translate(TO_MALAYALAM).replace("।", ".")
            return line

        # Feed paired history as source and a forced translation prefix.
        # Only complete turns fit in the budget. The prefix is never spoken.
        previous, prefix = [], []
        for turn in reversed(turns):
            if normalize_speech(turn.text(src), src).casefold() == original.casefold():
                break
            left = history_tokens(turn.text(src), src, encoder)
            right = history_tokens(turn.text(dst), dst, decoder)
            if max(len(previous) + len(left), len(prefix) + len(right)) > 56:
                break
            previous = left + previous
            prefix = right + prefix

        result = choose(self.full.get(pair, model), self.models[opposite][0],
                        pieces, render, original, src, dst, previous, prefix)
        if dst == "en" and result:
            result = re.sub(r"\bi\b", "I", result)
            result = result[0].upper() + result[1:]
            if result[-1] not in ".?!" and (original.endswith("?") or
                    re.match(r"^(Where|What|Why|How|When|Who) ", result)):
                result += "?"
        result = re.sub(r"\s+([.,!?।;:])", r"\1", result)
        result = everyday(result, dst)
        return re.sub(r"\s+'\s*(s|ll|m|d|ve|re|t)\b", r"'\1", result)

    def speak(self, text, lang, pace=1.0):
        from piper_tts import SynthesisConfig
        config = SynthesisConfig(length_scale=self.voices[lang].config.length_scale * pace)
        return b"".join(chunk.audio_int16_bytes for chunk in self.voices[lang].synthesize(text, config))

    def recognize(self, pcm, lang):
        audio = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0
        if not len(audio) or np.max(np.abs(audio)) < 0.004:
            return ""
        # Reject steady tones and broadband hiss even if the VAD fires.
        # Measure the loud part only so that trailing silence cannot mask noise.
        frames = audio[:len(audio)//320*320].reshape(-1, 320)
        power = np.mean(frames**2, axis=1)
        if len(power) < 5:
            return ""
        active = power[power > power.max() * 0.1]
        if len(active) >= 8 and np.percentile(active, 90) < 1.5 * np.percentile(active, 10):
            return ""
        if voiced(audio) < 2:
            return ""
        if lang != "en":
            text = self.listener.transcribe(np.pad(audio, (1600, 1600)), lang)
            # The other caller's English reached this microphone. Short borrowed
            # words such as "okay" or "thank you" are their own.
            words = re.findall(r"[^\W\d_]+", text)
            if len(words) > 2 and all(word.isascii() for word in words):
                return ""
            return text
        import mlx.core as mx
        from mlx_whisper.audio import log_mel_spectrogram, N_FRAMES
        from mlx_whisper.transcribe import ModelHolder
        from mlx_whisper.decoding import DecodingOptions, DecodingTask
        model = ModelHolder.get_model(str(MODELS / "whisper"), mx.float16)
        # Room phrases fit in one Whisper window. Share its encoder output
        # between cross-talk detection and transcription.
        # Fifteen seconds of silence after the phrase keeps the accuracy of the
        # full 30 second window. With ten, short phrases repeat or vanish.
        audio = np.pad(audio, (1600, 3200))
        frames = min(N_FRAMES, (len(audio) // 160 + 1500) // 2 * 2)
        mel = log_mel_spectrogram(audio, n_mels=model.dims.n_mels,
                                  padding=max(0, frames * 160 - len(audio)))[:frames]
        features = encode(model.encoder, mel[None].astype(mx.float16))
        task = DecodingTask(model, DecodingOptions(language=lang, sample_len=100, without_timestamps=True))
        task._get_audio_features = lambda encoded: encoded
        tokenizer = task.tokenizer
        heard = model.logits(mx.array([[tokenizer.sot]]), features)[0, 0].astype(mx.float32)
        languages = mx.softmax(heard[mx.array(tokenizer.all_language_tokens)])
        # Another language nearby would come out as English that nobody said.
        english = languages[tokenizer.all_language_codes.index("en")].item()
        self.sure = english
        if english < 0.10 or (english < 0.30 and english < languages.max().item()):
            return ""
        result = task.run(features)[0]
        if (result.avg_logprob < -1.3 or result.compression_ratio > 2.4
                or (result.no_speech_prob > 0.6 and result.avg_logprob < -0.8)):
            return ""
        return result.text.strip()

    def process(self, pcm, src, dst, synthesize=True, context=None, cancelled=None,
                said="", draft="", live=False, pace=1.0, clean=None, memo=None):
        """Interpret one turn, or with `live` the part of it heard so far.

        `clean` takes Kin's own voice out of what was heard.
        `said` was already passed on and is not repeated. While someone is still
        talking only finished thoughts are returned. In Malayalam and Hindi the
        word that turns a sentence into its opposite comes last, so a thought
        counts as finished once the next one has begun."""
        started = time.monotonic()
        stopped = cancelled or (lambda: False)

        def result(heard="", text="", audio=b"", complete=False, left=draft):
            return Translation(heard, text, audio, time.monotonic() - started, complete, left)
        if live and not self.meaning:
            return result()
        heard = "" if stopped() else self.recognize(pcm, src)
        if clean and heard:
            heard = clean(heard, self.sure if src == "en" else 1.0)
        if stopped() or not heard or (live and len(heard.split()) < 3):
            return result(heard)
        # The words are often complete before the pause that ends them. The
        # answer from a moment ago still holds if nothing has changed. Keep
        # this memo on the turn, never on the model shared by every call.
        question = heard, src, dst, said, context
        if memo is not None and question in memo:
            text = memo[question]
        else:
            text = self.translate(heard, src, dst, context, cancelled, said, draft).replace("...", "…")
            if stopped():
                return result(heard)
            if memo is not None:
                memo.clear()
                memo[question] = text
        # With next to nothing to go on the model can recite the conversation.
        if len(text) > 3 * len(heard) + 40:
            text = ""
        thoughts = sentences(text)
        if said:
            earlier = sentences(said) + [old for turn in context or () for old in sentences(turn.text(dst))]
            thoughts = [thought for thought in thoughts if not repeats(thought, earlier)]
        complete = bool(thoughts) and "…" not in text and (self.meaning is not None or not said)
        ready = thoughts
        if live:
            ready = thoughts[:-1]
            ready = ready[:next((i for i, thought in enumerate(ready) if thought.endswith("…")), len(ready))]
        speech = " ".join(ready).replace("…", "." if dst != "hi" else "।")
        audio = tighten(self.speak(speech, dst, pace)) if speech and synthesize and not stopped() else b""
        return result(heard, speech, audio, complete, " ".join(thoughts[len(ready):]) if live else text)

    def warmup(self):
        self.recognize(self.sample("Hello, good morning.", "en"), "en")
        for lang in ("ml", "hi"):
            self.recognize(self.sample("അ" if lang == "ml" else "अ", lang), lang)
        for src, dst, text in [("en", "ml", "I will call you tomorrow."), ("en", "hi", "I will call you tomorrow."),
                               ("ml", "en", "ഞാൻ നാളെ വിളിക്കാം."), ("hi", "en", "मैं कल फ़ोन करूँगा।")]:
            self.speak(self.translate(text, src, dst), dst)

    def sample(self, text, lang):
        from scipy.signal import resample_poly
        audio = np.frombuffer(self.speak(text, lang), dtype="<i2").astype(np.float32)
        return resample_poly(audio, 320, 441).clip(-32768, 32767).astype("<i2").tobytes()
