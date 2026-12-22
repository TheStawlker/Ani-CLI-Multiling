"""Proxy local des flux pour le lecteur HTML5 (CORS, Referer, HLS)."""

from __future__ import annotations

import urllib.error
import urllib.request
from urllib.parse import quote, urljoin, urlparse

from .errors import UiError
from .failover import USER_AGENT

REFERERS = {
    "anidb": "https://anidb.app/",
    "sama": "https://anime-sama.si/",
    "franime": "https://franime.fr/",
    "aniworld": "https://aniworld.to/",
}


def validate_media_url(url: str) -> str:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"}:
        raise UiError("Seules les URLs http(s) peuvent être relayées.")
    if not parsed.netloc:
        raise UiError("URL de flux invalide.")
    return url


def proxy_request(url: str, site: str = "", range_header: str | None = None):
    url = validate_media_url(url)
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "*/*",
        "Referer": REFERERS.get(site, url),
    }
    if range_header:
        headers["Range"] = range_header
    request = urllib.request.Request(url, headers=headers)
    try:
        response = urllib.request.urlopen(request, timeout=30)
    except urllib.error.HTTPError as exc:
        raise UiError(f"Le flux a répondu HTTP {exc.code}.", status=502) from exc
    except Exception as exc:  # noqa: BLE001
        raise UiError(f"Impossible de récupérer le flux : {exc}", status=502) from exc
    return response


def rewrite_playlist(body: str, base_url: str, site: str) -> str:
    lines = []
    for raw in body.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            if "URI=" in raw:
                lines.append(_rewrite_tag_uri(raw, base_url, site))
            else:
                lines.append(raw)
            continue
        absolute = urljoin(base_url, line)
        lines.append("/api/proxy?site=" + quote(site) + "&url=" + quote(absolute, safe=""))
    return "\n".join(lines) + "\n"


def _rewrite_tag_uri(line: str, base_url: str, site: str) -> str:
    marker = 'URI="'
    if marker not in line:
        return line
    prefix, rest = line.split(marker, 1)
    uri, suffix = rest.split('"', 1)
    absolute = urljoin(base_url, uri)
    proxied = "/api/proxy?site=" + quote(site) + "&url=" + quote(absolute, safe="")
    return f'{prefix}{marker}{proxied}"{suffix}'
