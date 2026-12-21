#!/usr/bin/env python3
"""Tests for local-midnight refresh selection. No Google call."""

import importlib.util
import unittest
from datetime import datetime, timezone
from pathlib import Path

MODULE_PATH = Path(__file__).resolve().parent / "market_refresh_due.py"


def load_module():
    spec = importlib.util.spec_from_file_location("market_refresh_due", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


due = load_module()


class MarketRefreshDueTest(unittest.TestCase):
    def setUp(self):
        self.catalog = due.load_catalog()

    def keys(self, groups):
        found = []
        for group in groups:
            found.extend(group["keys"])
        return found

    def test_hong_kong_is_due_just_after_local_midnight(self):
        # 16:10 UTC is 00:10 in Hong Kong.
        now = datetime(2026, 12, 21, 16, 10, tzinfo=timezone.utc)
        groups = due.due_groups(now, self.catalog, {})
        keys = self.keys(groups)
        self.assertIn("hk.lkk.com", keys)
        self.assertIn("sg.lkk.com", keys)
        self.assertNotIn("usa.lkk.com", keys)
        self.assertNotIn("gawa:274757322", keys)
        hong_kong = next(group for group in groups if "hk.lkk.com" in group["keys"])
        self.assertEqual(hong_kong["end"], "2026-12-21")
        self.assertEqual(hong_kong["start"], "2026-01-01")
        self.assertIn("377253102", hong_kong["propertyIds"])

    def test_india_half_hour_midnight_is_due(self):
        # 18:40 UTC is 00:10 in India.
        now = datetime(2026, 12, 21, 18, 40, tzinfo=timezone.utc)
        keys = self.keys(due.due_groups(now, self.catalog, {}))
        self.assertIn("in.lkk.com", keys)
        self.assertNotIn("usa.lkk.com", keys)

    def test_already_refreshed_local_date_is_skipped(self):
        now = datetime(2026, 12, 21, 16, 10, tzinfo=timezone.utc)
        state = {"hk.lkk.com": "2026-12-22", "malaysia.lkk.com": "2026-12-22", "tw.lkk.com": "2026-12-22", "sg.lkk.com": "2026-12-22", "ph.lkk.com": "2026-12-22"}
        keys = self.keys(due.due_groups(now, self.catalog, state))
        self.assertNotIn("hk.lkk.com", keys)

    def test_pending_markets_wait_until_eight_hong_kong(self):
        before = datetime(2026, 12, 21, 23, 50, tzinfo=timezone.utc)  # 07:50 HKT
        after = datetime(2026, 12, 22, 0, 10, tzinfo=timezone.utc)  # 08:10 HKT
        self.assertNotIn("usa.lkk.com", self.keys(due.due_groups(before, self.catalog, {})))
        keys = self.keys(due.due_groups(after, self.catalog, {}))
        self.assertIn("usa.lkk.com", keys)
        self.assertIn("au.lkk.com", keys)
        self.assertIn("nz.lkk.com", keys)
        usa = next(group for group in due.due_groups(after, self.catalog, {}) if "usa.lkk.com" in group["keys"])
        self.assertEqual(usa["end"], "2026-12-21")

    def test_shared_australia_new_zealand_property_is_listed_once(self):
        now = datetime(2026, 12, 22, 0, 10, tzinfo=timezone.utc)
        groups = due.due_groups(now, self.catalog, {})
        ids = [property_id for group in groups for property_id in group["propertyIds"]]
        self.assertEqual(ids.count("370583564"), 1)


if __name__ == "__main__":
    unittest.main()
