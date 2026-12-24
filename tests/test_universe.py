from __future__ import annotations

import os
import unittest
from unittest.mock import patch

import pandas as pd

from pipeline.universe import classify_symbol, filter_universe, is_mutual_fund


class UniverseTests(unittest.TestCase):
    def test_mutual_funds(self):
        self.assertTrue(is_mutual_fund("NIBLGF"))
        self.assertFalse(is_mutual_fund("NMBMF"))  # microfinance, not a fund
        self.assertEqual(classify_symbol("NIBLGF"), "mutual_fund")

    def test_promoter_and_debenture_labels(self):
        self.assertEqual(classify_symbol("HBLPO"), "promoter")
        self.assertEqual(classify_symbol("CZBILP"), "promoter")
        self.assertEqual(classify_symbol("SBID2090"), "debenture")
        self.assertEqual(classify_symbol("GBILD84/85"), "debenture")

    def test_equity_exceptions(self):
        self.assertEqual(classify_symbol("NADEP"), "equity")
        self.assertEqual(classify_symbol("NABIL"), "equity")

    def test_filter_universe_and_debug_override(self):
        syms = pd.Series(["NIBLGF", "NABIL", "NMBMF", "SBID2090"])
        self.assertEqual(list(filter_universe(syms, include=False)),
                         ["NABIL", "NMBMF", "SBID2090"])
        with patch.dict(os.environ, {"SMC_INCLUDE_FUNDS": "1"}):
            self.assertEqual(list(filter_universe(syms)), list(syms))
        with patch.dict(os.environ, {"SMC_INCLUDE_FUNDS": "0"}):
            self.assertNotIn("NIBLGF", list(filter_universe(syms)))


if __name__ == "__main__":
    unittest.main()
