#!/usr/bin/env python3
"""Tests for marking only markets that actually refreshed."""

import importlib.util
import unittest
from pathlib import Path

MODULE_PATH = Path(__file__).resolve().parent / "run_due_refresh.py"


def load_module():
    spec = importlib.util.spec_from_file_location("run_due_refresh", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


due_refresh = load_module()


class RunDueRefreshTest(unittest.TestCase):
    def test_marks_only_markets_with_refreshed_series(self):
        group = {
            "keys": ["id.lkk.com", "vn.lkk.com"],
            "stamps": {"id.lkk.com": "2026-12-23", "vn.lkk.com": "2026-12-23"},
        }
        snapshot = {
            "series": {
                "vn.lkk.com": [{"date": "2026-12-22", "sessions": 4, "users": 3, "views": 5}],
            },
            "propertyErrors": [
                {
                    "propertyId": "365064368",
                    "error": "Property 365064368 is not accessible to the service account.",
                }
            ],
        }
        stamps, failed = due_refresh.successful_stamps(group, snapshot)
        self.assertEqual(stamps, {"vn.lkk.com": "2026-12-23"})
        self.assertEqual(failed, ["id.lkk.com"])
        self.assertNotIn("id.lkk.com", stamps)

    def test_does_not_treat_synthetic_property_keys_as_host_markets(self):
        group = {
            "keys": ["id.lkk.com", "au.lkk.com", "nz.lkk.com"],
            "stamps": {
                "id.lkk.com": "2026-12-23",
                "au.lkk.com": "2026-12-23",
                "nz.lkk.com": "2026-12-23",
            },
        }
        snapshot = {
            "series": {
                "gawa:365064368": [{"date": "2026-12-22", "sessions": 4}],
                "gawa:370583564": [{"date": "2026-12-22", "sessions": 8}],
            }
        }
        stamps, failed = due_refresh.successful_stamps(group, snapshot)
        self.assertEqual(stamps, {})
        self.assertEqual(failed, ["id.lkk.com", "au.lkk.com", "nz.lkk.com"])

    def test_attempted_stamps_include_failed_markets_for_the_hour(self):
        group = {
            "keys": ["id.lkk.com", "vn.lkk.com"],
            "stamps": {
                "id.lkk.com": "2026-12-23T08:00:00Z",
                "vn.lkk.com": "2026-12-23T08:00:00Z",
            },
        }
        self.assertEqual(
            due_refresh.attempted_stamps(group),
            {
                "id.lkk.com": "2026-12-23T08:00:00Z",
                "vn.lkk.com": "2026-12-23T08:00:00Z",
            },
        )


if __name__ == "__main__":
    unittest.main()
