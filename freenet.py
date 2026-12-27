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

from profiles import NAMES, b64, render

ROOT = Path(__file__).resolve().parent
TZ = ZoneInfo("Asia/Almaty")
DEFAULT = "Валентикас Вепене · 203 ГБ на орбите 🛰️"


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

    def rows(self, sql, *args):
        return [dict(r) for r in self.db.execute(sql, args)]

    def log(self, msg):
        self.db.execute("insert into audit values(?,?)", (now(), msg))
        self.db.execute(
            "delete from audit where rowid <= (select max(rowid)-1000 from audit)"
        )

    def state(self):
        return dict(
            subs=self.rows("select * from subs"),
            devices=self.rows("select * from devices"),
            apps=self.rows(
                "select id,did,fmt,strict,deadline,status,model,ua,seen from apps"
            ),
            events=self.rows("select * from audit order by rowid desc limit 80"),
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

    def mutate(self, x):
        op = x["op"]
        id = int(x.get("id", 0))
        q = self.db.execute
        result = {}
        with self.db:
            if op in ("create", "edit"):
                quota = int(x["quota"])
                slots = int(x["slots"])
                profiles = x["profiles"]
                check(
                    1 <= quota <= 100000
                    and 1 <= slots <= 100
                    and isinstance(profiles, list)
                    and 0 < len(profiles) <= 5
                    and len(set(profiles)) == len(profiles)
                    and all(n in NAMES for n in profiles)
                )
                title = x["title"].strip()
                note = x["note"].strip()
                check(0 < len(title) <= 80 and len(note) <= 500)
                vals = (title, note, quota * 10**9, slots, json.dumps(profiles))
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
            elif op == "device":
                s = q("select slots from subs where id=?", (id,)).fetchone()
                check(
                    s
                    and q("select count(*) from devices where sid=?", (id,)).fetchone()[
                        0
                    ]
                    < s[0],
                    "Нет свободного слота",
                )
                q("insert into devices(sid,name) values(?,?)", (id, label(x["name"])))
            elif op == "invite":
                s = q(
                    "select s.* from subs s join devices d on d.sid=s.id where d.id=?",
                    (id,),
                ).fetchone()
                check(
                    s
                    and x["fmt"] in ("base64", "raw", "json")
                    and type(x["strict"]) is bool
                )
                check(
                    x["fmt"] == "json"
                    or set(json.loads(s["profiles"])) & {"tls", "reality"},
                    "Выберите JSON",
                )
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
                        x["strict"],
                        now() + 300,
                    ),
                )
                url = self.subscription_url(s["name"], token)
                result.update(appId=cursor.lastrowid, url=url, qr=qr_svg(url))
            elif op == "approve":
                check(
                    q(
                        "update apps set status='active' where id=? and status='pending' and deadline>?",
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
                check(q(sql[op], (id,)).rowcount)
            self.log(f"{op} · №{id}")
        self.changed.set()
        return result

    def fetch(self, name, token, h):
        a = self.db.execute(
            "select a.*,s.* from apps a join devices d on a.did=d.id join subs s on s.id=d.sid where a.token=? and s.name=?",
            (digest(token), name),
        ).fetchone()
        if (
            not a
            or not a["enabled"]
            or now() >= a["until"]
            or a["up"] + a["down"] >= a["quota"]
        ):
            raise web.HTTPNotFound()
        hw = h.get("X-HWID", "")
        if a["strict"] and not re.fullmatch("[a-zA-Z0-9_=.:-]{6,160}", hw):
            raise web.HTTPForbidden(text="HWID required")
        proof = (
            hmac.digest(self.binding, (token + hw).encode(), "sha256").hex()
            if a["strict"]
            else ""
        )
        if a["status"] != "active" and a["deadline"] <= now():
            raise web.HTTPGone()
        if a["status"] == "new":
            with self.db:
                self.db.execute(
                    "update apps set status='pending',hw=?,model=?,ua=?,seen=? where id=?",
                    (
                        proof,
                        h.get("X-Device-Model", "")[:60]
                        .encode("utf8", "replace")
                        .decode(),
                        h.get("User-Agent", "")[:90].encode("utf8", "replace").decode(),
                        now(),
                        a["id"],
                    ),
                )
                self.log("Заявка · " + name)
            raise web.HTTPForbidden(text="Ожидается подтверждение")
        if not hmac.compare_digest(proof, a["hw"]):
            raise web.HTTPForbidden(text="Ты не " + name + "!!!!")
        if a["status"] != "active":
            raise web.HTTPForbidden(text="Ожидается подтверждение")
        if not self.ready:
            raise web.HTTPServiceUnavailable(text="Xray offline")
        body = render(self.cfg, a["uid"], json.loads(a["profiles"]), a["fmt"])
        with self.db:
            self.db.execute(
                "update apps set seen=? where id=? and seen<?",
                (now(), a["id"], now() - 60),
            )
        headers = {
            "profile-title": "base64:" + b64(a["title"]),
            "announce": "base64:" + b64(a["note"]),
            "profile-update-interval": "1",
            "subscription-userinfo": f"upload={a['up']}; download={a['down']}; total={a['quota']}; expire={a['until']}",
        }
        return web.Response(
            text=body,
            headers=headers,
            content_type="application/json" if a["fmt"] == "json" else "text/plain",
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
            if x.get("op") == "export":
                app_id = int(x["id"])
                value = store.export(app_id, x["profile"])
                qr = await asyncio.to_thread(qr_svg, value)
                with store.db:
                    store.log("Экспорт · №" + str(app_id))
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
        return store.fetch(req.match_info["name"], req.match_info["token"], req.headers)

    if admin:
        site.router.add_get("/api", api)
        site.router.add_post("/api", api)
        for p in ["/", "/ui.js", "/ui.css", "/vepene.png"]:
            site.router.add_get(p, static)
    else:
        site.router.add_get(
            "/freenet/{name}/{token:[A-Za-z0-9_-]{43}}", sub, allow_head=False
        )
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
            app(store, admin, baseport), access_log=None, handle_signals=False
        )
        await runner.setup()
        await web.TCPSite(runner, "127.0.0.1", port).start()
    from engine import supervise

    if (store.path / "live.json").exists():
        from live import run

        await run(store)
    else:
        await supervise(store)


if __name__ == "__main__":
    asyncio.run(main())
