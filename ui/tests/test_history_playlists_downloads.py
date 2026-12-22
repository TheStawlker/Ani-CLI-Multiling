from __future__ import annotations

import time
import unittest
from pathlib import Path

from ui.downloads import MANAGER, download_dir
from ui.history import continue_watching, get_progress, upsert_progress
from ui.playlists import (
    add_item,
    create_playlist,
    get_playlist,
    list_playlists,
    remove_item,
    rename_playlist,
    reorder_items,
)
from ui.tests.helpers import IsolatedEnv

ROOT = Path(__file__).resolve().parents[2]


class HistoryPlaylistDownloadTests(unittest.TestCase):
    def setUp(self):
        self.env = IsolatedEnv()
        self.env.apply()

    def tearDown(self):
        self.env.cleanup()

    def test_history_resume_progress(self):
        entry = upsert_progress(
            {
                "source_id": "demo-local",
                "item_id": "aurore-de-verre",
                "episode_id": "1",
                "title": "Aurore de verre",
                "episode_title": "La fêlure",
                "position": 4.2,
                "duration": 12,
            }
        )
        self.assertAlmostEqual(entry["percent"], 35.0, places=1)
        saved = get_progress("demo-local", "aurore-de-verre", "1")
        self.assertIsNotNone(saved)
        self.assertEqual(saved["position"], 4.2)
        rows = continue_watching()
        self.assertEqual(rows[0]["item_id"], "aurore-de-verre")

    def test_completed_title_leaves_continue_row(self):
        upsert_progress(
            {
                "source_id": "demo-local",
                "item_id": "dernier-phare",
                "episode_id": "1",
                "title": "Le Dernier phare",
                "position": 11.5,
                "duration": 12,
            }
        )
        ids = [row["item_id"] for row in continue_watching()]
        self.assertNotIn("dernier-phare", ids)

    def test_playlists_crud_and_reorder(self):
        names = [p["name"] for p in list_playlists()]
        self.assertIn("Ma liste", names)
        created = create_playlist("Week-end")
        rename_playlist(created["id"], "Soirée")
        add_item(created["id"], {"source_id": "demo-local", "item_id": "aurore-de-verre", "title": "Aurore de verre"})
        add_item(created["id"], {"source_id": "demo-local", "item_id": "cartographes", "title": "Les Cartographes"})
        reorder_items(created["id"], ["demo-local:cartographes", "demo-local:aurore-de-verre"])
        playlist = get_playlist(created["id"])
        self.assertEqual(playlist["name"], "Soirée")
        self.assertEqual(playlist["items"][0]["item_id"], "cartographes")
        remove_item(created["id"], "demo-local", "cartographes")
        playlist = get_playlist(created["id"])
        self.assertEqual(len(playlist["items"]), 1)

    def test_download_local_demo_copy(self):
        demo = ROOT / "sources.d" / "demo-local" / "demo.mp4"
        if not demo.is_file():
            self.skipTest("média de démo absent")
        job = MANAGER.start(
            source_id="demo-local",
            item_id="aurore-de-verre",
            episode_id="1",
            url="/plugin-media/demo-local/demo.mp4",
            title="Aurore de verre — La fêlure",
            background=False,
        )
        self.assertEqual(job["status"], "done")
        dest = Path(job["path"])
        self.assertTrue(dest.is_file())
        self.assertGreater(dest.stat().st_size, 0)
        self.assertTrue(str(dest).startswith(str(download_dir())))


if __name__ == "__main__":
    unittest.main()
