"""Mac dashboard, using only loopback rooms and no speech models."""
import asyncio
import unittest
from unittest.mock import patch

from aiohttp import ClientSession
from engine.server import Controller, listen


class TestSetup(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.controller = Controller(None, local_only=True)
        runner, self.controller.admin = await listen(self.controller.app(True))
        self.addAsyncCleanup(runner.cleanup)
        self.addAsyncCleanup(self.controller.stop)
        self.client = ClientSession(headers={"Origin": self.controller.admin, "X-Call": "local"})
        self.addAsyncCleanup(self.client.close)

    async def control(self, action, **options):
        data = dict(action=action, mode="phones", language="ml", links=True, **options)
        async with self.client.post(self.controller.admin + "/control", json=data) as response:
            self.assertEqual(response.status, 200)
            return await response.json()

    async def test_simultaneous_starts_keep_one_room(self):
        first, second = await asyncio.gather(self.control("start"), self.control("start"))
        self.assertEqual(first["own"], second["own"])
        self.assertEqual(first["session"], second["session"])
        await self.control("stop", session=first["session"])
        fresh = await self.control("start")
        self.assertNotEqual(first["session"], fresh["session"])
        late = await self.control("stop", session=first["session"])
        self.assertEqual(late["own"], fresh["own"])

    async def test_known_session_skips_qr_and_links(self):
        first = await self.control("start")
        self.assertTrue(first["qr"])
        with patch("engine.server.qr", side_effect=AssertionError("regenerated QR")):
            poll = await self.control("state", linksFor=first["session"])
        self.assertTrue(poll["published"])
        for field in ("me", "guest", "own", "qr"):
            self.assertNotIn(field, poll)
        await self.control("stop")
        await self.control("start")
        fresh = await self.control("state", linksFor=first["session"])
        self.assertNotEqual(first["guest"], fresh["guest"])
        self.assertNotEqual(first["qr"], fresh["qr"])
