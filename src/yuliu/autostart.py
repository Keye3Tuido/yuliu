r"""Cross-platform start-at-login support (current user only; no elevation).

- Windows: HKCU\Software\Microsoft\Windows\CurrentVersion\Run, value "Yuliu".
- macOS: a per-user LaunchAgent plist under ~/Library/LaunchAgents.
- Both start the current runtime with --background so the app begins in the tray.
"""
from __future__ import annotations

import os
import plistlib
import shlex
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

APP_VALUE_NAME = "Yuliu"
DEFAULT_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
MAC_LABEL = "io.yuliu.app.autostart"


class AutostartError(RuntimeError):
    pass


def runtime_command(*, background: bool = True) -> list[str]:
    """The command that starts this exact installation in background mode."""
    if getattr(sys, "frozen", False):
        args = [sys.executable]
    else:
        executable = sys.executable
        if sys.platform == "win32":
            windowless = Path(executable).with_name("pythonw.exe")
            if windowless.is_file():
                executable = str(windowless)
        args = [executable, "-m", "yuliu"]
    if background:
        args.append("--background")
    return args


def command_preview(*, background: bool = True) -> str:
    args = runtime_command(background=background)
    if sys.platform == "win32":
        return subprocess.list2cmdline(args)
    return shlex.join(args)


class Autostart(Protocol):
    supported: bool
    reason: str

    def is_enabled(self) -> bool: ...
    def set_enabled(self, enabled: bool) -> None: ...


@dataclass
class UnsupportedAutostart:
    supported: bool = False
    reason: str = "当前平台未实现开机自启（支持 Windows 与 macOS）"

    def is_enabled(self) -> bool:
        return False

    def set_enabled(self, enabled: bool) -> None:
        raise AutostartError(self.reason)


class WindowsAutostart:
    supported = True
    reason = ""

    def __init__(self, *, run_key_path: str = DEFAULT_RUN_KEY, value_name: str = APP_VALUE_NAME):
        self.run_key_path = run_key_path
        self.value_name = value_name

    def is_enabled(self) -> bool:
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, self.run_key_path, 0, winreg.KEY_READ) as key:
                value, _kind = winreg.QueryValueEx(key, self.value_name)
                return bool(str(value).strip())
        except FileNotFoundError:
            return False
        except OSError as exc:
            raise AutostartError(f"无法读取开机启动设置：{exc}") from exc

    def read_command(self) -> str:
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, self.run_key_path, 0, winreg.KEY_READ) as key:
                value, _kind = winreg.QueryValueEx(key, self.value_name)
                return str(value)
        except FileNotFoundError:
            return ""

    def set_enabled(self, enabled: bool) -> None:
        import winreg
        try:
            if enabled:
                command = subprocess.list2cmdline(runtime_command(background=True))
                with winreg.CreateKeyEx(
                    winreg.HKEY_CURRENT_USER, self.run_key_path, 0, winreg.KEY_SET_VALUE
                ) as key:
                    winreg.SetValueEx(key, self.value_name, 0, winreg.REG_SZ, command)
            else:
                try:
                    with winreg.OpenKey(
                        winreg.HKEY_CURRENT_USER, self.run_key_path, 0, winreg.KEY_SET_VALUE
                    ) as key:
                        winreg.DeleteValue(key, self.value_name)
                except FileNotFoundError:
                    pass
        except OSError as exc:
            raise AutostartError(f"无法写入开机启动设置：{exc}") from exc


class MacAutostart:
    supported = True
    reason = ""

    def __init__(self, *, plist_path: Path | None = None, label: str = MAC_LABEL, call_launchctl: bool = True):
        self.label = label
        self.plist_path = Path(plist_path) if plist_path is not None else (
            Path.home() / "Library" / "LaunchAgents" / f"{label}.plist"
        )
        self.call_launchctl = call_launchctl

    def is_enabled(self) -> bool:
        return self.plist_path.is_file()

    def _domain(self) -> str:
        return f"gui/{os.getuid()}"

    def _run(self, args: list[str]) -> subprocess.CompletedProcess:
        return subprocess.run(args, capture_output=True, text=True, timeout=15)

    def set_enabled(self, enabled: bool) -> None:
        if enabled:
            try:
                self.plist_path.parent.mkdir(parents=True, exist_ok=True)
                payload = {
                    "Label": self.label,
                    "ProgramArguments": runtime_command(background=True),
                    "RunAtLoad": True,
                    "ProcessType": "Interactive",
                    "LimitLoadToSessionType": "Aqua",
                }
                tmp = self.plist_path.with_suffix(".plist.tmp")
                tmp.write_bytes(plistlib.dumps(payload))
                os.replace(tmp, self.plist_path)
            except OSError as exc:
                raise AutostartError(f"无法写入登录项：{exc}") from exc
            if self.call_launchctl:
                # bootstrap is the modern interface. If an old copy is loaded,
                # bootout it first, then try once more; fall back to legacy load.
                r = self._run(["launchctl", "bootstrap", self._domain(), str(self.plist_path)])
                if r.returncode != 0:
                    self._run(["launchctl", "bootout", self._domain(), str(self.plist_path)])
                    r = self._run(["launchctl", "bootstrap", self._domain(), str(self.plist_path)])
                if r.returncode != 0:
                    r2 = self._run(["launchctl", "load", "-w", str(self.plist_path)])
                    if r2.returncode != 0:
                        raise AutostartError(
                            "macOS launchctl 无法加载登录项：" + (r.stderr or r2.stderr or "unknown error")[:180]
                        )
        else:
            if self.call_launchctl:
                self._run(["launchctl", "bootout", self._domain(), str(self.plist_path)])
            try:
                self.plist_path.unlink(missing_ok=True)
            except OSError as exc:
                raise AutostartError(f"无法移除登录项：{exc}") from exc


def get_autostart_manager(*, windows_run_key: str | None = None, mac_plist_path: Path | None = None):
    if sys.platform == "win32":
        return WindowsAutostart(run_key_path=windows_run_key or DEFAULT_RUN_KEY)
    if sys.platform == "darwin":
        return MacAutostart(plist_path=mac_plist_path)
    return UnsupportedAutostart()
