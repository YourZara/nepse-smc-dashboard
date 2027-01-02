"""Daily orchestrator: ingest new archive days -> scan -> write dashboard feed.

    python -m pipeline.daily                 # normal daily run (auto backtest refresh)
    python -m pipeline.daily --full          # rebuild every candle + summary
    python -m pipeline.daily --ingest-only   # fetch data, no scan
    python -m pipeline.daily --no-ingest     # scan + write only (offline)
    python -m pipeline.daily --backtest      # force recompute the score backtest
    python -m pipeline.daily --no-backtest   # never recompute the backtest
    python -m pipeline.daily --wait-archive 15
    python -m pipeline.daily --dry-run       # report what would happen

Exit codes: 0 ok / nothing new, 3 stale (local data behind archive or the
archive scraper has been failing for several weekdays), 1 hard failure.
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone

from . import store
from .common import NPT, now_npt, now_utc, read_json, write_json
from .common import BACKTEST_FILE, DASH_DATA

STALE_WEEKDAYS = 3  # trading days without a new candle day before warning
AUTO_BACKTEST_AGE_DAYS = 7
AUTO_BACKTEST_HORIZON = 5
AUTO_BACKTEST_STEP = 5  # sessions of new forward data before a refresh


def _weekdays_after(day: str, upto: str) -> int:
    from .common import weekdays_between

    return weekdays_between(day, upto)


def evaluate_staleness(
    *,
    today: str,
    latest_local: str | None,
    archive_latest: str | None = None,
    scraper_ok: bool | None = None,
    last_success_day: str | None = None,
    stale_weekdays: int = STALE_WEEKDAYS,
    local_summary_latest: str | None = None,
    archive_summary_latest: str | None = None,
) -> dict:
    """Pure staleness decision (separated from IO so it is testable).

    * A session is only usable when both candles and Summary exist, so the
      effective local/archive session is the earlier of the two dates.
    * Local data behind the archive's newest day => stale immediately.
    * Local matches the archive and the archive scraper is healthy => a gap is
      a holiday / not-yet-published session, not a failure.
    * Archive scraper failing for ``stale_weekdays``+ weekdays => genuine stale.
    * If scraper health is unknown, fall back to the calendar heuristic.
    """
    local_session = latest_local
    if local_summary_latest:
        local_session = (min(latest_local, local_summary_latest)
                         if latest_local else local_summary_latest)
    archive_session = archive_latest
    if archive_summary_latest:
        archive_session = (min(archive_latest, archive_summary_latest)
                           if archive_latest else archive_summary_latest)
    missing_local = (_weekdays_after(local_session, today)
                     if local_session else 99)
    missing_archive = (_weekdays_after(archive_session, today)
                       if archive_session else missing_local)
    if not latest_local:
        stale, reason = True, "no-local-data"
    elif archive_latest and latest_local < archive_latest:
        stale, reason = True, "local-behind-archive"
    elif (archive_summary_latest and local_summary_latest
          and local_summary_latest < archive_summary_latest):
        stale, reason = True, "local-summary-behind-archive"
    elif local_session and archive_session and local_session < archive_session:
        stale, reason = True, "local-behind-archive"
    elif scraper_ok is True:
        stale = False
        reason = "awaiting-session-or-holiday" if missing_local else "current"
    elif scraper_ok is False:
        stale = max(missing_local, missing_archive) >= stale_weekdays
        reason = "archive-scraper-outage" if stale else "recent-archive-gap"
    else:
        stale = missing_local >= stale_weekdays
        reason = "calendar-heuristic" if stale else "current-or-awaiting"
    return {
        "today_npt": today,
        "latest_local_day": local_session,
        "latest_local_candle_day": latest_local,
        "latest_local_summary_day": local_summary_latest,
        "archive_latest_day": archive_session,
        "archive_candle_latest_day": archive_latest,
        "archive_summary_latest_day": archive_summary_latest,
        "weekdays_behind": missing_local,
        "archive_weekdays_behind": missing_archive,
        "stale": stale,
        "reason": reason,
        "archive_scraper_ok": scraper_ok,
        "archive_last_success_day": last_success_day,
    }


def staleness(state: dict, today_npt: str | None = None,
              archive_latest: str | None = None,
              health: dict | None = None) -> dict:
    """How far behind is the local data vs the archive / today (NPT)?"""
    today = today_npt or now_npt().strftime("%Y-%m-%d")
    days = store.candle_days()
    latest = days[-1] if days else None
    sm_days = store.summary_days()
    latest_summary = sm_days[-1] if sm_days else None
    archive_latest = archive_latest or state.get("archive_latest_day")
    archive_summary = state.get("archive_summary_latest_day")
    health = health or {}
    return evaluate_staleness(
        today=today,
        latest_local=latest,
        archive_latest=archive_latest,
        scraper_ok=health.get("ok"),
        last_success_day=health.get("last_success_day"),
        local_summary_latest=latest_summary,
        archive_summary_latest=archive_summary,
    )


def _parse_utc(ts: str | None) -> datetime | None:
    if not ts:
        return None
    try:
        return datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def backtest_needed(bt: dict | None, days: list[str] | None = None,
                    now: datetime | None = None,
                    max_age_days: int = AUTO_BACKTEST_AGE_DAYS,
                    step: int = AUTO_BACKTEST_STEP) -> bool:
    """Whether the stored backtest should be refreshed on this run."""
    if not bt or bt.get("error") or not bt.get("summary"):
        return True
    now = now or now_utc()
    gen = _parse_utc(bt.get("generated_utc"))
    if gen is None or (now - gen).total_seconds() >= max_age_days * 86400:
        return True
    days = days if days is not None else store.candle_days()
    if len(days) <= AUTO_BACKTEST_HORIZON + 1:
        return False
    per_dates = [r.get("date") for r in bt.get("per_date", []) if r.get("date")]
    if not per_dates:
        return True
    newest_bt = max(per_dates)
    if newest_bt not in days:
        return True
    latest_scorable = days[-(AUTO_BACKTEST_HORIZON + 1)]
    return days.index(latest_scorable) - days.index(newest_bt) >= step


def wait_for_archive(expected_day: str, minutes: int):
    """Wait for today's archive session if the archive scraper is still pending."""
    from . import archive

    wd = datetime.strptime(expected_day, "%Y-%m-%d").weekday()
    if minutes <= 0 or wd >= 5:
        return {"ready": False, "holiday": False, "latest": None,
                "attempts": 0, "reason": "skipped"}
    print(f"archive wait: waiting up to {minutes}m for {expected_day}")
    res = archive.wait_for_archive_day(expected_day, max_minutes=minutes)
    print(f"archive wait: {res.get('reason')} (floorsheet {res.get('latest_floorsheet')}, "
          f"summary {res.get('latest_summary')}, {res.get('attempts')} checks)")
    return res


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="NEPSE SMC dashboard daily updater")
    ap.add_argument("--full", action="store_true", help="rebuild all candles + summaries from scratch")
    ap.add_argument("--ingest-only", action="store_true")
    ap.add_argument("--no-ingest", action="store_true")
    ap.add_argument("--backtest", action="store_true", help="force recompute score backtest")
    ap.add_argument("--no-backtest", action="store_true", help="never recompute the backtest")
    ap.add_argument("--wait-archive", type=int, default=0, metavar="MINUTES",
                    help="wait up to MINUTES for today's archive session if unpublished")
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

    wait_report = None
    if not args.no_ingest and args.wait_archive > 0:
        wait_report = wait_for_archive(now_npt().strftime("%Y-%m-%d"), args.wait_archive)

    ingest_report = None
    if not args.no_ingest:
        from .ingest import ingest

        ingest_report = ingest(rebuild_all=args.full, max_floor_downloads=args.max_floor)

    if args.ingest_only:
        print("ingest-only done")
        return 0

    # Refresh the backtest before the scan so the feed/meta pick up the new copy.
    bt_existing = read_json_any(BACKTEST_FILE)
    should_bt = args.backtest or (
        not args.no_backtest and backtest_needed(bt_existing)
    )
    if should_bt:
        from .backtest import compute_backtest

        bt = compute_backtest()
        if bt and not bt.get("error"):
            write_json(BACKTEST_FILE, bt)
            if DASH_DATA.is_dir():
                write_json(DASH_DATA / "backtest.json", bt)
            s = bt.get("summary") or {}
            print(f"backtest: {s.get('n_obs', 0):,} obs, rank IC {s.get('rank_ic')}, "
                  f"top-20%-cutoff fwd5 {s.get('top_decile_fwd5_pct')}% vs all {s.get('all_fwd5_pct')}%")
        else:
            print(f"backtest refresh failed: {bt.get('error') if isinstance(bt, dict) else bt}")
            if not BACKTEST_FILE.exists():
                write_json(BACKTEST_FILE, bt)

    from .run import backfill_missing_snapshots, run_scan

    filled = backfill_missing_snapshots()
    if filled:
        print(f"snapshots backfilled: {filled}")

    result = run_scan()
    meta = result["meta"]
    print(f"scan: {meta['symbols']} symbols ranked for {meta['date']} "
          f"(flow window {meta['flow_start']} -> {meta['flow_end']}, {meta['flow_days']} days)")

    st_state = store.load_state()
    health = None
    if not args.no_ingest:
        try:
            health = archive.scraper_health()
        except Exception as exc:
            health = {"ok": None, "error": str(exc)}
    st = staleness(st_state, archive_latest=st_state.get("archive_latest_day"), health=health)
    if wait_report:
        st["archive_wait"] = wait_report
    meta["staleness"] = st
    # keep the feed's meta in sync with the staleness block
    feed = read_json_any(DASH_DATA / "meta.json")
    if feed:
        feed["staleness"] = st
        write_json(DASH_DATA / "meta.json", feed, indent=1)

    print(f"staleness: latest local day {st['latest_local_day']} | archive {st['archive_latest_day']} | "
          f"today (NPT) {st['today_npt']} | weekdays behind {st['weekdays_behind']} | "
          f"reason {st['reason']}")
    if st["stale"]:
        print("STALE: local data is behind the archive or the archive scraper is failing", file=sys.stderr)
        return 3
    return 0


def read_json_any(path):
    try:
        return read_json(path)
    except Exception:
        return None


if __name__ == "__main__":
    sys.exit(main())
