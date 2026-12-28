"""Fixed-target, opt-in measurements. Never forward request paths or client data."""

import asyncio
import logging
import re
import socket
import ssl
import time

import aiohttp

API = "https://api.globalping.io/v1/measurements"
COUNTRIES = ("RU", "KZ", "DE")
PERIOD = 900
DAY = 86400


def sample(zone, kind, ok, detail, ms=None, city=""):
    return dict(zone=zone, kind=kind, ok=ok, detail=detail, ms=ms, city=city)


def parse(kind, results):
    rows = {z: sample(z, kind, None, "Нет точки измерения") for z in COUNTRIES}
    for item in results:
        p = item["probe"]
        z = p["country"]
        if z not in rows:
            continue
        r = item["result"]
        city = p.get("city", "")[:64]
        ms = None
        ok = None
        detail = "Нет результата"
        if r.get("status") == "finished":
            if kind == "https":
                status = r.get("statusCode")
                if status:
                    ok = status == 200
                    ms = r.get("timings", {}).get("total")
                    detail = f"HTTP {status}"
                    headers = {k.lower(): v for k, v in r.get("headers", {}).items()}
                    if ok and headers.get("x-freenet-status") != "missing":
                        ok = False
                        detail = "HTTP 200 без заголовка FreeNet"
                    t = r.get("timings", {})
                    if all(k in t for k in ("dns", "tcp", "tls")):
                        detail += (
                            f" / DNS {t['dns']} / TCP {t['tcp']} / TLS {t['tls']} мс"
                        )
                else:
                    ok = False
                    detail = "Нет ответа HTTPS"
            elif r.get("stats", {}).get("total"):
                ok = r["stats"]["rcv"] > 0
                detail = "TCP ответ" if ok else "Нет ответа TCP"
                if ok:
                    ms = r["stats"].get("avg")
        elif r.get("status") == "failed":
            raw = str(r.get("rawOutput", "")).lower()
            for hint, reason in (
                ("enotfound", "Ошибка DNS"),
                ("econnrefused", "Соединение отклонено"),
                ("timeout", "Таймаут"),
                ("etimedout", "Таймаут"),
                ("certificate", "Ошибка сертификата"),
            ):
                if hint in raw:
                    ok = False
                    detail = reason
                    break
        rows[z] = sample(z, kind, ok, detail, ms, city)
    return list(rows.values())


async def regional(session, host, kind, port):
    https = kind == "https"
    options = (
        dict(protocol="HTTPS", port=port, request=dict(method="GET", path="/freenet/"))
        if https
        else dict(protocol="TCP", port=port, packets=1)
    )
    body = dict(
        type="http" if https else "ping",
        target=host,
        locations=[dict(country=z, limit=1) for z in COUNTRIES],
        measurementOptions=options,
    )
    reason = "Globalping недоступен"
    try:
        async with asyncio.timeout(40):
            async with session.post(API, json=body, allow_redirects=False) as r:
                if r.status >= 400:
                    reason = f"Globalping HTTP {r.status}"
                r.raise_for_status()
                mid = (await r.json())["id"]
                if not re.fullmatch("[a-zA-Z0-9_-]{1,100}", mid):
                    raise ValueError
            for delay in (2, 2, 3, 4, 5, 6, 7):
                await asyncio.sleep(delay)
                async with session.get(API + "/" + mid, allow_redirects=False) as r:
                    r.raise_for_status()
                    obj = await r.json()
                if obj["status"] != "in-progress":
                    return parse(kind, obj["results"])
    except (
        aiohttp.ClientError,
        TimeoutError,
        KeyError,
        ValueError,
        TypeError,
        AttributeError,
    ):
        pass
    return [sample(z, kind, None, reason) for z in COUNTRIES]


async def local(host, tls, second, ready):
    rows = [
        sample(
            "local", "engine", ready, "Синхронизация Xray" if ready else "Xray не готов"
        )
    ]

    async def step(kind, fn):
        start = time.monotonic()
        try:
            detail = await asyncio.wait_for(fn(), 5)
            rows.append(
                sample(
                    "local",
                    kind,
                    True,
                    detail,
                    round((time.monotonic() - start) * 1000, 1),
                )
            )
        except (
            OSError,
            ValueError,
            asyncio.IncompleteReadError,
            asyncio.LimitOverrunError,
        ) as e:
            reason = (
                "Таймаут"
                if isinstance(e, TimeoutError)
                else "Сертификат не прошёл проверку"
                if isinstance(e, ssl.SSLCertVerificationError)
                else "Соединение отклонено"
                if isinstance(e, ConnectionRefusedError)
                else "Ошибка DNS"
                if isinstance(e, socket.gaierror)
                else "Неожиданный ответ"
                if isinstance(e, ValueError)
                else "Ошибка соединения"
            )
            rows.append(sample("local", kind, False, reason))

    async def dns():
        ips = await asyncio.get_running_loop().getaddrinfo(
            host, tls, type=socket.SOCK_STREAM
        )
        return f"Адресов DNS: {len(set(i[4][0] for i in ips))}"

    async def tcp():
        _, w = await asyncio.open_connection("127.0.0.1", second)
        w.close()
        return "TCP на сервере"

    async def https():
        r, w = await asyncio.open_connection(
            "127.0.0.1", tls, ssl=ssl.create_default_context(), server_hostname=host
        )
        try:
            cert = w.get_extra_info("ssl_object").getpeercert()
            days = int(
                (ssl.cert_time_to_seconds(cert["notAfter"]) - time.time()) // DAY
            )
            rows.append(
                sample(
                    "local",
                    "cert",
                    True,
                    f"Сертификат действителен, осталось дней: {days}",
                )
            )
            w.write(
                f"GET /freenet/ HTTP/1.1\r\nHost: {host}\r\nConnection: close\r\n\r\n".encode(
                    "ascii"
                )
            )
            await w.drain()
            head = (await r.readuntil(b"\r\n\r\n")).lower()
            if (
                b" 200 " not in head.splitlines()[0]
                or b"\r\nx-freenet-status: missing\r\n" not in head
            ):
                raise ValueError
            return "TLS и выдача FreeNet работают"
        finally:
            w.close()

    await asyncio.gather(step("dns", dns), step("tcp", tcp), step("https", https))
    if not any(r["kind"] == "cert" for r in rows):
        rows.append(sample("local", "cert", None, "Нет данных TLS"))
    return rows


class Monitor:
    def __init__(self, store):
        self.store = store
        self.db = store.db
        cfg = store.cfg
        self.host = cfg["host"]
        self.tls = cfg.get("tls", {}).get("port", 443)
        self.second = cfg.get("reality", {}).get("port", 3033)
        self.enabled = all(k in cfg for k in ("tls", "reality")) and bool(
            re.fullmatch(r"[A-Za-z0-9.-]{1,253}", self.host)
        )
        self.external = self.enabled and (store.path / "globalping.enabled").is_file()
        self.running = False
        self.trigger = asyncio.Event()
        self.db.execute("""create table if not exists checks(
            t integer,zone text,kind text,ok integer,detail text,ms real,city text,
            primary key(t,zone,kind)) without rowid""")
        self.db.execute(
            "create index if not exists checks_series on checks(zone,kind,t)"
        )
        self.db.execute("""create table if not exists delivery(
            app integer primary key references apps(id) on delete cascade,
            sent integer default 0, mismatch integer default 0,traffic integer default 0)""")
        self.last = self.db.execute("select coalesce(max(t),0) from checks").fetchone()[
            0
        ]

    def record(self, app, match):
        col = "sent" if match else "mismatch"
        with self.db:
            self.db.execute(
                f"""insert into delivery(app,{col}) values(?,unixepoch())
                on conflict(app) do update set {col}=excluded.{col}
                where delivery.{col}<excluded.{col}-30""",
                (app,),
            )

    def report(self, days):
        if days not in (1, 7, 30):
            raise ValueError("Период не поддерживается")
        since = int(time.time()) - days * DAY
        rows = self.store.rows(
            """select zone,kind,count(ok) as n,sum(ok) as passed,
          count(*)-count(ok) as missing,round(avg(case when ok=1 then ms end),1) as avg
          from checks where t>=? group by zone,kind order by zone,kind""",
            since,
        )
        for row in rows:
            args = (since, row["zone"], row["kind"])
            recent = self.store.rows(
                """select t,ok,detail,ms,city from checks
             where t>=? and zone=? and kind=? order by t desc limit 48""",
                *args,
            )
            row["buckets"] = self.store.rows(
                """select min(23,(t-?)/?) as slot,count(ok) as n,
                 sum(ok) as passed,count(*)-count(ok) as missing from checks
                 where t>=? and zone=? and kind=? group by slot""",
                since,
                days * DAY // 24,
                *args,
            )
            row["latest"] = recent[0]
            row["history"] = recent
        return dict(
            rows=rows,
            since=since,
            ready=self.store.ready,
            delivery=self.store.rows("""select a.id, a.status,a.fmt,a.deadline,a.strict,
                coalesce(nullif(s.alias,''),s.name) as owner,d.name as device,a.model,
                s.enabled,s.until, s.quota<=s.up+s.down as exhausted,
                coalesce(b.traffic,0) as traffic,coalesce(b.sent,0) as sent,coalesce(b.mismatch,0) as mismatch
                from apps a join devices d on d.id=a.did join subs s on s.id=d.sid
                left join delivery b on b.app=a.id order by a.id desc"""),
            enabled=self.enabled,
            external=self.external,
            running=self.running or self.trigger.is_set(),
            last=self.last,
            next=self.last + PERIOD,
            ports=[self.tls, self.second],
        )

    def request(self):
        if not self.enabled:
            raise ValueError("Нужен public.json с настройками сервера")
        if self.running or self.trigger.is_set() or time.time() - self.last < 60:
            raise ValueError("Дождитесь окончания проверки и интервала в одну минуту")
        self.trigger.set()

    def save(self, t, rows):
        with self.db:
            self.db.executemany(
                """insert or replace into checks values(?,?,?,?,?,?,?)""",
                [
                    (t, r["zone"], r["kind"], r["ok"], r["detail"], r["ms"], r["city"])
                    for r in rows
                ],
            )
            self.db.execute("delete from checks where t<?", (t - 30 * DAY,))
        self.last = t

    async def collect(self):
        t = int(time.time())
        rows = await local(self.host, self.tls, self.second, self.store.ready)
        if self.external:
            async with aiohttp.ClientSession(
                timeout=aiohttp.ClientTimeout(total=10),
                headers={"User-Agent": "FreeNet98/1.0"},
            ) as session:
                pairs = await asyncio.gather(
                    regional(session, self.host, "https", self.tls),
                    regional(session, self.host, "tcp", self.second),
                    return_exceptions=True,
                )
                for kind, result in zip(("https", "tcp"), pairs):
                    if isinstance(result, Exception):
                        result = [
                            sample(z, kind, None, "Ошибка измерения") for z in COUNTRIES
                        ]
                    rows.extend(result)
        self.save(t, rows)

    async def run(self):
        if not self.enabled:
            return
        await asyncio.sleep(3)
        while True:
            delay = max(0, min(PERIOD, self.last + PERIOD - time.time()))
            try:
                await asyncio.wait_for(self.trigger.wait(), delay)
            except TimeoutError:
                pass
            self.trigger.clear()
            self.running = True
            try:
                await self.collect()
            except Exception as exc:
                logging.warning("FreeNet monitor: %s", type(exc).__name__)
                self.last = int(time.time())
            finally:
                self.running = False
