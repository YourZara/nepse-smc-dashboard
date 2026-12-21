"""Shared paths, JSON helpers and small formatting utilities."""
from __future__ import annotations

import json
import math
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VENDOR = ROOT / "vendor"
DATA = ROOT / "pipeline" / "data"
WORK = ROOT / ".work"
DASH = ROOT / "dashboard"
DASH_DATA = DASH / "data"
DASH_SYM = DASH_DATA / "sym"

CANDLES_DIR = DATA / "candles"          # one <day>.csv.gz per trading day
SUMMARY_DIR = DATA / "summary"          # one <day>.csv.gz per trading day (rolling)
SNAPSHOTS_DIR = DATA / "snapshots"      # one <day>.json per daily score snapshot
STATE_FILE = DATA / "state.json"        # shas + last run bookkeeping
BACKTEST_FILE = DATA / "backtest.json"

ARCHIVE_REPO = os.environ.get("ARCHIVE_REPO", "jagdishsah126/nepse-floorsheet-archive")
ARCHIVE_BRANCH = os.environ.get("ARCHIVE_BRANCH", "main")
RAW_BASE = f"https://raw.githubusercontent.com/{ARCHIVE_REPO}/{ARCHIVE_BRANCH}"
API_BASE = f"https://api.github.com/repos/{ARCHIVE_REPO}"

# How many recent Summary days are kept (compressed) in the repo.
SUMMARY_KEEP_DAYS = 60
# Bars sent to the browser by default per symbol.
DISPLAY_BARS = 150

NPT = timezone(timedelta(hours=5, minutes=45))


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def setup_vendor() -> None:
    """Make the vendored ``nepse_smc`` package importable."""
    import sys

    v = str(VENDOR)
    if v not in sys.path:
        sys.path.insert(0, v)


def now_npt() -> datetime:
    return datetime.now(NPT)


def api_headers() -> dict:
    tok = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    h = {"Accept": "application/vnd.github+json", "User-Agent": "nepse-smc-dashboard"}
    if tok:
        h["Authorization"] = f"Bearer {tok}"
    return h


def read_json(path, default=None):
    p = Path(path)
    if not p.exists():
        return default
    return json.loads(p.read_text(encoding="utf-8"))


def jsonable(obj):
    """Recursively convert numpy / pandas scalars and NaN to plain JSON types."""
    if obj is None:
        return None
    if isinstance(obj, dict):
        return {str(k): jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [jsonable(v) for v in obj]
    if isinstance(obj, bool):
        return obj
    if isinstance(obj, int):
        return obj
    if isinstance(obj, float):
        if math.isnan(obj) or math.isinf(obj):
            return None
        return obj
    # numpy scalars expose .item()
    item = getattr(obj, "item", None)
    if callable(item):
        try:
            return jsonable(obj.item())
        except Exception:
            pass
    return obj


def write_json(path, obj, indent=None) -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    obj = jsonable(obj)
    if indent:
        s = json.dumps(obj, ensure_ascii=False, indent=indent)
    else:
        s = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(s + "\n", encoding="utf-8")
    tmp.replace(p)
    return p


def write_text(path, text: str) -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(p)
    return p


def weekdays_between(after_day: str, upto_day: str) -> int:
    """Count Mon-Fri dates strictly greater than after_day and <= upto_day.

    Used only as a coarse staleness heuristic (NEPSE public holidays are not
    modelled, so the banner stays informational rather than alarming).
    """
    a = datetime.strptime(after_day, "%Y-%m-%d").date()
    b = datetime.strptime(upto_day, "%Y-%m-%d").date()
    n = 0
    d = a + timedelta(days=1)
    while d <= b:
        if d.weekday() < 5:
            n += 1
        d += timedelta(days=1)
    return n


def safe_symbol(sym: str) -> str:
    """Filesystem-safe name for a NEPSE symbol (some contain '/')."""
    return "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in str(sym))
