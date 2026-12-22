# Journal

## 2026-12-22 — Dashboard UI, Pages deployment, backtest, verified live

| Date | Step | File | Purpose | Added | Removed |
|------|------|------|---------|-------|---------|
| 2026-12-22 | dashboard | dashboard/index.html | Self-contained static UI (watchlist, symbol drawer, history, backtest, method) | +979 | -0 |
| 2026-12-22 | feed | pipeline/run.py | Plain watchlist JSON/CSV, history.json, flags, score snapshots, remove gzip writer | +97 | -21 |
| 2026-12-22 | orchestrator | pipeline/daily.py | Fix staleness/backtest output paths to dashboard/data | +4 | -5 |
| 2026-12-22 | deploy | .github/workflows/update.yml | Pages configure/upload/deploy steps and Pages permissions | +20 | -0 |
| 2026-12-22 | repo | .gitignore | Exclude generated dashboard/data feed | +3 | -0 |
| 2026-12-22 | docs | README.md | Record live URL, dashboard features, completed roadmap and backtest | +39 | -17 |
| 2026-12-22 | data | pipeline/data/backtest.json | In-sample score backtest (11 dates, 3,171 obs) | +1 | -0 |
| 2026-12-22 | data | pipeline/data/snapshots/2026-12-21.json | Daily score snapshot for future score history | +1 | -0 |
| 2026-12-22 | ci-data | pipeline/data/state.json | Pipeline run 7985243 metadata refresh | +1 | -1 |
| 2026-12-22 | log | Journal.md | This journal | +18 | -0 |

Verified: `py_compile` and JS syntax check pass; all 307 symbols and every
`OUTPUT_COLUMNS` field match the vendored `nepse_smc` screener (rank order
identical); local feed rendered in headless Firefox; workflow run 50955773473
succeeded (ingest, scan, commit, artifact, Pages deploy); live URL
<https://yourzara.github.io/nepse-smc-dashboard/> returns 200 for HTML and data
endpoints with session 2026-12-21 and backtest available.
