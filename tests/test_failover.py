import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from ani_cli_ui import failover
from ani_cli_ui.errors import UiError
from tests.helpers import IsolatedEnv


class RedirectHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        return

    def do_GET(self):
        if self.path.startswith("/from"):
            self.send_response(302)
            self.send_header("Location", "/to")
            self.end_headers()
            return
        if self.path.startswith("/to") or self.path == "/":
            body = b"ok"
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_response(404)
        self.end_headers()


class FailoverTests(unittest.TestCase):
    def setUp(self):
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), RedirectHandler)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}"

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()

    def test_follow_redirect_and_cache(self):
        with IsolatedEnv():
            failover.save_failover_config(
                {"ttl": 120, "sources": {"demo": {"fallbacks": [self.base + "/from", self.base + "/missing"]}}}
            )
            first = failover.resolve_source("demo", force=True, extra={"urls": [self.base + "/from"]})
            self.assertTrue(first["ok"])
            self.assertTrue(first["active_url"].endswith("/to"))
            second = failover.resolve_source("demo", force=False, extra={"urls": [self.base + "/from"]})
            self.assertTrue(second.get("cached"))

    def test_fallback_when_primary_fails(self):
        with IsolatedEnv():
            result = failover.resolve_source(
                "demo2",
                force=True,
                extra={"urls": ["http://127.0.0.1:1/", self.base + "/"]},
            )
            self.assertTrue(result["ok"])
            self.assertGreaterEqual(len(result["attempts"]), 2)

    def test_all_fail(self):
        with IsolatedEnv():
            result = failover.resolve_source("demo3", force=True, extra={"urls": ["http://127.0.0.1:1/"]})
            self.assertTrue(result["ok"])
            self.assertTrue(result.get("degraded"))
            self.assertEqual(result["active_url"], "http://127.0.0.1:1/")

    def test_invalid_fallback_url(self):
        with IsolatedEnv():
            with self.assertRaises(UiError):
                failover.save_failover_config({"sources": {"anidb": {"fallbacks": ["ftp://nope"]}}})


if __name__ == "__main__":
    unittest.main()
