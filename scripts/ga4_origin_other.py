#!/usr/bin/env python3
"""On-demand GA4 lookup for the top previous pages in Other."""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from datetime import date

from fetch_product_origin import HOST_PROPERTY, _referrer_key, recipe_referrer_class, referrer_class

ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_TOKEN = {"email": "", "value": "", "exp": 0.0}


class OriginOtherError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def ga4_ready() -> bool:
    return bool(str(os.environ.get("GA4_SERVICE_ACCOUNT_JSON") or "").strip())


def parse_service_account(raw: str | None) -> dict:
    text = (raw or "").strip()
    if not text:
        raise OriginOtherError("GA4_SERVICE_ACCOUNT_JSON is not set", 503)
    try:
        info = json.loads(text)
    except json.JSONDecodeError as exc:
        raise OriginOtherError("GA4_SERVICE_ACCOUNT_JSON is not valid JSON", 503) from exc
    if (
        not isinstance(info, dict)
        or info.get("type") != "service_account"
        or not info.get("client_email")
        or not info.get("private_key")
    ):
        raise OriginOtherError("GA4_SERVICE_ACCOUNT_JSON is not a Google service account key", 503)
    return info


def parse_origin_other_request(payload: dict) -> dict:
    if not isinstance(payload, dict):
        raise OriginOtherError("Request must be an object")
    host = str(payload.get("host") or "").strip().lower()
    path = str(payload.get("path") or "").strip()
    kind = str(payload.get("kind") or "").strip()
    start = str(payload.get("start") or "").strip()
    end = str(payload.get("end") or "").strip()
    if host not in HOST_PROPERTY:
        raise OriginOtherError("Unknown market")
    if not path.startswith("/") or path.startswith("//") or len(path) > 300:
        raise OriginOtherError("Invalid page path")
    if kind not in {"product", "recipe"}:
        raise OriginOtherError("Invalid page type")
    if not ISO_DATE.match(start) or not ISO_DATE.match(end):
        raise OriginOtherError("Invalid date range")
    try:
        start_date = date.fromisoformat(start)
        end_date = date.fromisoformat(end)
    except ValueError as exc:
        raise OriginOtherError("Invalid date range") from exc
    if start_date > end_date:
        raise OriginOtherError("Invalid date range")
    if (end_date - start_date).days > 400:
        raise OriginOtherError("Date range is too long")
    return {
        "host": host,
        "path": path,
        "kind": kind,
        "start": start,
        "end": end,
        "property_id": HOST_PROPERTY[host],
    }


def _access_token(info: dict) -> str:
    import time

    from google.auth.transport.requests import Request
    from google.oauth2 import service_account

    now = time.time()
    if _TOKEN["email"] == info["client_email"] and _TOKEN["value"] and _TOKEN["exp"] - 60 > now:
        return str(_TOKEN["value"])
    credentials = service_account.Credentials.from_service_account_info(
        info,
        scopes=["https://www.googleapis.com/auth/analytics.readonly"],
    )
    credentials.refresh(Request())
    token = str(credentials.token or "").strip()
    if not token:
        raise OriginOtherError("Google sign-in returned no access token", 502)
    expiry = credentials.expiry.timestamp() if credentials.expiry else now + 3600
    _TOKEN.update({"email": info["client_email"], "value": token, "exp": expiry})
    return token


def _run_report(token: str, property_id: str, body: dict) -> list[dict]:
    rows = []
    offset = 0
    for _ in range(5):
        payload = dict(body)
        payload["limit"] = 10000
        payload["offset"] = offset
        request = urllib.request.Request(
            "https://analyticsdata.googleapis.com/v1beta/properties/%s:runReport" % property_id,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": "Bearer " + token,
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                data = json.loads(response.read().decode("utf-8") or "{}")
        except urllib.error.HTTPError as exc:
            raise OriginOtherError("GA4 request failed with status %s" % exc.code, 502) from exc
        except urllib.error.URLError as exc:
            raise OriginOtherError("GA4 request failed", 502) from exc
        batch = data.get("rows") if isinstance(data, dict) else None
        if not isinstance(batch, list):
            batch = []
        rows.extend(batch)
        if len(batch) < 10000:
            break
        offset += len(batch)
    return rows


def top_other_pages(query: dict) -> dict:
    info = parse_service_account(os.environ.get("GA4_SERVICE_ACCOUNT_JSON"))
    token = _access_token(info)
    rows = _run_report(
        token,
        query["property_id"],
        {
            "dateRanges": [{"startDate": query["start"], "endDate": query["end"]}],
            "dimensions": [{"name": "pageReferrer"}],
            "metrics": [{"name": "screenPageViews"}],
            "dimensionFilter": {
                "andGroup": {
                    "expressions": [
                        {
                            "filter": {
                                "fieldName": "hostName",
                                "stringFilter": {
                                    "matchType": "EXACT",
                                    "value": query["host"],
                                    "caseSensitive": False,
                                },
                            }
                        },
                        {
                            "filter": {
                                "fieldName": "pagePath",
                                "stringFilter": {
                                    "matchType": "EXACT",
                                    "value": query["path"],
                                    "caseSensitive": False,
                                },
                            }
                        },
                    ]
                }
            },
        },
    )
    classify = recipe_referrer_class if query["kind"] == "recipe" else referrer_class
    totals: dict[str, int] = {}
    other_total = 0
    for row in rows:
        dimensions = row.get("dimensionValues") or []
        metrics = row.get("metricValues") or []
        referrer = str((dimensions[0] or {}).get("value") or "") if dimensions else ""
        try:
            views = int(float((metrics[0] or {}).get("value") or 0))
        except (TypeError, ValueError):
            views = 0
        if views <= 0 or classify(referrer) != "other":
            continue
        key = _referrer_key(referrer)
        totals[key] = totals.get(key, 0) + views
        other_total += views
    pages = [
        {"ref": ref, "views": views}
        for ref, views in sorted(totals.items(), key=lambda item: (-item[1], item[0]))[:5]
    ]
    return {"pages": pages, "otherTotal": other_total}
