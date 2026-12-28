import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from aiohttp.test_utils import TestClient, TestServer

from connections import parse
from freenet import Store, app
from test_freenet import CFG


class ConnectionTests(unittest.IsolatedAsyncioTestCase):
    async def test_privacy_and_mapping(self):
        with tempfile.TemporaryDirectory() as d:
            s = Store(Path(d))
            self.addCleanup(s.db.close)
            s.ready = True
            s.cfg = CFG
            s.mutate(
                dict(
                    op="create",
                    name="demo",
                    title="Demo",
                    quota=1,
                    slots=1,
                    note="",
                    profiles=["tls", "auto"],
                )
            )
            invite = s.mutate(
                dict(op="pair", id=1, name="Phone", fmt="json", strict=True)
            )
            token = invite["url"].split("/")[-1]
            headers = {
                "X-HWID": "test_device_001",
                "X-Forwarded-For": "192.0.2.55",
                "X-Device-Model": "iPhone",
            }
            s.fetch("demo", token, headers)
            s.mutate(dict(op="approve", id=1))
            s.fetch("demo", token, headers)
            uid = s.rows("select uid from apps")[0]["uid"]
            data = await s.connections.snapshot()
            first = data["events"][0]
            self.assertEqual(
                (first["target"], first["owner"], first["device"], first["ip"]),
                ("/freenet/demo/…", "demo", "Phone", "192.0.2.55"),
            )
            for secret in (token, uid, s.key, headers["X-HWID"]):
                self.assertNotIn(secret, json.dumps(data))
            async with TestClient(TestServer(app(s, True))) as client:
                h = {"Host": "127.0.0.1:19798"}
                action = {"op": "connections"}
                self.assertEqual(
                    (await client.post("/api", json=action, headers=h)).status, 401
                )
                h["Authorization"] = "Bearer " + s.key
                res = await client.post("/api", json=action, headers=h)
                self.assertEqual((await res.json())["events"], data["events"])
            async with TestClient(TestServer(app(s))) as client:
                self.assertEqual(
                    (await client.post("/api", json=action, headers=h)).status, 404
                )
            s.connections.ports = {"in-tls": ("tls", 443)}
            base = "2026/12/28 14:10:01.123456 from tcp:192.0.2.55:50902 accepted udp:example.org:53 [in-tls -> direct]"
            lines = [base + " email: " + uid + "@fn", base, base + " /secret?token=abc"]
            raw = b"\n".join(
                json.dumps(
                    {"MESSAGE": line, "__REALTIME_TIMESTAMP": "1710001234567000"}
                ).encode()
                for line in lines
            )
            with patch("connections.subprocess.run") as cmd:
                cmd.return_value.stdout = raw
                snapshot = await s.connections.snapshot()
            rows = [r for r in snapshot["events"] if r["kind"] == "tls"]
            self.assertEqual(len(rows), 2)
            self.assertEqual(
                (rows[0]["app"], rows[0]["proto"], rows[0]["target"]),
                (1, "UDP", "example.org:53"),
            )
            self.assertEqual(rows[1]["app"], 0)
            self.assertNotIn(uid, str(rows))
            self.assertIn("Автовыбор", rows[0]["profile"])
            s.mutate(dict(op="remove", id=1))
            self.assertIn("demo / Phone", s.state()["events"][0]["msg"])

    def test_ipv6(self):
        row = parse(
            {
                "MESSAGE": "from [2001:db8::2]:50000 accepted tcp:[2001:db8::3]:443 [r -> blocked]",
                "__REALTIME_TIMESTAMP": "1700000000000000",
            },
            {},
            {"r": ("reality", 3033)},
        )
        self.assertEqual(row["ip"], "2001:db8::2")
        self.assertEqual(row["route"], "blocked")
