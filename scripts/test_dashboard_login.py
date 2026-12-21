#!/usr/bin/env python3
import json
import os
import threading
import unittest
from http.cookiejar import CookieJar
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import HTTPCookieProcessor, HTTPRedirectHandler, Request, build_opener, urlopen


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

ROOT = Path(__file__).resolve().parents[1]


class DashboardLoginTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ["DASHBOARD_PASSWORD"] = "team-secret"
        os.environ["LKK_ASK_PORT"] = "18081"
        os.environ.pop("OPENAI_API_KEY", None)
        import importlib
        import ask_openai
        import ask_server
        importlib.reload(ask_openai)
        importlib.reload(ask_server)
        from http.server import ThreadingHTTPServer
        cls.server = ThreadingHTTPServer(("127.0.0.1", 18081), ask_server.Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.opener = build_opener(NoRedirect, HTTPCookieProcessor(CookieJar()))
        cls.no_redirect = build_opener(NoRedirect)

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        os.environ.pop("DASHBOARD_PASSWORD", None)

    def test_dashboard_redirects_to_login(self):
        with self.assertRaises(HTTPError) as raised:
            self.no_redirect.open("http://127.0.0.1:18081/data.js")
        self.assertEqual(raised.exception.code, 401)

        req = Request("http://127.0.0.1:18081/", headers={"Accept": "text/html"})
        with self.assertRaises(HTTPError) as raised:
            self.no_redirect.open(req)
        self.assertEqual(raised.exception.code, 303)
        self.assertTrue(raised.exception.headers["Location"].startswith("/login"))

    def test_login_unlocks_dashboard_and_ask_health(self):
        login = Request(
            "http://127.0.0.1:18081/login",
            data=b"password=team-secret&next=/",
            method="POST",
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        with self.assertRaises(HTTPError) as raised:
            self.opener.open(login)
        self.assertEqual(raised.exception.code, 303)
        self.assertEqual(raised.exception.headers["Location"], "/")

        with self.opener.open("http://127.0.0.1:18081/") as res:
            html = res.read().decode("utf-8")
        self.assertIn("Website Performance", html)
        self.assertIn("Sign out", html)

        with self.opener.open("http://127.0.0.1:18081/ask/health") as res:
            data = json.loads(res.read().decode("utf-8"))
        self.assertTrue(data["ok"])

    def setUp(self):
        import ask_server
        ask_server.LOGIN_ATTEMPTS.clear()

    def test_wrong_password_is_rejected(self):
        login = Request(
            "http://127.0.0.1:18081/login",
            data=b"password=wrong&next=/",
            method="POST",
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        with self.assertRaises(HTTPError) as raised:
            self.no_redirect.open(login)
        self.assertEqual(raised.exception.code, 401)
        self.assertIn("2 chances left", raised.exception.read().decode("utf-8"))

    def test_three_failures_disable_login(self):
        for expected_status, expected_text in (
            (401, "2 chances left"),
            (401, "1 chance left"),
            (429, "disabled for the next 12 hours"),
        ):
            login = Request(
                "http://127.0.0.1:18081/login",
                data=b"password=wrong&next=/",
                method="POST",
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )
            with self.assertRaises(HTTPError) as raised:
                self.no_redirect.open(login)
            self.assertEqual(raised.exception.code, expected_status)
            self.assertIn(expected_text, raised.exception.read().decode("utf-8"))

        locked = Request(
            "http://127.0.0.1:18081/login",
            data=b"password=team-secret&next=/",
            method="POST",
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        with self.assertRaises(HTTPError) as raised:
            self.no_redirect.open(locked)
        self.assertEqual(raised.exception.code, 429)
        self.assertIn("disabled for the next 12 hours", raised.exception.read().decode("utf-8"))


if __name__ == "__main__":
    unittest.main()
