"""Chemins XDG et répertoires du projet pour l'interface locale."""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
UI_DIR = Path(__file__).resolve().parent
STATIC_DIR = UI_DIR / "static"
REPO_SOURCES_DIR = ROOT / "sources.d"


def _xdg(env_name: str, fallback: Path) -> Path:
    raw = os.environ.get(env_name)
    return Path(raw).expanduser() if raw else fallback


def config_home() -> Path:
    override = os.environ.get("ANI_CLI_UI_CONFIG_DIR")
    if override:
        return Path(override).expanduser()
    return _xdg("XDG_CONFIG_HOME", Path.home() / ".config") / "ani-cli"


def cache_home() -> Path:
    override = os.environ.get("ANI_CLI_UI_CACHE_DIR")
    if override:
        return Path(override).expanduser()
    return _xdg("XDG_CACHE_HOME", Path.home() / ".cache") / "ani-cli"


def state_home() -> Path:
    override = os.environ.get("ANI_CLI_UI_STATE_DIR")
    if override:
        return Path(override).expanduser()
    return _xdg("XDG_STATE_HOME", Path.home() / ".local" / "state") / "ani-cli"


def user_sources_dir() -> Path:
    override = os.environ.get("ANI_CLI_UI_SOURCES")
    if override:
        return Path(override).expanduser()
    return config_home() / "sources.d"


def ui_config_path() -> Path:
    override = os.environ.get("ANI_CLI_UI_CONFIG")
    if override:
        return Path(override).expanduser()
    return config_home() / "ui.json"


def resolver_cache_path() -> Path:
    return cache_home() / "ui-resolver.json"


def history_path() -> Path:
    return state_home() / "ui-history.json"


def playlists_path() -> Path:
    return state_home() / "ui-playlists.json"


def downloads_state_path() -> Path:
    return state_home() / "ui-downloads.json"


def default_download_dir() -> Path:
    override = os.environ.get("ANI_CLI_UI_DOWNLOAD_DIR") or os.environ.get("ANI_CLI_DOWNLOAD_DIR")
    if override:
        return Path(override).expanduser()
    return Path.home() / "Videos" / "ani-cli"


def cli_history_path() -> Path:
    override = os.environ.get("ANI_CLI_HIST_DIR")
    if override:
        return Path(override).expanduser() / "ani-hsts"
    return state_home() / "ani-hsts"


def atomic_write_json(path: Path, payload: Any) -> None:
    """Écrit un JSON de façon atomique, sans collision entre threads."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(path)


def ani_cli_bin() -> Path:
    env = os.environ.get("ANI_CLI_BIN")
    if env:
        return Path(env).expanduser()
    local = ROOT / "ani-cli"
    if local.is_file():
        return local
    return Path("ani-cli")
