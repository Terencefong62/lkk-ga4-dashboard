#!/usr/bin/env python3
"""Serve the dashboard and proxy Ask Box questions to OpenAI.

Run this server on a trusted machine:

    OPENAI_API_KEY=... DASHBOARD_PASSWORD=... python3 scripts/ask_server.py

Then open http://127.0.0.1:8080/ . The Ask Box posts to /ask on the same
origin. The key never ships to the browser. If DASHBOARD_PASSWORD is set,
the dashboard asks for that team password before serving files.
"""

from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse
import hashlib
import hmac
import html
import json
import os
import secrets
import time
from pathlib import Path

from ask_openai import openai_answer, openai_ready
from ga4_origin_other import OriginOtherError, ga4_ready, parse_origin_other_request, top_other_pages

ROOT = Path(__file__).resolve().parents[1]
HOST = os.environ.get("LKK_ASK_HOST", "127.0.0.1")
PORT = int(os.environ.get("LKK_ASK_PORT", "8080"))
COOKIE_NAME = "lkk_dashboard_session"
SESSION_TTL_SECONDS = 60 * 60 * 24 * 7
MAX_LOGIN_FAILURES = 3
LOGIN_LOCK_SECONDS = 12 * 60 * 60
LOGIN_ATTEMPTS = {}
ALLOWED_ORIGINS = {
    "http://127.0.0.1:8080",
    "http://localhost:8080",
    "https://lkk-ga4-dashboard.terencefong622.workers.dev",
}
BLOCKED_PREFIXES = (".git/", ".github/", "scripts/", "snapshot-refresh/", "cloudflare/")
BLOCKED_NAMES = {".gitignore", ".nojekyll", "wrangler.toml"}


def dashboard_password():
    return str(os.environ.get("DASHBOARD_PASSWORD") or "").strip()


def session_secret():
    return str(os.environ.get("DASHBOARD_SESSION_SECRET") or dashboard_password()).strip()


def login_required():
    return bool(dashboard_password())


def cors_origin(handler):
    origin = handler.headers.get("Origin", "")
    if origin in ALLOWED_ORIGINS:
        return origin
    host = handler.headers.get("Host", "")
    if host in {"127.0.0.1:8080", "localhost:8080"}:
        return "http://" + host
    return "http://127.0.0.1:8080"


def safe_next_path(value):
    next_path = str(value or "/").strip() or "/"
    allowed = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789/_-.")
    if (
        not next_path.startswith("/")
        or next_path.startswith("//")
        or next_path == "/login"
        or next_path.startswith("/login/")
        or any(ch not in allowed for ch in next_path)
    ):
        return "/"
    return next_path


def read_cookie(handler, name):
    raw = handler.headers.get("Cookie") or ""
    for part in raw.split(";"):
        key, _, value = part.strip().partition("=")
        if key == name:
            return value
    return ""


def sign_session(payload):
    return hmac.new(session_secret().encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()


def create_session_value():
    expires = int(time.time()) + SESSION_TTL_SECONDS
    payload = "%s.%s" % (expires, secrets.token_hex(16))
    return payload + "." + sign_session(payload)


def session_valid(handler):
    token = read_cookie(handler, COOKIE_NAME)
    parts = token.split(".")
    if len(parts) != 3:
        return False
    expires, nonce, signature = parts
    if not expires.isdigit() or not nonce:
        return False
    if int(expires) < int(time.time()):
        return False
    expected = sign_session(expires + "." + nonce)
    return hmac.compare_digest(signature, expected)


def client_key(handler):
    return handler.client_address[0] if handler.client_address else "unknown"


def read_lock(handler):
    record = LOGIN_ATTEMPTS.get(client_key(handler))
    if not record:
        return None
    now = time.time()
    if record.get("locked_until", 0) > now:
        return record
    if now - record.get("updated", now) > LOGIN_LOCK_SECONDS:
        LOGIN_ATTEMPTS.pop(client_key(handler), None)
        return None
    return record


def is_locked(record):
    return bool(record and record.get("locked_until", 0) > time.time())


def lock_message(record):
    if is_locked(record):
        return "Too many incorrect passwords. Login from this network is disabled for the next 12 hours."
    left = MAX_LOGIN_FAILURES - int(record.get("failures") or 0)
    if left == 1:
        return "That password is not correct. 1 chance left."
    return "That password is not correct. %s chances left." % left


def note_failure(handler):
    now = time.time()
    record = read_lock(handler) or {"failures": 0, "locked_until": 0, "updated": now}
    if is_locked(record):
        return record
    record["failures"] = int(record.get("failures") or 0) + 1
    record["updated"] = now
    if record["failures"] >= MAX_LOGIN_FAILURES:
        record["locked_until"] = now + LOGIN_LOCK_SECONDS
    LOGIN_ATTEMPTS[client_key(handler)] = record
    return record


def clear_lock(handler):
    LOGIN_ATTEMPTS.pop(client_key(handler), None)


def login_page(error="", next_path="/", locked=False):
    message = '<p class="error">%s</p>' % html.escape(error) if error else ""
    disabled = " disabled" if locked else ""
    return """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <meta name="robots" content="noindex,nofollow">
  <title>Sign in · Lee Kum Kee Website Performance</title>
  <style>
    :root{--ink:#171719;--muted:#6d6a68;--paper:#f5f3ef;--card:#fff;--line:#dedbd4;--red:#b20e18;--shadow:0 1px 2px rgba(25,20,18,.04),0 16px 45px rgba(25,20,18,.06)}
    *{box-sizing:border-box} body{margin:0;min-height:100vh;display:grid;place-items:center;background:var(--paper);color:var(--ink);font-family:Inter,ui-sans-serif,-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}
    main{width:min(420px,calc(100% - 32px));background:var(--card);border:1px solid var(--line);border-radius:20px;box-shadow:var(--shadow);padding:28px 26px 24px}
    img{height:46px;width:auto;display:block;margin-bottom:16px}
    h1{font-family:Georgia,serif;font-size:28px;line-height:1.1;margin:0 0 6px;font-weight:600}
    p{margin:0 0 18px;color:var(--muted);font-size:14px;line-height:1.45}
    label{display:block;font-size:12px;font-weight:700;margin:0 0 6px}
    input{width:100%;border:1px solid var(--line);border-radius:10px;padding:11px 12px;background:#f8f7f4;color:var(--ink);font:inherit}
    button{margin-top:14px;width:100%;border:0;background:var(--red);color:#fff;border-radius:10px;padding:11px 14px;font:inherit;font-weight:700;cursor:pointer}
    .error{margin:0 0 14px;color:var(--red);font-size:13px}
  </style>
</head>
<body>
  <main>
    <img src="/images/lkk-logo-corporate.svg" alt="Lee Kum Kee" width="61" height="46">
    <h1>Website Performance Portal</h1>
    <p>Enter the team password to open the Lee Kum Kee GA4 dashboard.</p>
    __ERROR__
    <form method="post" action="/login">
      <input type="hidden" name="next" value="__NEXT__">
      <label for="password">Team password</label>
      <input id="password" name="password" type="password" autocomplete="current-password" required__DISABLED__>
      <button type="submit"__DISABLED__>Sign in</button>
    </form>
  </main>
</body>
</html>""".replace("__ERROR__", message).replace("__NEXT__", html.escape(safe_next_path(next_path), quote=True)).replace("__DISABLED__", disabled)


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def _send(self, code, body, content_type="application/json", extra_headers=None):
        raw = body if isinstance(body, bytes) else body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "private, no-store")
        self.send_header("X-Robots-Tag", "noindex, nofollow")
        self.send_header("Access-Control-Allow-Origin", cors_origin(self))
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Credentials", "true")
        for key, value in (extra_headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(raw)

    def _redirect(self, location, extra_headers=None):
        self.send_response(303)
        self.send_header("Location", location)
        self.send_header("Cache-Control", "private, no-store")
        for key, value in (extra_headers or {}).items():
            self.send_header(key, value)
        self.end_headers()

    def _blocked(self, path):
        rel = unquote(urlparse(path).path).lstrip("/")
        if not rel or rel.endswith("/"):
            return False
        name = Path(rel).name
        if name in BLOCKED_NAMES or name.startswith("."):
            return True
        return any(rel == prefix[:-1] or rel.startswith(prefix) for prefix in BLOCKED_PREFIXES)

    def _cookie(self, value, max_age):
        return "%s=%s; Path=/; HttpOnly; SameSite=Lax; Max-Age=%s" % (COOKIE_NAME, value, max_age)

    def _require_login(self):
        if not login_required() or session_valid(self):
            return False
        path = urlparse(self.path).path or "/"
        accept = self.headers.get("Accept") or ""
        if self.command in {"GET", "HEAD"} and ("text/html" in accept or path in {"/", "/index.html"}):
            self._redirect("/login?next=" + path)
        else:
            self._send(401, json.dumps({"error": "Sign in required"}))
        return True

    def do_OPTIONS(self):
        self._send(204, b"")

    def do_GET(self):
        path = urlparse(self.path).path.rstrip("/") or "/"
        if path == "/login":
            next_path = parse_qs(urlparse(self.path).query).get("next", ["/"])[0]
            lock = read_lock(self) if login_required() else None
            if is_locked(lock):
                self._send(429, login_page(lock_message(lock), next_path, locked=True), "text/html; charset=utf-8")
                return
            if login_required() and session_valid(self):
                self._redirect(safe_next_path(next_path))
                return
            self._send(200, login_page(next_path=next_path), "text/html; charset=utf-8")
            return
        if path == "/logout":
            self._redirect("/login", {"Set-Cookie": self._cookie("", 0)})
            return
        if path == "/images/lkk-logo-corporate.svg":
            super().do_GET()
            return
        if self._require_login():
            return
        if path == "/ask/health":
            self._send(200, json.dumps({"ok": True, "openai": openai_ready()}))
            return
        if path == "/origin-other/health":
            self._send(200, json.dumps({"ok": True, "ga4": ga4_ready()}))
            return
        if self._blocked(self.path):
            self._send(404, json.dumps({"error": "Not found"}))
            return
        super().do_GET()

    def do_POST(self):
        path = urlparse(self.path).path.rstrip("/") or "/"
        length = int(self.headers.get("Content-Length") or 0)
        if path == "/login":
            if length > 10_000:
                self._send(413, json.dumps({"error": "Request is too large"}))
                return
            form = parse_qs(self.rfile.read(length).decode("utf-8"), keep_blank_values=True)
            password = (form.get("password") or [""])[0]
            next_path = safe_next_path((form.get("next") or ["/"])[0])
            lock = read_lock(self) if login_required() else None
            if is_locked(lock):
                self._send(429, login_page(lock_message(lock), next_path, locked=True), "text/html; charset=utf-8")
                return
            expected = hashlib.sha256(dashboard_password().encode("utf-8")).digest()
            actual = hashlib.sha256(password.encode("utf-8")).digest()
            if not login_required() or not hmac.compare_digest(actual, expected):
                record = note_failure(self) if login_required() else {"failures": 1, "locked_until": 0}
                locked = is_locked(record)
                self._send(429 if locked else 401, login_page(lock_message(record), next_path, locked=locked), "text/html; charset=utf-8")
                return
            clear_lock(self)
            self._redirect(next_path, {"Set-Cookie": self._cookie(create_session_value(), SESSION_TTL_SECONDS)})
            return
        if self._require_login():
            return
        if path == "/origin-other":
            if length > 4_000:
                self._send(413, json.dumps({"error": "Request is too large"}))
                return
            if not ga4_ready():
                self._send(503, json.dumps({"error": "GA4 is not configured"}))
                return
            try:
                payload = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
                result = top_other_pages(parse_origin_other_request(payload))
                self._send(200, json.dumps(result))
            except OriginOtherError as err:
                self._send(err.status, json.dumps({"error": str(err)}))
            except Exception as err:
                self._send(400, json.dumps({"error": str(err)}))
            return
        if path != "/ask":
            self._send(404, json.dumps({"error": "Not found"}))
            return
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
    if login_required():
        print("Login is required. Use the DASHBOARD_PASSWORD value to sign in.")
    print("Dashboard: http://%s:%s/" % (HOST, PORT))
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()
