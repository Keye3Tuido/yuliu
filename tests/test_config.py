from pathlib import Path

from yuliu.config import AppConfig, ConfigStore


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