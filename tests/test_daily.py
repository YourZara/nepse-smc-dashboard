from __future__ import annotations

import unittest
from datetime import datetime, timezone

from pipeline.daily import backtest_needed, evaluate_staleness


class StalenessTests(unittest.TestCase):
    def test_local_behind_archive_is_stale(self):
        st = evaluate_staleness(today="2026-12-24", latest_local="2026-12-22",
                                archive_latest="2026-12-23", scraper_ok=True)
        self.assertTrue(st["stale"])
        self.assertEqual(st["reason"], "local-behind-archive")

    def test_long_holiday_with_healthy_archive_is_not_stale(self):
        st = evaluate_staleness(today="2026-12-18", latest_local="2026-12-14",
                                archive_latest="2026-12-14", scraper_ok=True,
                                last_success_day="2026-12-18")
        self.assertFalse(st["stale"])
        self.assertEqual(st["reason"], "awaiting-session-or-holiday")

    def test_failing_archive_scraper_is_stale(self):
        st = evaluate_staleness(today="2026-12-18", latest_local="2026-12-14",
                                archive_latest="2026-12-14", scraper_ok=False)
        self.assertTrue(st["stale"])
        self.assertEqual(st["reason"], "archive-scraper-outage")

    def test_unknown_health_falls_back_to_calendar(self):
        st = evaluate_staleness(today="2026-12-18", latest_local="2026-12-14",
                                archive_latest="2026-12-14", scraper_ok=None)
        self.assertTrue(st["stale"])
        self.assertEqual(st["reason"], "calendar-heuristic")

    def test_summary_lag_uses_earlier_session(self):
        st = evaluate_staleness(
            today="2026-12-24", latest_local="2026-12-23",
            archive_latest="2026-12-23", scraper_ok=True,
            local_summary_latest="2026-12-22",
            archive_summary_latest="2026-12-22",
        )
        self.assertFalse(st["stale"])
        self.assertEqual(st["reason"], "awaiting-session-or-holiday")
        self.assertEqual(st["latest_local_day"], "2026-12-22")
        self.assertEqual(st["weekdays_behind"], 2)

    def test_local_summary_behind_archive_is_stale(self):
        st = evaluate_staleness(
            today="2026-12-24", latest_local="2026-12-23",
            archive_latest="2026-12-23", scraper_ok=True,
            local_summary_latest="2026-12-22",
            archive_summary_latest="2026-12-23",
        )
        self.assertTrue(st["stale"])
        self.assertEqual(st["reason"], "local-summary-behind-archive")


class BacktestRefreshTests(unittest.TestCase):
    def _bt(self, gen):
        return {
            "generated_utc": gen,
            "summary": {"n_obs": 100},
            "per_date": [{"date": "2026-12-11"}],
        }

    def test_missing_backtest_needs_refresh(self):
        self.assertTrue(backtest_needed(None, days=[]))

    def test_old_generated_timestamp_needs_refresh(self):
        bt = self._bt("2026-12-01T00:00:00Z")
        now = datetime(2026, 12, 20, tzinfo=timezone.utc)
        self.assertTrue(backtest_needed(bt, days=["2026-12-11", "2026-12-14"],
                                        now=now, max_age_days=7))

    def test_lagging_scoring_date_needs_refresh(self):
        bt = self._bt("2026-12-22T00:00:00Z")
        days = [f"2026-12-{d:02d}" for d in range(1, 24)]
        now = datetime(2026, 12, 23, tzinfo=timezone.utc)
        self.assertTrue(backtest_needed(bt, days=days, now=now))

    def test_fresh_backtest_does_not_refresh(self):
        days = [f"2026-12-{d:02d}" for d in range(1, 24)]
        bt = {
            "generated_utc": "2026-12-22T00:00:00Z",
            "summary": {"n_obs": 100},
            "per_date": [{"date": days[-6]}],
        }
        now = datetime(2026, 12, 23, tzinfo=timezone.utc)
        self.assertFalse(backtest_needed(bt, days=days, now=now))


if __name__ == "__main__":
    unittest.main()
