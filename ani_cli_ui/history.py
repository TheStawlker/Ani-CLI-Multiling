"""Historique de visionnage avec reprise au timestamp."""

from __future__ import annotations

import time
from pathlib import Path

from .errors import UiError
from .paths import ani_cli_hist_dir, ui_data_dir
from .store import read_json, write_json


def _ui_history_path() -> Path:
    return ui_data_dir() / "history.json"


def _cli_histfile() -> Path:
    return ani_cli_hist_dir() / "ani-hsts"


def load_ui_history() -> list[dict]:
    data = read_json(_ui_history_path(), {"items": []})
    items = data.get("items") if isinstance(data, dict) else data
    if not isinstance(items, list):
        return []
    return items


def save_ui_history(items: list[dict]) -> None:
    write_json(_ui_history_path(), {"items": items})


def _key(item: dict) -> str:
    return f"{item.get('site','')}|{item.get('id','')}|{item.get('season','')}"


def sync_from_cli(cli_items: list[dict] | None = None) -> list[dict]:
    items = load_ui_history()
    known = {_key(item) for item in items}
    source = cli_items
    if source is None:
        source = []
        histfile = _cli_histfile()
        if histfile.is_file():
            for line in histfile.read_text(encoding="utf-8", errors="replace").splitlines():
                parts = line.split("\t")
                if len(parts) < 3:
                    continue
                anime_id = parts[1]
                site = "anidb"
                season = ""
                if anime_id.startswith("sama:"):
                    site = "sama"
                    season = anime_id.split("@")[-1] if "@" in anime_id else ""
                elif anime_id.startswith("franime:"):
                    site = "franime"
                    season = anime_id.split("@")[-1] if "@" in anime_id else ""
                elif anime_id.startswith("aniworld:"):
                    site = "aniworld"
                    season = anime_id.split("@")[-1] if "@" in anime_id else ""
                source.append(
                    {
                        "episode": parts[0],
                        "id": anime_id,
                        "title": parts[2],
                        "site": site,
                        "season": season,
                    }
                )
    for entry in source:
        stub = {
            "site": entry.get("site") or "anidb",
            "id": entry.get("id"),
            "season": entry.get("season") or "",
            "title": entry.get("title") or entry.get("id"),
            "episode": str(entry.get("episode") or "1"),
            "position": float(entry.get("position") or 0),
            "duration": float(entry.get("duration") or 0),
            "updated_at": float(entry.get("updated_at") or 0),
        }
        if _key(stub) not in known:
            items.append(stub)
            known.add(_key(stub))
    items.sort(key=lambda row: float(row.get("updated_at") or 0), reverse=True)
    save_ui_history(items)
    return items


def update_progress(payload: dict) -> dict:
    required = ("site", "id", "title", "episode")
    missing = [field for field in required if not str(payload.get(field) or "").strip()]
    if missing:
        raise UiError("Champs d'historique manquants : " + ", ".join(missing))
    try:
        position = max(0.0, float(payload.get("position") or 0))
        duration = max(0.0, float(payload.get("duration") or 0))
    except (TypeError, ValueError) as exc:
        raise UiError("La position de lecture doit être un nombre.") from exc

    item = {
        "site": str(payload["site"]).strip(),
        "id": str(payload["id"]).strip(),
        "season": str(payload.get("season") or "").strip(),
        "title": str(payload["title"]).strip(),
        "episode": str(payload["episode"]).strip(),
        "position": position,
        "duration": duration,
        "updated_at": time.time(),
        "mode": payload.get("mode") or "",
    }
    items = [row for row in load_ui_history() if _key(row) != _key(item)]
    items.insert(0, item)
    save_ui_history(items[:200])
    _write_cli_history(item)
    return item


def resume_entry(site: str, anime_id: str, season: str = "") -> dict | None:
    probe = {"site": site, "id": anime_id, "season": season}
    for item in load_ui_history():
        if _key(item) == _key(probe):
            return item
        # tolérer les ids préfixés / suffixés de saison
        if item.get("site") == site and (
            item.get("id") == anime_id
            or str(item.get("id") or "").startswith(anime_id)
            or anime_id.startswith(str(item.get("id") or ""))
        ):
            if not season or str(item.get("season") or "") == str(season):
                return item
    return None


def continue_watching(limit: int = 20) -> list[dict]:
    items = sync_from_cli()
    visible = []
    for item in items:
        duration = float(item.get("duration") or 0)
        position = float(item.get("position") or 0)
        if duration and position >= duration - 15:
            continue
        visible.append(item)
        if len(visible) >= limit:
            break
    return visible


def _write_cli_history(item: dict) -> None:
    hist_dir = ani_cli_hist_dir()
    hist_dir.mkdir(parents=True, exist_ok=True)
    histfile = _cli_histfile()
    anime_id = item["id"]
    site = item.get("site")
    season = item.get("season") or ""
    if site == "sama" and not str(anime_id).startswith("sama:"):
        anime_id = f"sama:{anime_id}"
    if site == "franime" and not str(anime_id).startswith("franime:"):
        anime_id = f"franime:{anime_id}"
    if site == "aniworld" and not str(anime_id).startswith("aniworld:"):
        anime_id = f"aniworld:{anime_id}"
    if season and "@" not in str(anime_id) and site in {"sama", "franime", "aniworld"}:
        anime_id = f"{anime_id}@{season}"
    lines = []
    if histfile.is_file():
        lines = histfile.read_text(encoding="utf-8", errors="replace").splitlines()
    replaced = False
    new_line = f"{item['episode']}\t{anime_id}\t{item['title']}"
    out = []
    for line in lines:
        parts = line.split("\t")
        if len(parts) >= 2 and parts[1] == anime_id:
            out.append(new_line)
            replaced = True
        elif line.strip():
            out.append(line)
    if not replaced:
        out.append(new_line)
    histfile.write_text("\n".join(out) + "\n", encoding="utf-8")


def clear_history() -> None:
    save_ui_history([])
    histfile = _cli_histfile()
    if histfile.exists():
        histfile.write_text("", encoding="utf-8")
