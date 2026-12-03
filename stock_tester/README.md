# Stock Data Tester

A single local page for checking every data source for NSE stocks:

| Tab | Source | Needs |
| --- | --- | --- |
| Prices | Upstox historical candles (split- and bonus-adjusted, daily from 2000) | Nothing |
| Sector | Upstox `/v2/fundamentals/{isin}/profile` | Upstox token |
| Revenue & profit | Upstox `/income-statement` (4 quarters or 4 years) | Upstox token |
| Dividends | Upstox `/corporate-actions` (latest action only) | Upstox token |
| Market cap | NSE daily market cap file and [AMFI Large/Mid/Small list, Jan–Jun 2026](https://portal.amfiindia.com/spages/AverageMarketCapitalization30Jun2026.xlsx) | Nothing |
| Analyst ratings | Tickertape public stock page (analyst count and % Buy) | Nothing |
| Many stocks | All of the above, one row per stock, with CSV download | Upstox token for the Upstox columns |

## Run

```
cd d:\investility\stock_tester
python server.py
```

Open http://127.0.0.1:8765. Needs Python 3.9 or later; there's nothing to install.

Pick a stock, then use a tab's button or **Run all tabs**.

## Upstox token

Put `UPSTOX_ACCESS_TOKEN=...` in `.env` (see `.env.example`), or paste it into the box at the top of the page. A page-pasted token is kept in memory only. The 1-year read-only analytics token is the easiest choice.

## Files

| File | What it does |
| --- | --- |
| `server.py` | Web server and routes |
| `upstox.py` | Upstox instrument list and API proxy (only `/v2/fundamentals/` and `/v3/historical-candle/` are allowed) |
| `mcap_ratings.py` | NSE market cap file, AMFI list and Tickertape pages |
| `index.html` | The page |
| `cache/` | Downloaded files; delete it to force fresh downloads |

## Limits

- Tickertape's free page has no target prices; those need Tickertape Pro. Requests are spaced 1.5 seconds apart and cached for a day. This is unofficial use of the site, so keep it to personal research.
- Update `AMFI_URL` in `mcap_ratings.py` when AMFI publishes the Jul–Dec 2026 list (early January 2027).
- "Band if ranked today" ranks today's NSE market caps and is indicative only; AMFI's category is the official one.
