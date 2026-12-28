"""Read-only desktop companion. Requires PyQt6. No admin credential needed."""

import json
import os
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QColor
from PyQt6.QtNetwork import QLocalSocket
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QPlainTextEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

TZ = ZoneInfo("Asia/Almaty")
COLUMNS = (
    "Дата и время",
    "Подписка",
    "Устройство",
    "IP клиента",
    "Вход",
    "Протокол",
    "Назначение",
    "Результат",
)
STYLE = """
QWidget { background:#151b24; color:#dce5f2; font:13px 'Noto Sans'; }
QLabel#title { color:#f6faff; font-size:21px; font-weight:bold; }
QLabel#hint { color:#a6b6cd; font-size:12px; }
QLabel#state { color:#66e4c6; font-weight:bold; }
QLineEdit,QComboBox,QPushButton,QPlainTextEdit {background:#222d3d; padding:7px; border:1px solid #38485d; border-radius:5px;}
QPushButton:hover { border-color:#59bde6; }
QPushButton:checked { background:#704e26; }
QPushButton:disabled {color:#8290a0}
QHeaderView::section {background:#243246; color:#b8d2ec; padding:7px; border:none; border-right:1px solid #35445a; font-weight:bold;}
QTableWidget {background:#111720; alternate-background-color:#1a2331; border:1px solid #38485d;selection-background-color:#164f72; selection-color:white;}
QTableWidget::item{padding:3px;}
QPlainTextEdit{font-family:monospace;background:#111720;}
"""


def fields(a):
    return (
        datetime.fromtimestamp(a["time"] / 1000, TZ).strftime("%d.%m.%y %H:%M:%S"),
        a["owner"],
        a["device"] + (f" №{a['app']}" if a["app"] else ""),
        a["ip"] or "Нет данных",
        a["entry"],
        a["proto"],
        a["target"],
        a["status"],
    )


class LogWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("FreeNet 98   /   Журнал сети")
        self.resize(1250, 720)
        self.setStyleSheet(STYLE)
        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        def bar():
            b = QHBoxLayout()
            layout.addLayout(b)
            return b

        def label(text, name):
            w = QLabel(text)
            w.setObjectName(name)
            w.setTextFormat(Qt.TextFormat.PlainText)
            return w

        top = bar()
        top.addWidget(label("FreeNet 98   /   Журнал сети", "title"))
        top.addStretch()
        self.state = label("Загрузка", "state")
        top.addWidget(self.state)
        controls = bar()
        self.query = QLineEdit()
        self.query.setPlaceholderText(
            "Поиск по имени, устройству, IP, адресу или порту"
        )
        controls.addWidget(self.query, 1)
        self.kind = QComboBox()
        self.kind.addItems(["Все входы", "TLS", "REALITY", "Подписки"])
        controls.addWidget(self.kind)
        self.net = QComboBox()
        self.net.addItems(["Все события", "TCP", "UDP", "Блокировка", "Без метки"])
        controls.addWidget(self.net)
        self.pause = QPushButton("Пауза")
        self.pause.setCheckable(True)
        controls.addWidget(self.pause)
        self.table = t = QTableWidget(0, len(COLUMNS))
        t.setHorizontalHeaderLabels(COLUMNS)
        t.verticalHeader().hide()
        t.verticalHeader().setDefaultSectionSize(30)
        t.setAlternatingRowColors(True)
        t.setShowGrid(False)
        t.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        t.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        t.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        for i, width in enumerate([156, 116, 159, 147, 160, 95, 188, 124]):
            t.setColumnWidth(i, width)
        t.horizontalHeader().setSectionResizeMode(6, QHeaderView.ResizeMode.Interactive)
        t.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(t, 1)
        info = bar()
        self.note = label("Время Алматы", "hint")
        info.addWidget(self.note, 1)
        self.copy = QPushButton("Копировать запись")
        self.copy.setEnabled(False)
        info.addWidget(self.copy)
        self.details = QPlainTextEdit()
        self.details.setReadOnly(True)
        self.details.setMaximumHeight(145)
        layout.addWidget(self.details)
        hint = label(
            "Привязка по ключу приложения. Его копии неразличимы. Xray не сообщает точный режим клиента и путь внутри HTTPS.",
            "hint",
        )
        hint.setWordWrap(True)
        layout.addWidget(hint)
        self.records = []
        self.visible_rows = []
        self.warning = ""
        self.query.textChanged.connect(self.render)
        self.kind.currentIndexChanged.connect(self.render)
        self.net.currentIndexChanged.connect(self.render)
        self.pause.toggled.connect(self.toggle)
        self.copy.clicked.connect(
            lambda: QApplication.clipboard().setText(self.details.toPlainText())
        )
        t.currentCellChanged.connect(self.select_row)
        t.cellClicked.connect(lambda *_: self.pause.setChecked(True))
        self.socket = QLocalSocket(self)
        self.socket.disconnected.connect(self.receive)
        self.socket.errorOccurred.connect(self.failure)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(5000)
        self.refresh()

    def toggle(self, paused):
        self.pause.setText("Продолжить" if paused else "Пауза")
        self.state.setText("Пауза" if paused else "Обновление")
        if not paused:
            self.refresh()

    def refresh(self):
        if (
            self.pause.isChecked()
            or self.isMinimized()
            or self.socket.state() != QLocalSocket.LocalSocketState.UnconnectedState
        ):
            return
        home = Path(
            os.environ.get("FREENET_HOME", Path.home() / ".local/share/freenet98")
        )
        self.socket.connectToServer(str(home / "journal.sock"))

    def failure(self, err):
        if err != QLocalSocket.LocalSocketError.PeerClosedError:
            self.state.setText("Нет связи с FreeNet")

    def receive(self):
        buf = bytes(self.socket.readAll())
        if self.pause.isChecked():
            return
        try:
            result = json.loads(buf)
            self.records = result["events"]
            self.warning = result["warning"]
            self.render()
        except (ValueError, TypeError, KeyError):
            self.state.setText("Нет данных от FreeNet")

    def render(self):
        query = self.query.text().strip().casefold()
        kind = ["", "tls", "reality", "sub"][self.kind.currentIndex()]
        net = self.net.currentText() if self.net.currentIndex() else ""
        self.visible_rows = []
        for a in self.records:
            if kind and a["kind"] != kind:
                continue
            if net and net not in (a["proto"], a["device"], a["status"]):
                continue
            f = fields(a)
            if (
                query
                and query
                not in (
                    " ".join(f)
                    + " "
                    + a["route"]
                    + " "
                    + a["profile"]
                    + " "
                    + a["model"]
                ).casefold()
            ):
                continue
            self.visible_rows.append((a, f))
        t = self.table
        t.setUpdatesEnabled(False)
        t.blockSignals(True)
        t.setRowCount(len(self.visible_rows))
        for i, (a, f) in enumerate(self.visible_rows):
            for j, value in enumerate(f):
                cell = QTableWidgetItem(value)
                if j in (1, 4, 7):
                    cell.setForeground(
                        QColor(
                            "#ff9488"
                            if a["route"] == "blocked"
                            else {1: "#80d6ff", 4: "#c4b1ff", 7: "#6de4b5"}[j]
                        )
                    )
                t.setItem(i, j, cell)
        t.blockSignals(False)
        t.setUpdatesEnabled(True)
        if self.visible_rows:
            t.selectRow(0)
        self.select_row(0)
        self.note.setText(
            self.warning
            or "Время Алматы   /   Выберите строку, чтобы остановить обновление"
        )
        self.state.setText(
            ("Пауза" if self.pause.isChecked() else "Каждые 5 с")
            + f"   /   Строк {len(self.visible_rows)}"
        )

    def select_row(self, row, *_):
        self.copy.setEnabled(0 <= row < len(self.visible_rows))
        if not self.copy.isEnabled():
            self.details.setPlainText("По заданным фильтрам записей нет.")
            return
        a, f = self.visible_rows[row]
        src = f[3] + (" (порт " + a["srcPort"] + ")" if a["srcPort"] else "")
        title = "Формат" if a["kind"] == "sub" else "Возможные профили"
        self.details.setPlainText(
            f"{f[0]}   {f[1]} / {f[2]}   {a['model']}\n{src}  →  {f[4]}  →  {f[5]} {f[6]}  →  {a['route']}\n{f[7]}\n{title}   {a['profile']}"
        )


if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = LogWindow()
    window.show()
    sys.exit(app.exec())
