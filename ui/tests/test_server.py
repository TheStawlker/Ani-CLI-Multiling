from __future__ import annotations

import json
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

from ui.server import UiHandler, ensure_demo_media
from ui.tests.helpers import IsolatedEnv


def request(url, method="GET", payload=None):
    data = None
    headers = {}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=8) as response:
            body = response.read()
            return response.status, json.loads(body.decode("utf-8")) if body else {}
    except urllib.error.HTTPError as exc:
        body = exc.read()
        parsed = json.loads(body.decode("utf-8")) if body else {}
        return exc.code, parsed


class ServerTests(unittest.TestCase):
    def setUp(self):
        self.env = IsolatedEnv()
        self.env.apply()
        ensure_demo_media()
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), UiHandler)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        host, port = self.httpd.server_address
        self.base = f"http://{host}:{port}"

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.env.cleanup()

    def test_health_and_static_ui(self):
        status, payload = request(self.base + "/api/health")
        self.assertEqual(status, 200)
        self.assertTrue(payload["ok"])
        with urllib.request.urlopen(self.base + "/", timeout=5) as response:
            html = response.read().decode("utf-8")
        self.assertIn("ANI-CLI", html)
        with urllib.request.urlopen(self.base + "/manifest.json", timeout=5) as response:
            manifest = json.loads(response.read().decode("utf-8"))
        self.assertEqual(manifest["short_name"], "Ani-CLI")

    def test_home_search_item_play(self):
        status, home = request(self.base + "/api/home")
        self.assertEqual(status, 200)
        self.assertTrue(home.get("rows"))
        status, search = request(self.base + "/api/search?q=nadir")
        self.assertEqual(status, 200)
        self.assertTrue(search.get("results"))
        status, item = request(self.base + "/api/item?source=demo-local&id=station-nadir")
        self.assertEqual(status, 200)
        self.assertTrue(item.get("episodes"))
        status, play = request(
            self.base + "/api/play",
            method="POST",
            payload={"source_id": "demo-local", "item_id": "station-nadir", "episode_id": "1", "mode": "browser"},
        )
        self.assertEqual(status, 200)
        self.assertTrue(play["stream"]["url"])

    def test_concurrent_play_and_progress(self):
        errors = []

        def worker():
            try:
                status, play = request(
                    self.base + "/api/play",
                    method="POST",
                    payload={"source_id": "demo-local", "item_id": "aurore-de-verre", "episode_id": "1", "mode": "browser"},
                )
                if status != 200:
                    errors.append(("play", status, play))
                status, progress = request(
                    self.base + "/api/progress",
                    method="POST",
                    payload={
                        "source_id": "demo-local",
                        "item_id": "aurore-de-verre",
                        "episode_id": "1",
                        "title": "Aurore de verre",
                        "position": 2,
                        "duration": 12,
                    },
                )
                if status != 200:
                    errors.append(("progress", status, progress))
            except Exception as exc:  # noqa: BLE001
                errors.append(("exc", str(exc)))

        threads = [threading.Thread(target=worker) for _ in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(errors, [])

    def test_sources_history_playlists_downloads(self):
        status, sources = request(self.base + "/api/sources")
        self.assertEqual(status, 200)
        self.assertTrue(any(s["id"] == "demo-local" for s in sources["sources"]))
        status, _ = request(self.base + "/api/sources/demo-local/test", method="POST", payload={})
        self.assertEqual(status, 200)
        status, progress = request(
            self.base + "/api/progress",
            method="POST",
            payload={
                "source_id": "demo-local",
                "item_id": "station-nadir",
                "episode_id": "1",
                "title": "Station Nadir",
                "position": 3,
                "duration": 12,
            },
        )
        self.assertEqual(status, 200)
        status, home = request(self.base + "/api/home")
        titles = [row["title"] for row in home.get("rows") or []]
        self.assertIn("Reprendre la lecture", titles)
        status, created = request(self.base + "/api/playlists", method="POST", payload={"name": "Favoris test"})
        self.assertEqual(status, 200)
        pid = created["playlist"]["id"]
        status, _ = request(
            self.base + f"/api/playlists/{pid}/items",
            method="POST",
            payload={"source_id": "demo-local", "item_id": "station-nadir", "title": "Station Nadir"},
        )
        self.assertEqual(status, 200)
        status, download = request(
            self.base + "/api/downloads",
            method="POST",
            payload={"source_id": "demo-local", "item_id": "station-nadir", "episode_id": "1", "wait": True},
        )
        self.assertEqual(status, 200)
        self.assertEqual(download["job"]["status"], "done")


if __name__ == "__main__":
    unittest.main()
