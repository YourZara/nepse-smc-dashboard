# Future work

Status as of **2026-12-22**. The dashboard is live and updating daily. Nothing
below blocks normal use; these are the known cleanups and optional upgrades in
priority order.

---

## 1. Security & privacy cleanup — high priority

Two commits in the public repository carry the owner's personal email in their
author/committer metadata instead of the GitHub noreply address. The code,
Actions logs, artifacts, Pages feed and backup tarball were scanned and contain
no tokens, passwords, private keys or `.env` files.

Planned fix:

1. Rewrite those two commits with
   `YourZara <YourZara@users.noreply.github.com>` (requires an explicit
   history-rewrite approval because it changes public SHAs).
2. Force-push `main` and re-run the Pages deployment.
3. Set repository-local git identity to the noreply address so future manual
   commits cannot repeat the leak.

Acceptance: `git log --format='%ae'` shows only the noreply or
`github-actions[bot]` addresses.

## 2. Holiday-aware staleness and self-heal — medium

`pipeline/daily.py` counts calendar weekdays, not NEPSE trading days. A market
holiday stretch of 3+ weekdays makes the feed look stale, returns exit code `3`
and skips the Pages deploy. With `ARCHIVE_TOKEN` configured, `selfheal.py` would
also try to “recover” holiday dates and fail.

Planned fix:

- Compare against the archive's latest published date (or a trading calendar)
  instead of only weekdays.
- Skip dates the archive does not publish and treat expected holidays as
  current.
- Keep the red **STALE** state for genuine scraper outages.

Acceptance: a long holiday produces **AWAITING SESSION**, not **STALE**, and the
workflow stays green.

## 3. Automatic archive self-heal — optional

Add the `ARCHIVE_TOKEN` repository secret (fine-grained PAT with **Actions:
write** on `jagdishsah126/nepse-floorsheet-archive`). Without it,
`pipeline/selfheal.py` logs a notice and skips.

Acceptance: a deliberately missed archive day is dispatched and recovered
without manual intervention.

## 4. Refresh the backtest automatically — optional

`pipeline/data/backtest.json` is copied on every run but only recomputed on
request (`backtest=true` or `--backtest`). It currently covers 11 scoring dates
ending 2026-12-11.

Options:

- Add a monthly schedule (or run it when the latest scoring date is more than
  N sessions old).
- Show the backtest's generated date prominently in the tab (already present in
  the stats card).

Acceptance: the tab never shows a stale sample without saying so.

## 5. Surface odd-lot / block share — optional

`pipeline/signals.py` computes `odd_lot_share_pct`, `block_share_pct` and
`median_qty`, but profiles exist only for days rebuilt from raw floorsheets
(11 files today) and the values are not in the watchlist or drawer. The Method
tab currently implies 60 days are kept.

Options:

- Backfill profiles for the full 60-day Summary window, or
- Add the latest profile values to the symbol drawer and label the coverage
  honestly, or
- Soften the documentation if the data is not worth the storage.

Acceptance: the UI and docs describe the same coverage.

## 6. Score-history chart — waiting on data

`pipeline/data/snapshots/` now receives one compact snapshot per run (rolling
60 sessions). The History tab has a placeholder panel. Once several sessions
exist, chart the watchlist's score distribution / top-10 score over time.

Acceptance: a 60-session score-history chart backed only by real snapshots.

## 7. Mutual fund list maintenance — low

`pipeline/universe.py` is a static snapshot of active NEPSE mutual fund schemes
(43 symbols as of 2026-12-22). New schemes must be added manually. Options:

- Refresh the list from NEPSE's authenticated security master in a small
  scheduled job.
- At minimum, add a unit test that checks the exclusion still matches the
  current watchlist expectations.

Acceptance: a new mutual fund scheme is excluded without a code change, or the
maintenance step is documented and tested.

## 8. Optional instrument filters — product decision

The current exclusion is **mutual funds only**. Debentures (e.g. `SBID2090`,
`PBD93`) and promoter shares (e.g. `HBLPO`, `CZBILP`) remain in the watchlist.
If those should also be hidden, add an `instrument` classification and a filter
or a second exclusion list. This was not done because only mutual funds were
requested.

Acceptance: a documented universe rule that matches what is actually traded.

## 9. Documentation corrections — low

- README says “396 of the 446” archived days lack trade timestamps; the live
  data is **402 of 447** (45 exact days).
- Align the odd-lot/block wording with actual coverage (see §5).
- Keep `docs/howto.md` and the Method tab in sync when features change.

## 10. Verification hardening — optional

- Add a small test for `pipeline/universe.py` (funds excluded, companies with
  fund-like tickers kept, `SMC_INCLUDE_FUNDS=1` override).
- Add a feed parity test against the vendored `nepse_smc` screener so future
  pipeline edits cannot silently change scores.
- Optional browser smoke test in CI (the current live HTML is byte-identical to
  the locally tested file, but automated rendering would catch regressions).

---

## Explicitly not planned

- Fabricating historical per-stock scores. Only real snapshots accumulated from
  now on are shown.
- Predicting prices or presenting the score as a validated trading system. It is
  a screening heuristic; the backtest is an in-sample sanity check.
- Storing credentials or personal data in the repository, the dashboard feed or
  Actions artifacts.
