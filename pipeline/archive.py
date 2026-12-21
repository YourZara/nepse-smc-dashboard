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
    for t in tree:
        if t.get("type") != "blob":
            continue
        p = t["path"]
        if p.startswith("Floorsheet/") and p.endswith(".csv"):
            day = p[len("Floorsheet/"):-4]
            if len(day) == 10 and day[4] == "-":
                floors[day] = t["sha"]
        elif p.startswith("Summary/") and p.endswith("_brokers.csv"):
            day = p[len("Summary/"):len("Summary/") + 10]
            if len(day) == 10 and day[4] == "-":
                summaries[day] = t["sha"]
    return {"floorsheet": dict(sorted(floors.items())), "summary": dict(sorted(summaries.items()))}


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
