import secrets
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import archive
from freenet import Store


class TestBackup(unittest.TestCase):
    def test_archive(self):
        cmd = subprocess.run
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            phrase = secrets.token_bytes(24).hex().encode()
            src = folder / "source"
            dst = folder / "restore"
            file = folder / "panel.gpg"
            store = Store(src)
            store.mutate(
                dict(
                    op="create",
                    name="test",
                    quota=203,
                    slots=1,
                    title="test",
                    note="",
                    profiles=["tls"],
                )
            )
            store.db.close()

            def gpg(args, **kwargs):
                cmd(
                    [
                        "gpg",
                        "--homedir",
                        d,
                        "--batch",
                        "--pinentry-mode",
                        "loopback",
                        "--passphrase-fd",
                        "0",
                        *args[1:],
                    ],
                    input=phrase,
                    **kwargs,
                )

            with patch.object(archive.subprocess, "run", gpg):
                archive.export(src, file)
                archive.restore(file, dst)
            new = Store(dst)
            self.assertTrue(new.binding == store.binding and new.key == store.key)
            self.assertEqual(new.state()["subs"][0]["quota"], 203000000000)
            new.db.close()
