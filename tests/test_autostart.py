import plistlib
import subprocess
import sys
import uuid
from pathlib import Path
from xml.etree import ElementTree

import pytest

from yuliu.autostart import MacAutostart, WindowsAutostart, runtime_command

_TASK_NS = {"task": "http://schemas.microsoft.com/windows/2004/02/mit/task"}


def _cleanup_test_registry(parent: str) -> None:
    import winreg
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, parent)
    except OSError:
        pass
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, r"Software\YuliuTests")
    except OSError:
        pass


def _delete_test_task(name: str) -> None:
    try:
        subprocess.run(
            ["schtasks.exe", "/Delete", "/TN", name, "/F"],
            capture_output=True, timeout=20,
        )
    except OSError:
        pass


def test_runtime_command_background_flag_and_frozen(monkeypatch):
    args = runtime_command(background=True)
    assert args[-1] == "--background"
    assert "--background" not in runtime_command(background=False)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", r"C:\Apps\Yuliu\Yuliu.exe")
    assert runtime_command(background=True) == [r"C:\Apps\Yuliu\Yuliu.exe", "--background"]


def test_mac_launchagent_roundtrip_without_launchctl(tmp_path):
    path = tmp_path / "Library" / "LaunchAgents" / "io.yuliu.test.plist"
    mgr = MacAutostart(plist_path=path, label="io.yuliu.test", call_launchctl=False)
    assert not mgr.is_enabled()
    mgr.set_enabled(True)
    assert mgr.is_enabled()
    data = plistlib.loads(path.read_bytes())
    assert data["Label"] == "io.yuliu.test"
    assert data["RunAtLoad"] is True
    assert data["ProgramArguments"][-1] == "--background"
    mgr.set_enabled(False)
    assert not mgr.is_enabled()
    assert not path.exists()


@pytest.mark.skipif(sys.platform != "win32", reason="Windows task XML")
def test_windows_autostart_task_xml_uses_highest_privilege_and_logon_trigger(monkeypatch):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", r"C:\Apps\Yuliu\Yuliu-Windows-x64.exe")
    mgr = WindowsAutostart(task_name="YuliuTests XML", elevated=lambda: True)
    xml = mgr._task_xml(runtime_command(background=True))
    root = ElementTree.fromstring(xml.encode("utf-16"))

    principal = root.find("task:Principals/task:Principal", _TASK_NS)
    assert principal is not None
    assert principal.findtext("task:LogonType", namespaces=_TASK_NS) == "InteractiveToken"
    assert principal.findtext("task:RunLevel", namespaces=_TASK_NS) == "HighestAvailable"
    assert principal.findtext("task:UserId", namespaces=_TASK_NS)

    trigger = root.find("task:Triggers/task:LogonTrigger", _TASK_NS)
    assert trigger is not None
    assert trigger.findtext("task:Enabled", namespaces=_TASK_NS) == "true"
    assert trigger.findtext("task:Delay", namespaces=_TASK_NS) == "PT10S"
    assert trigger.findtext("task:UserId", namespaces=_TASK_NS)

    action = root.find("task:Actions/task:Exec", _TASK_NS)
    assert action is not None
    assert action.findtext("task:Command", namespaces=_TASK_NS) == r"C:\Apps\Yuliu\Yuliu-Windows-x64.exe"
    assert action.findtext("task:Arguments", namespaces=_TASK_NS) == "--background"
    assert action.findtext("task:WorkingDirectory", namespaces=_TASK_NS) == r"C:\Apps\Yuliu"

    settings = root.find("task:Settings", _TASK_NS)
    assert settings is not None
    assert settings.findtext("task:ExecutionTimeLimit", namespaces=_TASK_NS) == "PT0S"
    assert settings.findtext("task:MultipleInstancesPolicy", namespaces=_TASK_NS) == "IgnoreNew"


@pytest.mark.skipif(sys.platform != "win32", reason="Windows registry")
def test_windows_autostart_non_elevated_writes_run_key():
    parent = f"Software\\YuliuTests\\Autostart-{uuid.uuid4().hex}"
    task = f"YuliuTests Autostart {uuid.uuid4().hex}"
    mgr = WindowsAutostart(run_key_path=parent, task_name=task, elevated=lambda: False)
    try:
        assert not mgr.is_enabled()
        mgr.set_enabled(True)
        assert mgr.is_enabled()
        assert "--background" in mgr.read_command()
        assert not mgr._task_exists()
        mgr.set_enabled(False)
        assert not mgr.is_enabled()
    finally:
        _cleanup_test_registry(parent)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows task scheduler")
def test_windows_autostart_non_elevated_keeps_existing_elevated_task(monkeypatch):
    import winreg
    parent = f"Software\\YuliuTests\\Autostart-{uuid.uuid4().hex}"
    mgr = WindowsAutostart(run_key_path=parent, task_name="YuliuTests Existing", elevated=lambda: False)
    monkeypatch.setattr(mgr, "_task_exists", lambda: True)
    try:
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, parent, 0, winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, "Yuliu", 0, winreg.REG_SZ, r"C:\old\Yuliu.exe --background")
        mgr.set_enabled(True)
        assert not mgr._read_run_value()
    finally:
        _cleanup_test_registry(parent)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows task scheduler")
def test_windows_autostart_elevated_registers_highest_task_and_cleans_legacy_run():
    from yuliu.system.windows import is_process_elevated
    if not is_process_elevated():
        pytest.skip("需要管理员权限验证最高权限计划任务")
    import winreg
    suffix = uuid.uuid4().hex
    task = f"YuliuTests Autostart {suffix}"
    parent = f"Software\\YuliuTests\\Autostart-{suffix}"
    mgr = WindowsAutostart(run_key_path=parent, task_name=task, elevated=lambda: True)
    try:
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, parent, 0, winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, "Yuliu", 0, winreg.REG_SZ, r"C:\old\Yuliu.exe --background")
        assert mgr.is_enabled()
        assert mgr.read_command() == r"C:\old\Yuliu.exe --background"
        mgr.set_enabled(True)
        assert mgr._task_exists()
        assert mgr.is_enabled()
        assert mgr.read_command().endswith("--background")
        assert not mgr._read_run_value()
        mgr.set_enabled(False)
        assert not mgr._task_exists()
        assert not mgr.is_enabled()
    finally:
        _delete_test_task(task)
        _cleanup_test_registry(parent)
