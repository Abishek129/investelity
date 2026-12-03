"""Upstox: NSE instrument list (public) and a guarded proxy to the data APIs."""

import gzip
import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from config import CACHE, HERE

INSTRUMENTS_URL = "https://assets.upstox.com/market-quote/instruments/exchange/NSE.json.gz"
UPSTOX_BASE = "https://api.upstox.com"
# Only these API paths may be called through the proxy.
ALLOWED_PREFIXES = ("/v2/fundamentals/", "/v3/historical-candle/")


def _load_dotenv():
    env = HERE / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_dotenv()
STATE = {
    "token": os.environ.get("UPSTOX_ACCESS_TOKEN", "").strip(),
    "token_source": "env" if os.environ.get("UPSTOX_ACCESS_TOKEN", "").strip() else None,
}
INSTRUMENTS = []
_LOAD_LOCK = threading.Lock()


def ensure_loaded():
    """Load the instrument list once per process (lazily, for serverless)."""
    if INSTRUMENTS:
        return
    with _LOAD_LOCK:
        if not INSTRUMENTS:
            load_instruments()


def load_instruments():
    """NSE equities from Upstox's public instrument master (cached for a day)."""
    f = CACHE / "NSE.json.gz"
    if not f.exists() or time.time() - f.stat().st_mtime > 86400:
        req = urllib.request.Request(INSTRUMENTS_URL, headers={"User-Agent": "stock-tester"})
        with urllib.request.urlopen(req, timeout=60) as r:
            f.write_bytes(r.read())
    data = json.loads(gzip.decompress(f.read_bytes()))
    INSTRUMENTS[:] = sorted(
        (
            {"symbol": x["trading_symbol"], "name": x.get("short_name") or x.get("name"), "isin": x["isin"], "key": x["instrument_key"]}
            for x in data
            if x.get("segment") == "NSE_EQ" and x.get("instrument_type") == "EQ"
        ),
        key=lambda x: x["symbol"],
    )


def search(term):
    term = term.strip().upper()
    if not term:
        return []

    def rank(x):
        s, n = x["symbol"], (x["name"] or "").upper()
        if s == term or x["isin"] == term:
            r = 0
        elif s.startswith(term):
            r = 1
        elif n.startswith(term):
            r = 2
        elif term in s or term in n:
            r = 3
        else:
            return None
        # Company shares (INE...) before ETFs and fund units (INF...).
        return (r, not x["isin"].startswith("INE"), s)

    hits = sorted((k, x["symbol"], x) for x in INSTRUMENTS if (k := rank(x)) is not None)
    return [x for _, _, x in hits[:15]]


def resolve(symbols):
    by = {x["symbol"]: x for x in INSTRUMENTS}
    return [by.get(s, {"symbol": s, "missing": True}) for s in symbols]


def set_token(tok):
    STATE["token"], STATE["token_source"] = tok, ("page" if tok else None)


def call(path):
    if not path.startswith(ALLOWED_PREFIXES):
        return 400, {"error": "path not allowed"}
    # Historical candles answered without a token when tested (30 Nov 2026); fundamentals need one.
    public = path.startswith("/v3/historical-candle/")
    if not STATE["token"] and not public:
        return 401, {"error": "No Upstox token. Set UPSTOX_ACCESS_TOKEN (in .env locally, or in Vercel's environment variables), or paste one in the page when running locally."}
    # Cloudflare in front of api.upstox.com rejects Python's default User-Agent (error 1010).
    headers = {"Accept": "application/json", "User-Agent": "stock-tester/1.0"}
    if STATE["token"]:
        headers["Authorization"] = "Bearer " + STATE["token"]
    req = urllib.request.Request(UPSTOX_BASE + urllib.parse.quote(path, safe="/?=&%"), headers=headers)
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            status, raw = r.status, r.read()
    except urllib.error.HTTPError as e:
        status, raw = e.code, e.read()
    except Exception as e:  # network errors
        return 502, {"error": f"{type(e).__name__}: {e}"}
    ms = round((time.perf_counter() - t0) * 1000)
    try:
        body = json.loads(raw)
    except ValueError:
        body = raw.decode("utf-8", "replace")[:2000]
    return 200, {"http_status": status, "ms": ms, "url": UPSTOX_BASE + path, "body": body}
