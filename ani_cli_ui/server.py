"""Serveur HTTP local de l'interface ani-cli."""

from __future__ import annotations

import json
import mimetypes
import os
import posixpath
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from . import custom_sources, downloads, history, playlists
from .bridge import AniCliBridge, SITE_ALIASES, find_ani_cli, normalize_site
from .errors import UiError
from .failover import BUILTIN_SOURCES, load_failover_config, resolve_all, resolve_source, save_failover_config
from .paths import download_dir, ensure_runtime_dirs, ui_config_dir
from .players import available_players, launch_cli, play_external
from .media import prepare_html5_file
from .proxy import proxy_request, rewrite_playlist
from .store import read_json, write_json

STATIC_DIR = Path(__file__).resolve().parent / "static"


class AppState:
    def __init__(self, project_root: Path, ani_cli: Path):
        self.project_root = project_root
        self.ani_cli = ani_cli
        self.bridge = AniCliBridge(ani_cli)
        ensure_runtime_dirs()

    def builtin_and_custom(self) -> list[dict]:
        items = []
        for source_id, meta in BUILTIN_SOURCES.items():
            items.append(
                {
                    "id": source_id,
                    "name": meta["name"],
                    "kind": "builtin",
                    "cli_site": meta["cli_site"],
                    "homepage": meta["primary"],
                    "enabled": True,
                }
            )
        items.extend(custom_sources.list_custom_sources(self.project_root))
        return items

    def is_custom(self, site: str) -> bool:
        return site not in SITE_ALIASES and site not in SITE_ALIASES.values()


def json_bytes(payload, status=200):
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    return status, "application/json; charset=utf-8", body


class UiHandler(BaseHTTPRequestHandler):
    server_version = "ani-cli-ui/1.0"
    state: AppState

    def log_message(self, fmt, *args):
        if os.environ.get("ANI_CLI_UI_DEBUG"):
            super().log_message(fmt, *args)

    def _send(self, status: int, content_type: str, body: bytes, extra_headers: dict | None = None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if extra_headers:
            for key, value in extra_headers.items():
                self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _read_json(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        if not raw:
            return {}
        try:
            data = json.loads(raw.decode("utf-8"))
        except json.JSONDecodeError as exc:
            raise UiError("Corps JSON invalide.") from exc
        if not isinstance(data, dict):
            raise UiError("Le corps JSON doit être un objet.")
        return data

    def _query(self) -> dict:
        parsed = urlparse(self.path)
        values = parse_qs(parsed.query)
        return {key: unquote(vals[0]) if vals else "" for key, vals in values.items()}

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        try:
            self._dispatch_get()
        except UiError as exc:
            self._send(*json_bytes(exc.as_dict(), exc.status))
        except Exception as exc:  # noqa: BLE001
            self._send(*json_bytes({"ok": False, "error": f"Erreur interne : {exc}", "details": traceback.format_exc()}, 500))

    def do_POST(self):
        try:
            self._dispatch_post()
        except UiError as exc:
            self._send(*json_bytes(exc.as_dict(), exc.status))
        except Exception as exc:  # noqa: BLE001
            self._send(*json_bytes({"ok": False, "error": f"Erreur interne : {exc}", "details": traceback.format_exc()}, 500))

    def do_DELETE(self):
        try:
            self._dispatch_delete()
        except UiError as exc:
            self._send(*json_bytes(exc.as_dict(), exc.status))
        except Exception as exc:  # noqa: BLE001
            self._send(*json_bytes({"ok": False, "error": f"Erreur interne : {exc}"}, 500))

    def _dispatch_get(self):
        parsed = urlparse(self.path)
        path = parsed.path
        query = self._query()
        state = self.state

        if path in {"/", "/index.html"}:
            return self._serve_static("index.html")
        if path.startswith("/static/"):
            return self._serve_static(path[len("/static/") :])
        if path in {"/manifest.webmanifest", "/manifest.json"}:
            return self._serve_static("manifest.webmanifest")
        if path == "/favicon.ico":
            return self._serve_static("icon.svg")

        if path == "/api/health":
            return self._send(*json_bytes({"ok": True, "name": "ani-cli-ui", "ani_cli": str(state.ani_cli)}))
        if path == "/api/home":
            return self._send(
                *json_bytes(
                    {
                        "ok": True,
                        "continue": history.continue_watching(),
                        "playlists": playlists.list_playlists(),
                        "downloads": downloads.list_downloads()[:12],
                        "sources": state.builtin_and_custom(),
                        "players": available_players(),
                        "download_dir": str(download_dir()),
                    }
                )
            )
        if path == "/api/sources":
            resolved = {}
            for source in state.builtin_and_custom():
                resolved[source["id"]] = source
            return self._send(*json_bytes({"ok": True, "sources": list(resolved.values()), "failover": load_failover_config()}))
        if path == "/api/sources/status":
            ids = [s["id"] for s in state.builtin_and_custom() if s.get("kind") == "builtin"]
            return self._send(*json_bytes({"ok": True, **resolve_all(ids, force=query.get("force") == "1")}))
        if path == "/api/search":
            site = query.get("site") or "anidb"
            q = query.get("q") or ""
            if state.is_custom(site):
                source = custom_sources.get_custom_source(state.project_root, site)
                results = custom_sources.plugin_search(source, q)
            else:
                results = state.bridge.search(site, q)
            return self._send(*json_bytes({"ok": True, "site": site, "query": q, "results": results}))
        if path == "/api/seasons":
            site = query.get("site") or "anidb"
            anime_id = query.get("id") or ""
            if not anime_id:
                raise UiError("Identifiant d'anime manquant.")
            if state.is_custom(site):
                source = custom_sources.get_custom_source(state.project_root, site)
                seasons = custom_sources.plugin_seasons(source, anime_id)
            else:
                seasons = state.bridge.seasons(site, anime_id)
            return self._send(*json_bytes({"ok": True, "seasons": seasons}))
        if path == "/api/episodes":
            site = query.get("site") or "anidb"
            anime_id = query.get("id") or ""
            season = query.get("season") or ""
            if not anime_id:
                raise UiError("Identifiant d'anime manquant.")
            if state.is_custom(site):
                source = custom_sources.get_custom_source(state.project_root, site)
                episodes = custom_sources.plugin_episodes(source, anime_id, season)
            else:
                episodes = state.bridge.episodes(site, anime_id, season)
            resume = history.resume_entry(site, anime_id, season)
            return self._send(*json_bytes({"ok": True, "episodes": episodes, "resume": resume}))
        if path == "/api/stream":
            site = query.get("site") or "anidb"
            anime_id = query.get("id") or ""
            episode = query.get("episode") or ""
            season = query.get("season") or ""
            mode = query.get("mode") or None
            quality = query.get("quality") or None
            lang = query.get("lang") or None
            if not anime_id or not episode:
                raise UiError("Anime et épisode requis pour résoudre le flux.")
            if state.is_custom(site):
                source = custom_sources.get_custom_source(state.project_root, site)
                stream = custom_sources.plugin_stream(source, anime_id, episode, season, mode or "dub")
            else:
                stream = state.bridge.stream(site, anime_id, episode, season, mode, quality, lang)
            stream["ok"] = True
            stream["resume"] = history.resume_entry(site, anime_id, season)
            stream["proxy"] = "/api/proxy?site=" + site + "&url=" + stream["url"]
            return self._send(*json_bytes(stream))
        if path == "/api/history":
            return self._send(*json_bytes({"ok": True, "items": history.sync_from_cli(), "continue": history.continue_watching()}))
        if path == "/api/playlists":
            return self._send(*json_bytes({"ok": True, "playlists": playlists.list_playlists()}))
        if path == "/api/downloads":
            return self._send(*json_bytes({"ok": True, "items": downloads.list_downloads(), "directory": str(download_dir())}))
        if path.startswith("/api/downloads/") and path.endswith("/file"):
            job_id = path.split("/")[3]
            media = downloads.local_file_for(job_id)
            return self._serve_file(media, "video/mp4")
        if path == "/api/proxy":
            return self._proxy(query)
        if path == "/api/play-file":
            media = prepare_html5_file(query.get("url") or "", query.get("site") or "")
            return self._serve_file(media, "video/mp4")
        if path == "/api/settings":
            settings = read_json(ui_config_dir() / "settings.json", {})
            settings.setdefault("download_dir", str(download_dir()))
            settings.setdefault("default_site", os.environ.get("ANI_CLI_SITE") or "anidb")
            return self._send(*json_bytes({"ok": True, "settings": settings, "failover": load_failover_config()}))

        self._send(*json_bytes({"ok": False, "error": f"Route inconnue : {path}"}, 404))

    def _dispatch_post(self):
        parsed = urlparse(self.path)
        path = parsed.path
        payload = self._read_json()
        state = self.state

        if path == "/api/sources/test":
            source_id = payload.get("id") or payload.get("site")
            if not source_id:
                raise UiError("Indiquez la source à tester.")
            if state.is_custom(source_id):
                source = custom_sources.get_custom_source(state.project_root, source_id)
                extra = {"fallbacks": source.get("fallbacks") or [], "urls": [source.get("homepage")] if source.get("homepage") else []}
                result = resolve_source(source_id, force=True, extra=extra)
            else:
                result = resolve_source(normalize_site(source_id), force=True)
            return self._send(*json_bytes({"ok": True, "result": result}))
        if path == "/api/sources/refresh":
            ids = [s["id"] for s in state.builtin_and_custom() if s.get("kind") == "builtin"]
            return self._send(*json_bytes(resolve_all(ids, force=True)))
        if path == "/api/sources/custom":
            created = custom_sources.create_custom_source(state.project_root, payload)
            return self._send(*json_bytes({"ok": True, "source": created, "message": f"Source « {created['name']} » créée ({created['id']})."}))
        if path == "/api/failover":
            saved = save_failover_config(payload)
            return self._send(*json_bytes({"ok": True, "failover": saved}))
        if path == "/api/history/progress":
            item = history.update_progress(payload)
            return self._send(*json_bytes({"ok": True, "item": item}))
        if path == "/api/playlists":
            playlist = playlists.create_playlist(payload.get("name") or "")
            return self._send(*json_bytes({"ok": True, "playlist": playlist}))
        if path == "/api/playlists/rename":
            playlist = playlists.rename_playlist(payload.get("id") or "", payload.get("name") or "")
            return self._send(*json_bytes({"ok": True, "playlist": playlist}))
        if path == "/api/playlists/reorder":
            items = playlists.reorder_playlists(payload.get("order") or [])
            return self._send(*json_bytes({"ok": True, "playlists": items}))
        if path == "/api/playlists/items":
            playlist = playlists.add_item(payload.get("playlist_id") or "ma-liste", payload.get("item") or payload)
            return self._send(*json_bytes({"ok": True, "playlist": playlist}))
        if path == "/api/playlists/items/remove":
            playlist = playlists.remove_item(payload.get("playlist_id") or "ma-liste", payload.get("item") or payload)
            return self._send(*json_bytes({"ok": True, "playlist": playlist}))
        if path == "/api/playlists/items/reorder":
            playlist = playlists.reorder_items(payload.get("playlist_id") or "", payload.get("keys") or [])
            return self._send(*json_bytes({"ok": True, "playlist": playlist}))
        if path == "/api/downloads":
            job = downloads.start_download(payload)
            return self._send(*json_bytes({"ok": True, "job": job}))
        if path == "/api/play/external":
            result = play_external(payload.get("url") or "", payload.get("title") or "ani-cli", payload.get("player") or "mpv")
            return self._send(*json_bytes(result))
        if path == "/api/play/cli":
            result = launch_cli(state.ani_cli, payload)
            return self._send(*json_bytes(result))
        if path == "/api/settings":
            current = read_json(ui_config_dir() / "settings.json", {})
            current.update(payload)
            write_json(ui_config_dir() / "settings.json", current)
            if payload.get("download_dir"):
                (ui_config_dir() / "download_dir").write_text(str(payload["download_dir"]).strip() + "\n", encoding="utf-8")
            return self._send(*json_bytes({"ok": True, "settings": current}))

        self._send(*json_bytes({"ok": False, "error": f"Route inconnue : {path}"}, 404))

    def _dispatch_delete(self):
        parsed = urlparse(self.path)
        path = parsed.path
        query = self._query()
        if path == "/api/history":
            history.clear_history()
            return self._send(*json_bytes({"ok": True}))
        if path.startswith("/api/playlists/"):
            playlists.delete_playlist(path.rsplit("/", 1)[-1])
            return self._send(*json_bytes({"ok": True}))
        if path.startswith("/api/downloads/"):
            downloads.delete_download(path.rsplit("/", 1)[-1])
            return self._send(*json_bytes({"ok": True}))
        if path == "/api/playlists/items":
            playlist = playlists.remove_item(query.get("playlist_id") or "", {"site": query.get("site"), "id": query.get("id"), "season": query.get("season")})
            return self._send(*json_bytes({"ok": True, "playlist": playlist}))
        self._send(*json_bytes({"ok": False, "error": f"Route inconnue : {path}"}, 404))

    def _serve_static(self, relative: str):
        relative = posixpath.normpath(relative).lstrip("/")
        if relative in {".", ""}:
            relative = "index.html"
        target = (STATIC_DIR / relative).resolve()
        if STATIC_DIR not in target.parents and target != STATIC_DIR:
            raise UiError("Fichier statique interdit.", status=403)
        if not target.is_file():
            raise UiError("Fichier introuvable.", status=404)
        return self._serve_file(target)

    def _serve_file(self, path: Path, content_type: str | None = None):
        data = path.read_bytes()
        ctype = content_type or mimetypes.guess_type(str(path))[0] or "application/octet-stream"
        extra = {}
        range_header = self.headers.get("Range")
        if range_header and range_header.startswith("bytes=") and path.suffix in {".mp4", ".mkv", ".webm"}:
            size = len(data)
            start_s, _, end_s = range_header[6:].partition("-")
            start = int(start_s or 0)
            end = int(end_s or size - 1)
            end = min(end, size - 1)
            chunk = data[start : end + 1]
            self.send_response(206)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(len(chunk)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(chunk)
            return
        extra["Accept-Ranges"] = "bytes"
        self._send(200, ctype, data, extra)

    def _proxy(self, query: dict):
        url = query.get("url") or ""
        site = query.get("site") or ""
        if not url:
            raise UiError("URL de flux manquante.")
        response = proxy_request(url, site=site, range_header=self.headers.get("Range"))
        try:
            content_type = response.headers.get("Content-Type") or "application/octet-stream"
            final_url = response.geturl()
            status = getattr(response, "status", 200)
            if "mpegurl" in content_type or url.endswith(".m3u8") or ".m3u8" in url or final_url.endswith(".m3u8"):
                body = response.read().decode("utf-8", errors="replace")
                rewritten = rewrite_playlist(body, final_url, site).encode("utf-8")
                self._send(200, "application/vnd.apple.mpegurl", rewritten)
                return
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            length = response.headers.get("Content-Length")
            if length:
                self.send_header("Content-Length", length)
            content_range = response.headers.get("Content-Range")
            if content_range:
                self.send_header("Content-Range", content_range)
            self.send_header("Accept-Ranges", "bytes")
            self.end_headers()
            if self.command != "HEAD":
                while True:
                    chunk = response.read(64 * 1024)
                    if not chunk:
                        break
                    self.wfile.write(chunk)
        finally:
            response.close()


def make_server(host: str, port: int, state: AppState) -> ThreadingHTTPServer:
    handler = type("BoundUiHandler", (UiHandler,), {"state": state})
    httpd = ThreadingHTTPServer((host, port), handler)
    httpd.daemon_threads = True
    return httpd


def bind_with_fallback(host: str, port: int, state: AppState, attempts: int = 40):
    last_error = None
    for offset in range(attempts):
        candidate = port + offset
        try:
            httpd = make_server(host, candidate, state)
            return httpd, candidate, offset > 0
        except OSError as exc:
            last_error = exc
            continue
    try:
        httpd = make_server(host, 0, state)
        bound = httpd.server_address[1]
        return httpd, bound, True
    except OSError as exc:
        raise UiError(f"Impossible d'ouvrir un port HTTP : {last_error or exc}", status=500) from exc
