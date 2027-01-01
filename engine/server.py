"""Local controls stay on a separate loopback port from the invitation site."""
import argparse
import asyncio
import base64
import contextlib
import io
import logging
from logging.handlers import RotatingFileHandler
import re
import secrets
import signal
import time

from aiohttp import web, ClientSession, ClientTimeout, ClientError
import qrcode
from qrcode.image.svg import SvgPathFillImage

from .assets import ROOT
from .call import Room, Worker

WEB = ROOT / "web"
CLOUDFLARED = ROOT / ".runtime/cloudflared"
PUBLIC_FILES = {"call.html", "style.css", "call.js", "voice.js", "media.js", "capture.js", "codec.js", "mark.svg", "voice-ml.wav", "voice-en.wav", "voice-hi.wav"}


@web.middleware
async def headers(request, handler):
    response = await handler(request)
    response.headers.update({
        "Cache-Control": "no-store",
        "Referrer-Policy": "no-referrer",
        "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "default-src 'self'; connect-src 'self' wss: ws://127.0.0.1:*; img-src 'self' blob: data:; media-src 'self' blob:; frame-ancestors 'none'; object-src 'none'; base-uri 'none'",
        "Permissions-Policy": "camera=(self), microphone=(self), display-capture=(self)",
    })
    return response


def qr(value):
    image = qrcode.make(value, image_factory=SvgPathFillImage, border=3)
    buf = io.BytesIO()
    image.save(buf)
    return "data:image/svg+xml;base64," + base64.b64encode(buf.getvalue()).decode()


async def listen(app, port=0):
    runner = web.AppRunner(app, access_log=None, shutdown_timeout=2)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", port)
    try:
        await site.start()
    except OSError:
        await runner.cleanup()
        raise
    return runner, f"http://127.0.0.1:{runner.addresses[0][1]}"


async def listen_admin(controller, port):
    # Kin.app records this address when it opens the browser. Reuse it on a
    # restart so a previously opened tab still works whenever the port is free.
    if not port and not controller.local_only:
        with contextlib.suppress(OSError):
            previous = (ROOT / ".runtime" / "last-origin").read_text().strip()
            match = re.fullmatch(r"http://127\.0\.0\.1:(\d{1,5})", previous)
            if match and 1024 <= (old_port := int(match[1])) <= 65535:
                return await listen(controller.app(True), old_port)
    return await listen(controller.app(True), port)


class Tunnel:
    def __init__(self):
        self.process = None
        self.drain = None

    async def start(self, target):
        self.process = await asyncio.create_subprocess_exec(
            str(CLOUDFLARED), "tunnel", "--no-autoupdate", "--protocol", "http2", "--url", target,
            stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE)
        stream = self.process.stderr
        origin = None
        async with asyncio.timeout(35):
            while line := await stream.readline():
                match = re.search(rb"https://[a-z0-9-]+\.trycloudflare\.com", line)
                if match:
                    origin = match.group().decode()
                if origin and b"Registered tunnel connection" in line:
                    self.drain = asyncio.create_task(self.consume(stream))
                    return origin
        raise RuntimeError("Tunnel unavailable")

    @staticmethod
    async def consume(stream):
        async for _ in stream:
            pass

    async def stop(self):
        if self.process and self.process.returncode is None:
            self.process.terminate()
            try:
                await asyncio.wait_for(self.process.wait(), 4)
            except TimeoutError:
                self.process.kill()
                await self.process.wait()
        if self.drain:
            self.drain.cancel()


class AlternateTunnel(Tunnel):
    """Only used when the Mac user explicitly chooses localhost.run."""
    async def start(self, target):
        if not re.fullmatch(r"http://127\.0\.0\.1:\d+", target):
            raise ValueError("Expected a loopback call page")
        keys = ROOT / "engine" / "localhost.run.known_hosts"
        # The provider's anonymous user needs no credentials. Do not load
        # the Mac user's SSH configuration, keys or agent.
        self.process = await asyncio.create_subprocess_exec(
            "/usr/bin/ssh", "-F", "/dev/null", "-nT", "-o", "BatchMode=yes",
            "-o", "IdentityAgent=none", "-o", "PubkeyAuthentication=no",
            "-o", "StrictHostKeyChecking=yes", "-o", "HostKeyAlgorithms=ssh-ed25519",
            "-o", f'UserKnownHostsFile="{keys}"', "-o", "UpdateHostKeys=no",
            "-o", "ExitOnForwardFailure=yes", "-o", "ServerAliveInterval=20",
            "-R", "80:" + target.removeprefix("http://"), "nokey@localhost.run",
            "--", "--output", "json", stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
        stream = self.process.stdout
        async with asyncio.timeout(20):
            while line := await stream.readline():
                match = re.search(rb'\b([a-z0-9-]+\.(?:lhr\.life|lhr\.rocks|localhost\.run))\b',line)
                if match:
                    self.drain = asyncio.create_task(self.consume(stream))
                    return "https://" + match[1].decode()
        raise RuntimeError("Alternate phone link unavailable")


async def public_dns_ready(session, host):
    """Avoid caching a new Quick Tunnel's negative answer on the user's Mac."""
    try:
        async with session.get("https://cloudflare-dns.com/dns-query",
                               params={"name":host,"type":"A"},
                               headers={"Accept":"application/dns-json"},
                               allow_redirects=False) as response:
            if response.status == 200:
                answer = await response.json(content_type=None)
                if answer.get("Status") in (0, 3):
                    return any(record.get("type") == 1 for record in answer.get("Answer", []))
    except (ClientError, OSError, TimeoutError, ValueError):
        pass
    # A DNS diagnostic failure must not prevent an ordinary HTTPS check.
    return None


async def verify_site(origin):
    # The connector may be online for several minutes before the public DNS
    # record exists. Restarting the connector would restart that wait.
    host = origin.split("//")[1]
    quick = host.endswith(".trycloudflare.com")
    async with asyncio.timeout(1800 if quick else 90):
        async with ClientSession(timeout=ClientTimeout(total=6)) as session:
            delay = 2
            attempt = 0
            while True:
                attempt += 1
                # Periodically check HTTPS as well in case a DNS cache is stale.
                if (not quick or attempt % 6 == 0 or
                        await public_dns_ready(session, host) is not False):
                    try:
                        async with session.get(origin + "/call", allow_redirects=False) as response:
                            if response.status == 200 and await response.read() == (WEB / "call.html").read_bytes():
                                return
                    except (ClientError, OSError, TimeoutError):
                        pass
                await asyncio.sleep(delay)
                delay = min(delay + 2, 15)


class Controller:
    def __init__(self, worker, local_only=False):
        self.worker = worker
        self.local_only = local_only
        self.room = self.tunnel = self.site = self.mode = None
        self.admin = None
        self.lock = asyncio.Lock()
        self.error = None
        self.awake = None
        self.connecting = None
        self.started_at = 0
        self.target = None
        self.session = None

    async def stop(self):
        if self.connecting:
            self.connecting.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self.connecting
            self.connecting = None
        if self.awake and self.awake.returncode is None:
            self.awake.terminate()
            await self.awake.wait()
        if self.room:
            await self.room.close()
        if self.tunnel:
            await self.tunnel.stop()
        if self.site:
            await self.site.cleanup()
        self.room = self.tunnel = self.site = self.mode = None
        self.target = None
        self.session = None

    async def start(self, mode, language, background=False):
        await self.stop()
        self.error = None
        self.mode = mode
        self.started_at = time.monotonic()
        self.room = Room(self.worker, language)
        self.session = secrets.token_hex(12)
        if mode == "phones" and not self.local_only:
            self.site, self.target = await listen(self.app(False))
            self.awake = await asyncio.create_subprocess_exec("/usr/bin/caffeinate", "-i")
            if background:
                self.connecting = asyncio.create_task(self.prepare_invite())
            else:
                await self.publish()
        else:
            self.room.origin = self.admin

    async def publish(self, alternate=False):
        self.tunnel = AlternateTunnel() if alternate else Tunnel()
        origin = await self.tunnel.start(self.target)
        await verify_site(origin)
        if self.tunnel.process and self.tunnel.process.returncode is not None:
            raise RuntimeError("The phone connection closed")
        self.room.origin = origin
        self.room.last_active = time.monotonic()

    async def prepare_invite(self, alternate=False):
        # Keep the English seat and the control page usable throughout DNS
        # propagation. Never hand out a local or unverified URL for the phone.
        try:
            await self.publish(alternate)
            me = self.room.peers.get("me")
            if me:
                with contextlib.suppress(ConnectionError):
                    await me.event("invite", invite=self.room.link("guest"))
        except (OSError, TimeoutError, RuntimeError):
            self.error = "The phone link couldn’t connect. You can still join on this Mac and retry the link."
            if self.tunnel:
                await self.tunnel.stop()
                self.tunnel = None
        finally:
            self.connecting = None

    async def monitor(self):
        while True:
            await asyncio.sleep(3)
            async with self.lock:
                if not self.room:
                    continue
                failed = self.tunnel and self.tunnel.process and self.tunnel.process.returncode is not None
                if failed and self.connecting:
                    self.connecting.cancel()
                    with contextlib.suppress(asyncio.CancelledError):
                        await self.connecting
                    await self.tunnel.stop()
                    self.tunnel = self.connecting = None
                    self.error = "The phone connection closed. Retry the link."
                    continue
                if failed or (not self.connecting and not self.room.peers and
                              time.monotonic() - self.room.last_active > 900):
                    await self.stop()
                    self.error = ("The phone connection closed. Create fresh links." if failed
                                  else "Unused links expired. Start again when you’re ready.")

    async def control(self, request):
        if (request.headers.get("Origin") != self.admin or
                "http://" + request.host != self.admin or request.headers.get("X-Call") != "local"):
            raise web.HTTPForbidden()
        async with self.lock:
            try:
                data = await request.json()
                op = data.get("action")
            except (ValueError, AttributeError):
                raise web.HTTPBadRequest()
            # A stale tab must not replace a room or end a newer conversation.
            # Check inside the lock, including when two tabs start together.
            if op in ("stop", "retry", "alternate") and data.get("session", self.session) != self.session:
                op = "state"
            if op == "stop":
                await self.stop()
                self.error = None
            elif op == "start":
                mode, lang = data.get("mode"), data.get("language")
                if mode not in ("phones", "bridge") or lang not in ("hi", "ml"):
                    raise web.HTTPBadRequest()
                if not self.room:
                    try:
                        await self.start(mode, lang, background=True)
                    except (OSError, TimeoutError, RuntimeError):
                        await self.stop()
                        self.error = "Couldn’t open the phone link. Check your internet and try again."
            elif op in ("retry","alternate"):
                if self.mode == "phones" and not self.connecting and not self.room.origin:
                    self.error = None
                    self.started_at = time.monotonic()
                    self.connecting = asyncio.create_task(self.prepare_invite(op == "alternate"))
            elif op != "state":
                raise web.HTTPBadRequest()
            state = {"error": self.error, "mode": self.mode, "local": self.local_only}
            if self.room:
                state.update(session=self.session, language=self.room.language, peers=list(self.room.peers),
                             pending=self.connecting is not None, published=bool(self.room.origin))
                state["waitingSeconds"] = int(time.monotonic() - self.started_at) if self.connecting else 0
                state["alternate"] = isinstance(self.tunnel, AlternateTunnel)
                state["weak"] = [role for role, peer in self.room.peers.items() if peer.pace >= 1]
                state["sound"] = {
                    role: {"input": "muted" if peer.muted else peer.input_state,
                           "speech": peer.speech_seen, "output": peer.output_state}
                    for role, peer in self.room.peers.items()
                }
                # The dashboard already has the links for this session. Keep
                # QR encoding and invitation keys out of routine status polls.
                if op != "state" or (data.get("links") and data.get("linksFor") != self.session):
                    state["own"] = self.room.link("me", self.admin)
                    if self.room.origin:
                        me = self.room.link("me")
                        state.update(me=me, guest=self.room.link("guest"), qr=qr(me))
            return web.json_response(state)

    def app(self, admin):
        app = web.Application(middlewares=[headers], client_max_size=1024)
        async def socket(request):
            if not self.room:
                raise web.HTTPForbidden()
            if admin:
                if "http://" + request.host != self.admin:
                    raise web.HTTPForbidden()
                if self.room.origin != self.admin and request.match_info["role"] != "me":
                    raise web.HTTPForbidden()
                return await self.room.socket(request, self.admin)
            return await self.room.socket(request)

        async def page(request):
            name = request.match_info.get("file", "")
            if name == "call" or (not name and not admin):
                name = "call.html"
            elif not name:
                name = "index.html"
            if name in PUBLIC_FILES or (admin and name in {"index.html", "setup.js"}):
                return web.FileResponse(WEB / name)
            raise web.HTTPNotFound()

        if admin:
            app.router.add_post("/control", self.control)
        app.router.add_get("/stream/{role}", socket)
        app.router.add_get("/{file:[^/]*}", page)
        return app


async def main(args):
    # Kin.app discards the engine's output. Errors go here, never call text.
    logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(name)s %(message)s", handlers=[
        logging.StreamHandler(),
        RotatingFileHandler(ROOT / ".runtime" / "kin.log", maxBytes=500_000, backupCount=1)])
    worker = Worker()
    loop = asyncio.get_running_loop()
    stop = asyncio.Event()
    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        loop.add_signal_handler(sig, stop.set)
    print("Loading offline languages…", flush=True)
    await worker.start()
    controller = Controller(worker, args.local)
    runner, controller.admin = await listen_admin(controller, args.port)
    print(f"Ready  {controller.admin}", flush=True)
    task = asyncio.create_task(controller.monitor())
    try:
        await stop.wait()
    finally:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
        await controller.stop()
        await runner.cleanup()
        worker.pool.shutdown(cancel_futures=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--local", action="store_true", help="Use loopback links for local tests")
    parser.add_argument("--port", type=int, default=0)
    asyncio.run(main(parser.parse_args()))
