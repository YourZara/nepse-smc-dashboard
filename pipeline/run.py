"""Run: storage -> scan -> dashboard JSON.

Everything the dashboard shows comes from the vendored ``nepse_smc`` package
(``scan``/``flow_summary``/``compute_indicators``) plus ``pipeline.signals``
for the extras. Nothing is recomputed in the browser.
"""
from __future__ import annotations

import gzip
import io
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

from . import store
from .common import (
    BACKTEST_FILE,
    DASH_DATA,
    DASH_SYM,
    DISPLAY_BARS,
    NPT,
    SUMMARY_DIR,
    now_utc,
    read_json,
    setup_vendor,
    write_json,
)
from .ingest import PROFILES_DIR
from .signals import (
    broker_momentum,
    previous_levels,
    structure_events,
    turnover_regime,
)

# --------------------------------------------------------------------------- helpers


def _clean_num(v):
    if v is None:
        return None
    if isinstance(v, (float, np.floating)):
        if math.isnan(float(v)) or math.isinf(float(v)):
            return None
        return float(v)
    if isinstance(v, (int, np.integer)):
        return int(v)
    if isinstance(v, (bool, np.bool_)):
        return bool(v)
    return v


def _json_row(row: dict) -> dict:
    out = {}
    for k, v in row.items():
        if isinstance(v, (pd.Timestamp,)):
            out[k] = str(v)
        elif isinstance(v, (np.floating, float)):
            f = float(v)
            out[k] = None if (math.isnan(f) or math.isinf(f)) else round(f, 6)
        elif isinstance(v, (np.integer,)):
            out[k] = int(v)
        elif isinstance(v, (np.bool_,)):
            out[k] = bool(v)
        elif isinstance(v, float):
            out[k] = None if math.isnan(v) else v
        else:
            out[k] = v
    return out


def _strip_index(candles: pd.DataFrame, bars: int) -> list[dict]:
    """OHLCV rows for the chart. Also returns per-bar close_exact flag."""
    if candles.empty:
        return []
    tail = candles.sort_values("date").tail(bars)
    rows = []
    for r in tail.itertuples(index=False):
        rows.append({
            "d": str(r.date),
            "o": _clean_num(r.open),
            "h": _clean_num(r.high),
            "l": _clean_num(r.low),
            "c": _clean_num(r.close),
            "v": _clean_num(r.volume),
            "t": _clean_num(r.turnover),
            "x": bool(r.close_exact),
        })
    return rows


# --------------------------------------------------------------------------- build
def run_scan(backtest: bool = False) -> dict:
    setup_vendor()
    from nepse_smc.broker_flow import load_broker_window, flow_summary
    from nepse_smc.candles import load_candles
    from nepse_smc.config import (
        DEFAULT_EXACT_SWING_LENGTH,
        DEFAULT_FLOW_DAYS,
        DEFAULT_MIN_TURNOVER,
        DEFAULT_RANGE_PERCENT,
        DEFAULT_SWING_LENGTH,
    )
    from nepse_smc.indicators import compute_indicators
    from nepse_smc.screener import _tags, _smc_score

    # Build the in-memory tables from the per-day files, then reuse the exact
    # vendored functions. We do not call scan() so we can emit the extras.
    candle_days = store.candle_days()
    if not candle_days:
        raise RuntimeError("no candles - run ingest first")
    candles = store.load_all_candles(candle_days)

    end = None
    candle_dates = sorted(candles["date"].unique())

    # Summary window: the vendored loader expects dense CSVs on disk. We write
    # a temp directory view (uncompressed) so the package code runs unchanged.
    import tempfile

    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        for p in sorted(SUMMARY_DIR.glob("*.csv.gz")):
            day = p.name[:10]
            df = pd.read_csv(p, dtype={"stock_symbol": str})
            df.to_csv(td / f"{day}_brokers.csv", index=False)
        brokers, start, end, window_dates, excluded = load_broker_window(
            candle_dates, end=end, days=DEFAULT_FLOW_DAYS, summary_dir=td
        )

    if start is None or brokers.empty:
        raise RuntimeError("no broker-attributed summary days")

    flow = flow_summary(brokers)
    flow = flow[flow["turnover"] >= DEFAULT_MIN_TURNOVER].copy()
    c = candles[candles["date"] <= end].copy()

    # Pre-compute per-day broker momentum across winners only (needs summary days)
    sm_days = [d for d in store.summary_days() if d <= end]
    summaries = store.load_summaries(sm_days)

    wl = []
    details = {}
    for _, f in flow.iterrows():
        sym = str(f["stock_symbol"])
        hist = c[c["symbol"] == sym].sort_values("date").reset_index(drop=True)
        if len(hist) < 12:
            continue
        proxy = compute_indicators(hist, swing_length=DEFAULT_SWING_LENGTH,
                                   range_percent=DEFAULT_RANGE_PERCENT)
        if proxy.get("error"):
            continue
        exact_hist = hist[hist["close_exact"]]
        exact = None
        if len(exact_hist) >= 20:
            exact = compute_indicators(exact_hist, swing_length=DEFAULT_EXACT_SWING_LENGTH,
                                       range_percent=DEFAULT_RANGE_PERCENT)
            if exact.get("error"):
                exact = None

        # extra signals
        prev = previous_levels(hist)
        reg = turnover_regime(hist)
        dm = broker_momentum(summaries, sym)

        row = {
            **f.to_dict(),
            "symbol": sym,
            "close": proxy["last_close"],
            "close_exact": bool(hist["close_exact"].iloc[-1]),
            "window_days": int(f["days"]),
            "turnover": float(f["turnover"]),
            "volume": float(f["volume"]),
            "active_brokers": int(f["active_brokers"]),
            "flow_score": float(f["accumulation_score"]),
            "smc_score": _smc_score(proxy, exact),
            "structure": proxy.get("structure_label"),
            "structure_date": proxy.get("structure_date"),
            "structure_level": proxy.get("structure_level"),
            "structure_bias": int(proxy.get("structure_bias") or 0),
            "exact_structure": (exact or {}).get("structure_label"),
            "exact_structure_date": (exact or {}).get("structure_date"),
            "exact_bars": int(len(exact_hist)),
            "fvg_open_bull": int(proxy.get("fvg_open_bull") or 0),
            "fvg_open_bear": int(proxy.get("fvg_open_bear") or 0),
            "fvg_nearest_type": proxy.get("fvg_nearest_type"),
            "fvg_nearest_side": proxy.get("fvg_nearest_side"),
            "fvg_nearest_top": proxy.get("fvg_nearest_top"),
            "fvg_nearest_bottom": proxy.get("fvg_nearest_bottom"),
            "ob_open_bull": int(proxy.get("ob_open_bull") or 0),
            "ob_open_bear": int(proxy.get("ob_open_bear") or 0),
            "ob_nearest_type": proxy.get("ob_nearest_type"),
            "ob_nearest_side": proxy.get("ob_nearest_side"),
            "ob_nearest_top": proxy.get("ob_nearest_top"),
            "ob_nearest_bottom": proxy.get("ob_nearest_bottom"),
            "liq_above_level": proxy.get("liq_above_level"),
            "liq_below_level": proxy.get("liq_below_level"),
            "retracement_direction": proxy.get("retracement_direction"),
            "retracement_current_pct": proxy.get("retracement_current_pct"),
            "swing_high_level": proxy.get("last_swing_high_level"),
            "swing_low_level": proxy.get("last_swing_low_level"),
        }
        row["combined_score"] = round(0.60 * row["flow_score"] + 0.40 * row["smc_score"], 2)
        row["tags"] = _tags(f.to_dict(), proxy, exact)
        for k, v in prev.items():
            row[k] = v
        for k, v in reg.items():
            row[k] = v
        row["new_broker_count"] = len(dm.get("new_brokers", []))
        row["top_cum_buyer"] = dm["top_cum_buyers"][0]["broker_name"] if dm["top_cum_buyers"] else None
        row["top_cum_buyer_qty"] = dm["top_cum_buyers"][0]["net_qty"] if dm["top_cum_buyers"] else None

        wl.append(_json_row(row))

        # per-symbol detail for the side panel (small; fetch on demand)
        details[sym] = {
            "bar_count": int(len(hist)),
            "bars": _strip_index(hist, DISPLAY_BARS),
            "exact_bars": _strip_index(exact_hist, DISPLAY_BARS),
            "events": structure_events(hist, DEFAULT_SWING_LENGTH),
            "momentum": dm,
            "proxy": {k: _clean_num(v) for k, v in proxy.items() if k not in ("bars",)},
            "exact": {k: _clean_num(v) for k, v in (exact or {}).items()} if exact else None,
            "holes": holes_for(hist),
        }

    wl = pd.DataFrame(wl)
    if wl.empty:
        raise RuntimeError("screener returned no symbols")
    wl = wl.sort_values(["combined_score", "flow_score", "turnover"], ascending=[False, False, False]).reset_index(drop=True)
    wl.insert(0, "rank", range(1, len(wl) + 1))

    date_label = str(end)
    meta = {
        "generated_utc": now_utc().strftime("%Y-%m-%dT%H:%M:%SZ"),
        "generated_npt": now_utc().astimezone(NPT).strftime("%Y-%m-%d %H:%M"),
        "date": date_label,
        "flow_start": start,
        "flow_end": end,
        "flow_days": len(window_dates),
        "window_dates": list(window_dates),
        "excluded_days": list(excluded),
        "symbols": len(wl),
        "min_turnover": DEFAULT_MIN_TURNOVER,
        "swing_length": DEFAULT_SWING_LENGTH,
        "exact_swing_length": DEFAULT_EXACT_SWING_LENGTH,
        "range_percent": DEFAULT_RANGE_PERCENT,
        "flow_weight": 0.60,
        "smc_weight": 0.40,
        "local_days": len(candle_days),
        "exact_days": int(candles.loc[candles["close_exact"], "date"].nunique()),
        "first_day": str(candle_dates[0]),
        "last_candle_day": str(candle_dates[-1]),
    }

    # ---- write files -----------------------------------------------------
    # 1. full watchlist snapshot: compressed per-day (payload for the browser)
    _write_json_gz(DASH_DATA / "watchlist.json.gz", {"meta": meta, "rows": wl.to_dict(orient="records")})
    # 2. per-symbol detail files
    _write_symbol_files(details)
    # 3. backtest (precomputed weekly, not every run)
    bt = read_json(BACKTEST_FILE)
    if bt:
        meta["backtest"] = bt.get("summary", {})
        write_json(DASH_DATA / "backtest.json", bt)
    write_json(DASH_DATA / "meta.json", {**meta, "backtest_available": bool(bt)}, indent=1)

    return {"meta": meta, "rows": wl.to_dict(orient="records"), "details": details}


def holes_for(hist: pd.DataFrame) -> list[str]:
    """Days with close_exact False inside the exact-OHLC era (gaps)."""
    if hist.empty:
        return []
    exact = hist[hist["close_exact"]]
    if exact.empty:
        return []
    start = exact["date"].min()
    return [str(d) for d in hist.loc[(hist["date"] >= start) & (~hist["close_exact"]), "date"].tolist()]


def _write_json_gz(path: Path, obj) -> None:
    from .common import jsonable

    path.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps(jsonable(obj), ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", compresslevel=9, mtime=0) as gz:
        gz.write(data)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(buf.getvalue())
    tmp.replace(path)


def _write_symbol_files(details: dict) -> None:
    from .common import safe_symbol

    DASH_SYM.mkdir(parents=True, exist_ok=True)
    written = set()
    for sym, det in details.items():
        name = safe_symbol(sym) + ".json"
        write_json(DASH_SYM / name, det)
        written.add(name)
    for p in DASH_SYM.glob("*.json"):
        if p.name not in written:
            p.unlink(missing_ok=True)
