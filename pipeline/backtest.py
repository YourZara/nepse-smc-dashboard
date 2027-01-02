"""Honest check: does a high combined score predict forward returns?

Computes the score as of several past dates (using only data available up to
that date) and compares it with the following 5-session return. Reports a
rank IC (Spearman) and 80th-percentile cutoff vs pooled-average forward return.
Legacy JSON summary keys containing 'decile' retain their existing names;
the selection uses the 80th percentile, not the 90th percentile, including ties.

Deliberately uses the exact-OHLC subset where possible and states its limits:
a score designed on 20-day broker persistence is a heuristic until tested.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import store
from .common import SUMMARY_KEEP_DAYS, setup_vendor, now_utc
from .signals import turnover_regime
from .universe import MUTUAL_FUND_SYMBOLS

BACKTEST_HORIZON = 5
BACKTEST_STEP = 5
BACKTEST_MAX_DATES = 12


def _spearman(a: pd.Series, b: pd.Series) -> float | None:
    if len(a) < 10:
        return None
    r = a.rank().corr(b.rank())
    return None if pd.isna(r) else round(float(r), 3)


def compute_backtest(horizon: int = BACKTEST_HORIZON, step: int = BACKTEST_STEP,
                     max_dates: int = BACKTEST_MAX_DATES) -> dict:
    setup_vendor()
    from nepse_smc.broker_flow import broker_scrip_table, flow_summary
    from nepse_smc.config import (
        DEFAULT_EXACT_SWING_LENGTH,
        DEFAULT_FLOW_DAYS,
        DEFAULT_MIN_TURNOVER,
        DEFAULT_RANGE_PERCENT,
        DEFAULT_SWING_LENGTH,
    )
    from nepse_smc.indicators import compute_indicators
    from nepse_smc.screener import _smc_score

    days = store.candle_days()
    if len(days) < DEFAULT_FLOW_DAYS + horizon + 10:
        return {"error": "not enough local days for a backtest"}
    candles = store.load_all_candles(days)
    candles = candles.sort_values(["symbol", "date"])

    sm_days = store.summary_days()
    if len(sm_days) < DEFAULT_FLOW_DAYS + 5:
        return {"error": "not enough local summary days"}
    sm_all = store.load_summaries(sm_days)
    sm_all["business_date"] = sm_all["business_date"].astype(str)

    # Candidate scoring dates: those where trailing 20-day summary window exists
    # and there are `horizon` later candle days.
    cal = days
    last_scorable_idx = None
    for i, d in enumerate(cal):
        if i + horizon >= len(cal):
            break
        have = [x for x in sm_days if x <= d]
        if len(have) >= DEFAULT_FLOW_DAYS:
            last_scorable_idx = i
    if last_scorable_idx is None:
        return {"error": "summary window too short"}
    idxs = list(range(last_scorable_idx, -1, -step))[:max_dates]
    idxs = sorted(idxs)

    rows = []
    for i in idxs:
        d = cal[i]
        fwd_day = cal[i + horizon]
        have = [x for x in sm_days if x <= d][-DEFAULT_FLOW_DAYS:]
        b = sm_all[sm_all["business_date"].isin(have)]
        if b.empty:
            continue
        flow = flow_summary(b)
        flow = flow[flow["turnover"] >= DEFAULT_MIN_TURNOVER]
        flow = flow[~flow["stock_symbol"].astype(str).str.upper().isin(MUTUAL_FUND_SYMBOLS)]
        sub = candles[candles["date"] <= d]
        # forward return per symbol from d close to fwd_day close
        px = candles[candles["date"].isin([d, fwd_day])][["symbol", "date", "close"]]
        pivot = px.pivot_table(index="symbol", columns="date", values="close", aggfunc="last")
        if d not in pivot.columns or fwd_day not in pivot.columns:
            continue
        fwd = (pivot[fwd_day] / pivot[d] - 1.0) * 100.0

        for _, f in flow.iterrows():
            sym = str(f["stock_symbol"])
            h = sub[sub["symbol"] == sym].sort_values("date")
            if len(h) < 12 or sym not in fwd.index or pd.isna(fwd[sym]):
                continue
            proxy = compute_indicators(h, swing_length=DEFAULT_SWING_LENGTH,
                                       range_percent=DEFAULT_RANGE_PERCENT)
            if proxy.get("error"):
                continue
            eh = h[h["close_exact"]]
            exact = None
            if len(eh) >= 20:
                exact = compute_indicators(eh, swing_length=DEFAULT_EXACT_SWING_LENGTH,
                                           range_percent=DEFAULT_RANGE_PERCENT)
                if exact.get("error"):
                    exact = None
            flow_score = float(f["accumulation_score"])
            smc_score = _smc_score(proxy, exact)
            combined = 0.60 * flow_score + 0.40 * smc_score
            rows.append({"date": d, "symbol": sym, "flow": flow_score, "smc": smc_score,
                         "combined": combined, "fwd5": float(fwd[sym])})

    if len(rows) < 30:
        return {"error": "not enough observations", "n": len(rows)}

    bt = pd.DataFrame(rows)
    per_date = []
    for d, g in bt.groupby("date"):
        if len(g) < 20:
            continue
        ic = _spearman(g["combined"], g["fwd5"])
        ic_flow = _spearman(g["flow"], g["fwd5"])
        ic_smc = _spearman(g["smc"], g["fwd5"])
        q = g["combined"].quantile(0.8)
        top = g[g["combined"] >= q]
        per_date.append({
            "date": str(d), "n": int(len(g)), "rank_ic": ic,
            "rank_ic_flow": ic_flow, "rank_ic_smc": ic_smc,
            "top20_fwd5_pct": round(float(top["fwd5"].mean()), 2) if len(top) else None,
            "all_fwd5_pct": round(float(g["fwd5"].mean()), 2),
        })

    if not per_date:
        return {"error": "no usable dates"}

    pdt = pd.DataFrame(per_date)
    ics = pdt["rank_ic"].dropna()
    q = bt["combined"].quantile(0.8)
    top = bt[bt["combined"] >= q]
    summary = {
        "n_obs": int(len(bt)),
        "dates": int(len(pdt)),
        "horizon_days": horizon,
        "rank_ic": round(float(ics.mean()), 3) if len(ics) else None,
        "rank_ic_positive_dates": int((ics > 0).sum()),
        "rank_ic_dates": int(len(ics)),
        "top_decile_fwd5_pct": round(float(top["fwd5"].mean()), 2) if len(top) else None,
        "all_fwd5_pct": round(float(bt["fwd5"].mean()), 2),
        "flow_decile_fwd5_pct": round(float(bt[bt["flow"] >= bt["flow"].quantile(0.8)]["fwd5"].mean()), 2),
        "smc_decile_fwd5_pct": round(float(bt[bt["smc"] >= bt["smc"].quantile(0.8)]["fwd5"].mean()), 2),
    }
    # No look-ahead caveat: structure on proxy closes is approximate; the
    # exact subset is only 50 days and mostly at the end of the sample.
    return {
        "generated_utc": now_utc().strftime("%Y-%m-%dT%H:%M:%SZ"),
        "summary": summary,
        "per_date": per_date,
        "caveat": (
            "In-sample heuristic check only. Backfilled days have no true open/close "
            "(close=VWAP), scores use a rolling 20-day broker window, and overlapping "
            "5-day horizons make observations dependent. Not investment advice."
        ),
    }
