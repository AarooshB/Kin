"""Spin up a disposable service so tests never touch the user's open call."""
import asyncio
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory

import numpy as np
from scipy.signal import resample_poly
from engine.server import Controller, Worker, listen

async def check_speech(worker, directory, online):
    # Only synthetic test streams are read here. The runner discards them at exit.
    cases = [("ml", "ml", "നാളെ|വിളി"), ("ml", "en", "fine|well|okay|good")]
    cases += [("overlap","ml","രാവിലെ|ഭക്ഷണ"), ("overlap","en","tomorrow")]
    cases += [("live","ml","സുഖ")]
    if not online:
        cases += [("hi", "hi", "कल"), ("hi", "en", "how are you"), ("live","hi","कैसे")]
    for pair, target, expected in cases:
        path = Path(directory) / f"{pair}-{target}"
        rate_path = Path(directory) / f"ml-{target}.rate" if pair == "overlap" else path.with_suffix(".rate")
        rate = int(rate_path.read_text())
        samples = np.fromfile(path.with_suffix(".pcm"), dtype="<i2").astype(np.float32)
        pcm = resample_poly(samples, 16000, rate).clip(-32768, 32767).astype("<i2").tobytes()
        heard = await asyncio.get_running_loop().run_in_executor(
            worker.pool, worker.engine.recognize, pcm, target)
        print(f"Received {target} speech in {pair} call: {heard}", flush=True)
        if not re.search(expected, heard, re.I):
            raise AssertionError(f"Expected {expected} in {target} audio, got {heard!r}")


async def run():
    worker = Worker()
    await worker.start()
    online = "--tunnel" in sys.argv
    c = Controller(worker, local_only=not online)
    runner, c.admin = await listen(c.app(True))
    try:
        args = ["node", "tests/browser.cjs", c.admin]
        if online:
            args.append("--tunnel")
        with TemporaryDirectory() as directory:
            proc = await asyncio.create_subprocess_exec(
                *args, env={**os.environ, "KIN_TEST_AUDIO": directory})
            result = await proc.wait()
            if result == 0:
                await check_speech(worker, directory, online)
            return result
    finally:
        await c.stop()
        await runner.cleanup()
        worker.pool.shutdown(cancel_futures=True)

if __name__ == "__main__":
    sys.exit(asyncio.run(run()))
