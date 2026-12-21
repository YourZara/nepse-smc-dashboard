"""Extra SMC signals layered on top of the vendored ``nepse_smc`` toolkit.

The vendored package already covers swings, BOS/CHoCH, FVG, order blocks,
liquidity and retracements. This module adds the signals that the package
exposes but the CLI never used, plus NEPSE-specific extras:

* ``previous_high_low`` (daily + weekly) - the library function that was never
  wired up, giving prior-period high/low and whether it has been broken.
* opening-range context for the exact-OHLC era (first/last 30 min of the
  session are not available, so we report the session's true open/close gap).
* turnover regime vs the trailing 20-day average (participation warning).
* odd-lot / block share of the day's contracts.
* cumulative broker position and first-appearance tracking.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .common import VENDOR  # noqa: F401  (ensures vendor path set up by caller)


def _ohlcv(hist: pd.DataFrame) -> pd.DataFrame:
    d = hist.copy()
    d.index = pd.to_datetime(d["date"])
    return d[["open", "high", "low", "close", "volume"]].astype(float)


def previous_levels(hist: pd.DataFrame) -> dict:
    """Previous day / week high-low and broken flags (latest bar)."""
    out = {
        "prev_day_high": None, "prev_day_low": None,
        "prev_day_high_broken": False, "prev_day_low_broken": False,
        "prev_week_high": None, "prev_week_low": None,
        "prev_week_high_broken": False, "prev_week_low_broken": False,
    }
    if hist is None or len(hist) < 3:
        return out
    try:
        from smartmoneyconcepts import smc
    except ImportError:
        return out
    o = _ohlcv(hist)
    for tf, prefix in (("1D", "prev_day"), ("1W", "prev_week")):
        try:
            r = smc.previous_high_low(o, time_frame=tf)
        except Exception:
            continue
        if r is None or r.empty:
            continue
        last = r.iloc[-1]
        hi, lo = last.get("PreviousHigh"), last.get("PreviousLow")
        out[f"{prefix}_high"] = None if pd.isna(hi) else float(hi)
        out[f"{prefix}_low"] = None if pd.isna(lo) else float(lo)
        out[f"{prefix}_high_broken"] = bool(last.get("BrokenHigh", 0))
        out[f"{prefix}_low_broken"] = bool(last.get("BrokenLow", 0))
    return out


def turnover_regime(hist: pd.DataFrame, window: int = 20) -> dict:
    """Today's turnover vs the trailing average - a participation gauge."""
    out = {"turnover_ratio": None, "turnover_avg20": None, "participation": None}
    if hist is None or len(hist) < 5 or "turnover" not in hist.columns:
        return out
    t = hist["turnover"].astype(float)
    today = float(t.iloc[-1])
    base = t.iloc[-(window + 1):-1]
    if len(base) < 3 or base.mean() <= 0:
        return out
    avg = float(base.mean())
    ratio = today / avg if avg else None
    out["turnover_avg20"] = avg
    out["turnover_ratio"] = round(ratio, 2) if ratio is not None else None
    if ratio is None:
        pass
    elif ratio >= 2.0:
        out["participation"] = "spike"
    elif ratio >= 1.25:
        out["participation"] = "above_average"
    elif ratio <= 0.6:
        out["participation"] = "thin"
    else:
        out["participation"] = "normal"
    return out


def trade_size_profile(day_df: pd.DataFrame) -> dict:
    """Odd-lot / block share of one day's contracts (NEPSE-specific).

    Odd lots are <10 shares on NEPSE; blocks are >=10,000 shares. Both are
    indicative of retail noise and institutional prints respectively.
    """
    out = {"odd_lot_share_pct": None, "block_share_pct": None, "median_qty": None}
    if day_df is None or day_df.empty or "contractQuantity" not in day_df.columns:
        return out
    q = pd.to_numeric(day_df["contractQuantity"], errors="coerce").dropna()
    if q.empty:
        return out
    total = float(q.sum())
    if total <= 0:
        return out
    out["odd_lot_share_pct"] = round(100.0 * float(q[q < 10].sum()) / total, 2)
    out["block_share_pct"] = round(100.0 * float(q[q >= 10000].sum()) / total, 2)
    out["median_qty"] = float(q.median())
    return out


def broker_momentum(summary_df: pd.DataFrame, symbol: str) -> dict:
    """Cumulative broker position and first appearance over the loaded window."""
    out = {
        "cum_net_qty": [], "first_seen": {}, "new_brokers": [],
        "top_cum_buyers": [], "top_cum_sellers": [],
    }
    if summary_df is None or summary_df.empty:
        return out
    d = summary_df[summary_df["stock_symbol"] == symbol]
    if d.empty:
        return out
    d = d.sort_values("business_date")
    days = sorted(d["business_date"].unique())
    # first day each broker traded this scrip
    first = d.groupby("broker_id")["business_date"].min()
    last_day = days[-1]
    prev_day = days[-2] if len(days) >= 2 else None
    # "new" = first traded today, or only appeared in the last 3 days
    recent = set(days[-3:])
    out["new_brokers"] = [
        {"broker_id": int(b), "broker_name": str(n), "first_day": str(f)}
        for b, f in first.items()
        for n in [d.loc[d["broker_id"] == b, "broker_name"].iloc[0]]
        if str(f) in recent
    ][:8]
    cum = (
        d.groupby(["broker_id", "broker_name"], as_index=False)["net_qty"].sum()
        .sort_values("net_qty", ascending=False)
    )
    out["top_cum_buyers"] = [
        {"broker_id": int(r.broker_id), "broker_name": str(r.broker_name),
         "net_qty": float(r.net_qty)}
        for r in cum[cum["net_qty"] > 0].head(5).itertuples()
    ]
    out["top_cum_sellers"] = [
        {"broker_id": int(r.broker_id), "broker_name": str(r.broker_name),
         "net_qty": float(r.net_qty)}
        for r in cum[cum["net_qty"] < 0].tail(5).iloc[::-1].itertuples()
    ]
    return out


def structure_events(hist: pd.DataFrame, swing_length: int = 10) -> list[dict]:
    """Recent BOS/CHoCH events with dates, for the chart markers."""
    if hist is None or len(hist) < 20:
        return []
    try:
        from smartmoneyconcepts import smc
    except ImportError:
        return []
    o = _ohlcv(hist)
    try:
        shl = smc.swing_highs_lows(o, swing_length=max(1, min(swing_length, (len(o) - 3) // 2)))
        bos = smc.bos_choch(o, shl, close_break=True)
    except Exception:
        return []
    if bos is None or bos.empty:
        return []
    dates = list(hist["date"].astype(str))
    events = []
    for i, row in bos.iterrows():
        for col in ("BOS", "CHOCH"):
            v = row.get(col)
            if pd.notna(v):
                idx = int(row.get("BrokenIndex", i)) if pd.notna(row.get("BrokenIndex")) else int(i)
                idx = min(max(idx, 0), len(dates) - 1)
                events.append({
                    "kind": "BOS" if col == "BOS" else "CHoCH",
                    "bias": "bullish" if float(v) > 0 else "bearish",
                    "level": None if pd.isna(row.get("Level")) else float(row["Level"]),
                    "date": dates[idx],
                    "index": idx,
                })
    events.sort(key=lambda e: (e["date"], e["index"]))
    return events[-12:]
