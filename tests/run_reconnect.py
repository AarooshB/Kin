"""Drop connections under a real browser call. No speech models are loaded."""
import asyncio
import sys

import numpy as np
from engine.call import Room
from engine.server import Controller, listen
from engine.speech import Translation


class Silent:
    async def process(self, *args):
        return Translation("", "", b"", 0)


async def run():
    controller = Controller(Silent(), local_only=True)
    runner, controller.admin = await listen(controller.app(True))
    await controller.start("phones", "ml")
    room = controller.room
    tone = (6000 * np.sin(np.arange(22050) * 0.1)).astype("<i2").tobytes()
    proc = await asyncio.create_subprocess_exec(
        "node", "tests/reconnect.cjs", room.link("me"), room.link("family"),
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE)
    try:
        while line := (await proc.stdout.readline()).decode().rstrip():
            if not line.startswith(">"):
                print(line, flush=True)
                continue
            action, _, role = line[1:].partition(" ")
            if action == "drop":
                room.peers[role].abandon()
                await asyncio.sleep(0.05)
            elif action == "reply":
                src, dst = room.languages("family" if role == "me" else "me")
                args = src, dst, False, Translation("heard", "ശരി" if dst == "ml" else "Okay", tone, 0)
                if role in room.peers:
                    await Room.play(room.peers[role], *args)
                else:
                    room.missed[role].append((asyncio.get_running_loop().time() + 30, *args))
            elif action == "end":
                await controller.stop()
            proc.stdin.write(b"ok\n")
        return await proc.wait()
    finally:
        await controller.stop()
        await runner.cleanup()

if __name__ == "__main__":
    sys.exit(asyncio.run(run()))
