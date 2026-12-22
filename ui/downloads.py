"""Téléchargement local des flux résolus par les sources custom.

Outils utilisés, dans l'ordre : copie locale, yt-dlp, ffmpeg, curl.
Aucune URL tierce n'est codée en dur.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse
from urllib.request import Request, urlopen

from ui.paths import ROOT, atomic_write_json, default_download_dir, downloads_state_path
from ui.plugins import load_ui_config, save_ui_config

SAFE_NAME = re.compile(r"[^A-Za-z0-9._-]+")
USER_AGENT = "ani-cli-ui/1.0 (local-download)"


class DownloadError(Exception):
    """Échec de téléchargement."""


def _now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def download_dir() -> Path:
    cfg = load_ui_config()
    raw = cfg.get("download_dir") or str(default_download_dir())
    path = Path(str(raw)).expanduser()
    path.mkdir(parents=True, exist_ok=True)
    return path


def set_download_dir(path: str) -> Path:
    target = Path(path).expanduser()
    if not str(target):
        raise DownloadError("Dossier de téléchargement invalide")
    target.mkdir(parents=True, exist_ok=True)
    cfg = load_ui_config()
    cfg["download_dir"] = str(target)
    save_ui_config(cfg)
    return target


def _safe_filename(text: str) -> str:
    cleaned = SAFE_NAME.sub("-", text.strip()).strip("-._")
    return (cleaned or "video")[:80]


def detect_tool(url: str) -> str:
    parsed = urlparse(url)
    if parsed.scheme in {"", "file"} or url.startswith("/"):
        return "copy"
    if shutil.which("yt-dlp") and (url.endswith(".m3u8") or "m3u8" in url or parsed.scheme in {"http", "https"}):
        # yt-dlp gère mp4 et HLS ; on le préfère s'il est présent
        return "yt-dlp"
    if shutil.which("ffmpeg") and (".m3u8" in url or url.endswith(".mpd")):
        return "ffmpeg"
    if shutil.which("curl"):
        return "curl"
    return "python"


def _load_state() -> dict[str, Any]:
    path = downloads_state_path()
    if not path.is_file():
        return {"jobs": []}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"jobs": []}
    if not isinstance(data, dict):
        return {"jobs": []}
    data.setdefault("jobs", [])
    return data


def _save_state(data: dict[str, Any]) -> None:
    atomic_write_json(downloads_state_path(), data)


class DownloadManager:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._cancel: dict[str, threading.Event] = {}
        self._procs: dict[str, subprocess.Popen[Any]] = {}

    def list_jobs(self) -> list[dict[str, Any]]:
        with self._lock:
            jobs = list(_load_state().get("jobs") or [])
        jobs.sort(key=lambda j: j.get("created_at") or "", reverse=True)
        return jobs

    def get_job(self, job_id: str) -> dict[str, Any]:
        for job in self.list_jobs():
            if job.get("id") == job_id:
                return job
        raise DownloadError(f"Téléchargement introuvable : {job_id}")

    def list_files(self) -> list[dict[str, Any]]:
        root = download_dir()
        files = []
        if not root.is_dir():
            return files
        for path in sorted(root.rglob("*")):
            if path.is_file() and path.suffix.lower() in {".mp4", ".mkv", ".webm", ".ts", ".m4v"}:
                files.append(
                    {
                        "name": path.name,
                        "path": str(path),
                        "rel": str(path.relative_to(root)),
                        "size": path.stat().st_size,
                        "mtime": path.stat().st_mtime,
                    }
                )
        files.sort(key=lambda f: f["mtime"], reverse=True)
        return files

    def _update(self, job_id: str, **fields: Any) -> dict[str, Any]:
        with self._lock:
            data = _load_state()
            job = None
            for item in data["jobs"]:
                if item.get("id") == job_id:
                    item.update(fields)
                    item["updated_at"] = _now_iso()
                    job = item
                    break
            if job is None:
                raise DownloadError(f"Téléchargement introuvable : {job_id}")
            _save_state(data)
            return dict(job)

    def start(
        self,
        *,
        source_id: str,
        item_id: str,
        episode_id: str,
        url: str,
        title: str,
        background: bool = True,
    ) -> dict[str, Any]:
        if not url:
            raise DownloadError("Aucun flux à télécharger")
        job_id = uuid.uuid4().hex[:12]
        filename = f"{_safe_filename(source_id)}-{_safe_filename(item_id)}-ep{_safe_filename(episode_id)}.mp4"
        dest = download_dir() / filename
        job = {
            "id": job_id,
            "source_id": source_id,
            "item_id": item_id,
            "episode_id": episode_id,
            "title": title,
            "url": url,
            "tool": detect_tool(url),
            "status": "queued",
            "progress": 0.0,
            "bytes_done": 0,
            "bytes_total": 0,
            "path": str(dest),
            "error": None,
            "created_at": _now_iso(),
            "updated_at": _now_iso(),
        }
        with self._lock:
            data = _load_state()
            data["jobs"].insert(0, job)
            data["jobs"] = data["jobs"][:100]
            _save_state(data)
            self._cancel[job_id] = threading.Event()
        if background:
            thread = threading.Thread(target=self._run, args=(job_id,), daemon=True)
            thread.start()
        else:
            self._run(job_id)
        return self.get_job(job_id)

    def cancel(self, job_id: str) -> dict[str, Any]:
        event = self._cancel.get(job_id)
        if event:
            event.set()
        proc = self._procs.get(job_id)
        if proc and proc.poll() is None:
            proc.terminate()
        job = self.get_job(job_id)
        if job.get("status") in {"queued", "running"}:
            return self._update(job_id, status="cancelled", error="Annulé par l'utilisateur")
        return job

    def _cancelled(self, job_id: str) -> bool:
        event = self._cancel.get(job_id)
        return bool(event and event.is_set())

    def _run(self, job_id: str) -> None:
        job = self.get_job(job_id)
        dest = Path(job["path"])
        dest.parent.mkdir(parents=True, exist_ok=True)
        self._update(job_id, status="running", progress=1.0)
        try:
            tool = job.get("tool") or detect_tool(job["url"])
            if tool == "copy":
                self._copy_local(job_id, job["url"], dest)
            elif tool == "yt-dlp":
                self._run_ytdlp(job_id, job["url"], dest)
            elif tool == "ffmpeg":
                self._run_ffmpeg(job_id, job["url"], dest)
            elif tool == "curl":
                self._run_curl(job_id, job["url"], dest)
            else:
                self._run_python(job_id, job["url"], dest)
            if self._cancelled(job_id):
                if dest.exists():
                    dest.unlink(missing_ok=True)
                self._update(job_id, status="cancelled", error="Annulé par l'utilisateur")
                return
            if not dest.is_file() or dest.stat().st_size <= 0:
                raise DownloadError("Fichier téléchargé vide ou absent")
            self._update(job_id, status="done", progress=100.0, bytes_done=dest.stat().st_size)
        except Exception as exc:  # noqa: BLE001 — statut d'échec exposé à l'UI
            if dest.exists() and dest.stat().st_size == 0:
                dest.unlink(missing_ok=True)
            status = "cancelled" if self._cancelled(job_id) else "error"
            self._update(job_id, status=status, error=str(exc))
        finally:
            self._procs.pop(job_id, None)

    def _local_path(self, url: str) -> Path:
        if url.startswith("/plugin-media/"):
            parts = url.strip("/").split("/")
            # plugin-media / source_id / filename
            if len(parts) < 3:
                raise DownloadError("Chemin média plugin invalide")
            source_id = parts[1]
            rel = "/".join(parts[2:])
            from ui.plugins import get_plugin

            plugin = get_plugin(source_id)
            path = (Path(plugin["directory"]) / rel).resolve()
            root = Path(plugin["directory"]).resolve()
            if root not in path.parents and path != root:
                raise DownloadError("Chemin média hors plugin")
            return path
        if url.startswith("/media/"):
            path = (ROOT / "ui" / "static" / url.lstrip("/")).resolve()
            return path
        parsed = urlparse(url)
        if parsed.scheme == "file":
            return Path(unquote(parsed.path))
        if parsed.scheme == "":
            return Path(url)
        raise DownloadError("URL locale non reconnue")

    def _copy_local(self, job_id: str, url: str, dest: Path) -> None:
        src = self._local_path(url)
        if not src.is_file():
            raise DownloadError(f"Fichier source introuvable : {src}")
        total = src.stat().st_size
        done = 0
        with src.open("rb") as incoming, dest.open("wb") as outgoing:
            while True:
                if self._cancelled(job_id):
                    return
                chunk = incoming.read(64 * 1024)
                if not chunk:
                    break
                outgoing.write(chunk)
                done += len(chunk)
                progress = (done / total * 100) if total else 0
                self._update(job_id, bytes_done=done, bytes_total=total, progress=round(progress, 1))

    def _run_python(self, job_id: str, url: str, dest: Path) -> None:
        request = Request(url, headers={"User-Agent": USER_AGENT})
        with urlopen(request, timeout=30) as response, dest.open("wb") as outgoing:  # noqa: S310
            total = int(response.headers.get("Content-Length") or 0)
            done = 0
            while True:
                if self._cancelled(job_id):
                    return
                chunk = response.read(64 * 1024)
                if not chunk:
                    break
                outgoing.write(chunk)
                done += len(chunk)
                progress = (done / total * 100) if total else min(99.0, done / 1024)
                self._update(
                    job_id,
                    bytes_done=done,
                    bytes_total=total,
                    progress=round(float(progress), 1),
                )

    def _run_curl(self, job_id: str, url: str, dest: Path) -> None:
        cmd = [
            "curl",
            "-L",
            "--fail",
            "--retry",
            "2",
            "-A",
            USER_AGENT,
            "--output",
            str(dest),
            url,
        ]
        self._run_process(job_id, cmd)

    def _run_ytdlp(self, job_id: str, url: str, dest: Path) -> None:
        cmd = [
            "yt-dlp",
            "--no-playlist",
            "-o",
            str(dest),
            url,
        ]
        self._run_process(job_id, cmd)

    def _run_ffmpeg(self, job_id: str, url: str, dest: Path) -> None:
        cmd = [
            "ffmpeg",
            "-y",
            "-i",
            url,
            "-c",
            "copy",
            str(dest),
        ]
        self._run_process(job_id, cmd)

    def _run_process(self, job_id: str, cmd: list[str]) -> None:
        proc = subprocess.Popen(  # noqa: S603
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        self._procs[job_id] = proc
        last_progress = 5.0
        assert proc.stdout is not None
        while True:
            if self._cancelled(job_id):
                proc.terminate()
                break
            line = proc.stdout.readline()
            if not line and proc.poll() is not None:
                break
            last_progress = min(95.0, last_progress + 1.5)
            self._update(job_id, progress=round(last_progress, 1))
        code = proc.wait()
        if self._cancelled(job_id):
            return
        if code != 0:
            raise DownloadError(f"{cmd[0]} a échoué (code {code})")


MANAGER = DownloadManager()
