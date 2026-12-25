#!/usr/bin/env python3
"""Tests for the GA4 refresh script that do not call Google or need a key."""

import asyncio
import datetime as dt
import importlib.util
import json
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = Path(__file__).resolve().parent / "refresh_ga4_snapshot.py"


def load_module():
    spec = importlib.util.spec_from_file_location("refresh_ga4_snapshot", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


refresh = load_module()


def row(dimensions, metrics):
    return {
        "dimension_values": [{"value": value} for value in dimensions],
        "metric_values": [{"value": str(value)} for value in metrics],
    }


class RefreshTests(unittest.TestCase):
    def test_official_mcp_name(self):
        self.assertEqual(refresh.OFFICIAL_MCP_SERVER, "analytics-mcp")
        source = MODULE_PATH.read_text(encoding="utf-8")
        self.assertIn("analytics-mcp", source)
        self.assertNotIn("private_key", source.split("parse_service_account", 1)[0])

    def test_credentials_come_only_from_env_json(self):
        with self.assertRaises(refresh.RefreshError) as empty:
            refresh.parse_service_account("")
        self.assertIn("GA4_SERVICE_ACCOUNT_JSON", str(empty.exception))
        with self.assertRaises(refresh.RefreshError) as path:
            refresh.parse_service_account("/tmp/secret.json")
        self.assertNotIn("/tmp/secret.json", str(path.exception))
        with self.assertRaises(refresh.RefreshError):
            refresh.parse_service_account("{not json")
        info = refresh.parse_service_account(
            json.dumps(
                {
                    "type": "service_account",
                    "client_email": "reader@example.iam.gserviceaccount.com",
                    "private_key": "-----BEGIN PRIVATE KEY-----\nnot-a-real-key\n",
                    "project_id": "example-project",
                }
            )
        )
        self.assertEqual(info["client_email"], "reader@example.iam.gserviceaccount.com")

    def test_credential_file_is_temporary_and_removed(self):
        info = {
            "type": "service_account",
            "client_email": "reader@example.iam.gserviceaccount.com",
            "private_key": "-----BEGIN PRIVATE KEY-----\nstored-only-in-temp\n",
            "project_id": "example-project",
        }
        os.environ.pop("GOOGLE_APPLICATION_CREDENTIALS", None)
        os.environ.pop("GOOGLE_CLOUD_PROJECT", None)
        with refresh.ServiceAccountCredentials(info) as creds:
            path = creds.path
            self.assertTrue(path.is_file())
            self.assertEqual(oct(path.stat().st_mode & 0o777), "0o600")
            self.assertEqual(os.environ["GOOGLE_APPLICATION_CREDENTIALS"], str(path))
            self.assertEqual(os.environ["GOOGLE_CLOUD_PROJECT"], "example-project")
            self.assertNotIn("stored-only-in-temp", str(ROOT))
            stored = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(stored["private_key"], info["private_key"])
            self.assertFalse(str(path).startswith(str(ROOT)))
        self.assertFalse(path.exists())
        self.assertNotIn("GOOGLE_APPLICATION_CREDENTIALS", os.environ)
        self.assertNotIn("GOOGLE_CLOUD_PROJECT", os.environ)

    def test_refuses_to_overwrite_live_snapshot_files(self):
        for name in [
            "data.js",
            "refresh.js",
            "chunks",
            "index.html",
            "delta-2026-09-03.js",
            ".",
        ]:
            with self.assertRaises(refresh.RefreshError):
                refresh.assert_safe_output(ROOT / name)
        allowed = refresh.assert_safe_output(ROOT / "snapshot-refresh")
        self.assertEqual(allowed, (ROOT / "snapshot-refresh").resolve())
        with tempfile.TemporaryDirectory() as tmp:
            outside = refresh.assert_safe_output(Path(tmp) / "ga4")
            self.assertEqual(outside, Path(tmp).resolve() / "ga4")

    def test_snapshot_shape_matches_dashboard_records(self):
        collected = {"series": {}, "sources": {}, "drivers": {}, "content": {}, "hosts": {}}
        metrics = [10, 8, 25, 12.5]
        catalog = refresh.load_catalog()
        refresh.accumulate(
            collected,
            "259299200",
            "daily",
            [row(["20260102", "shopuk.lkk.com"], metrics)],
            catalog,
        )
        refresh.accumulate(
            collected,
            "259299200",
            "source",
            [row(["20260102", "shopuk.lkk.com", "google / organic"], metrics)],
            catalog,
        )
        refresh.accumulate(
            collected,
            "259299200",
            "country",
            [row(["20260102", "shopuk.lkk.com", "China"], metrics)],
            catalog,
        )
        refresh.accumulate(
            collected,
            "259299200",
            "device",
            [row(["20260102", "shopuk.lkk.com", "desktop"], metrics)],
            catalog,
        )
        refresh.accumulate(
            collected,
            "100",
            "content",
            [row(["20260102", "HK.LKK.com", "/en/recipe/char-siu", "Char Siu"], metrics)],
            catalog,
        )
        snapshot = refresh.finalize_snapshot(
            collected,
            start="2026-01-01",
            end="2026-01-02",
            properties=[{"propertyId": "259299200", "displayName": "LKK - Shopify - GA4"}],
            catalog=catalog,
            refreshed_at="2026-11-05T12:00:00+08:00",
        )
        self.assertEqual(snapshot["mcpServer"], "analytics-mcp")
        self.assertEqual(snapshot["timezone"], "Asia/Hong_Kong")
        self.assertEqual(snapshot["refreshedAt"], "2026-11-05T04:00:00Z")
        self.assertEqual(snapshot["series"]["gawa:259299200"][0]["sessions"], 10)
        self.assertEqual(snapshot["series"]["gawa:259299200"][0]["views"], 25)
        self.assertEqual(snapshot["duration"]["gawa:259299200"], [["2026-01-02", 12.5]])
        source = snapshot["sources"]["gawa:259299200"]
        self.assertEqual(source["sources"], ["google / organic"])
        # day index 1, source index 0, sessions, users, views, duration total
        self.assertEqual(source["records"][0][:5], [1, 0, 10, 8, 25])
        self.assertAlmostEqual(source["records"][0][5], 125.0)
        country = snapshot["drivers"]["gawa:259299200"]["country"]
        self.assertEqual(country["labels"], ["China"])
        self.assertEqual(country["records"][0], [1, 0, 10, 8, 25])
        self.assertEqual(len(country["records"][0]), 5)
        content = snapshot["content"]["hk.lkk.com"]["recipe"]
        self.assertEqual(content["paths"], [["/en/recipe/char-siu", "Char Siu"]])
        self.assertEqual(content["records"][0][4], 25)
        labels = {domain["label"] for domain in snapshot["domains"]}
        self.assertIn("United Kingdom — Shopify", labels)
        self.assertIn("Hong Kong", labels)

    def test_default_window_is_this_year_through_yesterday(self):
        start, end = refresh.default_dates(dt.date(2026, 11, 5))
        self.assertEqual(start, "2026-01-01")
        self.assertEqual(end, "2026-11-04")
        self.assertEqual(refresh.resolve_dates("", ""), refresh.default_dates())
        with self.assertRaises(refresh.RefreshError):
            refresh.resolve_dates("2026-02-01", "2026-01-01")

    def test_long_report_window_splits_without_changing_a_single_day(self):
        left, right = refresh.split_window("2026-01-01", "2026-11-04")
        self.assertEqual(left, ("2026-01-01", "2026-06-03"))
        self.assertEqual(right, ("2026-06-04", "2026-11-04"))
        self.assertIsNone(refresh.split_window("2026-11-04", "2026-11-04"))

    def test_property_filter(self):
        summaries = [
            {
                "property_summaries": [
                    {"property": "properties/11", "display_name": "Hong Kong"},
                    {"property": "properties/22", "display_name": "Japan"},
                ]
            }
        ]
        chosen = refresh.properties_from_summaries(summaries, {"22"})
        self.assertEqual(chosen, [{"propertyId": "22", "displayName": "Japan"}])
        mixed = refresh.properties_from_summaries(summaries, {"22", "99"})
        self.assertEqual(mixed, [{"propertyId": "22", "displayName": "Japan"}])
        self.assertEqual(refresh.inaccessible_property_ids(summaries, {"22", "99"}), ["99"])
        with self.assertRaises(refresh.RefreshError):
            refresh.properties_from_summaries(summaries, {"99"})

    def test_workflow_publishes_live_snapshot_without_credentials(self):
        workflow = (ROOT / ".github" / "workflows" / "refresh-ga4-snapshot.yml").read_text(encoding="utf-8")
        self.assertIn("workflow_dispatch:", workflow)
        self.assertIn("schedule:", workflow)
        self.assertIn("0 * * * *", workflow)
        self.assertIn("every hour", workflow)
        self.assertIn("retry next hour", workflow)
        self.assertIn("yesterday in the market timezone", workflow)
        self.assertNotIn("0,30 * * * *", workflow)
        self.assertIn("continue-on-error: true", workflow)
        self.assertIn("market_refresh_due.py", workflow)
        self.assertIn("refresh-state.json", workflow)
        self.assertIn("contents: write", workflow)
        self.assertIn("group: ga4-snapshot-refresh", workflow)
        self.assertIn("cancel-in-progress: false", workflow)
        self.assertIn("GA4_SERVICE_ACCOUNT_JSON: ${{ secrets.GA4_SERVICE_ACCOUNT_JSON }}", workflow)
        self.assertIn("--publish-live", workflow)
        self.assertIn("git commit", workflow)
        self.assertIn("git push origin HEAD:main", workflow)
        self.assertNotIn("private_key", workflow)
        self.assertNotIn("BEGIN PRIVATE", workflow)
        self.assertIn("snapshot-refresh/ga4-snapshot.json", workflow)
        requirements = (ROOT / "scripts" / "requirements-ga4-refresh.txt").read_text(encoding="utf-8")
        self.assertIn("analytics-mcp==1.0.0", requirements)

    def test_merge_keeps_markets_the_pull_cannot_read(self):
        catalog = {
            "hk.lkk.com": {"key": "hk.lkk.com", "host": "hk.lkk.com", "label": "Hong Kong"},
            "usa.lkk.com": {"key": "usa.lkk.com", "host": "usa.lkk.com", "label": "United States"},
        }
        published = {
            "data": {
                "refreshedAt": "2026-09-04T10:03:00+08:00",
                "timezone": "Asia/Hong_Kong",
                "dataStart": "2026-01-01",
                "dataEnd": "2026-09-03",
                "domains": [
                    {"host": "hk.lkk.com", "label": "Hong Kong"},
                    {"host": "usa.lkk.com", "label": "United States"},
                ],
                "series": {
                    "hk.lkk.com": [{"date": "2026-01-01", "sessions": 1, "users": 1, "views": 1}],
                    "usa.lkk.com": [{"date": "2026-09-03", "sessions": 9, "users": 8, "views": 7}],
                },
                "content": {
                    "usa.lkk.com": {
                        "product": {"paths": [["/en/products/x", "X"]], "records": [[245, 0, 4]]}
                    }
                },
            },
            "duration": {"usa.lkk.com": [["2026-09-03", 12.5]], "hk.lkk.com": [["2026-01-01", 3]]},
            "sources": {
                "hk.lkk.com": {"sources": ["old / cpc"], "records": [[0, 0, 1, 1, 1, 0]]},
                "usa.lkk.com": {"sources": ["google / organic"], "records": [[245, 0, 9, 8, 7, 20]]},
            },
            "drivers": {
                "usa.lkk.com": {"country": {"labels": ["China"], "records": [[245, 0, 3]]}},
            },
            "botAdjustments": {
                "hk.lkk.com": {"2026-01-01": [1, 1, 0, 0]},
                "usa.lkk.com": {"2026-09-03": [2, 2, 1, 0]},
            },
        }
        snapshot = {
            "refreshedAt": "2026-11-05T15:26:31+08:00",
            "timezone": "Asia/Hong_Kong",
            "dataStart": "2026-01-01",
            "dataEnd": "2026-11-04",
            "requestedStart": "2026-01-01",
            "requestedEnd": "2026-11-04",
            "domains": [
                {"host": "hk.lkk.com", "label": "Hong Kong"},
                {"host": "spam.example", "label": "spam.example"},
            ],
            "series": {
                "hk.lkk.com": [
                    {"date": "2026-01-01", "sessions": 10, "users": 8, "views": 12},
                    {"date": "2026-11-04", "sessions": 4, "users": 3, "views": 5},
                ],
                "spam.example": [{"date": "2026-08-13", "sessions": 99, "users": 99, "views": 99}],
            },
            "duration": {"hk.lkk.com": [["2026-01-01", 8.5], ["2026-11-04", 9]]},
            "sources": {
                "hk.lkk.com": {"sources": ["google / organic"], "records": [[0, 0, 10, 8, 12, 85], [307, 0, 4, 3, 5, 36]]}
            },
            "drivers": {
                "hk.lkk.com": {"country": {"labels": ["Hong Kong"], "records": [[0, 0, 10, 8, 12]]}}
            },
            "content": {
                "hk.lkk.com": {
                    "product": {
                        "paths": [[f"/en/products/{i}", f"P{i}"] for i in range(40)],
                        "records": [[0, i, 1, 1, 40 - i] for i in range(40)],
                    }
                }
            },
        }
        merged = refresh.merge_live(published, snapshot, catalog)
        self.assertEqual(merged["data"]["refreshedAt"], "2026-11-05T07:26:31Z")
        self.assertEqual([refresh.domain_key(d) for d in merged["data"]["domains"]], ["hk.lkk.com", "usa.lkk.com"])
        self.assertEqual(merged["data"]["series"]["hk.lkk.com"][0]["sessions"], 10)
        self.assertEqual(merged["data"]["series"]["hk.lkk.com"][-1]["date"], "2026-11-04")
        self.assertEqual(merged["data"]["series"]["usa.lkk.com"][0]["sessions"], 9)
        self.assertNotIn("spam.example", merged["data"]["series"])
        self.assertEqual(merged["data"]["dataEnd"], "2026-11-04")
        self.assertIn("usa.lkk.com", merged["sources"])
        self.assertEqual(merged["sources"]["hk.lkk.com"]["sources"], ["google / organic"])
        self.assertNotIn("hk.lkk.com", merged["botAdjustments"])
        self.assertIn("usa.lkk.com", merged["botAdjustments"])
        self.assertLessEqual(len(merged["data"]["content"]["hk.lkk.com"]["product"]["paths"]), 20)
        self.assertEqual(merged["data"]["content"]["usa.lkk.com"]["product"]["records"], [[245, 0, 4]])
        with self.assertRaises(refresh.RefreshError):
            refresh.merge_live(published, {**snapshot, "series": {"spam.example": snapshot["series"]["spam.example"]}}, catalog)
        shared = {
            **snapshot,
            "domains": snapshot["domains"]
            + [
                {"host": "au.lkk.com", "label": "Australia"},
                {"host": "nz.lkk.com", "label": "New Zealand"},
            ],
            "series": {
                **snapshot["series"],
                "au.lkk.com": [{"date": "2026-11-04", "sessions": 7, "users": 6, "views": 8}],
                "nz.lkk.com": [{"date": "2026-11-04", "sessions": 3, "users": 2, "views": 4}],
            },
            "sources": {
                **snapshot["sources"],
                "au.lkk.com": {"sources": ["google / organic"], "records": [[307, 0, 7, 6, 8, 40]]},
                "nz.lkk.com": {"sources": ["google / organic"], "records": [[307, 0, 3, 2, 4, 20]]},
            },
        }
        published_shared = {
            **published,
            "data": {
                **published["data"],
                "domains": published["data"]["domains"]
                + [
                    {"host": "au.lkk.com", "label": "Australia"},
                    {"host": "nz.lkk.com", "label": "New Zealand"},
                ],
                "series": {
                    **published["data"]["series"],
                    "au.lkk.com": [{"date": "2026-09-03", "sessions": 1, "users": 1, "views": 1}],
                    "nz.lkk.com": [{"date": "2026-09-03", "sessions": 1, "users": 1, "views": 1}],
                },
            },
        }
        shared_catalog = {
            **catalog,
            "au.lkk.com": {"key": "au.lkk.com", "host": "au.lkk.com", "propertyId": "370583564"},
            "nz.lkk.com": {"key": "nz.lkk.com", "host": "nz.lkk.com", "propertyId": "370583564"},
        }
        only_nz = refresh.merge_live(published_shared, shared, shared_catalog, {"nz.lkk.com"})
        self.assertEqual(only_nz["refreshedKeys"], ["nz.lkk.com"])
        self.assertEqual(only_nz["data"]["series"]["nz.lkk.com"][-1]["sessions"], 3)
        self.assertEqual(only_nz["data"]["series"]["au.lkk.com"][-1]["sessions"], 1)

    def test_publish_refuses_credential_material_and_live_json_path(self):
        with self.assertRaises(refresh.RefreshError):
            refresh.assert_no_credentials({"private_key": "secret"})
        with self.assertRaises(refresh.RefreshError):
            refresh.assert_snapshot_usable({"series": {}})
        with tempfile.TemporaryDirectory() as tmp:
            outside = Path(tmp)
            with self.assertRaises(refresh.RefreshError):
                refresh._safe_repo_js(ROOT, "../ga4-mcp-secret.js")
            self.assertFalse((outside / "ga4-mcp-secret.js").exists())

    def test_live_writer_roundtrip_preserves_dashboard_shape(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / "chunks").mkdir()
            index = """<!doctype html><script src="./data.js?v=old"></script>
<script src="./duration.js?v=old"></script>
<script src="./extensions.js?v=old"></script>
<script src="./magnetic.js?v=old"></script>
<script src="./refresh.js?v=old"></script>
<script src="./sources.js?v=old"></script>
<script src="./drivers-complete.js?v=old"></script>
<script src="./drivers-country-extra.js?v=old"></script>
<script src="./delta-2026-09-03.js?v=old"></script>
"""
            (repo / "index.html").write_text(index, encoding="utf-8")
            published = {
                "data": {
                    "refreshedAt": "2026-09-04T10:03:00+08:00",
                    "timezone": "Asia/Hong_Kong",
                    "dataStart": "2026-01-01",
                    "dataEnd": "2026-09-03",
                    "domains": [
                        {"host": "hk.lkk.com", "label": "Hong Kong"},
                        {"key": "gawa:1", "host": "uk.lkk.com", "label": "United Kingdom"},
                    ],
                    "series": {
                        "hk.lkk.com": [{"date": "2026-01-01", "sessions": 1, "users": 1, "views": 2}],
                        "gawa:1": [{"date": "2026-09-03", "sessions": 5, "users": 4, "views": 6}],
                    },
                    "content": {},
                },
                "duration": {"gawa:1": [["2026-09-03", 10]]},
                "sources": {
                    "hk.lkk.com": {"sources": ["old"], "records": [[0, 0, 1, 1, 2, 0]]},
                    "gawa:1": {"sources": ["direct"], "records": [[245, 0, 5, 4, 6, 50]]},
                },
                "drivers": {"gawa:1": {"device": {"labels": ["desktop"], "records": [[245, 0, 5]]}}},
                "botAdjustments": {"gawa:1": {"2026-09-03": [1, 1, 0, 0]}},
            }
            snapshot = {
                "refreshedAt": "2026-11-05T15:26:31+08:00",
                "timezone": "Asia/Hong_Kong",
                "dataStart": "2026-01-01",
                "dataEnd": "2026-01-02",
                "requestedStart": "2026-01-01",
                "requestedEnd": "2026-11-04",
                "series": {
                    "hk.lkk.com": [
                        {"date": "2026-01-01", "sessions": 3, "users": 2, "views": 4},
                        {"date": "2026-11-04", "sessions": 8, "users": 7, "views": 9},
                    ]
                },
                "duration": {"hk.lkk.com": [["2026-11-04", 11.5]]},
                "sources": {"hk.lkk.com": {"sources": ["google / organic"], "records": [[307, 0, 8, 7, 9, 92]]}},
                "drivers": {"hk.lkk.com": {"country": {"labels": ["China"], "records": [[307, 0, 8, 7, 9]]}}},
                "content": {"hk.lkk.com": {"recipe": {"paths": [["/en/recipe/x", "X"]], "records": [[307, 0, 1, 1, 2]]}}},
                "domains": [{"host": "hk.lkk.com", "label": "Hong Kong"}],
            }
            catalog = {"hk.lkk.com": {"label": "Hong Kong"}, "gawa:1": {"label": "United Kingdom"}}
            bundle = refresh.merge_live(published, snapshot, catalog)
            # Seed the temp repo with the previous published files, then publish over them.
            refresh.write_live_snapshot(repo, published | {"refreshedKeys": []}, snapshot)
            # write_live of the previous bundle used snapshot's cache token; rewrite via publish path.
            refresh.write_live_snapshot(repo, bundle, snapshot)
            refresh.verify_published(repo, bundle)
            text = (repo / "index.html").read_text(encoding="utf-8")
            self.assertIn("./data.js?v=202611051526-ga4", text)
            self.assertIn("./delta-2026-09-03.js", text)
            self.assertNotIn("private_key", (repo / "data.js").read_text(encoding="utf-8"))
            loaded = refresh.load_published_snapshot(repo)
            self.assertEqual(loaded["data"]["series"]["gawa:1"][0]["sessions"], 5)
            self.assertEqual(loaded["data"]["series"]["hk.lkk.com"][-1]["sessions"], 8)
            self.assertEqual(loaded["data"]["refreshedAt"], "2026-11-05T07:26:31Z")

    def test_publish_keeps_ask_scripts_and_commit_stages_rewrites(self):
        workflow = (ROOT / ".github/workflows/refresh-ga4-snapshot.yml").read_text(encoding="utf-8")
        add_block = re.search(r"git add -- \\\n((?:[ \t]+\S+ \\\n)+[ \t]+\S+\n)", workflow)
        self.assertIsNotNone(add_block)
        staged = []
        for line in add_block.group(1).splitlines():
            token = line.strip().rstrip("\\").strip()
            if token:
                staged.append(token)
        self.assertIn("ask-config.js", staged)
        self.assertIn("ask.js", staged)
        self.assertIn("index.html", staged)

        ask_config = 'window.LKK_ASK_ENDPOINT = "/ask";\n'
        ask_js = "(function(){ window.LKKAskHost = true; })();\n"
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / "chunks").mkdir()
            (repo / "index.html").write_text(
                """<!doctype html><script src="./data.js?v=old"></script>
<script src="./duration.js?v=old"></script>
<script src="./extensions.js?v=old"></script>
<script src="./magnetic.js?v=old"></script>
<script src="./refresh.js?v=old"></script>
<script src="./sources.js?v=old"></script>
<script src="./drivers-complete.js?v=old"></script>
<script src="./drivers-country-extra.js?v=old"></script>
<script src="./delta-2026-09-03.js?v=old"></script>
<script src="./product-origin.js?v=old"></script>
<script src="./ask-config.js?v=ask"></script>
<script src="./ask.js?v=ask"></script>
""",
                encoding="utf-8",
            )
            (repo / "ask-config.js").write_text(ask_config, encoding="utf-8")
            (repo / "ask.js").write_text(ask_js, encoding="utf-8")
            (repo / "refresh-state.json").write_text("{}\n", encoding="utf-8")
            for name in (
                "data.js",
                "duration.js",
                "extensions.js",
                "magnetic.js",
                "refresh.js",
                "sources.js",
                "drivers-complete.js",
                "drivers-country-extra.js",
                "delta-2026-09-03.js",
                "product-origin.js",
            ):
                (repo / name).write_text(f"/* seed {name} */\n", encoding="utf-8")
            bundle = {
                "data": {
                    "refreshedAt": "2026-12-24T10:12:00Z",
                    "timezone": "Asia/Hong_Kong",
                    "dataStart": "2026-01-01",
                    "dataEnd": "2026-12-23",
                    "domains": [{"host": "hk.lkk.com", "label": "Hong Kong"}],
                    "series": {"hk.lkk.com": [{"date": "2026-12-23", "sessions": 1, "users": 1, "views": 1}]},
                    "content": {},
                },
                "duration": {"hk.lkk.com": [["2026-12-23", 1]]},
                "sources": {},
                "drivers": {},
                "botAdjustments": {},
                "refreshedKeys": ["hk.lkk.com"],
            }
            snapshot = {"refreshedAt": "2026-12-24T10:12:00Z"}
            subprocess.check_call(["git", "init", "-b", "main"], cwd=repo, stdout=subprocess.DEVNULL)
            subprocess.check_call(["git", "add", "."], cwd=repo)
            subprocess.check_call(
                ["git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-m", "init"],
                cwd=repo,
                stdout=subprocess.DEVNULL,
            )
            written = refresh.write_live_snapshot(repo, bundle, snapshot)
            self.assertNotIn("ask-config.js", written)
            self.assertNotIn("ask.js", written)
            self.assertEqual((repo / "ask-config.js").read_text(encoding="utf-8"), ask_config)
            self.assertEqual((repo / "ask.js").read_text(encoding="utf-8"), ask_js)
            self.assertIn("patch file", (repo / "magnetic.js").read_text(encoding="utf-8"))
            subprocess.check_call(["git", "add", "--", *staged], cwd=repo)
            leftover = subprocess.check_output(["git", "diff", "--name-only"], cwd=repo, text=True)
            self.assertEqual(leftover, "")
            subprocess.check_call(
                ["git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-m", "Refresh GA4 live snapshot"],
                cwd=repo,
                stdout=subprocess.DEVNULL,
            )
            dirty = subprocess.check_output(["git", "status", "--porcelain"], cwd=repo, text=True)
            self.assertEqual(dirty, "")

    def test_large_product_origin_is_published_in_chunks(self):
        source = (
            "window.GA4_PRODUCT_ORIGIN="
            + json.dumps({"hk.lkk.com": {"/en/products/soy": [[0, 1, 0, 2]] * 30000}})
            + ";\n"
            "window.GA4_RECIPE_ORIGIN={};\n"
        )
        self.assertGreater(len(source), refresh.DIRECT_JS_LIMIT)
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / "chunks").mkdir()
            refresh.write_product_origin_script(repo, source)
            loader = (repo / "product-origin.js").read_text(encoding="utf-8")
            self.assertIn("__LKK_PRODUCT_ORIGIN_SRC", loader)
            self.assertIn("chunks/product-origin-0.js", loader)
            self.assertNotIn("GA4_PRODUCT_ORIGIN", loader)
            parts = []
            chunk_paths = [
                path
                for path in (repo / "chunks").glob("product-origin-*.js")
                if path.name != "product-origin-final.js"
            ]
            chunk_paths.sort(key=lambda path: int(path.stem.rsplit("-", 1)[1]))
            prefix = "window.__LKK_PRODUCT_ORIGIN_SRC+="
            for path in chunk_paths:
                text = path.read_text(encoding="utf-8")
                self.assertTrue(text.startswith(prefix))
                parts.append(json.loads(text[len(prefix) :].strip()[:-1]))
            self.assertEqual("".join(parts), source)
            largest = max(path.stat().st_size for path in (repo / "chunks").glob("product-origin-*.js"))
            self.assertLess(largest, 500_000)
            published = (repo / "product-origin.js").stat().st_size + sum(
                path.stat().st_size for path in (repo / "chunks").glob("product-origin-*.js")
            )
            self.assertLess(published, len(source.encode("utf-8")) + 80_000)

        writer = (ROOT / "scripts/fetch_product_origin.py").read_text(encoding="utf-8")
        self.assertIn("write_product_origin_script", writer)
        current = (ROOT / "product-origin.js").read_text(encoding="utf-8")
        self.assertIn("chunks/product-origin-0.js", current)
        self.assertLess((ROOT / "product-origin.js").stat().st_size, refresh.DIRECT_JS_LIMIT)

    def test_successful_snapshot_push_dispatches_pages_deploy(self):
        workflow = (ROOT / ".github/workflows/refresh-ga4-snapshot.yml").read_text(encoding="utf-8")
        self.assertIn('cron: "0 * * * *"', workflow)
        self.assertIn("gh workflow run pages.yml --ref main", workflow)
        self.assertIn("steps.commit.outputs.pushed == 'true'", workflow)
        self.assertIn('echo "pushed=true" >> "$GITHUB_OUTPUT"', workflow)
        pages = (ROOT / ".github/workflows/pages.yml").read_text(encoding="utf-8")
        self.assertIn("workflow_dispatch:", pages)

    def test_refresh_instant_is_utc_and_dashboard_reads_it(self):
        self.assertEqual(refresh.as_utc_iso("2026-11-05T15:26:31+08:00"), "2026-11-05T07:26:31Z")
        self.assertEqual(refresh.as_utc_iso("2026-11-05T08:00:00Z"), "2026-11-05T08:00:00Z")
        self.assertEqual(refresh.as_utc_iso("2026-11-05T08:00:00+00:00"), "2026-11-05T08:00:00Z")
        self.assertEqual(refresh.as_utc_iso(""), "")
        html = (ROOT / "index.html").read_text(encoding="utf-8")
        title_at = html.find('id="chart-title"')
        refresh_at = html.find('id="refreshed-at"')
        stamp_at = html.find('id="stamp"')
        self.assertGreater(title_at, 0)
        self.assertGreater(refresh_at, 0)
        self.assertLess(refresh_at, title_at)
        self.assertLess(refresh_at, stamp_at)
        self.assertIn("D.refreshedAt", html)
        self.assertIn("refreshedAtUtc", html)
        self.assertIn("zonedMidnightInstant", html)
        self.assertIn("refreshMidnightInstant", html)
        self.assertIn("D.dataEnd", html)
        self.assertIn("refreshClock(midnight,zone)", html)
        self.assertIn('refreshClock(midnight,HKT_ZONE)', html)
        self.assertIn("Refreshed at:", html)
        self.assertIn(" local time", html)
        self.assertIn(" (HKT)", html)
        self.assertNotIn(" local · ", html)
        self.assertNotIn("5 Nov 2026, 3:26 PM", html)
        self.assertNotIn("Date.now(", html)

    def test_catalog_keeps_explicit_keys_only(self):
        catalog = refresh.load_catalog()
        raw = json.loads((ROOT / "scripts" / "ga4_domain_catalog.json").read_text(encoding="utf-8"))
        explicit = {entry["key"] for entry in raw}
        self.assertEqual(set(catalog), explicit)
        self.assertNotIn("gawa:365064368", catalog)
        self.assertNotIn("gawa:368579958", catalog)
        self.assertNotIn("gawa:370583564", catalog)
        self.assertNotIn("gawa:377253102", catalog)
        self.assertIn("gawa:259299200", catalog)
        self.assertEqual(catalog["gawa:259299200"]["key"], "gawa:259299200")

    def test_host_keyed_markets_emit_hostname_series(self):
        catalog = refresh.load_catalog()
        self.assertEqual(refresh.series_key("id.lkk.com", "365064368", catalog), "id.lkk.com")
        self.assertEqual(refresh.series_key("ID.LKK.com", "365064368", catalog), "id.lkk.com")
        self.assertEqual(refresh.series_key("vn.lkk.com", "368579958", catalog), "vn.lkk.com")
        self.assertEqual(refresh.series_key("au.lkk.com", "370583564", catalog), "au.lkk.com")
        self.assertEqual(refresh.series_key("nz.lkk.com", "370583564", catalog), "nz.lkk.com")
        collected = {"series": {}, "sources": {}, "drivers": {}, "content": {}, "hosts": {}}
        metrics = [10, 8, 25, 12.5]
        refresh.accumulate(collected, "365064368", "daily", [row(["20260102", "id.lkk.com"], metrics)], catalog)
        refresh.accumulate(collected, "368579958", "daily", [row(["20260102", "vn.lkk.com"], metrics)], catalog)
        refresh.accumulate(collected, "370583564", "daily", [row(["20260102", "au.lkk.com"], metrics)], catalog)
        refresh.accumulate(
            collected,
            "370583564",
            "daily",
            [row(["20260102", "nz.lkk.com"], [4, 3, 6, 9.0])],
            catalog,
        )
        snapshot = refresh.finalize_snapshot(
            collected,
            start="2026-01-01",
            end="2026-01-02",
            properties=[
                {"propertyId": "365064368", "displayName": "Indonesia"},
                {"propertyId": "368579958", "displayName": "Vietnam"},
                {"propertyId": "370583564", "displayName": "Australia and New Zealand"},
            ],
            catalog=catalog,
            refreshed_at="2026-11-05T12:00:00+08:00",
        )
        self.assertEqual(sorted(snapshot["series"]), ["au.lkk.com", "id.lkk.com", "nz.lkk.com", "vn.lkk.com"])
        self.assertEqual(snapshot["series"]["id.lkk.com"][0]["sessions"], 10)
        self.assertEqual(snapshot["series"]["vn.lkk.com"][0]["sessions"], 10)
        self.assertEqual(snapshot["series"]["au.lkk.com"][0]["sessions"], 10)
        self.assertEqual(snapshot["series"]["nz.lkk.com"][0]["sessions"], 4)
        self.assertNotIn("gawa:365064368", snapshot["series"])
        self.assertNotIn("gawa:368579958", snapshot["series"])
        self.assertNotIn("gawa:370583564", snapshot["series"])
        keys = {refresh.domain_key(domain) for domain in snapshot["domains"]}
        self.assertEqual(keys, {"au.lkk.com", "id.lkk.com", "nz.lkk.com", "vn.lkk.com"})

    def test_property_keyed_markets_remain_property_based(self):
        catalog = refresh.load_catalog()
        self.assertEqual(refresh.series_key("shopuk.lkk.com", "259299200", catalog), "gawa:259299200")
        self.assertEqual(refresh.series_key("uk.lkk.com", "274757322", catalog), "gawa:274757322")
        self.assertEqual(refresh.series_key("www.lkkprofessional.com", "359143969", catalog), "gawa:359143969")
        collected = {"series": {}, "sources": {}, "drivers": {}, "content": {}, "hosts": {}}
        refresh.accumulate(
            collected,
            "259299200",
            "daily",
            [row(["20260102", "shopuk.lkk.com"], [10, 8, 25, 12.5])],
            catalog,
        )
        snapshot = refresh.finalize_snapshot(
            collected,
            start="2026-01-01",
            end="2026-01-02",
            properties=[{"propertyId": "259299200", "displayName": "LKK - Shopify - GA4"}],
            catalog=catalog,
            refreshed_at="2026-11-05T12:00:00+08:00",
        )
        self.assertEqual(list(snapshot["series"]), ["gawa:259299200"])
        self.assertEqual(snapshot["domains"][0]["key"], "gawa:259299200")
        self.assertEqual(snapshot["domains"][0]["host"], "shopuk.lkk.com")

    def test_publish_selected_markets_leaves_unrelated_markets(self):
        catalog = refresh.load_catalog()
        published = {
            "data": {
                "refreshedAt": "2026-09-04T10:03:00+08:00",
                "timezone": "Asia/Hong_Kong",
                "dataStart": "2026-01-01",
                "dataEnd": "2026-09-03",
                "domains": [
                    {"host": "id.lkk.com", "label": "Indonesia"},
                    {"host": "vn.lkk.com", "label": "Vietnam"},
                    {"host": "hk.lkk.com", "label": "Hong Kong"},
                    {"key": "gawa:259299200", "host": "shopuk.lkk.com", "label": "United Kingdom — Shopify"},
                ],
                "series": {
                    "id.lkk.com": [{"date": "2026-09-03", "sessions": 1, "users": 1, "views": 1}],
                    "vn.lkk.com": [{"date": "2026-09-03", "sessions": 2, "users": 2, "views": 2}],
                    "hk.lkk.com": [{"date": "2026-09-03", "sessions": 3, "users": 3, "views": 3}],
                    "gawa:259299200": [{"date": "2026-09-03", "sessions": 4, "users": 4, "views": 4}],
                },
                "content": {},
            },
            "duration": {
                "id.lkk.com": [["2026-09-03", 1]],
                "vn.lkk.com": [["2026-09-03", 2]],
                "hk.lkk.com": [["2026-09-03", 3]],
                "gawa:259299200": [["2026-09-03", 4]],
            },
            "sources": {
                "id.lkk.com": {"sources": ["old"], "records": [[245, 0, 1, 1, 1, 1]]},
                "vn.lkk.com": {"sources": ["old"], "records": [[245, 0, 2, 2, 2, 2]]},
                "hk.lkk.com": {"sources": ["old"], "records": [[245, 0, 3, 3, 3, 3]]},
                "gawa:259299200": {"sources": ["old"], "records": [[245, 0, 4, 4, 4, 4]]},
            },
            "drivers": {},
            "botAdjustments": {
                "id.lkk.com": {"2026-09-03": [1, 1, 0, 0]},
                "hk.lkk.com": {"2026-09-03": [3, 3, 0, 0]},
            },
        }
        snapshot = {
            "refreshedAt": "2026-11-05T15:26:31+08:00",
            "timezone": "Asia/Hong_Kong",
            "dataStart": "2026-01-01",
            "dataEnd": "2026-11-04",
            "requestedStart": "2026-01-01",
            "requestedEnd": "2026-11-04",
            "domains": [
                {"host": "id.lkk.com", "label": "Indonesia"},
                {"host": "vn.lkk.com", "label": "Vietnam"},
            ],
            "series": {
                "id.lkk.com": [{"date": "2026-11-04", "sessions": 11, "users": 10, "views": 12}],
                "vn.lkk.com": [{"date": "2026-11-04", "sessions": 21, "users": 20, "views": 22}],
            },
            "duration": {"id.lkk.com": [["2026-11-04", 8]], "vn.lkk.com": [["2026-11-04", 9]]},
            "sources": {
                "id.lkk.com": {"sources": ["google / organic"], "records": [[307, 0, 11, 10, 12, 88]]},
                "vn.lkk.com": {"sources": ["google / organic"], "records": [[307, 0, 21, 20, 22, 99]]},
            },
            "drivers": {},
            "content": {},
        }
        merged = refresh.merge_live(published, snapshot, catalog, {"id.lkk.com"})
        self.assertEqual(merged["refreshedKeys"], ["id.lkk.com"])
        self.assertEqual(merged["data"]["series"]["id.lkk.com"][-1]["sessions"], 11)
        self.assertEqual(merged["data"]["series"]["vn.lkk.com"][-1]["sessions"], 2)
        self.assertEqual(merged["data"]["series"]["hk.lkk.com"][-1]["sessions"], 3)
        self.assertEqual(merged["data"]["series"]["gawa:259299200"][-1]["sessions"], 4)
        self.assertEqual(merged["sources"]["vn.lkk.com"]["sources"], ["old"])
        self.assertIn("hk.lkk.com", merged["botAdjustments"])
        self.assertNotIn("id.lkk.com", merged["botAdjustments"])

        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / "chunks").mkdir()
            (repo / "index.html").write_text(
                """<!doctype html><script src="./data.js?v=old"></script>
<script src="./duration.js?v=old"></script>
<script src="./extensions.js?v=old"></script>
<script src="./magnetic.js?v=old"></script>
<script src="./refresh.js?v=old"></script>
<script src="./sources.js?v=old"></script>
<script src="./drivers-complete.js?v=old"></script>
<script src="./drivers-country-extra.js?v=old"></script>
<script src="./delta-2026-09-03.js?v=old"></script>
""",
                encoding="utf-8",
            )
            refresh.write_live_snapshot(repo, published | {"refreshedKeys": []}, snapshot)
            refresh.write_live_snapshot(repo, merged, snapshot)
            loaded = refresh.load_published_snapshot(repo)
            self.assertEqual(loaded["data"]["series"]["id.lkk.com"][-1]["sessions"], 11)
            self.assertEqual(loaded["data"]["series"]["vn.lkk.com"][-1]["sessions"], 2)
            self.assertEqual(loaded["data"]["series"]["hk.lkk.com"][-1]["sessions"], 3)
            self.assertEqual(loaded["data"]["series"]["gawa:259299200"][-1]["sessions"], 4)

    def test_inaccessible_property_does_not_block_other_markets(self):
        catalog = refresh.load_catalog()
        summaries = [
            {
                "property_summaries": [
                    {"property": "properties/368579958", "display_name": "Vietnam"},
                    {"property": "properties/377253102", "display_name": "Hong Kong"},
                ]
            }
        ]

        async def run_report(*, property_id, dimensions, **kwargs):
            host = {"368579958": "vn.lkk.com", "377253102": "hk.lkk.com"}[property_id]
            dims = list(dimensions)
            values = ["20260102", host]
            if len(dims) >= 3:
                values.append("/en/recipe/x" if dims[2] == "pagePath" else "google / organic")
            if len(dims) >= 4:
                values.append("Recipe")
            return {"rows": [row(values, [10, 8, 25, 12.5])], "row_count": 1}

        snapshot = asyncio.run(
            refresh.refresh(
                {"client_email": "reader@example.iam.gserviceaccount.com"},
                "2026-01-01",
                "2026-01-02",
                {"365064368", "368579958"},
                catalog,
                account_summaries=summaries,
                run_report=run_report,
            )
        )
        self.assertEqual(list(snapshot["series"]), ["vn.lkk.com"])
        self.assertEqual(snapshot["series"]["vn.lkk.com"][0]["sessions"], 10)
        self.assertNotIn("id.lkk.com", snapshot["series"])
        self.assertNotIn("hk.lkk.com", snapshot["series"])
        errors = snapshot["propertyErrors"]
        self.assertEqual(errors[0]["propertyId"], "365064368")
        self.assertIn("not accessible", errors[0]["error"])

        published = {
            "data": {
                "refreshedAt": "2026-09-04T10:03:00+08:00",
                "timezone": "Asia/Hong_Kong",
                "dataStart": "2026-01-01",
                "dataEnd": "2026-09-03",
                "domains": [
                    {"host": "id.lkk.com", "label": "Indonesia"},
                    {"host": "vn.lkk.com", "label": "Vietnam"},
                ],
                "series": {
                    "id.lkk.com": [{"date": "2026-09-03", "sessions": 7, "users": 6, "views": 5}],
                    "vn.lkk.com": [{"date": "2026-09-03", "sessions": 2, "users": 2, "views": 2}],
                },
                "content": {},
            },
            "duration": {"id.lkk.com": [["2026-09-03", 4]], "vn.lkk.com": [["2026-09-03", 2]]},
            "sources": {
                "id.lkk.com": {"sources": ["old"], "records": [[245, 0, 7, 6, 5, 4]]},
                "vn.lkk.com": {"sources": ["old"], "records": [[245, 0, 2, 2, 2, 2]]},
            },
            "drivers": {},
            "botAdjustments": {"id.lkk.com": {"2026-09-03": [1, 1, 0, 0]}},
        }
        merged = refresh.merge_live(published, snapshot, catalog, {"id.lkk.com", "vn.lkk.com"})
        self.assertEqual(merged["refreshedKeys"], ["vn.lkk.com"])
        self.assertEqual(merged["data"]["series"]["id.lkk.com"][-1]["sessions"], 7)
        vn_by_date = {point["date"]: point["sessions"] for point in merged["data"]["series"]["vn.lkk.com"]}
        self.assertEqual(vn_by_date["2026-01-02"], 10)
        self.assertEqual(vn_by_date["2026-09-03"], 2)
        self.assertIn("id.lkk.com", merged["botAdjustments"])

    def test_failed_property_read_keeps_other_authorised_markets(self):
        catalog = refresh.load_catalog()
        summaries = [
            {
                "property_summaries": [
                    {"property": "properties/365064368", "display_name": "Indonesia"},
                    {"property": "properties/368579958", "display_name": "Vietnam"},
                ]
            }
        ]

        async def run_report(*, property_id, dimensions, **kwargs):
            if property_id == "365064368":
                raise RuntimeError("PermissionDenied")
            dims = list(dimensions)
            values = ["20260102", "vn.lkk.com"]
            if len(dims) >= 3:
                values.append("/en/recipe/x" if dims[2] == "pagePath" else "google / organic")
            if len(dims) >= 4:
                values.append("Recipe")
            return {"rows": [row(values, [9, 8, 7, 6.5])], "row_count": 1}

        snapshot = asyncio.run(
            refresh.refresh(
                {"client_email": "reader@example.iam.gserviceaccount.com"},
                "2026-01-01",
                "2026-01-02",
                {"365064368", "368579958"},
                catalog,
                account_summaries=summaries,
                run_report=run_report,
            )
        )
        self.assertEqual(list(snapshot["series"]), ["vn.lkk.com"])
        self.assertEqual(snapshot["propertyErrors"][0]["propertyId"], "365064368")
        self.assertIn("failed", snapshot["propertyErrors"][0]["error"])
        self.assertNotIn("private_key", json.dumps(snapshot))


if __name__ == "__main__":
    unittest.main()
