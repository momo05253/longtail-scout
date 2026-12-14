#!/usr/bin/env python3
"""LongTail Scout web server — Python standard library only, zero installs.

Run:  python3 app.py            -> http://127.0.0.1:8765
Live mode needs COINGECKO_API_KEY in .env (see .env.example). Sample mode
works offline with a synthetic, clearly-labelled demo dataset.
"""
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import agent

ROOT = Path(__file__).resolve().parent
INDEX = ROOT / "static" / "index.html"


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):  # keep console clean
        pass

    def _send(self, code, body, content_type):
        data = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path in ("/", "/index.html"):
            return self._send(200, INDEX.read_text(encoding="utf-8"), "text/html; charset=utf-8")
        if parsed.path == "/api/health":
            return self._send(200, json.dumps({"ok": True}), "application/json")
        if parsed.path == "/api/report":
            return self._report(parse_qs(parsed.query))
        return self._send(404, json.dumps({"error": "not found"}), "application/json")

    def _report(self, q):
        mode = q.get("mode", ["sample"])[0]
        try:
            min_reserve = float(q.get("min_liquidity", ["10000"])[0])
            max_fdv = float(q.get("max_fdv", ["50000000"])[0])
            top_n = max(1, min(25, int(q.get("top", ["10"])[0])))
            max_flags = int(q.get("max_flags", ["99"])[0])
        except ValueError:
            return self._send(400, json.dumps({"error": "bad numeric parameter"}), "application/json")
        try:
            if mode == "live":
                env = agent.load_env()
                payload = agent.fetch_live(env.get("COINGECKO_API_KEY", ""),
                                           env.get("COINGECKO_API_PLAN", "demo"))
                mode_label = "live (CoinGecko API, Solana onchain)"
            else:
                payload, mode_label = agent.load_sample(), "sample (synthetic demo data)"
        except Exception as exc:  # surface the real error, never fake data
            return self._send(502, json.dumps({"error": str(exc)}), "application/json")

        ranked, scanned, kept = agent.run_agent(
            agent.normalize(payload), min_reserve, max_fdv, top_n, max_flags)
        params = {"min_reserve": min_reserve, "max_fdv": max_fdv}
        body = {
            "mode": mode_label, "live": mode == "live",
            "scanned": scanned, "kept": kept,
            "pools": [agent.pool_to_dict(p, mode == "live") for p in ranked],
            "memo_markdown": agent.build_report(ranked, scanned, kept, mode_label, params),
        }
        return self._send(200, json.dumps(body), "application/json")


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8765"))
    host = os.environ.get("HOST", "127.0.0.1")  # set HOST=0.0.0.0 when deploying
    print(f"LongTail Scout -> http://{host}:{port}  (Ctrl+C to stop)")
    ThreadingHTTPServer((host, port), Handler).serve_forever()
