"""Bounded, read-only view of Xray access records and subscription requests."""

import asyncio
import ipaddress
import json
import re
import subprocess
import time
from collections import deque

from profiles import NAMES, transports

ACCESS = re.compile(
    r"^(?:\d{4}/\d\d/\d\d \d\d:\d\d:\d\d(?:\.\d+)? )?from (?:tcp:|udp:)?"
    r"(?P<source>[\da-fA-F.:\[\]]{2,48}):(?P<port>\d{1,5}) accepted "
    r"(?P<net>tcp|udp):(?P<dest>[a-zA-Z0-9_.:\[\]-]{1,255}:\d{1,5}) "
    r"\[(?P<entry>[\w.-]{1,60}) (?:->|>>) (?P<exit>[\w.-]{1,60})\]"
    r"(?: email: (?P<email>[^\s]{1,128}))?\s*$"
)


def clean(s):
    return "".join(c for c in s if c.isprintable())[:90]


def address(value):
    try:
        return str(ipaddress.ip_address(value.strip("[]")))
    except ValueError:
        return ""


def identity(a):
    if not a:
        return dict(owner="Не определён", device="Без метки", app=0, model="")
    return dict(
        owner=clean(a["owner"]),
        device=clean(a["device"]),
        app=a["id"],
        model=clean(a["model"]),
    )


def parse(row, users, ports):
    line = row.get("MESSAGE")
    if not isinstance(line, str) or len(line) > 1024:
        return
    m = ACCESS.fullmatch(line)
    if not m or m["entry"] not in ports:
        return
    src = address(m["source"])
    if not src:
        return
    kind, port = ports[m["entry"]]
    a = users.get(m["email"])
    choices = a["choices"][kind] if a else []
    return dict(
        **identity(a),
        time=int(row["__REALTIME_TIMESTAMP"]) // 1000,
        ip=src,
        srcPort=m["port"],
        target=m["dest"],
        proto=m["net"].upper(),
        entry=f"VLESS {kind.upper()} {port}",
        route=m["exit"],
        status="Блокировка" if m["exit"] == "blocked" else "Принято",
        profile=" / ".join(choices) or "Нет данных",
        kind=kind,
    )


def journal(users, ports):
    try:
        proc = subprocess.run(
            [
                "journalctl",
                "_SYSTEMD_UNIT=xray.service",
                "--no-pager",
                "--quiet",
                "--output=json",
                "--output-fields=MESSAGE",
                "--reverse",
                "--lines=800",
                "--since=24 hours ago",
            ],
            timeout=4,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            check=True,
        )
    except (OSError, subprocess.SubprocessError):
        return [], "Журнал Xray недоступен. Проверьте права на systemd-journal."
    items = []
    for line in proc.stdout.splitlines():
        try:
            item = parse(json.loads(line), users, ports)
            if item:
                items.append(item)
        except (ValueError, KeyError, TypeError, AttributeError):
            continue
    return (
        items,
        "" if items else "Нет записей Xray за сутки или нет доступа к журналу.",
    )


class Connections:
    def __init__(self, store):
        self.store = store
        self.requests = deque(maxlen=150)
        self.lock = asyncio.Lock()
        self.updated = -1e9
        self.cached = []
        self.warning = ""
        self.ports = {}
        config = store.path / "live.json"
        if config.exists():
            tags = json.loads(config.read_text())["tags"]
            self.ports = {
                tags[k]: (k, store.cfg[k]["port"]) for k in ("tls", "reality")
            }

    def request(self, a, h, status, fmt):
        # Only a validated subscription gets an entry. Never save the URL or device proof.
        self.requests.appendleft(
            dict(
                time=int(time.time() * 1000),
                ip=address(h.get("X-Forwarded-For", "")),
                srcPort="",
                target="/freenet/" + a["name"] + "/…",
                proto="HTTPS",
                entry="FreeNet",
                route="Подписка",
                status=status,
                profile=fmt.upper(),
                kind="sub",
                app=a["id"],
            )
        )

    async def snapshot(self):
        users = {}
        by_id = {}
        for a in self.store.rows("""select a.uid,a.id,a.model,d.name device,
             coalesce(nullif(s.alias,''),s.name) owner,s.profiles,a.fmt
             from apps a join devices d on a.did=d.id join subs s on d.sid=s.id"""):
            names = json.loads(a["profiles"])
            a["choices"] = {
                k: [
                    NAMES[n]
                    for n in names
                    if k in transports([n])
                    and (a["fmt"] in ("json", "auto") or n in ("tls", "reality"))
                ]
                for k in ("tls", "reality")
            }
            users[a["uid"] + "@fn"] = a
            by_id[a["id"]] = a
        async with self.lock:
            if self.ports and time.monotonic() - self.updated >= 4:
                self.cached, self.warning = await asyncio.to_thread(
                    journal, users, self.ports
                )
                self.updated = time.monotonic()
        cutoff = int((time.time() - 86400) * 1000)
        requests = [
            {**r, **identity(by_id.get(r["app"]))}
            for r in self.requests
            if r["time"] >= cutoff
        ]
        return dict(
            events=sorted(
                self.cached + requests, key=lambda e: e["time"], reverse=True
            ),
            warning=self.warning
            if self.ports
            else "Журнал Xray доступен в режиме live.",
        )

    async def send(self, reader, writer):
        # Private Unix socket under the owner's 0700 data directory. No commands accepted.
        try:
            data = await self.snapshot()
            writer.write(json.dumps(data, ensure_ascii=False).encode())
            await asyncio.wait_for(writer.drain(), 5)
        except (TimeoutError, ConnectionError):
            pass
        finally:
            writer.close()
