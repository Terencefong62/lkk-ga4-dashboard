#!/usr/bin/env python3
"""Tests for local-midnight refresh selection. No Google call."""

import importlib.util
import unittest
from datetime import datetime, timezone
from pathlib import Path

MODULE_PATH = Path(__file__).resolve().parent / "market_refresh_due.py"
ROOT = Path(__file__).resolve().parents[1]


def load_module():
    spec = importlib.util.spec_from_file_location("market_refresh_due", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


due = load_module()

ASSIGNED_ZONES = {
    "usa.lkk.com": "America/Los_Angeles",
    "ca.lkk.com": "America/Vancouver",
    "au.lkk.com": "Australia/Melbourne",
    "nz.lkk.com": "Pacific/Auckland",
    "id.lkk.com": "Asia/Jakarta",
    "gawa:359149333": "Europe/Madrid",
    "gawa:507647134": "Europe/Lisbon",
    "gawa:359359758": "Europe/Paris",
    "csa.lkk.com": "America/Los_Angeles",
    "eu.lkk.com": "Europe/London",
    "gawa:359143969": "Asia/Hong_Kong",
    "corporate.lkk.com": "Asia/Hong_Kong",
}


class MarketRefreshDueTest(unittest.TestCase):
    def setUp(self):
        self.catalog = due.load_catalog()

    def keys(self, groups):
        found = []
        for group in groups:
            found.extend(group["keys"])
        return found

    def test_every_market_has_an_assigned_timezone(self):
        missing = [
            entry.get("key")
            for entry in self.catalog
            if not str(entry.get("timeZone") or "").strip() or entry.get("refresh") == "awaiting-timezone"
        ]
        self.assertEqual(missing, [])
        by_key = {entry["key"]: entry["timeZone"] for entry in self.catalog}
        for key, zone in ASSIGNED_ZONES.items():
            self.assertEqual(by_key[key], zone)

    def test_dashboard_local_clock_uses_the_same_zones(self):
        html = (ROOT / "index.html").read_text(encoding="utf-8")
        self.assertIn('"ca.lkk.com":"America/Vancouver"', html)
        self.assertIn('"au.lkk.com":"Australia/Melbourne"', html)
        self.assertIn('"csa.lkk.com":"America/Los_Angeles"', html)
        self.assertIn('"eu.lkk.com":"Europe/London"', html)
        self.assertIn('"nz.lkk.com":"Pacific/Auckland"', html)
        self.assertIn('"usa.lkk.com":"America/Los_Angeles"', html)

    def test_hong_kong_is_due_just_after_local_midnight(self):
        # 16:10 UTC is 00:10 in Hong Kong.
        now = datetime(2026, 12, 21, 16, 10, tzinfo=timezone.utc)
        groups = due.due_groups(now, self.catalog, {})
        keys = self.keys(groups)
        self.assertIn("hk.lkk.com", keys)
        self.assertIn("sg.lkk.com", keys)
        self.assertIn("corporate.lkk.com", keys)
        self.assertIn("gawa:359143969", keys)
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

    def test_hong_kong_is_not_due_after_the_midnight_hour(self):
        # 17:10 UTC is 01:10 in Hong Kong.
        now = datetime(2026, 12, 21, 17, 10, tzinfo=timezone.utc)
        keys = self.keys(due.due_groups(now, self.catalog, {}))
        self.assertNotIn("hk.lkk.com", keys)
        self.assertNotIn("sg.lkk.com", keys)

    def test_assigned_markets_refresh_after_their_local_midnight(self):
        # 11:10 UTC is 00:10 on 22 December in Auckland, and still 21 December in Melbourne.
        auckland = datetime(2026, 12, 21, 11, 10, tzinfo=timezone.utc)
        auckland_keys = self.keys(due.due_groups(auckland, self.catalog, {}))
        self.assertIn("nz.lkk.com", auckland_keys)
        self.assertNotIn("au.lkk.com", auckland_keys)

        # 13:10 UTC is 00:10 in Melbourne.
        melbourne = datetime(2026, 12, 21, 13, 10, tzinfo=timezone.utc)
        melbourne_keys = self.keys(due.due_groups(melbourne, self.catalog, {"nz.lkk.com": "2026-12-22"}))
        self.assertIn("au.lkk.com", melbourne_keys)
        self.assertNotIn("nz.lkk.com", melbourne_keys)

        # 17:10 UTC is 00:10 in Jakarta.
        jakarta = self.keys(due.due_groups(datetime(2026, 12, 21, 17, 10, tzinfo=timezone.utc), self.catalog, {}))
        self.assertIn("id.lkk.com", jakarta)

        # 23:10 UTC is 00:10 on 22 December in Madrid and Paris, and 23:10 in London and Lisbon.
        madrid = self.keys(due.due_groups(datetime(2026, 12, 21, 23, 10, tzinfo=timezone.utc), self.catalog, {}))
        self.assertIn("gawa:359149333", madrid)
        self.assertIn("gawa:359359758", madrid)
        self.assertNotIn("eu.lkk.com", madrid)
        self.assertNotIn("gawa:507647134", madrid)

        # 00:10 UTC is 00:10 in London and Lisbon.
        london = self.keys(due.due_groups(datetime(2026, 12, 22, 0, 10, tzinfo=timezone.utc), self.catalog, {}))
        self.assertIn("eu.lkk.com", london)
        self.assertIn("gawa:507647134", london)

        # 07:10 UTC is 00:10 in Vancouver after British Columbia stays on UTC-7.
        vancouver = due.due_groups(datetime(2026, 12, 22, 7, 10, tzinfo=timezone.utc), self.catalog, {})
        vancouver_keys = self.keys(vancouver)
        self.assertIn("ca.lkk.com", vancouver_keys)
        self.assertNotIn("usa.lkk.com", vancouver_keys)

        # 08:10 UTC is 00:10 in Los Angeles.
        pacific = due.due_groups(datetime(2026, 12, 22, 8, 10, tzinfo=timezone.utc), self.catalog, {})
        pacific_keys = self.keys(pacific)
        self.assertIn("usa.lkk.com", pacific_keys)
        self.assertIn("csa.lkk.com", pacific_keys)
        self.assertNotIn("ca.lkk.com", pacific_keys)
        usa = next(group for group in pacific if "usa.lkk.com" in group["keys"])
        self.assertEqual(usa["end"], "2026-12-21")

    def test_shared_australia_new_zealand_property_is_listed_once(self):
        # 11:10 UTC is 00:10 in Auckland. Melbourne is still on the previous local day.
        auckland = due.due_groups(datetime(2026, 12, 21, 11, 10, tzinfo=timezone.utc), self.catalog, {})
        auckland_ids = [property_id for group in auckland for property_id in group["propertyIds"]]
        self.assertIn("nz.lkk.com", self.keys(auckland))
        self.assertNotIn("au.lkk.com", self.keys(auckland))
        self.assertEqual(auckland_ids.count("370583564"), 1)

        # 13:10 UTC is 00:10 in Melbourne and 02:10 in Auckland.
        melbourne = due.due_groups(datetime(2026, 12, 21, 13, 10, tzinfo=timezone.utc), self.catalog, {})
        melbourne_ids = [property_id for group in melbourne for property_id in group["propertyIds"]]
        self.assertIn("au.lkk.com", self.keys(melbourne))
        self.assertNotIn("nz.lkk.com", self.keys(melbourne))
        self.assertEqual(melbourne_ids.count("370583564"), 1)


if __name__ == "__main__":
    unittest.main()
