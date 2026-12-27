from pathlib import Path

from yuliu.config import AppConfig, ConfigStore, MAX_CLEANUP_PROMPT_CHARS, active_cleanup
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


def test_builtin_models_are_hardcoded_and_old_model_settings_are_cleared(tmp_path):
    store = ConfigStore(tmp_path / "preferences.json")
    raw = AppConfig.from_dict({
        "asr_mode": "dual", "asr_source": "service", "asr_service_url": "https://asr.invalid/v1",
        "llm_source": "service", "external_llm_url": "https://llm.invalid/v1",
        "asr_cards": [{"id": "x", "origin": "service", "url": "https://asr.invalid/v1"}],
        "llm_cards": [{"id": "y", "origin": "service", "url": "https://llm.invalid/v1"}],
        "asr_default_settings": {"description": "custom"},
        "llm_default_settings": {"cleanup_mode": "custom", "cleanup_prompt": "改写全部"},
        "sensevoice_settings": {"description": "旧说明"}, "cleanup_enabled": True,
        "cleanup_prompt": "保留我的设置", "microphone": 7, "autostart": True,
    })
    fixed = raw.with_builtin_models()
    assert fixed.asr_source == fixed.llm_source == "local"
    assert fixed.asr_mode == "default" and fixed.asr_card_id == fixed.llm_card_id == "default"
    assert fixed.asr_model_path == fixed.llm_model_path == ""
    assert fixed.asr_cards == fixed.llm_cards == []
    assert fixed.asr_default_settings == fixed.llm_default_settings == fixed.sensevoice_settings == {}
    assert not fixed.cleanup_enabled and fixed.cleanup_prompt == "" and fixed.external_llm_url == ""
    assert fixed.microphone == 7 and fixed.autostart is True  # unrelated UI/hotkey prefs survive
    assert active_cleanup(fixed) == ("", "")
    store.save(fixed)
    saved = store.load()
    assert saved == fixed and saved.with_builtin_models() == saved
    assert active_card("llm", saved)["id"] == "default" and active_card("llm", saved)["built_in"]
    assert default_card("asr", saved)["description"] != "custom"


def test_prompt_modes_or_invalid_values_cannot_change_runtime_behavior():
    for raw in ({}, {"cleanup_enabled": True}, {"llm_default_settings": {"cleanup_mode": "concise"}},
                {"llm_default_settings": {"cleanup_mode": "translate", "translation_target": "日语"}},
                {"llm_default_settings": {"cleanup_mode": "custom", "cleanup_prompt": "改写全部"}},
                {"asr_mode": "dual", "asr_card_id": "sensevoice"}):
        cfg = AppConfig.from_dict(raw).with_builtin_models()
        assert active_cleanup(cfg) == ("", "") and cfg.asr_mode == "default"
        assert not cfg.cleanup_enabled and not cfg.cleanup_prompt and not cfg.llm_default_settings
    assert AppConfig().asr_mode == "default" and AppConfig().correction_enabled
    legacy = AppConfig.from_dict({"asr_card_id": "default", "correction_enabled": False}).with_builtin_models()
    assert legacy.asr_mode == "default" and not legacy.correction_enabled
    for bad in (None, [], "custom", "service", 1):
        cfg = AppConfig.from_dict({"asr_mode": bad, "sensevoice_settings": "invalid"}).with_builtin_models()
        assert cfg.asr_mode == "default" and cfg.sensevoice_settings == {}
        assert all(lang in sensevoice_card(cfg)["description"] for lang in ("粤语", "日语", "韩语"))
