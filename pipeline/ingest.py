"""Ingest: pull new/repaired days from the archive and keep local data current.

Strategy
--------
1. **Bootstrap once** - download the archive's committed candle cache (~4.6 MB,
   all archived days) from the ``smc`` branch and split it into one file per day.
   Cloning the 5.1 GB of floorsheets is never necessary.
2. **Repair pass** - any day whose blob sha changed upstream is re-downloaded
   from ``Floorsheet/`` and its candles rebuilt. This is what fixes the 10
   files the archive repaired on 2026-12-20.
3. **Daily pass** - one new floorsheet (~10-30 MB) and one new Summary
   (~1.4 MB) per trading day.
"""
from __future__ import annotations

import gzip
import io
from pathlib import Path

import pandas as pd

from . import store
from .archive import archive_index, fetch_raw
from .common import (
    ARCHIVE_BRANCH,
    ARCHIVE_REPO,
    CANDLES_DIR,
    DATA,
    SUMMARY_KEEP_DAYS,
    WORK,
    read_json,
    setup_vendor,
    write_json,
)

PROFILES_DIR = DATA / "profiles"
PROFILE_KEEP_DAYS = 60
CACHE_URL = (
    f"https://raw.githubusercontent.com/{ARCHIVE_REPO}/smc/"
    "nepse_smc/data/daily_candles.csv.gz"
)


def _log(msg: str) -> None:
    print(msg, flush=True)


# --------------------------------------------------------------------------- bootstrap
def bootstrap_from_cache() -> int:
    """Seed per-day candle files from the archive's committed candle cache."""
    if store.candle_days():
        return 0
    _log(f"bootstrap: downloading prebuilt candle cache from {CACHE_URL}")
    raw = fetch_raw_url(CACHE_URL)
    if raw is None:
        _log("bootstrap: cache unavailable, will build from floorsheets instead")
        return 0
    try:
        raw = gzip.decompress(raw)
    except OSError:
        pass  # already plain CSV
    df = pd.read_csv(io.BytesIO(raw), dtype={"symbol": str})
    df["close_exact"] = df["close_exact"].astype(bool)
    n = 0
    for day, g in df.groupby("date", sort=True):
        store.write_candles(str(day), g.reset_index(drop=True))
        n += 1
    _log(f"bootstrap: wrote {n} daily candle files ({len(df):,} rows)")
    return n


def fetch_raw_url(url: str):
    """Fetch an absolute URL (used only for the one-time cache bootstrap)."""
    import requests

    for attempt in range(4):
        try:
            r = requests.get(url, timeout=(15, 300))
            if r.status_code == 404:
                return None
            r.raise_for_status()
            return r.content
        except requests.RequestException:
            import time

            time.sleep(2 ** attempt)
    return None


# --------------------------------------------------------------------------- candles
def rebuild_candle_day(day: str) -> pd.DataFrame | None:
    """Download one floorsheet day and build its candles + trade-size profile."""
    setup_vendor()
    from nepse_smc.candles import candles_from_file

    WORK.mkdir(parents=True, exist_ok=True)
    fs_dir = WORK / "fs"
    fs_dir.mkdir(parents=True, exist_ok=True)
    dest = fs_dir / f"{day}.csv"
    got = fetch_raw(f"Floorsheet/{day}.csv", dest=dest)
    if got is None:
        return None
    try:
        try:
            candles = candles_from_file(dest)
        except Exception as exc:
            _log(f"  ! {day}: candle build failed: {exc}")
            return None
        # NEPSE-specific profile from the raw contracts (small, kept 60 days).
        try:
            raw = pd.read_csv(dest, usecols=["contractQuantity"], dtype={"contractQuantity": float})
        except Exception:
            raw = None
        if raw is not None and not raw.empty:
            from .signals import trade_size_profile

            prof = trade_size_profile(raw)
            write_json(PROFILES_DIR / f"{day}.json", prof)
    finally:
        dest.unlink(missing_ok=True)
    if candles is None or candles.empty:
        return None
    return candles


def _prune_profiles(keep: int = PROFILE_KEEP_DAYS) -> None:
    if not PROFILES_DIR.is_dir():
        return
    files = sorted(PROFILES_DIR.glob("*.json"))
    for p in files[:-keep]:
        p.unlink(missing_ok=True)


# --------------------------------------------------------------------------- summary
def fetch_summary_day(day: str) -> bool:
    raw = fetch_raw(f"Summary/{day}_brokers.csv")
    if raw is None:
        return False
    df = pd.read_csv(io.BytesIO(raw), dtype={"stock_symbol": str})
    store.write_summary(day, df)
    return True


# --------------------------------------------------------------------------- orchestration
def ingest(
    rebuild_all: bool = False,
    max_floor_downloads: int | None = None,
    skip_summary: bool = False,
) -> dict:
    """Bring local data up to date with the archive. Returns a report dict."""
    st = store.load_state()
    idx = archive_index()
    fs_idx: dict[str, str] = idx["floorsheet"]
    sm_idx: dict[str, str] = idx["summary"]

    bootstrapped = 0
    if rebuild_all:
        for p in CANDLES_DIR.glob("*.csv.gz"):
            p.unlink()
        st["floorsheet"] = {}
    if not store.candle_days():
        bootstrapped = bootstrap_from_cache()
        if bootstrapped:
            # The archive's candle cache was built from its `smc` branch (which
            # predates the 10 repaired floorsheets on `main`). Record those
            # shas so only days that actually changed get re-downloaded.
            try:
                smc_fs = archive_index("smc")["floorsheet"]
            except Exception as exc:
                smc_fs = {}
                _log(f"bootstrap: could not read smc branch shas ({exc}); rebuilding all days would be slow")
            seeded = 0
            for day in store.candle_days():
                if day in smc_fs:
                    st["floorsheet"][day] = smc_fs[day]
                    seeded += 1
            if seeded:
                _log(f"bootstrap: seeded {seeded} unchanged day shas from smc branch")

    known_fs = st["floorsheet"]
    known_sm = st["summary"]

    # Days whose floorsheet blob changed or is unknown.
    dirty = [d for d, sha in fs_idx.items() if known_fs.get(d) != sha]
    dirty.sort()
    if max_floor_downloads is not None:
        # Newest first: the recent window is what the dashboard shows.
        dirty = dirty[-max_floor_downloads:]
    _log(f"ingest: {len(fs_idx)} archive days, {len(store.candle_days())} local candle days, "
         f"{len(dirty)} to (re)build")

    rebuilt, failed = [], []
    for i, day in enumerate(dirty, 1):
        try:
            candles = rebuild_candle_day(day)
        except Exception as exc:  # keep going; report at the end
            _log(f"  ! {day}: {exc}")
            failed.append(day)
            continue
        if candles is None or candles.empty:
            failed.append(day)
            continue
        store.write_candles(day, candles)
        known_fs[day] = fs_idx[day]
        rebuilt.append(day)
        if i % 10 == 0 or i == len(dirty):
            _log(f"  rebuilt {i}/{len(dirty)} ({day})")

    # Summary days: newest N days only (flow window needs 20).
    sm_days = sorted(sm_idx)
    wanted = sm_days[-SUMMARY_KEEP_DAYS:]
    sm_dirty = [d for d in wanted if known_sm.get(d) != sm_idx[d]]
    fetched_sm = []
    if not skip_summary:
        for day in sm_dirty:
            try:
                if fetch_summary_day(day):
                    known_sm[day] = sm_idx[day]
                    fetched_sm.append(day)
            except Exception as exc:
                _log(f"  ! summary {day}: {exc}")
        # Drop summaries we no longer keep.
        keep = set(wanted)
        for d in list(known_sm):
            if d not in keep:
                known_sm.pop(d, None)
        store.prune_summary(SUMMARY_KEEP_DAYS)
        _prune_profiles()

    # Forget candle shas for days that no longer exist upstream.
    for d in list(known_fs):
        if d not in fs_idx:
            known_fs.pop(d, None)

    st["floorsheet"] = dict(sorted(known_fs.items()))
    st["summary"] = dict(sorted(known_sm.items()))
    st["archive_latest_day"] = max(fs_idx) if fs_idx else None
    st["archive_summary_latest_day"] = max(sm_idx) if sm_idx else None
    st["last_ingest_utc"] = pd.Timestamp.utcnow().isoformat()
    store.save_state(st)

    report = {
        "archive_days": len(fs_idx),
        "local_days": len(store.candle_days()),
        "rebuilt": rebuilt,
        "failed": failed,
        "summary_fetched": fetched_sm,
        "bootstrapped_days": bootstrapped,
        "latest_archive_day": max(fs_idx) if fs_idx else None,
        "latest_local_day": max(store.candle_days()) if store.candle_days() else None,
    }
    _log(f"ingest: done. rebuilt {len(rebuilt)}, failed {len(failed)}, "
         f"summary +{len(fetched_sm)}, local latest {report['latest_local_day']}")
    return report
