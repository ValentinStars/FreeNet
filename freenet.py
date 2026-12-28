import asyncio
import base64
import calendar
import hashlib
import hmac
import io
import json
import os
import re
import secrets
import sqlite3
import time
import uuid
from datetime import datetime
from pathlib import Path
from urllib.parse import quote
from zoneinfo import ZoneInfo

import qrcode
import qrcode.image.svg
from aiohttp import web

from connections import Connections
from monitor import Monitor
from profiles import NAMES, b64, render

ROOT = Path(__file__).resolve().parent
TZ = ZoneInfo("Asia/Almaty")
DEFAULT = "203 ГиБ на орбите 🛰️"


def now():
    return int(time.time())


def month(t):
    d = datetime.fromtimestamp(t, TZ)
    y, m = d.year + (d.month == 12), d.month % 12 + 1
    return int(
        d.replace(
            year=y, month=m, day=min(d.day, calendar.monthrange(y, m)[1])
        ).timestamp()
    )


def digest(s):
    return hashlib.sha256(s.encode()).hexdigest()


def check(ok, msg="Проверьте поля"):
    if not ok:
        raise ValueError(msg)


def label(s):
    check(
        isinstance(s, str) and re.fullmatch(r"[\w-]{1,40}", s),
        "Имя до 40 символов, без пробелов",
    )
    return s


def qr_svg(text):
    buf = io.BytesIO()
    qrcode.make(text, image_factory=qrcode.image.svg.SvgPathImage).save(buf)
    return b64(buf.getvalue().decode())


PREVIEW_AGENT = re.compile(
    r"\bcheck[- ]?host\b|"
    r"telegrambot|twitterbot|discordbot|slackbot|slack-imgproxy|whatsapp/|facebookexternalhit|facebot|meta-externalagent|vkshare|vkbot|linkedinbot|skypeuripreview|googlebot|bingbot|yandexbot|applebot|embedly|iframely|snapurlpreview|redditbot",
    re.I,
)


def unsafe_invite(a):
    return a["status"] == "pending" and PREVIEW_AGENT.search(a["ua"] or "")


def is_preview(headers):
    if PREVIEW_AGENT.search(headers.get("User-Agent", "")):
        return True
    return (
        any(
            re.search(r"preview|prefetch|prerender", headers.get(key, ""), re.I)
            for key in ("Purpose", "Sec-Purpose", "X-Purpose", "X-Moz")
        )
        or headers.get("Sec-Fetch-Mode", "").lower() == "navigate"
    )


def choose_format(fmt, headers):
    if fmt != "auto":
        return fmt
    agent = headers.get("User-Agent", "").lower()
    return (
        "json"
        if agent.startswith(("v2raytun", "happ/", "happ ", "incy/"))
        else "base64"
    )


AUDIT_SEPARATORS = re.compile(r" (?:[\u00b7\u2022\u22c5\u2014]|-{2}) ")
BRAND = "Валентикас Вепене"
MESSAGES = {
    "pending": (
        "Дождитесь подтверждения…",
        "Заявка отправлена. После одобрения обновите эту подписку.",
    ),
    "device": (
        "Лимит устройств",
        "Ссылка закреплена за другим устройством. Запросите отдельное приглашение.",
    ),
    "hwid": (
        "Нужен идентификатор устройства",
        "Включите передачу HWID или запросите другое приглашение.",
    ),
    "expired": (
        "Приглашение истекло",
        "Попросите администратора прислать новую ссылку.",
    ),
    "missing": (
        "Неполная ссылка",
        "Скопируйте ссылку целиком или отсканируйте QR подписки.",
    ),
    "invalid": (
        "Ссылка недействительна",
        "Проверьте ссылку или запросите новое приглашение.",
    ),
    "paused": ("Подписка приостановлена", "Свяжитесь с администратором."),
    "ended": ("Срок подписки истёк", "Запросите продление и обновите подписку."),
    "quota": ("Трафик закончился", "Попросите увеличить лимит и обновите подписку."),
}


def metadata(title, note, refresh=1):
    return {
        "profile-title": "base64:" + b64(title),
        "announce": "base64:" + b64(note),
        "profile-description": "base64:" + b64(note),
        "profile-update-interval": str(refresh),
        "Content-Disposition": "attachment; filename=FreeNet; filename*=UTF-8''"
        + quote(title, safe=""),
    }


def notice(code, fmt, title=BRAND):
    message, hint = MESSAGES[code]
    label = secrets.choice(("⏳", "🛰️", "🐈", "🪐", "🚀", "🛸")) + " " + message
    headers = metadata(title, message + "\n" + hint)
    headers["X-FreeNet-Status"] = code
    # No operational endpoint, user identifier or private subscription data.
    if fmt == "json":
        return web.json_response(
            [
                dict(
                    remarks=label,
                    inbounds=[],
                    outbounds=[dict(protocol="blackhole", tag="blocked", settings={})],
                )
            ],
            headers=headers,
        )
    uri = (
        "vless://00000000-0000-0000-0000-000000000000@status.invalid:443?encryption=none&type=tcp&security=none#"
        + quote(label)
    )
    return web.Response(text=uri if fmt == "raw" else b64(uri), headers=headers)


class Store:
    def __init__(self, path):
        self.path = path
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
        path.chmod(0o700)
        key = path / "admin.key"
        if not key.exists():
            with key.open("x") as f:
                f.write(secrets.token_urlsafe(32) + "\n")
        self.key = key.read_text().strip()
        check(len(self.key) >= 40)
        binding = path / "binding.key"
        if not binding.exists():
            with binding.open("x") as f:
                f.write(secrets.token_urlsafe(32))
        self.binding = binding.read_bytes().strip()
        check(len(self.binding) >= 40)
        self.cfg = (
            json.loads((path / "public.json").read_text())
            if (path / "public.json").exists()
            else {"host": "vpn.example.org"}
        )
        self.ready = False
        self.changed = asyncio.Event()
        self.db = sqlite3.connect(path / "state.db")
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
        pragma foreign_keys=on;
        create table if not exists subs(id integer primary key,name text unique,title text,note text,quota integer,slots integer,until integer,enabled integer default 1,up integer default 0,down integer default 0,profiles text);
        create table if not exists devices(id integer primary key autoincrement,sid integer references subs on delete cascade,name text,unique(sid,name));
        create table if not exists apps(id integer primary key autoincrement,did integer references devices on delete cascade,token text unique,uid text unique,fmt text,strict integer,deadline integer,status text,hw text default '',model text default '',ua text default '',seen integer default 0);
        create table if not exists retired(uid text primary key, sid integer references subs on delete cascade, retired_at integer);
        create trigger if not exists retire_app before delete on apps when old.status='active'
        begin
            insert or ignore into retired select old.uid,sid,unixepoch() from devices where id=old.did;
        end;
        create trigger if not exists retire_device before delete on devices
        begin
            insert or ignore into retired select uid,old.sid,unixepoch() from apps where did=old.id and status='active';
        end;
        create table if not exists audit(t integer,msg text);
        """)

        with self.db:
            if self.db.execute("pragma user_version").fetchone()[0] == 0:
                self.db.execute(
                    "update subs set quota=(quota/1000000000)*1073741824 where quota%1000000000=0"
                )
                self.db.execute("pragma user_version=1")

            if self.db.execute("pragma user_version").fetchone()[0] == 1:
                if not self.db.in_transaction:
                    self.db.execute("BEGIN IMMEDIATE")
                if "alias" not in {
                    r[1] for r in self.db.execute("pragma table_info(subs)")
                }:
                    self.db.execute(
                        "alter table subs add column alias text not null default ''"
                    )
                    self.db.execute(
                        "alter table subs add column refresh integer not null default 1"
                    )
                self.db.execute("pragma user_version=2")

        self.monitor = Monitor(self)
        self.connections = Connections(self)

    def rows(self, sql, *args):
        return [dict(r) for r in self.db.execute(sql, args)]

    def log(self, msg):
        self.db.execute("insert into audit values(?,?)", (now(), msg))
        self.db.execute(
            "delete from audit where rowid <= (select max(rowid)-1000 from audit)"
        )

    def state(self):
        events = self.rows("select * from audit order by rowid desc limit 80")
        for event in events:
            event["msg"] = AUDIT_SEPARATORS.sub(" ", event["msg"])
        apps = self.rows(
            "select id,did,fmt,strict,deadline,status,model,ua,seen from apps"
        )
        for a in apps:
            if unsafe_invite(a):
                a["status"] = "quarantined"
        return dict(
            subs=self.rows("select * from subs"),
            devices=self.rows("select * from devices"),
            apps=apps,
            events=events,
            names=NAMES,
            default=DEFAULT,
            ready=self.ready,
        )

    def token_for(self, uid):
        raw = hmac.digest(self.binding, b"freenet-url-v1\0" + uid.encode(), "sha256")
        return base64.urlsafe_b64encode(raw).decode().rstrip("=")

    def subscription_url(self, name, token):
        return "https://" + self.cfg["host"] + "/freenet/" + quote(name) + "/" + token

    def export(self, app_id, profile):
        a = self.db.execute(
            """select a.*,s.* from apps a join devices d on d.id=a.did
                             join subs s on s.id=d.sid where a.id=?""",
            (app_id,),
        ).fetchone()
        check(
            a
            and a["enabled"]
            and a["until"] > now()
            and a["up"] + a["down"] < a["quota"],
            "Нет активной подписки",
        )
        check(not unsafe_invite(a), "Отзовите ссылку и создайте новое приглашение")
        if profile == "subscription":
            check(
                a["status"] == "active" or a["deadline"] > now(), "Приглашение истекло"
            )
            token = self.token_for(a["uid"])
            check(
                hmac.compare_digest(a["token"], digest(token)),
                "Старая ссылка. Создайте новое приглашение.",
            )
            return self.subscription_url(a["name"], token)
        check(
            a["status"] == "active" and self.ready,
            "Сначала подтвердите приложение и проверьте Xray",
        )
        check(
            profile in NAMES and profile in json.loads(a["profiles"]),
            "Профиль не разрешён",
        )
        if profile in ("tls", "reality"):
            return render(self.cfg, a["uid"], [profile], "raw")
        obj = json.loads(render(self.cfg, a["uid"], [profile], "json"))[0]
        return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))

    def subject(self, op, ident):
        if op in ("approve", "revoke", "format", "export"):
            sql = """select s.name, d.name from subs s join devices d on s.id=d.sid
                    join apps a on a.did=d.id where a.id=?"""
        elif op in ("device", "invite", "pair", "remove", "rename_device"):
            sql = "select s.name,d.name from devices d join subs s on d.sid=s.id where d.id=?"
        else:
            sql = "select name from subs where id=?"
        row = self.db.execute(sql, (ident,)).fetchone()
        return " / ".join(row) if row else ""

    def mutate(self, x):
        op = x["op"]
        id = int(x.get("id", 0))
        q = self.db.execute
        result = {}
        with self.db:
            if op in ("create", "edit"):
                from decimal import Decimal

                raw = str(x["quota"])
                check(
                    re.fullmatch(r"[0-9]{1,6}(?:[.][0-9]{1,3})?", raw),
                    "Укажите лимит в ГиБ, до трёх знаков после запятой",
                )
                quota = Decimal(raw)
                slots = int(x["slots"])
                profiles = x["profiles"]
                check(
                    0 < quota <= 100000
                    and 1 <= slots <= 100
                    and isinstance(profiles, list)
                    and 0 < len(profiles) <= 5
                    and len(set(profiles)) == len(profiles)
                    and all(n in NAMES for n in profiles)
                )
                title = x["title"].strip()
                note = x["note"].strip()
                check(0 < len(title) <= 80 and len(note) <= 500)
                vals = (
                    title,
                    note,
                    round(quota * 1024**3),
                    slots,
                    json.dumps(profiles),
                )
                if op == "create":
                    id = q(
                        "insert into subs(title,note,quota,slots,profiles,name,until) values(?,?,?,?,?,?,?)",
                        (*vals, label(x["name"]), month(now())),
                    ).lastrowid
                else:
                    check(
                        q("select count(*) from devices where sid=?", (id,)).fetchone()[
                            0
                        ]
                        <= slots,
                        "Сначала удалите лишние устройства",
                    )
                    if not set(profiles) & {"tls", "reality"}:
                        check(
                            not q(
                                "select 1 from apps join devices on devices.id=did where sid=? and fmt!='json'",
                                (id,),
                            ).fetchone(),
                            "Есть клиенты с обычными ссылками",
                        )
                    q(
                        "update subs set title=?,note=?,quota=?,slots=?,profiles=? where id=?",
                        (*vals, id),
                    )
                current = q("select * from subs where id=?", (id,)).fetchone()
                check(current, "Подписка не найдена")
                alias = x.get("alias", current["alias"]).strip()
                interval = int(x.get("refresh", current["refresh"]))
                check(
                    len(alias) <= 60 and 1 <= interval <= 168,
                    "Проверьте имя и интервал обновления",
                )
                end = current["until"]
                if x.get("expires"):
                    stamp = datetime.fromisoformat(x["expires"])
                    check(
                        stamp.tzinfo is None and 2000 <= stamp.year <= 2099,
                        "Проверьте дату окончания",
                    )
                    end = int(stamp.replace(tzinfo=TZ).timestamp())
                days = int(x.get("days", 0))
                check(0 <= days <= 3650, "Продление до 3650 дней")
                if days:
                    end = max(end, now()) + days * 86400
                check(end < 4102426800, "Укажите дату до 2100 года")
                q(
                    "update subs set alias=?, refresh=?, until=? where id=?",
                    (alias, interval, end, id),
                )
                result["id"] = id
            elif op == "rename_device":
                name = x["name"].strip()
                check(
                    0 < len(name) <= 40
                    and q("update devices set name=? where id=?", (name, id)).rowcount,
                    "Проверьте имя устройства",
                )
            elif op in ("invite", "device", "pair", "format"):
                if op in ("device", "pair"):
                    s = q("select slots from subs where id=?", (id,)).fetchone()
                    check(
                        s
                        and q(
                            "select count(*) from devices where sid=?", (id,)
                        ).fetchone()[0]
                        < s[0],
                        "Нет свободного слота",
                    )
                    id = q(
                        "insert into devices(sid,name) values(?,?)",
                        (id, label(x["name"].strip())),
                    ).lastrowid
                    if op == "device":
                        self.log(f"device {self.subject(op, id)} №{id}")
                        return result
                if op == "format":
                    row = q("select did from apps where id=?", (id,)).fetchone()
                    check(row, "Приложение не найдено")
                    app_id = id
                    id = row[0]
                s = q(
                    "select s.* from subs s join devices d on d.sid=s.id where d.id=?",
                    (id,),
                ).fetchone()
                check(
                    s
                    and x["fmt"] in ("base64", "raw", "json", "auto")
                    and (
                        op == "format"
                        or type(x["strict"]) is bool
                        or x["strict"] == "auto"
                    )
                )
                check(
                    x["fmt"] == "json"
                    or set(json.loads(s["profiles"])) & {"tls", "reality"},
                    "Выберите JSON",
                )
                if op == "format":
                    q("update apps set fmt=? where id=?", (x["fmt"], app_id))
                    self.log(f"Формат {x['fmt']} {self.subject(op, app_id)} №{app_id}")
                    return result
                q("delete from apps where status!='active' and deadline<=?", (now(),))
                check(
                    q("select count(*) from apps where did=?", (id,)).fetchone()[0] < 8,
                    "До 8 приложений на слот",
                )
                check(
                    s["enabled"]
                    and s["until"] > now()
                    and s["up"] + s["down"] < s["quota"],
                    "Сначала активируйте подписку и проверьте лимит",
                )
                uid = str(uuid.uuid4())
                token = self.token_for(uid)
                cursor = q(
                    "insert into apps(did,token,uid,fmt,strict,deadline,status) values(?,?,?,?,?,?,'new')",
                    (
                        id,
                        digest(token),
                        uid,
                        x["fmt"],
                        2 if x["strict"] == "auto" else x["strict"],
                        now() + 86400,
                    ),
                )
                url = self.subscription_url(s["name"], token)
                result.update(appId=cursor.lastrowid, url=url, qr=qr_svg(url))
            elif op == "approve":
                candidate = q(
                    "select strict,ua from apps where id=? and status='pending'", (id,)
                ).fetchone()
                check(
                    not candidate or not PREVIEW_AGENT.search(candidate["ua"]),
                    "Предпросмотр ссылки нельзя подтвердить",
                )
                if candidate and candidate[0] == 2:
                    check(
                        x.get("allowToken") is True,
                        "Отдельно подтвердите доступ без HWID",
                    )
                check(
                    q(
                        "update apps set status='active',strict=case when strict=2 then 0 else strict end where id=? and status='pending' and deadline>?",
                        (id, now()),
                    ).rowcount,
                    "Заявка истекла или ещё не получена",
                )
            elif op == "renew":
                t = q("select until from subs where id=?", (id,)).fetchone()
                check(t)
                q("update subs set until=? where id=?", (month(max(now(), t[0])), id))
            else:
                sql = {
                    "revoke": "delete from apps where id=?",
                    "delete_empty": "delete from subs where id=? and enabled=0 and not exists(select 1 from devices where sid=subs.id)",
                    "remove": "delete from devices where id=?",
                    "toggle": "update subs set enabled=1-enabled where id=?",
                    "reset": "update subs set up=0,down=0 where id=?",
                }
                check(op in sql)
                before = self.subject(op, id)
                check(q(sql[op], (id,)).rowcount)
            owner = (
                before
                if op in ("revoke", "remove", "delete_empty", "toggle", "reset")
                else self.subject(op, id)
            )
            self.log(f"{op} {owner} №{id}")
        self.changed.set()
        return result

    def fetch(self, name, token, h):
        # Ignore link unfurling before any token lookup, HWID binding or profile export.
        if is_preview(h):
            raise web.HTTPNotFound()
        a = self.db.execute(
            "select a.*,s.* from apps a join devices d on a.did=d.id join subs s on s.id=d.sid where a.token=? and s.name=?",
            (digest(token), name),
        ).fetchone()
        if not a or unsafe_invite(a):
            return notice("invalid", choose_format("auto", h))
        fmt = choose_format(a["fmt"], h)

        def report(code, title=BRAND):
            self.connections.request(a, h, MESSAGES[code][0], fmt)
            return notice(code, fmt, title)

        if a["status"] != "active" and a["deadline"] <= now():
            return report("expired")
        hw = h.get("X-HWID", "")
        if (
            (hw or a["strict"] == 1)
            and a["strict"]
            and not re.fullmatch("[a-zA-Z0-9_=.:-]{6,160}", hw)
        ):
            self.monitor.record(a["id"], False)
            return report("device" if a["hw"] else "hwid")
        proof = (
            hmac.digest(self.binding, (token + hw).encode(), "sha256").hex()
            if a["strict"] and hw
            else ""
        )
        if a["status"] != "new" and not hmac.compare_digest(proof, a["hw"]):
            self.monitor.record(a["id"], False)
            return report("device")
        if not a["enabled"]:
            return report("paused")
        if now() >= a["until"]:
            return report("ended")
        if a["up"] + a["down"] >= a["quota"]:
            return report("quota")
        if a["status"] == "new":
            with self.db:
                self.db.execute(
                    "update apps set status='pending',strict=?,fmt=?,hw=?,model=?,ua=?,seen=? where id=?",
                    (
                        1 if proof else a["strict"],
                        choose_format(a["fmt"], h),
                        proof,
                        h.get("X-Device-Model", "")[:60]
                        .encode("utf8", "replace")
                        .decode(),
                        h.get("User-Agent", "")[:90].encode("utf8", "replace").decode(),
                        now(),
                        a["id"],
                    ),
                )
                self.log("Заявка " + name)
        if a["status"] != "active":
            return report("pending", a["title"])
        if not self.ready:
            self.connections.request(a, h, "Xray недоступен", fmt)
            raise web.HTTPServiceUnavailable(text="Xray offline")
        fmt = choose_format(a["fmt"], h)
        body = render(self.cfg, a["uid"], json.loads(a["profiles"]), fmt)
        with self.db:
            self.db.execute(
                "update apps set seen=? where id=? and seen<?",
                (now(), a["id"], now() - 60),
            )
        self.connections.request(a, h, "Профили выданы", fmt)
        self.monitor.record(a["id"], True)
        headers = metadata(a["title"], a["note"], a["refresh"])
        headers["subscription-userinfo"] = (
            f"upload={a['up']}; download={a['down']}; total={a['quota']}; expire={a['until']}"
        )
        return web.Response(
            text=body,
            headers=headers,
            content_type="application/json" if fmt == "json" else "text/plain",
        )


def app(store, admin=False, admin_port=19798):
    hits = {}

    @web.middleware
    async def guard(req, handler):
        try:
            if admin and req.host != f"127.0.0.1:{admin_port}":
                raise web.HTTPForbidden()
            if not admin or req.path == "/api":
                k = (
                    req.remote
                    if admin
                    else req.headers.get("X-Forwarded-For", req.remote),
                    now() // 60,
                )
                if len(hits) > 512:
                    hits.clear()
                hits[k] = hits.get(k, 0) + 1
                if hits[k] > (180 if admin else 120):
                    raise web.HTTPTooManyRequests()
            res = await handler(req)
        except web.HTTPException as e:
            res = web.Response(
                status=e.status, text=e.text if e.status == 403 else str(e.status)
            )
        except Exception:
            res = web.Response(status=500, text="Ошибка сервиса")
        res.headers.update(
            {
                "Cache-Control": "no-store",
                "Referrer-Policy": "no-referrer",
                "X-Content-Type-Options": "nosniff",
                "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'",
            }
        )
        return res

    site = web.Application(middlewares=[guard], client_max_size=16384)

    async def api(req):
        if req.headers.get(
            "Origin", f"http://127.0.0.1:{admin_port}"
        ) != f"http://127.0.0.1:{admin_port}" or not secrets.compare_digest(
            req.headers.get("Authorization", "").encode(),
            ("Bearer " + store.key).encode(),
        ):
            raise web.HTTPUnauthorized()
        if req.method == "GET":
            return web.json_response(store.state())
        if req.content_type != "application/json":
            raise web.HTTPUnsupportedMediaType()
        try:
            x = await req.json()
            check(isinstance(x, dict))
            if x.get("op") == "connections":
                return web.json_response(await store.connections.snapshot())
            if x.get("op") == "monitor":
                days = int(x.get("days", 1))
                check(days in (1, 7, 30))
                if x.get("run") is True:
                    store.monitor.request()
                return web.json_response(store.monitor.report(days))
            if x.get("op") == "export":
                app_id = int(x["id"])
                value = store.export(app_id, x["profile"])
                qr = await asyncio.to_thread(qr_svg, value)
                with store.db:
                    store.log(f"Экспорт {store.subject('export', app_id)} №{app_id}")
                return web.json_response({"value": value, "qr": qr})
            return web.json_response(store.mutate(x))
        except (
            ValueError,
            TypeError,
            KeyError,
            AttributeError,
            OverflowError,
            sqlite3.IntegrityError,
        ) as e:
            return web.json_response(
                {
                    "error": str(e)
                    if type(e) is ValueError
                    else "Проверьте данные и уникальность имени"
                },
                status=400,
            )

    async def static(req):
        return web.FileResponse(ROOT / "web" / (req.path[1:] or "index.html"))

    async def sub(req):
        h = req.headers
        if PREVIEW_AGENT.search(h.get("User-Agent", "")):
            raise web.HTTPNotFound()
        if (
            h.get("Sec-Fetch-Mode", "").lower() == "navigate"
            or "text/html" in h.get("Accept", "")
            and "Mozilla/" in h.get("User-Agent", "")
        ):
            complete = "token" in req.match_info
            heading = "Импорт подписки" if complete else "Проверьте ссылку"
            hint = (
                "Скопируйте адрес целиком. В VPN-приложении выберите добавление подписки из буфера обмена."
                if complete
                else "Для импорта нужна полная персональная ссылка с токеном или QR-код."
            )
            return web.Response(
                content_type="text/html",
                text=f"""<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>{BRAND}</title><link rel="stylesheet" href="/freenet/help.css"><main><header>FreeNet 98</header><h1>{BRAND}</h1><h2>{heading}</h2><p>{hint}</p><p>Дождитесь подтверждения и обновите подписку. Никому не пересылайте ссылку.</p></main></html>""",
            )
        if is_preview(h):
            raise web.HTTPNotFound()
        if "token" not in req.match_info:
            code = "missing" if "/" not in req.path[8:].strip("/") else "invalid"
            return notice(code, choose_format("auto", h))
        return store.fetch(req.match_info["name"], req.match_info["token"], h)

    async def help_css(req):
        return web.FileResponse(ROOT / "web" / "help.css")

    if admin:
        site.router.add_get("/api", api)
        site.router.add_post("/api", api)
        for p in ["/", "/ui.js", "/ui.css", "/vepene.png"]:
            site.router.add_get(p, static)
    else:
        site.router.add_get(
            "/freenet/{name}/{token:[A-Za-z0-9_-]{43}}", sub, allow_head=False
        )
        site.router.add_get("/freenet/help.css", help_css)
        site.router.add_get("/freenet", sub, allow_head=False)
        site.router.add_get("/freenet/{tail:.*}", sub, allow_head=False)
    return site


async def main():
    os.umask(0o077)
    store = Store(
        Path(os.getenv("FREENET_HOME", Path.home() / ".local/share/freenet98"))
    )
    import fcntl

    lock = (store.path / "lock").open("a")
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    baseport = int(os.environ.get("FREENET_PORT", "19798"))
    for admin, port in [(True, baseport), (False, baseport + 1)]:
        runner = web.AppRunner(
            app(store, admin, baseport),
            access_log=None,
            handle_signals=False,
        )
        await runner.setup()
        await web.TCPSite(runner, "127.0.0.1", port).start()
    from engine import supervise

    tray_path = store.path / "journal.sock"
    tray = None
    if hasattr(asyncio, "start_unix_server"):
        try:
            tray = await asyncio.start_unix_server(
                store.connections.send, path=str(tray_path)
            )
            tray_path.chmod(0o600)
        except OSError:
            print("FreeNet tray socket unavailable", flush=True)
    worker = asyncio.create_task(store.monitor.run())
    try:
        if (store.path / "live.json").exists():
            from live import run

            await run(store)
        else:
            await supervise(store)
    finally:
        if tray:
            tray.close()
            await tray.wait_closed()
        worker.cancel()
        await asyncio.gather(worker, return_exceptions=True)


if __name__ == "__main__":
    asyncio.run(main())
