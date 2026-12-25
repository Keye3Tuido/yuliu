"""User configuration with conservative, validated defaults."""
from __future__ import annotations

import json
import sys
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Any


def default_toggle_shortcut() -> str:
    return "cmd+alt+space" if sys.platform == "darwin" else "ctrl+alt+space"


@dataclass
class AppConfig:
    toggle_shortcut: str = field(default_factory=default_toggle_shortcut)
    hold_key: str = "f8"
    hold_enabled: bool = True
    microphone: int | None = None
    correction_enabled: bool = True
    external_llm_url: str = ""
    asr_num_threads: int = 2
    stable_hold_ms: int = 180
    min_correction_chars: int = 24
    correction_timeout_ms: int = 2200
    final_correction_timeout_ms: int = 4500
    show_preview: bool = True
    autostart: bool = False
    continue_in_background: bool = True

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: dict[str, Any] | None) -> "AppConfig":
        cfg = cls()
        if not isinstance(raw, dict):
            return cfg
        allowed = {f.name: f for f in fields(cls)}
        for name, value in raw.items():
            if name not in allowed:
                continue
            if name == "microphone":
                if value is None:
                    cfg.microphone = None
                elif isinstance(value, int) and not isinstance(value, bool) and value >= 0:
                    cfg.microphone = value
                continue
            if value is None:
                continue
            default = getattr(cfg, name)
            if isinstance(default, bool):
                if not isinstance(value, bool):
                    continue
            elif isinstance(default, int):
                if not isinstance(value, int) or isinstance(value, bool):
                    continue
            elif not isinstance(value, str):
                continue
            setattr(cfg, name, value)
        cfg.toggle_shortcut = cfg.toggle_shortcut.strip().lower() or default_toggle_shortcut()
        cfg.hold_key = cfg.hold_key.strip().lower() or "f8"
        cfg.external_llm_url = cfg.external_llm_url.strip().rstrip("/")
        cfg.asr_num_threads = max(1, min(8, cfg.asr_num_threads))
        cfg.stable_hold_ms = max(80, min(800, cfg.stable_hold_ms))
        cfg.min_correction_chars = max(2, min(80, cfg.min_correction_chars))
        cfg.correction_timeout_ms = max(300, min(15000, cfg.correction_timeout_ms))
        cfg.final_correction_timeout_ms = max(500, min(30000, cfg.final_correction_timeout_ms))
        return cfg


class ConfigStore:
    def __init__(self, path: Path):
        self.path = path

    def load(self) -> AppConfig:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return AppConfig()
        return AppConfig.from_dict(raw)

    def save(self, cfg: AppConfig) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        tmp.write_text(json.dumps(cfg.to_dict(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        tmp.replace(self.path)
