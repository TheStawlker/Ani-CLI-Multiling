"""Chargement des plugins de sources custom et invocation du contrat CLI."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

from ui.paths import REPO_SOURCES_DIR, atomic_write_json, ui_config_path, user_sources_dir
from ui.resolver import DEFAULT_TTL, resolve_source

SOURCE_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
ADAPTER_TIMEOUT = 25
ALLOWED_ACTIONS = {"search", "items", "episodes", "stream", "open", "health", "home"}


class PluginError(Exception):
    """Erreur de plugin ou de contrat."""


def default_ui_config() -> dict[str, Any]:
    from ui.paths import default_download_dir

    return {
        "player": "auto",
        "resolver_ttl": DEFAULT_TTL,
        "download_dir": str(default_download_dir()),
        "sources": {},
    }


def load_ui_config() -> dict[str, Any]:
    path = ui_config_path()
    cfg = default_ui_config()
    if path.is_file():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise PluginError(f"Configuration UI illisible ({path}) : {exc}") from exc
        if isinstance(data, dict):
            cfg.update({k: v for k, v in data.items() if k != "sources"})
            sources = data.get("sources") or {}
            if isinstance(sources, dict):
                cfg["sources"] = sources
    return cfg


def save_ui_config(cfg: dict[str, Any]) -> None:
    atomic_write_json(ui_config_path(), cfg)


def _read_json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise PluginError(f"JSON invalide ({path}) : {exc}") from exc
    if not isinstance(data, dict):
        raise PluginError(f"Le manifeste doit être un objet JSON : {path}")
    return data


def validate_manifest(manifest: dict[str, Any], directory: Path) -> dict[str, Any]:
    source_id = str(manifest.get("id") or directory.name).strip()
    if not SOURCE_ID_RE.match(source_id):
        raise PluginError(f"Identifiant de source invalide : {source_id}")
    name = str(manifest.get("name") or source_id).strip()
    adapter = manifest.get("adapter")
    catalog = manifest.get("catalog") or "catalog.json"
    plugin_type = str(manifest.get("type") or ("adapter" if adapter else "catalog"))
    fallback = manifest.get("fallback_urls") or []
    if not isinstance(fallback, list):
        raise PluginError(f"{source_id}: fallback_urls doit être une liste")
    capabilities = manifest.get("capabilities") or ["search", "items", "episodes", "stream"]
    if not isinstance(capabilities, list):
        raise PluginError(f"{source_id}: capabilities doit être une liste")
    return {
        "id": source_id,
        "name": name,
        "version": str(manifest.get("version") or "1.0.0"),
        "description": str(manifest.get("description") or ""),
        "type": plugin_type,
        "adapter": str(adapter) if adapter else None,
        "catalog": str(catalog),
        "base_url": str(manifest.get("base_url") or "").strip(),
        "fallback_urls": [str(u).strip() for u in fallback if str(u).strip()],
        "health_path": str(manifest.get("health_path") or "").strip() or None,
        "enabled": bool(manifest.get("enabled", True)),
        "capabilities": [str(c) for c in capabilities],
        "directory": str(directory),
        "builtin_demo": bool(manifest.get("builtin_demo", False)),
    }


def discover_plugin_dirs() -> list[Path]:
    dirs: list[Path] = []
    extra = os.environ.get("ANI_CLI_UI_REPO_SOURCES")
    roots = [Path(extra).expanduser() if extra else REPO_SOURCES_DIR, user_sources_dir()]
    seen: set[Path] = set()
    for root in roots:
        if not root.is_dir():
            continue
        resolved = root.resolve()
        if resolved in seen:
            continue
        seen.add(resolved)
        dirs.append(root)
    return dirs


def _plugin_origin(directory: Path) -> str:
    try:
        directory.resolve().relative_to(user_sources_dir().resolve())
        return "user"
    except (ValueError, OSError):
        return "repo"


def load_plugins(include_disabled: bool = True) -> list[dict[str, Any]]:
    cfg = load_ui_config()
    overrides = cfg.get("sources") or {}
    found: dict[str, dict[str, Any]] = {}
    errors: list[str] = []

    for root in discover_plugin_dirs():
        for child in sorted(root.iterdir()):
            manifest_path = child / "manifest.json" if child.is_dir() else None
            if child.is_file() and child.suffix == ".json":
                manifest_path = child
                directory = child.parent
            elif manifest_path and manifest_path.is_file():
                directory = child
            else:
                continue
            try:
                raw = _read_json(manifest_path)
                plugin = validate_manifest(raw, directory)
            except PluginError as exc:
                errors.append(str(exc))
                continue
            override = overrides.get(plugin["id"]) or {}
            if isinstance(override, dict) and "enabled" in override:
                plugin["enabled"] = bool(override["enabled"])
            plugin["origin"] = _plugin_origin(directory)
            found[plugin["id"]] = plugin

    plugins = list(found.values())
    if not include_disabled:
        plugins = [p for p in plugins if p.get("enabled")]
    for plugin in plugins:
        plugin["_load_errors"] = errors
    return plugins


def get_plugin(source_id: str) -> dict[str, Any]:
    for plugin in load_plugins(include_disabled=True):
        if plugin["id"] == source_id:
            return plugin
    raise PluginError(f"Source introuvable : {source_id}")


def set_enabled(source_id: str, enabled: bool) -> dict[str, Any]:
    plugin = get_plugin(source_id)
    cfg = load_ui_config()
    sources = cfg.setdefault("sources", {})
    entry = sources.get(source_id) if isinstance(sources.get(source_id), dict) else {}
    entry["enabled"] = bool(enabled)
    sources[source_id] = entry
    save_ui_config(cfg)
    plugin["enabled"] = bool(enabled)
    return plugin


def create_user_source(payload: dict[str, Any]) -> dict[str, Any]:
    source_id = str(payload.get("id") or "").strip()
    if not SOURCE_ID_RE.match(source_id):
        raise PluginError("Identifiant invalide (a-z, 0-9, ., _, -)")
    dest = user_sources_dir() / source_id
    if dest.exists():
        raise PluginError(f"La source {source_id} existe déjà")
    dest.mkdir(parents=True, exist_ok=False)
    fallback = payload.get("fallback_urls") or []
    if isinstance(fallback, str):
        fallback = [part.strip() for part in fallback.split(",") if part.strip()]
    manifest = {
        "id": source_id,
        "name": str(payload.get("name") or source_id),
        "version": "1.0.0",
        "description": str(payload.get("description") or "Source custom ajoutée depuis l'interface."),
        "type": "catalog" if not payload.get("adapter") else "adapter",
        "adapter": payload.get("adapter") or None,
        "catalog": "catalog.json",
        "base_url": str(payload.get("base_url") or "").strip(),
        "fallback_urls": fallback,
        "health_path": str(payload.get("health_path") or "").strip() or None,
        "enabled": True,
        "capabilities": ["search", "items", "episodes", "stream"],
    }
    (dest / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    catalog = {"rows": [], "items": []}
    (dest / "catalog.json").write_text(json.dumps(catalog, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return validate_manifest(manifest, dest)


def _catalog_path(plugin: dict[str, Any]) -> Path:
    return Path(plugin["directory"]) / plugin.get("catalog", "catalog.json")


def load_catalog(plugin: dict[str, Any]) -> dict[str, Any]:
    path = _catalog_path(plugin)
    if not path.is_file():
        return {"rows": [], "items": []}
    data = _read_json(path)
    data.setdefault("rows", [])
    data.setdefault("items", [])
    return data


def _item_index(catalog: dict[str, Any]) -> dict[str, dict[str, Any]]:
    index: dict[str, dict[str, Any]] = {}
    for item in catalog.get("items") or []:
        if isinstance(item, dict) and item.get("id"):
            index[str(item["id"])] = item
    return index


def catalog_home(plugin: dict[str, Any]) -> dict[str, Any]:
    catalog = load_catalog(plugin)
    items = _item_index(catalog)
    rows = []
    for row in catalog.get("rows") or []:
        ids = row.get("items") or []
        rows.append(
            {
                "id": row.get("id") or row.get("title"),
                "title": row.get("title") or "Sélection",
                "items": [items[i] for i in ids if i in items],
            }
        )
    featured_id = catalog.get("featured")
    featured = items.get(str(featured_id)) if featured_id else (next(iter(items.values()), None))
    return {"featured": featured, "rows": rows, "items": list(items.values())}


def catalog_search(plugin: dict[str, Any], query: str) -> dict[str, Any]:
    needle = query.strip().lower()
    results = []
    for item in load_catalog(plugin).get("items") or []:
        blob = " ".join(
            [
                str(item.get("title") or ""),
                str(item.get("synopsis") or ""),
                " ".join(item.get("genres") or []),
            ]
        ).lower()
        if not needle or needle in blob:
            results.append(item)
    return {"results": results}


def catalog_items(plugin: dict[str, Any], item_id: str) -> dict[str, Any]:
    item = _item_index(load_catalog(plugin)).get(item_id)
    if not item:
        raise PluginError(f"Titre introuvable : {item_id}")
    return item


def catalog_episodes(plugin: dict[str, Any], item_id: str) -> dict[str, Any]:
    item = catalog_items(plugin, item_id)
    episodes = item.get("episodes") or []
    return {"item_id": item_id, "episodes": episodes}


def catalog_stream(plugin: dict[str, Any], item_id: str, episode_id: str) -> dict[str, Any]:
    item = catalog_items(plugin, item_id)
    for episode in item.get("episodes") or []:
        if str(episode.get("id")) == str(episode_id) or str(episode.get("number")) == str(episode_id):
            stream = episode.get("stream") or item.get("stream") or {}
            payload = {
                "url": stream.get("url") or "",
                "type": stream.get("type") or "mp4",
                "title": f"{item.get('title')} — {episode.get('title') or episode.get('id')}",
                "demo": bool(stream.get("demo") or plugin.get("builtin_demo")),
            }
            return payload
    raise PluginError(f"Épisode introuvable : {episode_id}")


def _adapter_command(plugin: dict[str, Any], action: str, args: list[str]) -> list[str]:
    adapter = plugin.get("adapter")
    if not adapter:
        raise PluginError(f"{plugin['id']}: aucun adaptateur déclaré")
    adapter_path = Path(plugin["directory"]) / adapter
    if not adapter_path.is_file():
        raise PluginError(f"Adaptateur introuvable : {adapter_path}")
    if adapter_path.suffix == ".py":
        cmd = [sys.executable, str(adapter_path), action, *args]
    else:
        cmd = [str(adapter_path), action, *args]
    return cmd


def invoke_adapter(
    plugin: dict[str, Any],
    action: str,
    args: list[str] | None = None,
    resolved_url: str = "",
) -> dict[str, Any]:
    if action not in ALLOWED_ACTIONS:
        raise PluginError(f"Action non supportée : {action}")
    args = args or []
    env = os.environ.copy()
    env["ANI_SOURCE_ID"] = plugin["id"]
    env["ANI_SOURCE_DIR"] = plugin["directory"]
    env["ANI_SOURCE_BASE_URL"] = resolved_url or plugin.get("base_url") or ""
    env["ANI_SOURCE_ACTION"] = action
    cmd = _adapter_command(plugin, action, args)
    try:
        proc = subprocess.run(
            cmd,
            cwd=plugin["directory"],
            env=env,
            capture_output=True,
            text=True,
            timeout=ADAPTER_TIMEOUT,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise PluginError(f"Adaptateur {plugin['id']} : délai dépassé") from exc
    except OSError as exc:
        raise PluginError(f"Adaptateur {plugin['id']} inexécutable : {exc}") from exc
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "erreur inconnue").strip()
        raise PluginError(f"Adaptateur {plugin['id']} ({action}) : {err}")
    stdout = (proc.stdout or "").strip()
    if not stdout:
        return {}
    try:
        data = json.loads(stdout)
    except json.JSONDecodeError as exc:
        raise PluginError(f"Adaptateur {plugin['id']} : JSON invalide") from exc
    if not isinstance(data, dict):
        raise PluginError(f"Adaptateur {plugin['id']} : la sortie doit être un objet JSON")
    return data


def resolved_base(plugin: dict[str, Any], force: bool = False) -> dict[str, Any]:
    cfg = load_ui_config()
    ttl = int(cfg.get("resolver_ttl") or DEFAULT_TTL)
    return resolve_source(plugin, ttl=ttl, force=force)


def call_plugin(
    plugin: dict[str, Any],
    action: str,
    args: list[str] | None = None,
    force_resolve: bool = False,
) -> dict[str, Any]:
    if not plugin.get("enabled") and action != "health":
        raise PluginError(f"Source désactivée : {plugin['id']}")
    resolution = resolved_base(plugin, force=force_resolve)
    resolved_url = resolution.get("resolved_url") or plugin.get("base_url") or ""

    if plugin.get("adapter"):
        data = invoke_adapter(plugin, action, args or [], resolved_url=resolved_url)
    else:
        data = _builtin_catalog_action(plugin, action, args or [])
    data["_resolution"] = {
        "ok": resolution.get("ok"),
        "resolved_url": resolution.get("resolved_url"),
        "used_fallback": resolution.get("used_fallback"),
        "cached": resolution.get("cached", False),
        "local": resolution.get("local", False),
        "error": resolution.get("error"),
    }
    return data


def _builtin_catalog_action(plugin: dict[str, Any], action: str, args: list[str]) -> dict[str, Any]:
    if action == "home":
        return catalog_home(plugin)
    if action == "search":
        return catalog_search(plugin, args[0] if args else "")
    if action == "items":
        if not args:
            raise PluginError("items requiert un identifiant")
        return catalog_items(plugin, args[0])
    if action == "episodes":
        if not args:
            raise PluginError("episodes requiert un identifiant")
        return catalog_episodes(plugin, args[0])
    if action == "stream":
        if len(args) < 2:
            raise PluginError("stream requiert item_id et episode_id")
        return catalog_stream(plugin, args[0], args[1])
    if action == "open":
        stream = catalog_stream(plugin, args[0], args[1] if len(args) > 1 else "1")
        return {"ok": True, "opened": False, "stream": stream}
    if action == "health":
        return {"ok": True, "local": not bool(plugin.get("base_url"))}
    raise PluginError(f"Action catalogue inconnue : {action}")


def test_plugin(source_id: str) -> dict[str, Any]:
    plugin = get_plugin(source_id)
    report: dict[str, Any] = {"id": source_id, "name": plugin["name"], "steps": []}

    def step(name: str, fn) -> Any:  # noqa: ANN001
        try:
            result = fn()
            report["steps"].append({"name": name, "ok": True, "detail": _summarize(result)})
            return result
        except Exception as exc:  # noqa: BLE001 — rapport de test utilisateur
            report["steps"].append({"name": name, "ok": False, "detail": str(exc)})
            return None

    resolution = step("resolve", lambda: resolved_base(plugin, force=True))
    step("health", lambda: call_plugin({**plugin, "enabled": True}, "health"))
    home = step("home", lambda: call_plugin({**plugin, "enabled": True}, "home"))
    query = "a"
    search = step("search", lambda: call_plugin({**plugin, "enabled": True}, "search", [query]))
    item_id = None
    if isinstance(search, dict):
        results = search.get("results") or []
        if results:
            item_id = str(results[0].get("id"))
    if not item_id and isinstance(home, dict):
        featured = home.get("featured") or {}
        item_id = featured.get("id")
        if not item_id:
            rows = home.get("rows") or []
            if rows and rows[0].get("items"):
                item_id = rows[0]["items"][0].get("id")
    if item_id:
        step("items", lambda: call_plugin({**plugin, "enabled": True}, "items", [str(item_id)]))
        episodes = step("episodes", lambda: call_plugin({**plugin, "enabled": True}, "episodes", [str(item_id)]))
        episode_id = "1"
        if isinstance(episodes, dict) and episodes.get("episodes"):
            episode_id = str(episodes["episodes"][0].get("id") or episodes["episodes"][0].get("number") or "1")
        step(
            "stream",
            lambda: call_plugin({**plugin, "enabled": True}, "stream", [str(item_id), episode_id]),
        )
    report["ok"] = all(s["ok"] for s in report["steps"])
    report["resolution"] = resolution
    return report


def _summarize(result: Any) -> Any:
    if isinstance(result, dict):
        summary = {}
        for key in ("ok", "resolved_url", "results", "episodes", "url", "featured", "rows", "title", "id"):
            if key in result:
                value = result[key]
                if isinstance(value, list):
                    summary[key] = f"{len(value)} élément(s)"
                elif isinstance(value, dict):
                    summary[key] = value.get("title") or value.get("id") or "objet"
                else:
                    summary[key] = value
        return summary or {"keys": list(result.keys())[:8]}
    return result
