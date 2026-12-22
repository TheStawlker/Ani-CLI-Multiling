from __future__ import annotations

import json
import unittest
from pathlib import Path

from ui.plugins import call_plugin, get_plugin, load_plugins, test_plugin
from ui.tests.helpers import IsolatedEnv

ROOT = Path(__file__).resolve().parents[2]


class PluginTests(unittest.TestCase):
    def setUp(self):
        self.env = IsolatedEnv()
        self.env.apply()

    def tearDown(self):
        self.env.cleanup()

    def test_demo_plugin_loads_and_searches(self):
        plugins = load_plugins(include_disabled=True)
        ids = [p["id"] for p in plugins]
        self.assertIn("demo-local", ids)
        plugin = get_plugin("demo-local")
        home = call_plugin(plugin, "home")
        self.assertTrue(home.get("featured") or home.get("rows"))
        search = call_plugin(plugin, "search", ["verre"])
        titles = [item["title"] for item in search.get("results") or []]
        self.assertTrue(any("verre" in title.lower() or "Aurore" in title for title in titles))
        item = call_plugin(plugin, "items", ["aurore-de-verre"])
        self.assertEqual(item["id"], "aurore-de-verre")
        episodes = call_plugin(plugin, "episodes", ["aurore-de-verre"])
        self.assertGreaterEqual(len(episodes.get("episodes") or []), 1)
        stream = call_plugin(plugin, "stream", ["aurore-de-verre", "1"])
        self.assertTrue(stream.get("url"))

    def test_user_catalog_plugin(self):
        folder = self.env.sources / "nas-films"
        folder.mkdir()
        (folder / "manifest.json").write_text(
            json.dumps(
                {
                    "id": "nas-films",
                    "name": "NAS Films",
                    "type": "catalog",
                    "catalog": "catalog.json",
                    "enabled": True,
                }
            ),
            encoding="utf-8",
        )
        (folder / "catalog.json").write_text(
            json.dumps(
                {
                    "featured": "local-1",
                    "rows": [{"id": "tous", "title": "Tous", "items": ["local-1"]}],
                    "items": [
                        {
                            "id": "local-1",
                            "title": "Film local",
                            "episodes": [{"id": "1", "number": 1, "title": "Film", "stream": {"url": "/tmp/x.mp4"}}],
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )
        plugin = get_plugin("nas-films")
        self.assertEqual(plugin["origin"], "user")
        search = call_plugin(plugin, "search", ["local"])
        self.assertEqual(search["results"][0]["id"], "local-1")

    def test_plugin_contract(self):
        report = test_plugin("demo-local")
        self.assertTrue(report["ok"], report)


if __name__ == "__main__":
    unittest.main()
