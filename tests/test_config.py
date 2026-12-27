from pathlib import Path

from yuliu.config import AppConfig, ConfigStore, DEFAULT_CLEANUP_PROMPT, MAX_CLEANUP_PROMPT_CHARS, active_cleanup
from yuliu.model_cards import active_card, apply_card, default_card, default_download_url, sensevoice_card


def test_cleanup_prompt_defaults_and_multilingual_round_trip(tmp_path):
    store = ConfigStore(tmp_path / "config.json")
    assert not store.load().cleanup_enabled
    assert store.load().cleanup_prompt == ""
    custom = "Supprime les hésitations.\n保留数字和人名。\n相づちを取り除く。"
    store.save(AppConfig(cleanup_enabled=True, cleanup_prompt=custom))
    assert store.load().cleanup_prompt == custom
    assert store.load().cleanup_enabled
    assert AppConfig.from_dict({"cleanup_prompt": "文" * (MAX_CLEANUP_PROMPT_CHARS + 1)}).cleanup_prompt == ""


def test_config_round_trip_preserves_specific_microphone(tmp_path):
    store = ConfigStore(tmp_path / "config.json")
    cfg = AppConfig(toggle_shortcut="ctrl+shift+f9", hold_key="alt", hold_enabled=False,
                    microphone=7, correction_enabled=False, external_llm_url="http://127.0.0.1:11434/v1/",
                    autostart=True, continue_in_background=False)
    store.save(cfg)
    loaded = store.load()
    assert loaded.microphone == 7
    assert loaded.toggle_shortcut == "ctrl+shift+f9"
    assert loaded.hold_key == "alt" and loaded.hold_enabled is False
    assert loaded.correction_enabled is False
    assert loaded.external_llm_url.endswith("/v1")
    assert loaded.autostart is True
    assert loaded.continue_in_background is False
    assert loaded.asr_source == "local" and loaded.llm_source == "local"
    assert loaded.asr_download_url.startswith("https://") and loaded.llm_download_url.endswith(".gguf")
    assert loaded.asr_download_url.endswith("/")


def test_config_tolerates_bad_json_and_bad_types(tmp_path):
    p = tmp_path / "config.json"
    p.write_text("{not json", encoding="utf-8")
    assert ConfigStore(p).load() == AppConfig()
    p.write_text('{"microphone": null, "hold_key": 5, "hold_enabled": "yes", "correction_enabled": false}',
                 encoding="utf-8")
    loaded = ConfigStore(p).load()
    assert loaded.microphone is None
    assert loaded.hold_enabled is True
    assert loaded.correction_enabled is False


def test_legacy_external_llm_url_migrates_to_service_source(tmp_path):
    p = tmp_path / "config.json"
    p.write_text('{"external_llm_url": "http://127.0.0.1:11434/v1/"}', encoding="utf-8")
    loaded = ConfigStore(p).load()
    assert loaded.llm_source == "service"
    assert loaded.external_llm_url == "http://127.0.0.1:11434/v1"


def test_save_is_atomic_and_leaves_no_temp(tmp_path):
    p = tmp_path / "nested" / "config.json"
    store = ConfigStore(p)
    store.save(AppConfig())
    assert p.is_file()
    assert not list(p.parent.glob("*.tmp"))


def test_load_old_prompt_only_for_previously_active_card(tmp_path):
    store = ConfigStore(tmp_path / "preferences.json")
    old = {"cleanup_enabled": True, "cleanup_prompt": "整理段落。\nKeep names.",
           "llm_source": "service", "external_llm_url": "http://127.0.0.1:9812/v1"}
    cfg = AppConfig.from_dict(old)
    service = active_card("llm", cfg)
    assert service["cleanup_mode"] == "custom"
    assert active_cleanup(cfg) == (old["cleanup_prompt"], "")
    cfg = apply_card("llm", cfg, default_card("llm", cfg))
    assert active_cleanup(cfg) == ("", "")
    store.save(cfg)
    restored = store.load()
    assert active_cleanup(restored) == ("", "")
    assert active_cleanup(apply_card("llm", restored, service)) == (old["cleanup_prompt"], "")
    assert active_cleanup(AppConfig.from_dict({"cleanup_enabled": True})) == (DEFAULT_CLEANUP_PROMPT, "")
    disabled = AppConfig.from_dict({"cleanup_prompt": "保留我的设置"})
    assert active_cleanup(disabled) == ("", "")
    assert active_card("llm", disabled)["cleanup_prompt"] == "保留我的设置"


def test_virtual_default_card_persists_without_permitting_source_overrides(tmp_path):
    cfg = AppConfig.from_dict({"llm_default_settings": {
        "description": "文本专用", "cleanup_mode": "translate", "translation_target": "zh-CN",
        "origin": "service", "path": "/tmp/test", "url": "http://example.invalid",
        "cleanup_prompt": "旧提示词"}, "asr_default_settings": {"description": "普通话"}})
    store = ConfigStore(tmp_path / "preferences.json")
    store.save(cfg)
    cfg = store.load()
    assert cfg.asr_cards == cfg.llm_cards == []
    assert active_card("asr", cfg)["description"] == "普通话"
    card = active_card("llm", cfg)
    assert card["built_in"] and card["origin"] == "local" and not card["path"] and not card["url"]
    assert card["description"] == "文本专用" and card["cleanup_prompt"] == "旧提示词"
    assert active_cleanup(cfg) == ("", "zh-CN")
    cfg.correction_enabled = False
    assert active_cleanup(cfg) == ("", "")


def test_builtin_selection_archives_legacy_models_and_ignores_custom_downloads(tmp_path):
    store = ConfigStore(tmp_path / "models.json")
    for legacy in (
        {"asr_model_path": "/custom/asr", "llm_model_path": "/custom/llm.gguf"},
        {"asr_download_url": "https://old.invalid/asr/", "llm_download_url": "https://old.invalid/model.gguf"},
        {"asr_source": "service", "asr_service_url": "https://old.invalid/asr",
         "external_llm_url": "https://old.invalid/v1"},
    ):
        cfg = AppConfig.from_dict({**legacy, "llm_default_settings": {
            "cleanup_mode": "translate", "translation_target": "日语", "source": "untrusted"}})
        assert cfg.asr_cards and cfg.llm_cards
        local = cfg.with_builtin_models()
        assert local.asr_source == local.llm_source == "local"
        assert local.asr_model_path == local.llm_model_path == ""
        assert local.asr_download_url == default_download_url("asr")
        assert local.llm_download_url == default_download_url("llm")
        assert active_cleanup(local) == ("", "日语")
        assert "untrusted" not in active_card("llm", local)["source"]
        store.save(local)
        saved = store.load()
        assert saved.asr_card_id == saved.llm_card_id == "default"
        assert saved.asr_cards == cfg.asr_cards and saved.llm_cards == cfg.llm_cards
        assert active_card("llm", cfg)["id"] != "default"  # Conversion is non-mutating.
        assert saved.with_builtin_models() == saved


def test_speech_modes_and_independent_notes_survive_builtin_selection(tmp_path):
    store = ConfigStore(tmp_path / "speech.json")
    for mode in ("default", "sensevoice", "dual"):
        cfg = AppConfig.from_dict({
            "asr_mode": mode, "asr_source": "service", "asr_service_url": "https://old.invalid",
            "asr_default_settings": {"description": "实时"},
            "sensevoice_settings": {"description": "整句", "source": "untrusted", "origin": "service"},
            "llm_default_settings": {"cleanup_mode": "translate", "translation_target": "日语"},
        }).with_builtin_models()
        store.save(cfg)
        saved = store.load().with_builtin_models()
        assert saved.asr_mode == mode and saved.asr_card_id == "default"
        assert saved.asr_source == "local" and saved.asr_cards[0]["origin"] == "service"
        assert saved.sensevoice_settings == {"description": "整句"}
        sense = sensevoice_card(saved)
        assert sense["id"] == "sensevoice" and sense["description"] == "整句"
        assert sense["built_in"] and sense["origin"] == "local" and "FunAudioLLM" in sense["source"]
        assert default_card("asr", saved)["description"] == "实时"
        assert active_cleanup(saved) == ("", "日语")


def test_new_legacy_and_invalid_modes_default_to_x_asr():
    assert AppConfig().asr_mode == "default" and AppConfig().correction_enabled
    legacy = AppConfig.from_dict({"asr_card_id": "default", "correction_enabled": False}).with_builtin_models()
    assert legacy.asr_mode == "default" and not legacy.correction_enabled
    for invalid in (None, [], "custom", "service", 1):
        cfg = AppConfig.from_dict({"asr_mode": invalid, "asr_card_id": "sensevoice",
                                   "sensevoice_settings": "invalid"}).with_builtin_models()
        assert cfg.asr_mode == "default" and cfg.sensevoice_settings == {}
        assert all(lang in sensevoice_card(cfg)["description"] for lang in ("粤语", "日语", "韩语"))
