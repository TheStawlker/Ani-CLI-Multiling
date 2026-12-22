"""Chemins XDG et dossiers portables de l'interface."""

from __future__ import annotations

import os
from pathlib import Path


def _env_path(name: str, default: Path) -> Path:
    raw = os.environ.get(name)
    if raw:
        return Path(raw).expanduser()
    return default


def home_dir() -> Path:
    return Path(os.environ.get("HOME") or Path.home()).expanduser()


def xdg_config_home() -> Path:
    return _env_path("XDG_CONFIG_HOME", home_dir() / ".config")


def xdg_data_home() -> Path:
    return _env_path("XDG_DATA_HOME", home_dir() / ".local" / "share")


def xdg_cache_home() -> Path:
    return _env_path("XDG_CACHE_HOME", home_dir() / ".cache")


def xdg_state_home() -> Path:
    return _env_path("XDG_STATE_HOME", home_dir() / ".local" / "state")


def ui_config_dir() -> Path:
    return xdg_config_home() / "ani-cli-ui"


def ui_data_dir() -> Path:
    return xdg_data_home() / "ani-cli-ui"


def ui_cache_dir() -> Path:
    return xdg_cache_home() / "ani-cli-ui"


def ani_cli_hist_dir() -> Path:
    raw = os.environ.get("ANI_CLI_HIST_DIR")
    if raw:
        return Path(raw).expanduser()
    return xdg_state_home() / "ani-cli"


def ani_cli_config_file() -> Path:
    raw = os.environ.get("ANI_CLI_CONFIG")
    if raw:
        return Path(raw).expanduser()
    return xdg_config_home() / "ani-cli" / "ani-cli.conf"


def download_dir() -> Path:
    raw = os.environ.get("ANI_CLI_DOWNLOAD_DIR")
    if raw:
        return Path(raw).expanduser()
    configured = ui_config_dir() / "download_dir"
    if configured.is_file():
        text = configured.read_text(encoding="utf-8").strip()
        if text:
            return Path(text).expanduser()
    return ui_data_dir() / "downloads"


def sources_dirs(project_root: Path) -> list[Path]:
    """sources.d du projet, puis celui des données utilisateur."""
    dirs = [project_root / "sources.d", ui_data_dir() / "sources.d"]
    extra = os.environ.get("ANI_CLI_UI_SOURCES")
    if extra:
        dirs.insert(0, Path(extra).expanduser())
    return dirs


def ensure_runtime_dirs() -> None:
    for path in (
        ui_config_dir(),
        ui_data_dir(),
        ui_cache_dir(),
        download_dir(),
        ui_data_dir() / "sources.d",
        ani_cli_hist_dir(),
    ):
        path.mkdir(parents=True, exist_ok=True)
