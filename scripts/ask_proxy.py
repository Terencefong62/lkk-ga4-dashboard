#!/usr/bin/env python3
"""Local OpenAI proxy for the dashboard Ask Box.

The public GitHub Pages site cannot hold an OpenAI API key. Run this proxy
on a trusted machine, set OPENAI_API_KEY, then point the dashboard at it:

    OPENAI_API_KEY=... python3 scripts/ask_proxy.py
    # then in the browser console:
    # window.LKK_ASK_ENDPOINT = "http://127.0.0.1:8787/ask"

The proxy accepts {question, context} and returns {answer}.
"""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import urllib.error
import urllib.request

HOST = "127.0.0.1"
PORT = int(os.environ.get("LKK_ASK_PORT", "8787"))
MODEL = os.environ.get("OPENAI_MODEL", "gpt-4o-mini")
API_KEY = os.environ.get("OPENAI_API_KEY", "")
ALLOWED_ORIGINS = {
    "http://127.0.0.1:8080",
    "http://localhost:8080",
    "https://terencefong62.github.io",
}


def cors_origin(handler):
    origin = handler.headers.get("Origin", "")
    return origin if origin in ALLOWED_ORIGINS else "http://127.0.0.1:8080"


def openai_answer(question, context):
    if not API_KEY:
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
        "https://api.openai.com/v1/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": "Bearer " + API_KEY,
            "Content-Type": "application/json",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=45) as res:
        data = json.loads(res.read().decode("utf-8"))
    answer = (((data.get("choices") or [{}])[0].get("message") or {}).get("content") or "").strip()
    if not answer:
        raise RuntimeError("OpenAI returned an empty answer")
    return answer


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body, content_type="application/json"):
        raw = body if isinstance(body, bytes) else body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Access-Control-Allow-Origin", cors_origin(self))
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")
        self.end_headers()
        self.wfile.write(raw)

    def do_OPTIONS(self):
        self._send(204, b"")

    def do_POST(self):
        if self.path.rstrip("/") != "/ask":
            self._send(404, json.dumps({"error": "Not found"}))
            return
        length = int(self.headers.get("Content-Length") or 0)
        try:
            payload = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
            question = str(payload.get("question") or "").strip()
            context = payload.get("context") or {}
            if not question:
                raise ValueError("Question is required")
            answer = openai_answer(question, context)
            self._send(200, json.dumps({"answer": answer}))
        except urllib.error.HTTPError as err:
            self._send(502, json.dumps({"error": "OpenAI request failed", "status": err.code}))
        except Exception as err:
            self._send(400, json.dumps({"error": str(err)}))

    def log_message(self, fmt, *args):
        return


if __name__ == "__main__":
    if not API_KEY:
        raise SystemExit("Set OPENAI_API_KEY before starting the Ask proxy.")
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()
