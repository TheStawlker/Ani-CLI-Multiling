import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from ani_cli_ui import downloads
from tests.helpers import IsolatedEnv


class FileHandler(BaseHTTPRequestHandler):
    payload = b"fake-mp4-bytes-for-download-test"

    def log_message(self, *args):
        return

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "video/mp4")
        self.send_header("Content-Length", str(len(self.payload)))
        self.end_headers()
        self.wfile.write(self.payload)


class DownloadTests(unittest.TestCase):
    def setUp(self):
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), FileHandler)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}/ep.mp4"

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()

    def test_download_progress_and_offline_file(self):
        with IsolatedEnv() as env:
            job = downloads.start_download(
                {"url": self.url, "title": "One Piece", "episode": "1", "site": "anidb"}
            )
            self.assertIn(job["tool"], {"curl", "ffmpeg", "yt-dlp"})
            deadline = time.time() + 15
            current = job
            while time.time() < deadline:
                current = downloads.get_download(job["id"])
                if current["status"] in {"done", "error"}:
                    break
                time.sleep(0.1)
            self.assertEqual(current["status"], "done", current)
            self.assertEqual(current["progress"], 100)
            path = downloads.local_file_for(job["id"])
            self.assertTrue(path.is_file())
            self.assertGreater(path.stat().st_size, 0)
            self.assertTrue(str(path).startswith(str(env.base / "downloads")))


if __name__ == "__main__":
    unittest.main()
