import plistlib
import sys
import uuid
from pathlib import Path

import pytest

from yuliu.autostart import MacAutostart, WindowsAutostart, runtime_command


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


@pytest.mark.skipif(sys.platform != "win32", reason="Windows registry")
def test_windows_autostart_roundtrip_in_isolated_key():
    import winreg
    parent = f"Software\\YuliuTests\\Autostart-{uuid.uuid4().hex}"
    mgr = WindowsAutostart(run_key_path=parent)
    try:
        assert not mgr.is_enabled()
        mgr.set_enabled(True)
        assert mgr.is_enabled()
        assert "--background" in mgr.read_command()
        mgr.set_enabled(False)
        assert not mgr.is_enabled()
    finally:
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, parent)
        except OSError:
            pass
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, "Software\\YuliuTests")
        except OSError:
            pass
