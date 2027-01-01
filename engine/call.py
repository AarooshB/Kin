"""Two-person room that interprets while people are still talking.

Each caller has one task that follows their speech. Finished thoughts are passed
on mid-turn, the rest as soon as a pause shows that the line is complete."""
import asyncio
import base64
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from functools import partial
import json
import logging
import re
import secrets
import time

from aiohttp import web, WSMsgType
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
import numpy as np
import webrtcvad

from .codec import Encoder, decode
from .conversation import Turn
from .echo import Guard
from .speech import Interpreter

log = logging.getLogger("kin")
FRAME = 640  # signed 16-bit mono, 16 kHz, 20 ms


class Phrases:
    """Split a caller's speech into turns.

    A pause only ends the turn after `patience` frames, so a breath does not cut
    someone off. `guess` holds the turn as soon as a pause begins, which lets the
    translation start early. It returns to None if they carry on talking."""
    HINT = 6        # 120 ms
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
        # Splitting a long turn can leave us partway through another pause.
        # Restore its guess now, since the HINT frame has already passed.
        if self.quiet >= self.HINT and self.spoken:
            self.guess = b"".join(self.active[:len(self.active) - self.quiet + self.HINT])

    def count(self, speech):
        self.run = self.run + 1 if speech else 0
        self.longest = max(self.longest, self.run)
        self.quiet = 0 if speech else self.quiet + 1

    @property
    def spoken(self):
        return self.longest >= 5 and sum(self.flags) >= 8

    @staticmethod
    def check(data):
        if not data or len(data) % FRAME or len(data) > 10 * FRAME:
            raise ValueError("Invalid PCM frame")

    def feed(self, data):
        self.check(data)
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

    async def process(self, *args, **options):
        return await asyncio.get_running_loop().run_in_executor(
            self.pool, partial(self.engine.process, *args, **options))


def token(key):
    return base64.urlsafe_b64encode(key).decode().rstrip("=")


@dataclass
class Speech:
    """What has been understood and passed on of the turn being spoken."""
    number: int = 0
    heard: str = ""
    said: list = field(default_factory=list)
    draft: str = ""
    memo: dict = field(default_factory=dict)   # Last translation of this turn
    reached: int = 0            # Frames covered by the last live attempt
    announced: bool = False
    pause: bytes = None         # The audio up to this pause, once interpreted
    result: object = None
    passed: bool = False        # `result` has been passed on


@dataclass
class Dropout:
    device: bytes
    timer: asyncio.TimerHandle
    listener_stayed: bool
    original: bool


class Peer:
    def __init__(self, ws, key):
        self.ws = ws
        self.cipher = AESGCM(key)
        self.challenge = secrets.token_bytes(24)
        self.device = None          # Set by browsers that ping and compress audio
        self.seen = time.monotonic()
        self.vad = Phrases()
        self.waiting = deque()
        self.turn = Speech()
        self.work = asyncio.Event()
        self.interpreter = None
        self.playing = 0            # When this caller will have heard everything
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

    def began(self):
        """When the speech that is being heard or waits to be handled began."""
        frames = len(self.vad.active) + sum(map(len, self.waiting)) // FRAME
        return time.monotonic() - frames * 0.02

    def drop_speech(self):
        self.vad = Phrases(self.vad.patience)
        self.waiting.clear()
        self.generation += 1
        self.turn = Speech(self.turn.number + 1)


class Room:
    MEMORY = 180        # Seconds that a turn helps to interpret the next ones
    REJOIN = 30         # Seconds to hold translations for a dropped caller
    START = 50          # Frames of speech before the first live attempt, 1 second
    STEP = 16           # New frames before the next one, 320 ms
    SETTLED = 11        # Pause after a complete thought, 220 ms

    def __init__(self, worker, language):
        if language not in ("ml", "hi"):
            raise ValueError("Unknown language")
        self.worker = worker
        self.language = language
        self.origin = None
        self.keys = {role: AESGCM.generate_key(bit_length=256) for role in ("me", "guest")}
        self.peers = {}
        self.history = deque(maxlen=8)
        self.history_timer = None
        self.dropped = {}
        self.missed = {"me": deque(maxlen=12), "guest": deque(maxlen=12)}
        self.closed = False
        self.last_active = time.monotonic()
        self.guard = Guard()

    def link(self, role, origin=None):
        origin = origin or self.origin
        if origin:
            return f"{origin}/call#{role}.{self.language}.{token(self.keys[role])}"

    def reset_conversation(self):
        """Forget both directions when a caller leaves or changes devices."""
        for drop in self.dropped.values():
            drop.timer.cancel()
        self.dropped.clear()
        if self.history_timer:
            self.history_timer.cancel()
            self.history_timer = None
        self.history.clear()
        for missed in self.missed.values():
            missed.clear()
        self.guard = Guard()
        for peer in self.peers.values():
            peer.drop_speech()
            peer.speech_seen = False
            peer.playing = 0
            if peer.output_state != "blocked":
                peer.output_state = "idle"

    async def close(self):
        self.closed = True
        self.reset_conversation()
        await asyncio.gather(*(peer.ws.close(code=4000, message=b"Room closed")
                               for peer in list(self.peers.values())))

    def expire_turns(self):
        now = time.monotonic()
        while self.history and self.history[0].expires <= now:
            self.history.popleft()

    def schedule_expiry(self):
        """Keep one timer for the oldest turn, including while the call is quiet."""
        self.expire_turns()
        self.history_timer = None
        if self.history:
            self.history_timer = asyncio.get_running_loop().call_later(
                self.history[0].expires - time.monotonic() + 0.01, self.schedule_expiry)

    def rejoining(self, role):
        """The caller lost their connection moments ago and may be back."""
        drop = self.dropped.get(role)
        return drop is not None and drop.timer.when() > asyncio.get_running_loop().time()

    def heard_by(self, role):
        """Someone is there to hear a translation, or may be back in a moment."""
        return role in self.peers or self.rejoining(role)

    def subtitles_only(self, role):
        # Keep pending captions during a gap. The live microphone stream
        # still requires a fresh request on the new connection.
        listener = self.peers.get(role) or self.dropped.get(role)
        return bool(listener and listener.original)

    def languages(self, role):
        return ("en", self.language) if role == "me" else (self.language, "en")

    async def interpret(self, role, peer):
        """Follow one caller's speech for as long as they are connected."""
        while not self.closed:
            peer.work.clear()
            generation = peer.generation
            try:
                busy = await self.advance(role, peer)
            except ConnectionError:
                busy = False
            except Exception as exc:
                # Model exceptions may include the line being translated.
                log.error("Speech error (%s)", type(exc).__name__)
                if peer.generation == generation:
                    peer.waiting.clear()
                    peer.turn = Speech(peer.turn.number + 1)
                    await peer.event("error")
                busy = False
            if not busy:
                await peer.work.wait()

    async def advance(self, role, peer):
        """Do the most urgent piece of work. Return False when there is none."""
        turn, pause = peer.turn, peer.vad.guess
        if (peer.waiting or peer.vad.active) and self.guard.unsure(role, peer.began()):
            # This may be the other device's loudspeaker. The next audio tells.
            return False
        if peer.waiting:
            # Join what piled up while the translator was occupied. A longer
            # stretch is quicker to handle than its parts and reads better.
            parts = [peer.waiting.popleft()]
            while turn.pause is not parts[0] and peer.waiting and sum(map(len, parts)) + len(peer.waiting[0]) <= Phrases.LIMIT * FRAME:
                parts.append(peer.waiting.popleft())
            generation = peer.generation
            if turn.pause is not parts[0]:
                await self.understand(role, peer, b"".join(parts), lambda: False)
            if peer.generation != generation:
                return True
            if not turn.passed and turn.result:
                await self.deliver(role, peer, turn)
            self.finish(role, turn)
            if not turn.said:
                await peer.event("unclear")
            peer.turn = Speech(turn.number + 1)
            return True
        if pause is not None:
            if turn.pause is not pause:
                # This is asked from the translator's thread. A turn that is just
                # ending has no guess and is not in `waiting` yet.
                await self.understand(role, peer, pause, lambda: peer.vad.guess is not pause and
                                      bool(peer.vad.active) and
                                      not any(phrase is pause for phrase in peer.waiting))
                # With nobody listening there is nothing to do until audio
                # arrives. Asking again at once would never yield to the server.
                return self.heard_by("guest" if role == "me" else "me")
            if not turn.passed and turn.result and turn.result.complete and peer.vad.quiet >= self.SETTLED:
                await self.deliver(role, peer, turn)
                return True
            return False
        frames = len(peer.vad.active)
        if peer.vad.spoken and frames >= max(self.START, turn.reached + self.STEP):
            turn.reached = frames
            await self.understand(role, peer, b"".join(peer.vad.active),
                                  lambda: peer.vad.guess is not None or bool(peer.waiting), live=True)
            if turn.result and turn.result.translated and peer.turn is turn:
                await self.deliver(role, peer, turn)
            return True
        return False

    async def understand(self, role, peer, audio, outdated, live=False):
        turn, generation = peer.turn, peer.generation
        listener = "guest" if role == "me" else "me"
        other = self.peers.get(listener)
        turn.result, turn.pause, turn.passed = None, None, False
        if not self.heard_by(listener):
            return
        if not live and not turn.announced:
            turn.announced = True
            await peer.event("working")
        self.expire_turns()
        # Speak a little faster while the listener is behind.
        behind = other.playing - time.monotonic() if other else 0
        began = peer.began() if live else time.monotonic() - len(audio) / 32000 - 0.3
        result = await self.worker.process(
            audio, *self.languages(role), not self.subtitles_only(listener), tuple(self.history),
            lambda: self.closed or peer.generation != generation or outdated(),
            clean=lambda heard, sure: self.guard.own_words(role, heard, began, sure),
            said=" ".join(turn.said), draft=turn.draft, live=live, memo=turn.memo,
            pace=1.0 if behind < 1 else 0.88 if behind < 3 else 0.78)
        if peer.generation != generation:
            return
        if not live:
            turn.pause = audio
        turn.result, turn.draft = result, result.draft
        turn.heard = result.heard or turn.heard

    async def deliver(self, role, peer, turn):
        """Pass on what is new. The speaker only learns that it was sent."""
        result, turn.passed = turn.result, True
        listener = "guest" if role == "me" else "me"
        src, dst = self.languages(role)
        other = self.peers.get(listener)
        original = self.subtitles_only(listener)
        if self.closed or not result.translated or (not original and not result.audio):
            return
        turn.said.append(result.translated)
        turn.draft = result.draft if result.draft != result.translated else ""
        text = " ".join(turn.said) if original else result.translated
        reply = src, dst, original, text, result.audio, turn.number
        if other:
            await self.play(listener, other, *reply)
            await peer.event("sent")
        elif self.rejoining(listener):
            self.missed[listener].append((time.monotonic() + self.REJOIN, *reply))

    def finish(self, role, turn):
        """Remember a whole turn. It helps to interpret the next ones."""
        if turn.said and not self.closed:
            src, _ = self.languages(role)
            said = " ".join(turn.said)
            english, guest = (turn.heard, said) if src == "en" else (said, turn.heard)
            self.history.append(Turn(src, english, guest, time.monotonic() + self.MEMORY))
            if not self.history_timer:
                self.schedule_expiry()

    async def play(self, role, other, src, dst, original, text, audio, turn):
        # The speaker gets only delivery status. Keep the words and voice
        # on the listener's connection, with an explicit direction.
        if original:
            await other.event("subtitle", source=src, language=dst, text=text, turn=turn)
        else:
            # The phone can receive packets while its audio is suspended.
            if other.output_state != "blocked":
                other.output_state = "sent"
            start = max(other.playing, time.monotonic())
            other.playing = start + len(audio) / 44100
            self.guard.played(role, start, audio, text)
            await other.event("translation", source=src, language=dst, text=text, turn=turn)
            await other.sound(b"s", audio)

    async def connected(self, role, peer, resumed=False):
        other_role = "guest" if role == "me" else "me"
        src, _ = self.languages(role)
        # Malayalam and Hindi sentences tend to have longer pauses inside them.
        peer.vad = Phrases(28 if role == "me" else 35)
        peer.interpreter = asyncio.create_task(self.interpret(role, peer))
        invite = self.link("guest") if role == "me" else None
        await peer.event("joined", language=src, invite=invite, resumed=resumed)
        other = self.peers.get(other_role)
        if other:
            await peer.event("ready", muted=other.muted)
            await other.event("ready", muted=peer.muted)
            if other.original:
                await peer.event("listening", original=True)
            # Both phones can lose their network. Browsers ignore sound until
            # the ready event, so flush both directions only once both return.
            for who, listener, speaker in ((role, peer, other), (other_role, other, peer)):
                while self.missed[who]:
                    expires, *reply = self.missed[who].popleft()
                    if expires > time.monotonic():
                        await self.play(who, listener, *reply)
                        await speaker.event("sent")
        while True:
            # Browsers ping every 2 seconds. Silence means the network has gone.
            msg = await peer.ws.receive(timeout=12 if peer.device else None)
            if msg.type != WSMsgType.BINARY or self.closed or self.peers.get(role) is not peer:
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
                    if peer.output_state != "blocked":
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
            if packet == b"oidle":
                if peer.output_state == "blocked":
                    peer.output_state = "idle"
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
                Phrases.check(pcm)
                pcm = self.guard.hear(role, pcm)
                leak = self.guard.check(role)
                if leak and leak < peer.began() + 0.2:
                    # What was being heard turned out to be Kin itself.
                    peer.drop_speech()
                phrases = list(peer.vad.feed(pcm))
                if role == "guest" and other and other.original:
                    await other.sound(b"r", pcm)
                if phrases:
                    peer.speech_seen = True
                    peer.waiting.extend(phrases)
                    while len(peer.waiting) > 1 and sum(map(len, peer.waiting)) > 50 * 24 * FRAME:
                        peer.waiting.popleft()
                        await peer.event("busy")
                peer.work.set()

    async def leave(self, role, peer):
        if self.peers.get(role) is not peer:
            return
        del self.peers[role]
        peer.drop_speech()
        self.guard.forget(role)
        self.last_active = time.monotonic()
        if self.closed:
            return
        # Only the same reconnecting page can pick up interrupted replies.
        if peer.device and peer.ws.close_code not in (1000, 1001, 1005):
            for drop in self.dropped.values():
                drop.listener_stayed = False
            timer = asyncio.get_running_loop().call_later(self.REJOIN, self.reset_conversation)
            self.dropped[role] = Dropout(peer.device, timer, bool(self.peers), peer.original)
        else:
            self.reset_conversation()
        for other in self.peers.values():
            other.video = None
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
            resumed = False
            if drop := self.dropped.get(role):
                if drop.device == peer.device and self.rejoining(role):
                    # Release held microphone frames only if the same listener
                    # stayed connected for the entire outage.
                    resumed = drop.listener_stayed
                    drop.timer.cancel()
                    del self.dropped[role]
                else:
                    self.reset_conversation()
            self.peers[role] = peer
            joined = True
            await self.connected(role, peer, resumed)
        except (TimeoutError, ConnectionError):
            # A stalled handshake can be retried with the same link.
            await ws.close(code=4002, message=b"Connection lost")
        except (InvalidTag, ValueError, TypeError):
            await ws.close(code=4002 if joined else 4003, message=b"Connection lost" if joined else b"Link expired")
        finally:
            await self.leave(role, peer)
            peer.writer.cancel()
            if peer.interpreter:
                peer.interpreter.cancel()
        return ws
