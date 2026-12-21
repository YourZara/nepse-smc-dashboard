"""Daily orchestrator: ingest new archive days -> scan -> write dashboard feed.

    python -m pipeline.daily                 # normal daily run
    python -m pipeline.daily --full          # rebuild every candle + summary
    python -m pipeline.daily --ingest-only   # fetch data, no scan
    python -m pipeline.daily --no-ingest     # scan + write only (offline)
    python -m pipeline.daily --backtest      # recompute the score backtest
    python -m pipeline.daily --dry-run       # report what would happen

Exit codes: 0 ok / nothing new, 3 stale (no new trading day for too long, or
upstream scrape missing), 1 hard failure.
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime

from . import store
from .common import NPT, now_npt, now_utc, read_json, write_json
from .common import BACKTEST_FILE, DATA

STALE_WEEKDAYS = 3  # trading days without a new candle day before warning


def _weekdays_after(day: str, upto: str) -> int:
    from .common import weekdays_between

    return weekdays_between(day, upto)


def staleness(state: dict, today_npt: str | None = None) -> dict:
    """How far behind is the local data vs today (NPT calendar)?"""
    today = today_npt or now_npt().strftime("%Y-%m-%d")
    days = store.candle_days()
    latest = days[-1] if days else None
    missing = _weekdays_after(latest, today) if latest else 99
    return {
        "today_npt": today,
        "latest_local_day": latest,
        "weekdays_behind": missing,
        "stale": missing >= STALE_WEEKDAYS,
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="NEPSE SMC dashboard daily updater")
    ap.add_argument("--full", action="store_true", help="rebuild all candles + summaries from scratch")
    ap.add_argument("--ingest-only", action="store_true")
    ap.add_argument("--no-ingest", action="store_true")
    ap.add_argument("--backtest", action="store_true", help="recompute score backtest")
    ap.add_argument("--no-backtest", action="store_true", help="skip the backtest even if none exists yet")
    ap.add_argument("--max-floor", type=int, default=None, help="cap floorsheet downloads this run")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    from . import archive

    if args.dry_run:
        idx = archive.archive_index()
        st = store.load_state()
        fs, sm = idx["floorsheet"], idx["summary"]
        dirty_fs = [d for d, s in fs.items() if st["floorsheet"].get(d) != s]
        dirty_sm = sorted(sm)[-30:]
        dirty_sm = [d for d in dirty_sm if st["summary"].get(d) != sm[d]]
        print(f"archive: {len(fs)} floorsheet days, {len(sm)} summary days, latest {max(fs)}")
        print(f"local: {len(store.candle_days())} candle days, {len(store.summary_days())} summary days")
        print(f"would fetch: {len(dirty_fs)} floorsheet days {dirty_fs[:12]}{'...' if len(dirty_fs) > 12 else ''}; {len(dirty_sm)} summary days")
        return 0

    ingest_report = None
    if not args.no_ingest:
        from .ingest import ingest

        ingest_report = ingest(rebuild_all=args.full, max_floor_downloads=args.max_floor)

    if args.ingest_only:
        print("ingest-only done")
        return 0

    from .run import run_scan

    result = run_scan()
    meta = result["meta"]
    print(f"scan: {meta['symbols']} symbols ranked for {meta['date']} "
          f"(flow window {meta['flow_start']} -> {meta['flow_end']}, {meta['flow_days']} days)")

    if args.backtest or (not args.no_backtest and not BACKTEST_FILE.exists()):
        from .backtest import compute_backtest

        bt = compute_backtest()
        write_json(BACKTEST_FILE, bt)
        if "meta" in result:
            write_json(DATA.parent / "dashboard" / "data" / "backtest.json", bt)
        if bt:
            s = bt.get("summary") or {}
            print(f"backtest: {s.get('n_obs', 0):,} obs, rank IC {s.get('rank_ic')}, "
                  f"top-decile fwd5 {s.get('top_decile_fwd5_pct')}% vs all {s.get('all_fwd5_pct')}%")

    st = staleness(store.load_state())
    meta["staleness"] = st
    # keep the feed's meta in sync with the staleness block
    feed = read_json_any(DATA.parent / "dashboard" / "data" / "meta.json")
    if feed:
        feed["staleness"] = st
        write_json(DATA.parent / "dashboard" / "data" / "meta.json", feed, indent=1)

    print(f"staleness: latest local day {st['latest_local_day']} | today (NPT) {st['today_npt']} | "
          f"weekdays behind {st['weekdays_behind']}")
    if st["stale"]:
        print("STALE: no new trading day locally for too long - check the archive scraper", file=sys.stderr)
        return 3
    return 0


def read_json_any(path):
    try:
        return read_json(path)
    except Exception:
        return None


if __name__ == "__main__":
    sys.exit(main())
