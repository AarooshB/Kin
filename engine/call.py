"""Two-person room with optional live family audio for the English listener."""
import asyncio
import base64
from collections import deque
from concurrent.futures import ThreadPoolExecutor
import json
import logging
import re
import secrets
import threading
import time

from aiohttp import web, WSMsgType
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
import numpy as np
import webrtcvad

from .codec import Encoder, decode
from .conversation import Turn
from .speech import Interpreter

log = logging.getLogger("kin")
FRAME = 640  # signed 16-bit mono, 16 kHz, 20 ms


class Phrases:
    """Split a caller's speech into turns.

    A pause only ends the turn after `patience` frames, so a breath does not cut
    someone off. `guess` holds the turn as soon as a pause begins, which lets the
    translation start early. It returns to None if they carry on talking."""
    HINT = 8        # 160 ms
    LONG = 400      # After 8 seconds take the next brief pause.
    LIMIT = 600     # 12 seconds, one recognizer window

    def __init__(self, patience=28):
        self.vad = webrtcvad.Vad(2)
        self.patience = patience
        self.lead = deque(maxlen=10)
        self.restart([])

    def restart(self, frames):
        self.active = [block for block, _ in frames]
        self.flags = [speech for _, speech in frames]
        self.guess = None
        self.quiet = self.run = self.longest = 0
        for speech in self.flags:
            self.count(speech)

    def count(self, speech):
        self.run = self.run + 1 if speech else 0
        self.longest = max(self.longest, self.run)
        self.quiet = 0 if speech else self.quiet + 1

    @property
    def spoken(self):
        return self.longest >= 5 and sum(self.flags) >= 8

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
                self.flags = [False] * len(self.lead)
                self.lead.clear()
            self.active.append(block)
            self.flags.append(speech)
            self.count(speech)
            if speech:
                self.guess = None
            elif self.quiet == self.HINT and self.spoken:
                self.guess = b"".join(self.active)
            if self.quiet >= (self.patience if len(self.active) < self.LONG else 14):
                if self.spoken:
                    yield self.guess
                self.restart([])
            elif len(self.active) >= self.LIMIT:
                # Cut between words, at the quietest moment of the last 2 seconds.
                power = [float(np.mean(np.frombuffer(b, "<i2").astype("f") ** 2)) for b in self.active[-100:]]
                cut = self.LIMIT - 100 + int(np.argmin(np.convolve(power, np.ones(5), "valid"))) + 2
                if self.spoken:
                    yield b"".join(self.active[:cut])
                self.restart(list(zip(self.active, self.flags))[cut:])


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


class Guess:
    """A translation started during a pause, before the turn has ended."""
    def __init__(self, worker, audio, src, dst, voice, history):
        self.audio, self.voice = audio, voice
        self.stopped = threading.Event()
        self.task = asyncio.create_task(worker.process(
            audio, src, dst, voice, history, self.stopped.is_set))
        self.task.add_done_callback(lambda task: task.cancelled() or task.exception())

    def drop(self):
        self.stopped.set()


class Peer:
    def __init__(self, ws, key):
        self.ws = ws
        self.cipher = AESGCM(key)
        self.challenge = secrets.token_bytes(24)
        self.device = None          # Set by browsers that ping and compress audio
        self.seen = time.monotonic()
        self.vad = Phrases()
        self.guess = None
        self.waiting = deque()
        self.queued = self.talking = False
        self.generation = 0
        self.muted = False
        self.original = False
        self.last_video = self.shown_video = 0
        self.pace = 0
        self.input_state = "checking"
        self.output_state = "idle"
        self.speech_seen = False
        self.outbox = deque()
        self.video = None
        self.wake = asyncio.Event()
        self.encoder = Encoder()
        self.writer = asyncio.create_task(self.write())

    def unpack(self, data):
        if len(data) < 29:
            raise ValueError("Short packet")
        return self.cipher.decrypt(data[:12], data[12:], b"in" + self.challenge)

    async def write(self):
        """Send at this caller's own pace. A stalled phone never holds up the
        other caller. Old video is replaced instead of queued."""
        try:
            while True:
                await self.wake.wait()
                self.wake.clear()
                while self.outbox or self.video:
                    if self.outbox:
                        data = self.outbox.popleft()
                    else:
                        data, self.video = self.video, None
                    iv = secrets.token_bytes(12)
                    async with asyncio.timeout(10):
                        await self.ws.send_bytes(iv + self.cipher.encrypt(iv, data, b"out" + self.challenge))
        except (ConnectionError, TimeoutError, RuntimeError):
            self.abandon()

    def abandon(self):
        """Close a connection that may no longer answer a closing handshake."""
        request = self.ws._req
        if request and request.transport:
            request.transport.abort()

    async def send(self, data):
        if self.ws.closed or self.writer.done():
            return
        if data[:1] == b"v":
            self.video = data
        else:
            if data[:1] in b"rR":
                live = [i for i, queued in enumerate(self.outbox) if queued[:1] in b"rR"]
                if len(live) >= 20:     # 1.2 seconds behind
                    del self.outbox[live[0]]
            self.outbox.append(data)
        self.wake.set()

    async def event(self, name, **values):
        await self.send(b"j" + json.dumps({"type": name, **values}).encode())

    async def sound(self, kind, pcm):
        if self.device:
            encoder = self.encoder if kind == b"r" else Encoder()
            await self.send(kind.upper() + encoder.encode(pcm))
        else:
            await self.send(kind + pcm)

    def drop_speech(self):
        self.vad = Phrases(self.vad.patience)
        self.waiting.clear()
        self.generation += 1
        self.talking = False
        if self.guess:
            self.guess.drop()
            self.guess = None


class Room:
    MEMORY = 180        # Seconds that a turn helps to interpret the next ones
    REJOIN = 30         # Seconds to hold translations for a dropped caller

    def __init__(self, worker, language):
        if language not in ("ml", "hi"):
            raise ValueError("Unknown language")
        self.worker = worker
        self.language = language
        self.origin = None
        self.keys = {role: AESGCM.generate_key(bit_length=256) for role in ("me", "family")}
        self.peers = {}
        self.jobs = set()
        self.history = deque(maxlen=8)
        self.dropped = {}
        self.missed = {"me": deque(maxlen=4), "family": deque(maxlen=4)}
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
        for missed in self.missed.values():
            missed.clear()
        for job in list(self.jobs):
            job.cancel()
        for peer in list(self.peers.values()):
            peer.drop_speech()
        await asyncio.gather(*(peer.ws.close(code=4000, message=b"Room closed")
                               for peer in list(self.peers.values())))

    def expire_turns(self):
        now = time.monotonic()
        while self.history and self.history[0].expires <= now:
            self.history.popleft()

    def rejoining(self, role):
        """The caller lost their connection moments ago and may be back."""
        return time.monotonic() - self.dropped.get(role, -self.REJOIN) < self.REJOIN

    def languages(self, role):
        return ("en", self.language) if role == "me" else (self.language, "en")

    def guess(self, role, peer, other):
        """Keep one early translation in step with the current pause."""
        audio = peer.vad.guess
        if peer.guess and peer.guess.audio is not audio and peer.guess.audio not in peer.waiting:
            peer.guess.drop()
            peer.guess = None
        if audio and not peer.guess and not peer.waiting and other:
            self.expire_turns()
            peer.guess = Guess(self.worker, audio, *self.languages(role), not other.original, tuple(self.history))

    async def heard(self, role, peer, other, phrase):
        peer.speech_seen = True
        peer.waiting.append(phrase)
        while len(peer.waiting) > 1 and sum(map(len, peer.waiting)) > 50 * 24 * FRAME:
            peer.waiting.popleft()
            await peer.event("busy")
        await peer.event("working")
        if not peer.queued:
            peer.queued = True
            job = asyncio.create_task(self.deliver(role, peer, peer.generation, bool(other and other.original)))
            self.jobs.add(job)
            job.add_done_callback(self.jobs.discard)

    async def deliver(self, role, peer, generation, original):
        # Take the snapshot after the previous translation has been delivered.
        # The ML worker is single-threaded already.
        async with self.delivery:
            peer.queued = False
            # Join what piled up while the translator was occupied. A longer
            # stretch is quicker to handle than its parts and reads better.
            turn = []
            while peer.waiting and sum(map(len, turn)) + len(peer.waiting[0]) <= Phrases.LIMIT * FRAME:
                turn.append(peer.waiting.popleft())
            if turn:
                await self.deliver_next(role, peer, generation, original, turn)
            if peer.waiting and not peer.queued:
                peer.queued = True
                job = asyncio.create_task(self.deliver(role, peer, peer.generation, original))
                self.jobs.add(job)
                job.add_done_callback(self.jobs.discard)

    async def deliver_next(self, role, peer, generation, original, turn):
        listener = "family" if role == "me" else "me"
        src, dst = self.languages(role)

        def current():
            other = self.peers.get(listener)
            return (not self.closed and peer.generation == generation
                    and (other.original == original if other else self.rejoining(listener)))
        guess, peer.guess = peer.guess, None
        try:
            if not current():
                return
            self.expire_turns()
            history = tuple(self.history)
            if guess and len(turn) == 1 and guess.audio is turn[0] and guess.voice != original:
                result = await guess.task
                guess = None
            else:
                result = await self.worker.process(b"".join(turn), src, dst, not original, history)
            if not current():
                return
            if not result.translated or (not original and not result.audio):
                await peer.event("unclear")
                return
            english, family = ((result.heard, result.translated) if src == "en"
                               else (result.translated, result.heard))
            self.history.append(Turn(src, english, family, time.monotonic() + self.MEMORY))
            asyncio.get_running_loop().call_later(self.MEMORY + 0.01, self.expire_turns)
            other = self.peers.get(listener)
            if other:
                await self.play(other, src, dst, original, result)
                await peer.event("sent")
            else:
                self.missed[listener].append((time.monotonic() + self.REJOIN, src, dst, original, result))
        except (ConnectionError, asyncio.CancelledError):
            return
        except Exception:
            log.exception("Speech error")
            await peer.event("error")
        finally:
            if guess:
                guess.drop()

    @staticmethod
    async def play(other, src, dst, original, result):
        # The speaker gets only delivery status. Keep the words and voice
        # on the listener's connection, with an explicit direction.
        if original:
            await other.event("subtitle", source=src, language=dst, text=result.translated)
        else:
            other.output_state = "sent"
            await other.event("translation", source=src, language=dst, text=result.translated)
            await other.sound(b"s", result.audio)

    async def connected(self, role, peer):
        other_role = "family" if role == "me" else "me"
        src, _ = self.languages(role)
        # Older callers pause for longer between words.
        peer.vad = Phrases(28 if role == "me" else 35)
        invite = self.link("family") if role == "me" else None
        await peer.event("joined", language=src, invite=invite)
        other = self.peers.get(other_role)
        if other:
            await peer.event("ready", muted=other.muted)
            await other.event("ready", muted=peer.muted)
            if other.original:
                await peer.event("listening", original=True)
        while self.missed[role]:
            expires, *reply = self.missed[role].popleft()
            if expires > time.monotonic():
                await self.play(peer, *reply)
                if other:
                    await other.event("sent")
        while True:
            # Browsers ping every 2 seconds. Silence means the network has gone.
            msg = await peer.ws.receive(timeout=12 if peer.device else None)
            if msg.type != WSMsgType.BINARY:
                break
            peer.seen = time.monotonic()
            packet = peer.unpack(msg.data)
            kind = packet[:1]
            other = self.peers.get(other_role)
            if kind == b"p" and len(packet) <= 16:
                await peer.send(packet)
                continue
            if packet in (b"q0", b"q1", b"q2"):
                # A weak connection gets fewer pictures so that speech arrives.
                peer.pace = (0, 0.3, 1.5)[int(packet[1:])]
                continue
            if role == "me" and packet in (b"original", b"translated"):
                original = packet == b"original"
                if original != peer.original:
                    peer.original = original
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
                peer.muted = packet == b"m"
                peer.drop_speech()
                if other:
                    await other.event("mute", muted=peer.muted)
            if not other and not self.rejoining(other_role):
                continue
            if packet == b"c" and other:
                other.video = None
                await other.event("cameraOff")
            elif kind == b"v" and packet[1:3] == b"\xff\xd8" and other:
                now = time.monotonic()
                if now - peer.last_video >= 0.06:
                    peer.last_video = now
                    if now - other.shown_video >= other.pace:
                        other.shown_video = now
                        await other.send(packet)
            elif kind in (b"a", b"A") and not peer.muted:
                # Validate the PCM packet before forwarding. Only the English
                # listener can request this stream, never the reverse.
                pcm = decode(packet[1:]) if kind == b"A" else packet[1:]
                phrases = list(peer.vad.feed(pcm))
                if role == "family" and other and other.original:
                    await other.sound(b"r", pcm)
                for phrase in phrases:
                    await self.heard(role, peer, other, phrase)
                self.guess(role, peer, other)
                talking = peer.vad.spoken and peer.vad.guess is None
                if talking and not peer.talking and other and other.device:
                    await other.event("speaking")
                peer.talking = talking

    async def leave(self, role, peer):
        if self.peers.get(role) is not peer:
            return
        del self.peers[role]
        peer.drop_speech()
        self.last_active = time.monotonic()
        # A normal goodbye closes the socket. Otherwise hold their replies briefly.
        if peer.ws.close_code in (1000, 1001, 1005):
            self.dropped.pop(role, None)
        else:
            self.dropped[role] = time.monotonic()
        for other in list(self.peers.values()):
            await other.event("left")

    async def socket(self, request, origin=None):
        role = request.match_info["role"]
        origin = origin or self.origin
        if self.closed or not origin or role not in self.keys or request.headers.get("Origin") != origin:
            raise web.HTTPForbidden()
        ws = web.WebSocketResponse(heartbeat=15, timeout=2, max_msg_size=65536, compress=False)
        await ws.prepare(request)
        peer = Peer(ws, self.keys[role])
        joined = False
        try:
            await ws.send_bytes(peer.challenge)
            proof = peer.unpack(await ws.receive_bytes(timeout=8))
            match = re.fullmatch(rb"join(?::([0-9a-f]{16}))?", proof)
            if not match or self.closed:
                raise ValueError("Invalid invite")
            peer.device = match[1]
            old = self.peers.get(role)
            if old:
                # The same page is reconnecting, or the earlier device has gone
                # quiet. Its half-open connection must not keep the seat.
                if not old.device or (peer.device != old.device and time.monotonic() - old.seen < 6):
                    await ws.close(code=4001, message=b"Already joined")
                    return ws
                await self.leave(role, old)
                old.abandon()
            self.peers[role] = peer
            joined = True
            await self.connected(role, peer)
        except (InvalidTag, ValueError, TypeError, TimeoutError, ConnectionError):
            await ws.close(code=4002 if joined else 4003, message=b"Connection lost" if joined else b"Link expired")
        finally:
            await self.leave(role, peer)
            peer.writer.cancel()
        return ws
