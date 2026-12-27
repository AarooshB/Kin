"""Speak to a real room at normal speed and time each translated piece.

Voices are synthesized. Times count from the first word. The last figure on a
line counts from the end of the speech. Network and playback are not included."""
import asyncio
import json
import time

import numpy as np

from engine.call import FRAME
from engine.server import Worker
from tests.test_call import TestRoom

CASES = [
    ('en',"I will come home in December after my exams."),('en',"Is it still raining over there?"),
    ('en',"I went to the doctor this morning. He said everything is fine. But I have to go back next week."),
    ('en',"My flight got cancelled yesterday so I had to stay at the airport all night and I didn't sleep at all."),
    ('ml','നാളെ രാവിലെ വിളിച്ചാൽ മതി'),('ml','ഓണത്തിന് എല്ലാവരും വരുന്നുണ്ട് നീയും വാ'),
    ('ml','ഞാൻ നാളെ വീട്ടിൽ വരാൻ പറ്റില്ല. ജോലി ഉണ്ട്. ശനിയാഴ്ച വരാം'),('ml','ഇന്നലെ ഭയങ്കര മഴയായിരുന്നു ഇവിടെ. കറന്റ് പോയി. രാത്രി മുഴുവൻ ഉറങ്ങാൻ പറ്റിയില്ല'),
]


async def speak(speaker, pcm, started):
    step = FRAME * 3
    for i in range(len(pcm) // step):
        await asyncio.sleep(max(0, started + (i + 1) * 0.06 - time.perf_counter()))
        await speaker.send(b"a" + pcm[i * step:(i + 1) * step])


async def run():
    test = TestRoom()
    await test.asyncSetUp()
    worker = Worker()
    await worker.start()
    test.c.room.worker = worker
    me, guest = await test.pair()
    lag = {}
    room_noise = np.random.default_rng(0).normal(0, 15, 32000).astype("<i2").tobytes()
    for lang, line in CASES:
        speaker, listener = (me, guest) if lang == "en" else (guest, me)
        voice = np.frombuffer(worker.engine.sample(line, lang), "<i2")
        loud = np.flatnonzero(abs(voice) > 300)
        voice = voice[loud[0]:loud[-1] + 1]
        length, started = len(voice) / 16000, time.perf_counter()
        feed = asyncio.create_task(speak(speaker, voice.tobytes() + room_noise, started))
        pieces, text = [], ""
        while not feed.done() or not pieces:
            try:
                packet = await asyncio.wait_for(listener.ws.receive_bytes(), 0.3)
            except TimeoutError:
                continue
            data = listener.key.decrypt(packet[:12], packet[12:], b"out" + listener.challenge)
            if data[:1] == b"j":
                text = json.loads(data[1:]).get("text", text)
            elif data[:1] == b"s":
                pieces.append((time.perf_counter() - started, text))
        await feed
        after = pieces[-1][0] - length
        lag.setdefault(lang, []).append(after)
        print(f"{lang} {length:.1f}s {line}")
        for at, text in pieces:
            print(f"    {at:.1f}s {text}")
        print(f"    finished {after * 1000:.0f} ms after the speaker", flush=True)
    for lang, values in lag.items():
        print(f"{lang} mean {1000 * np.mean(values):.0f} ms after the speaker")
    worker.pool.shutdown()
    await test.asyncTearDown()


if __name__ == "__main__":
    asyncio.run(run())
