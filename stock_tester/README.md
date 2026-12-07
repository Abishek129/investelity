# Stock Data Tester

Two sections on one site: **Stocks** (`/`) for NSE stocks, and **Mutual funds** (`/mf`) for Indian mutual funds.

## Stocks

| Tab | Source | Needs |
| --- | --- | --- |
| Prices | Upstox historical candles (split- and bonus-adjusted, daily from 2000) | Nothing |
| Sector | Upstox `/v2/fundamentals/{isin}/profile` | Upstox token |
| Revenue & profit | Upstox `/income-statement` (4 quarters or 4 years) | Upstox token |
| Dividends | Upstox `/corporate-actions` (latest action only) | Upstox token |
| Market cap | NSE daily market cap file and [AMFI Large/Mid/Small list, Jan–Jun 2026](https://portal.amfiindia.com/spages/AverageMarketCapitalization30Jun2026.xlsx) | Nothing |
| Analyst ratings | Tickertape public stock page (analyst count and % Buy). Live when run locally; on Vercel, the saved snapshot (see below) | Nothing |
| Many stocks | All of the above, one row per stock, with CSV download | Upstox token for the Upstox columns |

## Mutual funds

| Tab | What it shows |
| --- | --- |
| Returns & risk | NAV chart and drawdown chart; 1M to 10Y and since-start returns; volatility, Sharpe, Sortino and max drawdown (last 3 years and all history); rolling 1-year and 3-year returns; calendar-year returns; data checks (freshness, gaps, suspicious jumps); NAV history as CSV |
| Fund details | AMFI's and mfapi.in's fields side by side, with mismatches flagged; closed or merged schemes flagged |
| Compare | Up to 6 funds: growth of ₹10,000 over a chosen period, with return and risk numbers |
| Category screen | Every live fund in an AMFI category (e.g. Direct Growth Flexi Cap), ranked by return or risk, with CSV download |

Sources, both free with no key:

- [AMFI's daily NAV file](https://www.amfiindia.com/spages/NAVAll.txt): every scheme's latest NAV, category, fund house, plan and ISIN. Used for search and categories. Schemes whose last NAV is over 30 days old are treated as closed and hidden unless you tick "Include closed or stale".
- [mfapi.in](https://www.mfapi.in/): the full NAV history per scheme (from April 2006 at the earliest). When AMFI has a newer NAV, it's added to the end.

Not available from these sources: AUM, expense ratio, holdings, fund manager and star ratings.

Volatility is the yearly standard deviation of NAV-to-NAV returns. Sharpe and Sortino use the CAGR minus a risk-free rate (6.5% by default, editable on the Returns tab).

## Run

```
cd d:\investility\stock_tester
python server.py
```

Open http://127.0.0.1:8765 for stocks and http://127.0.0.1:8765/mf for mutual funds. Needs Python 3.9 or later; there's nothing to install.

Pick a stock, then use a tab's button or **Run all tabs**.

## Deploy on Vercel

1. In Vercel, choose **Add New → Project** and import the `investelity` GitHub repo.
2. Set **Root Directory** to `stock_tester`. Leave the framework preset as **Other**, with no build command.
3. Under **Environment Variables**, add:
   - `UPSTOX_ACCESS_TOKEN`: your Upstox token (the 1-year analytics token is easiest).
   - `APP_PASSWORD`: any password. Visitors get a browser login prompt and can enter any username. Without it, the site is open to anyone.
4. Deploy. Every push to `main` redeploys automatically.
5. To use your domain, go to **Settings → Domains**, add `investility.com` or a subdomain, and create the DNS record Vercel shows at your registrar.

How it runs there: `vercel.json` rewrites every URL to one Python function (`api/index.py`) in the Mumbai region (`bom1`). Data downloads to `/tmp` when an instance starts, so the first request after a quiet spell takes a few seconds longer. The token box on the page is hidden, because a pasted token can't be shared between serverless instances.

Tickertape blocks Vercel's servers (HTTP 403), so on Vercel the Analyst ratings tab reads the saved ratings described next. If the Market cap tab fails on Vercel but works locally, NSE has started blocking too.

## Analyst ratings on Vercel (daily snapshot)

Run this on your own computer, then push:

```
cd d:\investility\stock_tester
python refresh_ratings.py
git add ratings_snapshot.json ratings_history.csv
git commit -m "Update ratings"
git push
```

- It fetches AMFI ranks 1–750 (`--top 250` for fewer, `--symbols TCS,INFY` for specific stocks). This takes about 20 minutes, or about 35 the first time.
- Stocks already fetched today are skipped, so you can stop it with Ctrl+C and rerun to continue.
- `ratings_snapshot.json` holds the latest ratings. The site shows its date.
- `ratings_history.csv` gets a row (date, symbol, analysts, % Buy) the first time a stock is seen and whenever its numbers change. Tickertape has no history of its own, so this series starts on the day you first ran the script. Each value holds until the next row for that stock.
- To run it daily, add it to Windows Task Scheduler. Ratings only change a few times a quarter per stock, so missing a few days loses little.

## Upstox token

Put `UPSTOX_ACCESS_TOKEN=...` in `.env` (see `.env.example`), or paste it into the box at the top of the page. A page-pasted token is kept in memory only. The 1-year read-only analytics token is the easiest choice.

## Files

| File | What it does |
| --- | --- |
| `server.py` | Local server (`HOST`, `PORT` and `APP_PASSWORD` environment variables are optional) |
| `app.py` | Routes and password check, shared by local and Vercel |
| `api/index.py`, `vercel.json` | Vercel entry point and settings |
| `config.py` | Cache location and password setting |
| `upstox.py` | Upstox instrument list and API proxy (only `/v2/fundamentals/` and `/v3/historical-candle/` are allowed) |
| `mcap_ratings.py` | NSE market cap file, AMFI list and Tickertape pages |
| `mf.py` | AMFI daily NAV file and mfapi.in history |
| `refresh_ratings.py` | Saves Tickertape ratings to `ratings_snapshot.json` and `ratings_history.csv` for the Vercel site |
| `index.html`, `mf.html`, `style.css` | The Stocks page, the Mutual funds page, and their shared styles |
| `cache/` | Downloaded files; delete it to force fresh downloads |

## Limits

- Tickertape's free page has no target prices; those need Tickertape Pro. Requests are spaced 1.5 seconds apart and cached for a day. This is unofficial use of the site, so keep it to personal research.
- Update `AMFI_URL` in `mcap_ratings.py` when AMFI publishes the Jul–Dec 2026 list (early January 2027).
- "Band if ranked today" ranks today's NSE market caps and is indicative only; AMFI's category is the official one.
