import os
import stat
import unittest
from pathlib import Path

from ani_cli_ui.bridge import AniCliBridge, extract_library, find_ani_cli
from ani_cli_ui.errors import UiError
from tests.helpers import ROOT, IsolatedEnv

FIXTURES = Path(__file__).resolve().parent / "fixtures"


class BridgeTests(unittest.TestCase):
    def test_real_ani_cli_library_exposes_sources(self):
        ani_cli = find_ani_cli(project_root=ROOT)
        text = ani_cli.read_text(encoding="utf-8")
        library = extract_library(text)
        for name in (
            "anidb_search",
            "sama_search",
            "franime_search",
            "aw_search",
            "get_video_link_franime",
            "get_video_link_sama",
            "extract_video_url",
            "update_history",
        ):
            self.assertIn(f"{name}()", library)
        self.assertNotIn("\n# MAIN\n", library)
        # le script CLI original reste intact
        self.assertIn("Usage:", text)
        self.assertTrue(os.access(ani_cli, os.X_OK))

    def test_fixture_bridge_search_and_stream(self):
        with IsolatedEnv():
            fake = FIXTURES / "fake-ani-cli"
            fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
            bridge = AniCliBridge(fake)
            results = bridge.search("anidb", "one piece")
            self.assertEqual(results[0]["title"], "One Piece")
            self.assertEqual(bridge.episodes("anidb", "one-piece-1"), ["1", "2"])
            stream = bridge.stream("anidb", "one-piece-1", "1")
            self.assertEqual(stream["url"], "https://cdn.test/video.mp4")

    def test_real_parsers_via_fake_curl(self):
        with IsolatedEnv() as env:
            curl_dir = env.base / "bin"
            curl_dir.mkdir()
            wrapper = curl_dir / "curl"
            wrapper.write_text(
                "#!/bin/sh\nexec python3 '%s' \"$@\"\n" % (FIXTURES / "fake_curl.py"),
                encoding="utf-8",
            )
            wrapper.chmod(wrapper.stat().st_mode | stat.S_IEXEC)
            os.environ["PATH"] = str(curl_dir) + os.pathsep + os.environ.get("PATH", "")
            os.environ["ANI_CLI_UI_CURL"] = str(wrapper)
            bridge = AniCliBridge(ROOT / "ani-cli")
            anidb = bridge.search("anidb", "one piece")
            self.assertTrue(any(item["id"] == "one-piece-1" for item in anidb), anidb)
            sama = bridge.search("sama", "one piece")
            self.assertTrue(any("one-piece" in item["id"] for item in sama), sama)
            franime = bridge.search("franime", "One Piece")
            self.assertTrue(any(item["title"] == "One Piece" for item in franime), franime)
            aniworld = bridge.search("aniworld", "one piece")
            self.assertTrue(any("one-piece" in item["id"] for item in aniworld), aniworld)

    def test_unknown_site(self):
        with IsolatedEnv():
            bridge = AniCliBridge(FIXTURES / "fake-ani-cli")
            with self.assertRaises(UiError):
                bridge.search("inconnu", "test")


if __name__ == "__main__":
    unittest.main()
