"""HTTP routes, shared by the local server (server.py) and the Vercel function (api/index.py)."""

import base64
import hmac
import json
import urllib.parse
from http.server import BaseHTTPRequestHandler

import mcap_ratings
import mf
import upstox
from config import APP_PASSWORD, HERE, ON_VERCEL


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    # ---------------------------------------------------------------- helpers
    def send_bytes(self, code, body, ctype, extra=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, code, obj):
        self.send_bytes(code, json.dumps(obj).encode(), "application/json")

    def authorized(self):
        """HTTP Basic auth when APP_PASSWORD is set; any username is accepted."""
        if not APP_PASSWORD:
            return True
        h = self.headers.get("Authorization", "")
        if h.startswith("Basic "):
            try:
                _, _, pw = base64.b64decode(h[6:]).decode("utf-8").partition(":")
                if hmac.compare_digest(pw.encode(), APP_PASSWORD.encode()):
                    return True
            except Exception:
                pass
        self.send_bytes(401, b"Password required", "text/plain",
                        {"WWW-Authenticate": 'Basic realm="Stock Data Tester", charset="UTF-8"'})
        return False

    # ---------------------------------------------------------------- routes
    def do_GET(self):
        if not self.authorized():
            return
        u = urllib.parse.urlparse(self.path)
        q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
        try:
            if u.path in ("/", "/index.html"):
                self.send_bytes(200, (HERE / "index.html").read_bytes(), "text/html; charset=utf-8")
            elif u.path in ("/mf", "/mf.html"):
                self.send_bytes(200, (HERE / "mf.html").read_bytes(), "text/html; charset=utf-8")
            elif u.path == "/style.css":
                self.send_bytes(200, (HERE / "style.css").read_bytes(), "text/css; charset=utf-8")
            elif u.path == "/api/mf/status":
                self.send_json(200, mf.status())
            elif u.path == "/api/mf/search":
                self.send_json(200, mf.search(q.get("q", ""), q.get("plan", ""), q.get("option", ""), q.get("stale") == "1"))
            elif u.path == "/api/mf/categories":
                self.send_json(200, mf.categories())
            elif u.path == "/api/mf/category":
                self.send_json(200, mf.in_category(q.get("name", ""), q.get("plan", ""), q.get("option", "")))
            elif u.path == "/api/mf/history":
                self.send_json(200, mf.history(int(q.get("code", "0"))))
            elif u.path == "/api/status":
                mcap_ratings.ensure_loaded()
                self.send_json(200, {
                    "token_set": bool(upstox.STATE["token"]), "token_source": upstox.STATE["token_source"],
                    "token_editable": not ON_VERCEL, **mcap_ratings.status(),
                })
            elif u.path == "/api/instruments":
                upstox.ensure_loaded()
                self.send_json(200, upstox.search(q.get("q", "")))
            elif u.path == "/api/resolve":
                upstox.ensure_loaded()
                syms = [s.strip().upper() for s in q.get("symbols", "").split(",") if s.strip()]
                self.send_json(200, upstox.resolve(syms))
            elif u.path == "/api/upstox":
                self.send_json(*upstox.call(q.get("path", "")))
            elif u.path == "/api/mcap":
                mcap_ratings.ensure_loaded()
                self.send_json(200, mcap_ratings.stock(q.get("symbol", "").upper()))
            elif u.path == "/api/ratings":
                self.send_json(200, mcap_ratings.ratings(q.get("symbol", "").upper(), q.get("refresh") == "1"))
            elif u.path == "/api/preset":
                mcap_ratings.ensure_loaded()
                self.send_json(200, mcap_ratings.preset(int(q.get("from", 1)), int(q.get("to", 20))))
            else:
                self.send_json(404, {"error": "not found", "path": u.path})
        except Exception as e:
            self.send_json(502, {"error": f"{type(e).__name__}: {e}"})

    def do_POST(self):
        if not self.authorized():
            return
        if self.path == "/api/token":
            if ON_VERCEL:
                # Serverless instances don't share memory, so a pasted token wouldn't stick.
                return self.send_json(403, {"error": "On Vercel, set UPSTOX_ACCESS_TOKEN in the project's environment variables."})
            n = int(self.headers.get("Content-Length", 0))
            upstox.set_token(json.loads(self.rfile.read(n) or b"{}").get("token", "").strip())
            self.send_json(200, {"token_set": bool(upstox.STATE["token"])})
        else:
            self.send_json(404, {"error": "not found"})
