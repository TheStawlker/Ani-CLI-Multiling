from __future__ import annotations

import os
import tempfile
from pathlib import Path


class IsolatedEnv:
    def __init__(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.config = self.root / "config"
        self.cache = self.root / "cache"
        self.state = self.root / "state"
        self.sources = self.root / "sources.d"
        self.downloads = self.root / "downloads"
        for path in (self.config, self.cache, self.state, self.sources, self.downloads):
            path.mkdir(parents=True, exist_ok=True)
        self._old = {}

    def apply(self) -> None:
        mapping = {
            "ANI_CLI_UI_CONFIG_DIR": str(self.config),
            "ANI_CLI_UI_CACHE_DIR": str(self.cache),
            "ANI_CLI_UI_STATE_DIR": str(self.state),
            "ANI_CLI_UI_SOURCES": str(self.sources),
            "ANI_CLI_UI_CONFIG": str(self.config / "ui.json"),
            "ANI_CLI_UI_DOWNLOAD_DIR": str(self.downloads),
        }
        for key, value in mapping.items():
            self._old[key] = os.environ.get(key)
            os.environ[key] = value

    def cleanup(self) -> None:
        for key, value in self._old.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        self._tmp.cleanup()
