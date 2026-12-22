"""Playlists locales : Ma liste + listes personnalisées."""

from __future__ import annotations

import time
import uuid

from .errors import UiError
from .paths import ui_data_dir
from .store import read_json, write_json

DEFAULT_ID = "ma-liste"


def _path():
    return ui_data_dir() / "playlists.json"


def _default_state() -> dict:
    return {
        "playlists": [
            {
                "id": DEFAULT_ID,
                "name": "Ma liste",
                "builtin": True,
                "items": [],
                "updated_at": time.time(),
            }
        ]
    }


def load_state() -> dict:
    state = read_json(_path(), None)
    if not isinstance(state, dict) or not isinstance(state.get("playlists"), list):
        state = _default_state()
        save_state(state)
        return state
    ids = {p.get("id") for p in state["playlists"]}
    if DEFAULT_ID not in ids:
        state["playlists"].insert(0, _default_state()["playlists"][0])
        save_state(state)
    return state


def save_state(state: dict) -> None:
    write_json(_path(), state)


def list_playlists() -> list[dict]:
    return load_state()["playlists"]


def get_playlist(playlist_id: str) -> dict:
    for playlist in list_playlists():
        if playlist.get("id") == playlist_id:
            return playlist
    raise UiError(f"Playlist introuvable : {playlist_id}", status=404)


def create_playlist(name: str) -> dict:
    name = (name or "").strip()
    if not name:
        raise UiError("Donnez un nom à la playlist.")
    state = load_state()
    playlist = {
        "id": uuid.uuid4().hex[:10],
        "name": name,
        "builtin": False,
        "items": [],
        "updated_at": time.time(),
    }
    state["playlists"].append(playlist)
    save_state(state)
    return playlist


def rename_playlist(playlist_id: str, name: str) -> dict:
    name = (name or "").strip()
    if not name:
        raise UiError("Le nouveau nom de playlist est vide.")
    state = load_state()
    for playlist in state["playlists"]:
        if playlist.get("id") == playlist_id:
            playlist["name"] = name
            playlist["updated_at"] = time.time()
            save_state(state)
            return playlist
    raise UiError(f"Playlist introuvable : {playlist_id}", status=404)


def delete_playlist(playlist_id: str) -> None:
    if playlist_id == DEFAULT_ID:
        raise UiError("La playlist « Ma liste » ne peut pas être supprimée.")
    state = load_state()
    before = len(state["playlists"])
    state["playlists"] = [p for p in state["playlists"] if p.get("id") != playlist_id]
    if len(state["playlists"]) == before:
        raise UiError(f"Playlist introuvable : {playlist_id}", status=404)
    save_state(state)


def reorder_playlists(order: list[str]) -> list[dict]:
    if not isinstance(order, list) or not order:
        raise UiError("Indiquez le nouvel ordre des playlists.")
    state = load_state()
    by_id = {p["id"]: p for p in state["playlists"]}
    missing = [pid for pid in order if pid not in by_id]
    if missing:
        raise UiError("Playlists inconnues dans le nouvel ordre : " + ", ".join(missing))
    leftover = [p for p in state["playlists"] if p["id"] not in order]
    state["playlists"] = [by_id[pid] for pid in order] + leftover
    save_state(state)
    return state["playlists"]


def _item_key(item: dict) -> str:
    return f"{item.get('site')}|{item.get('id')}|{item.get('season','')}"


def add_item(playlist_id: str, item: dict) -> dict:
    if not item.get("id") or not item.get("title"):
        raise UiError("Impossible d'ajouter un titre incomplet à la playlist.")
    state = load_state()
    for playlist in state["playlists"]:
        if playlist.get("id") != playlist_id:
            continue
        entry = {
            "site": item.get("site") or "anidb",
            "id": item["id"],
            "title": item["title"],
            "season": item.get("season") or "",
            "added_at": time.time(),
        }
        playlist["items"] = [row for row in playlist.get("items") or [] if _item_key(row) != _item_key(entry)]
        playlist["items"].append(entry)
        playlist["updated_at"] = time.time()
        save_state(state)
        return playlist
    raise UiError(f"Playlist introuvable : {playlist_id}", status=404)


def remove_item(playlist_id: str, item: dict) -> dict:
    state = load_state()
    for playlist in state["playlists"]:
        if playlist.get("id") != playlist_id:
            continue
        before = len(playlist.get("items") or [])
        playlist["items"] = [row for row in playlist.get("items") or [] if _item_key(row) != _item_key(item)]
        if len(playlist["items"]) == before:
            raise UiError("Ce titre n'est pas dans la playlist.")
        playlist["updated_at"] = time.time()
        save_state(state)
        return playlist
    raise UiError(f"Playlist introuvable : {playlist_id}", status=404)


def reorder_items(playlist_id: str, keys: list[str]) -> dict:
    state = load_state()
    for playlist in state["playlists"]:
        if playlist.get("id") != playlist_id:
            continue
        by_key = {_item_key(item): item for item in playlist.get("items") or []}
        ordered = [by_key[key] for key in keys if key in by_key]
        leftover = [item for item in playlist.get("items") or [] if _item_key(item) not in keys]
        playlist["items"] = ordered + leftover
        playlist["updated_at"] = time.time()
        save_state(state)
        return playlist
    raise UiError(f"Playlist introuvable : {playlist_id}", status=404)
