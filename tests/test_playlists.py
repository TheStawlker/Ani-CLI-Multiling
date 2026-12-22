import unittest

from ani_cli_ui.errors import UiError
from ani_cli_ui import playlists
from tests.helpers import IsolatedEnv


class PlaylistTests(unittest.TestCase):
    def test_default_list_and_crud(self):
        with IsolatedEnv():
            items = playlists.list_playlists()
            self.assertEqual(items[0]["id"], "ma-liste")
            created = playlists.create_playlist("Shonen")
            playlists.add_item("ma-liste", {"site": "franime", "id": "franime:11", "title": "One Piece"})
            playlists.add_item(created["id"], {"site": "sama", "id": "sama:naruto", "title": "Naruto"})
            renamed = playlists.rename_playlist(created["id"], "Nekketsu")
            self.assertEqual(renamed["name"], "Nekketsu")
            order = [created["id"], "ma-liste"]
            reordered = playlists.reorder_playlists(order)
            self.assertEqual(reordered[0]["id"], created["id"])
            playlists.remove_item("ma-liste", {"site": "franime", "id": "franime:11", "season": ""})
            self.assertEqual(playlists.get_playlist("ma-liste")["items"], [])
            playlists.delete_playlist(created["id"])
            with self.assertRaises(UiError):
                playlists.delete_playlist("ma-liste")


if __name__ == "__main__":
    unittest.main()
