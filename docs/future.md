# Future work

Status as of **2026-12-24**. The dashboard is live and updating daily.

Completed on 2026-12-24 (previously listed here): holiday-aware staleness and
self-heal, archive wait/retry before ingest, CI unit tests (`tests.yml`),
automatic weekly/step-based backtest refresh, score-history chart + snapshot
gap backfill, best-effort instrument labels with an **Equities only** filter,
archive contract validation, and documentation corrections.

Nothing below blocks normal use; these are the remaining optional upgrades.

---

## 1. Automatic archive self-heal — optional

Add the `ARCHIVE_TOKEN` repository secret (fine-grained PAT with **Actions:
write** on `jagdishsah126/nepse-floorsheet-archive`). Without it,
`pipeline/selfheal.py` logs a notice and skips.

Acceptance: a deliberately missed archive day is dispatched and recovered
without manual intervention; confirmed holidays are skipped.

## 2. Surface odd-lot / block share — optional

`pipeline/signals.py` computes `odd_lot_share_pct`, `block_share_pct` and
`median_qty`, but profiles exist only for days rebuilt from raw floorsheets
and the values are not in the watchlist or drawer. The Method tab implies a
larger coverage.

Options:

- Backfill profiles for the full 60-day Summary window, or
- Add the latest profile values to the symbol drawer and label coverage
  honestly, or
- Soften the documentation if the data is not worth the storage.

Acceptance: the UI and docs describe the same coverage.

## 3. Mutual fund list maintenance — low

`pipeline/universe.py` is a static snapshot of active NEPSE mutual fund schemes
(43 symbols as of 2026-12-22). New schemes must be added manually. Options:

- Refresh the list from NEPSE's authenticated security master in a small
  scheduled job.
- At minimum, keep the unit-test expectations updated when adding a symbol.

Acceptance: a new mutual fund scheme is excluded without a code change, or the
maintenance step is documented and tested.

## 4. Instrument classification refinement — low

`classify_symbol()` labels mutual funds, promoter shares (`PO`/`P` suffix) and
debentures (tickers containing a series number) from the ticker alone. It is a
best-effort UI aid. A security-master-backed classification would remove edge
cases such as hybrid/closed-end products with digits.

Acceptance: instrument labels come from NEPSE security metadata (with ticker
heuristics only as a fallback).

## 5. Browser smoke test in CI — optional

Unit tests cover storage (gzip round-trip, Summary schema), archive contracts,
universe rules, a synthetic feed scan, staleness, backtest refresh, self-heal
candidates and vendored column contracts. A headless-browser smoke test would
additionally catch dashboard rendering regressions.

Acceptance: CI loads `dashboard/index.html` against a generated feed and
asserts the watchlist/history/backtest tabs render without JS errors.

---

## Explicitly not planned

- Fabricating historical per-stock scores before snapshots existed.
- Predicting prices or presenting the score as a validated trading system.
- Storing credentials or personal data in the repository, dashboard feed or
  Actions artifacts.
