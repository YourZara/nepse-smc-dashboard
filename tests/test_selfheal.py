from __future__ import annotations

import unittest
from datetime import date

from pipeline.selfheal import candidate_missing_weekdays


class SelfHealTests(unittest.TestCase):
    def test_skips_weekends_holidays_and_already_published_days(self):
        today = date(2026, 12, 23)  # Wednesday
        # Mon 21 local, Tue 22 missing locally & archive (holiday with healthy run),
        # Wed 23 missing locally but archive published it -> ingest handles it.
        days = candidate_missing_weekdays(
            today,
            have_days={"2026-12-21"},
            published_days={"2026-12-23"},
            scraper_success_days={"2026-12-22", "2026-12-23"},
            lookback_days=5,
        )
        self.assertEqual(days, [])

    def test_flags_missing_day_when_scraper_did_not_succeed(self):
        today = date(2026, 12, 23)
        days = candidate_missing_weekdays(
            today,
            have_days={"2026-12-21"},
            published_days={"2026-12-21"},
            scraper_success_days=set(),
            lookback_days=5,
        )
        self.assertEqual(days, ["2026-12-22", "2026-12-23"])

    def test_only_local_missing_when_archive_has_no_info(self):
        today = date(2026, 12, 19)  # Saturday -> Fri 18 only weekday
        days = candidate_missing_weekdays(
            today, have_days=set(), published_days=None,
            scraper_success_days=None, lookback_days=2,
        )
        self.assertEqual(days, ["2026-12-18"])


if __name__ == "__main__":
    unittest.main()
