"""Prépare un fichier local lisible par le lecteur HTML5 à partir d'un flux HLS."""

from __future__ import annotations

import hashlib
import shutil
import subprocess
from pathlib import Path

from .errors import UiError
from .failover import USER_AGENT
from .paths import ui_cache_dir
from .proxy import REFERERS, validate_media_url


def prepare_html5_file(url: str, site: str = "") -> Path:
    url = validate_media_url(url)
    cache = ui_cache_dir() / "html5"
    cache.mkdir(parents=True, exist_ok=True)
    dest = cache / (hashlib.sha1(url.encode("utf-8")).hexdigest() + ".mp4")
    if dest.is_file() and dest.stat().st_size > 1024:
        return dest
    if not shutil.which("ffmpeg"):
        raise UiError("ffmpeg est requis pour lire un flux HLS dans le navigateur. Utilisez mpv ou VLC.")
    tmp = dest.with_suffix(".part.mp4")
    referer = REFERERS.get(site, url)
    cmd = [
        "ffmpeg",
        "-y",
        "-user_agent",
        USER_AGENT,
        "-headers",
        f"Referer: {referer}\r\n",
        "-i",
        url,
        "-c",
        "copy",
        "-bsf:a",
        "aac_adtstoasc",
        "-movflags",
        "+faststart",
        str(tmp),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    if proc.returncode != 0 or not tmp.is_file() or tmp.stat().st_size == 0:
        if tmp.exists():
            tmp.unlink()
        err = (proc.stderr or "ffmpeg a échoué").strip().splitlines()
        raise UiError("Impossible de préparer le flux pour le lecteur intégré : " + (err[-1] if err else "erreur ffmpeg"), status=502)
    tmp.replace(dest)
    return dest
