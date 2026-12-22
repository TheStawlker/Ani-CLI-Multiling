"""Résolution de domaine, suivi des redirections et failover pour sources custom.

Aucune URL tierce n'est codée en dur : seules les adresses déclarées par
l'utilisateur dans le manifeste d'une source (base_url, fallback_urls) sont
interrogées.
"""

from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from ui.paths import atomic_write_json, resolver_cache_path

_CACHE_LOCK = threading.Lock()

REDIRECT_CODES = {301, 302, 303, 307, 308}
DEFAULT_TTL = 300
DEFAULT_TIMEOUT = 6
MAX_HOPS = 8
USER_AGENT = "ani-cli-ui/1.0 (local; custom-source-resolver)"


class ResolverError(Exception):
    """Échec de résolution pour une source custom."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001
        return None


def _opener() -> urllib.request.OpenerDirector:
    return urllib.request.build_opener(_NoRedirect)


def _normalize_url(url: str) -> str:
    parsed = urllib.parse.urlparse(url.strip())
    if parsed.scheme not in {"http", "https"}:
        raise ResolverError(f"Schéma non autorisé pour la résolution : {url}")
    if not parsed.netloc:
        raise ResolverError(f"URL invalide : {url}")
    return urllib.parse.urlunparse(parsed)


def _join(base: str, path: str | None) -> str:
    if not path:
        return base
    return urllib.parse.urljoin(base if base.endswith("/") else base + "/", path.lstrip("/"))


def follow_redirects(
    url: str,
    timeout: float = DEFAULT_TIMEOUT,
    max_hops: int = MAX_HOPS,
) -> dict[str, Any]:
    """Suit manuellement 301/302/303/307/308 et retourne l'URL finale."""
    current = _normalize_url(url)
    hops: list[dict[str, Any]] = []
    opener = _opener()

    for _ in range(max_hops + 1):
        request = urllib.request.Request(
            current,
            method="GET",
            headers={"User-Agent": USER_AGENT, "Accept": "*/*"},
        )
        try:
            with opener.open(request, timeout=timeout) as response:
                status = getattr(response, "status", 200)
                final = response.geturl() or current
                hops.append({"url": current, "status": status})
                return {
                    "start_url": url,
                    "final_url": _normalize_url(final),
                    "status": status,
                    "hops": hops,
                    "ok": 200 <= int(status) < 400,
                }
        except urllib.error.HTTPError as exc:
            status = int(exc.code)
            location = exc.headers.get("Location") if exc.headers else None
            hops.append({"url": current, "status": status, "location": location})
            if status in REDIRECT_CODES and location:
                nxt = urllib.parse.urljoin(current, location)
                current = _normalize_url(nxt)
                continue
            # 4xx/5xx : l'hôte a répondu, on conserve l'URL atteinte
            return {
                "start_url": url,
                "final_url": current,
                "status": status,
                "hops": hops,
                "ok": False,
            }
        except (urllib.error.URLError, TimeoutError, ValueError, OSError) as exc:
            hops.append({"url": current, "status": None, "error": str(exc)})
            return {
                "start_url": url,
                "final_url": current,
                "status": None,
                "hops": hops,
                "ok": False,
                "error": str(exc),
            }

    return {
        "start_url": url,
        "final_url": current,
        "status": None,
        "hops": hops,
        "ok": False,
        "error": "Trop de redirections",
    }


def probe_health(base_url: str, health_path: str | None, timeout: float = DEFAULT_TIMEOUT) -> dict[str, Any]:
    target = _join(base_url, health_path) if health_path else base_url
    result = follow_redirects(target, timeout=timeout)
    status = result.get("status")
    healthy = bool(result.get("ok")) or (isinstance(status, int) and 200 <= status < 500)
    # Un 404 sur health_path signifie souvent que l'hôte est vivant mais le chemin est absent.
    if health_path and status == 404:
        healthy = True
    result["healthy"] = healthy and status is not None
    result["probed"] = target
    return result


def load_cache() -> dict[str, Any]:
    path = resolver_cache_path()
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def save_cache(cache: dict[str, Any]) -> None:
    atomic_write_json(resolver_cache_path(), cache)


def cache_get(source_id: str, ttl: int) -> dict[str, Any] | None:
    entry = load_cache().get(source_id)
    if not isinstance(entry, dict):
        return None
    checked = float(entry.get("checked_at") or 0)
    if ttl > 0 and (time.time() - checked) > ttl:
        return None
    return entry


def cache_put(source_id: str, entry: dict[str, Any]) -> None:
    with _CACHE_LOCK:
        cache = load_cache()
        cache[source_id] = entry
        save_cache(cache)


def candidate_urls(manifest: dict[str, Any]) -> list[str]:
    urls: list[str] = []
    base = (manifest.get("base_url") or "").strip()
    if base:
        urls.append(base)
    for item in manifest.get("fallback_urls") or []:
        text = str(item).strip()
        if text and text not in urls:
            urls.append(text)
    return urls


def resolve_source(
    manifest: dict[str, Any],
    ttl: int = DEFAULT_TTL,
    force: bool = False,
    timeout: float = DEFAULT_TIMEOUT,
) -> dict[str, Any]:
    """Résout base_url puis fallback_urls, avec cache TTL."""
    source_id = str(manifest.get("id") or "")
    urls = candidate_urls(manifest)
    health_path = manifest.get("health_path") or None

    if not urls:
        entry = {
            "source_id": source_id,
            "resolved_url": "",
            "original_url": "",
            "ok": True,
            "local": True,
            "hops": [],
            "used_fallback": False,
            "checked_at": time.time(),
            "error": None,
        }
        if source_id:
            cache_put(source_id, entry)
        return entry

    if source_id and not force:
        cached = cache_get(source_id, ttl)
        if cached and cached.get("ok"):
            cached = dict(cached)
            cached["cached"] = True
            return cached

    attempts: list[dict[str, Any]] = []
    last_error = "Aucun hôte joignable"

    for index, url in enumerate(urls):
        try:
            followed = follow_redirects(url, timeout=timeout)
        except ResolverError as exc:
            attempts.append({"url": url, "ok": False, "error": str(exc)})
            last_error = str(exc)
            continue

        final_url = followed.get("final_url") or url
        health = probe_health(final_url, health_path, timeout=timeout) if followed.get("status") else followed
        healthy = bool(health.get("healthy") if "healthy" in health else followed.get("ok"))
        attempt = {
            "url": url,
            "final_url": final_url,
            "status": health.get("status", followed.get("status")),
            "hops": followed.get("hops") or [],
            "ok": healthy,
            "error": followed.get("error") or health.get("error"),
        }
        attempts.append(attempt)
        if healthy:
            entry = {
                "source_id": source_id,
                "resolved_url": final_url.rstrip("/"),
                "original_url": url,
                "ok": True,
                "local": False,
                "hops": followed.get("hops") or [],
                "used_fallback": index > 0,
                "attempts": attempts,
                "checked_at": time.time(),
                "cached": False,
                "error": None,
            }
            if source_id:
                cache_put(source_id, entry)
            return entry
        last_error = attempt.get("error") or f"HTTP {attempt.get('status')}"

    stale = cache_get(source_id, ttl=0) if source_id else None
    entry = {
        "source_id": source_id,
        "resolved_url": (stale or {}).get("resolved_url") or "",
        "original_url": urls[0],
        "ok": False,
        "local": False,
        "hops": [],
        "used_fallback": False,
        "attempts": attempts,
        "checked_at": time.time(),
        "cached": False,
        "stale_fallback": bool(stale and stale.get("resolved_url")),
        "error": last_error,
    }
    if source_id:
        cache_put(source_id, entry)
    return entry
