"""User configuration with conservative, validated defaults."""
from __future__ import annotations

import json
import sys
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Any

from .models import default_asr_download_url, default_llm_download_url


def default_toggle_shortcut() -> str:
    # Cmd+Alt+Space is Finder search on macOS; use the less-contended Shift variant.
    return "cmd+shift+space" if sys.platform == "darwin" else "ctrl+alt+space"


@dataclass
class AppConfig:
    toggle_shortcut: str = field(default_factory=default_toggle_shortcut)
    hold_key: str = "f8"
    hold_enabled: bool = True
    microphone: int | None = None
    correction_enabled: bool = True
    external_llm_url: str = ""
    asr_source: str = "local"
    asr_model_path: str = ""
    asr_service_url: str = ""
    asr_service_model: str = "whisper-1"
    asr_download_url: str = field(default_factory=default_asr_download_url)
    llm_source: str = "local"
    llm_model_path: str = ""
    llm_service_model: str = "yuliu-local"
    llm_download_url: str = field(default_factory=default_llm_download_url)
    asr_cards: list[dict[str, str]] = field(default_factory=list)
    llm_cards: list[dict[str, str]] = field(default_factory=list)
    asr_card_id: str = "default"
    llm_card_id: str = "default"
    asr_num_threads: int = 2
    stable_hold_ms: int = 180
    min_correction_chars: int = 24
    correction_timeout_ms: int = 2200
    final_correction_timeout_ms: int = 4500
    show_preview: bool = True
    autostart: bool = False
    continue_in_background: bool = True
    auto_update: bool = True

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
            if name in ("asr_cards", "llm_cards"):
                if isinstance(value, list):
                    from .model_cards import normalize_cards
                    setattr(cfg, name, normalize_cards("asr" if name == "asr_cards" else "llm", value))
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
        # Migration: before v0.3 a non-empty external URL meant "service".
        if "llm_source" not in raw and cfg.external_llm_url:
            cfg.llm_source = "service"
        cfg.asr_source = cfg.asr_source if cfg.asr_source in ("local", "service") else "local"
        cfg.llm_source = cfg.llm_source if cfg.llm_source in ("local", "service") else "local"
        cfg.asr_model_path = cfg.asr_model_path.strip()
        cfg.llm_model_path = cfg.llm_model_path.strip()
        cfg.asr_service_url = cfg.asr_service_url.strip().rstrip("/")
        cfg.asr_service_model = cfg.asr_service_model.strip() or "whisper-1"
        cfg.llm_service_model = cfg.llm_service_model.strip() or "yuliu-local"
        cfg.asr_download_url = cfg.asr_download_url.strip() or default_asr_download_url()
        cfg.llm_download_url = cfg.llm_download_url.strip() or default_llm_download_url()
        from .model_cards import default_service_url, migrate_legacy_card
        if cfg.asr_source == "service" and not cfg.asr_service_url:
            cfg.asr_service_url = default_service_url("asr")
        if cfg.llm_source == "service" and not cfg.external_llm_url:
            cfg.external_llm_url = default_service_url("llm")
        if not isinstance(raw.get("asr_card_id"), str) or not raw.get("asr_card_id"):
            cfg = migrate_legacy_card("asr", cfg)
        if not isinstance(raw.get("llm_card_id"), str) or not raw.get("llm_card_id"):
            cfg = migrate_legacy_card("llm", cfg)
        if cfg.asr_card_id != "default" and not any(c.get("id") == cfg.asr_card_id for c in cfg.asr_cards):
            cfg = migrate_legacy_card("asr", cfg)
        if cfg.llm_card_id != "default" and not any(c.get("id") == cfg.llm_card_id for c in cfg.llm_cards):
            cfg = migrate_legacy_card("llm", cfg)
        from .model_cards import default_download_url
        if cfg.asr_card_id == "default" and (cfg.asr_source == "service" or cfg.asr_model_path
                or cfg.asr_download_url != default_download_url("asr")):
            cfg = migrate_legacy_card("asr", cfg)
        if cfg.llm_card_id == "default" and (cfg.llm_source == "service" or cfg.llm_model_path
                or cfg.llm_download_url != default_download_url("llm")):
            cfg = migrate_legacy_card("llm", cfg)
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
