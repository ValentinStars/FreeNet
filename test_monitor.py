import asyncio
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from aiohttp.test_utils import TestClient, TestServer

from freenet import Store, app
from monitor import DAY, parse, sample
from test_freenet import CFG


class TestMonitor(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path = Path(temp.name)
        (path / "public.json").write_text(json.dumps(CFG))
        self.s = Store(path)
        self.addCleanup(self.s.db.close)
        self.m = self.s.monitor

    def test_regions(self):
        rows = parse(
            "https",
            [
                dict(
                    probe=dict(city="City", country="DE"),
                    result=dict(
                        status="finished",
                        statusCode=200,
                        headers={"X-FreeNet-Status": "missing"},
                        timings={"total": 135},
                    ),
                ),
                dict(
                    probe=dict(country="RU"),
                    result=dict(status="finished", statusCode=200, headers={}),
                ),
            ],
        )
        self.assertEqual([i["ok"] for i in rows], [False, None, True])
        self.assertEqual(rows[-1]["ms"], 135)
        rows = parse(
            "tcp",
            [
                dict(
                    probe=dict(country="KZ"),
                    result=dict(status="finished", stats=dict(total=1, rcv=0)),
                )
            ],
        )
        self.assertEqual([i["ok"] for i in rows], [None, False, None])

    def test_history(self):
        now = int(time.time())
        for age, ok in [
            (31 * DAY, True),
            (2 * DAY, True),
            (300, True),
            (200, None),
            (100, False),
        ]:
            self.m.save(now - age, [sample("RU", "tcp", ok, "check", 42)])
        self.assertEqual(
            self.s.db.execute("select count(*) from checks").fetchone()[0], 4
        )
        row = self.m.report(1)["rows"][0]
        self.assertEqual(
            (row["n"], row["passed"], row["missing"], row["latest"]["ok"]), (2, 1, 1, 0)
        )
        self.assertEqual(self.m.report(7)["rows"][0]["n"], 3)
        with self.assertRaises(ValueError):
            self.m.report(999)

    async def test_private_api(self):
        self.assertFalse(self.m.external)
        h = {"Host": "127.0.0.1:19798"}
        async with TestClient(TestServer(app(self.s, True))) as c:
            op = dict(op="monitor", run=True)
            self.assertEqual((await c.post("/api", headers=h, json=op)).status, 401)
            h["Authorization"] = "Bearer " + self.s.key
            self.assertTrue(
                (await (await c.post("/api", headers=h, json=op)).json())["running"]
            )
            self.assertEqual((await c.post("/api", headers=h, json=op)).status, 400)
        async with TestClient(TestServer(app(self.s))) as c:
            self.assertEqual((await c.post("/api", headers=h, json=op)).status, 404)

    async def test_provider_error(self):
        self.m.external = True
        with (
            patch(
                "monitor.local",
                new=AsyncMock(return_value=[sample("local", "tcp", True, "test")]),
            ),
            patch("monitor.regional", new=AsyncMock(side_effect=TimeoutError)),
        ):
            await self.m.collect()
        report = self.m.report(1)
        self.assertEqual(len(report["rows"]), 7)
        self.assertEqual(sum(r["missing"] for r in report["rows"]), 6)
        with self.assertRaises(ValueError):
            self.m.request()

    def test_delivery(self):
        s = self.s
        s.ready = True
        s.mutate(
            dict(
                op="create",
                name="demo",
                quota=203,
                slots=1,
                profiles=["tls"],
                title="Demo",
                note="test",
            )
        )
        inv = s.mutate(dict(op="pair", id=1, fmt="raw", strict=True, name="mobile"))
        token = inv["url"].split("/")[-1]
        h = {"X-HWID": "demo12345"}
        s.fetch("demo", token, h)
        s.mutate(dict(op="approve", id=inv["appId"]))
        s.fetch("demo", token, {"X-HWID": "different123"})
        self.assertFalse(self.m.report(1)["delivery"][0]["sent"])
        s.fetch("demo", token, h)
        delivery = self.m.report(1)["delivery"][0]
        self.assertTrue(delivery["mismatch"] and delivery["sent"])
        for private in [token, h["X-HWID"], "different123", s.key]:
            self.assertNotIn(private, str(delivery))
        s.mutate(dict(op="revoke", id=inv["appId"]))
        self.assertEqual(s.db.execute("select count(*) from delivery").fetchone()[0], 0)

    async def test_schedule(self):
        started = asyncio.Event()

        async def collect():
            self.m.save(int(time.time()), [sample("local", "dns", True, "test")])
            started.set()

        with patch.object(self.m, "collect", side_effect=collect) as mocked:
            worker = asyncio.create_task(self.m.run())
            try:
                await asyncio.wait_for(started.wait(), 6)
                await asyncio.sleep(0.05)
                self.assertEqual(mocked.await_count, 1)
                report = self.m.report(1)
                self.assertEqual(report["next"] - report["last"], 900)
            finally:
                worker.cancel()
                await asyncio.gather(worker, return_exceptions=True)
