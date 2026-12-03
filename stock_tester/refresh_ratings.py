"""Save Tickertape analyst ratings for many stocks, for the Vercel site to read.

Tickertape blocks cloud servers, so run this on your own computer:

    python refresh_ratings.py                    # AMFI ranks 1-750
    python refresh_ratings.py --top 250          # AMFI ranks 1-250
    python refresh_ratings.py --symbols TCS,INFY

Then commit ratings_snapshot.json and ratings_history.csv and push; Vercel redeploys.

- ratings_snapshot.json holds the latest ratings for every stock.
- ratings_history.csv gets a row whenever a stock's analyst count or % Buy changes
  (and the first time a stock is seen), so it builds a time series from today onwards.

Stocks already fetched today are skipped, so you can stop with Ctrl+C and rerun to continue.
"""

import argparse
import csv
import datetime as dt
import json
import sys
import time
import urllib.error
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mcap_ratings as mr  # noqa: E402

KEEP = ("found", "error", "slug", "url", "analysts", "pct_buy", "tt_mcap_cr", "tt_label", "tt_rank", "sector", "fetched")
MAX_ERRORS_IN_A_ROW = 5


def save_snapshot(snap):
    # One stock per line keeps git diffs readable.
    lines = [f"  {json.dumps(k)}: {json.dumps(v, sort_keys=True, ensure_ascii=False)}" for k, v in sorted(snap["stocks"].items())]
    text = '{\n"date": %s,\n"stocks": {\n%s\n}}\n' % (json.dumps(snap["date"]), ",\n".join(lines))
    tmp = mr.SNAPSHOT_FILE.with_suffix(".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(mr.SNAPSHOT_FILE)


def append_history(snap, today):
    last = {}
    if mr.HISTORY_FILE.exists():
        with open(mr.HISTORY_FILE, newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                last[r["symbol"]] = (r["analysts"], r["pct_buy"])
    new = []
    for sym, rec in sorted(snap["stocks"].items()):
        if rec.get("date") != today or not rec.get("found"):
            continue
        vals = (str(rec.get("analysts") or 0), "" if rec.get("pct_buy") is None else str(round(rec["pct_buy"], 2)))
        if last.get(sym) != vals:
            new.append({"date": today, "symbol": sym, "analysts": vals[0], "pct_buy": vals[1]})
    write_header = not mr.HISTORY_FILE.exists()
    with open(mr.HISTORY_FILE, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=mr.HISTORY_FIELDS)
        if write_header:
            w.writeheader()
        w.writerows(new)
    return len(new)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--top", type=int, default=750, help="AMFI ranks 1 to N (default 750)")
    ap.add_argument("--symbols", help="comma-separated NSE symbols instead of --top")
    ap.add_argument("--force", action="store_true", help="refetch stocks already fetched today")
    args = ap.parse_args()

    if args.symbols:
        symbols = [s.strip().upper() for s in args.symbols.split(",") if s.strip()]
    else:
        mr.ensure_loaded()
        symbols = mr.preset(1, args.top)

    today = dt.date.today().isoformat()
    snap = json.loads(json.dumps(mr.read_snapshot()))  # private copy
    stocks = snap["stocks"]
    todo = [s for s in symbols if args.force or (stocks.get(s) or {}).get("date") != today]
    print(f"{len(symbols)} stocks, {len(symbols) - len(todo)} already fetched today, {len(todo)} to fetch "
          f"(about {len(todo) * 3 // 60 + 1} min; Ctrl+C to stop, rerun to continue)")

    errors_in_a_row, done, t0 = 0, 0, time.time()
    try:
        for i, sym in enumerate(todo, 1):
            old = stocks.get(sym) or {}
            try:
                rec = mr.tickertape(sym, refresh=True, slug=old.get("slug"))
                errors_in_a_row = 0
            except (urllib.error.URLError, OSError, ValueError, AttributeError, KeyError) as e:
                errors_in_a_row += 1
                print(f"  {sym}: {type(e).__name__}: {e}")
                if errors_in_a_row >= MAX_ERRORS_IN_A_ROW:
                    print(f"Stopping after {MAX_ERRORS_IN_A_ROW} errors in a row. Tickertape may be blocking you; try later.")
                    break
                continue
            stocks[sym] = dict({k: rec[k] for k in KEEP if rec.get(k) is not None}, date=today)
            done += 1
            if i % 25 == 0 or i == len(todo):
                save_snapshot(dict(snap, date=today))
                print(f"  {i}/{len(todo)}  {time.time() - t0:.0f}s")
    except KeyboardInterrupt:
        print("\nStopped. Saving what was fetched.")
    finally:
        if done:
            snap["date"] = today
            save_snapshot(snap)
        changed = append_history(snap, today)
        print(f"Fetched {done}. Snapshot has {len(stocks)} stocks. History rows added: {changed}.")
        print("Next: git add ratings_snapshot.json ratings_history.csv && git commit -m \"Update ratings\" && git push")


if __name__ == "__main__":
    main()
