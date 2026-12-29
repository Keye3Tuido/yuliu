r"""Cross-platform start-at-login support (current user only).

- Windows: an elevated process registers a per-user logon Scheduled Task that
  runs with HighestAvailable, so logon starts the app as administrator without
  a UAC prompt. A non-elevated process falls back to the current user's
  HKCU\Software\Microsoft\Windows\CurrentVersion\Run value "Yuliu".
- macOS: a per-user LaunchAgent plist under ~/Library/LaunchAgents.
- Both start the current runtime with --background so the app begins in the tray.
"""
from __future__ import annotations

import os
import plistlib
import shlex
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Protocol
from xml.sax.saxutils import escape

APP_VALUE_NAME = "Yuliu"
DEFAULT_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
MAC_LABEL = "io.yuliu.app.autostart"
WINDOWS_TASK_NAME = "Yuliu Autostart"
WINDOWS_TASK_DELAY = "PT10S"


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


def _windows_user_id() -> str:
    user = os.environ.get("USERNAME", "").strip()
    domain = os.environ.get("USERDOMAIN", "").strip()
    if domain and user:
        return f"{domain}\\{user}"
    return user or os.environ.get("USER", "").strip()


def _process_is_elevated() -> bool:
    try:
        from .system.windows import is_process_elevated
        return bool(is_process_elevated())
    except Exception:
        return False


def _output_excerpt(result: subprocess.CompletedProcess) -> str:
    detail = (result.stderr or result.stdout or "").strip()
    return detail[:240] if detail else f"退出码 {result.returncode}"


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

    def __init__(
        self,
        *,
        run_key_path: str = DEFAULT_RUN_KEY,
        value_name: str = APP_VALUE_NAME,
        task_name: str = WINDOWS_TASK_NAME,
        elevated: Callable[[], bool] | None = None,
    ):
        self.run_key_path = run_key_path
        self.value_name = value_name
        self.task_name = task_name
        self._elevated = elevated or _process_is_elevated

    def is_enabled(self) -> bool:
        return self._task_exists() or bool(self._read_run_value())

    def read_command(self) -> str:
        legacy = self._read_run_value()
        if legacy:
            return legacy
        if self._task_exists():
            return command_preview(background=True)
        return ""

    def set_enabled(self, enabled: bool) -> None:
        if enabled:
            command = runtime_command(background=True)
            if self._elevated():
                self._delete_run_value()
                self._register_task(command)
            elif self._task_exists():
                # An elevated logon task already owns startup; never add a second entry.
                self._delete_run_value()
            else:
                self._write_run_value(command)
        else:
            self._delete_task()
            self._delete_run_value()

    # -- legacy current-user Run value -----------------------------------

    def _read_run_value(self) -> str:
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, self.run_key_path, 0, winreg.KEY_READ) as key:
                value, _kind = winreg.QueryValueEx(key, self.value_name)
                return str(value).strip()
        except FileNotFoundError:
            return ""
        except OSError as exc:
            raise AutostartError(f"无法读取开机启动设置：{exc}") from exc

    def _write_run_value(self, command: list[str]) -> None:
        import winreg
        try:
            command_text = subprocess.list2cmdline(command)
            with winreg.CreateKeyEx(
                winreg.HKEY_CURRENT_USER, self.run_key_path, 0, winreg.KEY_SET_VALUE
            ) as key:
                winreg.SetValueEx(key, self.value_name, 0, winreg.REG_SZ, command_text)
        except OSError as exc:
            raise AutostartError(f"无法写入开机启动设置：{exc}") from exc

    def _delete_run_value(self) -> None:
        import winreg
        try:
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER, self.run_key_path, 0, winreg.KEY_SET_VALUE
            ) as key:
                winreg.DeleteValue(key, self.value_name)
        except FileNotFoundError:
            pass
        except OSError as exc:
            raise AutostartError(f"无法移除旧的开机启动设置：{exc}") from exc

    # -- elevated logon task ---------------------------------------------

    def _schtasks(self, *args: str) -> subprocess.CompletedProcess:
        try:
            return subprocess.run(
                ["schtasks.exe", *args],
                capture_output=True,
                text=True,
                errors="replace",
                timeout=20,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise AutostartError(f"无法调用 Windows 任务计划程序：{exc}") from exc

    def _task_exists(self) -> bool:
        return self._schtasks("/Query", "/TN", self.task_name).returncode == 0

    def _register_task(self, command: list[str]) -> None:
        xml = self._task_xml(command)
        temp: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                "w", encoding="utf-16", prefix="yuliu-autostart-", suffix=".xml", delete=False
            ) as handle:
                handle.write(xml)
                temp = Path(handle.name)
            result = self._schtasks("/Create", "/TN", self.task_name, "/XML", str(temp), "/F")
            if result.returncode != 0:
                raise AutostartError("无法创建管理员开机启动任务：" + _output_excerpt(result))
        except OSError as exc:
            raise AutostartError(f"无法写入开机启动任务配置：{exc}") from exc
        finally:
            if temp is not None:
                try:
                    temp.unlink()
                except OSError:
                    pass

    def _delete_task(self) -> None:
        if not self._task_exists():
            return
        result = self._schtasks("/Delete", "/TN", self.task_name, "/F")
        if result.returncode != 0 and self._task_exists():
            raise AutostartError("无法移除开机启动任务：" + _output_excerpt(result))

    def _task_xml(self, command: list[str]) -> str:
        user = escape(_windows_user_id())
        executable = command[0]
        arguments = subprocess.list2cmdline(command[1:])
        workdir = str(Path(executable).parent) if getattr(sys, "frozen", False) else str(Path.cwd())
        lines = [
            '<?xml version="1.0" encoding="UTF-16"?>',
            '<Task version="1.3" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">',
            '  <RegistrationInfo>',
            '    <Description>登录后以管理员权限后台启动语流</Description>',
            '  </RegistrationInfo>',
            '  <Principals>',
            '    <Principal id="Author">',
            f'      <UserId>{user}</UserId>',
            '      <LogonType>InteractiveToken</LogonType>',
            '      <RunLevel>HighestAvailable</RunLevel>',
            '    </Principal>',
            '  </Principals>',
            '  <Settings>',
            '    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>',
            '    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>',
            '    <ExecutionTimeLimit>PT0S</ExecutionTimeLimit>',
            '    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>',
            '    <RestartOnFailure>',
            '      <Count>2</Count>',
            '      <Interval>PT1M</Interval>',
            '    </RestartOnFailure>',
            '    <IdleSettings>',
            '      <StopOnIdleEnd>false</StopOnIdleEnd>',
            '      <RestartOnIdle>false</RestartOnIdle>',
            '    </IdleSettings>',
            '    <UseUnifiedSchedulingEngine>true</UseUnifiedSchedulingEngine>',
            '  </Settings>',
            '  <Triggers>',
            '    <LogonTrigger>',
            '      <Enabled>true</Enabled>',
            f'      <UserId>{user}</UserId>',
            f'      <Delay>{WINDOWS_TASK_DELAY}</Delay>',
            '    </LogonTrigger>',
            '  </Triggers>',
            '  <Actions Context="Author">',
            '    <Exec>',
            f'      <Command>{escape(executable)}</Command>',
            f'      <Arguments>{escape(arguments)}</Arguments>',
            f'      <WorkingDirectory>{escape(workdir)}</WorkingDirectory>',
            '    </Exec>',
            '  </Actions>',
            '</Task>',
            '',
        ]
        return "\n".join(lines)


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
