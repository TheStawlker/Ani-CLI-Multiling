"""Historique de visionnage local avec position de reprise."""

from __future__ import annotations

import json
import threading
import time
from datetime import datetime, timezone
from typing import Any

from ui.paths import atomic_write_json, history_path

MAX_ENTRIES = 200
COMPLETE_RATIO = 0.92
_LOCK = threading.Lock()


class HistoryError(Exception):
    """Historique illisible ou requête invalide."""


def _now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def entry_key(source_id: str, item_id: str, episode_id: str) -> str:
    return f"{source_id}:{item_id}:{episode_id}"


def load_history() -> dict[str, Any]:
    path = history_path()
    if not path.is_file():
        return {"entries": []}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise HistoryError(f"Historique illisible : {exc}") from exc
    if not isinstance(data, dict):
        return {"entries": []}
    entries = data.get("entries") or []
    if not isinstance(entries, list):
        entries = []
    data["entries"] = entries
    return data


def save_history(data: dict[str, Any]) -> None:
    atomic_write_json(history_path(), data)


def list_entries(limit: int = 50) -> list[dict[str, Any]]:
    entries = load_history().get("entries") or []
    entries = sorted(entries, key=lambda e: e.get("updated_at") or "", reverse=True)
    return entries[: max(1, int(limit))]


def continue_watching(limit: int = 20) -> list[dict[str, Any]]:
    rows = []
    for entry in list_entries(limit=MAX_ENTRIES):
        percent = float(entry.get("percent") or 0)
        position = float(entry.get("position") or 0)
        if entry.get("completed"):
            continue
        if position <= 1 and percent <= 1:
            continue
        rows.append(entry)
        if len(rows) >= limit:
            break
    return rows


def get_progress(source_id: str, item_id: str, episode_id: str) -> dict[str, Any] | None:
    key = entry_key(source_id, item_id, episode_id)
    for entry in load_history().get("entries") or []:
        if entry.get("key") == key:
            return entry
    return None


def upsert_progress(payload: dict[str, Any]) -> dict[str, Any]:
    source_id = str(payload.get("source_id") or "").strip()
    item_id = str(payload.get("item_id") or "").strip()
    episode_id = str(payload.get("episode_id") or "").strip()
    if not source_id or not item_id or not episode_id:
        raise HistoryError("source_id, item_id et episode_id sont requis")

    position = max(0.0, float(payload.get("position") or 0))
    duration = max(0.0, float(payload.get("duration") or 0))
    if duration > 0:
        percent = min(100.0, round((position / duration) * 100, 2))
    else:
        percent = max(0.0, min(100.0, float(payload.get("percent") or 0)))
    completed = bool(payload.get("completed")) or (duration > 0 and (position / duration) >= COMPLETE_RATIO)

    key = entry_key(source_id, item_id, episode_id)
    with _LOCK:
        data = load_history()
        entries = [e for e in data.get("entries") or [] if e.get("key") != key]
        previous = next((e for e in data.get("entries") or [] if e.get("key") == key), {})
        entry = {
            "key": key,
            "source_id": source_id,
            "item_id": item_id,
            "episode_id": episode_id,
            "title": str(payload.get("title") or previous.get("title") or item_id),
            "episode_title": str(payload.get("episode_title") or previous.get("episode_title") or episode_id),
            "poster": payload.get("poster") if payload.get("poster") is not None else previous.get("poster"),
            "backdrop": payload.get("backdrop") if payload.get("backdrop") is not None else previous.get("backdrop"),
            "position": round(position, 3),
            "duration": round(duration, 3),
            "percent": percent,
            "completed": completed,
            "updated_at": _now_iso(),
            "updated_ts": time.time(),
        }
        entries.insert(0, entry)
        data["entries"] = entries[:MAX_ENTRIES]
        save_history(data)
        return entry


def clear_history() -> None:
    save_history({"entries": []})
