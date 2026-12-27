"""Render only profiles granted to a specific installation."""

import base64
import json
import secrets
from urllib.parse import quote, urlencode

NAMES = {
    "tls": "🇰🇿 Козохистан 443 мгц",
    "reality": "🇰🇿 Козохистан через сервера самсунь",
    "split_reality": "😎 Козохистан на половину через сервера самсунь",
    "split_tls": "🛸 Козохистан на половину 433 мгц",
    "auto": "🎲 Автовыбор",
}


def b64(s):
    return base64.b64encode(s.encode()).decode()


def transports(names):
    return [
        t
        for t in ("tls", "reality")
        if t in names or "split_" + t in names or "auto" in names
    ]


def render(cfg, uid, names, fmt):
    def endpoint(t):
        p = cfg[t]
        return cfg["host"], p["port"], p["params"]

    if fmt != "json":
        lines = []
        for t in ("tls", "reality"):
            if t in names:
                host, port, params = endpoint(t)
                lines.append(
                    f"vless://{uid}@{host}:{port}?{urlencode(params)}#{quote(NAMES[t])}"
                )
        if not lines:
            raise ValueError("Для этого формата нужны обычные профили")
        body = "\n".join(lines)
        return b64(body) if fmt == "base64" else body

    def proxy(t):
        host, port, p = endpoint(t)
        opts = {"serverName": p["sni"], "fingerprint": p.get("fp", "chrome")}
        if t == "reality":
            opts.update(publicKey=p["pbk"], shortId=p["sid"], spiderX=p.get("spx", "/"))
        elif p.get("alpn"):
            opts["alpn"] = p["alpn"].split(",")
        return dict(
            tag=t,
            protocol="vless",
            settings=dict(
                vnext=[
                    dict(
                        address=host,
                        port=port,
                        users=[dict(id=uid, encryption="none", flow=p.get("flow", ""))],
                    )
                ]
            ),
            streamSettings={"network": "tcp", "security": t, t + "Settings": opts},
        )

    result = []
    for name in names:
        title = NAMES[name]
        routes = {"rules": []}
        item = {}
        outs = [proxy(t) for t in transports([name])]
        if name.startswith("split_"):
            routes.update(
                domainStrategy="IPIfNonMatch",
                rules=[
                    dict(
                        type="field",
                        domain=[
                            "geosite:category-ru",
                            "domain:ru",
                            "domain:su",
                            "domain:xn--p1ai",
                        ],
                        outboundTag="direct",
                    ),
                    dict(
                        type="field",
                        ip=["geoip:private", "geoip:ru"],
                        outboundTag="direct",
                    ),
                ],
            )
        if name == "auto":
            title = secrets.choice("🎲⚡🛸🛰🦆🚀🐧") + " Автовыбор"
            item["observatory"] = dict(
                subjectSelector=["tls", "reality"],
                probeURL="https://www.gstatic.com/generate_204",
                probeInterval="1m",
                enableConcurrency=True,
            )
            routes.update(
                balancers=[
                    dict(
                        tag="best",
                        selector=["tls", "reality"],
                        strategy={"type": "leastPing"},
                        fallbackTag="tls",
                    )
                ],
                rules=[dict(type="field", network="tcp,udp", balancerTag="best")],
            )
        item.update(
            remarks=title,
            outbounds=outs + [dict(tag="direct", protocol="freedom")],
            routing=routes,
            inbounds=[
                dict(
                    listen="127.0.0.1",
                    port=10808,
                    protocol="socks",
                    settings=dict(udp=True),
                    sniffing=dict(
                        enabled=True,
                        destOverride=["http", "tls", "quic"],
                        routeOnly=True,
                    ),
                )
            ],
        )
        result.append(item)
    return json.dumps(result, ensure_ascii=False)
