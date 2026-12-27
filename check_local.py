"""Local integration with an ephemeral Xray pair. No external requests."""

import json
import subprocess
import tempfile
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import engine


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"connected")

    def log_message(self, *args):
        pass


def main():
    uid = str(uuid.uuid4())
    test = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=test.serve_forever, daemon=True).start()
    engine.API = "127.0.0.1:19890"
    server = engine.config(
        json.dumps(
            {
                "inbounds": [
                    dict(
                        tag=t,
                        listen="127.0.0.1",
                        port=19891 + i,
                        protocol="vless",
                        settings=dict(decryption="none"),
                    )
                    for i, t in enumerate(("tls", "reality"))
                ],
                "outbounds": [dict(protocol="freedom")],
            }
        ),
        [(uid, 1, ["tls"])],
    )
    client = json.dumps(
        dict(
            inbounds=[dict(listen="127.0.0.1", port=19893, protocol="http")],
            outbounds=[
                dict(
                    protocol="vless",
                    settings=dict(
                        vnext=[
                            dict(
                                address="127.0.0.1",
                                port=19891,
                                users=[dict(id=uid, encryption="none")],
                            )
                        ]
                    ),
                )
            ],
        )
    )
    procs = []
    with tempfile.TemporaryDirectory() as d:
        try:
            for name, cfg in [("server", server), ("client", client)]:
                p = Path(d) / (name + ".json")
                p.write_text(cfg)
                procs.append(
                    subprocess.Popen(
                        ["xray", "run", "-c", p], stdout=subprocess.DEVNULL
                    )
                )
            time.sleep(0.7)
            assert all(p.poll() is None for p in procs)
            assert (
                subprocess.check_output(
                    [
                        "curl",
                        "-qsS",
                        "--noproxy",
                        "",
                        "-m",
                        "4",
                        "-x",
                        "http://127.0.0.1:19893",
                        "http://127.0.0.1:" + str(test.server_port),
                    ]
                )
                == b"connected"
            )
            stats = json.loads(
                subprocess.check_output(
                    ["xray", "api", "statsquery", "--server=" + engine.API]
                )
            )
            count = sum(
                int(i.get("value", 0)) for i in stats["stat"] if uid in i["name"]
            )
            assert count > 0
            print("Loopback VLESS + StatsService OK", count)
        finally:
            for p in procs:
                p.terminate()
                p.wait()
            test.shutdown()
            test.server_close()


if __name__ == "__main__":
    main()
