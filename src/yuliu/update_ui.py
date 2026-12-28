"""GitHub updates use the application task runner; only the user initiates a restart."""
from __future__ import annotations

import threading

from PySide6.QtCore import QObject, QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QCheckBox, QMessageBox

from . import __version__, updates
from .update_install import PendingUpdate, installation, prepare, restart, storage_error

KEY = "app_upgrade"


class UpdateManager(QObject):
    def __init__(self, host):
        super().__init__(host)
        self.host = host
        self.window = host.window
        self.ready: PendingUpdate | None = None
        self.busy = self.closed = self.manual = False
        self.cancel = threading.Event()
        self.window.update_requested.connect(self.clicked)
        self.timer = QTimer(self)
        self.timer.setInterval(24 * 60 * 60 * 1000)
        self.timer.timeout.connect(self.automatic)
        self.timer.start()
        if installation() is None:
            self.window.set_update_status("源码、非支持架构或受隔离位置不覆盖安装。", "查看发布页")
        else:
            QTimer.singleShot(6000, self.automatic)

    def automatic(self) -> None:
        if self.host.config.auto_update and installation() and not self.ready:
            self.check(manual=False)

    def settings_changed(self, enabled: bool) -> None:
        if not enabled and not self.manual:
            self.cancel.set()
        if enabled:
            self.automatic()

    def clicked(self) -> None:
        if self.busy or self.closed:
            return
        if self.ready:
            self.install()
        elif installation() is None:
            QDesktopServices.openUrl(QUrl(updates.PAGE))
        else:
            self.check(manual=True)

    def check(self, *, manual: bool) -> None:
        if self.busy or self.closed or self.ready:
            return
        self.busy, self.manual = True, manual
        self.cancel.clear()
        self.window.set_update_status("正在检查 GitHub 正式版…", "检查中", busy=True)

        def work(report):
            def progress(done, total):
                if self.cancel.is_set():
                    raise updates.UpdateError("检查已取消。")
                report(done, total)

            try:
                release = updates.check_latest()
                if not release or self.cancel.is_set():
                    return None
                progress(0, release.size)
                pending = prepare(release, progress)
                if self.cancel.is_set():
                    pending.discard()
                    return None
                return pending
            except updates.UpdateError as exc:
                return str(exc)
            except (ValueError, KeyError, TypeError, AttributeError):
                return "GitHub 更新信息格式异常，请检查代理或稍后重试。"
            except Exception:
                return "暂时无法完成更新，原版本仍可使用。"

        self.host.tasks.run(KEY, work)

    def finished(self, ok: bool, result: object) -> None:
        self.busy = False
        if self.closed or self.cancel.is_set():
            if isinstance(result, PendingUpdate):
                result.discard()
            if not self.closed:
                self.window.set_update_status("自动更新已关闭，仍可手动检查。")
            return
        if not ok or isinstance(result, str):
            self.window.set_update_status(result if ok else "更新检查失败，原版本仍可使用。", "重试")
            self.window.show_update_manual_link()
        elif result is None:
            self.window.set_update_status(f"已是最新正式版 v{__version__}。")
        elif isinstance(result, PendingUpdate):
            self.ready = result
            text = f"v{result.release.version} 已下载并校验。请保存当前工作后更新。"
            if result.temporary_identity:
                text += " Mac 免费版更新可能需要重新确认权限。"
            self.window.set_update_status(text, "重启并更新")
            self.window.show_notice(text + " 打开设置安装。", "info")
            if self.host.tray and self.host.controller.state == "idle":
                self.host.tray.showMessage("语流有新版本", text + " 打开设置安装。")

    def _busy(self) -> bool:
        return (self.host.controller.state != "idle" or self.host.tasks.is_running("install_asr")
                or self.host.tasks.is_running("prepare_models")
                or self.host.tasks.is_running(f"install_llm:{self.host._llm_token}"))

    def install(self) -> None:
        update = self.ready
        if not update or self.closed:
            return
        if self._busy():
            self.window.set_update_status("请等听写、收尾或模型安装结束后重试。", "重启并更新")
            return
        message = f"即将退出并安装 v{update.release.version}，设置和模型将保留。请先保存未保存的设置。"
        if update.temporary_identity:
            message += "\n\n这是免年费临时签名版，未经 Apple 公证，macOS 可能要求重新确认辅助功能或麦克风权限。"
        dialog = QMessageBox(self.window)
        dialog.setWindowTitle("重启并更新语流？")
        dialog.setText(message)
        dialog.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        dialog.setDefaultButton(QMessageBox.StandardButton.No)
        dialog.button(QMessageBox.StandardButton.Yes).setText("重启并更新")
        dialog.button(QMessageBox.StandardButton.No).setText("取消")
        repair = None
        if update.temporary_identity and self.host._input.permissions_ok()[0]:
            repair = QCheckBox("辅助功能失效时，清理语流旧授权并重新请求")
            dialog.setCheckBox(repair)
            dialog.setInformativeText("原授权可用时不做任何更改。只处理语流的辅助功能，不影响麦克风或其他应用。请在系统提示中允许。")
        if dialog.exec() != QMessageBox.StandardButton.Yes:
            return
        # The modal dialog processes events; a hotkey can start dictation in the meantime.
        if self.closed or self._busy():
            return
        try:
            restart(update, repair_access=bool(repair and repair.isChecked()))
        except Exception as exc:
            update.discard()
            self.ready = None
            if isinstance(exc, OSError):
                exc = storage_error(exc)
            message = str(exc) if isinstance(exc, updates.UpdateError) else "无法启动安装，原版未更改。"
            self.window.set_update_status(message, "重试")
            self.window.show_update_manual_link()
            return
        self.ready = None  # The detached helper now owns this directory.
        self.host.quit_app()

    def close(self) -> None:
        self.closed = True
        self.cancel.set()
        self.timer.stop()
        if self.ready:
            self.ready.discard()
            self.ready = None
