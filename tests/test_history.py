import unittest

from ani_cli_ui import history
from tests.helpers import IsolatedEnv


class HistoryTests(unittest.TestCase):
    def test_progress_and_resume(self):
        with IsolatedEnv() as env:
            item = history.update_progress(
                {
                    "site": "franime",
                    "id": "franime:11",
                    "title": "One Piece",
                    "season": "0",
                    "episode": "3",
                    "position": 125.5,
                    "duration": 1400,
                }
            )
            self.assertEqual(item["episode"], "3")
            resume = history.resume_entry("franime", "franime:11", "0")
            self.assertIsNotNone(resume)
            self.assertAlmostEqual(resume["position"], 125.5)
            cont = history.continue_watching()
            self.assertEqual(cont[0]["title"], "One Piece")
            histfile = env.base / "state" / "ani-cli" / "ani-hsts"
            text = histfile.read_text(encoding="utf-8")
            self.assertIn("franime:11@0", text)
            self.assertIn("One Piece", text)

    def test_completed_hidden_from_continue(self):
        with IsolatedEnv():
            history.update_progress(
                {
                    "site": "anidb",
                    "id": "one-piece-1",
                    "title": "One Piece",
                    "episode": "1",
                    "position": 990,
                    "duration": 1000,
                }
            )
            self.assertEqual(history.continue_watching(), [])


if __name__ == "__main__":
    unittest.main()
