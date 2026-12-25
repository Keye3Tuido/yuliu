"""Model/service cards used by the two model manager windows.

Cards are plain JSON-friendly dicts stored in AppConfig so old configs and the
runtime fields (asr_source/asr_model_path/... and llm_source/...) stay compatible.
"""
from __future__ import annotations

import uuid
from dataclasses import replace
from pathlib import Path
from typing import Any

from .models import (
    ASR_MODEL, LLM_MODEL, default_asr_download_url, default_llm_download_url,
    is_file_ready,
)

DEFAULT_CARD_ID = "default"
ORIGINS = ("local", "download", "service")


def default_download_url(kind: str) -> str:
    return default_asr_download_url() if kind == "asr" else default_llm_download_url()


def default_service_url(kind: str) -> str:
    # Common local OpenAI-compatible endpoints. Users can replace them with any URL.
    return "http://127.0.0.1:8000/v1" if kind == "asr" else "http://127.0.0.1:11434/v1"


def default_service_model(kind: str) -> str:
    return "whisper-1" if kind == "asr" else "yuliu-local"


def default_model_title(kind: str) -> str:
    return ASR_MODEL.title if kind == "asr" else LLM_MODEL.title


def default_local_path(kind: str, models_dir: Path) -> Path:
    root = Path(models_dir)
    if kind == "asr":
        return root / Path(ASR_MODEL.files[0].path).parent
    return root / LLM_MODEL.files[0].path


def is_default_model_ready(kind: str, models_dir: Path) -> bool:
    if kind == "asr":
        return ASR_MODEL.is_ready(Path(models_dir))
    return is_file_ready(default_local_path("llm", models_dir), LLM_MODEL.files[0].size)


def new_card_id() -> str:
    return uuid.uuid4().hex[:10]


def _text(value: object, limit: int = 500) -> str:
    return str(value).strip()[:limit] if isinstance(value, str) else ""


def _is_default_download(kind: str, url: str) -> bool:
    from .model_sources import is_default_asr_url, is_default_llm_url
    return is_default_asr_url(url) if kind == "asr" else is_default_llm_url(url)


def default_card(kind: str) -> dict[str, Any]:
    return {
        "id": DEFAULT_CARD_ID,
        "name": "默认" + ("识别模型" if kind == "asr" else "本地修正模型"),
        "origin": "local", "path": "", "url": "", "service_model": "",
        "built_in": True,
    }


def normalize_card(kind: str, raw: object) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    origin = _text(raw.get("origin"), 20)
    if origin not in ORIGINS:
        if _text(raw.get("service_model")) or (_text(raw.get("url")) and not _text(raw.get("path"))):
            origin = "service"
        elif _text(raw.get("url")):
            origin = "download"
        else:
            origin = "local"
    card_id = _text(raw.get("id"), 80) or new_card_id()
    fallback = "识别服务" if kind == "asr" else "修正服务"
    name = _text(raw.get("name"), 80) or ("下载的" + ("识别模型" if kind == "asr" else "修正模型")
                                           if origin != "service" else fallback)
    path = _text(raw.get("path"), 500)
    url = _text(raw.get("url"), 800)
    model = _text(raw.get("service_model"), 120)
    if origin == "service":
        url = (url or default_service_url(kind)).rstrip("/")
        model = model or default_service_model(kind)
        path = ""
    elif origin == "download":
        url = url or default_download_url(kind)
        model = ""
    else:
        path = path
        url = ""
        model = ""
    return {
        "id": card_id, "name": name, "origin": origin, "path": path,
        "url": url, "service_model": model, "built_in": False,
    }


def normalize_cards(kind: str, raw: object) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    seen: set[str] = set()
    if not isinstance(raw, list):
        return result
    for item in raw:
        card = normalize_card(kind, item)
        if card is None:
            continue
        if card["id"] == DEFAULT_CARD_ID or card["id"] in seen:
            card["id"] = new_card_id()
        while card["id"] in seen:
            card["id"] = new_card_id()
        seen.add(card["id"])
        result.append(card)
    return result


def _cards(cfg: Any, kind: str) -> list[dict[str, Any]]:
    return list(getattr(cfg, f"{kind}_cards", []) or [])


def _card_id(cfg: Any, kind: str) -> str:
    return _text(getattr(cfg, f"{kind}_card_id", ""), 80)


def active_card(kind: str, cfg: Any) -> dict[str, Any]:
    cid = _card_id(cfg, kind)
    for card in _cards(cfg, kind):
        if card.get("id") == cid:
            return card
    return default_card(kind)


def _replaces(cfg: Any, **changes: Any) -> Any:
    return replace(cfg, **changes)


def migrate_legacy_card(kind: str, cfg: Any) -> Any:
    """Give a pre-card config an active card without changing its runtime fields."""
    cards_key = f"{kind}_cards"
    cards = normalize_cards(kind, _cards(cfg, kind))
    source = getattr(cfg, "asr_source" if kind == "asr" else "llm_source")
    path = _text(getattr(cfg, "asr_model_path" if kind == "asr" else "llm_model_path"), 500)
    download = _text(getattr(cfg, "asr_download_url" if kind == "asr" else "llm_download_url"), 800) or default_download_url(kind)
    if source == "service":
        url = _text(getattr(cfg, "asr_service_url" if kind == "asr" else "external_llm_url"), 800) or default_service_url(kind)
        model = _text(getattr(cfg, "asr_service_model" if kind == "asr" else "llm_service_model"), 120) or default_service_model(kind)
        candidate = None
        for card in cards:
            if card["origin"] == "service" and card["url"].rstrip("/") == url.rstrip("/") and card["service_model"] == model:
                candidate = card
                break
        if candidate is None:
            candidate = normalize_card(kind, {"name": "识别服务" if kind == "asr" else "修正服务",
                                               "origin": "service", "url": url, "service_model": model})
            cards.append(candidate)
        cid = candidate["id"]
    elif path:
        candidate = next((c for c in cards if c.get("path") == path), None)
        if candidate is None:
            origin = "local" if _is_default_download(kind, download) else "download"
            candidate = normalize_card(kind, {"name": "本地" + ("识别模型" if kind == "asr" else "修正模型"),
                                               "origin": origin, "path": path,
                                               "url": download if origin == "download" else ""})
            cards.append(candidate)
        cid = candidate["id"]
    elif not _is_default_download(kind, download):
        candidate = next((c for c in cards if c.get("origin") == "download" and c.get("url") == download), None)
        if candidate is None:
            candidate = normalize_card(kind, {"name": "下载的" + ("识别模型" if kind == "asr" else "修正模型"),
                                               "origin": "download", "url": download})
            cards.append(candidate)
        cid = candidate["id"]
    else:
        cid = DEFAULT_CARD_ID
    return _replaces(cfg, **{cards_key: cards, f"{kind}_card_id": cid})


def apply_card(kind: str, cfg: Any, card: dict[str, Any]) -> Any:
    """Return a config whose legacy runtime fields reflect the chosen card."""
    card = card if card.get("id") == DEFAULT_CARD_ID else normalize_card(kind, card)
    assert card is not None
    cid = card["id"]
    if kind == "asr":
        if card["origin"] == "service":
            return _replaces(cfg, asr_source="service", asr_service_url=card["url"],
                             asr_service_model=card["service_model"] or default_service_model(kind),
                             asr_card_id=cid)
        return _replaces(cfg, asr_source="local", asr_model_path=card.get("path", ""),
                         asr_download_url=card.get("url") or default_download_url(kind),
                         asr_card_id=cid)
    if card["origin"] == "service":
        return _replaces(cfg, llm_source="service", external_llm_url=card["url"],
                         llm_service_model=card["service_model"] or default_service_model(kind),
                         llm_card_id=cid)
    return _replaces(cfg, llm_source="local", llm_model_path=card.get("path", ""),
                     llm_download_url=card.get("url") or default_download_url(kind),
                     llm_card_id=cid)


def download_target_path(kind: str, url: str, models_dir: Path) -> Path:
    """Where a download-URL card would be stored once downloaded."""
    root = Path(models_dir)
    if kind == "asr":
        from .model_sources import custom_asr_destination, is_default_asr_url
        return default_local_path(kind, root) if is_default_asr_url(url) else custom_asr_destination(url, root)
    from .model_sources import custom_llm_destination, is_default_llm_url
    return default_local_path(kind, root) if is_default_llm_url(url) else custom_llm_destination(url, root)


def _asr_dir_ok(path: Path) -> bool:
    try:
        names = [p.name for p in path.iterdir()]
    except OSError:
        return False
    return ("tokens.txt" in names and any(n.startswith("encoder") and n.endswith(".onnx") for n in names)
            and any(n.startswith("decoder") and n.endswith(".onnx") for n in names)
            and any(n.startswith("joiner") and n.endswith(".onnx") for n in names))


def downloaded_model_options(kind: str, models_dir: Path, cfg: Any | None = None) -> list[dict[str, Any]]:
    """Local models the card editor can pick: default plus custom downloads."""
    root = Path(models_dir)
    out: list[dict[str, Any]] = []
    seen: set[str] = set()

    def add(value: str, label: str, exists: bool) -> None:
        key = str(Path(value).resolve()) if value else "<default>"
        if key in seen:
            return
        seen.add(key)
        out.append({"value": value, "label": label, "exists": exists, "is_default": value == ""})

    default_path = default_local_path(kind, root)
    ready = is_default_model_ready(kind, root)
    add("", "默认 · " + default_model_title(kind) + ("" if ready else "（尚未下载）"), ready)

    if kind == "asr":
        base = root / "asr" / "custom"
        extra = list(base.iterdir()) if base.is_dir() else []
        if cfg is not None:
            extra.extend(Path(p) for p in (getattr(cfg, "asr_model_path", ""), *[c.get("path", "") for c in _cards(cfg, kind)]) if p)
        for path in extra:
            try:
                path = path.expanduser().resolve()
            except OSError:
                continue
            if path.is_dir() and path != default_path.resolve():
                ok = _asr_dir_ok(path)
                add(str(path), path.name + (" · 已下载" if ok else " · 文件不完整"), ok)
    else:
        base = root / "llm" / "custom"
        extra = list(base.glob("*.gguf")) if base.is_dir() else []
        if cfg is not None:
            extra.extend(Path(p) for p in (getattr(cfg, "llm_model_path", ""), *[c.get("path", "") for c in _cards(cfg, kind)]) if p)
        for path in extra:
            try:
                path = path.expanduser().resolve()
            except OSError:
                continue
            if path.is_file() and path != default_path.resolve():
                add(str(path), path.name + f" · {path.stat().st_size / 1024 / 1024:.0f} MB", True)
    return out
