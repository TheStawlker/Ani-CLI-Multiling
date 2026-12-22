#!/usr/bin/env python3
"""Adaptateur de démonstration : lit catalog.json et expose le contrat search/items/episodes/stream."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(os.environ.get("ANI_SOURCE_DIR") or Path(__file__).resolve().parent)
CATALOG = ROOT / "catalog.json"


def load_catalog() -> dict:
    return json.loads(CATALOG.read_text(encoding="utf-8"))


def items_index(catalog: dict) -> dict:
    return {str(item["id"]): item for item in catalog.get("items") or [] if item.get("id")}


def emit(payload: dict) -> None:
    sys.stdout.write(json.dumps(payload, ensure_ascii=False))
    sys.stdout.write("\n")


def fail(message: str) -> None:
    sys.stderr.write(message + "\n")
    raise SystemExit(1)


def cmd_home() -> None:
    catalog = load_catalog()
    index = items_index(catalog)
    rows = []
    for row in catalog.get("rows") or []:
        rows.append(
            {
                "id": row.get("id"),
                "title": row.get("title"),
                "items": [index[i] for i in row.get("items") or [] if i in index],
            }
        )
    featured = index.get(str(catalog.get("featured") or ""), None)
    emit({"featured": featured, "rows": rows, "items": list(index.values())})


def cmd_search(query: str) -> None:
    needle = (query or "").strip().lower()
    results = []
    for item in load_catalog().get("items") or []:
        blob = " ".join(
            [str(item.get("title") or ""), str(item.get("synopsis") or ""), " ".join(item.get("genres") or [])]
        ).lower()
        if not needle or needle in blob:
            results.append(item)
    emit({"results": results})


def cmd_items(item_id: str) -> None:
    item = items_index(load_catalog()).get(item_id)
    if not item:
        fail(f"Titre introuvable : {item_id}")
    emit(item)


def cmd_episodes(item_id: str) -> None:
    item = items_index(load_catalog()).get(item_id)
    if not item:
        fail(f"Titre introuvable : {item_id}")
    emit({"item_id": item_id, "episodes": item.get("episodes") or []})


def cmd_stream(item_id: str, episode_id: str) -> None:
    item = items_index(load_catalog()).get(item_id)
    if not item:
        fail(f"Titre introuvable : {item_id}")
    for episode in item.get("episodes") or []:
        if str(episode.get("id")) == str(episode_id) or str(episode.get("number")) == str(episode_id):
            emit(
                {
                    "url": "/plugin-media/demo-local/demo.mp4",
                    "type": "mp4",
                    "title": f"{item.get('title')} — {episode.get('title') or episode.get('id')}",
                    "demo": True,
                }
            )
            return
    fail(f"Épisode introuvable : {episode_id}")


def cmd_open(item_id: str, episode_id: str) -> None:
    cmd_stream(item_id, episode_id)


def cmd_health() -> None:
    emit({"ok": CATALOG.is_file(), "local": True})


def main(argv: list[str]) -> None:
    if len(argv) < 2:
        fail("Usage: adapter.py <home|search|items|episodes|stream|open|health> [args...]")
    action = argv[1]
    args = argv[2:]
    if action == "home":
        cmd_home()
    elif action == "search":
        cmd_search(args[0] if args else "")
    elif action == "items":
        if not args:
            fail("items requiert un identifiant")
        cmd_items(args[0])
    elif action == "episodes":
        if not args:
            fail("episodes requiert un identifiant")
        cmd_episodes(args[0])
    elif action == "stream":
        if len(args) < 2:
            fail("stream requiert item_id et episode_id")
        cmd_stream(args[0], args[1])
    elif action == "open":
        if len(args) < 2:
            fail("open requiert item_id et episode_id")
        cmd_open(args[0], args[1])
    elif action == "health":
        cmd_health()
    else:
        fail(f"Action inconnue : {action}")


if __name__ == "__main__":
    main(sys.argv)
