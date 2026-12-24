from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "vendor") not in sys.path:
    sys.path.insert(0, str(ROOT / "vendor"))

from pipeline.store import SUMMARY_USECOLS  # noqa: E402


class VendorContractTests(unittest.TestCase):
    def test_summary_columns_match_vendored_broker_flow(self):
        from nepse_smc import broker_flow

        self.assertEqual(SUMMARY_USECOLS, broker_flow.SUMMARY_USECOLS)

    def test_vendor_exposes_expected_screener_functions(self):
        from nepse_smc import (  # noqa: F401
            broker_flow,
            candles,
            config,
            indicators,
        )

        self.assertTrue(callable(broker_flow.flow_summary))
        self.assertTrue(callable(candles.candles_from_file))
        self.assertTrue(callable(indicators.compute_indicators))


if __name__ == "__main__":
    unittest.main()
