import json
import shutil
import subprocess
import tempfile
import unittest
import uuid
from pathlib import Path

from aiohttp.test_utils import TestClient, TestServer

from engine import collect, desired
from freenet import NAMES, Store, app
from profiles import render

CFG = {
    "host": "example.org",
    "tls": {
        "port": 443,
        "params": {
            "sni": "example.org",
            "type": "tcp",
            "security": "tls",
            "encryption": "none",
        },
    },
    "reality": {
        "port": 3033,
        "params": {
            "sni": "example.org",
            "pbk": "qpcU0qFd3qcIt9o0nMFU-viS9_uu8sxY72iKkDeSHhE",
            "sid": "aabbccdd",
            "flow": "xtls-rprx-vision",
            "security": "reality",
            "encryption": "none",
            "type": "tcp",
        },
    },
}


class TestPanel(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        s = self.s = Store(Path(temp.name))
        self.addCleanup(s.db.close)
        s.cfg = CFG
        s.ready = True
        self.c = TestClient(TestServer(app(s)))
        await self.c.start_server()
        self.addAsyncCleanup(self.c.close)
        s.mutate(
            dict(
                op="create",
                name="пилот",
                quota=203,
                slots=1,
                profiles=list(NAMES),
                title="Валентикас Вепене",
                note="Тест",
            )
        )
        s.mutate(dict(op="device", id=1, name="Телефон"))

    async def enroll(self, fmt="base64", strict=True):
        link = self.s.mutate(dict(op="invite", id=1, fmt=fmt, strict=strict))[
            "url"
        ].split(".org")[1]
        hw = {"X-HWID": "abcdef123456"}
        self.assertEqual((await self.c.get(link, headers=hw)).status, 403)
        i = self.s.state()["apps"][-1]["id"]
        self.s.mutate(dict(op="approve", id=i))
        return link, hw

    async def test_two_apps(self):
        s = self.s
        link, hw = await self.enroll()
        other, _ = await self.enroll("json", False)
        self.assertEqual(len(desired(s)), 2)
        self.assertEqual(len(set(t[0] for t in desired(s))), 2)
        with self.assertRaises(ValueError):
            s.mutate(dict(op="device", id=1, name="B"))
        r = await self.c.get(link, headers=hw)
        self.assertEqual(r.status, 200)
        self.assertIn("total=203000000000", r.headers["subscription-userinfo"])
        self.assertEqual(len(await (await self.c.get(other)).json()), 5)
        for headers in ({}, {"X-HWID": "different123"}):
            self.assertEqual((await self.c.get(link, headers=headers)).status, 403)
        self.assertNotIn(link.split("/")[-1], str(s.state()))
        self.assertNotIn(hw["X-HWID"], str(s.state()))
        s.mutate(dict(op="revoke", id=1))
        self.assertEqual((await self.c.get(link, headers=hw)).status, 404)
        self.assertEqual(len(desired(s)), 1)

    async def test_limits(self):
        link, h = await self.enroll()
        users = desired(self.s)
        last = {}
        for n in (12, 12, 203000000000):
            collect(
                self.s,
                users,
                {
                    "stat": [
                        {
                            "name": f"user>>>{users[0][0]}@fn>>>traffic>>>downlink",
                            "value": str(n),
                        }
                    ]
                },
                last,
            )
        self.s.mutate(dict(op="renew", id=1))
        self.assertEqual(self.s.state()["subs"][0]["down"], 203000000000)
        self.assertFalse(desired(self.s))
        self.assertEqual((await self.c.get(link, headers=h)).status, 404)
        self.s.mutate(dict(op="reset", id=1))
        self.assertTrue(desired(self.s))
        self.s.db.execute("update subs set until=0")
        self.assertFalse(desired(self.s))

    async def test_admin(self):
        self.assertEqual((await self.c.get("/api")).status, 404)
        async with TestClient(TestServer(app(self.s, True))) as c:
            h = {"Host": "127.0.0.1:19798"}
            self.assertEqual((await c.get("/api", headers=h)).status, 401)
            h["Authorization"] = "Bearer " + self.s.key
            self.assertEqual((await c.get("/api", headers=h)).status, 200)
            h["Origin"] = "https://example.org"
            self.assertEqual(
                (await c.post("/api", headers=h, json=dict(op="reset", id=1))).status,
                401,
            )

    async def test_expired(self):
        link = self.s.mutate(dict(op="invite", id=1, fmt="raw", strict=False))[
            "url"
        ].split(".org")[1]
        self.s.db.execute("update apps set deadline=0")
        self.assertEqual((await self.c.get(link)).status, 410)

    @unittest.skipUnless(shutil.which("xray"), "Xray required")
    def test_json(self):
        for profile in json.loads(render(CFG, str(uuid.uuid4()), list(NAMES), "json")):
            p = subprocess.run(
                ["xray", "run", "-test", "-format", "json", "-c", "stdin:"],
                input=json.dumps(profile),
                text=True,
                capture_output=True,
            )
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)

    async def test_reopen_db_and_reuse_token(self):
        link, h = await self.enroll()
        s = Store(self.s.path)
        self.addCleanup(s.db.close)
        s.cfg = CFG
        s.ready = True
        response = s.fetch("пилот", link.split("/")[-1], h)
        self.assertEqual(response.status, 200)
        self.assertEqual(desired(self.s), desired(s))

    async def test_inactive_no_invite(self):
        self.s.mutate(dict(op="toggle", id=1))
        with self.assertRaises(ValueError):
            self.s.mutate(dict(op="invite", id=1, fmt="base64", strict=True))

    async def test_export_only_approved_and_allowed(self):
        s = self.s
        invite = s.mutate(dict(op="invite", id=1, fmt="base64", strict=True))
        app_id = invite["appId"]
        self.assertEqual(s.export(app_id, "subscription"), invite["url"])
        with self.assertRaises(ValueError):
            s.export(app_id, "tls")
        await self.c.get(
            invite["url"].split(".org")[1], headers={"X-HWID": "testphone123"}
        )
        s.mutate(dict(op="approve", id=app_id))
        s.mutate(
            dict(
                op="edit",
                id=1,
                quota=203,
                slots=1,
                profiles=["tls"],
                title="test",
                note="",
            )
        )
        self.assertTrue(s.export(app_id, "tls").startswith("vless://"))
        with self.assertRaises(ValueError):
            s.export(app_id, "reality")
        s.mutate(dict(op="revoke", id=app_id))
        with self.assertRaises(ValueError):
            s.export(app_id, "subscription")

    async def test_qr_roundtrip(self):
        import base64

        from freenet import qr_svg

        link, _ = await self.enroll()
        reopened = Store(self.s.path)
        self.addCleanup(reopened.db.close)
        reopened.cfg = CFG
        reopened.ready = True
        self.assertEqual(reopened.export(1, "subscription").split(".org")[1], link)
        for name in ["subscription", *NAMES]:
            text = reopened.export(1, name)
            svg = base64.b64decode(qr_svg(text))
            self.assertIn(b"<svg", svg)
            if shutil.which("rsvg-convert") and shutil.which("ZXingReader"):
                import re

                modules = int(re.search(rb'width="(\d+)mm"', svg)[1])
                png = subprocess.run(
                    ["rsvg-convert", "-b", "white", "-w", str(modules * 7)],
                    input=svg,
                    capture_output=True,
                    check=True,
                ).stdout
                with tempfile.NamedTemporaryFile(suffix=".png") as file:
                    file.write(png)
                    file.flush()
                    result = subprocess.run(
                        ["ZXingReader", "-bytes", "-formats", "QRCode", file.name],
                        capture_output=True,
                        check=True,
                    )
                self.assertTrue(result.stdout.rstrip(b"\n") == text.encode(), name)
