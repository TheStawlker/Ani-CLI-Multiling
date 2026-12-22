"""Téléchargements locaux via yt-dlp, ffmpeg ou curl."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import threading
import time
import uuid
from pathlib import Path
from urllib.parse import urlparse

from .errors import UiError
from .paths import download_dir, ui_data_dir
from .store import read_json, write_json

_LOCK = threading.Lock()
_JOBS: dict[str, dict] = {}
_PROCS: dict[str, subprocess.Popen] = {}


def _index_path() -> Path:
    return ui_data_dir() / "downloads.json"


def _safe_name(value: str) -> str:
    value = re.sub(r"[\\/:*?\"<>|]+", " ", value)
    value = re.sub(r"\s+", " ", value).strip()
    return value[:120] or "episode"


def choose_tool(url: str) -> str:
    hls = ".m3u8" in url or "m3u8" in url
    if hls and shutil.which("yt-dlp"):
        return "yt-dlp"
    if hls and shutil.which("ffmpeg"):
        return "ffmpeg"
    if shutil.which("curl") and not hls:
        return "curl"
    if shutil.which("yt-dlp"):
        return "yt-dlp"
    if shutil.which("ffmpeg"):
        return "ffmpeg"
    if shutil.which("curl"):
        return "curl"
    raise UiError("Aucun outil de téléchargement trouvé (yt-dlp, ffmpeg ou curl).")


def list_downloads() -> list[dict]:
    stored = read_json(_index_path(), {"items": []})
    items = stored.get("items") if isinstance(stored, dict) else []
    if not isinstance(items, list):
        items = []
    with _LOCK:
        live = {job["id"]: job for job in _JOBS.values()}
    merged = []
    seen = set()
    for job in list(live.values()) + items:
        if job["id"] in seen:
            continue
        seen.add(job["id"])
        merged.append(job)
    merged.sort(key=lambda row: float(row.get("created_at") or 0), reverse=True)
    return merged


def _persist() -> None:
    write_json(_index_path(), {"items": list_downloads()})


def _set_job(job_id: str, **fields) -> dict:
    with _LOCK:
        job = _JOBS.get(job_id) or {"id": job_id}
        job.update(fields)
        _JOBS[job_id] = job
        snapshot = dict(job)
    _persist()
    return snapshot


def start_download(payload: dict) -> dict:
    url = (payload.get("url") or "").strip()
    title = (payload.get("title") or "episode").strip()
    episode = str(payload.get("episode") or "").strip()
    if not url:
        raise UiError("Aucun flux à télécharger.")
    if not url.startswith(("http://", "https://", "file://")):
        raise UiError("URL de téléchargement invalide.")
    dest_dir = Path(payload.get("directory") or download_dir()).expanduser()
    dest_dir.mkdir(parents=True, exist_ok=True)
    filename = _safe_name(f"{title} Episode {episode}".strip()) + ".mp4"
    dest = dest_dir / filename
    tool = choose_tool(url)
    job_id = uuid.uuid4().hex[:12]
    job = {
        "id": job_id,
        "title": title,
        "episode": episode,
        "site": payload.get("site") or "",
        "anime_id": payload.get("anime_id") or payload.get("id") or "",
        "season": payload.get("season") or "",
        "url": url,
        "path": str(dest),
        "tool": tool,
        "status": "queued",
        "progress": 0,
        "error": None,
        "created_at": time.time(),
    }
    with _LOCK:
        _JOBS[job_id] = job
    thread = threading.Thread(target=_run_job, args=(job_id,), daemon=True)
    thread.start()
    _persist()
    return job


def _run_job(job_id: str) -> None:
    job = _JOBS[job_id]
    dest = Path(job["path"])
    url = job["url"]
    tool = job["tool"]
    _set_job(job_id, status="running", progress=1)
    try:
        if tool == "yt-dlp":
            cmd = [
                "yt-dlp",
                url,
                "--no-skip-unavailable-fragments",
                "--fragment-retries",
                "infinite",
                "-N",
                "16",
                "-o",
                str(dest),
            ]
        elif tool == "ffmpeg":
            cmd = [
                "ffmpeg",
                "-y",
                "-extension_picky",
                "0",
                "-loglevel",
                "error",
                "-stats",
                "-i",
                url,
                "-c",
                "copy",
                str(dest),
            ]
        else:
            cmd = ["curl", "-L", "--fail", "--retry", "3", "-o", str(dest), url]
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        with _LOCK:
            _PROCS[job_id] = proc
        stderr_chunks = []
        assert proc.stderr is not None
        while True:
            chunk = proc.stderr.read(256)
            if not chunk:
                break
            stderr_chunks.append(chunk)
            text = "".join(stderr_chunks)[-2000:]
            percent = _parse_progress(text)
            if percent is not None:
                _set_job(job_id, progress=percent, status="running")
        code = proc.wait()
        if proc.stdout:
            proc.stdout.close()
        if proc.stderr:
            proc.stderr.close()
        if code != 0 or not dest.is_file() or dest.stat().st_size == 0:
            err = "".join(stderr_chunks).strip() or f"{tool} a échoué (code {code})."
            _set_job(job_id, status="error", error=err.splitlines()[-1], progress=0)
            return
        _set_job(job_id, status="done", progress=100, error=None, size=dest.stat().st_size)
    except Exception as exc:  # noqa: BLE001
        _set_job(job_id, status="error", error=str(exc), progress=0)
    finally:
        with _LOCK:
            _PROCS.pop(job_id, None)


def _parse_progress(text: str) -> float | None:
    match = re.findall(r"(\d{1,3}(?:\.\d+)?)%", text)
    if match:
        try:
            return max(0.0, min(99.0, float(match[-1])))
        except ValueError:
            return None
    time_match = re.findall(r"time=(\d+):(\d+):(\d+(?:\.\d+)?)", text)
    if time_match:
        hours, minutes, seconds = time_match[-1]
        total = int(hours) * 3600 + int(minutes) * 60 + float(seconds)
        return max(1.0, min(95.0, total))
    return None


def get_download(job_id: str) -> dict:
    for job in list_downloads():
        if job.get("id") == job_id:
            return job
    raise UiError("Téléchargement introuvable.", status=404)


def local_file_for(job_id: str) -> Path:
    job = get_download(job_id)
    path = Path(job.get("path") or "")
    if job.get("status") != "done" or not path.is_file():
        raise UiError("Ce fichier n'est pas encore disponible hors ligne.", status=409)
    return path


def delete_download(job_id: str) -> None:
    job = get_download(job_id)
    path = Path(job.get("path") or "")
    if path.is_file():
        path.unlink()
    with _LOCK:
        _JOBS.pop(job_id, None)
    stored = [item for item in list_downloads() if item.get("id") != job_id]
    write_json(_index_path(), {"items": stored})
