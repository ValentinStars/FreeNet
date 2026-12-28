"""FreeNet 98 terminal journal. Local journal socket and Linux interface counters."""

import curses as c
import json
import math
import os
import shutil
import socket
import subprocess
import sys
import time
import unicodedata
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Asia/Almaty")
HOME = Path(os.environ.get("FREENET_HOME", Path.home() / ".local/share/freenet98"))
MODES = ("Все", "TLS", "REALITY", "Подписки", "Блокировки", "Без метки", "TCP", "UDP")
KEYS = ("", "tls", "reality", "sub", "blocked", "Без метки", "TCP", "UDP")
# Dark navy canvas, cyan selection, lavender transports, warm alerts.
PALETTE = [
    (253, 233),
    (110, 233),
    (87, 233),
    (120, 233),
    (215, 233),
    (210, 233),
    (183, 233),
    (232, 87),
    (255, 24),
    (252, 235),
    (117, 235),
    (232, 183),
    (81, 234),
]
BASE, DIM, ICE, MINT, GOLD, RED, LILAC, BRAND, PICK, STRIPE, LABEL, TAG, LINE = range(
    len(PALETTE)
)


def read_events():
    with socket.socket(socket.AF_UNIX) as client:
        client.settimeout(4)
        client.connect(str(HOME / "journal.sock"))
        with client.makefile("rb") as stream:
            data = json.loads(stream.read(4 * 1024 * 1024))
    return [prepare(a) for a in data["events"]], data.get("warning", "")


def safe(value):
    return "".join(ch if ch.isprintable() else " " for ch in str(value))


def prepare(event):
    a = {k: safe(v) for k, v in event.items()}
    a["date"] = datetime.fromtimestamp(event["time"] / 1000, TZ).strftime(
        "%d.%m.%Y %H:%M:%S"
    )
    a["search"] = " ".join(a.values()).casefold()
    return a


def matches(a, mode, query):
    return (
        not mode or KEYS[mode] in (a["kind"], a["route"], a["device"], a["proto"])
    ) and query in a["search"]


@lru_cache(2048)
def width(ch):
    return (
        0
        if unicodedata.combining(ch)
        else 2
        if unicodedata.east_asian_width(ch) in "WF"
        else 1
    )


def clip(text, n):
    if n <= 0:
        return ""
    used = 0
    cut = 0
    for i, ch in enumerate(text):
        used += width(ch)
        if used > n:
            return text[:cut] + "…"
        if used < n:
            cut = i + 1
    return text


def description(a, expanded=False):
    addr = a["ip"] or "Нет IP"
    if ":" in addr:
        addr = f"[{addr}]"
    if a["srcPort"]:
        addr += ":" + a["srcPort"]
    device = a["device"] + (" #" + a["app"] if a["app"] != "0" else "")
    info = [
        ("Клиент", f"{a['owner']} / {device}  {a['model']}"),
        ("Маршрут", f"{addr} → {a['entry']} → {a['proto']} {a['target']}"),
        ("Событие", f"{a['date']} Алматы   {a['status']} / {a['route']}"),
        (
            "Формат" if a["kind"] == "sub" else "Профили",
            a["profile"]
            if a["device"] != "Без метки"
            else "У Xray нет привязки к ключу приложения",
        ),
    ]

    if expanded:
        info[1:2] = [
            ("Источник", addr),
            ("Вход", a["entry"]),
            ("Назначение", a["proto"] + " " + a["target"]),
            ("Выход", a["route"]),
        ]
    return info


def clipboard(text):
    cmd = (
        ["wl-copy"]
        if os.getenv("WAYLAND_DISPLAY") and shutil.which("wl-copy")
        else ["xclip", "-selection", "clipboard"]
    )
    subprocess.run(
        cmd, input=text.encode(), check=True, timeout=2, stderr=subprocess.DEVNULL
    )


def counters():
    """Linux default IPv4 route, lowest metric. Never add bridge and device totals."""
    with open("/proc/net/route") as routes:
        routes.readline()
        choices = [
            (int(r[6]), r[0])
            for r in map(str.split, routes)
            if len(r) >= 8 and r[1] == r[7] == "00000000" and int(r[3], 16) & 1
        ]
    if choices:
        name = min(choices)[1]
        with open("/proc/net/dev") as dev:
            for line in dev:
                iface, _, data = line.rpartition(":")
                if iface.strip() == name:
                    values = data.split()
                    return name, tuple(
                        int(values[i]) for i in (0, 8, 1, 9, 2, 10, 3, 11)
                    )


def speed(mbps):
    return f"{mbps * 1000:.1f} Кбит/с" if 0 < mbps < 0.1 else f"{mbps:.2f} Мбит/с"


def volume(n):
    for unit in ("Б", "КБ", "МБ", "ГБ", "ТБ"):
        if n < 1000 or unit == "ТБ":
            return f"{n:.2f} {unit}"
        n /= 1000


class Meter:
    def __init__(self):
        self.name = ""
        self.samples = deque(maxlen=1000)
        self.last = None
        self.due = 0
        self.span = 60

    def poll(self):
        try:
            reading = counters()
        except (OSError, ValueError, IndexError):
            reading = None
        self.record(time.monotonic(), reading)

    def record(self, now, reading):
        self.due = now + 1
        name, values = reading or ("", ())
        if self.last:
            then, old = self.last
            dt = now - then
            if (
                name != self.name
                or not 0 < dt <= 3
                or any(x < y for x, y in zip(values, old))
            ):
                self.samples.clear()
            else:
                diff = tuple(x - y for x, y in zip(values, old))
                self.samples.append((then, now, diff))
        self.name = name
        self.last = (now, values) if name else None

    def summary(self, columns):
        end = self.last[0]
        start = end - self.span
        bins = [[0.0] * columns for _ in range(2)]
        seconds = [0.0] * columns
        totals = [0.0] * 8
        peak = [0.0, 0.0]
        step = self.span / columns
        for a, b, delta in reversed(self.samples):
            if b <= start:
                break
            dt = b - a
            for i, n in enumerate(delta):
                totals[i] += n * (b - max(a, start)) / dt
            rates = [n * 8e-6 / dt for n in delta[:2]]
            for i, r in enumerate(rates):
                peak[i] = max(peak[i], r)
            for j in range(
                max(0, int((a - start) / step)),
                min(columns, int((b - start) / step) + 1),
            ):
                elapsed = max(
                    0, min(b, start + (j + 1) * step) - max(a, start + j * step)
                )
                seconds[j] += elapsed
                for i in (0, 1):
                    bins[i][j] += rates[i] * elapsed
        for i in (0, 1):
            bins[i] = [n / s if s else None for n, s in zip(bins[i], seconds)]
        return bins, totals, peak, sum(seconds)

    def draw(self, view, large):
        p, w, h = view.put, view.w, view.h
        if large:
            p(0, 0, " ▟█ FREENET 98 ", BRAND, strong=True)
            p(0, 16, "СЕТЬ ХОСТА", ICE, strong=True)
            p(0, w - 19, "1 / 5 / 15 мин", DIM)
            p(1, 1, f"{self.name}   Окно {self.span // 60} мин   Шаг 1 с", LABEL)
            p(h - 1, 0, " G журнал   Tab интервал   Q выход", LABEL)
        if not self.samples:
            p(
                2 if large else 1,
                1,
                ("Замер " + self.name + "…")
                if self.name
                else "Нет интерфейса с маршрутом IPv4",
                GOLD,
            )
            return
        n = w - 12 if large else (w - 17) // 2 - 16
        bins, totals, peak, duration = self.summary(n)
        scale = max(peak) or 0.1
        unit = 10 ** math.floor(math.log10(scale))
        scale = next(
            k * unit
            for k in (1, 1.25, 1.5, 2, 3, 4, 5, 7.5, 10, 12)
            if k * unit >= scale
        )
        a, b, d = self.samples[-1]
        if not large:
            p(1, 1, clip(self.name, 11), DIM)
        height = (h - 9) // 2
        for i, (title, tint) in enumerate((("↓", MINT), ("↑", ICE))):
            rate = speed(d[i] * 8e-6 / (b - a))
            if not large:
                x = 13 + i * (n + 18)
                p(1, x, title + " " + rate, tint, 16, True)
                p(
                    1,
                    x + 16,
                    "".join(
                        " " if not r else "▁▂▃▄▅▆▇█"[min(7, int(r * 8 / scale))]
                        for r in bins[i]
                    ),
                    tint,
                )
                continue
            y = 3 + i * (height + 2)
            p(
                y,
                1,
                title + (" Приём  " if not i else " Отдача ") + rate,
                tint,
                strong=True,
            )
            p(y, 26, "Пик " + speed(peak[i]), BASE)
            if w >= 70:
                p(y, 47, "Среднее " + speed(totals[i] * 8e-6 / duration), DIM)
            if w >= 90:
                p(y, 73, volume(totals[i]), LILAC)
            for row in range(height):
                level = height - row - 1
                p(
                    y + 1 + row,
                    0,
                    f"{scale:8.3g} "
                    if not row
                    else "       0 "
                    if not level
                    else "         ",
                    DIM,
                )
                p(y + 1 + row, 9, "│", LINE)
                for j, r in enumerate(bins[i]):
                    k = (
                        0
                        if r is None
                        else max(0, min(8, round(8 * (height * r / scale - level))))
                    )
                    if k:
                        p(y + 1 + row, 10 + j, " ▁▂▃▄▅▆▇█"[k], tint)
                    elif not level or (row == height // 2 and j % 3 == 0):
                        p(y + 1 + row, 10 + j, "─" if not level else "┄", LINE)
        p(
            2,
            1,
            f"Мбит/с   Данные за {duration:.0f} с",
            DIM,
        )
        p(2, w - 10, "сейчас ↓", ICE)
        if w >= 72:
            p(2, 32, f"← {self.span // 60} мин назад", DIM)
        p(
            h - 3,
            1,
            f"Ошибки {sum(totals[4:6]):.0f}   Отброшено {sum(totals[6:]):.0f}   Пакетов/с {(d[2] + d[3]) / (b - a):.0f}",
            GOLD if sum(totals[4:]) else DIM,
        )
        p(h - 2, 1, "Весь интерфейс, включая локальную сеть", DIM)


class Journal:
    def __init__(self, win):
        self.win = win
        self.meter = Meter()
        self.graph = False
        self.rows = []
        self.items = []
        self.mode = self.pos = self.start = 0
        self.query = self.notice = self.warning = ""
        self.paused = self.edit = self.full = False
        self.updated = self.due = 0
        self.pending = None
        self.size = 1
        self.colors = c.COLORS >= 256 if c.has_colors() else False
        if self.colors:
            for i, (fg, bg) in enumerate(PALETTE, 1):
                c.init_pair(i, fg, bg)
            win.bkgd(" ", c.color_pair(BASE + 1))
        win.timeout(200)
        win.keypad(True)
        try:
            c.curs_set(0)
        except c.error:
            pass

    def put(self, y, x, text, color=BASE, n=None, strong=False):
        if not text or y < 0 or y >= self.h or x >= self.w:
            return
        limit = self.w - x - (y == self.h - 1)
        attr = (
            c.color_pair(color + 1)
            if self.colors
            else c.A_REVERSE
            if color in (BRAND, PICK, TAG)
            else 0
        )
        self.win.addstr(
            y,
            x,
            clip(text, min(n, limit) if n is not None else limit),
            attr | (c.A_BOLD if strong else 0),
        )

    def filter(self):
        q = self.query.casefold().strip()
        self.items = [a for a in self.rows if matches(a, self.mode, q)]
        self.pos = self.start = 0

    def draw(self):
        self.h, self.w = h, w = self.win.getmaxyx()
        self.win.erase()
        p = self.put
        if w < 48 or h < 15:
            p(0, 0, "Увеличьте окно до 48×15   Q выход", GOLD)
            self.win.refresh()
            return
        if self.graph:
            self.meter.draw(self, True)
            self.win.refresh()
            return
        rows = self.items
        count = len(rows)
        blocked = sum(a["route"] == "blocked" for a in rows)
        unknown = sum(a["device"] == "Без метки" for a in rows)
        p(0, 0, " ▟█ FREENET 98 ", BRAND, strong=True)
        p(0, 16, "ЖУРНАЛ СЕТИ", ICE, strong=True)
        state, color = (
            ("ОШИБКА", RED)
            if self.warning
            else ("ПАУЗА", GOLD)
            if self.paused
            else ("LIVE", MINT)
            if self.updated
            else ("ЗАГРУЗКА", DIM)
        )
        p(0, w - 19, "◆ " + state, color, strong=True)
        p(0, w - 9, self.updated or "        ", DIM)
        if w >= 85:
            # Each bar counts matching records in one of the last 24 minutes.
            bins = [0] * 24
            now = int(time.time() / 60)
            for a in rows:
                age = now - int(a["time"]) // 60000
                if 0 <= age < 24:
                    bins[23 - age] += 1
            peak = max(bins) or 1
            p(0, w - 54, "24м ", DIM)
            p(
                0,
                w - 50,
                "".join(" ▁▂▃▄▅▆▇█"[(v * 8 + peak - 1) // peak] for v in bins),
                LILAC,
            )
        if w >= 77:
            self.meter.draw(self, False)
        else:
            p(1, 1, "G сеть   " + self.meter.name, ICE)
        if w >= 116:
            p(0, 29, f"{count}  Блок {blocked}  Без метки {unknown}", DIM)
        p(2, 0, " " * w, STRIPE)
        if w >= 94 and not self.edit and not self.query:
            x = 0
            for i, name in enumerate(MODES):
                label = f" {i + 1} {name} "
                p(2, x, label, TAG if self.mode == i else LABEL)
                x += len(label)
        else:
            name = f" {self.mode + 1} {MODES[self.mode]} "
            p(2, 0, name, TAG)
            p(
                2,
                len(name) + 1,
                "/ "
                + (
                    self.query + ("▏" if self.edit else "")
                    if self.edit or self.query
                    else "Поиск   Tab фильтр"
                ),
                LABEL,
            )
        top = 4
        lines = min(h - 7, 12) if self.full else 5
        bottom = h - lines - 2
        self.size = bottom - top
        self.start = max(0, min(self.start, self.pos))
        if self.pos >= self.start + self.size:
            self.start = self.pos - self.size + 1
        cols = [
            ("date", "ВРЕМЯ", 9, DIM),
            ("owner", "КЛИЕНТ", min(18, max(10, w // 8)), ICE),
        ]
        if w >= 92:
            cols.append(("device", "УСТРОЙСТВО", min(20, w // 7), BASE))
        if w >= 114:
            cols.append(("ip", "IP КЛИЕНТА", 16, DIM))
        if w >= 70:
            cols.append(("kind", "ВХОД", 8, LILAC))
        cols.append(("proto", "СЕТЬ", 6, MINT))
        cols.append(("target", "НАЗНАЧЕНИЕ", w - sum(v[2] for v in cols) - 3, BASE))
        x = 2
        for _, title, n, _ in cols:
            p(3, x, title, DIM, n - 1, True)
            x += n
        for y, a in enumerate(rows[self.start : self.start + self.size], top):
            selected = self.start + y - top == self.pos
            deny = a["route"] == "blocked"
            if selected:
                p(y, 0, " " * w, PICK)
            p(
                y,
                0,
                "×" if deny else "›" if selected else "│",
                RED if deny else ICE if selected else LINE,
            )
            x = 2
            for key, _, n, tint in cols:
                value = a[key]
                if key == "date":
                    value = value[-8:]
                if key == "kind":
                    value = value.upper()
                if key == "owner" and a["device"] == "Без метки":
                    value, tint = "Без метки", GOLD
                if key == "device" and value == "Без метки":
                    value = ""
                if key == "target" and deny:
                    tint = RED
                if key == "proto" and value == "UDP":
                    tint = GOLD
                p(
                    y,
                    x,
                    value,
                    PICK if selected else tint,
                    n - 1,
                    selected or key == "owner",
                )
                x += n
        if not rows:
            p(top, 2, "Нет совпадений" if self.updated else "Ожидание данных", DIM)
        p(bottom, 0, "─" * w, LINE)
        if rows:
            a = rows[self.pos]
            p(
                bottom,
                2,
                f" {self.pos + 1}/{count}  {a['status']} ",
                RED if a["route"] == "blocked" else MINT,
            )
            p(bottom, w - 23, " " + a["date"] + " ", DIM)
            y = bottom + 1
            for name, value in description(a, self.full):
                p(y, 1, name, LILAC, 10)
                while y < h - 2:
                    piece = clip(value, w - 13)
                    p(y, 12, piece, BASE)
                    y += 1
                    if not self.full or piece == value:
                        break
                    value = value[len(piece) - 1 :]
                if y >= h - 2:
                    break
        p(
            h - 2,
            1,
            self.notice
            or safe(self.warning)
            or (
                "Enter сохранить   Esc отменить"
                if self.edit
                else "↑↓ выбор   Enter детали   Space пауза   C копировать   R обновить"
            ),
            GOLD if self.notice or self.warning else DIM,
        )
        p(h - 1, 0, " " * (w - 1), STRIPE)
        p(
            h - 1,
            0,
            " G сеть   Q выход   / поиск   Tab фильтр   1-8 режим   Esc сброс   PgUp PgDn страницы",
            LABEL,
        )
        if w >= 108 and not self.edit and not self.notice and not self.warning:
            p(h - 2, w - 34, "Профили указаны предположительно", DIM)
        self.win.refresh()

    def key(self, k):
        self.notice = ""
        if k == c.KEY_RESIZE:
            return
        if self.edit:
            if k in ("\n", "\r", c.KEY_ENTER, "\x1b"):
                if k == "\x1b":
                    self.query = self.saved
                self.edit = False
            elif k in (c.KEY_BACKSPACE, "\x7f", "\b"):
                self.query = self.query[:-1]
            elif isinstance(k, str) and k.isprintable():
                self.query = (self.query + k)[:100]
            self.filter()
            return
        if isinstance(k, str):
            k = k.lower()
        if k in ("q", "й"):
            return True
        if k in ("g", "п"):
            self.graph = not self.graph
            return
        if self.graph:
            if k == "\x1b":
                self.graph = False
            if k == "\t":
                self.meter.span = {60: 300, 300: 900, 900: 60}[self.meter.span]
            return
        if k == "/":
            self.edit = True
            self.saved = self.query
        elif k == "\x1b":
            if self.full:
                self.full = False
            else:
                self.mode = 0
                self.query = ""
                self.filter()
        elif k == "\t" or isinstance(k, str) and k in "12345678":
            self.mode = (self.mode + 1) % 8 if k == "\t" else int(k) - 1
            self.filter()
        elif k in (" ", "r", "к"):
            self.paused = not self.paused if k == " " else False
            self.due = 0
        elif self.items:
            moves = {
                c.KEY_UP: -1,
                c.KEY_DOWN: 1,
                "j": 1,
                "k": -1,
                c.KEY_PPAGE: -self.size,
                c.KEY_NPAGE: self.size,
                c.KEY_HOME: -len(self.items),
                c.KEY_END: len(self.items),
            }
            if k in moves:
                self.pos = max(0, min(len(self.items) - 1, self.pos + moves[k]))
                self.paused = True
            elif k in ("\n", "\r", c.KEY_ENTER):
                self.full = not self.full
                self.paused = True
            elif k in ("c", "с"):
                try:
                    clipboard(
                        "\n".join(
                            f"{n}  {v}" for n, v in description(self.items[self.pos])
                        )
                    )
                    self.notice = "Запись скопирована"
                except (OSError, subprocess.SubprocessError):
                    self.notice = "Буфер обмена недоступен"

    def run(self):
        with ThreadPoolExecutor(max_workers=1) as pool:
            dirty = True
            while True:
                if self.pending and self.pending.done():
                    if not self.paused:
                        try:
                            self.rows, self.warning = self.pending.result()
                            self.updated = datetime.now(TZ).strftime("%H:%M:%S")
                            self.filter()
                        except (OSError, ValueError, KeyError, TypeError):
                            self.warning = "Нет данных от FreeNet. Повтор через 5 с"
                    self.pending = None
                    dirty = True
                if (
                    not self.pending
                    and not self.paused
                    and time.monotonic() >= self.due
                ):
                    self.pending = pool.submit(read_events)
                    self.due = time.monotonic() + 5
                if time.monotonic() >= self.meter.due:
                    self.meter.poll()
                    dirty = True
                if dirty:
                    self.draw()
                    dirty = False
                try:
                    k = self.win.get_wch()
                except c.error:
                    continue
                if self.key(k):
                    return
                dirty = True


def launch():
    args = [sys.executable, str(Path(__file__).resolve()), "--terminal"]
    for name in (
        "konsole",
        "kitty",
        "alacritty",
        "foot",
        "gnome-terminal",
        "xfce4-terminal",
        "xterm",
    ):
        if shutil.which(name):
            flags = {
                "konsole": ["-p", "TerminalColumns=136", "-p", "TerminalRows=36", "-e"],
                "kitty": [],
                "foot": [],
                "gnome-terminal": ["--"],
                "xfce4-terminal": ["-x"],
            }.get(name, ["-e"])
            os.execvp(name, [name, *flags, *args])
    raise SystemExit("Для журнала нужен терминал")


if __name__ == "__main__":
    if (
        not (sys.stdin.isatty() and sys.stdout.isatty())
        and "--terminal" not in sys.argv
    ):
        launch()
    try:
        c.wrapper(lambda win: Journal(win).run())
    except KeyboardInterrupt:
        pass
