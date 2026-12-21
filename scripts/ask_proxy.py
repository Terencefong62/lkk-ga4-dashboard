#!/usr/bin/env python3
"""Local OpenAI proxy for the dashboard Ask Box.

Prefer scripts/ask_server.py, which serves the dashboard and /ask together.
This proxy remains available if the dashboard is already served elsewhere:

    OPENAI_API_KEY=... python3 scripts/ask_proxy.py
    # then in ask-config.js:
    # window.LKK_ASK_ENDPOINT = "http://127.0.0.1:8787/ask"
"""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ask_openai import openai_answer, openai_ready

HOST = "127.0.0.1"
PORT = int(os.environ.get("LKK_ASK_PORT", "8787"))
ALLOWED_ORIGINS = {
    "http://127.0.0.1:8080",
    "http://localhost:8080",
    "https://lkk-ga4-dashboard.terencefong622.workers.dev",
}


def cors_origin(handler):
    origin = handler.headers.get("Origin", "")
    return origin if origin in ALLOWED_ORIGINS else "http://127.0.0.1:8080"


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body, content_type="application/json"):
        raw = body if isinstance(body, bytes) else body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Access-Control-Allow-Origin", cors_origin(self))
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.end_headers()
        self.wfile.write(raw)

    def do_OPTIONS(self):
        self._send(204, b"")

    def do_GET(self):
        if self.path.rstrip("/") != "/ask/health":
            self._send(404, json.dumps({"error": "Not found"}))
            return
        self._send(200, json.dumps({"ok": True, "openai": openai_ready()}))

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
        except Exception as err:
            self._send(400, json.dumps({"error": str(err)}))

    def log_message(self, fmt, *args):
        return


if __name__ == "__main__":
    if not openai_ready():
        raise SystemExit("Set OPENAI_API_KEY before starting the Ask proxy.")
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()
