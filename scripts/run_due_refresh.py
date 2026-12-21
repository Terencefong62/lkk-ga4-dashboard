#!/usr/bin/env python3
"""Refresh each due market group and record the local refresh date."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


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
    for group in groups:
        ids = ",".join(group["propertyIds"])
        print(
            f"Refreshing {', '.join(group['keys'])} for {group['start']} to {group['end']}.",
            flush=True,
        )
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
        subprocess.check_call(
            [
                sys.executable,
                "scripts/refresh_ga4_snapshot.py",
                "--from-json",
                "snapshot-refresh/ga4-snapshot.json",
                "--publish-live",
                "--keys",
                ",".join(group["keys"]),
            ],
            cwd=ROOT,
        )
        subprocess.check_call(
            [
                sys.executable,
                "scripts/market_refresh_due.py",
                "--mark",
                json.dumps(group["stamps"]),
            ],
            cwd=ROOT,
        )


if __name__ == "__main__":
    main()
