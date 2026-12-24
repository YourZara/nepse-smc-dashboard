"""Local storage: per-day candle files, rolling Summary files, and run state.

Design notes
------------
* Candles and Summary are stored **one gzipped CSV per trading day**. A new day
  appends one small file; a repaired historical day replaces exactly one file.
  No monolithic blob is ever rewritten, so diffs stay tiny and reproducible.
* ``state.json`` records the blob sha of every archive file we have ingested.
  A day is re-fetched only when its sha changes upstream (the archive repairs
  history occasionally - 10 files were repaired on 2026-12-20).
* Summary retention is rolling (``SUMMARY_KEEP_DAYS``) because the broker-flow
  window is 20 days; older summaries add weight without changing any number.
"""
from __future__ import annotations

import gzip
import io
from pathlib import Path

import pandas as pd

from .common import (
    CANDLES_DIR,
    STATE_FILE,
    SUMMARY_DIR,
    SUMMARY_KEEP_DAYS,
    read_json,
    write_json,
)

CANDLE_COLUMNS = [
    "date", "symbol", "open", "high", "low", "close",
    "volume", "turnover", "trades", "vwap", "close_exact",
]
SUMMARY_USECOLS = [
    "business_date", "broker_id", "broker_name", "stock_symbol",
    "buy_qty", "buy_amount", "sell_qty", "sell_amount",
    "net_qty", "net_cash", "gross_turnover", "contracts",
]


# --------------------------------------------------------------------------- state
def load_state() -> dict:
    st = read_json(STATE_FILE, default=None)
    if not st:
        st = {"floorsheet": {}, "summary": {}, "runs": []}
    st.setdefault("floorsheet", {})
    st.setdefault("summary", {})
    st.setdefault("runs", [])
    return st


def save_state(st: dict) -> None:
    st["runs"] = st.get("runs", [])[-40:]
    write_json(STATE_FILE, st, indent=1)


# --------------------------------------------------------------------------- candles
def candle_path(day: str) -> Path:
    return CANDLES_DIR / f"{day}.csv.gz"


def write_candles(day: str, df: pd.DataFrame) -> Path:
    p = candle_path(day)
    p.parent.mkdir(parents=True, exist_ok=True)
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", compresslevel=9, mtime=0) as gz:
        gz.write(df[CANDLE_COLUMNS].to_csv(index=False).encode("utf-8"))
    tmp = p.with_suffix(".gz.tmp")
    tmp.write_bytes(buf.getvalue())
    tmp.replace(p)
    return p


def read_candles(day: str) -> pd.DataFrame | None:
    p = candle_path(day)
    if not p.exists():
        return None
    df = pd.read_csv(p, dtype={"symbol": str})
    df["close_exact"] = df["close_exact"].astype(bool)
    return df


def candle_days() -> list[str]:
    if not CANDLES_DIR.is_dir():
        return []
    return sorted(p.name[:10] for p in CANDLES_DIR.glob("*.csv.gz"))


def load_all_candles(days: list[str] | None = None) -> pd.DataFrame:
    days = days or candle_days()
    frames = [d for d in (read_candles(day) for day in days) if d is not None and not d.empty]
    if not frames:
        return pd.DataFrame(columns=CANDLE_COLUMNS)
    out = pd.concat(frames, ignore_index=True)
    out["close_exact"] = out["close_exact"].astype(bool)
    out = out.sort_values(["symbol", "date"]).reset_index(drop=True)
    # Matches nepse_smc.candles.build_candles: backfilled days have no open, so
    # use the previous close (first bar falls back to its VWAP).
    if out["open"].isna().any():
        prev_close = out.groupby("symbol", sort=False)["close"].shift(1)
        out["open"] = out["open"].fillna(prev_close).fillna(out["vwap"])
    return out


# --------------------------------------------------------------------------- summary
def summary_path(day: str) -> Path:
    return SUMMARY_DIR / f"{day}.csv.gz"


def write_summary(day: str, df: pd.DataFrame) -> Path:
    missing = [c for c in SUMMARY_USECOLS if c not in df.columns]
    if missing:
        raise ValueError(f"summary {day}: missing expected column(s): {', '.join(missing)}")
    p = summary_path(day)
    p.parent.mkdir(parents=True, exist_ok=True)
    # Keep the stable storage schema; the archive may add extra columns
    # (e.g. buy_vwap/sell_vwap) that the dashboard does not need.
    cols = [c for c in SUMMARY_USECOLS if c in df.columns]
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", compresslevel=9, mtime=0) as gz:
        gz.write(df[cols].to_csv(index=False).encode("utf-8"))
    tmp = p.with_suffix(".gz.tmp")
    tmp.write_bytes(buf.getvalue())
    tmp.replace(p)
    return p


def read_summary(day: str) -> pd.DataFrame | None:
    p = summary_path(day)
    if not p.exists():
        return None
    return pd.read_csv(p, dtype={"stock_symbol": str})


def summary_days() -> list[str]:
    if not SUMMARY_DIR.is_dir():
        return []
    return sorted(p.name[:10] for p in SUMMARY_DIR.glob("*.csv.gz"))


def prune_summary(keep_days: int = SUMMARY_KEEP_DAYS) -> list[str]:
    """Delete Summary files older than the newest ``keep_days`` days."""
    days = summary_days()
    if len(days) <= keep_days:
        return []
    drop = days[:-keep_days]
    for d in drop:
        summary_path(d).unlink(missing_ok=True)
    return drop


def load_summaries(days: list[str]) -> pd.DataFrame:
    frames = [d for d in (read_summary(day) for day in days) if d is not None and not d.empty]
    if not frames:
        return pd.DataFrame(columns=SUMMARY_USECOLS)
    out = pd.concat(frames, ignore_index=True)
    before = len(out)
    out = out[out["broker_id"].notna()].copy()
    if not out.empty:
        out["broker_id"] = out["broker_id"].astype("int64")
    return out.reset_index(drop=True)
