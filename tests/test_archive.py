from __future__ import annotations

import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from pipeline import archive


class _Resp:
    def __init__(self, payload, status=200):
        self._payload = payload
        self.status_code = status

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)


class ArchiveContractTests(unittest.TestCase):
    def test_archive_index_parses_expected_files_only(self):
        tree = [
            {"type": "blob", "path": "Floorsheet/.gitkeep", "sha": "x"},
            {"type": "blob", "path": "Floorsheet/2026-12-23.csv", "sha": "f1"},
            {"type": "blob", "path": "Summary/README.md", "sha": "x"},
            {"type": "blob", "path": "Summary/2026-12-23_brokers.csv", "sha": "s1"},
            {"type": "blob", "path": "Summary/2026-12-23_broker_totals.csv", "sha": "x"},
            {"type": "tree", "path": "Floorsheet", "sha": "x"},
        ]
        with patch.object(archive.requests, "get", return_value=_Resp({"tree": tree, "truncated": False})):
            idx = archive.archive_index()
        self.assertEqual(idx["floorsheet"], {"2026-12-23": "f1"})
        self.assertEqual(idx["summary"], {"2026-12-23": "s1"})

    def test_archive_layout_change_raises_clear_error(self):
        tree = [{"type": "blob", "path": "data/Floorsheet/2026-12-23.csv", "sha": "f1"}]
        with patch.object(archive.requests, "get", return_value=_Resp({"tree": tree, "truncated": False})):
            with self.assertRaises(archive.ArchiveContractError) as ctx:
                archive.archive_index()
        self.assertIn("archive layout changed", str(ctx.exception))

    def test_wait_returns_immediately_when_published(self):
        now = [datetime(2026, 12, 23, 18, 0, tzinfo=timezone.utc)]
        res = archive.wait_for_archive_day(
            "2026-12-23",
            max_minutes=15,
            index_fn=lambda: {"floorsheet": {"2026-12-23": "x"},
                              "summary": {"2026-12-23": "y"}},
            runs_fn=lambda limit=10: [],
            sleep_fn=lambda s: None,
            now_utc_fn=lambda: now[0],
        )
        self.assertTrue(res["ready"])
        self.assertEqual(res["attempts"], 1)

    def test_wait_does_not_accept_partial_session(self):
        now = [datetime(2026, 12, 23, 18, 0, tzinfo=timezone.utc)]
        res = archive.wait_for_archive_day(
            "2026-12-23",
            max_minutes=0,
            index_fn=lambda: {"floorsheet": {"2026-12-23": "x"},
                              "summary": {"2026-12-22": "y"}},
            runs_fn=lambda limit=10: [{"day_utc": "2026-12-23", "conclusion": "success"}],
            sleep_fn=lambda s: self.fail("zero-minute wait must not sleep"),
            now_utc_fn=lambda: now[0],
        )
        self.assertFalse(res["ready"])
        self.assertFalse(res["holiday"])
        self.assertEqual(res["reason"], "partial-archive-session")
        self.assertEqual(res["latest_floorsheet"], "2026-12-23")
        self.assertEqual(res["latest_summary"], "2026-12-22")

    def test_wait_stops_on_holiday_when_scraper_ran_ok(self):
        now = [datetime(2026, 12, 23, 18, 0, tzinfo=timezone.utc)]
        res = archive.wait_for_archive_day(
            "2026-12-23",
            max_minutes=15,
            index_fn=lambda: {"floorsheet": {"2026-12-22": "x"}, "summary": {}},
            runs_fn=lambda limit=10: [{"day_utc": "2026-12-23", "conclusion": "success"}],
            sleep_fn=lambda s: self.fail("must not sleep on a confirmed holiday"),
            now_utc_fn=lambda: now[0],
        )
        self.assertFalse(res["ready"])
        self.assertTrue(res["holiday"])


if __name__ == "__main__":
    unittest.main()
