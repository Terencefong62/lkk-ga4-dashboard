#!/usr/bin/env python3
"""Tests for hourly refresh selection. No Google call."""

import importlib.util
import unittest
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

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

    def current_slots(self, now, skip=()):
        skipped = set(skip)
        slot = due.refresh_slot(now)
        return {entry["key"]: slot for entry in self.catalog if entry["key"] not in skipped}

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

    def test_refresh_slot_floors_to_the_hour(self):
        self.assertEqual(
            due.refresh_slot(datetime(2026, 12, 21, 16, 10, tzinfo=timezone.utc)),
            "2026-12-21T16:00:00Z",
        )
        self.assertEqual(
            due.refresh_slot(datetime(2026, 12, 21, 16, 30, tzinfo=timezone.utc)),
            "2026-12-21T16:00:00Z",
        )
        self.assertEqual(
            due.refresh_slot(datetime(2026, 12, 21, 16, 59, tzinfo=timezone.utc)),
            "2026-12-21T16:00:00Z",
        )
        self.assertEqual(
            due.refresh_slot(datetime(2026, 12, 21, 17, 0, tzinfo=timezone.utc)),
            "2026-12-21T17:00:00Z",
        )

    def test_hong_kong_window_uses_yesterday_in_local_time(self):
        # 16:10 UTC is 00:10 in Hong Kong.
        now = datetime(2026, 12, 21, 16, 10, tzinfo=timezone.utc)
        groups = due.due_groups(now, self.catalog, {})
        keys = self.keys(groups)
        self.assertIn("hk.lkk.com", keys)
        self.assertIn("sg.lkk.com", keys)
        self.assertIn("corporate.lkk.com", keys)
        self.assertIn("gawa:359143969", keys)
        hong_kong = next(group for group in groups if "hk.lkk.com" in group["keys"])
        self.assertEqual(hong_kong["end"], "2026-12-21")
        self.assertEqual(hong_kong["start"], "2026-01-01")
        self.assertIn("377253102", hong_kong["propertyIds"])
        self.assertEqual(hong_kong["stamps"]["hk.lkk.com"], "2026-12-21T16:00:00Z")

    def test_india_is_due_in_the_current_hour(self):
        # 18:40 UTC is 00:10 in India and belongs to the 18:00 UTC hour.
        now = datetime(2026, 12, 21, 18, 40, tzinfo=timezone.utc)
        groups = due.due_groups(now, self.catalog, self.current_slots(now, skip={"in.lkk.com"}))
        self.assertEqual(self.keys(groups), ["in.lkk.com"])
        india = next(group for group in groups if "in.lkk.com" in group["keys"])
        self.assertEqual(india["stamps"]["in.lkk.com"], "2026-12-21T18:00:00Z")
        self.assertEqual(india["end"], "2026-12-21")

    def test_already_attempted_hour_is_skipped(self):
        now = datetime(2026, 12, 21, 16, 10, tzinfo=timezone.utc)
        keys = self.keys(due.due_groups(now, self.catalog, self.current_slots(now)))
        self.assertEqual(keys, [])

    def test_later_hour_the_same_local_day_is_due_again(self):
        first = datetime(2026, 12, 21, 16, 10, tzinfo=timezone.utc)
        later = datetime(2026, 12, 21, 17, 5, tzinfo=timezone.utc)
        state = self.current_slots(first)
        groups = due.due_groups(later, self.catalog, state)
        keys = self.keys(groups)
        catalog_keys = [entry["key"] for entry in self.catalog]
        self.assertEqual(sorted(keys), sorted(catalog_keys))
        hong_kong = next(group for group in groups if "hk.lkk.com" in group["keys"])
        self.assertEqual(hong_kong["stamps"]["hk.lkk.com"], "2026-12-21T17:00:00Z")
        self.assertEqual(hong_kong["end"], "2026-12-21")

    def test_legacy_local_date_stamp_does_not_block_an_hourly_slot(self):
        now = datetime(2026, 12, 21, 16, 10, tzinfo=timezone.utc)
        state = {entry["key"]: "2026-12-22" for entry in self.catalog}
        keys = self.keys(due.due_groups(now, self.catalog, state))
        self.assertIn("hk.lkk.com", keys)
        self.assertEqual(sorted(keys), sorted(entry["key"] for entry in self.catalog))

    def test_thirty_minute_stamp_does_not_block_the_hour(self):
        now = datetime(2026, 12, 21, 16, 40, tzinfo=timezone.utc)
        state = {entry["key"]: "2026-12-21T16:30:00Z" for entry in self.catalog}
        keys = self.keys(due.due_groups(now, self.catalog, state))
        self.assertEqual(sorted(keys), sorted(entry["key"] for entry in self.catalog))

    def test_failed_market_retries_next_hour_not_on_a_second_start(self):
        first = datetime(2026, 12, 21, 16, 10, tzinfo=timezone.utc)
        second = datetime(2026, 12, 21, 16, 40, tzinfo=timezone.utc)
        next_hour = datetime(2026, 12, 21, 17, 5, tzinfo=timezone.utc)
        attempted = self.current_slots(first)
        self.assertEqual(self.keys(due.due_groups(second, self.catalog, attempted)), [])
        retry = self.keys(due.due_groups(next_hour, self.catalog, attempted))
        self.assertIn("id.lkk.com", retry)
        self.assertEqual(sorted(retry), sorted(entry["key"] for entry in self.catalog))

    def test_second_start_in_the_same_hour_does_not_pull_again(self):
        first = datetime(2026, 12, 22, 2, 5, tzinfo=timezone.utc)
        second = datetime(2026, 12, 22, 2, 41, tzinfo=timezone.utc)
        self.assertEqual(due.refresh_slot(first), due.refresh_slot(second))
        keys = self.keys(due.due_groups(second, self.catalog, self.current_slots(first)))
        self.assertEqual(keys, [])

    def test_local_date_still_sets_each_market_window(self):
        # 11:10 UTC is 00:10 on 22 December in Auckland, and still 21 December in Melbourne.
        auckland = datetime(2026, 12, 21, 11, 10, tzinfo=timezone.utc)
        groups = due.due_groups(auckland, self.catalog, {})
        nz = next(group for group in groups if "nz.lkk.com" in group["keys"])
        au = next(group for group in groups if "au.lkk.com" in group["keys"])
        self.assertEqual(nz["end"], "2026-12-21")
        self.assertEqual(au["end"], "2026-12-20")
        self.assertNotEqual(nz["end"], au["end"])

        # 08:10 UTC is 00:10 in Los Angeles.
        pacific_now = datetime(2026, 12, 22, 8, 10, tzinfo=timezone.utc)
        pacific = due.due_groups(pacific_now, self.catalog, {})
        usa = next(group for group in pacific if "usa.lkk.com" in group["keys"])
        self.assertEqual(usa["end"], "2026-12-21")
        self.assertIn("csa.lkk.com", usa["keys"])

    def test_shared_australia_new_zealand_property_is_listed_once_per_window(self):
        # 11:10 UTC: Auckland is already on 22 December, Melbourne is still on 21 December.
        now = datetime(2026, 12, 21, 11, 10, tzinfo=timezone.utc)
        groups = due.due_groups(now, self.catalog, {})
        nz = next(group for group in groups if "nz.lkk.com" in group["keys"])
        au = next(group for group in groups if "au.lkk.com" in group["keys"])
        self.assertEqual(nz["propertyIds"].count("370583564"), 1)
        self.assertEqual(au["propertyIds"].count("370583564"), 1)
        self.assertNotIn("au.lkk.com", nz["keys"])
        self.assertNotIn("nz.lkk.com", au["keys"])

        later_same_local_day = datetime(2026, 12, 21, 13, 10, tzinfo=timezone.utc)
        later = due.due_groups(later_same_local_day, self.catalog, self.current_slots(now))
        later_ids = [property_id for group in later for property_id in group["propertyIds"]]
        self.assertIn("au.lkk.com", self.keys(later))
        self.assertIn("nz.lkk.com", self.keys(later))
        self.assertEqual(later_ids.count("370583564"), 1)

    def test_empty_state_selects_every_market_for_the_current_hour(self):
        now = datetime(2026, 12, 23, 7, 30, tzinfo=timezone.utc)
        groups = due.due_groups(now, self.catalog, {})
        keys = self.keys(groups)
        catalog_keys = [entry["key"] for entry in self.catalog]
        self.assertEqual(sorted(keys), sorted(catalog_keys))
        stamps = {}
        for group in groups:
            stamps.update(group["stamps"])
        slot = due.refresh_slot(now)
        self.assertEqual(slot, "2026-12-23T07:00:00Z")
        for entry in self.catalog:
            self.assertEqual(stamps[entry["key"]], slot)
            local = now.astimezone(ZoneInfo(entry["timeZone"]))
            start, end = due.window_for(local.date())
            group = next(item for item in groups if entry["key"] in item["keys"])
            self.assertEqual(group["start"], start)
            self.assertEqual(group["end"], end)


if __name__ == "__main__":
    unittest.main()
