"""Detect genuinely missing recent weekdays and ask the archive to recover them.

Dispatches the archive's ``recover_date.yml`` workflow via the ``gh`` CLI.
Requires a token with workflow permission on the archive repo, provided as the
``ARCHIVE_TOKEN`` secret in this repository (or ``GH_TOKEN`` locally).

Holiday-aware: a weekday is skipped when the archive already published it, or
when the archive's own daily scraper completed successfully that day without
publishing a file (NEPSE was closed).
"""
from __future__ import annotations

import os
import subprocess
from datetime import date, timedelta

from . import store
from .common import ARCHIVE_REPO, now_npt

LOOKBACK_DAYS = 5


def candidate_missing_weekdays(
    today: date,
    have_days: set[str],
    published_days: set[str] | None = None,
    scraper_success_days: set[str] | None = None,
    lookback_days: int = LOOKBACK_DAYS,
) -> list[str]:
    """Weekdays in the lookback window that are truly missing, not holidays."""
    published = published_days or set()
    scraper_ok = scraper_success_days or set()
    out = []
    for i in range(lookback_days):
        d = today - timedelta(days=i)
        if d.weekday() >= 5:
            continue
        ds = d.isoformat()
        if ds in have_days:
            continue
        if ds in published:
            # Archive has it; normal ingest will pick it up (no recovery needed).
            continue
        if ds in scraper_ok:
            # Archive scraper ran successfully but published nothing => holiday.
            continue
        out.append(ds)
    return sorted(out)


def missing_recent_weekdays(
    lookback_days: int = LOOKBACK_DAYS,
    *,
    today: date | None = None,
    have_days: set[str] | None = None,
    published_days: set[str] | None = None,
    scraper_success_days: set[str] | None = None,
) -> list[str]:
    today = today or now_npt().date()
    have = set(store.candle_days()) if have_days is None else have_days
    return candidate_missing_weekdays(
        today, have, published_days, scraper_success_days, lookback_days
    )


def main() -> int:
    from . import archive

    published: set[str] | None = None
    success_days: set[str] | None = None
    try:
        published = set(archive.archive_index()["floorsheet"])
    except Exception as exc:
        print(f"self-heal: could not verify archive days ({exc}); using local check only")
    try:
        runs = archive.archive_scraper_runs(limit=30)
        success_days = {r["day_utc"] for r in runs
                        if r.get("conclusion") == "success" and r.get("day_utc")}
    except Exception as exc:
        print(f"self-heal: could not check archive scraper health ({exc})")
    days = missing_recent_weekdays(published_days=published,
                                   scraper_success_days=success_days)
    if not days:
        print("self-heal: no missing recent trading weekdays")
        return 0
    token = os.environ.get("GH_TOKEN") or os.environ.get("ARCHIVE_TOKEN")
    if not token:
        print(f"self-heal: missing weekdays {days} - no token, not dispatching")
        return 0
    failed = False
    for d in days:
        print(f"self-heal: dispatching recover_date for {d}")
        r = subprocess.run(
            ["gh", "workflow", "run", "recover_date.yml",
             "--repo", ARCHIVE_REPO, "-f", f"date={d}"],
            env={**os.environ, "GH_TOKEN": token},
            capture_output=True, text=True,
        )
        if r.returncode != 0:
            print("  failed:", (r.stderr or r.stdout).strip()[:300])
            failed = True
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
