"""Detect missing recent weekdays locally and ask the archive to recover them.

Dispatches the archive's ``recover_date.yml`` workflow via the ``gh`` CLI.
Requires a token with workflow permission on the archive repo, provided as the
``ARCHIVE_TOKEN`` secret in this repository (or ``GH_TOKEN`` locally).
"""
from __future__ import annotations

import os
import subprocess
from datetime import timedelta

from . import store
from .common import ARCHIVE_REPO, now_npt

LOOKBACK_DAYS = 5


def missing_recent_weekdays(lookback_days: int = LOOKBACK_DAYS) -> list[str]:
    have = set(store.candle_days())
    today = now_npt().date()
    out = []
    for i in range(lookback_days):
        d = today - timedelta(days=i)
        if d.weekday() < 5 and d.isoformat() not in have:
            out.append(d.isoformat())
    return sorted(out)


def main() -> int:
    days = missing_recent_weekdays()
    if not days:
        print("self-heal: no missing recent weekdays")
        return 0
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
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
