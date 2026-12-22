"""Plugins de sources custom dans sources.d/."""

from __future__ import annotations

import json
import os
import stat
import subprocess
from pathlib import Path

from .errors import UiError
from .normalize import BUILTIN_IDS, normalize_source_id
from .paths import sources_dirs, ui_data_dir

PLUGIN_TEMPLATE = """#!/bin/sh
# Plugin de source custom pour ani-cli-ui
# Commandes: search <query> | seasons <id> | episodes <id> <season> | stream <id> <season> <ep> <mode>
cmd="$1"
shift || true
case "$cmd" in
    search)
        # printf "id\\tTitre\\n"
        ;;
    seasons)
        # printf "saison-1\\tSaison 1\\n"
        ;;
    episodes)
        # printf "1\\n2\\n"
        ;;
    stream)
        # printf "https://exemple.test/episode.mp4\\n"
        ;;
    ping)
        printf "ok\\n"
        ;;
    *)
        printf "Commande inconnue: %s\\n" "$cmd" >&2
        exit 1
        ;;
esac
"""


def _iter_plugin_dirs(project_root: Path) -> list[Path]:
    found = []
    seen = set()
    for root in sources_dirs(project_root):
        if not root.is_dir():
            continue
        for child in sorted(root.iterdir()):
            if child.name.startswith("."):
                continue
            if child.is_dir() and child.name not in seen:
                found.append(child)
                seen.add(child.name)
    return found


def load_plugin(directory: Path) -> dict:
    meta_path = directory / "source.json"
    if not meta_path.is_file():
        raise UiError(f"Le plugin {directory.name} n'a pas de fichier source.json.")
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise UiError(f"source.json invalide pour {directory.name} : {exc}") from exc
    plugin_id = normalize_source_id(meta.get("id") or directory.name, meta.get("name"))
    command = meta.get("command") or "./plugin.sh"
    command_path = (directory / command).resolve() if not os.path.isabs(command) else Path(command)
    return {
        "id": plugin_id,
        "name": meta.get("name") or plugin_id,
        "kind": "custom",
        "homepage": meta.get("homepage") or "",
        "fallbacks": meta.get("fallbacks") or [],
        "command": str(command_path),
        "directory": str(directory),
        "enabled": bool(meta.get("enabled", True)),
    }


def list_custom_sources(project_root: Path) -> list[dict]:
    sources = []
    for directory in _iter_plugin_dirs(project_root):
        try:
            sources.append(load_plugin(directory))
        except UiError as exc:
            sources.append(
                {
                    "id": directory.name,
                    "name": directory.name,
                    "kind": "custom",
                    "enabled": False,
                    "error": exc.message,
                    "directory": str(directory),
                }
            )
    return sources


def get_custom_source(project_root: Path, source_id: str) -> dict:
    for source in list_custom_sources(project_root):
        if source.get("id") == source_id:
            if source.get("error"):
                raise UiError(source["error"])
            return source
    raise UiError(f"Source custom introuvable : {source_id}", status=404)


def create_custom_source(project_root: Path, payload: dict) -> dict:
    name = (payload.get("name") or "").strip()
    if not name:
        raise UiError("Le nom affiché de la source est obligatoire.")
    source_id = normalize_source_id(payload.get("id"), name)
    if source_id in BUILTIN_IDS:
        raise UiError(f"L'identifiant « {source_id} » est réservé.")
    homepage = (payload.get("homepage") or "").strip()
    if homepage and not homepage.startswith(("http://", "https://")):
        raise UiError("L'URL de la source doit commencer par http:// ou https://.")
    fallbacks = payload.get("fallbacks") or []
    if isinstance(fallbacks, str):
        fallbacks = [line.strip() for line in fallbacks.splitlines() if line.strip()]
    for url in fallbacks:
        if not str(url).startswith(("http://", "https://")):
            raise UiError(f"URL de secours invalide : {url}")

    dest_root = ui_data_dir() / "sources.d"
    dest_root.mkdir(parents=True, exist_ok=True)
    directory = dest_root / source_id
    if directory.exists():
        raise UiError(f"Une source custom « {source_id} » existe déjà.")
    directory.mkdir(parents=True)
    command_name = "plugin.sh"
    script = payload.get("script") or PLUGIN_TEMPLATE
    plugin_path = directory / command_name
    plugin_path.write_text(script, encoding="utf-8")
    plugin_path.chmod(plugin_path.stat().st_mode | stat.S_IEXEC)
    meta = {
        "id": source_id,
        "name": name,
        "homepage": homepage,
        "fallbacks": fallbacks,
        "command": "./plugin.sh",
        "enabled": True,
    }
    (directory / "source.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return load_plugin(directory)


def run_plugin(source: dict, command: str, *args: str, timeout: int = 60) -> str:
    executable = Path(source["command"])
    if not executable.is_file():
        raise UiError(f"Le plugin {source['id']} n'a pas de commande exécutable.")
    try:
        proc = subprocess.run(
            [str(executable), command, *args],
            text=True,
            capture_output=True,
            timeout=timeout,
            cwd=source.get("directory") or None,
        )
    except subprocess.TimeoutExpired as exc:
        raise UiError(f"Le plugin {source['id']} a dépassé le délai imparti.", status=504) from exc
    except OSError as exc:
        raise UiError(f"Impossible d'exécuter le plugin {source['id']} : {exc}") from exc
    if proc.returncode != 0:
        message = (proc.stderr or proc.stdout or "échec sans message").strip()
        raise UiError(f"Plugin {source['name']} : {message.splitlines()[-1]}", status=502, details=message)
    return proc.stdout


def plugin_search(source: dict, query: str) -> list[dict]:
    if not query.strip():
        raise UiError("Saisissez un titre à rechercher.")
    out = run_plugin(source, "search", query.strip())
    results = []
    for line in out.splitlines():
        if "\t" not in line:
            continue
        anime_id, title = line.split("\t", 1)
        results.append({"id": anime_id.strip(), "title": title.strip(), "site": source["id"]})
    return results


def plugin_seasons(source: dict, anime_id: str) -> list[dict]:
    out = run_plugin(source, "seasons", anime_id)
    seasons = []
    for line in out.splitlines():
        if not line.strip():
            continue
        if "\t" in line:
            season_id, label = line.split("\t", 1)
        else:
            season_id, label = line.strip(), line.strip()
        seasons.append({"id": season_id.strip(), "label": label.strip()})
    return seasons or [{"id": "", "label": "Saison unique"}]


def plugin_episodes(source: dict, anime_id: str, season: str = "") -> list[str]:
    out = run_plugin(source, "episodes", anime_id, season)
    return [line.strip() for line in out.splitlines() if line.strip()]


def plugin_stream(source: dict, anime_id: str, episode: str, season: str = "", mode: str = "dub") -> dict:
    out = run_plugin(source, "stream", anime_id, season, str(episode), mode)
    url = ""
    for line in out.splitlines():
        if line.startswith("http://") or line.startswith("https://") or line.startswith("file://"):
            url = line.strip()
            break
        if "\t" in line and line.split("\t", 1)[0] == "URL":
            url = line.split("\t", 1)[1].strip()
            break
    if not url:
        raise UiError(f"Le plugin {source['name']} n'a renvoyé aucun flux.", status=502)
    return {"url": url, "site": source["id"], "anime_id": anime_id, "episode": str(episode), "links": []}
