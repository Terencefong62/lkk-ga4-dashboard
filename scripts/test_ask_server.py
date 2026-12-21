#!/usr/bin/env python3
import json
import os
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]


class MockOpenAI(BaseHTTPRequestHandler):
    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        payload = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
        question = payload["messages"][1]["content"]
        body = json.dumps({
            "choices": [{"message": {"content": "Mock OpenAI answer for " + json.loads(question)["question"]}}]
        }).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        return


class AskServerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mock = ThreadingHTTPServer(("127.0.0.1", 8799), MockOpenAI)
        cls.mock_thread = threading.Thread(target=cls.mock.serve_forever, daemon=True)
        cls.mock_thread.start()
        os.environ["OPENAI_API_KEY"] = "test-key"
        os.environ["OPENAI_API_BASE"] = "http://127.0.0.1:8799/v1"
        os.environ["LKK_ASK_PORT"] = "18080"
        os.environ.pop("DASHBOARD_PASSWORD", None)
        os.environ.pop("DASHBOARD_SESSION_SECRET", None)
        os.environ.pop("GA4_SERVICE_ACCOUNT_JSON", None)
        import importlib
        import ask_openai
        import ask_server
        importlib.reload(ask_openai)
        importlib.reload(ask_server)
        cls.server = ThreadingHTTPServer(("127.0.0.1", 18080), ask_server.Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.mock.shutdown()

    def test_health_reports_openai_ready(self):
        with urlopen("http://127.0.0.1:18080/ask/health") as res:
            data = json.loads(res.read().decode("utf-8"))
        self.assertTrue(data["ok"])
        self.assertTrue(data["openai"])

    def test_origin_other_health_and_missing_ga4(self):
        with urlopen("http://127.0.0.1:18080/origin-other/health") as res:
            data = json.loads(res.read().decode("utf-8"))
        self.assertTrue(data["ok"])
        self.assertFalse(data["ga4"])
        req = Request(
            "http://127.0.0.1:18080/origin-other",
            data=json.dumps({
                "host": "hk.lkk.com",
                "path": "/products/oyster-sauce",
                "kind": "product",
                "start": "2026-12-01",
                "end": "2026-12-07",
            }).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with self.assertRaises(Exception) as raised:
            urlopen(req)
        self.assertEqual(raised.exception.code, 503)

    def test_ask_uses_openai_proxy(self):
        req = Request(
            "http://127.0.0.1:18080/ask",
            data=json.dumps({"question": "How many sessions?", "context": {"domain": "Total"}}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(req) as res:
            data = json.loads(res.read().decode("utf-8"))
        self.assertEqual(data["answer"], "Mock OpenAI answer for How many sessions?")

    def test_scripts_are_not_served(self):
        with self.assertRaises(Exception):
            urlopen("http://127.0.0.1:18080/scripts/ask_openai.py")

    def test_dashboard_loads(self):
        with urlopen("http://127.0.0.1:18080/") as res:
            html = res.read().decode("utf-8")
        self.assertIn("ask-config.js", html)
        self.assertTrue((ROOT / "ask.js").exists())


if __name__ == "__main__":
    unittest.main()
