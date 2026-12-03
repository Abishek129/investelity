"""Market cap (NSE daily file + AMFI list) and analyst ratings (Tickertape public pages).

No API keys or accounts. Uses only the Python standard library.
"""

import csv
import datetime as dt
import io
import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from config import CACHE

UA ={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36"}

AMFI_URL = "https://portal.amfiindia.com/spages/AverageMarketCapitalization30Jun2026.xlsx"
AMFI_PERIOD = "Jan–Jun 2026 (in use from Aug 2026)"
NSE_PR_URL = "https://nsearchives.nseindia.com/archives/equities/bhavcopy/pr/PR{d:%d%m%y}.zip"
TT_SEARCH = "https://api.tickertape.in/search?text={q}&types=stock"
TT_PAGE = "https://www.tickertape.in{slug}"
TT_MIN_GAP = 1.5  # seconds between Tickertape requests, to stay polite
TT_TTL = 24 * 3600


def fetch(url, timeout=40):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return r.read()


# ---------------------------------------------------------------- AMFI (xlsx, parsed with stdlib)
NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}


def read_xlsx_rows(data):
    z = zipfile.ZipFile(io.BytesIO(data))
    shared = []
    if "xl/sharedStrings.xml" in z.namelist():
        for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall("m:si", NS):
            shared.append("".join(t.text or "" for t in si.iter("{%s}t" % NS["m"])))
    sheet = sorted(n for n in z.namelist() if n.startswith("xl/worksheets/sheet"))[0]
    rows = []
    for row in ET.fromstring(z.read(sheet)).iter("{%s}row" % NS["m"]):
        cells = {}
        for c in row.findall("m:c", NS):
            col = re.match(r"[A-Z]+", c.get("r")).group()
            v = c.find("m:v", NS)
            if v is None:
                is_ = c.find("m:is", NS)
                val = "".join(t.text or "" for t in is_.iter("{%s}t" % NS["m"])) if is_ is not None else ""
            elif c.get("t") == "s":
                val = shared[int(v.text)]
            else:
                val = v.text
            cells[col] = val
        rows.append(cells)
    return rows


def num(x):
    try:
        return float(str(x).replace(",", ""))
    except (TypeError, ValueError):
        return None


def load_amfi():
    f = CACHE / "amfi_30Jun2026.xlsx"
    if not f.exists():
        f.write_bytes(fetch(AMFI_URL, 90))
    rows = read_xlsx_rows(f.read_bytes())
    hdr = next(i for i, r in enumerate(rows[:10]) if any("Company" in str(v) for v in r.values()))
    cols = {v.strip(): k for k, v in rows[hdr].items()}
    pick = lambda r, name: r.get(next(k for h, k in cols.items() if h.startswith(name)), "")
    out = []
    for r in rows[hdr + 1:]:
        rank = num(pick(r, "Sr. No"))
        if not rank:
            continue
        nse = (pick(r, "NSE Symbol") or "").strip()
        out.append({
            "rank": int(rank),
            "name": (pick(r, "Company name") or "").strip(),
            "isin": (pick(r, "ISIN") or "").strip(),
            "bse": (pick(r, "BSE Symbol") or "").strip(),
            "nse": "" if nse in ("-", "") else nse,
            "avg_mcap_cr": num(pick(r, "Average of All Exchanges")),
            "category": (pick(r, "Categorization") or "").strip(),
        })
    return out


# ---------------------------------------------------------------- NSE daily market cap
def load_nse_mcap():
    day = dt.date.today()
    for _ in range(12):
        f = CACHE / f"mcap{day:%d%m%Y}.csv"
        if f.exists():
            return day, f.read_text(encoding="utf-8")
        try:
            z = zipfile.ZipFile(io.BytesIO(fetch(NSE_PR_URL.format(d=day))))
            name = next(n for n in z.namelist() if n.lower().startswith("mcap"))
            text = z.read(name).decode("utf-8", "replace")
            f.write_text(text, encoding="utf-8")
            return day, text
        except (urllib.error.HTTPError, StopIteration):
            day -= dt.timedelta(days=1)
    raise RuntimeError("No NSE market cap file found in the last 12 days")


NON_COMPANY_SERIES = {"IV", "RR", "IT"}  # InvITs, REITs


def parse_nse(text):
    rows = list(csv.DictReader(io.StringIO(text)))
    out = {}
    for r in rows:
        r = {k.strip(): (v or "").strip() for k, v in r.items() if k}
        sym, mcap = r.get("Symbol"), num(r.get("Market Cap(Rs.)"))
        # Skip the file's "Total"/"Listed" summary rows (no series) and InvIT/REIT units.
        if not sym or mcap is None or not r.get("Series") or r.get("Series") in NON_COMPANY_SERIES:
            continue
        rec = {
            "symbol": sym, "series": r.get("Series"), "name": r.get("Security Name"),
            "shares": num(r.get("Issue Size")), "close": num(r.get("Close Price/Paid up value(Rs.)")),
            "mcap_cr": mcap / 1e7, "last_trade": r.get("Last Trade Date"), "status": r.get("Category"),
        }
        # Keep the largest line per symbol (EQ normally).
        if sym not in out or rec["mcap_cr"] > out[sym]["mcap_cr"]:
            out[sym] = rec
    for i, rec in enumerate(sorted(out.values(), key=lambda x: -x["mcap_cr"]), 1):
        rec["rank_today"] = i
        rec["band_today"] = "Large Cap" if i <= 100 else "Mid Cap" if i <= 250 else "Small Cap"
    return out


# ---------------------------------------------------------------- Tickertape (public pages)
TT_LOCK = threading.Lock()
TT_LAST = [0.0]
TT_CACHE_FILE = CACHE / "tickertape.json"
TT_CACHE = json.loads(TT_CACHE_FILE.read_text(encoding="utf-8")) if TT_CACHE_FILE.exists() else {}


def tt_get(url):
    with TT_LOCK:
        wait = TT_MIN_GAP - (time.time() - TT_LAST[0])
        if wait > 0:
            time.sleep(wait)
        try:
            return fetch(url, 30)
        finally:
            TT_LAST[0] = time.time()


def tickertape(symbol, refresh=False):
    hit = TT_CACHE.get(symbol)
    if hit and not refresh and time.time() - hit["fetched"] < TT_TTL:
        return dict(hit, cached=True)
    s = json.loads(tt_get(TT_SEARCH.format(q=urllib.parse.quote(symbol))))
    stocks = (s.get("data") or {}).get("stocks") or []
    match = next((x for x in stocks if x.get("ticker") == symbol), None)
    if not match:
        return {"symbol": symbol, "found": False, "error": "Not found on Tickertape", "fetched": time.time()}
    html = tt_get(TT_PAGE.format(slug=match["slug"])).decode("utf-8", "replace")
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
    pp = json.loads(m.group(1))["props"]["pageProps"]
    summ, info = pp.get("securitySummary") or {}, pp.get("securityInfo") or {}
    fc, ratios = summ.get("forecast") or {}, info.get("ratios") or {}
    exists = ((summ.get("exists") or {}).get("forecasts") or {})
    rec = {
        "symbol": symbol, "found": True, "url": TT_PAGE.format(slug=match["slug"]),
        "analysts": fc.get("totalReco"), "pct_buy": fc.get("percBuyReco"),
        "pro_forecasts": [k for k, v in exists.items() if (v or {}).get("exists")],
        "tt_mcap_cr": ratios.get("marketCap"), "tt_label": ratios.get("marketCapLabel"), "tt_rank": ratios.get("mrktCapRank"),
        "sector": (info.get("info") or {}).get("sector"), "fetched": time.time(),
    }
    TT_CACHE[symbol] = rec
    TT_CACHE_FILE.write_text(json.dumps(TT_CACHE), encoding="utf-8")
    return dict(rec, cached=False)


# ---------------------------------------------------------------- data store
DATA = {}
_LOAD_LOCK = threading.Lock()


def ensure_loaded():
    """Load the AMFI list and NSE file once per process (lazily, for serverless)."""
    if DATA:
        return
    with _LOAD_LOCK:
        if not DATA:
            load_all()


def load_all():
    amfi = load_amfi()
    day, text = load_nse_mcap()
    nse = parse_nse(text)
    DATA.update(amfi=amfi, amfi_by_nse={a["nse"]: a for a in amfi if a["nse"]}, nse=nse, nse_date=day.isoformat())


def stock(symbol):
    a = DATA["amfi_by_nse"].get(symbol)
    n = DATA["nse"].get(symbol)
    return {"symbol": symbol, "name": (a or {}).get("name") or (n or {}).get("name"), "amfi": a, "nse": n}


def status():
    cut = sorted(DATA["amfi"], key=lambda a: a["rank"])
    return {
        "amfi_period": AMFI_PERIOD, "amfi_count": len(DATA["amfi"]), "amfi_url": AMFI_URL,
        "large_cutoff_cr": cut[99]["avg_mcap_cr"], "mid_cutoff_cr": cut[249]["avg_mcap_cr"],
        "nse_date": DATA["nse_date"], "nse_count": len(DATA["nse"]),
    }


def preset(lo, hi):
    """NSE symbols for an AMFI rank range."""
    return [a["nse"] for a in sorted(DATA["amfi"], key=lambda a: a["rank"]) if lo <= a["rank"] <= hi and a["nse"]]
