"""Lancement du lecteur configuré ou de la CLI existante."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from ui.paths import ani_cli_bin
from ui.plugins import load_ui_config


class PlaybackError(Exception):
    """Impossible de démarrer la lecture."""


def detect_player(preferred: str | None = None) -> str | None:
    choice = (preferred or load_ui_config().get("player") or "auto").strip()
    if choice and choice != "auto":
        return choice
    env_player = os.environ.get("ANI_CLI_PLAYER")
    if env_player:
        return env_player
    for candidate in ("mpv", "vlc", "iina"):
        if shutil.which(candidate):
            return candidate
    return None


def _is_safe_media_url(url: str) -> bool:
    if url.startswith("/plugin-media/") or url.startswith("/media/"):
        return True
    parsed = urlparse(url)
    return parsed.scheme in {"http", "https", "file"}


def play_external(
    url: str,
    title: str,
    player: str | None = None,
    start: float | None = None,
) -> dict[str, Any]:
    if not url or not _is_safe_media_url(url):
        raise PlaybackError("URL de flux refusée")
    chosen = detect_player(player)
    if not chosen:
        raise PlaybackError("Aucun lecteur trouvé (mpv ou vlc). Utilisez la lecture navigateur.")
    flags = os.environ.get("ANI_CLI_PLAYER_FLAGS", "").split()
    flags = [f for f in flags if f]
    start_s = max(0.0, float(start or 0))
    if "mpv" in chosen:
        cmd = [chosen, f"--force-media-title={title}"]
        if start_s > 0:
            cmd.append(f"--start={start_s:.3f}")
        cmd.extend([*flags, url])
    elif "vlc" in chosen:
        cmd = [chosen, "--play-and-exit", f"--meta-title={title}"]
        if start_s > 0:
            cmd.append(f"--start-time={start_s:.3f}")
        cmd.extend([*flags, url])
    else:
        cmd = [chosen, *flags, url]
    try:
        subprocess.Popen(  # noqa: S603 — lecteur local choisi par l'utilisateur
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    except OSError as exc:
        raise PlaybackError(f"Échec du lecteur {chosen} : {exc}") from exc
    return {"ok": True, "player": chosen, "url": url, "title": title, "start": start_s}


def play_cli(
    query: str,
    episode: str | None = None,
    site: str | None = None,
    select_nth: str | None = None,
) -> dict[str, Any]:
    """Délègue la lecture à la CLI existante, sans modifier son scraping."""
    binary = ani_cli_bin()
    if not Path(binary).exists() and not shutil.which(str(binary)):
        raise PlaybackError("CLI ani-cli introuvable")
    cmd = [str(binary)]
    if site:
        cmd.extend(["--site", site])
    if select_nth:
        cmd.extend(["-S", str(select_nth)])
    if episode:
        cmd.extend(["-e", str(episode)])
    if query:
        cmd.append(query)
    env = os.environ.copy()
    env.setdefault("ANI_CLI_NO_DETACH", "0")
    try:
        proc = subprocess.Popen(  # noqa: S603
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL,
            start_new_session=True,
            env=env,
        )
    except OSError as exc:
        raise PlaybackError(f"Impossible de lancer la CLI : {exc}") from exc
    return {"ok": True, "pid": proc.pid, "command": cmd}
