#!/usr/bin/env python3
"""Tests for local-midnight refresh selection. No Google call."""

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

    def current_stamps(self, now, skip=()):
        skipped = set(skip)
        state = {}
        for entry in self.catalog:
            key = entry["key"]
            if key in skipped:
                continue
            local = now.astimezone(ZoneInfo(entry["timeZone"]))
            state[key] = local.date().isoformat()
        return state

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
        groups = due.due_groups(now, self.catalog, self.current_stamps(now, skip={
            "hk.lkk.com",
            "sg.lkk.com",
            "corporate.lkk.com",
            "gawa:359143969",
        }))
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
        self.assertEqual(hong_kong["stamps"]["hk.lkk.com"], "2026-12-22")

    def test_india_half_hour_midnight_is_due(self):
        # 18:40 UTC is 00:10 in India.
        now = datetime(2026, 12, 21, 18, 40, tzinfo=timezone.utc)
        keys = self.keys(due.due_groups(now, self.catalog, self.current_stamps(now, skip={"in.lkk.com"})))
        self.assertEqual(keys, ["in.lkk.com"])

    def test_already_refreshed_local_date_is_skipped(self):
        now = datetime(2026, 12, 21, 16, 10, tzinfo=timezone.utc)
        state = {"hk.lkk.com": "2026-12-22", "malaysia.lkk.com": "2026-12-22", "tw.lkk.com": "2026-12-22", "sg.lkk.com": "2026-12-22", "ph.lkk.com": "2026-12-22"}
        keys = self.keys(due.due_groups(now, self.catalog, state))
        self.assertNotIn("hk.lkk.com", keys)

    def test_hong_kong_catches_up_after_a_missed_midnight_hour(self):
        # 20:23 UTC on 21 December is 04:23 in Hong Kong, after the midnight hour.
        now = datetime(2026, 12, 21, 20, 23, tzinfo=timezone.utc)
        groups = due.due_groups(now, self.catalog, self.current_stamps(now, skip={"hk.lkk.com", "sg.lkk.com"}))
        keys = self.keys(groups)
        self.assertIn("hk.lkk.com", keys)
        self.assertIn("sg.lkk.com", keys)
        hong_kong = next(group for group in groups if "hk.lkk.com" in group["keys"])
        self.assertEqual(hong_kong["stamps"]["hk.lkk.com"], "2026-12-22")
        self.assertEqual(hong_kong["end"], "2026-12-21")

    def test_hong_kong_is_not_pulled_twice_after_catch_up(self):
        # 02:16 UTC on 22 December is 10:16 in Hong Kong.
        now = datetime(2026, 12, 22, 2, 16, tzinfo=timezone.utc)
        state = self.current_stamps(now)
        keys = self.keys(due.due_groups(now, self.catalog, state))
        self.assertNotIn("hk.lkk.com", keys)
        self.assertNotIn("sg.lkk.com", keys)
        self.assertEqual(keys, [])

    def test_market_is_not_due_before_the_next_local_midnight(self):
        # 10:50 UTC is 23:50 on 21 December in Auckland.
        before = datetime(2026, 12, 21, 10, 50, tzinfo=timezone.utc)
        before_keys = self.keys(due.due_groups(before, self.catalog, self.current_stamps(before)))
        self.assertNotIn("nz.lkk.com", before_keys)

        # 11:10 UTC is 00:10 on 22 December in Auckland.
        after = datetime(2026, 12, 21, 11, 10, tzinfo=timezone.utc)
        after_state = self.current_stamps(after, skip={"nz.lkk.com"})
        after_state["nz.lkk.com"] = "2026-12-21"
        after_keys = self.keys(due.due_groups(after, self.catalog, after_state))
        self.assertIn("nz.lkk.com", after_keys)

    def test_australia_catches_up_when_github_skips_the_midnight_hour(self):
        # 02:16 UTC on 22 December is 13:16 in Melbourne, after the 00:00 hour.
        now = datetime(2026, 12, 22, 2, 16, tzinfo=timezone.utc)
        groups = due.due_groups(now, self.catalog, self.current_stamps(now, skip={"au.lkk.com"}))
        keys = self.keys(groups)
        self.assertEqual(keys, ["au.lkk.com"])
        australia = next(group for group in groups if "au.lkk.com" in group["keys"])
        self.assertEqual(australia["stamps"]["au.lkk.com"], "2026-12-22")
        self.assertEqual(australia["end"], "2026-12-21")

        later = due.due_groups(now, self.catalog, self.current_stamps(now))
        self.assertNotIn("au.lkk.com", self.keys(later))

    def test_assigned_markets_refresh_after_their_local_midnight(self):
        # 11:10 UTC is 00:10 on 22 December in Auckland, and still 21 December in Melbourne.
        auckland = datetime(2026, 12, 21, 11, 10, tzinfo=timezone.utc)
        auckland_keys = self.keys(due.due_groups(auckland, self.catalog, self.current_stamps(auckland, skip={"nz.lkk.com"})))
        self.assertIn("nz.lkk.com", auckland_keys)
        self.assertNotIn("au.lkk.com", auckland_keys)

        # 13:10 UTC is 00:10 in Melbourne.
        melbourne = datetime(2026, 12, 21, 13, 10, tzinfo=timezone.utc)
        melbourne_state = self.current_stamps(melbourne, skip={"au.lkk.com"})
        melbourne_state["nz.lkk.com"] = "2026-12-22"
        melbourne_keys = self.keys(due.due_groups(melbourne, self.catalog, melbourne_state))
        self.assertIn("au.lkk.com", melbourne_keys)
        self.assertNotIn("nz.lkk.com", melbourne_keys)

        # 17:10 UTC is 00:10 in Jakarta.
        jakarta_now = datetime(2026, 12, 21, 17, 10, tzinfo=timezone.utc)
        jakarta = self.keys(due.due_groups(jakarta_now, self.catalog, self.current_stamps(jakarta_now, skip={"id.lkk.com"})))
        self.assertIn("id.lkk.com", jakarta)

        # 23:10 UTC is 00:10 on 22 December in Madrid and Paris, and 23:10 in London and Lisbon.
        madrid_now = datetime(2026, 12, 21, 23, 10, tzinfo=timezone.utc)
        madrid = self.keys(due.due_groups(madrid_now, self.catalog, self.current_stamps(madrid_now, skip={"gawa:359149333", "gawa:359359758"})))
        self.assertIn("gawa:359149333", madrid)
        self.assertIn("gawa:359359758", madrid)
        self.assertNotIn("eu.lkk.com", madrid)
        self.assertNotIn("gawa:507647134", madrid)

        # 00:10 UTC is 00:10 in London and Lisbon.
        london_now = datetime(2026, 12, 22, 0, 10, tzinfo=timezone.utc)
        london = self.keys(due.due_groups(london_now, self.catalog, self.current_stamps(london_now, skip={"eu.lkk.com", "gawa:507647134"})))
        self.assertIn("eu.lkk.com", london)
        self.assertIn("gawa:507647134", london)

        # 07:10 UTC is 00:10 in Vancouver after British Columbia stays on UTC-7.
        vancouver_now = datetime(2026, 12, 22, 7, 10, tzinfo=timezone.utc)
        vancouver = due.due_groups(vancouver_now, self.catalog, self.current_stamps(vancouver_now, skip={"ca.lkk.com"}))
        vancouver_keys = self.keys(vancouver)
        self.assertIn("ca.lkk.com", vancouver_keys)
        self.assertNotIn("usa.lkk.com", vancouver_keys)

        # 08:10 UTC is 00:10 in Los Angeles.
        pacific_now = datetime(2026, 12, 22, 8, 10, tzinfo=timezone.utc)
        pacific = due.due_groups(pacific_now, self.catalog, self.current_stamps(pacific_now, skip={"usa.lkk.com", "csa.lkk.com"}))
        pacific_keys = self.keys(pacific)
        self.assertIn("usa.lkk.com", pacific_keys)
        self.assertIn("csa.lkk.com", pacific_keys)
        self.assertNotIn("ca.lkk.com", pacific_keys)
        usa = next(group for group in pacific if "usa.lkk.com" in group["keys"])
        self.assertEqual(usa["end"], "2026-12-21")

    def test_shared_australia_new_zealand_property_is_listed_once(self):
        # 11:10 UTC is 00:10 in Auckland. Melbourne is still on the previous local day.
        auckland_now = datetime(2026, 12, 21, 11, 10, tzinfo=timezone.utc)
        auckland = due.due_groups(auckland_now, self.catalog, self.current_stamps(auckland_now, skip={"nz.lkk.com"}))
        auckland_ids = [property_id for group in auckland for property_id in group["propertyIds"]]
        self.assertIn("nz.lkk.com", self.keys(auckland))
        self.assertNotIn("au.lkk.com", self.keys(auckland))
        self.assertEqual(auckland_ids.count("370583564"), 1)

        # 13:10 UTC is 00:10 in Melbourne and 02:10 in Auckland.
        melbourne_now = datetime(2026, 12, 21, 13, 10, tzinfo=timezone.utc)
        melbourne_state = self.current_stamps(melbourne_now, skip={"au.lkk.com"})
        melbourne_state["nz.lkk.com"] = "2026-12-22"
        melbourne = due.due_groups(melbourne_now, self.catalog, melbourne_state)
        melbourne_ids = [property_id for group in melbourne for property_id in group["propertyIds"]]
        self.assertIn("au.lkk.com", self.keys(melbourne))
        self.assertNotIn("nz.lkk.com", self.keys(melbourne))
        self.assertEqual(melbourne_ids.count("370583564"), 1)

        # If both midnight hours were missed, both markets catch up and the shared property is listed once.
        missed = due.due_groups(melbourne_now, self.catalog, self.current_stamps(melbourne_now, skip={"au.lkk.com", "nz.lkk.com"}))
        missed_ids = [property_id for group in missed for property_id in group["propertyIds"]]
        self.assertIn("au.lkk.com", self.keys(missed))
        self.assertIn("nz.lkk.com", self.keys(missed))
        self.assertEqual(missed_ids.count("370583564"), 1)

    def test_empty_state_selects_every_market_once_for_the_current_local_day(self):
        now = datetime(2026, 12, 23, 7, 30, tzinfo=timezone.utc)
        groups = due.due_groups(now, self.catalog, {})
        keys = self.keys(groups)
        catalog_keys = [entry["key"] for entry in self.catalog]
        self.assertEqual(sorted(keys), sorted(catalog_keys))
        stamps = {}
        for group in groups:
            stamps.update(group["stamps"])
        for entry in self.catalog:
            local = now.astimezone(ZoneInfo(entry["timeZone"]))
            self.assertEqual(stamps[entry["key"]], local.date().isoformat())


if __name__ == "__main__":
    unittest.main()
