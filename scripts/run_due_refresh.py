#!/usr/bin/env python3
"""Refresh each due market group and record the hourly refresh slot."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT_PATH = ROOT / "snapshot-refresh" / "ga4-snapshot.json"


def load_snapshot(path: Path = SNAPSHOT_PATH) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def successful_stamps(group: dict, snapshot: dict) -> tuple[dict[str, str], list[str]]:
    """Return stamps for markets that actually have refreshed series, plus failures."""
    series = snapshot.get("series") or {}
    failed = []
    stamps = {}
    for key in group.get("keys") or []:
        points = series.get(key)
        if points:
            if key in (group.get("stamps") or {}):
                stamps[key] = group["stamps"][key]
        else:
            failed.append(key)
    return stamps, failed


def attempted_stamps(group: dict) -> dict[str, str]:
    """Record every requested market for this hour so a second start does not pull twice."""
    stamps = group.get("stamps") or {}
    return {key: stamps[key] for key in group.get("keys") or [] if key in stamps}


def mark_attempted(group: dict) -> None:
    stamps = attempted_stamps(group)
    if not stamps:
        return
    subprocess.check_call(
        [
            sys.executable,
            "scripts/market_refresh_due.py",
            "--mark",
            json.dumps(stamps),
        ],
        cwd=ROOT,
    )


def report_group_errors(group: dict, snapshot: dict, failed: list[str]) -> None:
    errors = snapshot.get("propertyErrors") or []
    for item in errors:
        message = item.get("error") if isinstance(item, dict) else item
        if message:
            print(message, flush=True)
    if failed:
        print(
            "These markets were not refreshed and keep their last known data: "
            + ", ".join(failed),
            flush=True,
        )
        requested = ", ".join(group.get("keys") or [])
        print(f"Requested markets: {requested}.", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="Refresh markets that are due.")
    parser.add_argument("--plan-only", action="store_true")
    args = parser.parse_args()
    groups = json.loads(Path("/tmp/due-groups.json").read_text(encoding="utf-8"))
    if args.plan_only:
        due = "true" if groups else "false"
        output = os.environ.get("GITHUB_OUTPUT")
        if output:
            with open(output, "a", encoding="utf-8") as handle:
                handle.write(f"due={due}\n")
                handle.write("manual=false\n")
        print(f"{len(groups)} refresh group(s) due.")
        return
    if not groups:
        print("No markets due.")
        return
    any_failed = False
    any_refreshed = False
    for group in groups:
        ids = ",".join(group["propertyIds"])
        print(
            f"Refreshing {', '.join(group['keys'])} for {group['start']} to {group['end']}.",
            flush=True,
        )
        try:
            subprocess.check_call(
                [
                    sys.executable,
                    "scripts/refresh_ga4_snapshot.py",
                    "--out",
                    "snapshot-refresh",
                    "--start",
                    group["start"],
                    "--end",
                    group["end"],
                    "--property-ids",
                    ids,
                ],
                cwd=ROOT,
            )
        except subprocess.CalledProcessError:
            any_failed = True
            print(
                "Refresh failed for "
                + ", ".join(group["keys"])
                + ". Last known data is unchanged.",
                flush=True,
            )
            mark_attempted(group)
            print(
                "Marked attempted this hour: " + ", ".join(group["keys"]) + ". "
                "Failed markets retry next hour.",
                flush=True,
            )
            continue
        snapshot = load_snapshot()
        stamps, failed = successful_stamps(group, snapshot)
        report_group_errors(group, snapshot, failed)
        if failed:
            any_failed = True
        if stamps:
            subprocess.check_call(
                [
                    sys.executable,
                    "scripts/refresh_ga4_snapshot.py",
                    "--from-json",
                    "snapshot-refresh/ga4-snapshot.json",
                    "--publish-live",
                    "--keys",
                    ",".join(sorted(stamps)),
                ],
                cwd=ROOT,
            )
            any_refreshed = True
            print("Published refreshed: " + ", ".join(sorted(stamps)) + ".", flush=True)
        else:
            print(
                "No requested markets in this group produced series. "
                "Last known data is unchanged.",
                flush=True,
            )
        mark_attempted(group)
        print(
            "Marked attempted this hour: " + ", ".join(sorted(attempted_stamps(group))) + ".",
            flush=True,
        )
        if failed:
            print("Failed markets retry next hour: " + ", ".join(failed) + ".", flush=True)
    if not any_refreshed:
        raise SystemExit("No due markets could be refreshed.")
    if any_failed:
        print(
            "Some markets failed. Successful markets were published; "
            "failed markets keep last known data and retry next hour.",
            flush=True,
        )


if __name__ == "__main__":
    main()
