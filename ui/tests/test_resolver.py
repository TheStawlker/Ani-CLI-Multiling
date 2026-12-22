from __future__ import annotations

import json
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from ui.resolver import cache_get, follow_redirects, resolve_source
from ui.tests.helpers import IsolatedEnv


class _Handler(BaseHTTPRequestHandler):
    routes = {}

    def log_message(self, fmt, *args):  # noqa: ANN001
        return

    def do_GET(self):  # noqa: N802
        spec = self.routes.get(self.path) or self.routes.get("*") or {"status": 404, "body": b"missing"}
        status = spec.get("status", 200)
        location = spec.get("location")
        body = spec.get("body", b"ok")
        self.send_response(status)
        if location:
            self.send_header("Location", location)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def start_server(routes):
    handler = type("H", (_Handler,), {"routes": routes})
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    host, port = httpd.server_address
    return httpd, f"http://{host}:{port}"


class ResolverTests(unittest.TestCase):
    def setUp(self):
        self.env = IsolatedEnv()
        self.env.apply()
        self.servers = []

    def tearDown(self):
        for httpd in self.servers:
            httpd.shutdown()
            httpd.server_close()
        self.env.cleanup()

    def test_follow_redirects_301_302_307_308(self):
        httpd, base = start_server(
            {
                "/start": {"status": 301, "location": "/hop2", "body": b""},
                "/hop2": {"status": 302, "location": "/hop3", "body": b""},
                "/hop3": {"status": 307, "location": "/hop4", "body": b""},
                "/hop4": {"status": 308, "location": "/final", "body": b""},
                "/final": {"status": 200, "body": b"done"},
            }
        )
        self.servers.append(httpd)
        result = follow_redirects(base + "/start")
        self.assertTrue(result["ok"])
        self.assertTrue(result["final_url"].endswith("/final"))
        statuses = [hop["status"] for hop in result["hops"]]
        self.assertEqual(statuses[:4], [301, 302, 307, 308])

    def test_failover_to_fallback_and_cache(self):
        dead = "http://127.0.0.1:1"
        httpd, base = start_server({"/health": {"status": 200, "body": b"ok"}, "/": {"status": 200, "body": b"ok"}})
        self.servers.append(httpd)
        manifest = {
            "id": "failover-demo",
            "base_url": dead,
            "fallback_urls": [base],
            "health_path": "/health",
        }
        first = resolve_source(manifest, ttl=60, force=True, timeout=1)
        self.assertTrue(first["ok"])
        self.assertTrue(first["used_fallback"])
        self.assertEqual(first["resolved_url"].rstrip("/"), base)
        cached = resolve_source(manifest, ttl=60, force=False, timeout=1)
        self.assertTrue(cached.get("cached"))
        entry = cache_get("failover-demo", ttl=60)
        self.assertIsNotNone(entry)
        self.assertTrue(entry["ok"])

    def test_cache_expires(self):
        httpd, base = start_server({"/": {"status": 200, "body": b"ok"}})
        self.servers.append(httpd)
        manifest = {"id": "ttl-demo", "base_url": base, "fallback_urls": []}
        resolve_source(manifest, ttl=1, force=True)
        time.sleep(1.1)
        self.assertIsNone(cache_get("ttl-demo", ttl=1))

    def test_local_source_skips_network(self):
        result = resolve_source({"id": "local", "base_url": "", "fallback_urls": []})
        self.assertTrue(result["ok"])
        self.assertTrue(result["local"])


if __name__ == "__main__":
    unittest.main()
