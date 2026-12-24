"""Archive access: list available days via the GitHub tree API, fetch raw files on demand.

Nothing is cloned. The tree listing is a single small API call; raw files are
fetched only for days that are new or whose blob sha changed upstream.
"""
from __future__ import annotations

import os
import time
from concurrent.futures import ThreadPoolExecutor

import requests

from .common import API_BASE, ARCHIVE_BRANCH, RAW_BASE, api_headers

SCRAPE_WORKFLOW = "daily_scrape.yml"


class ArchiveContractError(RuntimeError):
    """Raised when the archive no longer matches the expected layout/contract."""


def _api_get_json(url: str, params: dict | None = None, tries: int = 4):
    last = None
    for attempt in range(tries):
        try:
            r = requests.get(url, params=params, headers=api_headers(), timeout=60)
            if r.status_code == 200:
                return r.json()
            if r.status_code == 404:
                raise RuntimeError(f"GitHub API 404 for {url}")
            if r.status_code in (403, 429):
                time.sleep(5 * (attempt + 1))
                last = f"HTTP {r.status_code}"
                continue
            r.raise_for_status()
        except (requests.RequestException, ValueError) as exc:
            last = str(exc)
            time.sleep(3 * (attempt + 1))
    raise RuntimeError(f"GitHub API failed for {url}: {last}")


def _tree(ref: str):
    url = f"{API_BASE}/git/trees/{ref}?recursive=1"
    last = None
    for attempt in range(4):
        try:
            r = requests.get(url, headers=api_headers(), timeout=60)
            if r.status_code == 200:
                j = r.json()
                if j.get("truncated"):
                    raise RuntimeError("git tree response truncated - unexpected for this archive")
                return j.get("tree", [])
            if r.status_code in (403, 429):
                time.sleep(5 * (attempt + 1))
                last = f"HTTP {r.status_code}"
                continue
            r.raise_for_status()
        except requests.RequestException as exc:
            last = str(exc)
            time.sleep(3 * (attempt + 1))
    raise RuntimeError(f"GitHub tree API failed for {ref}: {last}")


def archive_index(ref: str | None = None) -> dict:
    """Return {'floorsheet': {day: sha}, 'summary': {day: sha}} from the archive tree."""
    tree = _tree(ref or ARCHIVE_BRANCH)
    floors: dict[str, str] = {}
    summaries: dict[str, str] = {}
    def is_day(value: str) -> bool:
        return (len(value) == 10 and value[4] == "-" and value[7] == "-"
                and all(ch.isdigit() for ch in value.replace("-", "")))

    for t in tree:
        if t.get("type") != "blob":
            continue
        p = t["path"]
        if p.startswith("Floorsheet/") and p.endswith(".csv"):
            day = p[len("Floorsheet/"):-4]
            if "/" not in day and is_day(day):
                floors[day] = t["sha"]
        elif p.startswith("Summary/") and p.endswith("_brokers.csv"):
            day = p[len("Summary/"):-len("_brokers.csv")]
            if "/" not in day and is_day(day):
                summaries[day] = t["sha"]
    if not floors or not summaries:
        raise ArchiveContractError(
            "archive layout changed: expected Floorsheet/YYYY-MM-DD.csv and "
            f"Summary/YYYY-MM-DD_brokers.csv on {ref or ARCHIVE_BRANCH}; "
            f"found {len(floors)} floorsheets and {len(summaries)} summaries"
        )
    return {"floorsheet": dict(sorted(floors.items())), "summary": dict(sorted(summaries.items()))}


def _date_of_ts(ts: str | None) -> str | None:
    if not ts or len(ts) < 10:
        return None
    return ts[:10]


def archive_scraper_runs(limit: int = 20) -> list[dict]:
    """Recent archive daily-scraper workflow runs (newest first, normalized)."""
    url = f"{API_BASE}/actions/workflows/{SCRAPE_WORKFLOW}/runs"
    j = _api_get_json(url, params={"per_page": limit})
    out = []
    for r in j.get("workflow_runs", []):
        created = r.get("created_at")
        out.append({
            "created_at": created,
            "day_utc": _date_of_ts(created),
            "status": r.get("status"),
            "conclusion": r.get("conclusion"),
            "event": r.get("event"),
        })
    return out


def scraper_health(today_utc: str | None = None, stale_weekdays: int = 3) -> dict:
    """Whether the archive scraper recently succeeded (holiday vs outage signal)."""
    from .common import weekdays_between

    try:
        runs = archive_scraper_runs(limit=20)
    except Exception as exc:
        return {"ok": None, "last_success_day": None, "error": str(exc)}
    successes = [_date_of_ts(r.get("created_at")) for r in runs
                 if r.get("conclusion") == "success"]
    successes = [d for d in successes if d]
    last_success = max(successes) if successes else None
    today_utc = today_utc or time.strftime("%Y-%m-%d", time.gmtime())
    if last_success is None:
        return {"ok": False, "last_success_day": None, "runs": len(runs)}
    behind = weekdays_between(last_success, today_utc) if today_utc > last_success else 0
    return {
        "ok": behind < stale_weekdays,
        "last_success_day": last_success,
        "weekdays_since_success": behind,
        "runs": len(runs),
    }


def wait_for_archive_day(
    expected_day: str,
    max_minutes: int = 15,
    poll_seconds: int = 60,
    *,
    index_fn=archive_index,
    runs_fn=archive_scraper_runs,
    sleep_fn=time.sleep,
    now_utc_fn=None,
) -> dict:
    """Wait (bounded) for the archive to publish both files for ``expected_day``.

    A session is only complete when both the Floorsheet and the per-broker
    Summary exist; otherwise ingest would score an older Summary day. Stops
    immediately when the archive's own daily scraper succeeded that day and
    neither file appeared - that means the market was closed (holiday).
    """
    from .common import now_utc

    now_utc_fn = now_utc_fn or now_utc
    deadline = now_utc_fn().timestamp() + max(0, max_minutes) * 60
    attempts = 0
    while True:
        attempts += 1
        try:
            idx = index_fn()
            fs = idx.get("floorsheet") or {}
            sm = idx.get("summary") or {}
            latest_fs = max(fs) if fs else None
            latest_sm = max(sm) if sm else None
        except Exception as exc:
            latest_fs, latest_sm, err = None, None, str(exc)
        else:
            err = None
        floors_ready = bool(latest_fs and latest_fs >= expected_day)
        summary_ready = bool(latest_sm and latest_sm >= expected_day)
        if floors_ready and summary_ready:
            return {"ready": True, "holiday": False, "latest": latest_fs,
                    "latest_floorsheet": latest_fs, "latest_summary": latest_sm,
                    "attempts": attempts, "reason": "published"}
        try:
            runs = runs_fn(limit=10)
        except Exception:
            runs = []
        ran_ok_today = any(
            r.get("conclusion") == "success" and r.get("day_utc") == expected_day
            for r in runs
        )
        if ran_ok_today and not floors_ready and not summary_ready:
            return {"ready": False, "holiday": True, "latest": latest_fs,
                    "latest_floorsheet": latest_fs, "latest_summary": latest_sm,
                    "attempts": attempts, "reason": "archive-ran-successfully-no-new-session"}
        if now_utc_fn().timestamp() >= deadline:
            if floors_ready or summary_ready:
                reason = "partial-archive-session"
            else:
                reason = err or "timeout"
            return {"ready": False, "holiday": False, "latest": latest_fs,
                    "latest_floorsheet": latest_fs, "latest_summary": latest_sm,
                    "attempts": attempts, "reason": reason}
        sleep_fn(min(poll_seconds, max(1, deadline - now_utc_fn().timestamp())))


def fetch_raw(path: str, dest=None, tries: int = 4, timeout=(15, 300)):
    """Fetch a raw archive file. Returns bytes, or dest path if dest given, or None on 404."""
    url = f"{RAW_BASE}/{path}"
    last = None
    for attempt in range(tries):
        try:
            r = requests.get(url, timeout=timeout, stream=dest is not None)
            if r.status_code == 404:
                r.close()
                return None
            r.raise_for_status()
            if dest is None:
                return r.content
            tmp = str(dest) + ".part"
            with open(tmp, "wb") as f:
                for chunk in r.iter_content(1 << 16):
                    f.write(chunk)
            r.close()
            os.replace(tmp, dest)
            return dest
        except requests.RequestException as exc:
            last = exc
            time.sleep(2 ** attempt)
    raise RuntimeError(f"download failed after {tries} tries: {url}: {last}")


def fetch_many(paths: list[str], workers: int = 6) -> dict[str, bytes | None]:
    """Fetch several raw files concurrently -> {path: bytes or None}."""
    out: dict[str, bytes | None] = {}

    def one(p):
        try:
            return p, fetch_raw(p)
        except Exception:
            return p, None

    with ThreadPoolExecutor(max_workers=workers) as ex:
        for p, data in ex.map(one, paths):
            out[p] = data
    return out
