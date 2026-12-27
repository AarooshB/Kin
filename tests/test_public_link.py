"""Verify delayed publication without creating public links or changing DNS."""
import asyncio
import unittest
from unittest.mock import AsyncMock, patch

from engine.server import Controller, WEB, listen, verify_site


class TestPhoneAddress(unittest.IsolatedAsyncioTestCase):
    async def test_page_check_uses_real_http_client(self):
        runner, site = await listen(Controller(None).app(False))
        try:
            await asyncio.wait_for(verify_site(site), 3)
        finally:
            await runner.cleanup()

    async def test_delayed_dns_uses_one_name_until_correct_page_arrives(self):
        host = "test.trycloudflare.com"
        origin = "https://" + host
        pending = 30
        elapsed = 0
        pages = []

        class Response:
            status = 200

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                pass

            async def json(self, **kwargs):
                nonlocal pending
                pending -= 1
                if pending >= 0:
                    return {"Status": 3}
                return {"Status": 0, "Answer": [{"type": 1, "data": "192.0.2.1"}]}

            async def read(self):
                if pending >= 0:
                    raise OSError("not registered")
                if pending == -1:
                    return b"<script src='/call.js'></script>"
                return (WEB / "call.html").read_bytes()

        def get(url, **kwargs):
            if url.startswith("https://cloudflare-dns.com/"):
                self.assertEqual(kwargs["params"]["name"],host)
            else:
                pages.append(url)
                self.assertEqual(url,origin + "/call")
                self.assertFalse(kwargs["allow_redirects"])
            return Response()

        async def advance(seconds):
            nonlocal elapsed
            elapsed += seconds

        with patch("engine.server.ClientSession.get", side_effect=get), \
             patch("engine.server.asyncio.sleep", side_effect=advance):
            await verify_site(origin)
        self.assertGreater(elapsed, 400)
        self.assertGreater(len(pages), 1)
        self.assertEqual(pending, -2)

    async def test_no_expiration_while_waiting_for_cloudflare(self):
        c = Controller(None, local_only=True)
        gate = asyncio.Event()
        async def resolving():
            await gate.wait()
        with patch("engine.server.asyncio.sleep", new=AsyncMock(side_effect=[None,asyncio.CancelledError])):
            await c.start("phones","ml")
            c.room.origin = None
            c.room.last_active -= 1000
            c.connecting = asyncio.create_task(resolving())
            try:
                with self.assertRaises(asyncio.CancelledError):
                    await c.monitor()
                self.assertIsNotNone(c.room)
            finally:
                await c.stop()
