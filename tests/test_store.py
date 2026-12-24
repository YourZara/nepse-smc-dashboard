from __future__ import annotations

import gzip
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from pipeline import store


class SummaryStorageTests(unittest.TestCase):
    def test_accepts_extra_archive_columns_and_drops_them(self):
        df = pd.DataFrame([{
            "business_date": "2026-12-23",
            "broker_id": 1,
            "broker_name": "Broker",
            "stock_symbol": "NABIL",
            "buy_qty": 10,
            "buy_amount": 5000.0,
            "buy_vwap": 500.0,
            "sell_qty": 4,
            "sell_amount": 2000.0,
            "sell_vwap": 500.0,
            "net_qty": 6,
            "net_cash": -3000.0,
            "gross_turnover": 7000.0,
            "contracts": 2,
        }])
        with tempfile.TemporaryDirectory() as td, \
                patch.object(store, "SUMMARY_DIR", Path(td)):
            p = store.write_summary("2026-12-23", df)
            self.assertTrue(p.exists())
            back = pd.read_csv(p)
            self.assertEqual(list(back.columns), store.SUMMARY_USECOLS)

    def test_missing_required_column_raises(self):
        df = pd.DataFrame([{"business_date": "2026-12-23", "broker_id": 1}])
        with tempfile.TemporaryDirectory() as td, \
                patch.object(store, "SUMMARY_DIR", Path(td)):
            with self.assertRaises(ValueError) as ctx:
                store.write_summary("2026-12-23", df)
            self.assertIn("missing expected column", str(ctx.exception))


class GzipRoundTripTests(unittest.TestCase):
    def _candles(self):
        return pd.DataFrame([{
            "date": "2026-12-23", "symbol": "NABIL", "open": 500.0,
            "high": 510.0, "low": 495.0, "close": 505.0, "volume": 1000,
            "turnover": 505000.0, "trades": 12, "vwap": 505.0,
            "close_exact": True,
        }])

    def test_candles_roundtrip_and_are_deterministic(self):
        with tempfile.TemporaryDirectory() as td, \
                patch.object(store, "CANDLES_DIR", Path(td)):
            p1 = store.write_candles("2026-12-23", self._candles())
            first = p1.read_bytes()
            p2 = store.write_candles("2026-12-23", self._candles())
            self.assertEqual(first, p2.read_bytes())
            with gzip.open(p2, "rt", encoding="utf-8") as fh:
                self.assertIn("NABIL", fh.read())
            back = store.read_candles("2026-12-23")
            self.assertEqual(float(back.iloc[0]["close"]), 505.0)
            self.assertTrue(bool(back.iloc[0]["close_exact"]))


if __name__ == "__main__":
    unittest.main()
