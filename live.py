"""Xray 26.3.27 gRPC adapter. Only reconcile FreeNet identities."""

import asyncio
import json
import re

import grpc

import wire_pb2 as w
from engine import desired

HANDLER = "/xray.app.proxyman.command.HandlerService/"
STATS = "/xray.app.stats.command.StatsService/"
PREFIX = "xray.app.proxyman.command."


def typed(name, obj):
    return w.Typed(type=name, value=obj.SerializeToString())


async def sync(s, channel, tags):
    async def call(path, obj, response=None):
        raw = await channel.unary_unary(path)(obj.SerializeToString(), timeout=3)
        return response.FromString(raw) if response else None

    stats = await call(
        STATS + "QueryStats", w.Query(pattern="@fn>>>traffic>>>"), w.Stats
    )
    with s.db:
        for item in stats.stat:
            m = re.fullmatch(
                "user>>>([a-f0-9-]{36})@fn>>>traffic>>>(uplink|downlink)", item.name
            )
            if not m:
                continue
            uid = m[1]
            col = "up" if m[2] == "uplink" else "down"
            row = s.db.execute(
                "select sid from apps a join devices d on a.did=d.id where uid=? union all select sid from retired where uid=?",
                (uid, uid),
            ).fetchone()
            if not row:
                continue
            old = s.db.execute(
                "select n from counters where k=?", (item.name,)
            ).fetchone()
            n = item.value
            delta = n - old[0] if old and n >= old[0] else n
            if delta > 0:
                s.db.execute(
                    """insert into delivery(app,traffic)
                    select id,unixepoch() from apps where uid=?
                    on conflict(app) do update set traffic=excluded.traffic
                    where delivery.traffic<excluded.traffic-30""",
                    (uid,),
                )
            if delta or old and old[0] != n:
                s.db.execute(
                    f"update subs set {col}={col}+? where id=?", (delta, row[0])
                )
                s.db.execute(
                    "insert or replace into counters values(?,?)", (item.name, n)
                )
        # Allow for late counters from streams still closing after revocation.
        s.db.execute("delete from retired where retired_at < unixepoch()-86400")
        s.db.execute("""delete from counters where substr(k,8,36) not in
        (select uid from apps union all select uid from retired)""")
    wanted = desired(s)
    for t in ("tls", "reality"):
        tag = tags[t]
        users = await call(HANDLER + "GetInboundUsers", w.Tag(tag=tag), w.Users)
        existing = {
            u.email for u in users.users if re.fullmatch("[a-f0-9-]{36}@fn", u.email)
        }
        target = {uid + "@fn" for uid, _, ts in wanted if t in ts}
        for email in existing - target:
            op = typed(PREFIX + "RemoveUserOperation", w.Remove(email=email))
            await call(HANDLER + "AlterInbound", w.Alter(tag=tag, operation=op))
        for email in target - existing:
            account = w.Vless(
                id=email.split("@")[0],
                flow=s.cfg.get(t, {}).get("params", {}).get("flow", ""),
                encryption="none",
            )
            op = typed(
                PREFIX + "AddUserOperation",
                w.Add(
                    user=w.User(
                        email=email, account=typed("xray.proxy.vless.Account", account)
                    )
                ),
            )
            await call(HANDLER + "AlterInbound", w.Alter(tag=tag, operation=op))
    return bool(wanted)


async def run(s):
    cfg = json.loads((s.path / "live.json").read_text())
    s.db.execute("create table if not exists counters(k text primary key,n integer)")
    async with grpc.aio.insecure_channel(
        "unix://" + cfg["socket"], options=[("grpc.max_reconnect_backoff_ms", 3000)]
    ) as channel:
        while True:
            s.changed.clear()
            try:
                active = await sync(s, channel, cfg["tags"])
                s.ready = not s.changed.is_set()
                interval = 10 if active else 60
            except grpc.RpcError as e:
                s.ready = False
                print("Xray RPC", e.code(), flush=True)
                interval = 5
            try:
                await asyncio.wait_for(s.changed.wait(), interval)
            except TimeoutError:
                pass
