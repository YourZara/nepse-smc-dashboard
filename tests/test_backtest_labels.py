"""Check the existing 80th-percentile metric against reader-facing labels."""
from __future__ import annotations

import ast
from pathlib import Path
import unittest

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]


class BacktestLabelTests(unittest.TestCase):
    def test_pooled_cutoff_and_legacy_keys(self):
        # Evaluate just the existing summary statements on fictional observations.
        # This avoids downloading or rescoring any market data.
        tree = ast.parse((ROOT / "pipeline/backtest.py").read_text())
        func = next(n for n in tree.body if isinstance(n, ast.FunctionDef)
                    and n.name == "compute_backtest")
        start = next(i for i, n in enumerate(func.body) if isinstance(n, ast.Assign)
                     and isinstance(n.targets[0], ast.Name) and n.targets[0].id == "q")
        end = next(i for i, n in enumerate(func.body) if isinstance(n, ast.Assign)
                   and isinstance(n.targets[0], ast.Name) and n.targets[0].id == "summary")
        program = ast.Module(body=func.body[start:end+1], type_ignores=[])
        # 8th score tied: the cutoff includes three out of ten observations.
        bt = pd.DataFrame({"combined": [1,2,3,4,5,6,7,8,8,10],
                           "flow": list(range(1,11)), "smc": list(range(10,0,-1)),
                           "fwd5": list(range(1,11))})
        pdt = pd.DataFrame({"rank_ic": [0.1]})
        env = {"bt": bt, "pdt": pdt, "ics": pdt["rank_ic"], "horizon": 5}
        exec(compile(program, "<backtest-summary>", "exec"), env)
        summary = env["summary"]
        self.assertEqual(summary["top_decile_fwd5_pct"], 9.0)
        self.assertEqual(summary["all_fwd5_pct"], 5.5)
        self.assertEqual(summary["flow_decile_fwd5_pct"], 9.5)
        self.assertEqual(summary["smc_decile_fwd5_pct"], 1.5)
        self.assertEqual(len(env["top"]), 3)

    def test_visible_labels_match_the_cutoff(self):
        html = (ROOT / "dashboard/index.html").read_text()
        body = html[html.index("async function renderBacktest"):html.index("/* ---------------------------------------------------------------- routing")]
        self.assertIn("Top 20% cutoff", body)
        self.assertIn("pooled observations", body)
        self.assertIn("ties included", body)
        self.assertNotIn("Top decile", body)
        self.assertNotIn("top decile", body)
        self.assertNotIn("Flow / SMC decile", body)

    def test_docs_explain_pooled_cutoff_and_compatibility(self):
        guide = (ROOT / "docs/howto.md").read_text()
        self.assertIn("80th percentile", guide)
        self.assertIn("pooled", guide)
        self.assertIn("ties", guide)
        self.assertIn("legacy", guide)
        self.assertNotIn("highest-scoring 10%", guide)
        self.assertNotIn("Top decile fwd 5d", guide)


if __name__ == "__main__":
    unittest.main()
