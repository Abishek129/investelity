"""Settings shared by the local server and the Vercel function."""

import os
from pathlib import Path

HERE = Path(__file__).resolve().parent
ON_VERCEL = bool(os.environ.get("VERCEL"))

# Vercel functions can only write to /tmp, and it is wiped between instances.
CACHE = Path(os.environ.get("CACHE_DIR") or ("/tmp/stock_tester_cache" if ON_VERCEL else HERE / "cache"))
CACHE.mkdir(parents=True, exist_ok=True)

# If set, every request needs HTTP Basic auth with this password (any username).
APP_PASSWORD = os.environ.get("APP_PASSWORD", "")
