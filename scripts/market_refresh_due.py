#!/usr/bin/env python3
"""Choose which markets are due for a GA4 refresh.

The checker runs every 30 minutes. Each catalog market is due on a checker
run until it has refreshed successfully in that 30-minute UTC slot. The state
file records the slot of the last successful refresh so a second start in the
same slot does not pull twice. A later slot the same local day is due again.
The pull window still uses yesterday in the market timezone. Australia and
New Zealand share one GA4 property, so each market is still selected on its
own local date.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
CATALOG_PATH = Path(__file__).resolve().parent / "ga4_domain_catalog.json"
STATE_PATH = ROOT / "refresh-state.json"
HKT = ZoneInfo("Asia/Hong_Kong")
PENDING_HOUR_HKT = 8
REFRESH_INTERVAL_MINUTES = 30


def load_catalog(path: Path = CATALOG_PATH) -> list[dict]:
    return json.loads(path.read_text(encoding="utf-8"))


def load_state(path: Path = STATE_PATH) -> dict[str, str]:
    if not path.is_file():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise SystemExit("refresh-state.json must be an object.")
    return {str(key): str(value) for key, value in data.items()}


def save_state(state: dict[str, str], path: Path = STATE_PATH) -> None:
    path.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def window_for(local_day) -> tuple[str, str]:
    end = local_day - timedelta(days=1)
    start = end.replace(month=1, day=1)
    return start.isoformat(), end.isoformat()


def refresh_slot(now: datetime) -> str:
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    utc = now.astimezone(timezone.utc)
    minute = (utc.minute // REFRESH_INTERVAL_MINUTES) * REFRESH_INTERVAL_MINUTES
    slotted = utc.replace(minute=minute, second=0, microsecond=0)
    return slotted.strftime("%Y-%m-%dT%H:%M:%SZ")


def due_groups(now: datetime, catalog: list[dict], state: dict[str, str]) -> list[dict]:
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    slot = refresh_slot(now)
    grouped: dict[tuple[str, str], dict] = {}
    seen_keys: set[str] = set()
    for entry in catalog:
        key = str(entry.get("key") or entry.get("host") or "").strip()
        property_id = str(entry.get("propertyId") or "").strip()
        if not key or not property_id or key in seen_keys:
            continue
        seen_keys.add(key)
        zone_name = str(entry.get("timeZone") or "").strip()
        if zone_name:
            local = now.astimezone(ZoneInfo(zone_name))
        elif entry.get("refresh") == "awaiting-timezone":
            local = now.astimezone(HKT)
            if local.hour < PENDING_HOUR_HKT:
                continue
            zone_name = "Asia/Hong_Kong"
        else:
            continue
        if state.get(key) == slot:
            continue
        start, end = window_for(local.date())
        group = grouped.setdefault(
            (start, end),
            {"start": start, "end": end, "propertyIds": [], "keys": [], "stamps": {}},
        )
        if property_id not in group["propertyIds"]:
            group["propertyIds"].append(property_id)
        group["keys"].append(key)
        group["stamps"][key] = slot
    groups = list(grouped.values())
    for group in groups:
        group["propertyIds"].sort()
        group["keys"].sort()
    groups.sort(key=lambda item: (item["start"], item["end"]))
    return groups


def mark_refreshed(state: dict[str, str], stamps: dict[str, str]) -> dict[str, str]:
    updated = dict(state)
    updated.update(stamps)
    return updated


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="List markets due for a scheduled GA4 refresh.")
    parser.add_argument("--now", default="", help="UTC instant, ISO-8601. Default: current time.")
    parser.add_argument("--state", default=str(STATE_PATH))
    parser.add_argument("--mark", default="", help="JSON object of market key to 30-minute refresh slot.")
    args = parser.parse_args(argv)
    state_path = Path(args.state)
    state = load_state(state_path)
    if args.mark:
        stamps = json.loads(args.mark)
        if not isinstance(stamps, dict):
            raise SystemExit("--mark must be a JSON object.")
        save_state(mark_refreshed(state, {str(k): str(v) for k, v in stamps.items()}), state_path)
        return
    if args.now:
        now = datetime.fromisoformat(args.now.replace("Z", "+00:00"))
    else:
        now = datetime.now(timezone.utc)
    groups = due_groups(now, load_catalog(), state)
    json.dump(groups, sys.stdout, indent=2)
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
