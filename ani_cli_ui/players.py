"""Lancement des lecteurs externes et de la CLI réelle."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

from .errors import UiError


def available_players() -> dict:
    return {
        "mpv": bool(shutil.which("mpv")),
        "vlc": bool(shutil.which("vlc")),
        "html5": True,
    }


def play_external(url: str, title: str, player: str = "mpv") -> dict:
    if not url:
        raise UiError("Aucun flux à lire.")
    player = (player or "mpv").lower()
    if player == "mpv":
        binary = shutil.which("mpv")
        if not binary:
            raise UiError("mpv est introuvable. Installez mpv ou utilisez le lecteur intégré.")
        cmd = [binary, f"--force-media-title={title}", url]
    elif player == "vlc":
        binary = shutil.which("vlc")
        if not binary:
            raise UiError("VLC est introuvable. Installez VLC ou utilisez le lecteur intégré.")
        cmd = [binary, "--play-and-exit", f"--meta-title={title}", url]
    else:
        raise UiError(f"Lecteur externe inconnu : {player}")
    try:
        proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError as exc:
        raise UiError(f"Impossible de lancer {player} : {exc}") from exc
    return {"ok": True, "player": player, "pid": proc.pid}


def launch_cli(ani_cli: Path, payload: dict) -> dict:
    query = (payload.get("query") or payload.get("title") or "").strip()
    site = (payload.get("site") or "anidb").strip()
    episode = str(payload.get("episode") or "").strip()
    index = str(payload.get("index") or "1").strip()
    if not query:
        raise UiError("Indiquez le titre à ouvrir dans ani-cli.")
    if not ani_cli.is_file():
        raise UiError("Le script ani-cli est introuvable.", status=500)
    cmd = [str(ani_cli), "--site", site, "-S", index]
    if episode:
        cmd += ["-e", episode]
    if payload.get("mode") == "dub":
        cmd.append("--dub")
    cmd.append(query)
    env = os.environ.copy()
    try:
        proc = subprocess.Popen(cmd, env=env)
    except OSError as exc:
        raise UiError(f"Impossible de lancer ani-cli : {exc}") from exc
    return {"ok": True, "pid": proc.pid, "command": cmd}
