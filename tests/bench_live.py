"""Time whole turns spoken into a real room at normal speed.

The audio is made once and kept in --audio, so that two versions of the code
hear exactly the same samples. Run it against another checkout by pointing
PYTHONPATH there. Network and playback are not included. --flame adds a flame
graph; tests/bench_report.py compares two runs and draws them.

    PYTHONPATH=. python tests/bench_live.py --audio DIR --out run.json

Times are seconds from the first word. `lag` is from the last word to the last
piece of translated voice arriving. `heard` and `done` are what the listener
gets: pieces play one after another, and `heard` is when the first translated
sound comes out, `done` when the last one ends, counted from the last word. --real takes a folder of FLEURS style recordings
(<lang>/dev.tsv and <lang>/dev/*.wav) to add human voices."""
import argparse
import asyncio
import json
import os
import re
import sys
import threading
import time
import wave
from pathlib import Path

import numpy as np

import engine.call
from engine.server import Worker
from tests.test_call import TestRoom

sys.path.insert(1, str(Path(__file__).parent))
from flame import Sampler     # noqa: E402  Beside this file, whichever code is timed

CASES = {
    "en-short": ('en', "Is it still raining over there?"),
    "en-exams": ('en', "I will come home in December after my exams."),
    "en-three": ('en', "I went to the doctor this morning. He said everything is fine. But I have to go back next week."),
    "en-runon": ('en', "My flight got cancelled yesterday so I had to stay at the airport all night and I didn't sleep at all."),
    "en-long": ('en', "We finished painting the kitchen on Sunday. The new table arrives on Friday. I still need to buy chairs. Can you help me choose them next week?"),
    "ml-short": ('ml', 'നാളെ രാവിലെ വിളിച്ചാൽ മതി'),
    "ml-onam": ('ml', 'ഓണത്തിന് എല്ലാവരും വരുന്നുണ്ട് നീയും വാ'),
    "ml-three": ('ml', 'ഞാൻ നാളെ വീട്ടിൽ വരാൻ പറ്റില്ല. ജോലി ഉണ്ട്. ശനിയാഴ്ച വരാം'),
    "ml-rain": ('ml', 'ഇന്നലെ ഭയങ്കര മഴയായിരുന്നു ഇവിടെ. കറന്റ് പോയി. രാത്രി മുഴുവൻ ഉറങ്ങാൻ പറ്റിയില്ല'),
    "hi-short": ('hi', 'आप कब घर आ रहे हैं?'),
    "hi-three": ('hi', 'कल शाम को हम बाज़ार गए थे। बहुत भीड़ थी। मैंने सब्ज़ी नहीं खरीदी'),
    "noisy-en": ('en', "Please call me when you reach the station tonight."),
    "noisy-ml": ('ml', 'മരുന്ന് സമയത്ത് കഴിക്കണം. മറക്കരുത്'),
}
BOTH = ("en-three", "ml-rain")     # Both callers at once, the second 1 s later


def read(path):
    with wave.open(str(path)) as f:
        rate, channels, width = f.getframerate(), f.getnchannels(), f.getsampwidth()
        data = f.readframes(f.getnframes())
    if width == 2:
        x = np.frombuffer(data, "<i2").astype("f") / 32768
    else:
        x = np.frombuffer(data, "<f4").copy()
    x = x.reshape(-1, channels).mean(1)
    if rate != 16000:
        from scipy.signal import resample_poly
        x = resample_poly(x, 16000, rate)
    return (x * 32767).clip(-32768, 32767).astype("<i2")


def wave_data(path):
    """FLEURS ships float WAV, which the wave module does not read."""
    from scipy.io import wavfile
    rate, x = wavfile.read(path)
    x = x.astype("f") / (32768 if x.dtype == np.int16 else 1)
    if x.ndim > 1:
        x = x.mean(1)
    assert rate == 16000
    return (x / max(1e-6, abs(x).max()) * 20000).astype("<i2")


def trimmed(voice):
    loud = np.flatnonzero(abs(voice.astype(int)) > 300)
    return voice[loud[0]:loud[-1] + 1]


def make(folder, engine, real):
    folder.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(1)
    for name, (lang, line) in CASES.items():
        path = folder / f"{name}.{lang}.pcm"
        if not path.exists():
            voice = trimmed(np.frombuffer(engine.sample(line, lang), "<i2"))
            if name.startswith("noisy"):
                # White and low rumbling noise, about 12 dB under the voice.
                noise = rng.normal(0, 1, len(voice))
                noise += np.convolve(rng.normal(0, 1, len(voice)), np.ones(40) / 6, "same")
                noise *= np.sqrt(np.mean(voice.astype(float) ** 2) / np.mean(noise ** 2)) / 4
                voice = (voice + noise).clip(-32768, 32767).astype("<i2")
            path.write_bytes(voice.tobytes())
    for lang in ("en", "ml", "hi"):
        if not real or any(folder.glob(f"real-{lang}*.pcm")):
            continue
        taken = set()
        for row in sorted((Path(real) / lang / "dev.tsv").read_text().splitlines()):
            sentence, clip = row.split("\t")[:2]
            clip = Path(real) / lang / "dev" / clip
            voice = trimmed(wave_data(clip))
            if sentence not in taken and 3 * 16000 <= len(voice) <= 9 * 16000:
                taken.add(sentence)
                (folder / f"real-{lang}{len(taken)}.{lang}.pcm").write_bytes(voice.tobytes())
                if len(taken) == 2:
                    break
    return {path.name.split(".")[0]: (path.name.split(".")[1], np.fromfile(path, "<i2"))
            for path in sorted(folder.glob("*.pcm"))}


class Trace:
    """When each stage of the engine ran, and on which thread."""
    def __init__(self, worker):
        self.events = []
        engine = worker.engine
        for stage, name in (("recognize", "recognize"), ("translate", "translate"), ("speak", "speak")):
            setattr(engine, name, self.timed(stage, getattr(engine, name)))
        process, run, sent = worker.process, engine.process, {}

        def started(audio, *args, **options):
            now = time.perf_counter()
            self.events.append(("queue", sent.pop(id(audio), now), now, "", bool(options.get("live"))))
            return run(audio, *args, **options)

        async def queued(audio, *args, **options):
            sent[id(audio)] = time.perf_counter()
            return await process(audio, *args, **options)
        engine.process, worker.process = started, queued

    def timed(self, stage, function):
        def run(*args, **options):
            start = time.perf_counter()
            try:
                return function(*args, **options)
            finally:
                lang = args[1] if stage == "recognize" else args[2] if stage == "translate" else args[1]
                self.events.append((stage, start, time.perf_counter(), lang, False))
        return run


def frame_ms():
    """The browser sends a packet when its capture frame is full."""
    source = (Path(engine.call.__file__).parents[1] / "web/capture.js").read_text()
    return int(re.search(r"this\.frame = new Int16Array\((\d+)\)", source)[1]) // 16


async def speak(speaker, pcm, started, packet):
    step = packet * 32
    for i in range(len(pcm) // step):
        await asyncio.sleep(max(0, started + (i + 1) * packet / 1000 - time.perf_counter()))
        await speaker.send(b"a" + pcm[i * step:(i + 1) * step])


async def hear(listener, heard, quiet, clock):
    """Collect pieces until the feed is over and nothing more arrives."""
    text = ""
    while True:
        try:
            packet = await asyncio.wait_for(listener.ws.receive_bytes(), 0.2)
        except TimeoutError:
            if quiet.is_set():
                return
            continue
        data = listener.key.decrypt(packet[:12], packet[12:], b"out" + listener.challenge)
        if data[:1] == b"j":
            text = json.loads(data[1:]).get("text", text)
        elif data[:1] == b"s":
            voice = np.frombuffer(data[1:], "<i2").astype(int)
            loud = np.flatnonzero(abs(voice) > 300)
            lead, last = (loud[0], loud[-1]) if len(loud) else (0, len(voice))
            heard.append((time.perf_counter() - clock, text, len(voice) / 22050,
                          lead / 22050, (len(voice) - last) / 22050))


async def turn(room, me, guest, parts, packet):
    """Speak each (lang, voice, delay) part and time the translations."""
    clock = time.perf_counter()
    noise = np.random.default_rng(0).normal(0, 15, 48000).astype("<i2").tobytes()
    feeds, heard, quiet = [], [], asyncio.Event()
    for lang, voice, delay in parts:
        speaker, listener = (me, guest) if lang == "en" else (guest, me)
        feeds.append(speak(speaker, voice.tobytes() + noise, clock + delay, packet))
        heard.append([])
    ears = [asyncio.create_task(hear(guest if lang == "en" else me, pieces, quiet, clock))
            for (lang, _, _), pieces in zip(parts, heard)]
    await asyncio.gather(*feeds)
    # The feed includes 3 s of room noise, so work is normally over by now.
    deadline = time.perf_counter() + 20
    while (time.perf_counter() < deadline and
           any(p.turn.said or p.waiting or p.vad.active for p in room.peers.values())):
        await asyncio.sleep(0.05)
    quiet.set()
    await asyncio.gather(*ears)
    results = []
    for (lang, voice, delay), pieces in zip(parts, heard):
        length = len(voice) / 16000
        free, sounds = 0, []
        for at, _, seconds, lead, trail in pieces:
            start = max(at, free)
            sounds.append((start + lead - delay, start + seconds - trail - delay))
            free = start + seconds
        results.append(dict(
            lang=lang, length=length, start=clock + delay, end=clock + delay + length,
            first=pieces[0][0] - delay if pieces else None,
            lag=pieces[-1][0] - delay - length if pieces else None,
            heard=sounds[0][0] if sounds else None,
            done=sounds[-1][1] - length if sounds else None,
            pieces=[(round(at - delay, 3), text, round(seconds, 2), round(lead, 3), round(trail, 3))
                    for at, text, seconds, lead, trail in pieces]))
    return results


def memory():
    import mlx.core as mx
    footprint = os.popen(f"footprint -p {os.getpid()} 2>/dev/null").read()
    found = re.search(r"Footprint: (\d+(?:\.\d+)?) (\w+)", footprint)
    scale = {"KB": 1 / 1024, "MB": 1, "GB": 1024}
    swap = os.popen("sysctl -n vm.swapusage").read()
    return dict(footprint_mb=float(found[1]) * scale[found[2]] if found else None,
                mlx_active_mb=mx.get_active_memory() / 2**20, mlx_peak_mb=mx.get_peak_memory() / 2**20,
                swap_mb=float(re.search(r"used = ([\d.]+)M", swap)[1]))


async def run(args):
    test = TestRoom()
    await test.asyncSetUp()
    worker = Worker()
    loaded = time.perf_counter()
    await worker.start()
    loaded = time.perf_counter() - loaded
    audio = make(Path(args.audio), worker.engine, args.real)
    trace = Trace(worker)
    packet = args.packet or frame_ms()
    current = []

    async def room_for(language):
        """A call is set up for Malayalam or Hindi."""
        if not current or current[0].language != language:
            while test.sockets:
                await test.sockets.pop().close()
            if current or test.c.room.language != language:
                await test.c.start("phones", language)
            test.c.room.worker = worker
            current[:] = test.c.room, *await test.pair()
        return current
    names = [n for n in audio if re.search(args.only, n)] + (["both"] if re.search(args.only, "both") else [])
    output = dict(packet_ms=packet, load_seconds=loaded, memory=[memory()], turns=[])
    # Sampling slows the run a little, so profile and time in separate runs.
    sampler = args.flame and Sampler()
    if sampler:
        sampler.start()
    started = time.perf_counter()
    for repeat in range(args.repeat):
        for name in names:
            room, me, guest = await room_for("hi" if name != "both" and audio[name][0] == "hi" else "ml")
            # Every turn starts alike: no memory of earlier ones.
            room.history.clear()
            # Nor any translation or speech remembered from the last repeat.
            engine_ = worker.engine
            if hasattr(engine_, "latest"):  # Older checkouts cache across turns
                engine_.latest = {} if isinstance(engine_.latest, dict) else (None, "")
            getattr(engine_, "voiced", {}).clear()
            if name == "both":
                parts = [(*audio[BOTH[0]], 0), (*audio[BOTH[1]], 1.0)]
            else:
                parts = [(*audio[name], 0)]
            trace.events.clear()
            cpu = time.process_time()
            results = await turn(room, me, guest, parts, packet)
            cpu = time.process_time() - cpu
            wall = max(r["end"] + (r["lag"] or 0) for r in results) - results[0]["start"]
            events = [(stage, round(a - results[0]["start"], 4), round(b - results[0]["start"], 4), lang, live)
                      for stage, a, b, lang, live in trace.events]
            for i, result in enumerate(results):
                label = name if len(results) == 1 else f"both-{result['lang']}"
                del result["start"], result["end"]
                output["turns"].append(dict(name=label, repeat=repeat, cpu_seconds=cpu, wall=wall,
                                            events=events if not i else [], **result))
                print(f"{repeat} {label:10} {result['length']:.1f}s first {result['first'] or 0:.2f}"
                      f" heard {result['heard'] or 0:.2f} lag {1000 * (result['lag'] or 0):.0f} ms | "
                      + " / ".join(text for _, text, *_ in result["pieces"]), flush=True)
        output["memory"].append(memory())
        print("memory", output["memory"][-1], flush=True)
        Path(args.out).write_text(json.dumps(output, ensure_ascii=False))
    if sampler:
        sampler.save(args.flame, f"{args.repeat} x {len(names)} turns, {args.only or 'all cases'}")
    output["total_seconds"] = time.perf_counter() - started
    Path(args.out).write_text(json.dumps(output, ensure_ascii=False))
    worker.pool.shutdown()
    await test.asyncTearDown()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--audio", default=".runtime/bench-audio")
    parser.add_argument("--real", help="Folder of real recordings to add")
    parser.add_argument("--out", default=".runtime/bench.json")
    parser.add_argument("--repeat", type=int, default=5)
    parser.add_argument("--packet", type=int, help="Milliseconds per packet, default as web/capture.js")
    parser.add_argument("--flame", help="Also write a flame graph to this SVG")
    parser.add_argument("--only", default="", help="Regular expression over case names")
    asyncio.run(run(parser.parse_args()))
