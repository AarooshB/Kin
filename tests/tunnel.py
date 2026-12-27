"""Opt-in checks for a temporary room or an existing invitation. No real media."""
import argparse
import asyncio
import re
import secrets
from urllib.parse import urlsplit
from aiohttp import ClientSession, ClientTimeout
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from engine.server import Controller, ROOT, WEB


async def check_current():
    """Check the existing public path without occupying either caller's seat."""
    admin = (ROOT / ".runtime" / "last-origin").read_text().strip()
    if not re.fullmatch(r"http://127\.0\.0\.1:\d+",admin):
        raise ValueError("Expected a local Kin setup address")
    async with ClientSession(timeout=ClientTimeout(total=15)) as client:
        async with client.post(admin + "/control", json={"action":"state","links":True},
                               headers={"X-Call":"local","Origin":admin}, allow_redirects=False) as r:
            state = await r.json()
        if not state.get("published") or state.get("mode") != "phones" or state.get("local"):
            raise RuntimeError("No verified external phone link yet")
        family = urlsplit(state["family"])
        me = urlsplit(state["me"])
        assert family.scheme == me.scheme == "https" and family.netloc == me.netloc
        assert family.path == me.path == "/call"
        for role, url in [("family",family), ("me",me)]:
            assert url.fragment.startswith(role+"."+state["language"]+".")
        # Keep both private fragments on this Mac. Do not authenticate, play
        # media, send a transcript or disrupt any existing participants.
        origin = "https://" + family.netloc
        for asset in ["call.html","call.js","voice.js","media.js","capture.js","style.css"]:
            path = "call" if asset == "call.html" else asset
            async with client.get(origin + "/" + path, allow_redirects=False) as r:
                assert r.status == 200 and await r.read() == (WEB / asset).read_bytes(), asset
        async with client.post(origin + "/control", allow_redirects=False) as r:
            assert r.status in (404,405)
        for role in ("me","family"):
            async with client.ws_connect(origin + "/stream/" + role, origin=origin) as ws:
                assert len(await ws.receive_bytes(timeout=10)) == 24
        print("Verified public HTTPS assets, both WebSocket endpoints and private setup isolation.")


async def main():
    app = Controller(None)
    try:
        await app.start("phones", "ml")
        room = app.room
        async with ClientSession() as client:
            async with client.post(room.origin + "/control") as r:
                assert r.status in (404, 405)
            async with client.ws_connect(room.origin + "/stream/me", origin=room.origin) as ws:
                challenge = await ws.receive_bytes(timeout=10)
                iv = secrets.token_bytes(12)
                key = AESGCM(room.keys['me'])
                await ws.send_bytes(iv + key.encrypt(iv, b"join", b"in"+challenge))
                packet = await ws.receive_bytes(timeout=10)
                assert b"joined" in key.decrypt(packet[:12], packet[12:], b"out"+challenge)
                print("Temporary HTTPS page, private controls and WebSocket connection verified.")
    finally:
        await app.stop()

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument("--current", action="store_true", help="Check the active room without joining")
    asyncio.run(check_current() if parser.parse_args().current else main())
