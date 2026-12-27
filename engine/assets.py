"""Download versioned model data only. No remote Python code is loaded."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
import hashlib
import json

ROOT = Path(__file__).resolve().parent.parent
MODELS = ROOT / "models"
VOICES = {"en": "en_US-amy-medium", "ml": "ml_IN-arjun-medium", "hi": "hi_IN-rohan-medium"}


def files():
    def group(repo, rev, directory, names, prefix=""):
        for name in names:
            yield f"https://huggingface.co/{repo}/resolve/{rev}/{prefix}{name}", MODELS / directory / name
    yield from group("mlx-community/whisper-large-v3-turbo", "a4aaeec0636e6fef84abdcbe3544cb2bf7e9f6fb",
                     "whisper", ["config.json", "weights.safetensors"])
    yield from group("jeswinjestin/sherpa-onnx-nemo-ctc-indicconformer-malayalam",
                     "df51f97ec88b14b37a0beede6b547b4e534b50f8", "malayalam", ["model.onnx", "tokens.txt"])
    for pair, rev in [("en-indic", "184bb0d10bd68d1240d16adc58e31260028941b1"),
                      ("indic-en", "42a77c8d182f005185f2b56e57cce2a252a2a928")]:
        yield from group(f"manasdutta04/indictrans2-{pair}-dist-200M-ct2", rev, pair,
                         ["config.json", "source_vocabulary.json", "target_vocabulary.json", "model.bin", "model.SRC", "model.TGT"])
    # The compact models supply identical SentencePiece files for both sizes.
    for pair, rev in [("en-indic", "de189241667732a47d642761f01076dcd7a0cc96"),
                      ("indic-en", "1caf7aa808aca6cc3daa776c9ab9c340ee3dd686")]:
        yield from group(f"AI-pro11/indictrans2-{pair}-ct2-int8", rev, pair + "-1b",
                         ["config.json", "source_vocabulary.txt", "target_vocabulary.txt", "model.bin"])
    for lang, voice in VOICES.items():
        prefix = "/".join([lang, *voice.split("-")]) + "/"
        yield from group("rhasspy/piper-voices", "c6f97394e50f7b497d4c739188a49a0f1b532767",
                         "voices", [voice + ".onnx", voice + ".onnx.json"], prefix)


def fetch(item):
    url, path = item
    path.parent.mkdir(exist_ok=True, parents=True)
    if not path.exists():
        print("Downloading", path.relative_to(ROOT), flush=True)
        tmp = path.with_suffix(path.suffix + ".partial")
        subprocess.run(["curl", "-fsSL", "--retry", "3", "--connect-timeout", "20", "-o", tmp, url], check=True)
        tmp.replace(path)

    # This pinned ONNX export produces 50 logits for 200 frames (factor 4).
    # Its incorrect factor 8 metadata makes sherpa discard half the utterance.
    if path == MODELS / "malayalam/model.onnx":
        with path.open("r+b") as model:
            model.seek(-256, 2)
            offset = model.tell()
            tail = model.read()
            marker = b"subsampling_factor\x12\x01"
            if marker + b"8" in tail:
                model.seek(offset + tail.index(marker) + len(marker))
                model.write(b"4")
    with path.open("rb") as stream:
        return str(path.relative_to(MODELS)), hashlib.file_digest(stream, "sha256").hexdigest()


if __name__ == "__main__":
    with ThreadPoolExecutor(4) as pool:
        hashes = dict(pool.map(fetch, files()))
    lock = Path(__file__).with_name("models.json")
    expected = json.loads(lock.read_text())
    for name, digest in hashes.items():
        if expected.get(name) != digest:
            raise SystemExit(f"Model verification failed for {name}. Check models/ before starting.")
    print("All model files ready.")
