"""Two enrolled clients and one exported copy share a single VLESS quota."""

import asyncio
import json
import shutil
import socket
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from urllib.parse import urlsplit

import aiohttp
import grpc
from aiohttp import web
from aiohttp.test_utils import TestServer

import live
from freenet import Store


@unittest.skipUnless(shutil.which("xray"), "Xray required")
class SharedQuota(unittest.IsolatedAsyncioTestCase):
    async def test_simultaneous_downloads_and_cutoff(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        store = Store(root)
        self.addCleanup(store.db.close)
        store.cfg = {
            "host": "example.org",
            **{
                k: dict(port=443 + i, params=dict(encryption="none"))
                for i, k in enumerate(("tls", "reality"))
            },
        }
        store.ready = True
        store.db.execute("create table counters(k text primary key,n integer)")
        store.mutate(
            dict(
                op="create",
                name="demo",
                quota="0.001",
                slots=2,
                profiles=["tls", "reality"],
                title="Demo",
                note="",
            )
        )
        keys = []
        for i in range(2):
            inv = store.mutate(
                dict(op="pair", id=1, name=f"device{i}", fmt="raw", strict=True)
            )
            token = inv["url"].split("/")[-1]
            headers = {"X-HWID": f"device{i}"}
            store.fetch("demo", token, headers)
            store.mutate(dict(op="approve", id=inv["appId"]))
            links = store.fetch("demo", token, headers).text.splitlines()
            keys.append(urlsplit(links[i]).username)
        keys.append(urlsplit(store.export(1, "reality")).username)
        self.assertEqual(keys[0], keys[2])
        self.assertNotEqual(keys[0], keys[1])
        # Port labels match production. Both transports use plain loopback VLESS here.
        with ExitStack() as stack:
            sockets = [stack.enter_context(socket.socket()) for _ in range(5)]
            for sock in sockets:
                sock.bind(("127.0.0.1", 0))
            ports = [sock.getsockname()[1] for sock in sockets]
        tags = {"tls": "first", "reality": "second"}
        api = str(root / "api.sock")
        server = dict(
            api=dict(tag="api", services=["StatsService", "HandlerService"]),
            stats={},
            policy={
                "levels": {"0": dict(statsUserUplink=True, statsUserDownlink=True)}
            },
            inbounds=[
                dict(
                    listen=api + ",0600",
                    tag="control",
                    protocol="dokodemo-door",
                    settings=dict(address="127.0.0.1", port=1, network="unix"),
                )
            ]
            + [
                dict(
                    listen="127.0.0.1",
                    port=ports[i],
                    protocol="vless",
                    tag=tag,
                    settings=dict(decryption="none", clients=[]),
                )
                for i, tag in enumerate(tags.values())
            ],
            routing=dict(
                rules=[dict(type="field", inboundTag=["control"], outboundTag="api")]
            ),
            outbounds=[dict(protocol="freedom")],
        )
        client = dict(
            inbounds=[
                dict(tag=f"in{i}", listen="127.0.0.1", port=port, protocol="http")
                for i, port in enumerate(ports[2:])
            ],
            outbounds=[
                dict(
                    tag=f"out{i}",
                    protocol="vless",
                    settings=dict(
                        vnext=[
                            dict(
                                address="127.0.0.1",
                                port=ports[min(i, 1)],
                                users=[dict(id=key, encryption="none")],
                            )
                        ]
                    ),
                )
                for i, key in enumerate(keys)
            ],
            routing=dict(
                rules=[
                    dict(type="field", inboundTag=[f"in{i}"], outboundTag=f"out{i}")
                    for i in range(3)
                ]
            ),
        )

        async def stop(proc):
            if proc.returncode is None:
                proc.terminate()
            await proc.wait()

        for name, cfg in (("server", server), ("client", client)):
            path = root / (name + ".json")
            path.write_text(json.dumps(cfg))
            proc = await asyncio.create_subprocess_exec(
                "xray", "run", "-c", str(path), stdout=asyncio.subprocess.DEVNULL
            )
            self.addAsyncCleanup(stop, proc)
        await asyncio.sleep(0.5)
        arrived = []
        gate = asyncio.Event()
        payload = b"x" * (400 * 1024)

        async def download(req):
            arrived.append(req.path)
            if len(arrived) == 3:
                gate.set()
            await asyncio.wait_for(gate.wait(), 5)
            return web.Response(body=payload)

        app = web.Application()
        app.router.add_get("/{i}", download)
        async with (
            TestServer(app) as target,
            grpc.aio.insecure_channel("unix://" + api) as channel,
            aiohttp.ClientSession(
                timeout=aiohttp.ClientTimeout(total=8),
                connector=aiohttp.TCPConnector(force_close=True),
            ) as session,
        ):
            await asyncio.wait_for(channel.channel_ready(), 6)
            self.assertTrue(await live.sync(store, channel, tags))

            async def get(i):
                proxy = f"http://127.0.0.1:{ports[2 + i]}"
                async with session.get(
                    target.make_url(f"/{i}"), proxy=proxy
                ) as response:
                    return await response.read()

            replies = await asyncio.gather(*(get(i) for i in range(3)))
            self.assertTrue(all(r == payload for r in replies))
            await asyncio.sleep(0.2)
            self.assertFalse(await live.sync(store, channel, tags))
            for i, count in [(0, 2), (1, 1)]:
                n = store.db.execute(
                    "select n from counters where k=?",
                    (f"user>>>{keys[i]}@fn>>>traffic>>>downlink",),
                ).fetchone()[0]
                self.assertTrue(count * len(payload) <= n < count * len(payload) + 8192)
            sub = store.state()["subs"][0]
            self.assertTrue(3 * len(payload) <= sub["down"] < 3 * len(payload) + 16384)
            self.assertGreater(sub["up"], 0)
            for field, direction in [("up", "uplink"), ("down", "downlink")]:
                total = store.db.execute(
                    "select sum(n) from counters where k like ?", ("%>>>" + direction,)
                ).fetchone()[0]
                self.assertEqual(sub[field], total)
            await live.sync(store, channel, tags)
            self.assertEqual(store.state()["subs"][0], sub)
            self.assertEqual(
                store.fetch("demo", token, headers).headers["X-FreeNet-Status"], "quota"
            )
            with self.assertRaises(ValueError):
                store.export(1, "reality")
            await asyncio.gather(*(get(i) for i in range(3)), return_exceptions=True)
            self.assertEqual(len(arrived), 3)
