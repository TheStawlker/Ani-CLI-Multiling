import json
import threading
import unittest
from http.client import HTTPConnection
from pathlib import Path

from ani_cli_ui.server import AppState, bind_with_fallback
from tests.helpers import ROOT, IsolatedEnv

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "fake-ani-cli"


class HttpTests(unittest.TestCase):
    def setUp(self):
        self.env = IsolatedEnv()
        self.env.__enter__()
        self.state = AppState(ROOT, FIXTURE)
        self.httpd, self.port, _ = bind_with_fallback("127.0.0.1", 8765, self.state)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.env.__exit__(None, None, None)

    def request(self, method, path, body=None):
        conn = HTTPConnection("127.0.0.1", self.port, timeout=10)
        payload = None
        headers = {}
        if body is not None:
            payload = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        conn.request(method, path, body=payload, headers=headers)
        response = conn.getresponse()
        raw = response.read()
        conn.close()
        data = json.loads(raw.decode("utf-8")) if raw and response.getheader("Content-Type", "").startswith("application/json") else raw
        return response.status, data

    def test_home_and_static(self):
        status, data = self.request("GET", "/api/health")
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])
        status, home = self.request("GET", "/api/home")
        self.assertEqual(status, 200)
        self.assertIn("continue", home)
        self.assertIn("playlists", home)
        self.assertIn("downloads", home)
        self.assertIn("sources", home)
        conn = HTTPConnection("127.0.0.1", self.port, timeout=10)
        conn.request("GET", "/")
        response = conn.getresponse()
        html = response.read().decode("utf-8")
        conn.close()
        self.assertEqual(response.status, 200)
        self.assertIn("ANI-CLI", html)
        conn = HTTPConnection("127.0.0.1", self.port, timeout=10)
        conn.request("GET", "/static/app.js")
        js_response = conn.getresponse()
        js = js_response.read().decode("utf-8")
        conn.close()
        self.assertEqual(js_response.status, 200)
        self.assertIn("Reprendre la lecture", js)
        self.assertIn("Playlists / Ma liste", js)
        self.assertIn("Sources actives", js)

    def test_search_episodes_stream_via_bridge(self):
        status, data = self.request("GET", "/api/search?site=anidb&q=one%20piece")
        self.assertEqual(status, 200, data)
        self.assertEqual(data["results"][0]["title"], "One Piece")
        status, episodes = self.request("GET", "/api/episodes?site=anidb&id=one-piece-1")
        self.assertEqual(episodes["episodes"], ["1", "2"])
        status, stream = self.request("GET", "/api/stream?site=anidb&id=one-piece-1&episode=1")
        self.assertEqual(stream["url"], "https://cdn.test/video.mp4")

    def test_playlist_history_custom_and_errors(self):
        status, created = self.request("POST", "/api/playlists", {"name": "Soirée"})
        self.assertEqual(status, 200)
        self.assertEqual(created["playlist"]["name"], "Soirée")
        status, progress = self.request(
            "POST",
            "/api/history/progress",
            {"site": "anidb", "id": "one-piece-1", "title": "One Piece", "episode": "1", "position": 12, "duration": 100},
        )
        self.assertEqual(status, 200)
        self.assertEqual(progress["item"]["position"], 12)
        status, source = self.request("POST", "/api/sources/custom", {"name": "Source Été"})
        self.assertEqual(status, 200, source)
        self.assertEqual(source["source"]["id"], "source-ete")
        status, err = self.request("POST", "/api/sources/custom", {"name": ""})
        self.assertGreaterEqual(status, 400)
        self.assertIn("error", err)
        status, missing = self.request("GET", "/api/search?site=anidb&q=")
        self.assertGreaterEqual(status, 400)
        self.assertTrue(missing["error"])
        status, unknown = self.request("GET", "/api/search?site=source-inexistante&q=test")
        self.assertGreaterEqual(status, 400)
        self.assertTrue(unknown["error"])

    def test_port_fallback(self):
        httpd2, port2, switched = bind_with_fallback("127.0.0.1", self.port, self.state)
        try:
            self.assertTrue(switched)
            self.assertNotEqual(port2, self.port)
        finally:
            httpd2.server_close()


if __name__ == "__main__":
    unittest.main()
