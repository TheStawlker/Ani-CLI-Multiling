from __future__ import annotations

import os
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class IsolatedEnv:
    def __init__(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="ani-cli-ui-test-")
        self.base = Path(self.tmp.name)
        self._old = {}

    def __enter__(self):
        mapping = {
            "HOME": str(self.base / "home"),
            "XDG_CONFIG_HOME": str(self.base / "config"),
            "XDG_DATA_HOME": str(self.base / "data"),
            "XDG_CACHE_HOME": str(self.base / "cache"),
            "XDG_STATE_HOME": str(self.base / "state"),
            "ANI_CLI_DOWNLOAD_DIR": str(self.base / "downloads"),
            "ANI_CLI_HIST_DIR": str(self.base / "state" / "ani-cli"),
        }
        extra = {
            "ANI_CLI_UI_SKIP_RESOLVE": "1",
            "ANI_CLI_PLAYER": "debug",
        }
        for key, value in mapping.items():
            self._old[key] = os.environ.get(key)
            os.environ[key] = value
            Path(value).mkdir(parents=True, exist_ok=True)
        for key, value in extra.items():
            self._old[key] = os.environ.get(key)
            os.environ[key] = value
        Path(mapping["HOME"]).mkdir(parents=True, exist_ok=True)
        return self

    def __exit__(self, *exc):
        for key, value in self._old.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        self.tmp.cleanup()
        return False
