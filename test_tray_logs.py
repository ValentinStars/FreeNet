import curses
import unittest
from unittest.mock import Mock, patch

from tray_logs import Journal, clip, description, prepare, width


class JournalTest(unittest.TestCase):
    def setUp(self):
        self.win = Mock()
        with patch("curses.has_colors", return_value=False):
            self.view = Journal(self.win)
        sample = dict(
            time=1700000000000,
            ip="2001:db8::1",
            srcPort="12345",
            owner="Тест",
            app=1,
            device="ПК",
            model="",
            entry="VLESS TLS 443",
            route="direct",
            proto="TCP",
            kind="tls",
            target="example.org:443",
            profile="Профиль",
            status="Принято",
        )
        self.view.rows = [
            prepare(sample),
            prepare(
                dict(
                    sample,
                    owner="Не определён",
                    device="Без метки",
                    app=0,
                    route="blocked",
                    proto="UDP",
                )
            ),
        ]
        self.view.filter()

    def test_controls(self):
        v = self.view
        v.key(curses.KEY_DOWN)
        self.assertTrue(v.paused)
        self.assertEqual(v.pos, 1)
        v.key("6")
        self.assertEqual(len(v.items), 1)
        self.assertEqual(v.items[0]["route"], "blocked")
        v.key("1")
        for k in "/тест\n":
            v.key(k)
        self.assertEqual(len(v.items), 1)
        v.key("\x1b")
        self.assertEqual(len(v.items), 2)
        self.assertIn(
            "[2001:db8::1]:12345", dict(description(v.items[0], True))["Источник"]
        )

    def test_layout(self):
        for h, w in [(10, 30), (15, 48), (22, 80), (36, 136)]:
            self.win.getmaxyx.return_value = h, w
            for self.view.full in (False, True):
                self.win.reset_mock()
                self.view.draw()
                for call in self.win.addstr.call_args_list:
                    y, x, text, _ = call.args
                    self.assertLess(y, h)
                    self.assertLessEqual(x + sum(map(width, text)), w)

    def test_safe_text(self):
        self.assertEqual(clip("猫猫猫", 4), "猫…")
        self.assertNotIn("\x1b", prepare(dict(time=0, owner="\x1b[2J"))["owner"])
