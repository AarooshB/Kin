import asyncio
import json
import secrets
import unittest
from unittest.mock import patch

from aiohttp import ClientSession, WSServerHandshakeError, WSMsgType
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
import numpy as np

from engine.call import FRAME, Phrases, Room
from engine.server import Controller, listen
from engine.speech import Translation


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
        phrase = word + [bytes(FRAME)] * 18 + word + [bytes(FRAME)] * 24
        output = [p for block in phrase for p in detector.feed(block)]
        self.assertEqual(len(output), 1)
        self.assertTrue(output[0].startswith(b"".join(phrase[:78])))

    def test_short_and_long(self):
        detector = Phrases()
        class Always:
            def is_speech(self, block, rate):
                return True
        detector.vad = Always()
        # Trigger one endpoint on continuous speech and one at the next pause.
        output = []
        for _ in range(470):
            output.extend(detector.feed(b"\x0a\x20" * (FRAME//2)))
        for _ in range(22):
            output.extend(detector.feed(bytes(FRAME)))
        self.assertEqual([len(x)//FRAME for x in output], [450,41])


class Fixture:
    def __init__(self):
        self.calls = []
        self.synthesis = []
        self.contexts = []
        self.gate = asyncio.Event()
        self.gate.set()

    async def process(self, pcm, src, dst, synthesize=True, context=None):
        self.calls.append((src, dst))
        self.contexts.append(context)
        self.synthesis.append(synthesize)
        await self.gate.wait()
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

    async def connect(self, role, key=None, origin=None):
        ws = await self.client.ws_connect(self.c.admin+"/stream/"+role, origin=origin or self.c.admin)
        self.sockets.append(ws)
        client = Client(ws, await ws.receive_bytes(timeout=2), key or self.c.room.keys[role])
        await client.send(b"join")
        return client

    async def pair(self):
        me = await self.connect("me")
        self.assertEqual((await me.read())['invite'], self.c.room.link('family'))
        guest = await self.connect("family")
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
        self.assertEqual(self.worker.contexts[0][0].family, "മരുന്ന് കഴിച്ചോ?")
        self.assertEqual(self.worker.contexts[1], ())
        await guest.send(b"m")
        await me.read()
        self.assertFalse(room.history)

    async def test_both_languages_no_self_audio(self):
        for lang in ("ml", "hi"):
            await self.c.start("phones", lang)
            me, guest = await self.pair()
            for src, dst, speaker, listener in (("en",lang,me,guest),(lang,"en",guest,me)):
                await speaker.talk()
                self.assertEqual((await speaker.read())["type"],"working")
                self.assertEqual(await speaker.read(), {"type": "sent"})
                self.assertEqual(await listener.read(), {"type":"translation", "source":src, "language":dst, "text":"target-"+dst})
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
        # The family caller cannot request the English mic in return.
        await guest.send(b"original")
        self.worker.gate.clear()
        await guest.talk()
        self.assertEqual((await guest.read())["type"], "working")
        payloads = [await me.read() for _ in range(14)]
        self.assertTrue(all(packet[:1] == b"r" for packet in payloads))
        expected = np.random.default_rng(9).integers(-8000,8000,8000,dtype="<i2").tobytes()
        self.assertEqual(b"".join(p[1:] for p in payloads),expected + bytes(FRAME * 45))
        self.worker.gate.set()
        self.assertEqual(await me.read(), {"type":"subtitle","source":"ml","language":"en","text":"target-en"})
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
        await asyncio.gather(*self.c.room.jobs)
        await guest.talk()
        self.assertEqual((await me.read())["type"], "translation")
        self.assertEqual(await me.read(),b"svoice-en")

    async def test_live_choice_before_family_joins_and_after_reconnect(self):
        me = await self.connect("me")
        await me.read()
        await me.send(b"original")
        self.assertTrue((await me.read())["original"])
        guest = await self.connect("family")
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
            "family":{"input":"quiet","output":"blocked","speech":False},
        })
        self.assertFalse(self.worker.calls)

    async def test_no_recognition_until_both_present(self):
        me = await self.connect('me')
        await me.read()
        await me.talk()
        await me.send(b"m")
        guest = await self.connect("family")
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
        await asyncio.gather(*self.c.room.jobs)
        await me.send(b"c")
        self.assertEqual((await guest.read())["type"],"cameraOff")

    async def test_invalid_or_previous_link(self):
        old = self.c.room.keys["family"]
        await self.c.start("phones", "hi")
        bad = await self.connect("family",old)
        self.assertEqual((await bad.ws.receive(timeout=2)).type, WSMsgType.CLOSE)
        self.assertEqual(bad.ws.close_code,4003)
        self.assertFalse(self.c.room.peers)

    async def test_control_and_socket_origins(self):
        r = await self.client.post(self.c.admin+"/control", json={"action":"stop"})
        self.assertEqual(r.status,403)
        with self.assertRaises(WSServerHandshakeError):
            await self.connect("me", origin="https://example.invalid")
        self.assertFalse(self.c.room.closed)

    async def test_duplicate_and_rejoin(self):
        me, guest = await self.pair()
        duplicate = await self.connect("family")
        await duplicate.ws.receive(timeout=2)
        self.assertEqual(duplicate.ws.close_code,4001)
        await guest.ws.close()
        self.assertEqual((await me.read())["type"],"left")
        again = await self.connect("family")
        self.assertEqual((await again.read())["type"],"joined")
        self.assertEqual((await me.read())["type"],"ready")

    async def test_unknown_language(self):
        with self.assertRaises(ValueError):
            Room(self.worker, "fr")

    async def test_launch_before_phone_link_and_retry(self):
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
            self.assertNotIn("family",state)
            self.assertNotIn("qr",state)
            me = await self.connect("me")
            self.assertIsNone((await me.read())["invite"])
            with self.assertRaises(WSServerHandshakeError):
                await self.connect("family")
            job = self.c.connecting
            gate.set()
            await job
            failed = await control("state")
            self.assertTrue(failed["error"])
            self.assertFalse(failed["pending"])
            self.assertEqual(state["own"],failed["own"])
            self.assertNotIn("family",failed)
        with patch("engine.server.Tunnel.start",return_value="https://test.invalid"), \
             patch("engine.server.verify_site",return_value=None):
            await control("retry")
            message = await me.read()
            self.assertEqual(message["type"],"invite")
            ready = await control("state")
            self.assertEqual(message["invite"],ready["family"])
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
