import asyncio
import json
import subprocess
import tempfile
import unittest
import uuid
from pathlib import Path

import grpc

import live
import wire_pb2 as w
from freenet import Store


class Integration(unittest.IsolatedAsyncioTestCase):
    async def test_grpc(self):
        with tempfile.TemporaryDirectory() as d:
            sock = d + "/api.sock"
            tags = {"tls": "t", "reality": "r"}
            uid = str(uuid.uuid4())
            cfg = {
                "api": {"tag": "api", "services": ["StatsService", "HandlerService"]},
                "stats": {},
                "inbounds": [
                    dict(
                        listen=sock + ",0600",
                        tag="api-in",
                        protocol="dokodemo-door",
                        settings=dict(address="127.0.0.1", network="unix", port=1),
                    )
                ]
                + [
                    dict(
                        listen="127.0.0.1",
                        port=19896 + i,
                        tag=t,
                        protocol="vless",
                        settings=dict(
                            decryption="none", clients=[dict(id=uid, email="legacy")]
                        ),
                    )
                    for i, t in enumerate(tags.values())
                ],
                "routing": dict(
                    rules=[dict(type="field", inboundTag=["api-in"], outboundTag="api")]
                ),
            }
            path = Path(d) / "x.json"
            path.write_text(json.dumps(cfg))
            p = subprocess.Popen(["xray", "run", "-c", path], stdout=subprocess.DEVNULL)
            s = Store(Path(d))
            try:
                await asyncio.sleep(0.5)
                self.assertIsNone(p.poll())
                s.db.execute("create table counters(k text primary key,n integer)")
                s.mutate(
                    dict(
                        op="create",
                        name="test",
                        quota=1,
                        slots=1,
                        profiles=list(tags),
                        title="test",
                        note="",
                    )
                )
                s.mutate(dict(op="device", id=1, name="A"))
                s.mutate(dict(op="invite", id=1, fmt="raw", strict=True))
                s.db.execute("update apps set status='active'")
                async with grpc.aio.insecure_channel("unix://" + sock) as ch:
                    for expected in [2, 1]:
                        await live.sync(s, ch, tags)
                        for tag in tags.values():
                            r = await ch.unary_unary(live.HANDLER + "GetInboundUsers")(
                                w.Tag(tag=tag).SerializeToString(), timeout=2
                            )
                            users = w.Users.FromString(r).users
                            self.assertEqual(len(users), expected)
                            self.assertIn("legacy", [x.email for x in users])
                        if expected == 2:
                            s.mutate(dict(op="revoke", id=1))
            finally:
                p.terminate()
                p.wait()
                s.db.close()


class Usage(unittest.IsolatedAsyncioTestCase):
    async def test_final_counter_after_device_removal(self):
        with tempfile.TemporaryDirectory() as d:
            s = Store(Path(d))
            self.addCleanup(s.db.close)
            s.db.execute("create table counters(k text primary key,n integer)")
            s.mutate(
                dict(
                    op="create",
                    name="test",
                    quota=1,
                    slots=1,
                    title="test",
                    note="",
                    profiles=["tls"],
                )
            )
            s.mutate(dict(op="device", id=1, name="test"))
            s.mutate(dict(op="invite", id=1, strict=True, fmt="base64"))
            s.db.execute("update apps set status='active'")
            uid = s.rows("select uid from apps")[0]["uid"]

            class Channel:
                def unary_unary(self, method):
                    async def call(payload, timeout):
                        if method.endswith("QueryStats"):
                            return w.Stats(
                                stat=[
                                    w.Stat(
                                        name=f"user>>>{uid}@fn>>>traffic>>>downlink",
                                        value=71 if not s.state()["apps"] else 32,
                                    )
                                ]
                            ).SerializeToString()
                        return w.Users().SerializeToString()

                    return call

            await live.sync(s, Channel(), {"tls": "t", "reality": "r"})
            self.assertTrue(s.monitor.report(1)["delivery"][0]["traffic"])
            s.mutate(dict(op="remove", id=1))
            for i in range(2):
                await live.sync(s, Channel(), {"tls": "t", "reality": "r"})
            self.assertEqual(s.state()["subs"][0]["down"], 71)
