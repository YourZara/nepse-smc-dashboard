from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from pipeline import run, store


class FeedContractTests(unittest.TestCase):
    """End-to-end offline scan over a tiny synthetic feed."""

    def test_trade_sizes_only_for_matching_covered_sessions(self):
        days = ["2026-12-21", "2026-12-22", "2026-12-23"]
        candles = pd.DataFrame({
            "date": days, "symbol": "ABC", "close": 120, "volume": 20,
            "turnover": 2400, "close_exact": True,
        })
        with tempfile.TemporaryDirectory() as tmp, patch.object(run, "PROFILES_DIR", Path(tmp)):
            (Path(tmp) / f"{days[0]}.json").write_text('{"median_qty":null}')
            (Path(tmp) / f"{days[1]}.json").write_text(
                '{"median_qty":20.5,"odd_lot_share_pct":0,"block_share_pct":10}'
            )
            history = run.market_history(candles)
        self.assertNotIn("trade_size", history[0])
        self.assertEqual(history[1]["trade_size"]["odd_lot_share_pct"], 0)
        self.assertNotIn("trade_size", history[2])

    def test_scan_excludes_funds_and_labels_instruments(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            cdir, sdir = td / "candles", td / "summary"
            snaps, prof, dash = td / "snapshots", td / "profiles", td / "dash"
            cdir.mkdir()
            days = [f"2026-11-{d:02d}" for d in range(1, 26)]
            symbols = ["NABIL", "NIBLGF", "HBLPO"]  # equity, fund, promoter
            with patch.object(store, "CANDLES_DIR", cdir), \
                    patch.object(store, "SUMMARY_DIR", sdir), \
                    patch.object(run, "SUMMARY_DIR", sdir), \
                    patch.object(run, "SNAPSHOTS_DIR", snaps), \
                    patch.object(run, "PROFILES_DIR", prof), \
                    patch.object(run, "DASH_DATA", dash), \
                    patch.dict(os.environ, {"SMC_INCLUDE_FUNDS": "0"}):
                for i, day in enumerate(days):
                    px = 100.0 + i
                    store.write_candles(day, pd.DataFrame([{
                        "date": day, "symbol": sym, "open": px - 1,
                        "high": px + 1, "low": px - 2, "close": px,
                        "volume": 10_000, "turnover": 1_000_000.0,
                        "trades": 10, "vwap": px, "close_exact": True,
                    } for sym in symbols]))
                    rows = []
                    for sym in symbols:
                        for bid, name, qty in ((1, "Buyer", 1000), (2, "Seller", -1000)):
                            rows.append({
                                "business_date": day, "broker_id": bid,
                                "broker_name": name, "stock_symbol": sym,
                                "buy_qty": max(qty, 0), "buy_amount": 1_000_000.0 if qty > 0 else 0.0,
                                "sell_qty": max(-qty, 0), "sell_amount": 1_000_000.0 if qty < 0 else 0.0,
                                "net_qty": qty, "net_cash": -1_000_000.0 if qty > 0 else 1_000_000.0,
                                "gross_turnover": 1_000_000.0, "contracts": 1,
                            })
                    store.write_summary(day, pd.DataFrame(rows))

                result = run.run_scan(end=days[-1], write_feed=False)

            syms = [r["symbol"] for r in result["rows"]]
            self.assertNotIn("NIBLGF", syms)
            self.assertEqual(set(syms), {"NABIL", "HBLPO"})
            by_sym = {r["symbol"]: r for r in result["rows"]}
            self.assertEqual(by_sym["NABIL"]["instrument"], "equity")
            self.assertEqual(by_sym["HBLPO"]["instrument"], "promoter")
            self.assertIn("NIBLGF", result["meta"]["mutual_funds_excluded"])
            self.assertEqual(result["meta"]["symbols"], 2)
            self.assertTrue((snaps / f"{days[-1]}.json").exists())


if __name__ == "__main__":
    unittest.main()
