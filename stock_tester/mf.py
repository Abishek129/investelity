"""Mutual funds: AMFI's daily NAV file (every live scheme) and mfapi.in (full NAV history).

No API keys. Uses only the Python standard library.
"""

import datetime as dt
import json
import re
import threading
import time
import urllib.error
import urllib.request

from config import CACHE

AMFI_NAV_URL = "https://www.amfiindia.com/spages/NAVAll.txt"
MFAPI_URL = "https://api.mfapi.in/mf/{code}"
UA = {"User-Agent": "stock-tester/1.0"}
AMFI_TTL = 6 * 3600      # AMFI publishes once a day, in the evening
HISTORY_TTL = 6 * 3600
STALE_DAYS = 30          # a live scheme's NAV older than this is flagged

SCHEMES = []             # parsed AMFI file, one dict per scheme
BY_CODE = {}
META = {}
_LOCK = threading.Lock()
_HIST = {}               # code -> (fetched_at, parsed mfapi response)


def fetch(url, timeout=60):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return r.read()


# ---------------------------------------------------------------- AMFI daily file
CAT_RE = re.compile(r"^(Open Ended|Close Ended|Interval Fund) Schemes\s*\((.*)\)\s*$", re.I)


def _plan(name, field):
    if field:
        return "Direct" if "direct" in field.lower() else "Regular"
    return "Direct" if re.search(r"\bdirect\b", name, re.I) else "Regular"


def _option(name, field):
    s = f"{field} {name}".lower()
    if "bonus" in s:
        return "Other"
    if any(w in s for w in ("idcw", "dividend", "payout", "income distribution")):
        return "IDCW"
    if "growth" in s:
        return "Growth"
    return "Other"


def parse_amfi(text):
    out, scheme_type, category, house = [], "", "", ""
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        m = CAT_RE.match(line)
        if m:
            scheme_type, category = m.group(1), m.group(2).strip()
            continue
        p = line.split(";")
        if len(p) == 8 and p[0].strip().isdigit():
            code, isin1, isin2, name, plan, option, nav, date = (x.strip() for x in p)
            try:
                d = dt.datetime.strptime(date, "%d-%b-%Y").date()
            except ValueError:
                d = None
            try:
                nav_f = float(nav)
            except ValueError:
                nav_f = None
            asset, _, sub = category.partition(" - ")
            # About half the rows put plan and option in their own columns instead of the
            # name; add them back so Direct/Regular and Growth/IDCW rows can be told apart.
            p, o, full = _plan(name, plan), _option(name, option), name
            if not re.search(r"\b(direct|regular)\b", name, re.I):
                full += f" - {p} Plan"
            if option and not re.search(r"\b(growth|idcw|dividend|bonus|payout)\b|income distribution", name, re.I):
                full += f" - {option}"
            out.append({
                "code": int(code), "name": full, "amfi_name": name, "fund_house": house,
                "type": scheme_type, "category": category, "asset_class": asset if sub else category,
                "sub_category": sub or category,
                "plan": p, "option": o,
                "isin_growth": None if isin1 in ("-", "") else isin1,
                "isin_reinvest": None if isin2 in ("-", "") else isin2,
                "nav": nav_f, "nav_date": d.isoformat() if d else None,
            })
        elif ";" not in line:
            house = line  # fund house heading
    return out


def ensure_loaded():
    with _LOCK:
        if SCHEMES and time.time() - META.get("loaded", 0) < AMFI_TTL:
            return
        f = CACHE / "NAVAll.txt"
        if not f.exists() or time.time() - f.stat().st_mtime > AMFI_TTL:
            f.write_bytes(fetch(AMFI_NAV_URL))
        rows = parse_amfi(f.read_bytes().decode("utf-8", "replace"))
        latest = max((r["nav_date"] for r in rows if r["nav_date"]), default=None)
        cutoff = (dt.date.fromisoformat(latest) - dt.timedelta(days=STALE_DAYS)).isoformat() if latest else ""
        for r in rows:
            r["stale"] = not r["nav_date"] or r["nav_date"] < cutoff
        SCHEMES[:] = rows
        BY_CODE.clear()
        BY_CODE.update((r["code"], r) for r in rows)
        META.update(loaded=time.time(), latest=latest, file_time=f.stat().st_mtime)


def status():
    ensure_loaded()
    live = [r for r in SCHEMES if not r["stale"]]
    return {
        "amfi_date": META["latest"], "schemes": len(SCHEMES), "live": len(live),
        "fund_houses": len({r["fund_house"] for r in live}), "categories": len({r["category"] for r in live}),
    }


def search(q, plan="", option="", include_stale=False):
    ensure_loaded()
    q = q.strip().lower()
    if not q:
        return []
    if q.isdigit():
        r = BY_CODE.get(int(q))
        return [r] if r else [{"code": int(q), "name": f"Scheme {q} (not in AMFI's daily file)", "missing": True}]
    words = q.split()
    hits = []
    for r in SCHEMES:
        if (r["stale"] and not include_stale) or (plan and r["plan"] != plan) or (option and r["option"] != option):
            continue
        hay = f'{r["name"]} {r["fund_house"]}'.lower()
        if all(w in hay for w in words):
            # Prefer names that start with the query, then Direct Growth plans.
            hits.append(((not r["name"].lower().startswith(words[0])), r["plan"] != "Direct", r["option"] != "Growth", r["name"], r))
    hits.sort(key=lambda h: h[:4])
    return [h[-1] for h in hits[:30]]


def categories():
    ensure_loaded()
    counts = {}
    for r in SCHEMES:
        if not r["stale"]:
            counts[r["category"]] = counts.get(r["category"], 0) + 1
    return sorted(({"category": k, "count": v} for k, v in counts.items()), key=lambda x: x["category"])


def in_category(category, plan="Direct", option="Growth"):
    ensure_loaded()
    return [r for r in SCHEMES if r["category"] == category and not r["stale"]
            and (not plan or r["plan"] == plan) and (not option or r["option"] == option)]


# ---------------------------------------------------------------- mfapi.in history
def history(code):
    """Full NAV history, oldest first, topped up with AMFI's NAV when it is newer."""
    ensure_loaded()
    hit = _HIST.get(code)
    if not hit or time.time() - hit[0] > HISTORY_TTL:
        try:
            raw = json.loads(fetch(MFAPI_URL.format(code=code), 60))
        except urllib.error.HTTPError as e:
            return {"code": code, "error": f"mfapi.in returned HTTP {e.code}"}
        hit = (time.time(), raw)
        _HIST[code] = hit
        if len(_HIST) > 300:  # keep memory bounded
            for k in sorted(_HIST, key=lambda k: _HIST[k][0])[:100]:
                _HIST.pop(k, None)
    raw = hit[1]
    meta = raw.get("meta") or {}
    rows, bad = [], 0
    for x in raw.get("data") or []:
        try:
            rows.append([dt.datetime.strptime(x["date"], "%d-%m-%Y").date().isoformat(), float(x["nav"])])
        except (KeyError, ValueError):
            bad += 1
    rows.sort()
    if not rows and not meta:
        return {"code": code, "error": "mfapi.in has no data for this scheme code"}
    mfapi_last = rows[-1][0] if rows else None
    amfi = BY_CODE.get(code)
    added = False
    if amfi and amfi["nav"] and amfi["nav_date"] and (not rows or amfi["nav_date"] > rows[-1][0]):
        rows.append([amfi["nav_date"], amfi["nav"]])
        added = True
    zero = sum(1 for _, v in rows if v <= 0)
    return {
        "code": code, "meta": meta, "amfi": amfi, "data": rows,
        "mfapi_last": mfapi_last, "amfi_added": added, "bad_rows": bad, "zero_navs": zero,
        "fetched": hit[0], "source_url": MFAPI_URL.format(code=code),
    }
