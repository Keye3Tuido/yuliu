"""Application orchestration: window, tray, background model tasks and hotkeys."""
from __future__ import annotations

import logging
import logging.handlers
import os
import sys
import threading
import time
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from . import __version__
from .audio import list_input_devices, refresh_input_devices
from .autostart import AutostartError, get_autostart_manager
from .config import AppConfig, ConfigStore
from .controller import DictationController
from .device_monitor import AudioDeviceMonitor
from .instance import DesktopInstance
from .update_install import confirm_start, consume_repair_choice
from .update_ui import KEY as UPDATE_KEY, UpdateManager
from .correction import LocalChatCorrector, check_llm_health
from .hotkeys import HotkeyManager
from .local_llm import (
    LlamaServerManager,
    install_runtime,
    llm_available,
    llm_model_path,
    runtime_ready,
    runtime_spec,
)
from .main_window import MainWindow
from .model_cards import (
    active_card, apply_card, card_settings, default_card, download_target_path, downloaded_model_options,
    ASR_MODES, new_card_id, normalize_card, sensevoice_card,
)
from .model_sources import (
    custom_llm_destination,
    download_custom_llm,
    is_default_llm_url,
    remote_size,
)
from .models import (
    ASR_MODEL, LLM_MODEL, SENSE_MODEL, ModelInstaller, install_sensevoice,
    default_llm_download_url, human_bytes, is_file_ready,
)
from .overlay import FloatingOverlay
from .paths import AppPaths
from .system import get_system_input
from .theme import apply_theme
from .visuals import make_icon
from .asr import MultiAsr, StreamingAsr
from .bundled_models import BundleError, bundled_root, prepare_bundled

logger = logging.getLogger("yuliu")

WINDOWS_ADMIN_ADVICE = (
    "当前未以管理员身份运行。Windows 不允许普通权限程序向以管理员身份运行的应用写入文字；"
    "若要在这些应用中听写，建议以管理员身份重新运行语流。普通权限应用仍可正常使用。"
)


class TaskRunner(QObject):
    """Run model/backend work on daemon threads and marshal results to Qt."""

    progress = Signal(str, int, int)
    done = Signal(str, bool, object)

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._threads: dict[str, threading.Thread] = {}

    def is_running(self, key: str) -> bool:
        thread = self._threads.get(key)
        return bool(thread and thread.is_alive())

    def run(self, key: str, fn) -> bool:
        if self.is_running(key):
            return False

        def target() -> None:
            try:
                result = fn(lambda done, total: self.progress.emit(key, int(done), int(total)))
            except Exception as exc:
                logger.info("background_task_failed key=%s error_type=%s", key, type(exc).__name__)
                self.done.emit(key, False, f"{type(exc).__name__}: {str(exc)[:300]}")
            else:
                self.done.emit(key, True, result)

        thread = threading.Thread(target=target, name="yuliu-task-" + key, daemon=True)
        self._threads[key] = thread
        thread.start()
        return True


def setup_logging(logs_dir: Path, *, verbose: bool = False) -> None:
    try:
        logs_dir.mkdir(parents=True, exist_ok=True)
    except OSError:
        return
    log = logging.getLogger("yuliu")
    log.setLevel(logging.INFO)
    log.propagate = False
    if not any(getattr(h, "_yuliu_handler", False) for h in log.handlers):
        handler = logging.handlers.RotatingFileHandler(
            logs_dir / "yuliu.log", maxBytes=1_000_000, backupCount=2, encoding="utf-8"
        )
        handler.setFormatter(logging.Formatter(
            "%(asctime)s %(levelname)s %(name)s %(message)s"
        ))
        handler._yuliu_handler = True  # type: ignore[attr-defined]
        log.addHandler(handler)
    if verbose and not any(getattr(h, "_yuliu_console", False) for h in log.handlers):
        console = logging.StreamHandler()
        console.setFormatter(logging.Formatter("%(levelname)s %(message)s"))
        console._yuliu_console = True  # type: ignore[attr-defined]
        log.addHandler(console)


class YuliuApp(QObject):
    def __init__(self, qt_app: QApplication, *, paths: AppPaths | None = None):
        super().__init__()
        self.qt_app = qt_app
        self.paths = paths or AppPaths.default()
        self.paths.ensure()
        self.config_store = ConfigStore(self.paths.config_file)
        # Resolve legacy cards before constructing the controller or scheduling probes.
        self.config = self.config_store.load().with_builtin_models()
        self._input = get_system_input()
        self._autostart = get_autostart_manager()
        self._hotkeys = HotkeyManager(
            self.config.toggle_shortcut, self.config.hold_key, self.config.hold_enabled
        )
        self._asr = None
        self._asr_error = False
        self._asr_token = 0
        self._corrector: LocalChatCorrector | None = None
        self._preparing = False
        self._bundle_errors: dict[str, str] = {}
        self._llm_manager = LlamaServerManager(
            self.paths.models_dir, threads=max(2, min(8, (os.cpu_count() or 4)))
        )
        self._llm_token = 0
        self._hotkeys_started = False
        self._hotkeys_disabled = os.environ.get("YULIU_DISABLE_HOTKEYS") == "1"
        self._quitting = False
        self._tray_hint_shown = False
        self._admin_hint_shown = False
        self._windows_elevated: bool | None = None
        self._perm_polls = 0
        self._perm_timer = QTimer(self)
        self._perm_timer.setInterval(1100)
        self._perm_timer.timeout.connect(self._poll_permissions)

        self.controller = DictationController(
            self.config, self._input, None, self._hotkeys, corrector=None, parent=self,
            device_refresher=lambda: self._refresh_devices(notify=False, rescan=True),
            default_device_switcher=self._use_default_microphone,
        )
        self.overlay = FloatingOverlay(self.controller)
        self.window = MainWindow(self.config, self.paths)
        self._device_monitor = AudioDeviceMonitor(self)
        self._devices_refresh_pending = False
        self._device_snapshot: tuple | None = None
        logger.info("device_monitor available=%s", self._device_monitor.available)
        self._model_windows: dict[str, object] = {}
        self.tasks = TaskRunner(self)
        self.tray: QSystemTrayIcon | None = None

        self.updater = UpdateManager(self)
        self._connect_signals()
        self._setup_tray()
        self._bootstrap()
        self.qt_app.aboutToQuit.connect(self.cleanup)

    # -- wiring ----------------------------------------------------------
    def _connect_signals(self) -> None:
        self.window.asr_action_requested.connect(self._on_asr_action)
        self.window.llm_action_requested.connect(self._on_llm_action)
        self.window.settings_saved.connect(self._on_settings_saved)
        self.window.permissions_requested.connect(self._on_permissions_requested)
        self.window.permissions_rechecked.connect(self._on_permissions_check)
        if sys.platform == "darwin":
            self.qt_app.applicationStateChanged.connect(self._on_app_state_changed)
        self.window.devices_refresh_requested.connect(lambda: self._refresh_devices(notify=True))
        self._device_monitor.changed.connect(self._on_devices_changed)
        self.window.hidden_to_tray.connect(self._on_hidden_to_tray)
        self.window.close_to_quit.connect(self.quit_app)
        self.window.shortcut_capture_changed.connect(self._hotkeys.set_capture_mode)
        self.window.open_asr_models_requested.connect(lambda: self.open_model_window("asr"))
        self.window.open_llm_models_requested.connect(lambda: self.open_model_window("llm"))
        self.window.model_state_changed.connect(lambda _kind: self._refresh_model_windows())
        self.tasks.progress.connect(self._on_task_progress)
        self.tasks.done.connect(self._on_task_done)
        self.controller.notice.connect(self._on_notice)
        self.controller.state_changed.connect(self.window.set_state)
        self.controller.state_changed.connect(self._on_controller_state)
        self.controller.level_changed.connect(self.window.set_level)
        self.controller.preview_changed.connect(self.window.preview_changed)

    def _bootstrap(self) -> None:
        logger.info("app_start version=%s platform=%s models_dir=%s", __version__, sys.platform, self.paths.models_dir)
        self._refresh_devices(notify=False)
        self._refresh_permissions()
        self._init_autostart()
        if bundled_root() is not None:
            self._prepare_models()
        else:
            self._refresh_asr_source()
            self._refresh_llm()

    def _setup_tray(self) -> None:
        if os.environ.get("YULIU_DISABLE_TRAY") == "1" or not QSystemTrayIcon.isSystemTrayAvailable():
            self.window.set_hide_on_close(False)
            self.qt_app.setQuitOnLastWindowClosed(True)
            return
        tray = QSystemTrayIcon(make_icon(), self)
        tray.setToolTip("语流 · 待命")
        menu = QMenu()
        open_action = menu.addAction("打开语流")
        open_action.triggered.connect(lambda: self.show_window())
        settings_action = menu.addAction("设置")
        settings_action.triggered.connect(lambda: self.show_window(2))
        update_action = menu.addAction("软件更新…")
        update_action.triggered.connect(lambda: self.show_window(2))
        menu.addSeparator()
        quit_action = menu.addAction("退出语流")
        quit_action.triggered.connect(self.quit_app)
        tray.setContextMenu(menu)
        tray.activated.connect(self._on_tray_activated)
        tray.show()
        self.tray = tray
        self._apply_window_behavior()
        self.qt_app.setQuitOnLastWindowClosed(False)

    def _apply_window_behavior(self) -> None:
        """Closing hides only when a tray exists and the user wants background mode."""
        self.window.set_hide_on_close(bool(self.tray is not None and self.config.continue_in_background))

    def _init_autostart(self) -> None:
        self.window.set_autostart_availability(self._autostart.supported, self._autostart.reason)
        if not self._autostart.supported:
            if self.config.autostart:
                self.config = replace(self.config, autostart=False)
                try:
                    self.config_store.save(self.config)
                except OSError:
                    pass
                self.controller.update_config(self.config)
                self.window.mark_settings_saved(self.config)
            return
        if not self.config.autostart:
            return
        try:
            # Re-write the entry on every start so moving the install keeps it valid.
            self._autostart.set_enabled(True)
        except Exception as exc:
            logger.warning("autostart_sync_failed type=%s", type(exc).__name__)
            self.config = replace(self.config, autostart=False)
            try:
                self.config_store.save(self.config)
            except OSError:
                pass
            self.controller.update_config(self.config)
            self.window.mark_settings_saved(self.config)
            self.window.show_notice("开机自启设置无法更新，已取消勾选：" + str(exc)[:120], "warn")

    # -- window / tray helpers ------------------------------------------
    def show_window(self, page: int | None = None) -> None:
        if page is not None:
            self.window.show_page(page)
        self.window.showNormal()
        self.window.raise_()
        self.window.activateWindow()

    def _on_tray_activated(self, reason) -> None:
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self.show_window()

    def _on_hidden_to_tray(self) -> None:
        if self.tray is not None and not self._tray_hint_shown:
            self._tray_hint_shown = True
            self.tray.showMessage(
                "语流仍在后台运行",
                "回到任意输入框，用快捷键即可开始或停止听写。",
                QSystemTrayIcon.MessageIcon.Information,
                4000,
            )

    def quit_app(self) -> None:
        if self._quitting:
            return
        self._quitting = True
        self._perm_timer.stop()
        try:
            self.overlay.hide()
        except Exception:
            pass
        self.window.force_close()
        self._cleanup_resources()
        self.qt_app.quit()

    def cleanup(self) -> None:
        if self._quitting:
            self._cleanup_resources()
            return
        self._quitting = True
        self._cleanup_resources()

    def _cleanup_resources(self) -> None:
        self.updater.close()
        try:
            self.controller.shutdown()
        except Exception:
            pass
        try:
            self._llm_manager.stop()
        except Exception:
            pass
        for window in list(self._model_windows.values()):
            try:
                window.hide()
            except Exception:
                pass
        if self.tray is not None:
            try:
                self.tray.hide()
            except Exception:
                pass

    # -- devices / permissions ------------------------------------------
    def _refresh_devices(
        self, *, notify: bool = False, rescan: bool = False, skip_unchanged: bool = False
    ) -> None:
        try:
            devices = refresh_input_devices() if (notify or rescan) else list_input_devices()
        except Exception:
            devices = []
        snapshot = (tuple(devices), self.config.microphone)
        if skip_unchanged and snapshot == self._device_snapshot:
            return
        self._device_snapshot = snapshot
        self.window.set_devices(devices, self.config.microphone)
        if notify:
            if devices:
                self.window.show_notice(f"检测到 {len(devices)} 个输入设备。", "info")
            else:
                self.window.show_notice("没有检测到可用的输入设备。请连接麦克风后点击“刷新设备”。", "warn")

    def _on_devices_changed(self) -> None:
        # A PortAudio rescan must wait until the active capture has closed.
        if self.controller.state != "idle":
            self._devices_refresh_pending = True
            return
        self._devices_refresh_pending = False
        self._refresh_devices(notify=False, rescan=True, skip_unchanged=True)

    def _flush_device_refresh(self) -> None:
        if self._devices_refresh_pending and self.controller.state == "idle":
            self._devices_refresh_pending = False
            self._refresh_devices(notify=False, rescan=True, skip_unchanged=True)

    def _use_default_microphone(self) -> None:
        cfg = replace(self.config, microphone=None)
        try:
            self.config_store.save(cfg)
        except (OSError, UnicodeError):
            pass
        self.config = cfg
        self.controller.update_config(cfg)
        self._refresh_devices(notify=False)

    @staticmethod
    def _is_mac_source_run() -> bool:
        # A Python launched by Terminal can inherit its AX trust. Never use
        # that as evidence that the separately bundled app has permission.
        return sys.platform == "darwin" and not getattr(sys, "frozen", False)

    def _refresh_permissions(self) -> bool:
        self._can_request_permissions = False
        admin_suggestion = ""
        try:
            if YuliuApp._is_mac_source_run():
                ok, message = False, "请双击 Yuliu.command，以独立的语流应用启动。请勿授权终端。"
            else:
                ok, message = self._input.permissions_ok()
                self._can_request_permissions = not ok
        except Exception:
            ok, message = False, "无法检查系统权限"
        if not ok and self._hotkeys_started:
            self._hotkeys.stop()
            self._hotkeys_started = False
        if ok and not self._hotkeys_started and not self._hotkeys_disabled:
            self._hotkeys_started = self._hotkeys.start()
            if not self._hotkeys_started:
                ok, message = False, "辅助功能已授权，但全局快捷键启动失败。请点击“重新检查”重试。"
        if not self._can_request_permissions:
            self._perm_timer.stop()
        if sys.platform == "win32" and ok:
            try:
                elevated = bool(self._input.is_elevated())
            except Exception:
                elevated = False
            self._windows_elevated = elevated
            logger.info("windows_elevation elevated=%s", elevated)
            if not elevated:
                admin_suggestion = WINDOWS_ADMIN_ADVICE
        self.window.set_permission_status(
            ok, message, can_request=self._can_request_permissions,
            suggestion=admin_suggestion,
        )
        if admin_suggestion and not getattr(self, "_admin_hint_shown", False):
            self.window.show_notice(admin_suggestion, "warn")
            self._admin_hint_shown = True
        return ok

    def _on_app_state_changed(self, state) -> None:
        # A tray app may return from Settings after the timer expired.
        if state == Qt.ApplicationState.ApplicationActive and not self._quitting:
            self._refresh_permissions()

    def _on_permissions_check(self) -> None:
        if self._refresh_permissions():
            self.window.show_notice("权限和快捷键检查通过。", "success")
        else:
            self.window.show_notice("检查未通过，请查看设置页的权限说明。", "warn")

    def _on_permissions_requested(self) -> None:
        YuliuApp._request_access(self)

    def _after_update(self, token: str) -> None:
        if not confirm_start(token) or sys.platform != "darwin":
            return
        repair = consume_repair_choice(token)
        if self._refresh_permissions() or not self._can_request_permissions:
            return
        self.show_window(2)
        if repair:
            self._on_renew_permissions()
        else:
            self.window.show_notice("更新完成。若辅助功能开着却不可用，请点“授权辅助功能”。", "warn")

    def _on_renew_permissions(self) -> None:
        YuliuApp._request_access(self)

    def _request_access(self) -> None:
        if YuliuApp._is_mac_source_run():
            self.window.show_notice("请退出源码进程，双击 Yuliu.command 启动独立的语流应用后再授权。请勿授权终端。", "warn")
            return
        if self._refresh_permissions():
            self.window.show_notice("权限状态正常。", "success")
            return
        if not self._can_request_permissions:
            return
        if sys.platform == "darwin" and self._perm_timer.isActive():
            self.window.show_notice("正在等待系统授权，请确认系统提示或点击“重新检查”。", "info")
            return
        try:
            if sys.platform == "darwin":
                try:
                    self._input.renew_accessibility()
                except Exception:
                    self._input.prompt_permissions()
            else:
                self._input.prompt_permissions()
        except Exception:
            self.window.show_notice("系统未完成授权请求。请在“系统设置 → 隐私与安全性 → 辅助功能”确认语流，返回后自动检查。", "warn")
            self._perm_polls = 0
            self._perm_timer.start()
            return
        self.window.show_notice("请在 macOS 提示中自行选择。若没有弹窗，请手动进入系统设置 → 隐私与安全性 → 辅助功能。", "info")
        self._perm_polls = 0
        self._perm_timer.start()

    def _poll_permissions(self) -> None:
        self._perm_polls += 1
        if self._refresh_permissions():
            self.window.show_notice("辅助功能权限已就绪。", "success")
        elif self._can_request_permissions and self._perm_polls >= 60:
            self._perm_timer.stop()
            self.window.show_notice("自动检查已暂停。授权后请返回语流，或点击“重新检查”。", "info")

    # -- ASR model lifecycle --------------------------------------------
    def _prepare_models(self) -> None:
        if self._preparing or self.controller.state != "idle":
            return
        self._preparing = True
        self._bundle_errors.clear()
        self.window.set_asr_status("installing", "正在校验内置模型，首次使用会离线解包…")
        self.window.set_llm_status("starting", "正在准备随包提供的本地修正组件…")

        def prepare(report):
            try:
                prepare_bundled(self.paths.models_dir, report)
            except BundleError as exc:
                return exc.failures
            return {}

        self.tasks.run("prepare_models", prepare)

    def _speech_models(self):
        mode = self.config.asr_mode
        return (SENSE_MODEL,) if mode == "sensevoice" else (ASR_MODEL,)

    def _refresh_asr_source(self) -> None:
        if self._preparing:
            return
        self._asr_token += 1
        self.controller.set_asr(None)
        self._asr = None
        self._asr_error = False
        error = next((self._bundle_errors[s.id] for s in self._speech_models() if s.id in self._bundle_errors), None)
        if error:
            self.window.set_asr_status("error", error)
            return
        missing = [s.title for s in self._speech_models() if not s.is_ready(self.paths.models_dir)]
        if missing:
            self.window.set_asr_status("missing", "尚未准备好：" + "、".join(missing))
            return
        self._start_asr_load()

    def _on_asr_action(self) -> None:
        if self._preparing or self.tasks.is_running("load_asr") or self.tasks.is_running("install_asr"):
            return
        root = self.paths.models_dir
        models = self._speech_models()
        if bundled_root() is not None:
            self._prepare_models()
            return
        if all(spec.is_ready(root) for spec in models):
            self._refresh_asr_source()
            return
        self.window.set_asr_status("installing", "正在准备并校验识别模型…")
        token = self._asr_token

        def work(report):
            # Development checkouts do not have a PyInstaller payload.
            total = sum(m.total_bytes for m in models)
            offset = 0
            for spec in models:
                def progress(done, size, base=offset, weight=spec.total_bytes):
                    report(base + min(weight, done * weight // max(1, size)), total)
                if spec is SENSE_MODEL:
                    install_sensevoice(root, progress=progress)
                else:
                    ModelInstaller(root).install(spec, progress=progress)
                offset += spec.total_bytes
            return token, True

        self.tasks.run("install_asr", work)

    def _judge_candidates(self, a: str, b: str) -> str:
        corrector = self._corrector
        if not (corrector and self.config.correction_enabled and self.config.llm_source == "local"):
            return ""
        return corrector.compare(a, b)

    def _start_asr_load(self) -> None:
        if self.tasks.is_running("load_asr"):
            return
        mode, token = self.config.asr_mode, self._asr_token
        threads = self.config.asr_num_threads
        self.window.set_asr_status("loading", "正在载入并预热所选识别模型…")

        def work(report):
            report(0, 2)
            if mode == "default":
                asr = StreamingAsr(self.paths.models_dir, num_threads=threads)
            else:
                asr = MultiAsr(self.paths.models_dir, mode=mode, num_threads=threads,
                               judge=self._judge_candidates if mode == "dual" else None)
            asr.load()
            report(1, 2)
            asr.warmup()
            report(2, 2)
            return token, asr

        self.tasks.run("load_asr", work)

    def _retry_asr_refresh(self) -> None:
        if self._quitting:
            return
        if self.tasks.is_running("load_asr"):
            QTimer.singleShot(50, self._retry_asr_refresh)
            return
        self._refresh_asr_source()

    @Slot(str, int, int)
    def _on_task_progress(self, key: str, done: int, total: int) -> None:
        if key == UPDATE_KEY:
            self.window.set_update_progress(done, total)
            return
        if key in ("install_asr", "prepare_models"):
            self.window.set_asr_progress(done, total)
        elif key.startswith("install_llm:"):
            token = self._token_from_key(key)
            if token == self._llm_token:
                self.window.set_llm_progress(done, total)

    def _token_from_key(self, key: str) -> int:
        try:
            return int(key.rsplit(":", 1)[1])
        except Exception:
            return -1

    @Slot(str, bool, object)
    def _on_task_done(self, key: str, ok: bool, payload: object) -> None:
        if key == UPDATE_KEY:
            self.updater.finished(ok, payload)
            return
        if self._quitting:
            return
        message = str(payload) if payload is not None else ""
        logger.info("task_finished key=%s ok=%s", key, ok)
        self._refresh_model_windows()
        if key == "prepare_models":
            self._preparing = False
            failures = payload if ok else {s.id: message for s in (ASR_MODEL, SENSE_MODEL, LLM_MODEL)}
            for key_id, detail in failures.items():
                self._bundle_errors[key_id] = "内置资源校验失败，请检查磁盘空间或重新安装。" + detail[:140]
            if self._bundle_errors:
                self.window.show_notice(next(iter(self._bundle_errors.values())), "error")
            self._refresh_asr_source()
            self._refresh_llm()
            return
        if key == "load_asr":
            token, result = (payload if isinstance(payload, tuple) and len(payload) == 2
                             else (self._asr_token, payload))
            if token != self._asr_token:
                logger.info("asr_load_stale token=%s current=%s", token, self._asr_token)
                QTimer.singleShot(0, self._retry_asr_refresh)
                return
            if ok and result is not None and bool(getattr(result, "loaded", False)):
                self._asr = result
                self._asr_error = False
                self.controller.set_asr(result)
                label = {
                    "default": "X-ASR 已载入，中英听写会实时写入输入框。",
                    "sensevoice": "SenseVoiceSmall 已载入，结束听写后写入五语识别结果。",
                    "dual": "双模型已载入，X-ASR 实时输入，SenseVoiceSmall 在结束时复核。",
                }[self.config.asr_mode]
                if getattr(result, "degraded", False):
                    label = "SenseVoiceSmall 不可用，当前仅使用 X-ASR 实时听写。"
                self.window.set_asr_status("ready", label)
                self.window.show_notice(label, "warn" if getattr(result, "degraded", False) else "success")
            else:
                self._asr = None
                self._asr_error = True
                self.controller.set_asr(None)
                detail = str(result) if result is not None else ""
                self.window.set_asr_status("error", "无法载入识别模型：" + detail)
                self.window.show_notice("无法载入识别模型：" + detail, "error")
            return
        if key == "install_asr":
            token, result = (payload if isinstance(payload, tuple) and len(payload) == 2
                             else (self._asr_token, payload))
            if token != self._asr_token:
                logger.info("asr_install_stale token=%s current=%s", token, self._asr_token)
                return
            if ok:
                self._asr_error = False
                self.window.show_notice("识别模型准备完成，正在载入…", "success")
                self._refresh_asr_source()
            else:
                self._asr_error = True
                detail = str(result) if result is not None else ""
                self.window.set_asr_status("error", "识别模型下载失败：" + detail)
                self.window.show_notice("识别模型下载失败：" + detail, "error")
            return
        if key.startswith("install_llm:"):
            token = self._token_from_key(key)
            if token != self._llm_token:
                return
            if ok:
                if isinstance(payload, str) and payload:
                    self.config = replace(self.config, llm_source="local", llm_model_path=payload)
                    self.config = self._sync_active_card_path(self.config, "llm", payload)
                    try:
                        self.config_store.save(self.config)
                        self.controller.update_config(self.config)
                        self.window.mark_settings_saved(self.config)
                    except OSError as exc:
                        self.window.set_llm_status("error", "自定义修正模型已下载，但保存配置失败：" + str(exc)[:120])
                        return
                self.window.show_notice("本地修正组件安装完成，正在启动…", "success")
                self._refresh_llm()
            else:
                self.window.set_llm_status("error", "本地修正组件安装失败：" + message)
                self.window.show_notice("本地修正组件安装失败：" + message, "error")
            return
        if key.startswith("start_llm:"):
            token = self._token_from_key(key)
            if token != self._llm_token:
                return
            if ok and isinstance(payload, tuple) and len(payload) == 2:
                base_url, api_key = payload
                self._corrector = LocalChatCorrector(str(base_url), "yuliu-local", str(api_key))
                self.controller.set_corrector(self._corrector, ready=True)
                self.window.set_llm_status(
                    "ready", "本地修正模型已启动。按稳定片段修正，停止后处理剩余文字，超时保留原文。"
                )
                self.window.show_notice("本地 AI 修正已就绪。", "success")
            else:
                self._corrector = None
                self.controller.set_corrector(None, ready=False)
                self.window.set_llm_status("error", "本地修正模型未能启动：" + message)
                self.window.show_notice("本地修正模型未能启动：" + message, "warn")
            return
        if key.startswith("external_llm:"):
            token = self._token_from_key(key)
            if token != self._llm_token:
                return
            if ok and bool(payload):
                api_key = os.environ.get("YULIU_LLM_API_KEY", "")
                model_name = self.config.llm_service_model.strip() or "yuliu-local"
                self._corrector = LocalChatCorrector(self.config.external_llm_url, model_name, api_key)
                self.controller.set_corrector(self._corrector, ready=True)
                self.window.set_llm_status("external", "已连接到配置的 OpenAI 兼容服务。")
            else:
                self._corrector = None
                self.controller.set_corrector(None, ready=False)
                self.window.set_llm_status(
                    "error", "无法连接配置的修正服务。请确认地址正确且模型服务已启动，然后点击“重试本地修正”。"
                )
            return

    # -- LLM lifecycle ---------------------------------------------------
    def _stop_llm_async(self) -> None:
        self.tasks.run("stop_llm", lambda _report: self._llm_manager.stop())

    def _llm_local_override(self) -> Path | None:
        raw = self.config.llm_model_path.strip()
        return Path(raw).expanduser() if raw else None

    def _llm_local_ready(self) -> tuple[bool, str, Path | None]:
        if not runtime_ready(self.paths.models_dir):
            return False, "尚未安装本地修正运行时", None
        custom = self._llm_local_override()
        if custom is not None:
            if not custom.is_file():
                return False, f"找不到修正模型文件：{custom}", None
            return True, "", custom
        url = self.config.llm_download_url.strip() or default_llm_download_url()
        if not is_default_llm_url(url):
            path = custom_llm_destination(url, self.paths.models_dir)
            if not path.is_file():
                return False, "尚未从配置的下载地址获取修正模型", None
            return True, "", path
        available, message = llm_available(self.paths.models_dir)
        return available, message, None

    def _refresh_llm(self) -> None:
        if self._preparing:
            return
        self._llm_token += 1
        token = self._llm_token
        self._corrector = None
        self.controller.set_corrector(None, ready=False)
        if not self.config.correction_enabled:
            self._stop_llm_async()
            self.window.set_llm_status("disabled", "智能修正已在设置中关闭。识别与实时输入照常工作。")
            return
        if LLM_MODEL.id in self._bundle_errors:
            self._stop_llm_async()
            self.window.set_llm_status("error", self._bundle_errors[LLM_MODEL.id])
            return
        if self.config.llm_source == "service":
            external = self.config.external_llm_url.strip()
            if not external:
                self._stop_llm_async()
                self.window.set_llm_status("error", "已选择修正服务，但还没有填写服务地址。")
                return
            self._stop_llm_async()
            self.window.set_llm_status("starting", "正在检查配置的修正服务…")
            api_key = os.environ.get("YULIU_LLM_API_KEY", "")
            self.tasks.run(
                f"external_llm:{token}",
                lambda _report: check_llm_health(external, 1.5, api_key=api_key),
            )
            return
        available, message, model_path = self._llm_local_ready()
        if not available:
            self.window.set_llm_status("missing", message + "。点击“安装本地修正组件”即可继续。")
            return
        self.window.set_llm_status("starting", "正在启动本地修正模型并预热，这可能需要几秒…")
        self.tasks.run(
            f"start_llm:{token}",
            lambda _report: self._llm_manager.ensure_running(timeout=75.0, model_path=model_path),
        )

    def _on_llm_action(self) -> None:
        if self._preparing:
            return
        if bundled_root() is not None:
            if LLM_MODEL.id in self._bundle_errors or not self._llm_local_ready()[0]:
                self._prepare_models()
            else:
                self._refresh_llm()
            return
        if self.tasks.is_running("install_llm") or self.tasks.is_running("start_llm"):
            return
        if self.config.llm_source == "service":
            self._refresh_llm()
            return
        if self._llm_local_override() is not None:
            # A user-selected file is never replaced automatically by a download.
            self._refresh_llm()
            return
        root = self.paths.models_dir
        url = self.config.llm_download_url.strip() or default_llm_download_url()
        default = is_default_llm_url(url)
        model_file = LLM_MODEL.files[0]
        model_path = root / model_file.path if default else custom_llm_destination(url, root)
        need_model = (not is_file_ready(model_path, model_file.size)) if default else (not model_path.is_file())
        need_runtime = not runtime_ready(root)
        if not need_runtime and not need_model:
            self._refresh_llm()
            return
        spec = runtime_spec()
        runtime_bytes = spec.archive.size if (need_runtime and spec is not None) else 0
        model_bytes = model_file.size if (default and need_model) else 0
        if default and (runtime_bytes + model_bytes) <= 0:
            self._refresh_llm()
            return
        self._llm_token += 1
        token = self._llm_token
        self._corrector = None
        self.controller.set_corrector(None, ready=False)
        self.window.set_llm_status(
            "installing",
            "正在下载本地修正模型与运行时…" if default else "正在下载自定义修正模型与运行时…",
        )
        installer = ModelInstaller(root, workers=4)

        def work(report):
            model_total = model_bytes if default else remote_size(url)
            total_local = runtime_bytes + model_total
            base = 0
            if need_runtime:
                def runtime_progress(done, _total):
                    report(base + int(done * runtime_bytes / max(1, runtime_bytes)), max(total_local, runtime_bytes))
                install_runtime(root, progress=runtime_progress)
                base += runtime_bytes
            if default:
                if need_model:
                    def model_progress(done, _total):
                        report(base + int(done * model_bytes / max(1, model_bytes)), max(total_local, base + model_bytes))
                    installer.install(LLM_MODEL, progress=model_progress)
                return True

            def custom_progress(done, this_total):
                report(base + done, max(total_local, base + done, base + this_total))
            return str(download_custom_llm(url, root, progress=custom_progress))

        self.tasks.run(f"install_llm:{token}", work)

    # -- model card windows --------------------------------------------
    def open_model_window(self, kind: str) -> None:
        if kind != "asr":
            self.window.show_notice("文字校对模型和规则已固定，无需配置。", "info")
            return
        from .model_windows import ModelCardsWindow
        window = self._model_windows.get(kind)
        if window is None:
            window = ModelCardsWindow(kind, self)
            self._model_windows[kind] = window
        window.refresh()
        window.show()
        if self.qt_app.platformName() != "offscreen":
            window.raise_()
            window.activateWindow()

    def model_window_cards(self, kind: str) -> list[dict]:
        cards = [default_card(kind, self.config)]
        if kind == "asr":
            cards.append(sensevoice_card(self.config))
        return cards

    def active_model_card_id(self, kind: str) -> str:
        return self.config.asr_mode if kind == "asr" else active_card(kind, self.config)["id"]

    def model_window_status(self, kind: str) -> tuple[str, str]:
        if kind == "asr":
            return self.window._asr_state, self.window.asr_message_label.text()
        return self.window._llm_state, self.window.llm_message_label.text()

    def downloaded_model_options(self, kind: str) -> list[dict]:
        return downloaded_model_options(kind, self.paths.models_dir, self.config)

    def _refresh_model_windows(self) -> None:
        for window in list(self._model_windows.values()):
            try:
                window.refresh()
            except Exception as exc:
                logger.info("model_window_refresh_failed type=%s", type(exc).__name__)

    def _ensure_active_model(self, kind: str) -> None:
        if kind == "asr":
            if self.window._asr_state in ("missing", "error"):
                self._on_asr_action()
        elif self.config.correction_enabled and self.window._llm_state in ("missing", "error"):
            self._on_llm_action()

    def _sync_active_card_path(self, cfg: AppConfig, kind: str, path: str) -> AppConfig:
        cards_key = f"{kind}_cards"
        cards = [dict(c) for c in getattr(cfg, cards_key)]
        active_id = getattr(cfg, f"{kind}_card_id")
        changed = False
        for i, card in enumerate(cards):
            if card.get("id") == active_id and card.get("origin") == "download" and card.get("path") != path:
                card["path"] = path
                cards[i] = card
                changed = True
        return replace(cfg, **{cards_key: cards}) if changed else cfg

    def model_download_target(self, kind: str, url: str) -> str:
        try:
            path = download_target_path(kind, url, self.paths.models_dir)
        except Exception:
            return ""
        ready = path.is_dir() if kind == "asr" else path.is_file()
        return str(path) if ready else ""

    def _fill_download_card_path(self, kind: str, card: dict) -> None:
        if card.get("origin") == "download" and not card.get("path"):
            target = self.model_download_target(kind, card.get("url", ""))
            if target:
                card["path"] = target

    def _unique_card_id(self, kind: str, card: dict) -> dict:
        cards = getattr(self.config, f"{kind}_cards")
        used = {c.get("id") for c in cards} | {"default"}
        cid = card.get("id") or new_card_id()
        while cid in used:
            cid = new_card_id()
        card["id"] = cid
        return card

    def add_model_card(self, kind: str, card: dict) -> None:
        normalized = normalize_card(kind, card)
        if normalized is None:
            return
        normalized = self._unique_card_id(kind, normalized)
        self._fill_download_card_path(kind, normalized)
        cards = [dict(c) for c in getattr(self.config, f"{kind}_cards")]
        cards.append(normalized)
        cfg = replace(self.config, **{f"{kind}_cards": cards})
        cfg = apply_card(kind, cfg, normalized)
        self._on_settings_saved(cfg)
        self._ensure_active_model(kind)
        self._refresh_model_windows()

    def update_model_card(self, kind: str, card: dict) -> None:
        if kind == "asr" and card.get("id") == "sensevoice":
            self._save_card_metadata(replace(self.config, sensevoice_settings=card_settings(kind, card)))
            return
        if card.get("id") == "default":
            cfg = replace(self.config, **{f"{kind}_default_settings": card_settings(kind, card)})
            self._save_card_metadata(cfg)
            return
        normalized = normalize_card(kind, card)
        if normalized is None:
            return
        cards_key = f"{kind}_cards"
        cards = [dict(c) for c in getattr(self.config, cards_key)]
        index = next((i for i, c in enumerate(cards) if c.get("id") == normalized.get("id")), None)
        if index is None:
            return
        existing = cards[index]
        source_keys = ("origin", "url", "service_model")
        if normalized["origin"] == "local":
            source_keys += ("path",)
        if all(existing.get(key, "") == normalized[key] for key in source_keys):
            # Keep a download path completed while this editor was open.
            existing.update(card_settings(kind, normalized), name=normalized["name"])
            self._save_card_metadata(replace(self.config, **{cards_key: cards}))
            return
        self._fill_download_card_path(kind, normalized)
        cards[index] = normalized
        cfg = replace(self.config, **{cards_key: cards})
        active_id = active_card(kind, self.config)["id"]
        if normalized.get("id") == active_id:
            cfg = apply_card(kind, cfg, normalized)
            self._on_settings_saved(cfg)
            self._ensure_active_model(kind)
        else:
            self._on_settings_saved(cfg)
        self._refresh_model_windows()

    def _can_switch_speech(self) -> bool:
        if (self.controller.state != "idle" or self._preparing
                or self.tasks.is_running("install_asr") or self.tasks.is_running("load_asr")):
            self.window.show_notice("请在模型准备和听写结束后再切换。", "warn")
            return False
        return True

    def use_model_card(self, kind: str, card_id: str) -> None:
        if kind == "asr":
            if card_id not in ASR_MODES or card_id == self.config.asr_mode:
                return
            if not self._can_switch_speech():
                return
            cfg = replace(self.config, asr_mode=card_id)
            try:
                self.config_store.save(cfg)
            except OSError:
                self.window.show_notice("无法保存识别模式，请重试。", "error")
                return
            self.config = cfg
            self.controller.update_config(cfg)
            self.window.set_model_config(cfg)
            self._refresh_asr_source()
            self._refresh_model_windows()
            return
        card = next((c for c in self.model_window_cards(kind) if c.get("id") == card_id), None)
        if card is None:
            return
        cfg = apply_card(kind, self.config, card)
        self._on_settings_saved(cfg)
        self._ensure_active_model(kind)
        self._refresh_model_windows()

    def delete_model_card(self, kind: str, card_id: str) -> None:
        if card_id == "default":
            return
        cards_key = f"{kind}_cards"
        cards = [dict(c) for c in getattr(self.config, cards_key) if c.get("id") != card_id]
        cfg = replace(self.config, **{cards_key: cards})
        if active_card(kind, self.config)["id"] == card_id:
            cfg = apply_card(kind, cfg, default_card(kind))
        self._on_settings_saved(cfg)
        self._refresh_model_windows()

    # -- settings / notices ---------------------------------------------
    def _save_card_metadata(self, cfg: AppConfig) -> None:
        cfg = cfg.with_builtin_models()
        try:
            self.config_store.save(cfg)
        except (OSError, UnicodeError):
            self.window.show_notice("保存卡片失败，请重试。", "error")
            return
        self.config = cfg
        self.controller.update_config(cfg)
        self.window.base_config = cfg
        self.window.show_notice("卡片已保存，下次听写生效。", "success")
        self._refresh_model_windows()

    def _on_settings_saved(self, cfg: AppConfig) -> None:
        cfg = cfg.with_builtin_models()
        old = self.config
        if cfg.asr_mode != old.asr_mode and not self._can_switch_speech():
            return
        autostart_error = ""
        if not self._autostart.supported and cfg.autostart:
            cfg = replace(cfg, autostart=False)
        # Apply the startup change before writing settings. If the OS refuses,
        # keep the previous checkbox state instead of claiming it succeeded.
        if self._autostart.supported and (cfg.autostart != old.autostart or cfg.autostart):
            try:
                self._autostart.set_enabled(cfg.autostart)
            except Exception as exc:
                autostart_error = str(exc)[:150]
                logger.warning("autostart_update_failed type=%s", type(exc).__name__)
                cfg = replace(cfg, autostart=old.autostart)
        try:
            self.config_store.save(cfg)
        except OSError as exc:
            self.window.show_notice("保存设置失败：" + str(exc)[:160], "error")
            self.window.settings_feedback.setText("保存失败")
            return
        self.config = cfg
        self.controller.update_config(cfg)
        self.window.mark_settings_saved(cfg)
        if old.auto_update != cfg.auto_update:
            self.updater.settings_changed(cfg.auto_update)
        self._apply_window_behavior()
        self._refresh_devices(notify=False)
        if autostart_error:
            self.window.show_notice(
                "其他设置已保存，但开机自启更新失败：" + autostart_error, "warn")
        else:
            self.window.show_notice("设置已保存。", "success")
        asr_keys = ("asr_source", "asr_model_path", "asr_service_url", "asr_service_model",
                    "asr_mode", "asr_download_url", "asr_num_threads")
        llm_keys = ("correction_enabled", "llm_source", "llm_model_path", "external_llm_url",
                    "llm_service_model", "llm_download_url")
        if any(getattr(cfg, key) != getattr(old, key) for key in asr_keys):
            self._refresh_asr_source()
        if any(getattr(cfg, key) != getattr(old, key) for key in llm_keys):
            self._refresh_llm()
        elif cfg.correction_enabled and not self.controller._corrector_ready:
            self._refresh_llm()
        self._refresh_model_windows()

    def _on_notice(self, message: str, kind: str) -> None:
        self.window.show_notice(message, kind)
        # While hidden, only warnings/errors interrupt with a tray notification.
        # Routine "listening"/"ready" notices are visible in the window and
        # tray tooltip; ballooning every session would make background use noisy.
        if self.tray is not None and not self.window.isVisible() and kind in ("warn", "error"):
            self.tray.showMessage("语流", message, QSystemTrayIcon.MessageIcon.Warning, 3500)

    def _on_controller_state(self, state: str) -> None:
        if self.tray is not None:
            if state == "listening":
                self.tray.setIcon(make_icon("listening"))
                self.tray.setToolTip("语流 · 正在聆听")
            elif state == "finalizing":
                self.tray.setIcon(make_icon("finalizing"))
                self.tray.setToolTip("语流 · 正在收尾")
            else:
                self.tray.setIcon(make_icon("ready"))
                self.tray.setToolTip("语流 · 待命")
        if state == "idle":
            self._flush_device_refresh()


def run_gui(argv: list[str] | None = None, *, start_hidden: bool = False, update_token: str = "") -> int:
    argv = list(sys.argv if argv is None else argv)
    if start_hidden:
        # Qt does not need our own launcher flag; keep its argument parsing clean.
        argv = [argument for argument in argv if argument != "--background"]
    paths = AppPaths.default()
    paths.home.mkdir(parents=True, exist_ok=True)
    instance = DesktopInstance(paths.home)
    if not instance.acquire(background=start_hidden):
        return 0
    app = QApplication.instance() or QApplication(argv)
    app.setApplicationName("Yuliu")
    app.setApplicationDisplayName("语流")
    app.setOrganizationName("Yuliu")
    app.setWindowIcon(make_icon())
    paths.ensure()
    setup_logging(paths.logs_dir)
    apply_theme(app)
    bridge = YuliuApp(app, paths=paths)
    instance.listen(bridge.show_window)
    if start_hidden and bridge.tray is not None:
        logger.info("started_hidden_in_background")
    else:
        if start_hidden:
            logger.info("background_requested_without_tray_showing_window")
        bridge.window.show()
    if update_token:
        QTimer.singleShot(0, lambda: bridge._after_update(update_token))
    return int(app.exec())
