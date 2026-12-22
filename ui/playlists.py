"""Playlists locales persistantes (Ma liste et listes personnalisées)."""

from __future__ import annotations

import json
import re
import time
import uuid
from datetime import datetime, timezone
from typing import Any

from ui.paths import atomic_write_json, playlists_path

PLAYLIST_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
DEFAULT_PLAYLISTS = (
    {"id": "ma-liste", "name": "Ma liste", "builtin": True},
    {"id": "films-du-moment", "name": "Films du moment", "builtin": True},
    {"id": "animes-en-cours", "name": "Animes en cours", "builtin": True},
)


class PlaylistError(Exception):
    """Opération de playlist invalide."""


def _now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _empty_store() -> dict[str, Any]:
    playlists = []
    for spec in DEFAULT_PLAYLISTS:
        playlists.append(
            {
                "id": spec["id"],
                "name": spec["name"],
                "builtin": True,
                "items": [],
                "created_at": _now_iso(),
                "updated_at": _now_iso(),
            }
        )
    return {"playlists": playlists}


def load_playlists() -> dict[str, Any]:
    path = playlists_path()
    if not path.is_file():
        data = _empty_store()
        save_playlists(data)
        return data
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise PlaylistError(f"Playlists illisibles : {exc}") from exc
    if not isinstance(data, dict):
        data = _empty_store()
    playlists = data.get("playlists") or []
    if not isinstance(playlists, list):
        playlists = []
    known = {p.get("id") for p in playlists if isinstance(p, dict)}
    changed = False
    for spec in DEFAULT_PLAYLISTS:
        if spec["id"] not in known:
            playlists.insert(
                0 if spec["id"] == "ma-liste" else len(playlists),
                {
                    "id": spec["id"],
                    "name": spec["name"],
                    "builtin": True,
                    "items": [],
                    "created_at": _now_iso(),
                    "updated_at": _now_iso(),
                },
            )
            changed = True
    data["playlists"] = playlists
    if changed:
        save_playlists(data)
    return data


def save_playlists(data: dict[str, Any]) -> None:
    atomic_write_json(playlists_path(), data)


def list_playlists() -> list[dict[str, Any]]:
    return load_playlists().get("playlists") or []


def get_playlist(playlist_id: str) -> dict[str, Any]:
    for playlist in list_playlists():
        if playlist.get("id") == playlist_id:
            return playlist
    raise PlaylistError(f"Playlist introuvable : {playlist_id}")


def _slugify(name: str) -> str:
    raw = name.strip().lower()
    raw = re.sub(r"[^a-z0-9]+", "-", raw).strip("-")
    return raw[:48] or f"liste-{uuid.uuid4().hex[:8]}"


def create_playlist(name: str, playlist_id: str | None = None) -> dict[str, Any]:
    title = (name or "").strip()
    if not title:
        raise PlaylistError("Le nom de la playlist est requis")
    pid = (playlist_id or _slugify(title)).strip()
    if not PLAYLIST_ID_RE.match(pid):
        pid = f"liste-{uuid.uuid4().hex[:8]}"
    data = load_playlists()
    if any(p.get("id") == pid for p in data["playlists"]):
        pid = f"{pid}-{uuid.uuid4().hex[:4]}"
    playlist = {
        "id": pid,
        "name": title,
        "builtin": False,
        "items": [],
        "created_at": _now_iso(),
        "updated_at": _now_iso(),
    }
    data["playlists"].append(playlist)
    save_playlists(data)
    return playlist


def rename_playlist(playlist_id: str, name: str) -> dict[str, Any]:
    title = (name or "").strip()
    if not title:
        raise PlaylistError("Le nom de la playlist est requis")
    data = load_playlists()
    for playlist in data["playlists"]:
        if playlist.get("id") == playlist_id:
            playlist["name"] = title
            playlist["updated_at"] = _now_iso()
            save_playlists(data)
            return playlist
    raise PlaylistError(f"Playlist introuvable : {playlist_id}")


def delete_playlist(playlist_id: str) -> None:
    data = load_playlists()
    target = None
    for playlist in data["playlists"]:
        if playlist.get("id") == playlist_id:
            target = playlist
            break
    if not target:
        raise PlaylistError(f"Playlist introuvable : {playlist_id}")
    if target.get("builtin"):
        raise PlaylistError("Les playlists intégrées ne peuvent pas être supprimées")
    data["playlists"] = [p for p in data["playlists"] if p.get("id") != playlist_id]
    save_playlists(data)


def _item_key(item: dict[str, Any]) -> str:
    return f"{item.get('source_id')}:{item.get('item_id')}"


def add_item(playlist_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    source_id = str(payload.get("source_id") or "").strip()
    item_id = str(payload.get("item_id") or "").strip()
    if not source_id or not item_id:
        raise PlaylistError("source_id et item_id sont requis")
    data = load_playlists()
    for playlist in data["playlists"]:
        if playlist.get("id") != playlist_id:
            continue
        items = playlist.setdefault("items", [])
        key = f"{source_id}:{item_id}"
        if any(_item_key(i) == key for i in items):
            return playlist
        items.append(
            {
                "source_id": source_id,
                "item_id": item_id,
                "title": str(payload.get("title") or item_id),
                "poster": payload.get("poster"),
                "kind": payload.get("kind") or "title",
                "added_at": _now_iso(),
            }
        )
        playlist["updated_at"] = _now_iso()
        save_playlists(data)
        return playlist
    raise PlaylistError(f"Playlist introuvable : {playlist_id}")


def remove_item(playlist_id: str, source_id: str, item_id: str) -> dict[str, Any]:
    data = load_playlists()
    for playlist in data["playlists"]:
        if playlist.get("id") != playlist_id:
            continue
        key = f"{source_id}:{item_id}"
        playlist["items"] = [i for i in playlist.get("items") or [] if _item_key(i) != key]
        playlist["updated_at"] = _now_iso()
        save_playlists(data)
        return playlist
    raise PlaylistError(f"Playlist introuvable : {playlist_id}")


def reorder_items(playlist_id: str, ordered_keys: list[str]) -> dict[str, Any]:
    data = load_playlists()
    for playlist in data["playlists"]:
        if playlist.get("id") != playlist_id:
            continue
        current = {_item_key(i): i for i in playlist.get("items") or []}
        new_items = []
        seen = set()
        for key in ordered_keys:
            if key in current and key not in seen:
                new_items.append(current[key])
                seen.add(key)
        for key, item in current.items():
            if key not in seen:
                new_items.append(item)
        playlist["items"] = new_items
        playlist["updated_at"] = _now_iso()
        save_playlists(data)
        return playlist
    raise PlaylistError(f"Playlist introuvable : {playlist_id}")


def reorder_playlists(ordered_ids: list[str]) -> list[dict[str, Any]]:
    data = load_playlists()
    current = {p.get("id"): p for p in data["playlists"]}
    new_list = []
    seen = set()
    for pid in ordered_ids:
        if pid in current and pid not in seen:
            new_list.append(current[pid])
            seen.add(pid)
    for pid, playlist in current.items():
        if pid not in seen:
            new_list.append(playlist)
    data["playlists"] = new_list
    save_playlists(data)
    return new_list


def home_rows() -> list[dict[str, Any]]:
    rows = []
    for playlist in list_playlists():
        items = playlist.get("items") or []
        if not items:
            continue
        rows.append(
            {
                "id": f"playlist:{playlist['id']}",
                "title": playlist["name"],
                "playlist_id": playlist["id"],
                "items": items,
            }
        )
    return rows


def touch_marker() -> float:
    return time.time()
