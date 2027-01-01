import asyncio
import json
import secrets
import unittest
from unittest.mock import patch

from aiohttp import ClientSession, WSServerHandshakeError, WSMsgType
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
import numpy as np

from engine.call import FRAME, Phrases, Room, Speech
from engine.server import Controller, listen
from engine.speech import Interpreter, Translation


class TestPhrases(unittest.TestCase):
    def test_silence(self):
        detector = Phrases()
        for _ in range(100):
            self.assertEqual(list(detector.feed(bytes(FRAME * 5))), [])

    def test_malformed(self):
        for size in (0, 23, FRAME*11):
            with self.assertRaises(ValueError):
                list(Phrases().feed(bytes(size)))

    def test_scattered_clicks(self):
        detector = Phrases()
        class Always:
            def is_speech(self, block, rate):
                return True
        detector.vad = Always()
        for i in range(60):
            block = bytes(FRAME) if i % 3 or i >= 39 else b"\x00\x10" * (FRAME//2)
            self.assertEqual(list(detector.feed(block)), [])

    def test_brief_pause_stays_in_sentence(self):
        detector = Phrases()
        class Always:
            def is_speech(self, block, rate):
                return True
        detector.vad = Always()
        word = [b"\x00\x10" * (FRAME//2)] * 30
        phrase = word + [bytes(FRAME)] * 25 + word + [bytes(FRAME)] * 28
        output, guesses = [], []
        for block in phrase:
            output += detector.feed(block)
            guesses.append(detector.guess)
        self.assertEqual(len(output), 1)
        self.assertTrue(output[0].startswith(b"".join(phrase[:85])))
        # Translation can start in the first pause. Speaking again withdraws it.
        self.assertIsNotNone(guesses[40])
        self.assertIsNone(guesses[56])
        self.assertIs(guesses[-2], output[0])

    def test_long_speech_is_cut_at_its_quietest_moment(self):
        detector = Phrases()
        class Always:
            def is_speech(self, block, rate):
                return True
        detector.vad = Always()
        loud, soft = b"\x0a\x20" * (FRAME//2), b"\x0a\x01" * (FRAME//2)
        stream = [loud] * 540 + [soft] * 5 + [loud] * 100 + [bytes(FRAME)] * 30
        output = [phrase for block in stream for phrase in detector.feed(block)]
        self.assertEqual(len(output), 2)
        self.assertIn(len(output[0])//FRAME, range(540, 546))
        self.assertTrue(b"".join(output).startswith(b"".join(stream[:645])))

    def test_long_speech_ends_in_a_pause_at_the_window_limit(self):
        detector = Phrases()
        class Always:
            def is_speech(self, block, rate):
                return True
        detector.vad = Always()
        loud, quiet = b"\x0a\x20" * (FRAME//2), bytes(FRAME)
        # Two brief pauses. The first is where we split a 12-second window.
        # The tail has already passed the second pause's speculation point.
        stream = [loud]*540 + [quiet]*6 + [loud]*46 + [quiet]*38
        output = [phrase for block in stream for phrase in detector.feed(block)]
        self.assertEqual(len(output), 2)
        self.assertEqual(b"".join(output), b"".join(stream[:592 + Phrases.HINT]))


class TestCodec(unittest.TestCase):
    def test_speech_survives_and_packets_stand_alone(self):
        from engine.codec import Encoder, decode
        time = np.arange(960*20)/16000
        voice = (6000*np.sin(time*900) + 3000*np.sin(time*4200)*np.sin(time*9)).astype("<i2")
        encoder, output = Encoder(), []
        for block in voice.reshape(-1, 960):
            packet = encoder.encode(block.tobytes())
            self.assertEqual(len(packet), 484)
            output.append(np.frombuffer(decode(packet), "<i2"))
        error = np.concatenate(output)[960:].astype("f") - voice[960:]
        self.assertLess(np.std(error), np.std(voice) * 0.05)
        self.assertEqual(len(decode(Encoder().encode(bytes(6)))), 6)
        for bad in (b"", bytes(4), bytes([0, 0, 89, 0, 1])):
            with self.assertRaises(ValueError):
                decode(bad)


class TestTurn(unittest.TestCase):
    def test_only_the_current_turn_remembers_a_translation(self):
        # Two speakers can alternate on a single long-lived model worker.
        engine = Interpreter.__new__(Interpreter)
        engine.meaning = True
        engine.recognize = lambda pcm, lang: "A short line."
        def translate(turn):
            return engine.process(b"", "ml", "en", synthesize=False, memo=turn.memo).translated
        with patch.object(engine, "translate", side_effect=["One.", "Two.", "Three."]) as translator:
            first = Speech()
            self.assertEqual(translate(first), "One.")
            self.assertEqual(translate(Speech()), "Two.")
            self.assertEqual(translate(first), "One.")
            self.assertEqual(translate(Speech()), "Three.")
            self.assertEqual(translator.call_count, 3)


class Fixture:
    def __init__(self):
        self.calls = []
        self.synthesis = []
        self.contexts = []
        self.audio = []
        self.cancelled = []
        self.gate = asyncio.Event()
        self.gate.set()

    async def process(self, pcm, src, dst, synthesize=True, context=None, cancelled=None,
                      said="", draft="", live=False, pace=1.0, clean=None, memo=None):
        self.calls.append((src, dst))
        self.contexts.append(context)
        self.synthesis.append(synthesize)
        self.audio.append(pcm)
        self.cancelled.append(cancelled)
        await self.gate.wait()
        if live:
            return Translation("", "", b"", 0.1, False)
        return Translation("source-"+src, "target-"+dst, b"voice-"+dst.encode() if synthesize else b"", 0.1)


class Client:
    def __init__(self, ws, challenge, key):
        self.ws, self.challenge, self.key = ws, challenge, AESGCM(key)

    async def send(self, data):
        iv = secrets.token_bytes(12)
        await self.ws.send_bytes(iv + self.key.encrypt(iv, data, b"in"+self.challenge))

    async def read(self):
        packet = await self.ws.receive_bytes(timeout=2)
        data = self.key.decrypt(packet[:12], packet[12:], b"out"+self.challenge)
        if data.startswith(b"j"):
            return json.loads(data[1:])
        return data

    async def talk(self):
        # Speech-like fixture for WebRTC VAD, then a pause.
        samples = np.random.default_rng(9).integers(-8000,8000, 8000,dtype="<i2")
        data = samples.tobytes() + bytes(FRAME * 45)
        for offset in range(0, len(data), FRAME * 5):
            await self.send(b"a" + data[offset:offset+FRAME*5])


class TestRoom(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.sockets = []
        self.client = ClientSession()
        self.worker = Fixture()
        self.c = Controller(self.worker, local_only=True)
        self.runner, self.c.admin = await listen(self.c.app(True))
        await self.c.start("phones", "ml")

    async def asyncTearDown(self):
        for socket in self.sockets:
            await socket.close()
        await self.client.close()
        await self.c.stop()
        await self.runner.cleanup()

    async def connect(self, role, key=None, origin=None, device=None):
        ws = await self.client.ws_connect(self.c.admin+"/stream/"+role, origin=origin or self.c.admin)
        self.sockets.append(ws)
        client = Client(ws, await ws.receive_bytes(timeout=2), key or self.c.room.keys[role])
        await client.send(b"join:" + device if device else b"join")
        return client

    async def settle(self):
        """Let the interpreters finish whatever they have."""
        await asyncio.sleep(0.15)

    async def pair(self, me_device=None, guest_device=None):
        me = await self.connect("me", device=me_device)
        self.assertEqual((await me.read())['invite'], self.c.room.link('guest'))
        guest = await self.connect("guest", device=guest_device)
        self.assertIsNone((await guest.read())['invite'])
        for p in (me,guest):
            self.assertEqual((await p.read())['type'], 'ready')
        return me, guest

    async def test_short_context(self):
        me, guest = await self.pair()
        room = self.c.room
        with patch.object(self.worker, "process", return_value=Translation(
                "Did you take your medicine?", "മരുന്ന് കഴിച്ചോ?", b"voice", 0.1)):
            await me.talk()
            await me.read()
            await me.read()
            await guest.read()
            await guest.read()
        from dataclasses import replace
        self.assertEqual(room.history[0].english, "Did you take your medicine?")
        for expired in (False, True):
            if expired:
                room.history = type(room.history)((replace(t, expires=0) for t in room.history), maxlen=2)
            await guest.talk()
            await guest.read()
            await guest.read()
            await me.read()
            await me.read()
            self.assertEqual(len(room.history), 1 if expired else 2)
        self.assertEqual(self.worker.contexts[0][0].guest, "മരുന്ന് കഴിച്ചോ?")
        self.assertEqual(self.worker.contexts[1], ())
        # Muting for a moment does not lose the thread of the conversation.
        await guest.send(b"m")
        await me.read()
        self.assertTrue(room.history)
        await self.c.stop()
        self.assertFalse(room.history)

    async def test_both_languages_no_self_audio(self):
        for lang in ("ml", "hi"):
            await self.c.start("phones", lang)
            me, guest = await self.pair()
            for src, dst, speaker, listener in (("en",lang,me,guest),(lang,"en",guest,me)):
                await speaker.talk()
                self.assertEqual((await speaker.read())["type"],"working")
                self.assertEqual(await speaker.read(), {"type": "sent"})
                self.assertEqual(await listener.read(), {"type":"translation", "source":src, "language":dst, "text":"target-"+dst, "turn":0})
                self.assertEqual(await listener.read(), b"svoice-"+dst.encode())
                self.assertEqual(self.worker.calls[-1], (src,dst))
            await me.ws.close()
            self.assertEqual((await guest.read())["type"],"left")
            await guest.ws.close()

    async def test_live_voice_subtitles_and_normal_return_audio(self):
        me, guest = await self.pair()
        await me.send(b"original")
        for listener in (me, guest):
            self.assertEqual(await listener.read(), {"type":"listening", "original":True})
        # The guest caller cannot request the English mic in return.
        await guest.send(b"original")
        self.worker.gate.clear()
        await guest.talk()
        self.assertEqual((await guest.read())["type"], "working")
        payloads = [await me.read() for _ in range(14)]
        self.assertTrue(all(packet[:1] == b"r" for packet in payloads))
        expected = np.random.default_rng(9).integers(-8000,8000,8000,dtype="<i2").tobytes()
        self.assertEqual(b"".join(p[1:] for p in payloads),expected + bytes(FRAME * 45))
        self.worker.gate.set()
        self.assertEqual(await me.read(), {"type":"subtitle","source":"ml","language":"en","text":"target-en", "turn":0})
        self.assertEqual((await guest.read())["type"], "sent")
        await me.talk()
        self.assertEqual((await me.read())["type"], "working")
        self.assertEqual((await me.read())["type"], "sent")
        self.assertEqual((await guest.read())["type"], "translation")
        self.assertEqual(await guest.read(),b"svoice-ml")
        self.assertEqual(self.worker.synthesis, [False, True])

    async def test_live_mute_and_switch_during_translation(self):
        me, guest = await self.pair()
        await me.send(b"original")
        for p in (me, guest):
            await p.read()
        await guest.send(b"m")
        self.assertTrue((await me.read())["muted"])
        await guest.talk()
        await guest.send(b"u")
        self.assertFalse((await me.read())["muted"])
        self.assertFalse(self.worker.calls)
        self.worker.gate.clear()
        await guest.talk()
        self.assertEqual((await guest.read())["type"], "working")
        await me.send(b"translated")
        self.assertFalse((await guest.read())["original"])
        for _ in range(14):
            self.assertEqual((await me.read())[:1], b"r")
        self.assertFalse((await me.read())["original"])
        self.worker.gate.set()
        await self.settle()
        await guest.talk()
        self.assertEqual((await me.read())["type"], "translation")
        self.assertEqual(await me.read(),b"svoice-en")

    async def test_live_choice_before_guest_joins_and_after_reconnect(self):
        me = await self.connect("me")
        await me.read()
        await me.send(b"original")
        self.assertTrue((await me.read())["original"])
        guest = await self.connect("guest")
        await guest.read()
        self.assertEqual((await guest.read())["type"],"ready")
        self.assertTrue((await guest.read())["original"])
        await me.ws.close()
        self.assertEqual((await guest.read())["type"],"left")
        again = await self.connect("me")
        await again.read()
        await again.read()
        await guest.talk()
        self.assertEqual((await again.read())["type"], "translation")
        self.assertEqual(await again.read(),b"svoice-en")

    async def test_device_sound_status(self):
        me, guest = await self.pair()
        await me.send(b"idetected")
        await me.send(b"orendered")
        await guest.send(b"iquiet")
        await guest.send(b"oblocked")
        await guest.send(b"iunknown")
        # Synchronize using independent camera-off events, without any speech.
        await me.send(b"c")
        await guest.send(b"c")
        for p in (me, guest):
            self.assertEqual(await p.read(), {"type": "cameraOff"})
        async with self.client.post(self.c.admin+"/control",json={"action":"state"},
                                    headers={"Origin":self.c.admin, "X-Call":"local"}) as response:
            state = await response.json()
        self.assertEqual(state["sound"], {
            "me":{"input":"detected","output":"rendered","speech":False},
            "guest":{"input":"quiet","output":"blocked","speech":False},
        })
        self.assertFalse(self.worker.calls)

    async def test_output_block_persists_until_sound_recovers(self):
        me, guest = await self.pair()
        listener = self.c.room.peers["guest"]
        async def report(*packets):
            for packet in packets:
                await guest.send(packet)
            await guest.send(b"p1")
            self.assertEqual(await guest.read(), b"p1")
            return listener.output_state

        self.assertEqual(await report(b"oblocked"), "blocked")
        await me.talk()
        self.assertEqual((await guest.read())["type"], "translation")
        await guest.read()
        self.assertEqual(listener.output_state, "blocked")
        self.assertEqual(await report(b"oidle"), "idle")
        self.assertEqual(await report(b"oblocked", b"orendered", b"oidle"), "rendered")

    async def test_engine_errors_do_not_log_speech_or_break_the_next_turn(self):
        me, guest = await self.pair()
        with self.assertLogs("kin", level="ERROR") as logs, \
                patch.object(self.worker, "process", side_effect=ValueError("private transcript")):
            await me.talk()
            self.assertEqual((await me.read())["type"], "working")
            self.assertEqual(await me.read(), {"type": "error"})
        self.assertIn("ValueError", logs.output[0])
        self.assertNotIn("private transcript", "".join(logs.output))
        await me.talk()
        self.assertEqual((await guest.read())["type"], "translation")
        self.assertEqual(await guest.read(), b"svoice-ml")

    async def test_no_recognition_until_both_present(self):
        me = await self.connect('me')
        await me.read()
        await me.talk()
        await me.send(b"m")
        guest = await self.connect("guest")
        await guest.read()
        self.assertTrue((await guest.read())["muted"])
        await me.talk()
        await me.send(b"u")
        self.assertFalse((await guest.read())["muted"])
        self.assertFalse(self.worker.calls)

    async def test_mute_cancels_in_flight_speech(self):
        me, guest = await self.pair()
        self.worker.gate.clear()
        await me.talk()
        self.assertEqual((await me.read())["type"],"working")
        await me.send(b"m")
        self.assertEqual((await guest.read())["type"],"mute")
        self.worker.gate.set()
        await self.settle()
        await me.send(b"c")
        self.assertEqual((await guest.read())["type"],"cameraOff")

    async def test_an_intentional_hangup_cancels_work_for_the_old_listener(self):
        me, guest = await self.pair(guest_device=b"b" * 16)
        self.worker.gate.clear()
        await me.talk()
        self.assertEqual((await me.read())["type"], "working")
        await guest.ws.close()
        self.assertEqual((await me.read())["type"], "left")
        again = await self.connect("guest", device=b"b" * 16)
        self.assertFalse((await again.read())["resumed"])
        self.assertEqual((await again.read())["type"], "ready")
        self.assertTrue(self.worker.cancelled[-1]())
        self.worker.gate.set()
        await self.settle()
        await me.send(b"c")
        self.assertEqual((await again.read())["type"], "cameraOff")
        self.assertFalse(self.c.room.history)

    async def test_invalid_or_previous_link(self):
        old = self.c.room.keys["guest"]
        await self.c.start("phones", "hi")
        bad = await self.connect("guest",old)
        self.assertEqual((await bad.ws.receive(timeout=2)).type, WSMsgType.CLOSE)
        self.assertEqual(bad.ws.close_code,4003)
        self.assertFalse(self.c.room.peers)

    async def test_handshake_timeout_is_retryable(self):
        with patch("engine.call.web.WebSocketResponse.receive_bytes", side_effect=TimeoutError):
            async with self.client.ws_connect(self.c.admin + "/stream/me", origin=self.c.admin) as ws:
                await ws.receive_bytes(timeout=2)
                self.assertEqual((await ws.receive(timeout=2)).type, WSMsgType.CLOSE)
                self.assertEqual(ws.close_code, 4002)
        self.assertFalse(self.c.room.peers)
        await self.pair()

    async def test_control_and_socket_origins(self):
        r = await self.client.post(self.c.admin+"/control", json={"action":"stop"})
        self.assertEqual(r.status,403)
        with self.assertRaises(WSServerHandshakeError):
            await self.connect("me", origin="https://example.invalid")
        self.assertFalse(self.c.room.closed)

    async def test_duplicate_and_rejoin(self):
        me, guest = await self.pair()
        duplicate = await self.connect("guest")
        await duplicate.ws.receive(timeout=2)
        self.assertEqual(duplicate.ws.close_code,4001)
        await guest.ws.close()
        self.assertEqual((await me.read())["type"],"left")
        again = await self.connect("guest")
        self.assertEqual((await again.read())["type"],"joined")
        self.assertEqual((await me.read())["type"],"ready")

    async def say(self, speaker, listener, data):
        for offset in range(0, len(data), FRAME):
            await speaker.send(b"a" + data[offset:offset + FRAME])
        await speaker.send(b"c")
        self.assertEqual((await listener.read())["type"], "cameraOff")

    async def test_translation_starts_during_the_pause(self):
        me, guest = await self.pair()
        sound = np.random.default_rng(9).integers(-8000, 8000, 8000, dtype="<i2").tobytes()
        await self.say(me, guest, sound + bytes(FRAME * 8))
        await self.settle()
        self.assertEqual(len(self.worker.calls), 1)
        self.assertFalse(self.worker.cancelled[0]())
        await self.say(me, guest, sound)            # A breath, not the end.
        self.assertTrue(self.worker.cancelled[0]())
        await self.say(me, guest, bytes(FRAME * 8))
        await self.settle()
        calls = len(self.worker.calls)
        for _ in range(3):
            await me.send(b"a" + bytes(FRAME))
        self.assertEqual((await guest.read())["type"], "translation")
        self.assertEqual(len(self.worker.calls), calls, "the early translation was repeated")
        self.assertTrue(self.worker.audio[-1].startswith(sound + bytes(FRAME * 8) + sound))

    async def test_thoughts_are_passed_on_while_the_speaker_continues(self):
        me, guest = await self.pair()
        replies = {True: ["One.", "Two."], False: ["Three."]}
        seen = []
        async def process(pcm, src, dst, synthesize, context, cancelled, said, draft, live, pace, clean, memo):
            seen.append((live, said, draft))
            text = replies[live].pop(0) if replies[live] else ""
            return Translation("heard", text, b"voice" if text else b"", 0.1, True, "next")
        sound = np.random.default_rng(9).integers(-8000, 8000, 320 * 60, dtype="<i2").tobytes()
        with patch.object(self.worker, "process", side_effect=process):
            await self.say(me, guest, sound)
            self.assertEqual((await guest.read())["text"], "One.")
            await guest.read()
            for _ in range(20):
                await me.send(b"a" + sound[:FRAME])
            second = await guest.read()
            self.assertEqual((second["text"], second["turn"]), ("Two.", 0))
            await guest.read()
            for _ in range(40):
                await me.send(b"a" + bytes(FRAME))
            self.assertEqual((await guest.read())["text"], "Three.")
            await guest.read()
            await self.settle()
        self.assertEqual(seen[:2], [(True, "", ""), (True, "One.", "next")])
        self.assertEqual(seen[-1][:2], (False, "One. Two."))
        # The conversation remembers one whole turn, not its pieces.
        self.assertEqual([t.guest for t in self.c.room.history], ["One. Two. Three."])

    async def test_unfinished_line_waits_for_a_longer_pause(self):
        me, guest = await self.pair()
        sound = np.random.default_rng(9).integers(-8000, 8000, 8000, dtype="<i2").tobytes()
        with patch.object(self.worker, "process", return_value=Translation(
                "heard", "I can't come.", b"voice", 0.1, False, "I can't come…")):
            await self.say(me, guest, sound + bytes(FRAME * 20))
            await self.settle()
            await self.say(me, guest, bytes(FRAME * 10))
            self.assertEqual((await guest.read())["type"], "translation")

    async def test_a_turn_that_is_ending_is_not_abandoned(self):
        me, guest = await self.pair()
        sound = np.random.default_rng(9).integers(-8000, 8000, 8000, dtype="<i2").tobytes()
        self.worker.gate.clear()
        await self.say(me, guest, sound + bytes(FRAME * 8))
        await self.settle()
        vad = self.c.room.peers["me"].vad
        guess = vad.guess
        # The detector has let go of the turn but it has not been queued yet.
        vad.restart([])
        self.assertFalse(self.worker.cancelled[0]())
        self.c.room.peers["me"].waiting.append(guess)
        self.assertFalse(self.worker.cancelled[0]())
        self.worker.gate.set()

    async def test_hanging_up_during_a_pause_does_not_freeze_the_server(self):
        me, guest = await self.pair()
        room, turns = self.c.room, []
        advance = room.advance
        async def counted(role, peer):
            turns.append(role)
            if len(turns) > 500:
                room.closed = True      # Without this a spin could not be stopped.
            return await advance(role, peer)
        room.advance = counted
        sound = np.random.default_rng(9).integers(-8000, 8000, 320 * 60, dtype="<i2").tobytes()
        # A live attempt is still running when the pause and the hang-up arrive.
        self.worker.gate.clear()
        await self.say(me, guest, sound)
        await self.say(me, guest, bytes(FRAME * 8))
        await guest.ws.close()
        self.assertEqual((await me.read())["type"], "left")
        self.worker.gate.set()
        await self.settle()
        self.assertLess(len(turns), 50)
        self.assertFalse(room.closed)

    async def test_fast_speech_is_joined_instead_of_dropped(self):
        me, guest = await self.pair()
        self.worker.gate.clear()
        await me.talk()
        self.assertEqual((await me.read())["type"], "working")
        await asyncio.sleep(0.05)
        for _ in range(3):
            await me.talk()
        self.worker.gate.set()
        for _ in range(2):
            self.assertEqual((await guest.read())["type"], "translation")
            await guest.read()
        self.assertGreater(len(self.worker.audio[-1]), 3 * 16000)

    async def test_frozen_phone_does_not_hold_up_the_other_caller(self):
        me = await self.connect("me", device=b"a" * 16)
        await me.read()
        guest = await self.connect("guest", device=b"b" * 16)
        await guest.read()
        self.assertEqual((await me.read())["type"], "ready")
        frozen = guest.ws._response.connection.transport
        frozen.pause_reading()
        for i in range(200):
            await me.send(b"v\xff\xd8" + bytes(60000))
            self.c.room.peers["me"].last_video = 0
        started = asyncio.get_running_loop().time()
        await me.send(b"p123")
        self.assertEqual(await me.read(), b"p123")
        self.assertLess(asyncio.get_running_loop().time() - started, 1)
        # The same phone comes back while its old connection is half open.
        again = await self.connect("guest", device=b"b" * 16)
        self.assertTrue((await again.read())["resumed"])
        self.assertEqual((await me.read())["type"], "left")
        self.assertEqual((await me.read())["type"], "ready")
        frozen.abort()  # Release the paused client without a closing handshake.

    async def test_reply_waits_for_a_dropped_caller(self):
        me = await self.connect("me", device=b"a" * 16)
        await me.read()
        guest = await self.connect("guest", device=b"b" * 16)
        await guest.read()
        await me.read()
        self.worker.gate.clear()
        await me.talk()
        self.assertEqual((await me.read())["type"], "working")
        guest.ws._response.connection.transport.abort()
        self.assertEqual((await me.read())["type"], "left")
        self.worker.gate.set()
        await self.settle()
        again = await self.connect("guest", device=b"b" * 16)
        self.assertTrue((await again.read())["resumed"])
        self.assertEqual([(await again.read())["type"] for _ in range(2)], ["ready", "translation"])
        from engine.codec import decode
        packet = await again.read()
        self.assertEqual(packet[:1], b"S")
        self.assertEqual(len(decode(packet[1:])), len(b"voice-ml"))

    async def test_original_voice_reconnect_recovers_subtitles_without_live_audio(self):
        me, guest = await self.pair(me_device=b"a" * 16)
        await me.send(b"original")
        for p in (me, guest):
            self.assertTrue((await p.read())["original"])
        self.worker.gate.clear()
        await guest.talk()
        self.assertEqual((await guest.read())["type"], "working")
        await me.ws.close(code=4002)
        self.assertEqual((await guest.read())["type"], "left")
        self.worker.gate.set()
        await self.settle()
        again = await self.connect("me", device=b"a" * 16)
        self.assertTrue((await again.read())["resumed"])
        self.assertEqual((await again.read())["type"], "ready")
        await again.send(b"p1")
        self.assertEqual(await again.read(), {"type": "subtitle", "source": "ml", "language": "en",
                                              "text": "target-en", "turn": 0})
        self.assertEqual(await again.read(), b"p1")
        self.assertFalse(self.c.room.peers["me"].original)

    async def queue_reply_during_outage(self):
        me, guest = await self.pair(b"a" * 16, b"b" * 16)
        self.worker.gate.clear()
        await me.talk()
        self.assertEqual((await me.read())["type"], "working")
        await guest.ws.close(code=4002)
        self.assertEqual((await me.read())["type"], "left")
        self.worker.gate.set()
        await self.settle()
        self.assertTrue(self.c.room.missed["guest"])
        return me

    async def test_different_page_does_not_inherit_private_replies(self):
        me = await self.queue_reply_during_outage()
        again = await self.connect("guest", device=b"c" * 16)
        self.assertFalse((await again.read())["resumed"])
        self.assertEqual((await again.read())["type"], "ready")
        await me.send(b"c")
        self.assertEqual((await again.read())["type"], "cameraOff")
        self.assertFalse(self.c.room.history)

    async def test_missed_replies_wait_for_both_devices_after_a_double_dropout(self):
        me = await self.queue_reply_during_outage()
        await me.ws.close(code=4002)
        await self.settle()
        again = await self.connect("guest", device=b"b" * 16)
        self.assertFalse((await again.read())["resumed"])
        await again.send(b"p1")
        self.assertEqual(await again.read(), b"p1")
        me = await self.connect("me", device=b"a" * 16)
        self.assertFalse((await me.read())["resumed"])
        self.assertEqual([(await me.read())["type"] for _ in range(2)], ["ready", "sent"])
        self.assertEqual([(await again.read())["type"] for _ in range(2)], ["ready", "translation"])
        self.assertEqual((await again.read())[:1], b"S")
        self.assertFalse(self.c.room.missed["guest"])

    async def test_expired_rejoin_discards_pending_speech_without_another_packet(self):
        room = self.c.room
        room.REJOIN = 0.3
        await self.queue_reply_during_outage()
        await asyncio.sleep(0.35)
        self.assertFalse(room.missed["guest"])
        self.assertFalse(room.history)

    async def test_unknown_language(self):
        with self.assertRaises(ValueError):
            Room(self.worker, "fr")

    async def test_launch_before_phone_link_and_retry(self):
        await self.c.stop()
        async def control(action):
            async with self.client.post(self.c.admin + "/control", json={
                    "action":action,"mode":"phones","language":"ml","links":True},
                    headers={"Origin":self.c.admin,"X-Call":"local"}) as response:
                self.assertEqual(response.status,200)
                return await response.json()

        self.c.local_only = False
        gate = asyncio.Event()
        async def delayed_check(origin):
            await gate.wait()
            raise TimeoutError

        with patch("engine.server.Tunnel.start", return_value="https://test.invalid"), \
             patch("engine.server.verify_site", side_effect=delayed_check):
            state = await asyncio.wait_for(control("start"),2)
            self.assertTrue(state["pending"])
            self.assertTrue(state["own"].startswith(self.c.admin+"/call#me.ml."))
            self.assertNotIn("guest",state)
            self.assertNotIn("qr",state)
            me = await self.connect("me")
            self.assertIsNone((await me.read())["invite"])
            with self.assertRaises(WSServerHandshakeError):
                await self.connect("guest")
            job = self.c.connecting
            gate.set()
            await job
            failed = await control("state")
            self.assertTrue(failed["error"])
            self.assertFalse(failed["pending"])
            self.assertEqual(state["own"],failed["own"])
            self.assertNotIn("guest",failed)
        with patch("engine.server.Tunnel.start",return_value="https://test.invalid"), \
             patch("engine.server.verify_site",return_value=None):
            await control("retry")
            message = await me.read()
            self.assertEqual(message["type"],"invite")
            ready = await control("state")
            self.assertEqual(message["invite"],ready["guest"])
            self.assertTrue(ready["qr"])
            self.assertEqual(ready["own"],state["own"])
            await control("stop")

    async def test_cancel_pending_invitation(self):
        self.c.local_only = False
        gate = asyncio.Event()
        async def wait_for_dns(origin):
            await gate.wait()
        with patch("engine.server.Tunnel.start",return_value="https://test.invalid"), \
             patch("engine.server.verify_site",side_effect=wait_for_dns):
            await self.c.start("phones","ml",background=True)
            await asyncio.sleep(0)
            await asyncio.wait_for(self.c.stop(),2)
            self.assertIsNone(self.c.room)
            self.assertIsNone(self.c.connecting)
