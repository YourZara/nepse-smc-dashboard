# NEPSE SMC Dashboard

> **Status: live (2026-12-22).** The pipeline runs on GitHub Actions every
> weekday evening (17:00 UTC / 22:45 NPT), commits the rebuilt data to
> `pipeline/data`, and redeploys the static dashboard to GitHub Pages.

A fully GitHub-hosted, auto-updating **Smart Money Concepts (SMC)** screener for
the Nepal Stock Exchange (NEPSE). It consumes the public
[`jagdishsah126/nepse-floorsheet-archive`](https://github.com/jagdishsah126/nepse-floorsheet-archive)
and rebuilds a daily watchlist from broker-flow persistence and SMC structure,
published as a static dashboard on GitHub Pages.

- Live page: <https://yourzara.github.io/nepse-smc-dashboard/>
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
   turnover participation regime, odd-lot/block share, cumulative broker
   positions, first-seen brokers and structure event markers.
5. Emits JSON/CSV for the dashboard and a rolling 60-day score backtest (rank
   IC and top-decile forward returns) that is explicitly labelled as an
   in-sample heuristic check.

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
  daily.py             CLI entry point + staleness exit code + self-heal hook
vendor/nepse_smc/      vendored MIT toolkit from the archive's smc branch
dashboard/             static site (index.html + generated data/)
.github/workflows/     GitHub Actions automation
```

## Local usage

Requires Python 3.11+ with `pandas`, `numpy`, `requests` and
`smartmoneyconcepts` (also `numba`, `llvmlite`).

```bash
SMC_CREDIT=0 python -m pipeline.daily --dry-run     # show what would be fetched
SMC_CREDIT=0 python -m pipeline.daily               # ingest + scan + write feed
SMC_CREDIT=0 python -m pipeline.daily --backtest    # recompute the backtest
```

Exit code `3` means the local data is stale (no new archive day for 3+ weekdays).
The workflow can dispatch the archive's `recover_date` workflow when its scheduled
scraper misses a day.

## Data caveats

- 396 of the 446 archived days have no trade timestamps, so their candles use
  `close = VWAP` and `open = previous close`. Only the last ~50 trading days
  carry exact OHLC. Every screen row and chart marks this.
- Broker summaries exist for the days in the rolling window (60 days are kept
  locally); 20 broker-attributed days are required for the flow score.
- Source data is © Nepal Stock Exchange Limited, retrieved from its public
  floorsheet and the archive; see `credit.md` and `NOTICE.md`.

## Dashboard

The single-file `dashboard/index.html` (inline CSS/JS, no CDN) reads the
generated `dashboard/data/` feed:

- **Watchlist**: searchable, sortable, filterable table of all screened symbols
  with score, structure, top accumulator, concentration, turnover and flags;
  pagination; full `watchlist.csv` download plus filtered CSV export.
- **Symbol drawer**: SVG candlestick chart (proxy vs exact-only toggle) with
  PDH/PDL/PWH/PWL, FVG/OB, liquidity and structure levels and BOS/CHoCH markers;
  signal snapshot; cumulative broker buy/sell tables; new brokers.
- **History · 60d**: rolling market turnover/breadth chart and table computed
  from daily candles; per-run score snapshots accumulate in
  `pipeline/data/snapshots/` for future score history.
- **Backtest**: rank IC and forward-5-session decile returns per scoring date
  (from `pipeline/data/backtest.json`), clearly labelled as in-sample.
- **Method & caveats**: how the score is built and the proxy-OHLC caveat.

## Roadmap / state (as of 2026-12-22)

- [x] Pipeline + GitHub Actions workflow (`update.yml`): bootstraps from the
      archive candle cache, rebuilds repaired/new floorsheet days, fetches the
      60-day Summary window, runs the scan, commits `pipeline/data`, uploads
      `dashboard/data` as the `dashboard-data` artifact, and deploys the site
      to GitHub Pages (`actions/deploy-pages`).
- [x] First cloud run passed on 2026-12-21: 447 candle days (446 from cache +
      10 repaired days rebuilt from `main` + 2026-12-21), 60 Summary days,
      307 symbols ranked for 2026-12-21. Scheduled Mon-Fri 17:00 UTC.
- [x] `dashboard/index.html`: sortable/filterable watchlist, symbol detail
      (candles + levels + broker table), market/staleness banner, 60-day
      history, backtest tab, downloadable full CSV. No CDN dependencies.
- [x] Pages deploy steps added to `update.yml`; Pages source is GitHub Actions.
- [x] Backtest run and wired into the feed (`pipeline/data/backtest.json`):
      11 scoring dates, 3,171 observations, mean rank IC 0.122 (9/11 dates
      positive), top-decile forward 5-session return -0.33% vs -0.74% all —
      an in-sample sanity check, not a track record.
- [x] Feed parity verified against the vendored `nepse_smc` screener: all 307
      symbols and every `OUTPUT_COLUMNS` field match (rank order identical).
- [ ] Optional: add `ARCHIVE_TOKEN` secret (PAT with workflow scope on the
      archive repo) so `pipeline/selfheal.py` can dispatch `recover_date.yml`
      when the archive scraper misses a day.

`pipeline/data` is committed and current; `dashboard/data` is generated each
run (download the latest `dashboard-data` artifact from the Actions run, or
re-run the pipeline locally after cloning).

## Licence

MIT for this repository's code (see `LICENSE`). Vendored `nepse_smc` is MIT,
© Jagdish Sah. `smartmoneyconcepts` is MIT, © Josh Yattridge. Data belongs to
NEPSE. See `credit.md` and `NOTICE.md`.
