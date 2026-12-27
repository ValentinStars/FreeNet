# FreeNet 98

Self-hosted subscription manager for Xray. Linux, Python 3.12, SQLite, local admin panel.

Run in local preview mode with an empty data directory.

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements.lock
FREENET_HOME="$PWD/.demo" .venv/bin/python freenet.py
```

Open http://127.0.0.1:19798/ and use the key in .demo/admin.key.
Never expose the admin port. A live Xray integration is required to issue working credentials.
