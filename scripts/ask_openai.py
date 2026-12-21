"""Shared OpenAI call for the dashboard Ask Box.

The API key stays in the server environment. Never send it to the browser.
"""

import json
import os
import urllib.error
import urllib.request

MODEL = os.environ.get("OPENAI_MODEL", "gpt-4o-mini")
API_BASE = os.environ.get("OPENAI_API_BASE", "https://api.openai.com/v1").rstrip("/")


def api_key():
    return os.environ.get("OPENAI_API_KEY", "").strip()


def openai_ready():
    return bool(api_key())


def openai_answer(question, context):
    key = api_key()
    if not key:
        raise RuntimeError("OPENAI_API_KEY is not set")
    payload = {
        "model": MODEL,
        "temperature": 0.2,
        "messages": [
            {
                "role": "system",
                "content": (
                    "You answer questions about a Lee Kum Kee GA4 dashboard. "
                    "Use only the supplied JSON snapshot. If a figure is missing, say so. "
                    "Do not invent metrics, markets, or date ranges. "
                    "Keep answers short and cite the domain, period, and traffic type."
                ),
            },
            {
                "role": "user",
                "content": json.dumps({"question": question, "context": context}, ensure_ascii=False),
            },
        ],
    }
    req = urllib.request.Request(
        API_BASE + "/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": "Bearer " + key,
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=45) as res:
            data = json.loads(res.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        raise RuntimeError("OpenAI request failed with status " + str(err.code)) from err
    answer = (((data.get("choices") or [{}])[0].get("message") or {}).get("content") or "").strip()
    if not answer:
        raise RuntimeError("OpenAI returned an empty answer")
    return answer
