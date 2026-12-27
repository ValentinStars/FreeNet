"""Private managed instance. Never edit or signal a system Xray."""

import asyncio
import json
import os
import re
import subprocess
import tempfile

from profiles import transports

API = "127.0.0.1:19800"


def desired(store):
    from time import time

    return [
        (r["uid"], r["sid"], transports(json.loads(r["profiles"])))
        for r in store.rows(
            """select uid,sid,profiles from apps a join devices d on a.did=d.id join subs s on s.id=d.sid
    where status='active' and enabled and until>? and up+down<quota order by a.id""",
            int(time()),
        )
    ]


def config(template, users):
    cfg = json.loads(template)
    assert_tags = set()
    for inbound in cfg["inbounds"]:
        t = inbound["tag"]
        if (
            t not in ("tls", "reality")
            or inbound["protocol"] != "vless"
            or t in assert_tags
        ):
            raise ValueError("inbounds")
        assert_tags.add(t)
        if inbound["settings"].get("clients"):
            raise ValueError("template clients must be empty")
        inbound["settings"]["clients"] = [
            dict(
                id=uid,
                email=uid + "@fn",
                flow="xtls-rprx-vision" if t == "reality" else "",
            )
            for uid, _, ts in users
            if t in ts
        ]
    if assert_tags != {"tls", "reality"}:
        raise ValueError("need tls + reality")
    cfg.update(
        api=dict(tag="fn-api", listen=API, services=["StatsService"]),
        stats={},
        policy={"levels": {"0": dict(statsUserUplink=True, statsUserDownlink=True)}},
        log={"loglevel": "none"},
    )
    return json.dumps(cfg)


def collect(store, users, stats, last):
    owners = {uid: sid for uid, sid, _ in users}
    changes = {}
    with store.db:
        for item in stats.get("stat", []):
            k = item["name"]
            match = re.fullmatch(
                r"user>>>([a-f0-9-]+)@fn>>>traffic>>>(uplink|downlink)", k
            )
            if not match or match[1] not in owners:
                continue
            value = int(item.get("value", 0))
            delta = value - last.get(k, 0)
            if delta > 0:
                col = "up" if match[2] == "uplink" else "down"
                store.db.execute(
                    f"update subs set {col}={col}+? where id=?",
                    (delta, owners[match[1]]),
                )
                changes[k] = value
    last.update(changes)


async def supervise(store):
    path = store.path / "server.json"
    if not path.exists():
        await asyncio.Event().wait()
    template = path.read_text()
    if not all(t in store.cfg for t in ["tls", "reality"]):
        raise ValueError("public.json missing")
    while True:
        users = desired(store)
        last = {}
        with tempfile.TemporaryDirectory(dir=store.path) as d:
            p = os.path.join(d, "runtime.json")
            with open(p, "w") as f:
                f.write(config(template, users))
            proc = await asyncio.create_subprocess_exec(
                "xray",
                "run",
                "-c",
                p,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            try:
                await asyncio.sleep(1)
                while True:
                    if proc.returncode is not None:
                        raise RuntimeError(
                            "Xray stopped. Check template and port availability"
                        )
                    cmd = await asyncio.create_subprocess_exec(
                        "xray",
                        "api",
                        "statsquery",
                        "--server=" + API,
                        "-t",
                        "2",
                        stdout=subprocess.PIPE,
                        stderr=subprocess.DEVNULL,
                    )
                    out, _ = await cmd.communicate()
                    if cmd.returncode:
                        raise RuntimeError("Stats unavailable")
                    collect(store, users, json.loads(out), last)
                    if desired(store) != users:
                        break
                    store.ready = True
                    await asyncio.sleep(10 if users else 30)
            finally:
                store.ready = False
                if proc.returncode is None:
                    proc.terminate()
                    await proc.wait()
