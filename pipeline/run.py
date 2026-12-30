"""Run: storage -> scan -> dashboard JSON.

Everything the dashboard shows comes from the vendored ``nepse_smc`` package
(``scan``/``flow_summary``/``compute_indicators``) plus ``pipeline.signals``
for the extras. Nothing is recomputed in the browser.
"""
from __future__ import annotations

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
    SNAPSHOTS_DIR,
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
from .universe import MUTUAL_FUND_SYMBOLS, classify_symbol, include_funds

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


def _flags(row: dict) -> str:
    """Short machine-readable risk/context flags shown as chips in the UI."""
    out = []
    if (row.get("top5_turnover_share_pct") or 0) >= 70:
        out.append("concentrated")
    if row.get("top_accumulator") and (row.get("top_accumulator_buy_days") or 0) <= 1:
        out.append("single_day_accumulator")
    if (row.get("turnover_ratio") or 0) >= 2:
        out.append("turnover_spike")
    if (row.get("new_broker_count") or 0) > 0:
        out.append("new_brokers")
    if row.get("prev_day_high_broken") and (row.get("structure_bias") or 0) > 0:
        out.append("broke_prev_high")
    if row.get("prev_day_low_broken") and (row.get("structure_bias") or 0) < 0:
        out.append("broke_prev_low")
    if not row.get("close_exact"):
        out.append("proxy_close")
    return ",".join(out)


def market_history(candles: pd.DataFrame, days: int = 60) -> list[dict]:
    """Rolling market-wide breadth/turnover history from the candle store.

    This is deliberately aggregate: the archive's broker summaries are only
    kept for 60 days, so a per-symbol score history is accumulated going
    forward (see pipeline/data/snapshots) rather than fabricated backwards.
    """
    if candles.empty:
        return []
    c = candles.sort_values(["symbol", "date"]).copy()
    c["prev_close"] = c.groupby("symbol", sort=False)["close"].shift(1)
    c["ret"] = (c["close"] / c["prev_close"] - 1.0) * 100.0
    rows = []
    for d, g in c.groupby("date", sort=True):
        g = g.dropna(subset=["close"])
        if g.empty:
            continue
        turn = float(g["turnover"].fillna(0).sum())
        vol = float(g["volume"].fillna(0).sum())
        trades = float(g["trades"].fillna(0).sum()) if "trades" in g else 0.0
        ret = g["ret"].dropna()
        up = int((ret > 0).sum())
        down = int((ret < 0).sum())
        flat = int((ret == 0).sum())
        top5 = float(g["turnover"].nlargest(5).sum() / turn * 100.0) if turn > 0 else None
        rows.append({
            "date": str(d),
            "turnover": round(turn, 2),
            "turnover_bn": round(turn / 1e9, 3),
            "volume": int(vol),
            "trades": int(trades),
            "symbols": int(len(g)),
            "advancers": up,
            "decliners": down,
            "unchanged": flat,
            "median_ret_pct": round(float(ret.median()), 2) if len(ret) else None,
            "avg_ret_pct": round(float(ret.mean()), 2) if len(ret) else None,
            "top5_share_pct": round(top5, 2) if top5 is not None else None,
            "exact_pct": round(100.0 * float(g["close_exact"].mean()), 1),
        })
    recent = rows[-days:]
    for row in recent:
        profile = read_json(PROFILES_DIR / f"{row['date']}.json")
        if profile and profile.get("median_qty") is not None:
            row["trade_size"] = profile
    return recent


# --------------------------------------------------------------------------- build
def run_scan(end: str | None = None, write_feed: bool = True) -> dict:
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
    excluded_funds = []
    if not include_funds():
        flow["_sym"] = flow["stock_symbol"].astype(str).str.upper()
        excluded_funds = sorted(set(flow["_sym"]) & MUTUAL_FUND_SYMBOLS)
        flow = flow[~flow["_sym"].isin(MUTUAL_FUND_SYMBOLS)].drop(columns="_sym")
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
        row["instrument"] = classify_symbol(sym)
        row["combined_score"] = round(0.60 * row["flow_score"] + 0.40 * row["smc_score"], 2)
        row["tags"] = _tags(f.to_dict(), proxy, exact)
        for k, v in prev.items():
            row[k] = v
        for k, v in reg.items():
            row[k] = v
        row["new_broker_count"] = len(dm.get("new_brokers", []))
        row["top_cum_buyer"] = dm["top_cum_buyers"][0]["broker_name"] if dm["top_cum_buyers"] else None
        row["top_cum_buyer_qty"] = dm["top_cum_buyers"][0]["net_qty"] if dm["top_cum_buyers"] else None
        row["flags"] = _flags(row)

        wl.append(_json_row(row))

        # per-symbol detail for the side panel (small; fetch on demand)
        if write_feed:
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
        "mutual_funds_excluded": excluded_funds,
        "mutual_funds_excluded_count": len(excluded_funds),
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
    records = wl.to_dict(orient="records")
    # 1. append this scoring session's compact snapshot for score history
    snapshot = {
        "date": date_label,
        "generated_utc": meta["generated_utc"],
        "rows": [
            {
                "symbol": r.get("symbol"),
                "rank": r.get("rank"),
                "combined_score": r.get("combined_score"),
                "flow_score": r.get("flow_score"),
                "smc_score": r.get("smc_score"),
                "structure": r.get("structure"),
                "exact_structure": r.get("exact_structure"),
                "close": r.get("close"),
                "flags": r.get("flags"),
            }
            for r in records
        ],
    }
    write_json(SNAPSHOTS_DIR / f"{date_label}.json", snapshot)
    for p in sorted(SNAPSHOTS_DIR.glob("*.json"))[:-60]:
        p.unlink(missing_ok=True)
    if not write_feed:
        return {"meta": meta, "rows": records, "details": {}}

    # 2. full watchlist for the browser + a directly downloadable CSV
    write_json(DASH_DATA / "watchlist.json", {"meta": meta, "rows": records})
    wl.to_csv(DASH_DATA / "watchlist.csv", index=False)
    (DASH_DATA / "watchlist.json.gz").unlink(missing_ok=True)
    # 3. rolling market breadth/turnover history (60 trading days)
    write_json(DASH_DATA / "history.json", {"days": market_history(c, 60)})
    # 4. per-symbol detail files (fetched on demand)
    _write_symbol_files(details)
    # 5. score-history chart feed built from all accumulated snapshots
    write_scores_history()
    # 6. backtest (precomputed, not every run)
    bt = read_json(BACKTEST_FILE)
    if bt:
        meta["backtest"] = bt.get("summary", {})
        write_json(DASH_DATA / "backtest.json", bt)
    write_json(DASH_DATA / "meta.json", {**meta, "backtest_available": bool(bt)}, indent=1)

    return {"meta": meta, "rows": records, "details": details}


def write_scores_history() -> dict:
    """Summarize all accumulated snapshot files into dashboard/data/scores.json."""
    sessions = []
    for p in sorted(SNAPSHOTS_DIR.glob("*.json")):
        s = read_json(p) or {}
        rows = s.get("rows") or []
        if not rows:
            continue
        scores = [float(r.get("combined_score")) for r in rows
                  if r.get("combined_score") is not None]
        flows = [float(r.get("flow_score")) for r in rows if r.get("flow_score") is not None]
        smcs = [float(r.get("smc_score")) for r in rows if r.get("smc_score") is not None]
        top = min(rows, key=lambda r: r.get("rank") or 10**9)
        top10 = sorted(scores, reverse=True)[:10]
        scores_sorted = sorted(scores)
        if len(scores_sorted) % 2:
            median = scores_sorted[len(scores_sorted) // 2] if scores_sorted else None
        elif scores_sorted:
            median = (scores_sorted[len(scores_sorted) // 2 - 1] + scores_sorted[len(scores_sorted) // 2]) / 2
        else:
            median = None
        sessions.append({
            "date": s.get("date") or p.name[:10],
            "count": len(rows),
            "avg_score": round(sum(scores) / len(scores), 2) if scores else None,
            "median_score": round(median, 2) if scores else None,
            "top_score": round(max(scores), 2) if scores else None,
            "top_symbol": top.get("symbol"),
            "top10_avg": round(sum(top10) / len(top10), 2) if top10 else None,
            "avg_flow": round(sum(flows) / len(flows), 2) if flows else None,
            "avg_smc": round(sum(smcs) / len(smcs), 2) if smcs else None,
        })
    feed = {"sessions": sessions}
    if DASH_DATA.is_dir():
        write_json(DASH_DATA / "scores.json", feed)
    return feed


SNAPSHOT_BACKFILL_LOOKBACK = 5


def backfill_missing_snapshots(lookback: int = SNAPSHOT_BACKFILL_LOOKBACK) -> list[str]:
    """Re-score recent sessions that have candles/summaries but no snapshot yet.

    Only fills gaps after the first snapshot already exists (never fabricates
    snapshots before the feature started) and only scans the last few sessions.
    """
    days = store.candle_days()
    if not days:
        return []
    existing = sorted(p.name[:10] for p in SNAPSHOTS_DIR.glob("*.json"))
    if not existing:
        return []
    earliest = existing[0]
    candidates = [d for d in days if earliest <= d <= days[-1]][-lookback:]
    missing = [d for d in candidates
               if not (SNAPSHOTS_DIR / f"{d}.json").exists()
               and store.summary_path(d).exists()]
    filled = []
    for d in missing:
        try:
            run_scan(end=d, write_feed=False)
            filled.append(d)
            print(f"snapshot backfill: {d}")
        except Exception as exc:
            print(f"snapshot backfill skipped {d}: {exc}")
    if filled:
        write_scores_history()
    return filled


def holes_for(hist: pd.DataFrame) -> list[str]:
    """Days with close_exact False inside the exact-OHLC era (gaps)."""
    if hist.empty:
        return []
    exact = hist[hist["close_exact"]]
    if exact.empty:
        return []
    start = exact["date"].min()
    return [str(d) for d in hist.loc[(hist["date"] >= start) & (~hist["close_exact"]), "date"].tolist()]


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
