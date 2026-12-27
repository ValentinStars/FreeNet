"""Consistent, encrypted, local snapshots of panel data. Never include VPN server keys."""

import argparse
import os
import shutil
import sqlite3
import subprocess
import tarfile
import tempfile
from pathlib import Path

FILES = [
    "state.db",
    "admin.key",
    "binding.key",
    "public.json",
    "live.json",
    "server.json",
]


def export(src, target):
    with tempfile.TemporaryDirectory(dir=src) as temp:
        root = Path(temp)
        origin = sqlite3.connect(src / "state.db")
        snap = sqlite3.connect(root / "state.db")
        try:
            origin.backup(snap)
        finally:
            origin.close()
            snap.close()
        with tarfile.open(root / "panel.tar", "w") as out:
            out.add(root / "state.db", arcname="state.db")
            for name in FILES[1:]:
                if (src / name).is_file():
                    out.add(src / name, arcname=name)
        subprocess.run(
            [
                "gpg",
                "--symmetric",
                "--cipher-algo",
                "AES256",
                "--output",
                target,
                root / "panel.tar",
            ],
            check=True,
        )


def restore(source, target):
    if target.exists():
        raise ValueError("Нужна новая папка")
    with tempfile.TemporaryDirectory(dir=target.parent) as temp:
        root = Path(temp)
        subprocess.run(
            ["gpg", "--output", root / "panel.tar", "--decrypt", source], check=True
        )
        with tarfile.open(root / "panel.tar", "r:") as data:
            for member in data:
                if member.name not in FILES or not member.isfile():
                    raise ValueError("unexpected file")
                with (root / member.name).open("xb") as f:
                    shutil.copyfileobj(data.extractfile(member), f)
        (root / "panel.tar").unlink()
        if not all((root / name).is_file() for name in FILES[:2]):
            raise ValueError("incomplete archive")
        db = sqlite3.connect(root / "state.db")
        try:
            if db.execute("pragma integrity_check").fetchone()[0] != "ok":
                raise ValueError("SQLite")
            db.execute("select id from subs limit 1")
        finally:
            db.close()
        root.rename(target)


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("archive", type=Path)
    parser.add_argument("--restore", type=Path)
    args = parser.parse_args()
    if args.restore:
        restore(args.archive, args.restore)
    else:
        export(
            Path(os.getenv("FREENET_HOME", Path.home() / ".local/share/freenet98")),
            args.archive,
        )
