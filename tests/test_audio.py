from types import SimpleNamespace

import yuliu.audio as audio


class FakeSD:
    def __init__(self):
        self.calls = []
        self.devices = [{"name": "旧麦克风", "max_input_channels": 1, "hostapi": 0}]
        self.default = SimpleNamespace(device=(0, 0))

    def _terminate(self):
        self.calls.append("terminate")

    def _initialize(self):
        self.calls.append("initialize")
        self.devices = [
            {"name": "旧麦克风", "max_input_channels": 1, "hostapi": 0},
            {"name": "新接入麦克风", "max_input_channels": 2, "hostapi": 0},
        ]

    def query_devices(self, index=None):
        self.calls.append("query")
        if index is not None:
            return self.devices[index]
        return self.devices

    def query_hostapis(self):
        return [{"name": "CoreAudio"}]


def test_refresh_reinitializes_portaudio_to_see_new_device(monkeypatch):
    fake = FakeSD()
    monkeypatch.setattr(audio, "sd", fake)
    monkeypatch.setattr(audio, "_open_captures", 0)
    assert [d.name for d in audio.list_input_devices()] == ["旧麦克风"]
    devices = audio.refresh_input_devices()
    assert [d.name for d in devices] == ["旧麦克风", "新接入麦克风"]
    assert fake.calls == ["query", "terminate", "initialize", "query"]


def test_refresh_never_terminates_an_open_capture(monkeypatch):
    fake = FakeSD()
    monkeypatch.setattr(audio, "sd", fake)
    monkeypatch.setattr(audio, "_open_captures", 1)
    devices = audio.refresh_input_devices()
    assert [d.name for d in devices] == ["旧麦克风"]
    assert "terminate" not in fake.calls and "initialize" not in fake.calls
