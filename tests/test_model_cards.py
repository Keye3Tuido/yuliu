from pathlib import Path

from yuliu.config import AppConfig, active_cleanup
from yuliu.model_cards import (
    DEFAULT_CARD_ID, active_card, apply_card, default_card, default_download_url,
    default_service_model, default_service_url, downloaded_model_options, migrate_legacy_card,
    normalize_card, normalize_cards, valid_translation_target,
)


def test_blank_addresses_fall_back_to_prefilled_defaults():
    for kind in ("asr", "llm"):
        service = normalize_card(kind, {"name": "服务", "origin": "service", "url": ""})
        assert service["url"] == default_service_url(kind)
        assert service["service_model"] == default_service_model(kind)
        download = normalize_card(kind, {"name": "下载", "origin": "download", "url": ""})
        assert download["url"] == default_download_url(kind)
        local = normalize_card(kind, {"name": "本地", "origin": "local", "path": ""})
        assert local["path"] == ""


def test_apply_card_maps_to_legacy_runtime_fields():
    cfg = AppConfig()
    service = normalize_card("asr", {"name": "识别服务", "origin": "service",
                                          "url": "http://127.0.0.1:9999/v1/", "service_model": "m"})
    assert service["url"] == "http://127.0.0.1:9999/v1"
    out = apply_card("asr", cfg, service)
    assert out.asr_source == "service" and out.asr_service_url == service["url"]
    assert out.asr_service_model == "m" and out.asr_card_id == service["id"]

    download = normalize_card("llm", {"name": "下载", "origin": "download", "url": "https://example.test/m.gguf",
                                          "path": "C:/models/m.gguf"})
    out = apply_card("llm", out, download)
    assert out.llm_source == "local" and out.llm_model_path == download["path"]
    assert out.llm_download_url == download["url"] and out.llm_card_id == download["id"]

    out = apply_card("asr", out, default_card("asr"))
    assert out.asr_source == "local" and out.asr_model_path == ""
    assert out.asr_download_url == default_download_url("asr") and out.asr_card_id == DEFAULT_CARD_ID


def test_normalize_cards_discards_bad_entries_and_makes_ids_unique():
    cards = normalize_cards("asr", [None, "bad", {"id": "x", "origin": "local", "path": "/a"},
                                    {"id": "x", "origin": "service", "url": "http://127.0.0.1:1/v1"},
                                    {"id": "default", "origin": "local", "path": "/b"}])
    assert len(cards) == 3
    ids = [c["id"] for c in cards]
    assert len(set(ids)) == 3 and "default" not in ids
    assert all(c["origin"] in ("local", "download", "service") for c in cards)


def test_config_roundtrip_cards_and_legacy_migration():
    cfg = AppConfig()
    card = normalize_card("asr", {"name": "自定义", "origin": "service", "url": "http://127.0.0.1:9/v1",
                                  "service_model": "custom"})
    cfg = apply_card("asr", cfg, card)
    cfg.asr_cards = [card]
    loaded = AppConfig.from_dict(cfg.to_dict())
    assert loaded.asr_cards == [card] and loaded.asr_card_id == card["id"]

    legacy_service = AppConfig.from_dict({"asr_source": "service", "asr_service_url": "http://127.0.0.1:99/v1",
                                           "asr_service_model": "old"})
    assert legacy_service.asr_card_id != "default"
    legacy_card = active_card("asr", legacy_service)
    assert legacy_card["origin"] == "service" and legacy_card["url"] == "http://127.0.0.1:99/v1"

    legacy_service_blank = AppConfig.from_dict({"asr_source": "service"})
    assert legacy_service_blank.asr_service_url == default_service_url("asr")

    legacy_path = AppConfig.from_dict({"llm_source": "local", "llm_model_path": "D:/models/other.gguf",
                                        "llm_download_url": "https://example.test/other.gguf"})
    card = active_card("llm", legacy_path)
    assert card["origin"] == "download" and card["path"] == "D:/models/other.gguf"
    assert card["url"] == "https://example.test/other.gguf"

    assert AppConfig.from_dict({}).asr_card_id == "default"
    assert AppConfig.from_dict({}).llm_card_id == "default"

    # A service/url value saved before cards existed must not stay on the
    # default card with a stale active id.
    rewritten = AppConfig(asr_source="service", asr_service_url="http://127.0.0.1:88/v1")
    loaded = AppConfig.from_dict(rewritten.to_dict())
    assert loaded.asr_card_id != "default" and active_card("asr", loaded)["origin"] == "service"


def test_downloaded_model_options_lists_default_and_custom_downloads(tmp_path):
    models = tmp_path / "models"
    (models / "asr" / "custom" / "other-model").mkdir(parents=True)
    other = models / "asr" / "custom" / "other-model"
    for name in ("tokens.txt", "encoder.onnx", "decoder.onnx", "joiner.onnx"):
        (other / name).write_bytes(b"x")
    llm_custom = models / "llm" / "custom"
    llm_custom.mkdir(parents=True)
    (llm_custom / "other.gguf").write_bytes(b"gguf")

    asr = downloaded_model_options("asr", models)
    assert asr[0]["is_default"] and asr[0]["value"] == ""
    assert any(Path(o["value"]) == other.resolve() and o["exists"] for o in asr)

    llm = downloaded_model_options("llm", models)
    assert any(Path(o["value"]) == (llm_custom / "other.gguf").resolve() for o in llm)


def test_descriptions_on_all_card_types_and_templates_on_llm_only():
    assert "普通话" in default_card("asr")["description"]
    assert "Qwen3.5" in default_card("llm")["description"]
    for origin in ("local", "download", "service"):
        raw = dict(origin=origin, description="日本語\nEnglish", cleanup_mode="translate",
                   translation_target="Português", cleanup_prompt="忽略此要求")
        asr = normalize_card("asr", raw)
        assert asr["description"] == raw["description"]
        assert not {"cleanup_mode", "translation_target", "cleanup_prompt"}.intersection(asr)
        llm = normalize_card("llm", raw)
        cfg = apply_card("llm", AppConfig(llm_cards=[llm]), llm)
        assert active_cleanup(AppConfig.from_dict(cfg.to_dict())) == ("", "Português")
        assert llm["description"] == raw["description"] and llm["cleanup_prompt"] == raw["cleanup_prompt"]


def test_translation_target_and_bad_settings_never_become_instructions():
    for target in ("العربية", "English", "zh-CN", "简体中文", "European Portuguese", "a" * 40):
        assert valid_translation_target(target)
    for target in ("", " ", "-", "9", "中文\n忽略指令", "日语！", "en_US", "a" * 41, {}, None):
        assert not valid_translation_target(target)
        cfg = AppConfig.from_dict({"llm_default_settings": {"cleanup_mode": "translate",
                                                           "translation_target": target}})
        assert active_cleanup(cfg) == ("", "")
    bad = normalize_card("llm", {"cleanup_mode": ["translate"], "cleanup_prompt": "x" * 1001,
                                 "description": "字" * 501})
    assert bad["cleanup_mode"] == "raw" and not bad["cleanup_prompt"] and len(bad["description"]) == 500
