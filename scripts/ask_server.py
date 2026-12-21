#!/usr/bin/env python3
"""Serve the dashboard and proxy Ask Box questions to OpenAI.

The public GitHub Pages site cannot hold an OpenAI API key. Run this server
on a trusted machine:

    OPENAI_API_KEY=... python3 scripts/ask_server.py

Then open http://127.0.0.1:8080/ . The Ask Box posts to /ask on the same
origin. The key never ships to the browser.
"""

from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
from urllib.parse import unquote, urlparse

from ask_openai import openai_answer, openai_ready

ROOT = Path(__file__).resolve().parents[1]
HOST = os.environ.get("LKK_ASK_HOST", "127.0.0.1")
PORT = int(os.environ.get("LKK_ASK_PORT", "8080"))
ALLOWED_ORIGINS = {
    "http://127.0.0.1:8080",
    "http://localhost:8080",
    "https://terencefong62.github.io",
}
BLOCKED_PREFIXES = (".git/", ".github/", "scripts/", "snapshot-refresh/")
BLOCKED_NAMES = {".gitignore", ".nojekyll"}


def cors_origin(handler):
    origin = handler.headers.get("Origin", "")
    if origin in ALLOWED_ORIGINS:
        return origin
    host = handler.headers.get("Host", "")
    if host in {"127.0.0.1:8080", "localhost:8080"}:
        return "http://" + host
    return "http://127.0.0.1:8080"


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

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

    def _blocked(self, path):
        rel = unquote(urlparse(path).path).lstrip("/")
        if not rel or rel.endswith("/"):
            return False
        name = Path(rel).name
        if name in BLOCKED_NAMES or name.startswith("."):
            return True
        return any(rel == prefix[:-1] or rel.startswith(prefix) for prefix in BLOCKED_PREFIXES)

    def do_OPTIONS(self):
        self._send(204, b"")

    def do_GET(self):
        path = urlparse(self.path).path.rstrip("/") or "/"
        if path == "/ask/health":
            self._send(200, json.dumps({"ok": True, "openai": openai_ready()}))
            return
        if self._blocked(self.path):
            self._send(404, json.dumps({"error": "Not found"}))
            return
        super().do_GET()

    def do_POST(self):
        if urlparse(self.path).path.rstrip("/") != "/ask":
            self._send(404, json.dumps({"error": "Not found"}))
            return
        length = int(self.headers.get("Content-Length") or 0)
        if length > 200_000:
            self._send(413, json.dumps({"error": "Request is too large"}))
            return
        try:
            payload = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
            question = str(payload.get("question") or "").strip()
            context = payload.get("context") or {}
            if not question:
                raise ValueError("Question is required")
            if len(question) > 280:
                raise ValueError("Question is too long")
            if not isinstance(context, dict):
                raise ValueError("Context must be an object")
            answer = openai_answer(question, context)
            self._send(200, json.dumps({"answer": answer}))
        except Exception as err:
            self._send(400, json.dumps({"error": str(err)}))

    def log_message(self, fmt, *args):
        return


if __name__ == "__main__":
    if not openai_ready():
        print("OPENAI_API_KEY is not set. The dashboard will use the local snapshot fallback.")
    print("Dashboard: http://%s:%s/" % (HOST, PORT))
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()
