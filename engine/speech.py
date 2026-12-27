"""Offline speech, phrase translation and playback. Call from a single worker."""
import re
import time
from dataclasses import dataclass

import numpy as np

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


@dataclass
class Translation:
    heard: str
    translated: str
    audio: bytes
    elapsed: float


class Interpreter:
    def __init__(self):
        import ctranslate2
        import sentencepiece as sp
        from piper_tts import PiperVoice
        import sherpa_onnx
        self.malayalam = sherpa_onnx.OfflineRecognizer.from_nemo_ctc(
            model=str(MODELS / "malayalam/model.onnx"),
            tokens=str(MODELS / "malayalam/tokens.txt"), num_threads=4, provider="cpu")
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
        self.voices = {lang: PiperVoice.load(MODELS / "voices" / (name + ".onnx"))
                       for lang, name in VOICES.items()}

    def translate(self, text, src, dst, context=None):
        if (src == "en") == (dst == "en") or src not in TAGS or dst not in TAGS:
            raise ValueError("Select English with Malayalam or Hindi")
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

    def speak(self, text, lang):
        return b"".join(chunk.audio_int16_bytes for chunk in self.voices[lang].synthesize(text))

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
        import mlx.core as mx
        from mlx_whisper.audio import log_mel_spectrogram, N_SAMPLES, N_FRAMES
        from mlx_whisper.transcribe import ModelHolder
        from mlx_whisper.decoding import detect_language, decode
        model = ModelHolder.get_model(str(MODELS / "whisper"), mx.float16)
        # Room phrases fit in one Whisper window. Share its encoder output
        # between cross-talk detection and transcription.
        audio = np.pad(audio, (1600, 3200))
        mel = log_mel_spectrogram(audio, n_mels=model.dims.n_mels,
                                  padding=max(0, N_SAMPLES-len(audio)))
        features = model.encoder(mel[None, :N_FRAMES].astype(mx.float16))[0]
        _, probabilities = detect_language(model, features)
        english = probabilities["en"]
        if (english < 0.10 if lang == "en" else english > 0.94):
            return ""
        if lang == "ml":
            stream = self.malayalam.create_stream()
            # Keep the CTC window aligned to the voice. Variable VAD padding
            # was changing the last syllable of some Malayalam negatives.
            edges = np.flatnonzero(np.abs(audio) > 0.003)
            clip = audio[edges[0]:edges[-1] + 1]
            stream.accept_waveform(16000, np.pad(clip, (1600, 4800)))
            self.malayalam.decode_stream(stream)
            return stream.result.text.strip()
        result = decode(model, features, language=lang, sample_len=100,
                        without_timestamps=True)
        if (result.avg_logprob < -1.3 or result.compression_ratio > 2.4
                or (result.no_speech_prob > 0.6 and result.avg_logprob < -0.8)):
            return ""
        return result.text.strip()

    def process(self, pcm, src, dst, synthesize=True, context=None):
        started = time.monotonic()
        heard = self.recognize(pcm, src)
        translated = self.translate(heard, src, dst, context)
        speech = self.speak(translated, dst) if translated and synthesize else b""
        return Translation(heard, translated, speech, time.monotonic() - started)

    def warmup(self):
        self.recognize(self.sample("Hello, good morning.", "en"), "en")
        for src, dst, text in [("en", "ml", "I will call you tomorrow."), ("en", "hi", "I will call you tomorrow."),
                               ("ml", "en", "ഞാൻ നാളെ വിളിക്കാം.")]:
            self.speak(self.translate(text, src, dst), dst)

    def sample(self, text, lang):
        from scipy.signal import resample_poly
        audio = np.frombuffer(self.speak(text, lang), dtype="<i2").astype(np.float32)
        return resample_poly(audio, 320, 441).clip(-32768, 32767).astype("<i2").tobytes()
