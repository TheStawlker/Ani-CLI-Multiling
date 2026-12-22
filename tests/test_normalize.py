import unittest

from ani_cli_ui.errors import UiError
from ani_cli_ui.normalize import normalize_source_id


class NormalizeTests(unittest.TestCase):
    def test_lowercase_accents_spaces(self):
        self.assertEqual(normalize_source_id("  Catalogue Été  "), "catalogue-ete")

    def test_fallback_to_display_name(self):
        self.assertEqual(normalize_source_id("", "Ma Source FR"), "ma-source-fr")

    def test_reserved_builtin(self):
        with self.assertRaises(UiError) as ctx:
            normalize_source_id("franime", "FRAnime")
        self.assertIn("réservé", ctx.exception.message)

    def test_missing_name(self):
        with self.assertRaises(UiError):
            normalize_source_id("", "")


if __name__ == "__main__":
    unittest.main()
