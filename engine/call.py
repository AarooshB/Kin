"""Two-person room with optional live family audio for the English listener."""
import asyncio
import base64
from collections import deque
from concurrent.futures import ThreadPoolExecutor
import json
import secrets
import time

from aiohttp import web, WSMsgType
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
import numpy as np
import webrtcvad

from .conversation import Turn
from .speech import Interpreter

FRAME = 640  # signed 16-bit mono, 16 kHz, 20 ms


class Phrases:
    def __init__(self):
        self.vad = webrtcvad.Vad(2)
        self.lead = deque(maxlen=10)
        self.active = []
        self.voiced = self.quiet = self.run = self.longest = 0

    def feed(self, data):
        if not data or len(data) % FRAME or len(data) > 10 * FRAME:
            raise ValueError("Invalid PCM frame")
        for start in range(0, len(data), FRAME):
            block = data[start:start + FRAME]
            samples = np.frombuffer(block, dtype="<i2").astype("f")
            speech = self.vad.is_speech(block, 16000) and np.mean(samples ** 2) > 85**2
            if not self.active:
                if not speech:
                    self.lead.append(block)
                    continue
                self.active = list(self.lead)
                self.lead.clear()
            self.active.append(block)
            self.run = self.run + 1 if speech else 0
            self.longest = max(self.longest, self.run)
            self.voiced += int(speech)
            self.quiet = 0 if speech else self.quiet + 1
            # Leave room for a mid-sentence breath, particularly before
            # sentence-final Malayalam and Hindi verbs. Bound long monologues.
            threshold = 16 if len(self.active) >= 240 else 21
            if self.quiet >= threshold or len(self.active) >= 450:
                if self.voiced >= 8 and self.longest >= 5:
                    yield b"".join(self.active)
                self.active = []
                self.voiced = self.quiet = self.run = self.longest = 0


class Worker:
    """MLX runs in a single dedicated thread. The event loop stays responsive."""
    def __init__(self):
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="translator")
        self.engine = None

    def load(self):
        engine = Interpreter()
        engine.warmup()
        self.engine = engine

    async def start(self):
        await asyncio.get_running_loop().run_in_executor(self.pool, self.load)

    async def process(self, *args):
        return await asyncio.get_running_loop().run_in_executor(self.pool, self.engine.process, *args)


def token(key):
    return base64.urlsafe_b64encode(key).decode().rstrip("=")


class Peer:
    def __init__(self, ws, key):
        self.ws = ws
        self.cipher = AESGCM(key)
        self.challenge = secrets.token_bytes(24)
        self.vad = Phrases()
        self.pending = 0
        self.generation = 0
        self.muted = False
        self.original = False
        self.listen_version = 0
        self.last_video = 0
        self.input_state = "checking"
        self.output_state = "idle"
        self.speech_seen = False

    def unpack(self, data):
        if len(data) < 29:
            raise ValueError("Short packet")
        return self.cipher.decrypt(data[:12], data[12:], b"in" + self.challenge)

    async def send(self, data):
        if not self.ws.closed:
            iv = secrets.token_bytes(12)
            await self.ws.send_bytes(iv + self.cipher.encrypt(iv, data, b"out" + self.challenge))

    async def event(self, name, **values):
        await self.send(b"j" + json.dumps({"type": name, **values}).encode())


class Room:
    def __init__(self, worker, language):
        if language not in ("ml", "hi"):
            raise ValueError("Unknown language")
        self.worker = worker
        self.language = language
        self.origin = None
        self.keys = {role: AESGCM.generate_key(bit_length=256) for role in ("me", "family")}
        self.peers = {}
        self.jobs = set()
        self.history = deque(maxlen=2)
        self.delivery = asyncio.Lock()
        self.closed = False
        self.last_active = time.monotonic()

    def link(self, role, origin=None):
        origin = origin or self.origin
        if origin:
            return f"{origin}/call#{role}.{self.language}.{token(self.keys[role])}"

    async def close(self):
        self.history.clear()
        self.closed = True
        for job in list(self.jobs):
            job.cancel()
        for peer in list(self.peers.values()):
            await peer.ws.close(code=4000, message=b"Room closed")

    def expire_turns(self):
        now = time.monotonic()
        while self.history and self.history[0].expires <= now:
            self.history.popleft()

    async def deliver(self, *args):
        # Take the snapshot after the previous translation has been delivered.
        # The ML worker is single-threaded already.
        async with self.delivery:
            await self.deliver_next(*args)

    async def deliver_next(self, src, dst, data, peer, other, generation, listen_version):
        try:
            original = other.original
            if (self.closed or peer.generation != generation or other.listen_version != listen_version
                    or peer.ws.closed or other.ws.closed):
                return
            self.expire_turns()
            listener_generation = other.generation
            result = await self.worker.process(data, src, dst, not original, tuple(self.history))
            if (self.closed or peer.generation != generation or other.listen_version != listen_version
                    or peer.ws.closed or other.ws.closed):
                return
            if not result.translated or (not original and not result.audio):
                await peer.event("unclear")
                return
            # The speaker gets only delivery status. Keep the words and voice
            # on the listener's connection, with an explicit direction.
            if original:
                await other.event("subtitle", source=src, language=dst, text=result.translated)
            else:
                other.output_state = "sent"
                await other.event("translation", source=src, language=dst, text=result.translated)
                await other.send(b"s" + result.audio)
            if (not self.closed and peer.generation == generation and other.listen_version == listen_version
                    and other.generation == listener_generation):
                english, family = ((result.heard, result.translated) if src == "en"
                                   else (result.translated, result.heard))
                self.history.append(Turn(src, english, family, time.monotonic() + 18))
                asyncio.get_running_loop().call_later(18.01, self.expire_turns)
            await peer.event("sent")
        except (ConnectionError, asyncio.CancelledError):
            return
        except Exception as exc:
            print("Speech error", type(exc).__name__, flush=True)
            if not peer.ws.closed:
                await peer.event("error")
        finally:
            peer.pending -= 1

    async def connected(self, role, peer):
        other_role = "family" if role == "me" else "me"
        src, dst = ("en", self.language) if role == "me" else (self.language, "en")
        invite = self.link("family") if role == "me" else None
        await peer.event("joined", language=src, invite=invite)
        other = self.peers.get(other_role)
        if other:
            await peer.event("ready", muted=other.muted)
            await other.event("ready", muted=peer.muted)
            if other.original:
                await peer.event("listening", original=True)
        async for msg in peer.ws:
            if msg.type != WSMsgType.BINARY:
                break
            packet = peer.unpack(msg.data)
            other = self.peers.get(other_role)
            if role == "me" and packet in (b"original", b"translated"):
                original = packet == b"original"
                if original != peer.original:
                    self.history.clear()
                    peer.original = original
                    peer.listen_version += 1
                    peer.output_state = "idle"
                    if other:
                        await other.event("listening", original=original)
                await peer.event("listening", original=original)
                continue
            # Only fixed state values reach the local setup screen. Keep these
            # separate from the speech packets and never relay the mic test.
            if packet in (b"ichecking", b"iquiet", b"imissing", b"imuted", b"iplaying", b"idetected"):
                peer.input_state = packet[1:].decode("ascii")
                if packet in (b"ichecking", b"imissing", b"imuted"):
                    peer.speech_seen = False
                continue
            if packet in (b"orendered", b"oblocked"):
                peer.output_state = packet[1:].decode("ascii")
                continue
            if packet == b"m" or packet == b"u":
                self.history.clear()
                peer.muted = packet == b"m"
                peer.vad = Phrases()
                peer.generation += 1
                if other:
                    await other.event("mute", muted=peer.muted)
            if not other:
                continue
            if packet == b"c":
                await other.event("cameraOff")
            elif packet[:1] == b"v" and packet[1:3] == b"\xff\xd8":
                now = time.monotonic()
                if now - peer.last_video >= 0.06:
                    peer.last_video = now
                    await other.send(packet)
            elif packet[:1] == b"a" and not peer.muted:
                # Validate the PCM packet before forwarding. Only the English
                # listener can request this stream, never the reverse.
                phrases = list(peer.vad.feed(packet[1:]))
                if role == "family" and other.original:
                    await other.send(b"r" + packet[1:])
                for phrase in phrases:
                    peer.speech_seen = True
                    if peer.pending >= 2:
                        await peer.event("busy")
                        continue
                    peer.pending += 1
                    await peer.event("working")
                    job = asyncio.create_task(self.deliver(
                        src, dst, phrase, peer, other, peer.generation, other.listen_version))
                    self.jobs.add(job)
                    job.add_done_callback(self.jobs.discard)

    async def socket(self, request, origin=None):
        role = request.match_info["role"]
        origin = origin or self.origin
        if self.closed or not origin or role not in self.keys or request.headers.get("Origin") != origin:
            raise web.HTTPForbidden()
        ws = web.WebSocketResponse(heartbeat=15, max_msg_size=65536, compress=False)
        await ws.prepare(request)
        peer = Peer(ws, self.keys[role])
        try:
            await ws.send_bytes(peer.challenge)
            proof = await ws.receive_bytes(timeout=8)
            if peer.unpack(proof) != b"join" or self.closed:
                raise ValueError("Invalid invite")
            if role in self.peers:
                await ws.close(code=4001, message=b"Already joined")
                return ws
            self.peers[role] = peer
            await self.connected(role, peer)
        except (InvalidTag, ValueError, TypeError, TimeoutError, ConnectionError):
            await ws.close(code=4003, message=b"Link expired")
        finally:
            if self.peers.get(role) is peer:
                self.history.clear()
                del self.peers[role]
                self.last_active = time.monotonic()
                for other in list(self.peers.values()):
                    other.vad = Phrases()
                    other.generation += 1
                    if not other.ws.closed:
                        await other.event("left")
        return ws
