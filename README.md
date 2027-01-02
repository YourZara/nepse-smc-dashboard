# NEPSE SMC Dashboard

> **Status: live (2026-12-24).** The pipeline runs on GitHub Actions every
> weekday evening (18:00 UTC / 23:45 NPT), commits the rebuilt data to
> `pipeline/data`, and redeploys the static dashboard to GitHub Pages.

A fully GitHub-hosted, auto-updating **Smart Money Concepts (SMC)** screener for
the Nepal Stock Exchange (NEPSE). It consumes the public
[`jagdishsah126/nepse-floorsheet-archive`](https://github.com/jagdishsah126/nepse-floorsheet-archive)
and rebuilds a daily watchlist from broker-flow persistence and SMC structure,
published as a static dashboard on GitHub Pages.

- Live page: <https://yourzara.github.io/nepse-smc-dashboard/>
- How to use every tab and feature: [`docs/howto.md`](docs/howto.md)
- Remaining and optional work: [`docs/future.md`](docs/future.md)
- Archive: <https://github.com/jagdishsah126/nepse-floorsheet-archive>
- Screener logic: vendored from the archive's `smc` branch (commit `086ec64`),
  unmodified under `vendor/nepse_smc/`.

## What it does (methodology)

For each trading day the pipeline:

1. Ingests the latest archive days (and any historical days the archive repaired)
   as **one compressed file per day**, so updates stay small and reproducible.
2. Rebuilds per-scrip daily candles from the floorsheets (true OHLC only exists
   for days scraped live since 2026-09-17; earlier days use close=VWAP and
   `close_exact=False`).
3. Runs the vendored `nepse_smc` screener:
   - **Broker flow (60%)**: persistent buyers vs sellers over the last 20
     broker-attributed trading days, top accumulator/distributor, top-5
     concentration.
   - **SMC structure (40%)**: BOS/CHoCH from swing highs/lows (proxy series with
     swing 10, plus the exact-OHLC subset with swing 5), open FVGs and order
     blocks, liquidity levels and retracement.
4. Adds extras not in the CLI: previous day/week high-low (from the
   `smartmoneyconcepts.previous_high_low` API that the package exposes),
   turnover participation regime, odd-lot/block share for rebuilt floorsheet
   days (market-wide, shown in History with coverage),
   cumulative broker positions, first-seen brokers and structure event markers.
5. Excludes NEPSE **mutual fund schemes** from the watchlist, CSV, snapshots
   and backtest (`pipeline/universe.py`); debentures and promoter shares remain,
   with best-effort `instrument` labels and an optional **Equities only** UI
   filter.
6. Emits JSON/CSV for the dashboard, a rolling 60-day score backtest (rank IC
   and 80th-percentile-cutoff forward returns, refreshed automatically every ~5 sessions
   or 7 days), score-history snapshots, and fills recent snapshot gaps when a
   late archive day arrives.

Scores are a screening aid built on limited and partly approximated data.
**Nothing here is investment advice.**

## Layout

```
pipeline/              daily updater and dashboard-feed builder
  archive.py           GitHub tree API listing + raw archive downloads
  ingest.py            bootstrap, per-day rebuilds (repairs), summary window
  store.py             per-day gz storage and state.json
  signals.py           extra SMC/NEPSE signals
  run.py               scoring + dashboard data feed
  backtest.py          rolling forward-return check of the score
  universe.py          mutual fund exclusion list
  daily.py             CLI entry point + staleness exit code + archive wait/auto backtest
vendor/nepse_smc/      vendored MIT toolkit from the archive's smc branch
dashboard/             static site (index.html + generated data/)
docs/                  how-to guide and future work
tests/                 offline unit tests (unittest)
.github/workflows/     GitHub Actions automation (update + tests)
```

## Local usage

Requires Python 3.11+ with `pandas`, `numpy`, `requests` and
`smartmoneyconcepts` (also `numba`, `llvmlite`).

```bash
SMC_CREDIT=0 python -m pipeline.daily --dry-run     # show what would be fetched
SMC_CREDIT=0 python -m pipeline.daily               # ingest + scan + write feed
SMC_CREDIT=0 python -m pipeline.daily --backtest    # recompute the backtest
```

Exit code `3` means the local data is stale: the local session is behind the
archive, the local Summary window lags, or the archive scraper has been failing
for 3+ weekdays. Long market holidays with a healthy archive scraper show
**AWAITING SESSION**, not stale. Run the offline test suite with
`python -m unittest discover -s tests -v` (also run in CI by `tests.yml`).

For optional browser checks, generate the dashboard feed including the backtest,
install Playwright with `python -m pip install playwright`, run
`python -m playwright install chromium`, then `python scripts/check_dashboard.py`.
The checks use local feed files and simulate slow or failed requests.
The workflow can dispatch the archive's `recover_date` workflow when its
scheduled scraper misses a day.

## Data caveats

- 403 of the 449 archived days (as of 2026-12-23) have no trade timestamps, so
  their candles use `close = VWAP` and `open = previous close`. Only the last
  ~46 trading days carry exact OHLC. Every screen row and chart marks this.
- Broker summaries exist for the days in the rolling window (60 days are kept
  locally); 20 broker-attributed days are required for the flow score.
- Source data is © Nepal Stock Exchange Limited, retrieved from its public
  floorsheet and the archive; see `credit.md` and `NOTICE.md`.

## Dashboard

The single-file `dashboard/index.html` (inline CSS/JS, no CDN) reads the
generated `dashboard/data/` feed:

- **Watchlist**: searchable, sortable, filterable table of all screened stocks
  (mutual fund schemes are excluded; 302 stocks on 2026-12-23) with score,
  structure, top accumulator, concentration, turnover, instrument labels
  (equity / promoter / debenture), and flags; pagination; full `watchlist.csv`
  download plus filtered CSV export; optional **Equities only** filter.
- **Symbol drawer**: SVG candlestick chart (proxy vs exact-only toggle) with
  PDH/PDL/PWH/PWL, FVG/OB, liquidity and structure levels and BOS/CHoCH markers;
  signal snapshot; cumulative broker buy/sell tables; new brokers.
- **History · 60d**: rolling market turnover/breadth chart and table computed
  from daily candles, plus a score-history chart built from accumulated
  `pipeline/data/snapshots/` (recent gaps are backfilled when a late archive
  day arrives).
- **Backtest**: rank IC and forward-5-session 80th-percentile-cutoff returns per scoring date
  (from `pipeline/data/backtest.json`), refreshed automatically every ~5
  sessions / 7 days and clearly labelled as in-sample. The summary uses a
  pooled 80th-percentile cutoff (ties included); the date rows use their own
  cutoff. Legacy JSON keys containing `decile` are retained for compatibility.
- **Method & caveats**: how the score is built and the proxy-OHLC caveat.

## Roadmap / state (as of 2026-12-24)

- [x] Pipeline + GitHub Actions workflow (`update.yml`): bootstraps from the
      archive candle cache, rebuilds repaired/new floorsheet days, fetches the
      60-day Summary window, runs the scan, commits `pipeline/data`, uploads
      `dashboard/data` as the `dashboard-data` artifact, and deploys the site
      to GitHub Pages (`actions/deploy-pages`).
- [x] First cloud run passed on 2026-12-21: 447 candle days (446 from cache +
      10 repaired days rebuilt from `main` + 2026-12-21), 60 Summary days,
      307 symbols ranked for 2026-12-21. Scheduled Mon-Fri 17:00 UTC (moved to
      18:00 UTC from 2026-12-24 for archive retry headroom). From 2026-12-22
      mutual fund schemes are excluded (300 stocks ranked).
- [x] `dashboard/index.html`: sortable/filterable watchlist, symbol detail
      (candles + levels + broker table), market/staleness banner, 60-day
      history, backtest tab, downloadable full CSV. No CDN dependencies.
- [x] Pages deploy steps added to `update.yml`; Pages source is GitHub Actions.
- [x] Backtest run and wired into the feed (`pipeline/data/backtest.json`):
      11 scoring dates, 3,088 observations, mean rank IC 0.128 (10/11 dates
      positive), top-20%-cutoff forward 5-session return -0.29% vs -0.77% all —
      an in-sample sanity check, not a track record.
- [x] Feed parity verified against the vendored `nepse_smc` screener: all 300
      non-fund symbols and every `OUTPUT_COLUMNS` field match.
- [x] 2026-12-24 hardening: holiday-aware staleness + self-heal, bounded
      archive wait in the workflow, offline unit tests + `tests.yml`, automatic
      backtest refresh, score-history chart with snapshot backfill, instrument
      labels + **Equities only** filter, archive contract validation.
- [ ] Remaining optional work tracked in [`docs/future.md`](docs/future.md)
      (including `ARCHIVE_TOKEN` self-heal, odd-lot profile coverage and a
      browser smoke test).

`pipeline/data` is committed and current; `dashboard/data` is generated each
run (download the latest `dashboard-data` artifact from the Actions run, or
re-run the pipeline locally after cloning).

## Licence

MIT for this repository's code (see `LICENSE`). Vendored `nepse_smc` is MIT,
© Jagdish Sah. `smartmoneyconcepts` is MIT, © Josh Yattridge. Data belongs to
NEPSE. See `credit.md` and `NOTICE.md`.
