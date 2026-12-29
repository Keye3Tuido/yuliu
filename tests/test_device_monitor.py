import time
from types import SimpleNamespace

from PySide6.QtCore import QCoreApplication, QObject, Signal

import yuliu.app as app_module
from yuliu.app import YuliuApp
from yuliu.audio import AudioDevice
from yuliu.device_monitor import AudioDeviceMonitor

_app = QCoreApplication.instance() or QCoreApplication([])


class _FakeMedia(QObject):
    audioInputsChanged = Signal()


def _wait_for(predicate, timeout: float = 1.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        _app.processEvents()
        if predicate():
            return True
        time.sleep(0.01)
    return predicate()


def test_device_monitor_coalesces_input_changes():
    media = _FakeMedia()
    monitor = AudioDeviceMonitor(media=media, debounce_ms=25)
    fired = []
    monitor.changed.connect(lambda: fired.append(True))
    assert monitor.available
    media.audioInputsChanged.emit()
    media.audioInputsChanged.emit()
    assert not fired
    assert _wait_for(lambda: len(fired) == 1)
    assert fired == [True]


def test_device_monitor_without_signal_is_inactive():
    class Silent(QObject):
        pass

    monitor = AudioDeviceMonitor(media=Silent(), debounce_ms=10)
    assert not monitor.available


class _FakeWindow:
    def __init__(self):
        self.devices = []
        self.selections = []
        self.notices = []

    def set_devices(self, devices, selected):
        self.devices.append(list(devices))
        self.selections.append(selected)

    def show_notice(self, message, kind):
        self.notices.append((message, kind))


def _fake_app(monkeypatch, devices):
    monkeypatch.setattr(app_module, "list_input_devices", lambda: list(devices))
    return SimpleNamespace(window=_FakeWindow(), config=SimpleNamespace(microphone=None), _device_snapshot=None)


def test_refresh_skips_unchanged_device_list(monkeypatch):
    devices = [AudioDevice(0, "测试麦克风", "MME", 1, True)]
    fake = _fake_app(monkeypatch, devices)
    YuliuApp._refresh_devices(fake, skip_unchanged=True)
    YuliuApp._refresh_devices(fake, skip_unchanged=True)
    assert len(fake.window.devices) == 1
    devices.append(AudioDevice(1, "USB 麦克风", "MME", 2, False))
    YuliuApp._refresh_devices(fake, skip_unchanged=True)
    assert len(fake.window.devices) == 2
    assert [d.name for d in fake.window.devices[-1]] == ["测试麦克风", "USB 麦克风"]


def test_refresh_runs_when_only_selection_changes(monkeypatch):
    devices = [AudioDevice(0, "测试麦克风", "MME", 1, True)]
    fake = _fake_app(monkeypatch, devices)
    YuliuApp._refresh_devices(fake, skip_unchanged=True)
    fake.config = SimpleNamespace(microphone=0)
    YuliuApp._refresh_devices(fake, skip_unchanged=True)
    assert fake.window.selections == [None, 0]


def test_device_change_defers_until_idle():
    fake = SimpleNamespace(controller=SimpleNamespace(state="listening"), _devices_refresh_pending=False, calls=[])
    fake._refresh_devices = lambda **kwargs: fake.calls.append(kwargs)
    YuliuApp._on_devices_changed(fake)
    assert fake._devices_refresh_pending is True
    assert fake.calls == []
    fake.controller.state = "idle"
    YuliuApp._flush_device_refresh(fake)
    assert fake._devices_refresh_pending is False
    assert fake.calls == [{"notify": False, "rescan": True, "skip_unchanged": True}]


def test_device_change_refreshes_immediately_when_idle():
    fake = SimpleNamespace(controller=SimpleNamespace(state="idle"), _devices_refresh_pending=False, calls=[])
    fake._refresh_devices = lambda **kwargs: fake.calls.append(kwargs)
    YuliuApp._on_devices_changed(fake)
    assert fake._devices_refresh_pending is False
    assert fake.calls == [{"notify": False, "rescan": True, "skip_unchanged": True}]


def test_controller_return_to_idle_flushes_pending_refresh():
    calls = []
    fake = SimpleNamespace(tray=None, _flush_device_refresh=lambda: calls.append(True))
    YuliuApp._on_controller_state(fake, "listening")
    assert calls == []
    YuliuApp._on_controller_state(fake, "idle")
    assert calls == [True]
