"""Filesystem locations and platform defaults."""
from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path

APP_NAME = "Yuliu"


def app_home() -> Path:
    override = os.environ.get("YULIU_HOME")
    if override:
        return Path(override).expanduser().resolve()
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA") or (Path.home() / "AppData" / "Roaming"))
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local" / "share"))
    return base / APP_NAME


def default_models_dir(home: Path | None = None) -> Path:
    """Prefer explicit env, then a source checkout, then the user data directory."""
    override = os.environ.get("YULIU_MODELS_DIR")
    if override:
        return Path(override).expanduser().resolve()
    repo = Path(__file__).resolve().parents[2]
    if (repo / "pyproject.toml").is_file() and (repo / "models").is_dir():
        return (repo / "models").resolve()
    return (home or app_home()) / "models"


@dataclass(frozen=True)
class AppPaths:
    home: Path
    models_dir: Path
    config_file: Path
    logs_dir: Path

    @classmethod
    def default(cls) -> "AppPaths":
        home = app_home()
        return cls(
            home=home,
            models_dir=default_models_dir(home),
            config_file=home / "config.json",
            logs_dir=home / "logs",
        )

    def ensure(self) -> None:
        self.home.mkdir(parents=True, exist_ok=True)
        self.logs_dir.mkdir(parents=True, exist_ok=True)
