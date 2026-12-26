"""Use a separate Qt process: controller tests own a QCoreApplication."""
import os
import subprocess
import sys


def test_card_dialogs_and_active_settings(tmp_path):
    subprocess.run([sys.executable, __file__, str(tmp_path)], check=True, timeout=30,
                   env={**os.environ, "QT_QPA_PLATFORM": "offscreen", "PYTHONPATH": os.pathsep.join(sys.path)})


if __name__ == "__main__":
    from pathlib import Path
    from unittest.mock import Mock, patch

    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication, QLabel, QPushButton

    from yuliu.app import YuliuApp
    from yuliu.config import AppConfig, ConfigStore, DEFAULT_CLEANUP_PROMPT, active_cleanup
    from yuliu.model_cards import MODEL_SOURCES, active_card, default_card, sensevoice_card
    from yuliu.model_windows import CardEditorDialog, ModelCardsWindow
    from yuliu.models import ASR_MODEL, LLM_MODEL
    from yuliu.paths import AppPaths
    from yuliu.theme import apply_theme

    class Host(YuliuApp):
        # Run the real startup/model-selection path, not OS integrations or downloads.
        _connect_signals = _setup_tray = _refresh_devices = _refresh_permissions = Mock()
        _init_autostart = _apply_window_behavior = Mock()

    qt = QApplication([])
    apply_theme(qt)
    folder = Path(sys.argv[1])
    paths = AppPaths(folder, folder / "models", folder / "settings.json", folder / "logs")
    old = AppConfig.from_dict({
        "asr_source": "service", "asr_service_url": "https://asr.invalid/v1",
        "external_llm_url": "https://llm.invalid/v1", "llm_service_model": "old-service",
        "cleanup_enabled": True, "cleanup_prompt": "old-service-only",
    })
    ConfigStore(paths.config_file).save(old)
    os.environ["YULIU_LLM_API_KEY"] = os.environ["YULIU_ASR_API_KEY"] = "never-persist-this-value"
    with patch.multiple("yuliu.app", get_system_input=Mock(), get_autostart_manager=Mock(),
                        DictationController=Mock(), FloatingOverlay=Mock(), TaskRunner=Mock(),
                        UpdateManager=Mock(), runtime_ready=Mock(return_value=False)):
        host = Host(qt, paths=paths)
    assert host.config.asr_source == host.config.llm_source == "local"
    assert active_cleanup(host.config) == ("", "")
    assert not host.tasks.run.called, "startup must not schedule an external probe"
    host._on_settings_saved(old)
    assert host.config.asr_card_id == host.config.llm_card_id == "default"
    assert not host.tasks.run.called

    def check_ui(window, kind):
        text = "\n".join(w.text() for t in (QLabel, QPushButton) for w in window.findChildren(t))
        assert MODEL_SOURCES[kind] in text
        for hidden in ("添加卡片", "导入模型", "服务地址", "OpenAI", "下载 URL", "设为当前", ".invalid", "old-service"):
            assert hidden not in text, hidden
        if isinstance(window, ModelCardsWindow):
            buttons = [w.text() for w in window.findChildren(QPushButton) if w.isVisible()]
            if kind == "asr":
                assert buttons.count("配置") == 2 and buttons.count("单独启用") == 2
                assert MODEL_SOURCES["sensevoice"] in text
            else:
                assert buttons == ["配置"]

    for kind in ("asr", "llm"):
        cards = [default_card(kind, host.config)]
        if kind == "asr":
            cards.append(sensevoice_card(host.config))
        assert host.model_window_cards(kind) == cards
        check_ui(host.window, kind)
    asr_window = ModelCardsWindow("asr", host)
    asr_window.show()
    asr_window.resize(580, 400)
    qt.processEvents()
    check_ui(asr_window, "asr")
    assert "Gilgamesh-J/X-ASR" in MODEL_SOURCES["asr"]
    assert "lorneluo/sherpa-onnx" in MODEL_SOURCES["asr"]
    assert "Qwen/Qwen3.5-0.8B" in MODEL_SOURCES["llm"]
    assert "bartowski/" in MODEL_SOURCES["llm"] and "Q4_K_M" in MODEL_SOURCES["llm"]
    manager = ModelCardsWindow("llm", host)
    manager.show()
    qt.processEvents()

    def click(label, edit=None):
        if edit:
            QTimer.singleShot(0, lambda: edit(qt.activeModalWidget()))
        next(b for b in manager.findChildren(QPushButton) if b.isVisible() and b.text() == label).click()
        qt.processEvents()

    def configure_default(d):
        check_ui(d, "llm")
        assert not hasattr(d, "origin_combo")
        d.description_edit.setPlainText("本地\n整理")
        d.mode_combo.setCurrentText("翻译")
        assert d.target_combo.currentText() == "中文"
        for bad in ("", "中文。改写", "x" * 41):
            d.target_combo.setEditText(bad)
            d.confirm_button.click()
            assert d.error_label.isVisible() and d.card_result() is None
        d.target_combo.setEditText("zh-CN")
        d.confirm_button.click()

    click("配置", configure_default)
    assert active_cleanup(host.config_store.load()) == ("", "zh-CN")
    assert "整理模板：翻译 → zh-CN" in [w.text() for w in manager.findChildren(QLabel)]
    assert not host.tasks.run.called
    assert host.config.llm_cards == old.llm_cards and host.config.asr_cards == old.asr_cards
    check_ui(manager, "llm")

    def configure_custom(d):
        d.mode_combo.setCurrentText("自定义")
        d.prompt_edit.setPlainText("a" * 1001)
        d.confirm_button.click()
        assert not d.card_result()
        d.prompt_edit.setPlainText("Use short sentences.\n保持原意。")
        d.confirm_button.click()

    click("配置", configure_custom)
    edit = CardEditorDialog(None, "llm", card=active_card("llm", host.config))
    assert edit.target_combo.currentText() == "zh-CN"
    edit.restore_prompt.click()
    edit.description_edit.clear()
    edit.confirm_button.click()
    host.update_model_card("llm", edit.card_result())
    saved = host.config_store.load()
    assert (saved.external_llm_url, saved.llm_service_model) == (old.external_llm_url, old.llm_service_model)
    assert saved.llm_cards == old.llm_cards and saved.asr_cards == old.asr_cards
    assert active_cleanup(saved) == (DEFAULT_CLEANUP_PROMPT, "")
    assert active_card("llm", saved)["cleanup_prompt"] == "Use short sentences.\n保持原意。"
    assert active_card("llm", saved)["source"] == MODEL_SOURCES["llm"]
    assert "never-persist-this-value" not in host.config_store.path.read_text(encoding="utf-8")
    assert os.environ["YULIU_LLM_API_KEY"] == "never-persist-this-value"

    asr = CardEditorDialog(None, "asr", card=default_card("asr"))
    assert not hasattr(asr, "mode_combo")
    asr.description_edit.setPlainText("语" * 501)
    asr.confirm_button.click()
    assert asr.card_result() is None
    asr.description_edit.setPlainText("普通话")
    asr.confirm_button.click()
    host.update_model_card("asr", asr.card_result())
    assert active_card("asr", host.config_store.load())["description"] == "普通话"
    assert active_cleanup(host.config) == (DEFAULT_CLEANUP_PROMPT, "")

    asr_window.refresh()
    qt.processEvents()
    check_ui(asr_window, "asr")
    assert not host.tasks.run.called
    host.tasks.is_running.return_value = False
    host.controller.state = "idle"
    assert host.config.asr_mode == "dual" and not asr_window.dual_button.isEnabled()
    host.use_model_card("asr", "sensevoice")
    assert host.config_store.load().asr_mode == "sensevoice"
    assert all("SenseVoice" in w.text() for w in (host.window.home_asr_mode, host.window.asr_mode_label, host.window.settings_asr_mode))
    host.update_model_card("asr", dict(sensevoice_card(host.config), description="会议日语"))
    assert host.config_store.load().sensevoice_settings["description"] == "会议日语"
    assert default_card("asr", host.config)["description"] == "普通话"
    host.controller.state = "listening"
    host.use_model_card("asr", "default")
    assert host.config.asr_mode == "sensevoice"
    host.controller.state = "idle"
    host.use_model_card("asr", "dual")
    assert host.config_store.load().asr_mode == "dual"
    host.tasks.run.side_effect = lambda _name, work: work(Mock())
    with patch("yuliu.app.install_sensevoice") as sense, patch("yuliu.app.ModelInstaller") as installer, patch("yuliu.app.runtime_ready", return_value=True):
        host._on_asr_action()
        host._on_llm_action()
        sense.assert_called_once()
        assert [c.args[0] for c in installer.return_value.install.call_args_list] == [ASR_MODEL, LLM_MODEL]
    host.tasks.run.reset_mock()
    host.tasks.run.side_effect = None
    with patch("yuliu.app.bundled_root", return_value=folder):
        host._bootstrap()
        assert host._preparing and host.tasks.run.call_args.args[0] == "prepare_models"
        host._on_asr_action()
        host._on_llm_action()
        host.tasks.run.assert_called_once()
        host._on_task_done("prepare_models", True, {LLM_MODEL.id: "bad digest"})
        assert host.window._asr_state == "missing" and host.window._llm_state == "error"
        host._on_llm_action()
        assert host.tasks.run.call_args.args[0] == "prepare_models"
        host._on_task_done("prepare_models", False, "disk")
        assert host.window._asr_state == host.window._llm_state == "error"
    manager.close()
    asr_window.close()
