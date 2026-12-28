"""Microphone capture that delivers 16 kHz mono float32 chunks."""
from __future__ import annotations

import queue
import sys
import threading
from dataclasses import dataclass
from typing import Any

import numpy as np

try:
    import sounddevice as sd
except Exception:  # pragma: no cover - import error is reported at use time
    sd = None  # type: ignore[assignment]


_capture_lock = threading.Lock()
_open_captures = 0


class AudioUnavailable(RuntimeError):
    pass


@dataclass(frozen=True)
class AudioDevice:
    index: int
    name: str
    hostapi: str
    channels: int
    is_default: bool

    def label(self) -> str:
        suffix = " · 默认" if self.is_default else ""
        return f"{self.name} ({self.hostapi}){suffix}"


def list_input_devices() -> list[AudioDevice]:
    if sd is None:
        return []
    try:
        devices = sd.query_devices()
        hostapis = sd.query_hostapis()
        try:
            default_in = int(sd.default.device[0])
        except Exception:
            default_in = None
    except Exception:
        return []
    result: list[AudioDevice] = []
    for i, dev in enumerate(devices):
        try:
            channels = int(dev.get("max_input_channels", 0))
        except Exception:
            continue
        if channels <= 0:
            continue
        api_index = int(dev.get("hostapi", 0) or 0)
        api_name = ""
        if 0 <= api_index < len(hostapis):
            api_name = str(hostapis[api_index].get("name", ""))
        result.append(
            AudioDevice(
                index=i,
                name=str(dev.get("name", f"输入设备 {i}")),
                hostapi=api_name,
                channels=channels,
                is_default=(i == default_in),
            )
        )
    return result


def refresh_input_devices() -> list[AudioDevice]:
    """Rescan host input devices after a microphone is plugged in or removed.

    PortAudio enumerates devices when it initializes; on macOS (CoreAudio) it
    does not notice later hotplug events until it is terminated and initialized
    again. Never terminate the backend while a capture stream is open.
    """
    if sd is not None and _open_captures == 0:
        try:
            sd._terminate()
            sd._initialize()
        except Exception:
            # Keep the current PortAudio state; listing below still works.
            pass
    return list_input_devices()


def default_input_index() -> int | None:
    if sd is None:
        return None
    try:
        value = sd.default.device[0]
        return int(value) if value is not None and int(value) >= 0 else None
    except Exception:
        return None


def device_available(device: int | None = None) -> tuple[bool, str]:
    """Cheap preflight before opening a stream."""
    if sd is None:
        return False, "音频后端未安装：缺少 sounddevice"
    index = default_input_index() if device is None else int(device)
    if index is None:
        return False, "系统没有设置默认麦克风"
    devices = list_input_devices()
    if not any(d.index == index for d in devices):
        return False, "所选麦克风不存在或没有输入通道，请到设置中重新选择"
    return True, ""


def _resample_to_16k(samples: np.ndarray, source_rate: int) -> np.ndarray:
    if source_rate == 16000 or len(samples) == 0:
        return np.asarray(samples, dtype=np.float32)
    out_len = max(1, int(round(len(samples) * 16000.0 / source_rate)))
    old_x = np.arange(len(samples), dtype=np.float64)
    new_x = np.linspace(0.0, len(samples) - 1, out_len, dtype=np.float64)
    return np.interp(new_x, old_x, samples).astype(np.float32)


class MicrophoneCapture:
    """Open the selected input; the PortAudio callback only copies audio.

    A fresh capture instance is used for each dictation session.
    """

    def __init__(self, device: int | None = None, *, block_ms: int = 100, target_rate: int = 16000):
        self.device = device
        self.block_ms = block_ms
        self.target_rate = target_rate
        self.audio_queue: queue.Queue[np.ndarray] = queue.Queue()
        self.level = 0.0
        self.overflow_count = 0
        self._stream: Any = None
        self._lock = threading.Lock()
        self._closing = False
        self._rate_used = target_rate
        self.is_open = False
        self._counted = False

    def start(self) -> None:
        ok, reason = device_available(self.device)
        if not ok:
            raise AudioUnavailable(reason)
        index = default_input_index() if self.device is None else int(self.device)
        assert index is not None
        try:
            info = sd.query_devices(index)
        except Exception as exc:
            raise AudioUnavailable(f"读取麦克风信息失败：{exc}") from exc
        native_rate = int(round(float(info.get("default_samplerate") or 16000)))
        attempts = [self.target_rate]
        if native_rate != self.target_rate:
            attempts.append(native_rate)
        last_error: Exception | None = None
        for rate in attempts:
            try:
                stream = sd.InputStream(
                    samplerate=rate,
                    channels=1,
                    dtype="float32",
                    blocksize=max(256, int(rate * self.block_ms / 1000)),
                    device=index,
                    callback=self._callback,
                    latency="low",
                )
                stream.start()
                self._stream = stream
                self._rate_used = rate
                self.is_open = True
                global _open_captures
                with _capture_lock:
                    _open_captures += 1
                    self._counted = True
                return
            except Exception as exc:
                last_error = exc
                try:
                    stream.close()
                except Exception:
                    pass
        raise AudioUnavailable(f"无法打开麦克风：{last_error}")

    def _callback(self, indata: Any, frames: int, _time: Any, status: Any) -> None:
        if self._closing:
            return
        try:
            samples = np.asarray(indata[:, 0], dtype=np.float32).copy()
            if self._rate_used != self.target_rate:
                samples = _resample_to_16k(samples, self._rate_used)
            with self._lock:
                energy = float(np.mean(np.square(samples))) if len(samples) else 0.0
                self.level = self.level * 0.55 + (energy ** 0.5) * 0.45
                if getattr(status, "input_overflow", False):
                    self.overflow_count += 1
            if not self._closing:
                self.audio_queue.put_nowait(samples)
        except Exception:
            # Never let a display/level issue kill the audio callback.
            pass

    def stop(self) -> None:
        global _open_captures
        self._closing = True
        stream = self._stream
        self._stream = None
        if stream is not None:
            try:
                stream.stop()
            except Exception:
                pass
            try:
                stream.close()
            except Exception:
                pass
        self.is_open = False
        if self._counted:
            with _capture_lock:
                _open_captures = max(0, _open_captures - 1)
                self._counted = False

    def get_level(self) -> float:
        with self._lock:
            return self.level

    def healthy(self) -> bool:
        """The stream is still active; false means the capture cannot be used."""
        stream = self._stream
        if not self.is_open or stream is None:
            return False
        try:
            return bool(stream.active)
        except Exception:
            return True
