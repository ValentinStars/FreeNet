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
                name="минер",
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
        self.assertEqual(
            (await self.c.get(link, headers=hw)).headers["X-FreeNet-Status"], "pending"
        )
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
        self.assertIn("total=217969590272", r.headers["subscription-userinfo"])
        self.assertEqual(len(await (await self.c.get(other)).json()), 5)
        for headers in ({}, {"X-HWID": "different123"}):
            self.assertEqual(
                (await self.c.get(link, headers=headers)).headers["X-FreeNet-Status"],
                "device",
            )
        self.assertNotIn(link.split("/")[-1], str(s.state()))
        self.assertNotIn(hw["X-HWID"], str(s.state()))
        s.mutate(dict(op="revoke", id=1))
        self.assertEqual(
            (await self.c.get(link, headers=hw)).headers["X-FreeNet-Status"], "invalid"
        )
        self.assertEqual(len(desired(s)), 1)

    async def test_limits(self):
        link, h = await self.enroll()
        users = desired(self.s)
        last = {}
        for n in (12, 12, 217969590272):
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
        self.assertEqual(self.s.state()["subs"][0]["down"], 217969590272)
        self.assertFalse(desired(self.s))
        self.assertEqual(
            (await self.c.get(link, headers=h)).headers["X-FreeNet-Status"], "quota"
        )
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
        self.assertEqual(
            (await self.c.get(link)).headers["X-FreeNet-Status"], "expired"
        )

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
        response = s.fetch("минер", link.split("/")[-1], h)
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

    async def test_existing_quota_and_format(self):
        link, h = await self.enroll()
        db = self.s.db
        with db:
            db.execute("update subs set quota=203000000000,up=1234,down=987")
            db.execute("pragma user_version=0")
        before = self.s.state()["subs"][0]
        for i in range(2):
            s = Store(self.s.path)
            self.addCleanup(s.db.close)
            s.cfg = CFG
            s.ready = True
            s.mutate(dict(op="format", id=1, fmt="json"))
            sub = s.state()["subs"][0]
            self.assertEqual(sub["quota"], 203 * 1024**3)
            for name in ("up", "down", "until"):
                self.assertEqual(sub[name], before[name])
            res = s.fetch("минер", link.split("/")[-1], h)
            self.assertEqual(len(json.loads(res.text)), 5)
            self.assertEqual(s.export(1, "subscription").split(".org")[1], link)
            self.assertIn("total=217969590272", res.headers["subscription-userinfo"])

    async def test_pair_atomic(self):
        s = self.s
        s.mutate(dict(op="remove", id=1))
        with self.assertRaises(ValueError):
            s.mutate(dict(op="pair", id=1, name="Телефон", strict=True, fmt="invalid"))
        self.assertEqual(s.state()["devices"], [])
        r = s.mutate(dict(op="pair", id=1, name="Телефон", strict=True, fmt="json"))
        self.assertTrue(r["qr"])
        self.assertEqual(len(s.state()["devices"]), 1)
        self.assertEqual(len(s.state()["apps"]), 1)

    async def test_forkray_first_request(self):
        import asyncio
        import base64

        s = self.s
        invite = s.mutate(dict(op="invite", id=1, fmt="auto", strict="auto"))
        path = invite["url"].split(".org")[1]
        async with TestClient(TestServer(app(s))) as client:

            async def request():
                return await client.get(path, headers={"User-Agent": "v2rayNG/2.4.6"})

            task = asyncio.create_task(request())
            for _ in range(30):
                await asyncio.sleep(0.01)
                if s.state()["apps"][0]["status"] == "pending":
                    break
            row = s.state()["apps"][0]
            self.assertEqual(
                (row["status"], row["strict"], row["fmt"]), ("pending", 2, "base64")
            )
            self.assertFalse(desired(s))
            with self.assertRaises(ValueError):
                s.mutate(dict(op="approve", id=row["id"]))
            s.mutate(dict(op="approve", id=row["id"], allowToken=True))
            s.changed.clear()
            pending = await asyncio.wait_for(task, 3)
            self.assertEqual(pending.headers["X-FreeNet-Status"], "pending")
            response = await request()
            self.assertEqual(response.status, 200)
            self.assertEqual(
                len(base64.b64decode(await response.text()).splitlines()), 2
            )
            self.assertEqual(s.state()["apps"][0]["strict"], 0)
            s.mutate(dict(op="revoke", id=row["id"]))
            self.assertEqual((await request()).headers["X-FreeNet-Status"], "invalid")

    async def test_auto_preserves_hwid(self):
        s = self.s
        invite = s.mutate(dict(op="invite", id=1, fmt="auto", strict="auto"))
        path = invite["url"].split(".org")[1]
        h = {"User-Agent": "v2RayTun/Android", "X-HWID": "device123456"}
        self.assertEqual(
            (await self.c.get(path, headers=h)).headers["X-FreeNet-Status"], "pending"
        )
        row = s.state()["apps"][0]
        self.assertEqual((row["strict"], row["fmt"]), (1, "json"))
        s.mutate(dict(op="approve", id=row["id"], allowToken=True))
        self.assertEqual((await self.c.get(path)).headers["X-FreeNet-Status"], "device")
        self.assertEqual(len(await (await self.c.get(path, headers=h)).json()), 5)

    async def test_strict_no_downgrade(self):
        s = self.s
        invite = s.mutate(dict(op="invite", id=1, fmt="auto", strict=True))
        path = invite["url"].split(".org")[1]
        self.assertEqual(
            (await self.c.get(path, headers={"User-Agent": "v2rayNG/2.4"})).headers[
                "X-FreeNet-Status"
            ],
            "hwid",
        )
        self.assertEqual(s.state()["apps"][0]["status"], "new")

    async def test_link_previews_never_claim_or_read_subscription(self):
        s = self.s
        inv = s.mutate(dict(op="invite", id=1, strict="auto", fmt="auto"))
        path = inv["url"].split(".org")[1]
        previews = [
            {"User-Agent": "CheckHost (https://check-host.net/)"},
            {"User-Agent": "CHECK-HOST/1.0", "X-HWID": "example123"},
            {"User-Agent": "TelegramBot (like TwitterBot)"},
            {"User-Agent": "Discordbot/2.0"},
            {"User-Agent": "Slackbot-LinkExpanding 1.0"},
            {"Sec-Purpose": "prefetch"},
        ]
        before = s.state()
        for headers in previews:
            self.assertEqual((await self.c.get(path, headers=headers)).status, 404)
        self.assertEqual(s.state(), before)
        self.assertEqual(
            (await self.c.get(path, headers={"User-Agent": "v2rayNG/2.4"})).headers[
                "X-FreeNet-Status"
            ],
            "pending",
        )
        s.mutate(dict(op="approve", id=inv["appId"], allowToken=True))
        self.assertEqual((await self.c.get(path, headers=previews[0])).status, 404)
        self.assertEqual(
            (await self.c.get(path, headers={"User-Agent": "v2rayNG/2.4"})).status, 200
        )

    async def test_quarantine_old_checkhost_request(self):
        s = self.s
        inv = s.mutate(dict(op="invite", id=1, strict="auto", fmt="auto"))
        path = inv["url"].split(".org")[1]
        with s.db:
            s.db.execute(
                "update apps set status='pending',ua='CheckHost (https://check-host.net/)' where id=?",
                (inv["appId"],),
            )
        self.assertEqual(s.state()["apps"][0]["status"], "quarantined")
        with self.assertRaises(ValueError):
            s.mutate(dict(op="approve", id=inv["appId"], allowToken=True))
        with self.assertRaises(ValueError):
            s.export(inv["appId"], "subscription")
        res = await self.c.get(path, headers={"User-Agent": "v2rayNG/2.4"})
        self.assertEqual(res.headers["X-FreeNet-Status"], "invalid")

    async def test_edit_same_url(self):
        import base64
        from datetime import datetime

        from freenet import TZ

        s = self.s
        path, h = await self.enroll("json")
        original = desired(s)[0][0]
        with s.db:
            s.db.execute("update subs set up=987,down=45")
        edit = dict(
            op="edit",
            id=1,
            quota="253.5",
            slots=2,
            title="Новое название",
            alias="Телефон друга",
            note="Заметка",
            refresh="6",
            profiles=["tls", "split_tls"],
            expires="2038-02-01T12:45",
            days=7,
        )
        s.mutate(edit)
        expected = int(datetime(2038, 2, 8, 12, 45, tzinfo=TZ).timestamp())
        r = await self.c.get(path, headers=h)
        self.assertEqual(r.status, 200)
        self.assertEqual(len(await r.json()), 2)
        self.assertEqual(
            r.headers["subscription-userinfo"],
            f"upload=987; download=45; total={int(253.5 * 2**30)}; expire={expected}",
        )
        self.assertEqual(r.headers["profile-update-interval"], "6")
        for key, f in [("profile-title", "title"), ("announce", "note")]:
            self.assertEqual(base64.b64decode(r.headers[key][7:]).decode(), edit[f])
        self.assertEqual(original, desired(s)[0][0])
        self.assertTrue(s.export(1, "subscription").endswith(path))
        with self.assertRaises(ValueError):
            s.mutate(dict(edit, refresh=0, quota=1))
        self.assertEqual(s.state()["subs"][0]["quota"], 253.5 * 2**30)

    async def test_status_cards(self):
        import base64
        from urllib.parse import unquote

        s = self.s
        for fmt in ["raw", "json", "base64"]:
            inv = s.mutate(dict(op="invite", id=1, fmt=fmt, strict="auto"))
            path = inv["url"].split(".org")[1]
            browser = await self.c.get(path, headers={"Sec-Fetch-Mode": "navigate"})
            self.assertEqual(browser.content_type, "text/html")
            self.assertEqual(s.state()["apps"][-1]["status"], "new")
            for _ in range(2):
                r = await self.c.get(path, headers={"X-HWID": "phone123"})
                self.assertEqual(r.status, 200)
                self.assertEqual(r.headers["X-FreeNet-Status"], "pending")
                self.assertNotIn("subscription-userinfo", r.headers)
                self.assertEqual(
                    base64.b64decode(r.headers["profile-title"][7:]).decode(),
                    "Валентикас Вепене",
                )
                content = await r.text()
                if fmt == "json":
                    profile = json.loads(content)[0]
                    self.assertEqual(profile["outbounds"][0]["protocol"], "blackhole")
                    text = profile["remarks"]
                else:
                    text = unquote(
                        base64.b64decode(content).decode()
                        if fmt == "base64"
                        else content
                    )
                    self.assertIn("@status.invalid:", text)
                self.assertIn("Дождитесь подтверждения", text)
            self.assertFalse(desired(s))
            other = await self.c.get(path, headers={"X-HWID": "phone456"})
            self.assertEqual(other.headers["X-FreeNet-Status"], "device")
            s.mutate(dict(op="approve", id=inv["appId"]))
            active = await self.c.get(path, headers={"X-HWID": "phone123"})
            self.assertIn("subscription-userinfo", active.headers)
            s.mutate(dict(op="revoke", id=inv["appId"]))
        for path in ["/freenet", "/freenet/", "/freenet/минер", "/freenet/нет/"]:
            r = await self.c.get(path)
            self.assertEqual(r.headers["X-FreeNet-Status"], "missing")
            self.assertNotIn("subscription-userinfo", r.headers)

    def test_legacy_audit_display(self):
        for separator in (*map(chr, (183, 8226, 8901, 8212)), "-" * 2):
            self.s.log("invite " + separator + " №1")
            self.assertEqual(self.s.state()["events"][0]["msg"], "invite №1")

    async def test_incy_desktop_subscription(self):
        import base64

        s = self.s
        inv = s.mutate(dict(op="invite", id=1, fmt="auto", strict="auto"))
        path = inv["url"].split(".org")[1]
        h = {
            "User-Agent": "INCY/3.9.11/windows 11 Dalvik/21.0.12+8-LTS",
            "X-HWID": "desktop123",
        }
        pending = await self.c.get(path, headers=h)
        (profile,) = await pending.json()
        self.assertEqual(profile["inbounds"], [])
        self.assertEqual([o["protocol"] for o in profile["outbounds"]], ["blackhole"])
        self.assertIn("Дождитесь", profile["remarks"])
        self.assertFalse(desired(s))
        s.mutate(dict(op="approve", id=inv["appId"]))
        response = await self.c.get(path, headers=h)
        self.assertEqual(
            base64.b64decode(response.headers["profile-description"][7:]).decode(),
            "Тест",
        )
        items = await response.json()
        self.assertEqual(len(items), 5)
        self.assertTrue(all("inbounds" in i and "outbounds" in i for i in items))
        mismatch = await self.c.get(path, headers={**h, "X-HWID": "another456"})
        self.assertEqual(mismatch.headers["X-FreeNet-Status"], "device")
        self.assertEqual(
            (await mismatch.json())[0]["outbounds"][0]["protocol"], "blackhole"
        )
        s.mutate(dict(op="format", id=inv["appId"], fmt="base64"))
        plain = await self.c.get(path, headers=h)
        self.assertEqual(len(base64.b64decode(await plain.text()).splitlines()), 2)
