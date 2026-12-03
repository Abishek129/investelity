"""Local server for the Stock Data Tester.

Run:  python server.py    then open http://127.0.0.1:8765
Set HOST / PORT to change where it listens, APP_PASSWORD to require a password.
On Vercel, api/index.py serves the same routes instead.
"""

import os
import sys
from http.server import ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # so sibling modules import however this is launched

import mcap_ratings  # noqa: E402
import upstox  # noqa: E402
from app import Handler  # noqa: E402
from config import APP_PASSWORD  # noqa: E402

HOST = os.environ.get("HOST", "127.0.0.1")
PORT = int(os.environ.get("PORT", "8765"))

if __name__ == "__main__":
    print("Loading Upstox instrument list, AMFI list and NSE market cap file...")
    upstox.ensure_loaded()
    mcap_ratings.ensure_loaded()
    s = mcap_ratings.status()
    print(f"{len(upstox.INSTRUMENTS)} NSE equities · AMFI {s['amfi_count']} companies · NSE market cap file {s['nse_date']}")
    print(f"Upstox token: {'set from ' + upstox.STATE['token_source'] if upstox.STATE['token'] else 'not set (Prices tab still works)'}")
    print(f"Password: {'required' if APP_PASSWORD else 'off'}")
    print(f"Open http://{HOST}:{PORT}")
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()
