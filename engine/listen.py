"""Malayalam and Hindi speech to text. SraVaani 1.5 runs on the Apple Neural Engine.

It was trained on spontaneous Indian speech and writes the English words that
people mix into Malayalam and Hindi. Audio is mono float32 at 16 kHz."""
import numpy as np

from .assets import MODELS

BUCKETS = (64, 128, 384, 1280)      # 10 ms mel frames per compiled encoder
LIMIT = 1280 * 160                  # 12.8 seconds
BLANK = 16384
SCRIPTS = {"ml": (0x0D00, 0x0D80), "hi": (0x0900, 0x0980)}


def half(length):
    return (length - 1) // 2 + 1


class Listener:
    def __init__(self, folder=MODELS / "sravaani"):
        import coremltools as ct
        import sentencepiece as sp

        def model(name, function=None):
            return ct.models.CompiledMLModel(str(folder / (name + ".mlmodelc")),
                                             ct.ComputeUnit.CPU_AND_NE, function_name=function)
        self.encoders = {size: model("encoder", f"enc_t{size}") for size in BUCKETS}
        self.predictor, self.joint = model("predictor"), model("joint")
        self.embeddings = np.fromfile(folder / "embed.bin", "<f2").reshape(-1, 640)
        self.filters = np.fromfile(folder / "preproc_fb.bin", "<f4").reshape(128, 257)
        self.window = np.zeros(512, np.float32)
        self.window[56:456] = np.fromfile(folder / "preproc_window.bin", "<f4")
        self.tokens = sp.SentencePieceProcessor(model_file=str(folder / "tokenizer.model"))
        # The invitation fixes the language. Never drift into another script.
        pieces = [self.tokens.id_to_piece(i) for i in range(self.tokens.get_piece_size())]
        self.masks = {}
        for lang, (low, high) in SCRIPTS.items():
            mask = np.zeros(BLANK + 1, np.float32)
            for i, piece in enumerate(pieces):
                if any(ord(c) > 0x24F and c not in "▁।\u200c\u200d" and not low <= ord(c) < high for c in piece):
                    mask[i] = -np.inf
            self.masks[lang] = mask
        zero = np.zeros((1, 640, 1, 1), np.float16)
        self.initial = self.predict(BLANK, zero, zero)

    def predict(self, token, hidden, cell):
        out = self.predictor.predict({"emb": self.embeddings[token].reshape(1, 640, 1, 1),
                                      "h_in": hidden, "c_in": cell})
        return tuple(out[name].astype(np.float16) for name in ("pred_proj", "h_out", "c_out"))

    def features(self, audio):
        count = len(audio) // 160
        emphasized = np.pad(np.append(audio[:1], audio[1:] - 0.97 * audio[:-1]), 256)
        frames = emphasized[np.arange(count)[:, None] * 160 + np.arange(512)] * self.window
        power = np.abs(np.fft.rfft(frames, axis=1)) ** 2
        mel = np.log(power @ self.filters.T + 2.0 ** -24)
        return (mel - mel.mean(0)) / (mel.std(0, ddof=1) + 1e-5)

    def encode(self, audio):
        mel = self.features(audio)
        size = next(b for b in BUCKETS if len(mel) <= b)
        padded = np.zeros((1, 1, size, 128), np.float16)
        padded[0, 0, :len(mel)] = mel
        inputs, total, valid = {"mel": padded}, size, len(mel)
        for name in ("m1", "m2", "m3"):
            total, valid = half(total), half(valid)
            used = (np.arange(total) < valid).astype(np.float16)
            inputs[name] = used.reshape(1, 1, total, 1)
        attend = np.outer(used, used).reshape(1, 1, total, total)
        inputs.update(valid_1d=used.reshape(1, 1, 1, total), att_valid=attend,
                      att_bias=np.where(attend > 0, 0, -10000).astype(np.float16))
        return self.encoders[size].predict(inputs)["hidden"].astype(np.float16), valid

    def transcribe(self, audio, lang):
        """Greedy transducer decoding. Long input is read in 12.8 second parts."""
        if len(audio) > LIMIT:
            return " ".join(filter(None, (self.transcribe(audio[i:i + LIMIT], lang)
                                          for i in range(0, len(audio), LIMIT))))
        if len(audio) < 1600:
            return ""
        encoded, valid = self.encode(audio.astype(np.float32))
        state, mask = self.initial, self.masks[lang]
        words, frame = [], 0
        while frame < valid:
            for _ in range(10):
                logits = self.joint.predict({"enc_proj": encoded[:, :, :, frame:frame + 1],
                                             "pred_proj": state[0]})["logits"].reshape(-1)
                token = int(np.argmax(logits[:BLANK + 1] + mask))
                advance = int(np.argmax(logits[BLANK + 1:BLANK + 6]))
                if token == BLANK:
                    frame += max(1, advance)
                    break
                words.append(token)
                state = self.predict(token, *state[1:])
                if advance:
                    frame += advance
                    break
            else:
                frame += 1
        return self.tokens.decode(words).strip()
