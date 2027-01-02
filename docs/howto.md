# How to use the NEPSE SMC dashboard

Live site: **<https://yourzara.github.io/nepse-smc-dashboard/>**

Everything runs on GitHub: a scheduled Action rebuilds the data after the
archive's evening scrape and redeploys this static page. You do not need to
install Python or run anything locally to use the dashboard.

- Data source: [`jagdishsah126/nepse-floorsheet-archive`](https://github.com/jagdishsah126/nepse-floorsheet-archive)
- Source code: [`YourZara/nepse-smc-dashboard`](https://github.com/YourZara/nepse-smc-dashboard)
- Daily update: Monday–Friday, 18:00 UTC (about 23:45 Nepal time)
- This repository is MIT-licensed. Data belongs to NEPSE. **Not investment advice.**

---

## 1. Read the header and banner

| Element | Meaning |
|---|---|
| **CURRENT** (green) | The latest archived session is the most recent expected one. |
| **AWAITING SESSION** (amber) | The market has closed / a new day has started, but the archive has not published that session yet. The page is showing the last available session. |
| **STALE** (red) | Local data is behind the archive (candles or Summary), or the archive scraper has failed for 3+ weekdays. |
| **Session YYYY-MM-DD** | The trading day the scores were computed for. |
| **Generated … NPT** | When the pipeline produced this feed. |
| Banner | Explains the staleness state and the broker-flow window, number of stocks, mutual funds excluded, and how many archived days have true OHLC. |

A normal evening after the archive scrape shows **CURRENT** with that day's
session. If you open the page before the scrape, it shows **AWAITING SESSION**
with the previous session. A long market holiday also stays amber rather than
red when the archive's own scraper ran successfully and published nothing.

## 2. Watchlist tab

The default view is every stock that passed the minimum 20-day broker turnover
of NPR 5,000,000. Mutual fund schemes are excluded (see §8).

### Summary cards

- **Screened** — number of stocks in the current watchlist.
- **Average score / Top score** — combined 0–100 score across the watchlist.
- **Market breadth** — advancers vs decliners for the latest session.
- **Session turnover** — latest turnover and the trailing 20-session average.
- **Exact OHLC** — how many archived days have true open/high/low/close
  (`exact_days / local_days`).

### Columns

| Column | What it means |
|---|---|
| `#` | Rank by combined score (1 = highest) over the filtered stock universe (mutual funds removed). |
| **Symbol** | NEPSE ticker. The small line underneath shows the participation regime, whether the close is proxy (VWAP) or exact, and an instrument label when it is not an equity (promoter share or debenture). |
| **Close** | Latest close. |
| **Score** | Combined score = 60% broker flow + 40% SMC structure. |
| **Flow** | Broker-flow component (persistent buyers vs sellers over 20 broker-attributed days). |
| **SMC** | Structure component (BOS/CHoCH, FVG, order blocks, liquidity, retracement). |
| **Structure** | Proxy-series structure label (e.g. `bullish BOS`). |
| **Exact structure** | Structure computed on true-OHLC bars only, when at least 20 exact bars exist. |
| **Top accumulator** | Broker with the strongest persistent buying in the window. |
| **Top-5** | Share of the stock's broker turnover done by its top 5 brokers. Amber at ≥70%. |
| **20d turnover** | Total broker turnover over the flow window. |
| **Flags** | Compact risk/context chips (see below). |

### Flags

| Flag | Meaning |
|---|---|
| **Concentration** | Top-5 brokers are ≥70% of turnover. |
| **1-day acc** | The top accumulator traded only one day — weak persistence. |
| **Volume spike** | Turnover ≥2× the trailing 20-session average. |
| **New brokers** | A broker appeared in the last 3 sessions. |
| **Broke PDH / PDL** | Price broke the previous day's high/low with matching structure bias. |
| **Proxy** | That day's close is VWAP because the archive has no trade timestamps. |

### Search, filters and export

- **Search** matches symbol, tags, structure, top accumulator and top
  distributor. It updates as you type.
- **Min score** hides rows below a combined score.
- **All structure** filters bullish/bearish or BOS/CHoCH labels.
- **Any participation** filters the turnover regime: spike (≥2×), above
  average (≥1.25×), normal, thin (≤0.6×).
- **Any turnover** filters by 20-day broker turnover (10M / 50M / 100M / 500M).
- **Exact close only** keeps stocks whose latest candle has true OHLC.
- **Equities only** hides promoter shares and debentures (mutual funds are
  already excluded from the feed).
- **Reset** clears every filter.
- **Full CSV** downloads the complete current watchlist.
- **Export filtered** downloads only the rows that match the current filters.

Click any column header to sort; click again to reverse. Use **Rows** to show
50, 100, 250 or all results, and **Prev/Next** to page.

## 3. Symbol drawer

Click any row (or press Enter on it) to open the detail drawer.

- **Header** — combined score, flow/SMC split, structure labels, bar counts.
- **Flags** — the full flag list for that stock.
- **Chart toggles**:
  - **Exact OHLC only** — removes proxy bars and shows only true candles. It is
    disabled when there are fewer than 2 exact bars.
  - **SMC levels** — FVG, order block, liquidity and structure levels.
  - **Prev day/week** — previous day high/low (PDH/PDL) and previous week
    high/low (PWH/PWL).
- **Candlestick chart** — volume bars underneath, hover for OHLC/volume/turnover
  and whether the bar is exact or proxy. Older proxy bars are faded.
- **BOS / CHoCH markers** — blue/purple triangles above or below the bar.
- **Signal snapshot** — structure, swing levels, open FVGs/order blocks,
  liquidity above/below, retracement, previous day/week levels, turnover
  regime, broker concentration, active/persistent brokers.
- **Broker flow** — top cumulative buyers and sellers over the loaded Summary
  window, plus top accumulator/distributor and their active days.
- **New brokers** — brokers first seen in the last 3 sessions.
- **All SMC metrics** — expandable raw indicator output.

Close the drawer with **✕ Close**, the backdrop, or `Esc`. The URL updates so
you can share a direct link, e.g.
`https://yourzara.github.io/nepse-smc-dashboard/#tab=watchlist&symbol=NABIL`.

## 4. History · 60d tab

This tab is market-wide and is built from the stored daily candles, not from
fabricated historical scores. Unlike the watchlist it includes every traded
symbol, mutual funds included, so breadth and turnover stay representative of
the whole market.

- **Turnover & breadth chart** — daily turnover bars (green/red by median
  return) with an advancers-share line.
- **Summary cards** — sessions covered, 60-day turnover, latest breadth,
  busiest session and exact-close percentage.
- **Market trade sizes** shows the latest available market-wide profile and
  the number of sessions covered. Odd-lot and block percentages measure the
  share of traded volume from contracts below 10 shares and at least 10,000
  shares respectively. Median size is in shares per contract. Only rebuilt
  floorsheet days have profiles. The panel hides when none are available.
- **Daily market history table** — the latest 20 sessions with turnover,
  symbol count, advancers/decliners, median return, top-5 share and exact-close
  percentage.
- **Score history** — charts the watchlist average and top combined score from
  one compact snapshot per scoring session in `pipeline/data/snapshots/`
  (rolling 60 sessions). Snapshots begin on 2026-12-21; nothing earlier is
  fabricated. If a late archive day arrives, recent missing snapshots (for
  example 2026-12-22) are backfilled by re-scoring that session.

## 5. Backtest tab

The backtest re-scores past dates using only data available at the time and
compares the score with the following 5-session return.

- **Observations / scoring dates** — sample size.
- **Rank IC (mean)** — correlation between score rank and forward return rank;
  positive is better. Also shows how many dates were positive.
- **Top 20% cutoff · fwd 5d** — average forward return of pooled symbol-date observations at or above the combined score's 80th percentile. Ties at the cutoff are included, so the group can exceed 20%.
- **Edge vs average** — the selected group's average minus the average across all pooled observations.
- **Flow / SMC top 20%** — the same cutoff calculation, separately for each component.
- **Per scoring date table** — rank IC overall, flow and SMC, plus top-20% and
  all-stock forward returns, using each date's own cutoff. The pooled summary is not an arithmetic average of those per-date results.

The legacy JSON keys containing `decile` are retained for compatibility; they already held 80th-percentile cutoff results, not 90th-percentile results. No return or scoring calculation changed.

This is an **in-sample sanity check**, not a track record: most of the sample
uses proxy closes, the 5-day horizons overlap, and the score is a heuristic.
Read the warning banner before drawing conclusions.

### Backtest refresh

The daily run refreshes `pipeline/data/backtest.json` automatically once the
newest scorable date is about 5 sessions behind or the file is 7 days old. The
Backtest tab shows an amber note if it is more than 10 days old. To force an
immediate refresh:

- GitHub → **Actions** → **Update NEPSE SMC data** → **Run workflow** →
  set `backtest = true`, or
- locally: `SMC_CREDIT=0 python -m pipeline.daily --backtest`.

Use `--no-backtest` to skip automatic refresh for a local run.

## 6. Method & caveats tab

Explains the 60/40 score, the two SMC series (proxy swing 10, exact swing 5),
the extras, and the honest data limitations. Read this before trusting a score.

Key caveat: the archive backfilled older history from a mirror without trade
timestamps. For those days `open = previous close` and `close = VWAP`
(`close_exact = false`). Only the most recent ~45 sessions currently have true
OHLC. The UI marks proxy data everywhere.

## 7. How updates work

1. The archive scraper publishes the day's floorsheet and Summary files.
2. This repository's Action waits briefly (up to 15 minutes) for both files if
   the archive is still publishing. It stops early when the archive's scraper
   already succeeded with no new session (a holiday), then downloads only
   new/repaired days, rebuilds candles, runs the SMC scan, writes the dashboard
   feed and the score snapshot, and refreshes the backtest when due.
3. The Action commits `pipeline/data`, uploads the `dashboard-data` artifact and
   deploys `dashboard/` to GitHub Pages. Exit code `3` marks genuine staleness
   (local lag or archive outage) instead of deploying silently.

You can trigger it manually from **Actions → Update NEPSE SMC data → Run
workflow**. A run is usually about a minute plus any archive wait.

### Optional: automatic archive self-heal

`pipeline/selfheal.py` can ask the archive to recover a missing recent trading
weekday, but only if this repository has an `ARCHIVE_TOKEN` secret: a
fine-grained PAT with **Actions: write** (workflow dispatch) on
`jagdishsah126/nepse-floorsheet-archive`. It skips weekends, days the archive
already published, and weekdays where the archive scraper completed
successfully without publishing (holidays). Without the secret, the step logs
a notice and skips. This is optional; the dashboard still updates normally when
the archive is healthy.

## 8. Mutual funds are excluded

The watchlist, CSV, score snapshots, symbol detail files and backtest exclude
NEPSE mutual fund schemes because they are not traded here. The list is in
`pipeline/universe.py` and is a snapshot of active schemes as of 2026-12-22.
Debentures and promoter shares are **not** mutual funds and remain in the
universe, with best-effort `instrument` labels (`equity`, `promoter`,
`debenture`); tick **Equities only** to hide them in the watchlist.

- When NEPSE lists a new mutual fund scheme, add its symbol to
  `MUTUAL_FUND_SYMBOLS` in `pipeline/universe.py` and commit.
- To see funds temporarily for debugging:
  `SMC_INCLUDE_FUNDS=1 SMC_CREDIT=0 python -m pipeline.daily --no-ingest --no-backtest`.
- The banner reports how many funds were excluded on the current run.

## 9. Run it locally (optional)

Requires Python 3.11+ with the packages in `requirements.txt`. On this machine
the wrapper is `python`.

```bash
git clone https://github.com/YourZara/nepse-smc-dashboard.git
cd nepse-smc-dashboard
python -m pip install -r requirements.txt

# Rebuild the feed from the committed data (no downloads, no backtest):
SMC_CREDIT=0 python -m pipeline.daily --no-ingest --no-backtest

# Full update: fetch new archive days, scan, write feed, auto-refresh backtest:
SMC_CREDIT=0 python -m pipeline.daily

# Force the backtest now:
SMC_CREDIT=0 python -m pipeline.daily --backtest

# Offline unit tests (no network):
python -m unittest discover -s tests -v

# Serve the static page (fetch() needs HTTP, not file://):
cd dashboard && python -m http.server 8765
# open http://127.0.0.1:8765/
```

`--dry-run` reports what would be fetched without changing anything.
`--full` rebuilds every candle and summary. `--ingest-only` fetches data without
scanning. `--wait-archive 15` waits for today's archive files before ingesting.
`--no-backtest` disables automatic backtest refresh.

Exit code `3` means the pipeline considers the data stale (behind the archive,
Summary lag, or archive scraper outage).

## 10. Troubleshooting

| Symptom | Likely cause / fix |
|---|---|
| Page stuck on “Loading data…” | You opened `index.html` directly. Serve the folder over HTTP (`python -m http.server`) or use the live GitHub Pages URL. |
| **STALE** banner | Local data is behind the archive or the archive scraper has failed for several weekdays. Check the archive repo's Actions; a long holiday with a healthy scraper stays amber. |
| **AWAITING SESSION** | Normal before the evening scrape; today's floorsheet is not published yet. |
| A symbol is missing | It may be a mutual fund (excluded), below the NPR 5M turnover floor, or have fewer than 12 candle days. |
| Chart shows faded bars | Those days are proxy candles (`close = VWAP`). Use **Exact OHLC only** to hide them. |
| Backtest says unavailable | The daily run refreshes it automatically when due; to force it, run the workflow with `backtest=true` or locally with `--backtest`. |
| Pages shows an old build | Check the latest Action run; a failed run does not deploy. |
| New mutual fund still appears | Add its symbol to `pipeline/universe.py` and rerun. |

## 11. Files and attribution

- `pipeline/` — ingestion, storage, scoring, feed and backtest.
- `pipeline/universe.py` — mutual fund exclusion list and instrument labels.
- `tests/` — offline unit tests run by `.github/workflows/tests.yml`.
- `dashboard/index.html` — the whole static UI (inline CSS/JS, no CDN).
- `pipeline/data/` — committed candles, summaries, profiles, state, snapshots,
  backtest.
- `docs/future.md` — remaining and optional work.
- `credit.md`, `NOTICE.md`, `LICENSE` — licences and attribution.

Market data © Nepal Stock Exchange Limited, retrieved from the public
floorsheet via `nepse-floorsheet-archive`. The vendored `nepse_smc` toolkit is
MIT © Jagdish Sah; `smartmoneyconcepts` is MIT © Josh Yattridge. This
repository's code is MIT. **Nothing here is investment advice.**
