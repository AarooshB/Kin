"""Download versioned model data only. No remote Python code is loaded."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
import hashlib
import json
import os

ROOT = Path(__file__).resolve().parent.parent
MODELS = ROOT / "models"
VOICES = {"en": "en_US-amy-medium", "ml": "ml_IN-arjun-medium", "hi": "hi_IN-rohan-medium"}


def memory():
    return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")


def group(repo, rev, directory, names, prefix=""):
    for name in names:
        yield f"https://huggingface.co/{repo}/resolve/{rev}/{prefix}{name}", MODELS / directory / name


def compact():
    """Phrase translation for Macs with less than 32 GB of memory."""
    for pair, rev in [("en-indic", "184bb0d10bd68d1240d16adc58e31260028941b1"),
                      ("indic-en", "42a77c8d182f005185f2b56e57cce2a252a2a928")]:
        yield from group(f"manasdutta04/indictrans2-{pair}-dist-200M-ct2", rev, pair,
                         ["config.json", "source_vocabulary.json", "target_vocabulary.json", "model.bin", "model.SRC", "model.TGT"])
    # The compact models supply identical SentencePiece files for both sizes.
    for pair, rev in [("en-indic", "de189241667732a47d642761f01076dcd7a0cc96"),
                      ("indic-en", "1caf7aa808aca6cc3daa776c9ab9c340ee3dd686")]:
        yield from group(f"AI-pro11/indictrans2-{pair}-ct2-int8", rev, pair + "-1b",
                         ["config.json", "source_vocabulary.txt", "target_vocabulary.txt", "model.bin"])


def files():
    yield from group("mlx-community/whisper-large-v3-turbo", "a4aaeec0636e6fef84abdcbe3544cb2bf7e9f6fb",
                     "whisper", ["config.json", "weights.safetensors"])
    yield from group("typealias/SraVaani-1.5-CoreML", "aa636303db1cd52ef6dafd2e65a6d2ed7cb05174", "sravaani",
                     ["LICENSE", "embed.bin", "preproc_fb.bin", "preproc_window.bin", "tokenizer.model"]
                     + [f"{model}.mlmodelc/{name}" for model in ("encoder", "predictor", "joint")
                        for name in ("analytics/coremldata.bin", "coremldata.bin", "metadata.json",
                                     "model.mil", "weights/weight.bin")])
    if memory() >= 32 * 2**30:
        yield from group("mlx-community/gemma-4-26B-A4B-it-qat-4bit", "0e3cbab38ce568cf6e23543010d08d03b731910c",
                         "gemma", ["config.json", "generation_config.json", "chat_template.jinja", "tokenizer.json",
                                   "tokenizer_config.json", *(f"model-0000{i}-of-00003.safetensors" for i in (1, 2, 3)),
                                   "model.safetensors.index.json"])
    else:
        yield from compact()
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
