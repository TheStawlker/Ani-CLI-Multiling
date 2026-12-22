#!/usr/bin/env python3
"""Serveur local léger pour l'interface style Netflix d'ani-cli."""

from __future__ import annotations

import argparse
import json
import mimetypes
import os
import posixpath
import socket
import sys
import threading
import traceback
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ui.downloads import MANAGER, DownloadError, download_dir, set_download_dir  # noqa: E402
from ui.history import (  # noqa: E402
    HistoryError,
    continue_watching,
    get_progress,
    list_entries,
    upsert_progress,
)
from ui.paths import STATIC_DIR, ani_cli_bin  # noqa: E402
from ui.playback import PlaybackError, detect_player, play_cli, play_external  # noqa: E402
from ui.playlists import (  # noqa: E402
    PlaylistError,
    add_item,
    create_playlist,
    delete_playlist,
    home_rows,
    list_playlists,
    remove_item,
    rename_playlist,
    reorder_items,
    reorder_playlists,
)
from ui.plugins import (  # noqa: E402
    PluginError,
    call_plugin,
    create_user_source,
    get_plugin,
    load_plugins,
    load_ui_config,
    resolved_base,
    save_ui_config,
    set_enabled,
    test_plugin,
)
from ui.resolver import resolve_source  # noqa: E402

UI_VERSION = "1.0.0"


def json_bytes(payload: Any, status: int = 200) -> tuple[int, bytes, str]:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    return status, body, "application/json; charset=utf-8"


def read_json(handler: BaseHTTPRequestHandler) -> dict[str, Any]:
    length = int(handler.headers.get("Content-Length") or 0)
    if length <= 0:
        return {}
    raw = handler.rfile.read(length)
    if not raw:
        return {}
    data = json.loads(raw.decode("utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Le corps JSON doit être un objet")
    return data


def lan_addresses() -> list[str]:
    found: list[str] = []
    try:
        hostname = socket.gethostname()
        for info in socket.getaddrinfo(hostname, None, socket.AF_INET):
            ip = info[4][0]
            if ip not in found and not ip.startswith("127."):
                found.append(ip)
    except OSError:
        pass
    try:
        probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        probe.connect(("1.1.1.1", 80))
        ip = probe.getsockname()[0]
        probe.close()
        if ip not in found and not ip.startswith("127."):
            found.append(ip)
    except OSError:
        pass
    return found


def ensure_demo_media() -> None:
    demo_dir = ROOT / "sources.d" / "demo-local"
    target = demo_dir / "demo.mp4"
    if target.is_file() and target.stat().st_size > 0:
        return
    ffmpeg = shutil_which("ffmpeg")
    if not ffmpeg or not demo_dir.is_dir():
        return
    font = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
    vf = "drawtext=text='Ani-CLI Demo':fontsize=42:fontcolor=white:x=(w-text_w)/2:y=(h-text_h)/2"
    if Path(font).is_file():
        vf = (
            f"drawtext=fontfile={font}:text='Ani-CLI Demo':"
            "fontsize=42:fontcolor=white:x=(w-text_w)/2:y=(h-text_h)/2"
        )
    cmd = [
        ffmpeg,
        "-y",
        "-f",
        "lavfi",
        "-i",
        "color=c=0x140808:s=1280x720:d=12",
        "-f",
        "lavfi",
        "-i",
        "sine=frequency=196:duration=12",
        "-vf",
        vf,
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-shortest",
        str(target),
    ]
    try:
        import subprocess

        subprocess.run(cmd, check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30)
    except Exception:
        return


def shutil_which(name: str) -> str | None:
    from shutil import which

    return which(name)


def collect_home() -> dict[str, Any]:
    plugins = load_plugins(include_disabled=False)
    featured = None
    rows: list[dict[str, Any]] = []
    resume = continue_watching()
    if resume:
        rows.append(
            {
                "id": "continue",
                "title": "Reprendre la lecture",
                "kind": "continue",
                "items": resume,
            }
        )
    for row in home_rows():
        hydrated = []
        for item in row.get("items") or []:
            hydrated.append(_hydrate_playlist_item(item))
        rows.append({**row, "kind": "playlist", "items": hydrated})
    errors = []
    for plugin in plugins:
        try:
            data = call_plugin(plugin, "home")
        except PluginError as exc:
            errors.append({"source": plugin["id"], "error": str(exc)})
            continue
        if not featured and data.get("featured"):
            featured = {**data["featured"], "source_id": plugin["id"]}
        for row in data.get("rows") or []:
            items = []
            for item in row.get("items") or []:
                items.append({**item, "source_id": plugin["id"]})
            rows.append(
                {
                    "id": f"{plugin['id']}:{row.get('id')}",
                    "title": row.get("title") or plugin["name"],
                    "kind": "source",
                    "source_id": plugin["id"],
                    "items": items,
                }
            )
        if not featured:
            items = data.get("items") or []
            if items:
                featured = {**items[0], "source_id": plugin["id"]}
    return {
        "featured": featured,
        "rows": rows,
        "errors": errors,
        "sources": [{"id": p["id"], "name": p["name"]} for p in plugins],
    }


def _hydrate_playlist_item(item: dict[str, Any]) -> dict[str, Any]:
    source_id = item.get("source_id")
    item_id = item.get("item_id")
    hydrated = dict(item)
    if not source_id or not item_id:
        return hydrated
    try:
        plugin = get_plugin(str(source_id))
        detail = call_plugin(plugin, "items", [str(item_id)])
        hydrated.update(
            {
                "id": detail.get("id") or item_id,
                "title": detail.get("title") or item.get("title"),
                "poster": detail.get("poster") or item.get("poster"),
                "synopsis": detail.get("synopsis"),
                "year": detail.get("year"),
                "kind": detail.get("kind") or item.get("kind"),
                "source_id": source_id,
            }
        )
    except PluginError:
        hydrated.setdefault("id", item_id)
    return hydrated


def search_all(query: str) -> dict[str, Any]:
    results = []
    errors = []
    for plugin in load_plugins(include_disabled=False):
        try:
            data = call_plugin(plugin, "search", [query])
        except PluginError as exc:
            errors.append({"source": plugin["id"], "error": str(exc)})
            continue
        for item in data.get("results") or []:
            results.append({**item, "source_id": plugin["id"], "source_name": plugin["name"]})
    return {"query": query, "results": results, "errors": errors}


def resolve_stream(source_id: str, item_id: str, episode_id: str) -> dict[str, Any]:
    plugin = get_plugin(source_id)
    stream = call_plugin(plugin, "stream", [item_id, episode_id])
    detail = {}
    try:
        detail = call_plugin(plugin, "items", [item_id])
    except PluginError:
        detail = {"id": item_id, "title": item_id}
    progress = get_progress(source_id, item_id, episode_id)
    stream["source_id"] = source_id
    stream["item_id"] = item_id
    stream["episode_id"] = episode_id
    stream["item"] = detail
    stream["resume"] = progress
    return stream


def public_plugins() -> list[dict[str, Any]]:
    out = []
    for plugin in load_plugins(include_disabled=True):
        resolution = None
        try:
            resolution = resolved_base(plugin, force=False)
        except Exception as exc:  # noqa: BLE001
            resolution = {"ok": False, "error": str(exc)}
        out.append(
            {
                "id": plugin["id"],
                "name": plugin["name"],
                "version": plugin["version"],
                "description": plugin["description"],
                "enabled": plugin["enabled"],
                "type": plugin["type"],
                "adapter": plugin["adapter"],
                "base_url": plugin["base_url"],
                "fallback_urls": plugin["fallback_urls"],
                "health_path": plugin["health_path"],
                "origin": plugin.get("origin"),
                "capabilities": plugin["capabilities"],
                "resolution": resolution,
            }
        )
    return out


class UiHandler(BaseHTTPRequestHandler):
    server_version = "ani-cli-ui/1.0"

    def log_message(self, fmt: str, *args: Any) -> None:
        sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

    def _send(self, status: int, body: bytes, content_type: str, extra: dict[str, str] | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if extra:
            for key, value in extra.items():
                self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, payload: Any, status: int = 200) -> None:
        code, body, ctype = json_bytes(payload, status)
        self._send(code, body, ctype)

    def _error(self, status: int, message: str) -> None:
        self._json({"ok": False, "error": message}, status)

    def do_HEAD(self) -> None:  # noqa: N802
        self.do_GET()

    def do_GET(self) -> None:  # noqa: N802
        try:
            self._dispatch_get()
        except Exception as exc:  # noqa: BLE001
            traceback.print_exc()
            self._error(500, str(exc))

    def do_POST(self) -> None:  # noqa: N802
        try:
            self._dispatch_post()
        except json.JSONDecodeError:
            self._error(400, "JSON invalide")
        except (PluginError, HistoryError, PlaylistError, DownloadError, PlaybackError, ValueError) as exc:
            self._error(400, str(exc))
        except Exception as exc:  # noqa: BLE001
            traceback.print_exc()
            self._error(500, str(exc))

    def do_DELETE(self) -> None:  # noqa: N802
        try:
            self._dispatch_delete()
        except (PluginError, PlaylistError, DownloadError, ValueError) as exc:
            self._error(400, str(exc))
        except Exception as exc:  # noqa: BLE001
            traceback.print_exc()
            self._error(500, str(exc))

    def _dispatch_get(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        query = urllib.parse.parse_qs(parsed.query)

        if path == "/api/health":
            self._json({"ok": True, "version": UI_VERSION, "player": detect_player()})
            return
        if path == "/api/home":
            self._json(collect_home())
            return
        if path == "/api/search":
            q = (query.get("q") or [""])[0]
            self._json(search_all(q))
            return
        if path == "/api/item":
            source_id = (query.get("source") or [""])[0]
            item_id = (query.get("id") or [""])[0]
            plugin = get_plugin(source_id)
            detail = call_plugin(plugin, "items", [item_id])
            episodes = call_plugin(plugin, "episodes", [item_id])
            detail["source_id"] = source_id
            detail["episodes"] = episodes.get("episodes") or detail.get("episodes") or []
            self._json(detail)
            return
        if path == "/api/sources":
            self._json({"sources": public_plugins()})
            return
        if path == "/api/history":
            self._json({"entries": list_entries(), "continue": continue_watching()})
            return
        if path == "/api/progress":
            source_id = (query.get("source") or [""])[0]
            item_id = (query.get("id") or [""])[0]
            episode_id = (query.get("episode") or [""])[0]
            self._json({"progress": get_progress(source_id, item_id, episode_id)})
            return
        if path == "/api/playlists":
            self._json({"playlists": list_playlists()})
            return
        if path == "/api/downloads":
            self._json({"jobs": MANAGER.list_jobs(), "files": MANAGER.list_files(), "download_dir": str(download_dir())})
            return
        if path == "/api/settings":
            cfg = load_ui_config()
            self._json(
                {
                    "player": cfg.get("player") or "auto",
                    "resolver_ttl": cfg.get("resolver_ttl"),
                    "download_dir": str(download_dir()),
                    "detected_player": detect_player(),
                    "cli": str(ani_cli_bin()),
                }
            )
            return
        if path.startswith("/plugin-media/"):
            self._serve_plugin_media(path)
            return
        if path.startswith("/downloads/file/"):
            self._serve_download(path)
            return
        if path.startswith("/api/"):
            self._error(404, "Route API inconnue")
            return
        self._serve_static(path)

    def _dispatch_post(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        payload = read_json(self)

        if path == "/api/play":
            stream = resolve_stream(payload["source_id"], payload["item_id"], str(payload["episode_id"]))
            mode = payload.get("mode") or "browser"
            start = payload.get("start")
            if start is None and stream.get("resume") and not payload.get("from_start"):
                start = stream["resume"].get("position") or 0
            result = {"ok": True, "stream": stream, "mode": mode, "start": start or 0}
            if mode == "player":
                url = stream.get("url") or ""
                abs_url = self._absolute_media(url)
                result["playback"] = play_external(
                    abs_url,
                    stream.get("title") or "ani-cli",
                    start=float(start or 0),
                )
            self._json(result)
            return
        if path == "/api/cli/play":
            self._json(
                play_cli(
                    query=str(payload.get("query") or ""),
                    episode=payload.get("episode"),
                    site=payload.get("site"),
                    select_nth=payload.get("select_nth"),
                )
            )
            return
        if path == "/api/progress":
            self._json({"ok": True, "entry": upsert_progress(payload)})
            return
        if path == "/api/sources":
            created = create_user_source(payload)
            self._json({"ok": True, "source": created})
            return
        if path.startswith("/api/sources/") and path.endswith("/enable"):
            source_id = path.split("/")[3]
            self._json({"ok": True, "source": set_enabled(source_id, True)})
            return
        if path.startswith("/api/sources/") and path.endswith("/disable"):
            source_id = path.split("/")[3]
            self._json({"ok": True, "source": set_enabled(source_id, False)})
            return
        if path.startswith("/api/sources/") and path.endswith("/test"):
            source_id = path.split("/")[3]
            self._json(test_plugin(source_id))
            return
        if path.startswith("/api/sources/") and path.endswith("/refresh"):
            source_id = path.split("/")[3]
            plugin = get_plugin(source_id)
            self._json({"ok": True, "resolution": resolve_source(plugin, force=True)})
            return
        if path == "/api/playlists":
            self._json({"ok": True, "playlist": create_playlist(str(payload.get("name") or ""))})
            return
        if path == "/api/playlists/reorder":
            self._json({"ok": True, "playlists": reorder_playlists(list(payload.get("ids") or []))})
            return
        if path.startswith("/api/playlists/") and path.endswith("/rename"):
            playlist_id = path.split("/")[3]
            self._json({"ok": True, "playlist": rename_playlist(playlist_id, str(payload.get("name") or ""))})
            return
        if path.startswith("/api/playlists/") and path.endswith("/items"):
            playlist_id = path.split("/")[3]
            self._json({"ok": True, "playlist": add_item(playlist_id, payload)})
            return
        if path.startswith("/api/playlists/") and path.endswith("/reorder"):
            playlist_id = path.split("/")[3]
            self._json({"ok": True, "playlist": reorder_items(playlist_id, list(payload.get("keys") or []))})
            return
        if path == "/api/downloads":
            stream = resolve_stream(payload["source_id"], payload["item_id"], str(payload["episode_id"]))
            job = MANAGER.start(
                source_id=payload["source_id"],
                item_id=payload["item_id"],
                episode_id=str(payload["episode_id"]),
                url=stream.get("url") or "",
                title=stream.get("title") or payload["item_id"],
                background=not bool(payload.get("wait")),
            )
            self._json({"ok": True, "job": job})
            return
        if path.startswith("/api/downloads/") and path.endswith("/cancel"):
            job_id = path.split("/")[3]
            self._json({"ok": True, "job": MANAGER.cancel(job_id)})
            return
        if path == "/api/settings":
            cfg = load_ui_config()
            if "player" in payload:
                cfg["player"] = payload["player"]
            if "resolver_ttl" in payload:
                cfg["resolver_ttl"] = int(payload["resolver_ttl"])
            if "download_dir" in payload:
                set_download_dir(str(payload["download_dir"]))
                cfg = load_ui_config()
            save_ui_config(cfg)
            self._json({"ok": True, "settings": cfg, "download_dir": str(download_dir())})
            return
        self._error(404, "Route API inconnue")

    def _dispatch_delete(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        query = urllib.parse.parse_qs(parsed.query)
        if path.startswith("/api/playlists/") and "/items" in path:
            playlist_id = path.split("/")[3]
            source_id = (query.get("source") or [""])[0]
            item_id = (query.get("id") or [""])[0]
            self._json({"ok": True, "playlist": remove_item(playlist_id, source_id, item_id)})
            return
        if path.startswith("/api/playlists/"):
            playlist_id = path.split("/")[3]
            delete_playlist(playlist_id)
            self._json({"ok": True})
            return
        self._error(404, "Route API inconnue")

    def _absolute_media(self, url: str) -> str:
        if url.startswith("/"):
            host = self.headers.get("Host") or "127.0.0.1"
            return f"http://{host}{url}"
        return url

    def _serve_static(self, path: str) -> None:
        rel = path.lstrip("/") or "index.html"
        rel = posixpath.normpath(rel)
        if rel.startswith(".."):
            self._error(403, "Chemin interdit")
            return
        target = (STATIC_DIR / rel).resolve()
        static_root = STATIC_DIR.resolve()
        if static_root not in target.parents and target != static_root:
            self._error(403, "Chemin interdit")
            return
        if target.is_dir():
            target = target / "index.html"
        if not target.is_file():
            if path == "/" or "." not in Path(path).name:
                target = STATIC_DIR / "index.html"
            else:
                self._error(404, "Fichier introuvable")
                return
        self._send_file(target)

    def _serve_plugin_media(self, path: str) -> None:
        parts = path.strip("/").split("/")
        if len(parts) < 3:
            self._error(404, "Média introuvable")
            return
        source_id = parts[1]
        rel = "/".join(parts[2:])
        plugin = get_plugin(source_id)
        root = Path(plugin["directory"]).resolve()
        target = (root / rel).resolve()
        if root not in target.parents and target != root:
            self._error(403, "Chemin interdit")
            return
        if not target.is_file():
            self._error(404, "Média introuvable")
            return
        self._send_file(target, allow_range=True)

    def _serve_download(self, path: str) -> None:
        rel = urllib.parse.unquote(path[len("/downloads/file/") :])
        rel = posixpath.normpath(rel)
        if rel.startswith(".."):
            self._error(403, "Chemin interdit")
            return
        root = download_dir().resolve()
        target = (root / rel).resolve()
        if root not in target.parents and target != root:
            self._error(403, "Chemin interdit")
            return
        if not target.is_file():
            self._error(404, "Fichier introuvable")
            return
        self._send_file(target, allow_range=True)

    def _send_file(self, target: Path, allow_range: bool = False) -> None:
        ctype = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
        data = target.read_bytes()
        size = len(data)
        range_header = self.headers.get("Range") if allow_range else None
        if range_header and range_header.startswith("bytes="):
            spec = range_header.split("=", 1)[1]
            start_s, _, end_s = spec.partition("-")
            start = int(start_s or 0)
            end = int(end_s) if end_s else size - 1
            end = min(end, size - 1)
            if start >= size or start < 0:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{size}")
                self.end_headers()
                return
            chunk = data[start : end + 1]
            self.send_response(206)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(chunk)))
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.send_header("Accept-Ranges", "bytes")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(chunk)
            return
        extra = {"Accept-Ranges": "bytes"} if allow_range else None
        self._send(200, data, ctype, extra)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ani-cli-ui",
        description="Interface web locale style Netflix pour ani-cli (sources custom uniquement).",
    )
    parser.add_argument("--host", default="127.0.0.1", help="Adresse d'écoute (0.0.0.0 pour le réseau local / TV)")
    parser.add_argument("--port", type=int, default=8765, help="Port HTTP (défaut: 8765)")
    parser.add_argument("--no-open", action="store_true", help="Ne pas afficher d'invite d'ouverture")
    sub = parser.add_subparsers(dest="command")

    sources = sub.add_parser("sources", help="Gérer les sources custom")
    sources_sub = sources.add_subparsers(dest="sources_cmd")
    sources_sub.add_parser("list", help="Lister les sources")
    en = sources_sub.add_parser("enable", help="Activer une source")
    en.add_argument("source_id")
    dis = sources_sub.add_parser("disable", help="Désactiver une source")
    dis.add_argument("source_id")
    tst = sources_sub.add_parser("test", help="Tester une source")
    tst.add_argument("source_id")
    ref = sources_sub.add_parser("refresh", help="Rafraîchir la résolution de domaine")
    ref.add_argument("source_id")

    dl = sub.add_parser("download", help="Télécharger un épisode depuis une source custom")
    dl.add_argument("--source", required=True)
    dl.add_argument("--item", required=True)
    dl.add_argument("--episode", required=True)
    dl.add_argument("--dir", dest="download_dir")

    dls = sub.add_parser("downloads", help="Lister les téléchargements")
    dls.add_argument("downloads_cmd", nargs="?", default="list")

    hist = sub.add_parser("history", help="Afficher l'historique de visionnage")
    hist.add_argument("--continue", dest="continue_only", action="store_true")

    pl = sub.add_parser("playlists", help="Gérer les playlists")
    pl_sub = pl.add_subparsers(dest="playlists_cmd")
    pl_sub.add_parser("list")
    plc = pl_sub.add_parser("create")
    plc.add_argument("name")
    plr = pl_sub.add_parser("rename")
    plr.add_argument("playlist_id")
    plr.add_argument("name")
    return parser


def run_cli(args: argparse.Namespace) -> int:
    if args.command == "sources":
        cmd = args.sources_cmd or "list"
        if cmd == "list":
            for plugin in public_plugins():
                flag = "on " if plugin["enabled"] else "off"
                resolved = (plugin.get("resolution") or {}).get("resolved_url") or plugin.get("base_url") or "local"
                print(f"{plugin['id']:20} [{flag}] {plugin['name']}  {resolved}")
            return 0
        if cmd == "enable":
            set_enabled(args.source_id, True)
            print(f"Source activée : {args.source_id}")
            return 0
        if cmd == "disable":
            set_enabled(args.source_id, False)
            print(f"Source désactivée : {args.source_id}")
            return 0
        if cmd == "test":
            report = test_plugin(args.source_id)
            print(json.dumps(report, indent=2, ensure_ascii=False))
            return 0 if report.get("ok") else 1
        if cmd == "refresh":
            plugin = get_plugin(args.source_id)
            print(json.dumps(resolve_source(plugin, force=True), indent=2, ensure_ascii=False))
            return 0
        print("Usage: ani-cli-ui sources [list|enable|disable|test|refresh]")
        return 2
    if args.command == "download":
        if args.download_dir:
            set_download_dir(args.download_dir)
        stream = resolve_stream(args.source, args.item, args.episode)
        job = MANAGER.start(
            source_id=args.source,
            item_id=args.item,
            episode_id=args.episode,
            url=stream.get("url") or "",
            title=stream.get("title") or args.item,
            background=False,
        )
        print(json.dumps(job, indent=2, ensure_ascii=False))
        return 0 if job.get("status") == "done" else 1
    if args.command == "downloads":
        print(json.dumps({"jobs": MANAGER.list_jobs(), "files": MANAGER.list_files()}, indent=2, ensure_ascii=False))
        return 0
    if args.command == "history":
        rows = continue_watching() if args.continue_only else list_entries()
        print(json.dumps(rows, indent=2, ensure_ascii=False))
        return 0
    if args.command == "playlists":
        cmd = args.playlists_cmd or "list"
        if cmd == "list":
            print(json.dumps(list_playlists(), indent=2, ensure_ascii=False))
            return 0
        if cmd == "create":
            print(json.dumps(create_playlist(args.name), indent=2, ensure_ascii=False))
            return 0
        if cmd == "rename":
            print(json.dumps(rename_playlist(args.playlist_id, args.name), indent=2, ensure_ascii=False))
            return 0
        print("Usage: ani-cli-ui playlists [list|create|rename]")
        return 2
    return -1


def serve(host: str, port: int) -> None:
    ensure_demo_media()
    download_dir()
    httpd = ThreadingHTTPServer((host, port), UiHandler)
    print(f"ani-cli-ui {UI_VERSION}")
    print(f"Interface locale : http://127.0.0.1:{port}/")
    if host in {"0.0.0.0", "::"}:
        for ip in lan_addresses():
            print(f"Réseau local / TV : http://{ip}:{port}/")
        print("Sur Android TV / Smart TV, ouvrez l'une de ces adresses dans le navigateur.")
    print("CLI existante inchangée : ani-cli")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nArrêt de l'interface.")
    finally:
        httpd.server_close()


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command:
        code = run_cli(args)
        if code >= 0:
            return code
    serve(args.host, args.port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
