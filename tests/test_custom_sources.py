import unittest

from ani_cli_ui import custom_sources
from ani_cli_ui.errors import UiError
from tests.helpers import ROOT, IsolatedEnv


class CustomSourceTests(unittest.TestCase):
    def test_create_normalizes_and_runs(self):
        with IsolatedEnv():
            created = custom_sources.create_custom_source(
                ROOT,
                {
                    "name": "Catalogue Été",
                    "id": "",
                    "homepage": "https://exemple.test/",
                    "script": """#!/bin/sh
case "$1" in
  search) printf "demo-1\\tTitre Démo\\n" ;;
  seasons) printf "s1\\tSaison 1\\n" ;;
  episodes) printf "1\\n2\\n" ;;
  stream) printf "https://cdn.test/demo.mp4\\n" ;;
esac
""",
                },
            )
            self.assertEqual(created["id"], "catalogue-ete")
            results = custom_sources.plugin_search(created, "demo")
            self.assertEqual(results[0]["title"], "Titre Démo")
            stream = custom_sources.plugin_stream(created, "demo-1", "1")
            self.assertEqual(stream["url"], "https://cdn.test/demo.mp4")

    def test_duplicate_and_bad_url(self):
        with IsolatedEnv():
            custom_sources.create_custom_source(ROOT, {"name": "Demo Source"})
            with self.assertRaises(UiError):
                custom_sources.create_custom_source(ROOT, {"name": "Demo Source"})
            with self.assertRaises(UiError):
                custom_sources.create_custom_source(ROOT, {"name": "Autre", "homepage": "ftp://x"})


if __name__ == "__main__":
    unittest.main()
