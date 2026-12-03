"""Stock data tester: Upstox APIs, NSE/AMFI market cap and Tickertape analyst ratings in one page.

Run:  python server.py    then open http://127.0.0.1:8765
Uses only the Python standard library.
"""

import json
import sys
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))  # so the sibling modules import however the script is launched

import mcap_ratings  # noqa: E402
import upstox  # noqa: E402

HOST, PORT = "127.0.0.1", 8765


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send_json(self, code, obj):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
        try:
            if u.path == "/":
                b = (HERE / "index.html").read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)
            elif u.path == "/api/status":
                self.send_json(200, {
                    "token_set": bool(upstox.STATE["token"]), "token_source": upstox.STATE["token_source"],
                    "instruments": len(upstox.INSTRUMENTS), **mcap_ratings.status(),
                })
            elif u.path == "/api/instruments":
                self.send_json(200, upstox.search(q.get("q", "")))
            elif u.path == "/api/resolve":
                syms = [s.strip().upper() for s in q.get("symbols", "").split(",") if s.strip()]
                self.send_json(200, upstox.resolve(syms))
            elif u.path == "/api/upstox":
                self.send_json(*upstox.call(q.get("path", "")))
            elif u.path == "/api/mcap":
                self.send_json(200, mcap_ratings.stock(q.get("symbol", "").upper()))
            elif u.path == "/api/ratings":
                self.send_json(200, mcap_ratings.tickertape(q.get("symbol", "").upper(), q.get("refresh") == "1"))
            elif u.path == "/api/preset":
                self.send_json(200, mcap_ratings.preset(int(q.get("from", 1)), int(q.get("to", 20))))
            else:
                self.send_json(404, {"error": "not found"})
        except Exception as e:
            self.send_json(502, {"error": f"{type(e).__name__}: {e}"})

    def do_POST(self):
        if self.path == "/api/token":
            n = int(self.headers.get("Content-Length", 0))
            upstox.set_token(json.loads(self.rfile.read(n) or b"{}").get("token", "").strip())
            self.send_json(200, {"token_set": bool(upstox.STATE["token"])})
        else:
            self.send_json(404, {"error": "not found"})


if __name__ == "__main__":
    print("Loading Upstox instrument list, AMFI list and NSE market cap file...")
    upstox.load_instruments()
    mcap_ratings.load_all()
    s = mcap_ratings.status()
    print(f"{len(upstox.INSTRUMENTS)} NSE equities · AMFI {s['amfi_count']} companies · NSE market cap file {s['nse_date']}")
    print(f"Upstox token: {'set from ' + upstox.STATE['token_source'] if upstox.STATE['token'] else 'not set (Prices tab still works)'}")
    print(f"Open http://{HOST}:{PORT}")
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()
