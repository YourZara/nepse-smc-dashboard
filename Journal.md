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

## 2026-12-22 — Mutual fund exclusion + how-to and future docs

| Date | Step | File | Purpose | Added | Removed |
|------|------|------|---------|-------|---------|
| 2026-12-22 | universe | pipeline/universe.py | Static set of 43 active NEPSE mutual fund schemes + filter helpers | +85 | -0 |
| 2026-12-22 | feed | pipeline/run.py | Exclude mutual funds from the watchlist/CSV/snapshots; record excluded funds in meta | +8 | -0 |
| 2026-12-22 | backtest | pipeline/backtest.py | Exclude mutual funds from the score backtest | +2 | -0 |
| 2026-12-22 | data | pipeline/data/backtest.json | Refreshed backtest after exclusion (11 dates, 3,088 obs, IC 0.128) | +1 | -1 |
| 2026-12-22 | data | pipeline/data/snapshots/2026-12-21.json | Snapshot reduced to 300 stocks | +1 | -1 |
| 2026-12-22 | ui | dashboard/index.html | Banner excluded-funds count, method-tab notes, accurate odd-lot coverage | +3 | -2 |
| 2026-12-22 | docs | docs/howto.md | End-to-end usage guide for every tab, feature, update flow and caveat | +262 | -0 |
| 2026-12-22 | docs | docs/future.md | Prioritized future/optional work from the audit | +142 | -0 |
| 2026-12-22 | docs | README.md | Link docs, document mutual-fund exclusion, refresh counts/backtest numbers | +25 | -16 |
| 2026-12-22 | log | Journal.md | This entry | +16 | -0 |

Verified: Python compile and JS syntax checks pass; watchlist is 300 rows with
ranks 1..300 and none of the 43 mutual fund symbols; 7 funds were excluded
(MMF1, NIBLGF, PRSF, PSF, RMF2, SEF, SIGS2) while NMBMF, SWMF, NFS, RURU,
debentures and promoter shares remain; stale fund detail files removed; all
300 rows match the vendored `nepse_smc` screener on every `OUTPUT_COLUMNS`
field; `SMC_INCLUDE_FUNDS=1` override works.

## 2026-12-22 — Remove privacy-cleanup item from future docs

| Date | Step | File | Purpose | Added | Removed |
|------|------|------|---------|-------|---------|
| 2026-12-22 | docs | docs/future.md | Remove privacy-cleanup section; renumber remaining items | +9 | -28 |
| 2026-12-22 | log | Journal.md | This entry | +7 | -0 |
