"""Import public transport metadata, discarding original user UUIDs."""

import json
import os
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit


def main():
    os.umask(0o077)
    dest = Path.home() / ".local/share/freenet98"
    dest.mkdir(mode=0o700, parents=True, exist_ok=True)
    cfg = {}
    for t in ("tls", "reality"):
        u = urlsplit((Path.home() / "vless-qr" / (t + ".txt")).read_text().strip())
        if (
            u.scheme != "vless"
            or not u.hostname
            or u.hostname != cfg.get("host", u.hostname)
        ):
            raise ValueError("host")
        cfg["host"] = u.hostname
        params = dict(parse_qsl(u.query))
        if params["security"] != t:
            raise ValueError(t)
        cfg[t] = dict(port=u.port, params=params)
    (dest / "public.json").write_text(json.dumps(cfg))
    (dest / "live.json").write_text(
        json.dumps(
            dict(
                socket="/run/freenet-xray/api.sock",
                tags=dict(tls="freenet-tls", reality="freenet-reality"),
            )
        )
    )


if __name__ == "__main__":
    main()
