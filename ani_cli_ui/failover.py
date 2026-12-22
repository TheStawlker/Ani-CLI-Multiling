"""Résolution de domaine, suivi des redirections et bascule de secours."""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Iterable
from urllib.parse import urlparse

from .errors import UiError
from .paths import ui_cache_dir, ui_config_dir
from .store import read_json, write_json

DEFAULT_TTL = 30 * 60
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)

BUILTIN_SOURCES = {
    "anidb": {
        "id": "anidb",
        "name": "AniDB",
        "cli_site": "anidb",
        "primary": "https://anidb.app/",
        "fallbacks": ["https://anidb.app/"],
        "hosts": ["anidb.app"],
    },
    "sama": {
        "id": "sama",
        "name": "Anime-Sama",
        "cli_site": "anime-sama",
        "primary": "https://anime-sama.tv/",
        "fallbacks": [
            "https://anime-sama.tv/",
            "https://anime-sama.si/",
            "https://anime-sama.to/",
            "https://anime-sama.org/",
            "https://anime-sama.fr/",
            "https://anime-sama.eu/",
            "https://anime-sama.pw/",
        ],
        "hosts": [
            "anime-sama.si",
            "anime-sama.tv",
            "anime-sama.to",
            "anime-sama.org",
            "anime-sama.fr",
            "anime-sama.eu",
            "anime-sama.pw",
        ],
    },
    "franime": {
        "id": "franime",
        "name": "FRAnime",
        "cli_site": "franime",
        "primary": "https://franime.fr/",
        "fallbacks": ["https://franime.fr/", "https://api.franime.fr/"],
        "hosts": ["franime.fr", "api.franime.fr"],
    },
    "aniworld": {
        "id": "aniworld",
        "name": "AniWorld",
        "cli_site": "aniworld",
        "primary": "https://aniworld.to/",
        "fallbacks": ["https://aniworld.to/"],
        "hosts": ["aniworld.to"],
    },
}


def _config_path() -> Path:
    return ui_config_dir() / "failover.json"


def _cache_path() -> Path:
    return ui_cache_dir() / "domains.json"


def load_failover_config() -> dict:
    data = read_json(_config_path(), {})
    if not isinstance(data, dict):
        return {"ttl": DEFAULT_TTL, "sources": {}}
    data.setdefault("ttl", DEFAULT_TTL)
    data.setdefault("sources", {})
    return data


def save_failover_config(payload: dict) -> dict:
    current = load_failover_config()
    if "ttl" in payload:
        try:
            current["ttl"] = max(30, int(payload["ttl"]))
        except (TypeError, ValueError) as exc:
            raise UiError("Le TTL du cache doit être un nombre de secondes.") from exc
    sources = payload.get("sources")
    if isinstance(sources, dict):
        for source_id, conf in sources.items():
            if not isinstance(conf, dict):
                continue
            entry = current["sources"].setdefault(source_id, {})
            if "fallbacks" in conf:
                fallbacks = conf["fallbacks"]
                if isinstance(fallbacks, str):
                    fallbacks = [line.strip() for line in fallbacks.splitlines() if line.strip()]
                if not isinstance(fallbacks, list):
                    raise UiError(f"URLs de secours invalides pour {source_id}.")
                cleaned = []
                for url in fallbacks:
                    url = str(url).strip()
                    if not url:
                        continue
                    if not url.startswith(("http://", "https://")):
                        raise UiError(f"URL de secours invalide pour {source_id} : {url}")
                    cleaned.append(url)
                entry["fallbacks"] = cleaned
    write_json(_config_path(), current)
    return current


def source_candidates(source_id: str, extra: dict | None = None) -> list[str]:
    builtin = BUILTIN_SOURCES.get(source_id, {})
    config = load_failover_config()
    configured = (config.get("sources") or {}).get(source_id) or {}
    urls: list[str] = []
    for group in (
        configured.get("fallbacks") or [],
        (extra or {}).get("fallbacks") or [],
        [builtin.get("primary")] if builtin.get("primary") else [],
        builtin.get("fallbacks") or [],
        (extra or {}).get("urls") or [],
    ):
        for url in group:
            if url and url not in urls:
                urls.append(url)
    env_key = f"ANI_CLI_UI_{source_id.upper()}_URLS"
    env_urls = os.environ.get(env_key, "")
    for url in [part.strip() for part in env_urls.split(",") if part.strip()]:
        if url not in urls:
            urls.insert(0, url)
    return urls


def _follow(url: str, timeout: float = 8.0) -> dict:
    request = urllib.request.Request(
        url,
        headers={"User-Agent": USER_AGENT, "Accept": "*/*"},
        method="GET",
    )
    started = time.time()
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            final = response.geturl()
            code = getattr(response, "status", 200)
            # lire un peu pour valider la réponse
            sample = response.read(4096).decode("utf-8", errors="replace")
            parsed = urlparse(final)
            host = parsed.hostname or ""
            expected = urlparse(url).hostname or ""
            reason = _reject_reason(expected, host, sample, final)
            ok = 200 <= int(code) < 400 and reason is None
            return {
                "ok": ok,
                "url": url,
                "final_url": final,
                "host": host if reason is None else (expected or host),
                "status": int(code),
                "elapsed_ms": int((time.time() - started) * 1000),
                "error": reason,
                "hint_hosts": _hint_hosts(sample),
            }
    except urllib.error.HTTPError as exc:
        final = exc.geturl() if hasattr(exc, "geturl") else url
        parsed = urlparse(final or url)
        # 403/503 Cloudflare : le domaine répond quand même
        # 403 Cloudflare : le domaine d'origine reste le bon hôte à interroger via ani-cli
        reachable = exc.code in {401, 403, 429, 503}
        return {
            "ok": reachable,
            "url": url,
            "final_url": url if reachable else (final or url),
            "host": (urlparse(url).hostname or parsed.hostname or ""),
            "status": int(exc.code),
            "elapsed_ms": int((time.time() - started) * 1000),
            "error": None if reachable else f"HTTP {exc.code}",
            "hint_hosts": [],
        }
    except Exception as exc:  # noqa: BLE001 - message utilisateur
        return {
            "ok": False,
            "url": url,
            "final_url": url,
            "host": urlparse(url).hostname or "",
            "status": 0,
            "elapsed_ms": int((time.time() - started) * 1000),
            "error": str(exc),
        }


def _related_host(expected: str, actual: str) -> bool:
    if not expected or not actual:
        return False
    if expected == actual:
        return True
    expected_root = ".".join(expected.split(".")[-2:])
    actual_root = ".".join(actual.split(".")[-2:])
    return expected_root == actual_root


def _hint_hosts(sample: str) -> list[str]:
    hosts = []
    for match in re_find_hosts(sample):
        if match not in hosts:
            hosts.append(match)
    return hosts


def re_find_hosts(sample: str) -> list[str]:
    import re

    found = re.findall(r"anime-sama\.[a-z]{2,}", sample or "", flags=re.I)
    return [item.lower() for item in found]


def _reject_reason(expected: str, actual: str, sample: str, final_url: str) -> str | None:
    text = (sample or "").lower()
    if "just a moment" in text or "cf-mitigated" in text:
        return None if _related_host(expected, actual or expected) else "redirection hors source"
    if "transfert vers" in text or "/transfert" in (final_url or ""):
        return "page de transfert, domaine inactif"
    if expected and actual and not _related_host(expected, actual):
        return f"redirection hors source vers {actual}"
    if "appgo.to" in (actual or "") or "apps" == text[:0]:
        return "redirection hors source"
    return None


def _cache_get(source_id: str, ttl: int) -> dict | None:
    cache = read_json(_cache_path(), {})
    entry = cache.get(source_id)
    if not isinstance(entry, dict):
        return None
    if time.time() - float(entry.get("checked_at") or 0) > ttl:
        return None
    return entry


def _cache_put(source_id: str, entry: dict) -> None:
    cache = read_json(_cache_path(), {})
    cache[source_id] = entry
    write_json(_cache_path(), cache)


def resolve_source(source_id: str, force: bool = False, extra: dict | None = None) -> dict:
    config = load_failover_config()
    ttl = int(config.get("ttl") or DEFAULT_TTL)
    if not force:
        cached = _cache_get(source_id, ttl)
        if cached and cached.get("ok"):
            cached = dict(cached)
            cached["cached"] = True
            return cached

    candidates = source_candidates(source_id, extra)
    if not candidates:
        raise UiError(f"Aucune URL connue pour la source « {source_id} ».")

    attempts = []
    winner = None
    queue = list(candidates)
    seen = set()
    while queue:
        url = queue.pop(0)
        if url in seen:
            continue
        seen.add(url)
        result = _follow(url)
        attempts.append(result)
        for hint in result.get("hint_hosts") or []:
            hinted = f"https://{hint}/"
            if hinted not in seen and hinted not in queue:
                queue.append(hinted)
        if result["ok"]:
            winner = result
            break

    if not winner and candidates:
        fallback_url = candidates[0]
        winner = {
            "ok": True,
            "url": fallback_url,
            "final_url": fallback_url,
            "host": urlparse(fallback_url).hostname or "",
            "status": 0,
            "error": "aucun domaine sain, conservation de l'URL principale",
        }
        degraded = True
    else:
        degraded = False

    payload = {
        "ok": bool(winner),
        "degraded": degraded,
        "source": source_id,
        "cached": False,
        "checked_at": time.time(),
        "ttl": ttl,
        "attempts": attempts,
        "active_url": winner["final_url"] if winner else None,
        "active_host": winner["host"] if winner else None,
        "error": None if winner else f"Aucun domaine joignable pour {source_id}.",
    }
    _cache_put(source_id, payload)
    if not winner:
        raise UiError(payload["error"], status=502, details=attempts)
    return payload


def resolve_all(source_ids: Iterable[str], force: bool = False) -> dict:
    results = {}
    errors = {}
    for source_id in source_ids:
        try:
            results[source_id] = resolve_source(source_id, force=force)
        except UiError as exc:
            errors[source_id] = exc.as_dict()
            results[source_id] = {
                "ok": False,
                "source": source_id,
                "error": exc.message,
                "attempts": exc.details or [],
            }
    return {"ok": not errors, "sources": results, "errors": errors}


def host_rewrites(source_id: str, resolved: dict | None = None) -> dict[str, str]:
    """Table hôte d'origine -> hôte actif, pour le wrapper curl du pont."""
    builtin = BUILTIN_SOURCES.get(source_id) or {}
    resolved = resolved or {}
    active_host = resolved.get("active_host")
    if not active_host:
        return {}
    mapping = {}
    for host in builtin.get("hosts") or []:
        if host != active_host:
            mapping[host] = active_host
    primary = urlparse(builtin.get("primary") or "").hostname
    if primary and primary != active_host:
        mapping[primary] = active_host
    return mapping


def clear_cache() -> None:
    path = _cache_path()
    if path.exists():
        path.unlink()
