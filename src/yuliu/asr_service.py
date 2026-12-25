"""Speech-to-text through a user-configured OpenAI-compatible HTTP service.

This is a pragmatic pseudo-streaming adapter: while the user speaks, it sends
the accumulated audio to /v1/audio/transcriptions about once a second and
replaces the partial text with each response. It is not required for the
default offline path and is used only after the user selects a service URL.
"""
from __future__ import annotations

import io
import json
import queue
import threading
import time
import urllib.request
import uuid
import wave
from pathlib import Path

import numpy as np

from .asr import AsrEvent, AsrUnavailable, SAMPLE_RATE


class AsrServiceError(RuntimeError):
    pass


def transcription_url(base_url: str) -> str:
    base = (base_url or "").strip().rstrip("/")
    if not base:
        raise ValueError("识别服务地址不能为空")
    if base.endswith("/audio/transcriptions"):
        return base
    if base.endswith("/v1"):
        return base + "/audio/transcriptions"
    return base + "/v1/audio/transcriptions"


def _wav_bytes(samples: np.ndarray) -> bytes:
    pcm = (np.clip(samples, -1.0, 1.0) * 32767.0).astype("<i2").tobytes()
    buf = io.BytesIO()
    with wave.open(buf, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(SAMPLE_RATE)
        out.writeframes(pcm)
    return buf.getvalue()


def transcribe_http(
    base_url: str,
    samples: np.ndarray,
    *,
    model: str = "whisper-1",
    api_key: str = "",
    timeout: float = 1.8,
) -> str:
    """POST a 16 kHz mono WAV and return the OpenAI-compatible JSON text."""
    url = transcription_url(base_url)
    boundary = "----Yuliu" + uuid.uuid4().hex
    wav = _wav_bytes(np.asarray(samples, dtype=np.float32))
    parts: list[bytes] = []
    for name, value in (("model", model or "whisper-1"), ("response_format", "json")):
        parts.append(
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"\r\n\r\n{value}\r\n".encode("utf-8")
        )
    parts.append(
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"audio.wav\"\r\n"
        "Content-Type: audio/wav\r\n\r\n".encode("utf-8") + wav + b"\r\n"
    )
    parts.append(f"--{boundary}--\r\n".encode("utf-8"))
    headers = {"Content-Type": f"multipart/form-data; boundary={boundary}", "Accept": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    request = urllib.request.Request(url, data=b"".join(parts), headers=headers, method="POST")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(request, timeout=max(0.2, float(timeout))) as response:
            data = json.loads(response.read().decode("utf-8"))
    except Exception as exc:
        raise AsrServiceError(f"{type(exc).__name__}: {str(exc)[:160]}") from exc
    text = data.get("text") if isinstance(data, dict) else None
    if not isinstance(text, str):
        # A few whisper.cpp builds return {"results": [{"text": "..."}]}
        results = data.get("results") if isinstance(data, dict) else None
        if isinstance(results, list) and results and isinstance(results[0], dict):
            text = results[0].get("text")
    if not isinstance(text, str):
        raise AsrServiceError("识别服务响应中没有 text 字段")
    return text.strip()


def check_asr_service(
    base_url: str, *, model: str = "whisper-1", api_key: str = "", timeout: float = 10.0
) -> tuple[bool, str]:
    try:
        transcribe_http(
            base_url, np.zeros(int(SAMPLE_RATE * 0.12), dtype=np.float32),
            model=model, api_key=api_key, timeout=timeout,
        )
        return True, ""
    except Exception as exc:
        return False, f"{type(exc).__name__}: {str(exc)[:160]}"


class ServiceAsr:
    """A local drop-in replacement for StreamingAsr backed by an HTTP service."""

    def __init__(self, base_url: str, *, model: str = "whisper-1", api_key: str = "",
                 partial_interval_s: float = 0.8, request_timeout_s: float = 1.8):
        self.base_url = (base_url or "").strip()
        self.model = (model or "whisper-1").strip() or "whisper-1"
        self.api_key = api_key
        self.partial_interval_s = max(0.3, min(5.0, float(partial_interval_s)))
        self.request_timeout_s = max(0.4, min(10.0, float(request_timeout_s)))
        self.loaded = False
        self.load_seconds = 0.0
        self.last_error = ""

    def load(self) -> None:
        started = time.perf_counter()
        ok, message = check_asr_service(self.base_url, model=self.model, api_key=self.api_key, timeout=10.0)
        if not ok:
            self.last_error = message
            raise AsrUnavailable("无法连接识别服务：" + message)
        self.loaded = True
        self.load_seconds = time.perf_counter() - started

    def warmup(self) -> None:
        if not self.loaded:
            self.load()

    def start_worker(self, *, generation: int, audio_queue, sentinel, cancel_event,
                     on_event) -> "ServiceAsrWorker":
        if not self.loaded:
            self.load()
        worker = ServiceAsrWorker(
            provider=self, generation=generation, audio_queue=audio_queue, sentinel=sentinel,
            cancel_event=cancel_event, on_event=on_event,
        )
        worker.daemon = True
        worker.start()
        return worker


class ServiceAsrWorker(threading.Thread):
    def __init__(self, *, provider: ServiceAsr, generation: int, audio_queue, sentinel,
                 cancel_event: threading.Event, on_event):
        super().__init__(name="yuliu-service-asr", daemon=True)
        self.provider = provider
        self.generation = generation
        self.audio_queue = audio_queue
        self.sentinel = sentinel
        self.cancel_event = cancel_event
        self.on_event = on_event
        self.last_text = ""
        self.last_error = ""

    def _call(self, samples: np.ndarray) -> str | None:
        try:
            return transcribe_http(
                self.provider.base_url, samples, model=self.provider.model,
                api_key=self.provider.api_key, timeout=self.provider.request_timeout_s,
            )
        except Exception as exc:
            self.last_error = f"{type(exc).__name__}: {str(exc)[:160]}"
            return None

    def _emit_if_changed(self, text: str | None) -> None:
        if text is None or text == self.last_text:
            return
        self.last_text = text
        self.on_event(AsrEvent(self.generation, text, False))

    def run(self) -> None:
        chunks: list[np.ndarray] = []
        next_partial = time.monotonic() + self.provider.partial_interval_s
        try:
            while True:
                if self.cancel_event.is_set():
                    return
                try:
                    chunk = self.audio_queue.get(timeout=0.05)
                except queue.Empty:
                    chunk = None
                if chunk is self.sentinel:
                    break
                if chunk is not None:
                    array = np.asarray(chunk, dtype=np.float32)
                    if array.size:
                        chunks.append(array)
                now = time.monotonic()
                if chunks and now >= next_partial:
                    text = self._call(np.concatenate(chunks))
                    self._emit_if_changed(text)
                    next_partial = time.monotonic() + self.provider.partial_interval_s
            if self.cancel_event.is_set():
                return
            final_text = self.last_text
            if chunks:
                got = self._call(np.concatenate(chunks))
                if got is not None:
                    final_text = got
            self.last_text = final_text
            self.on_event(AsrEvent(self.generation, final_text, True))
        except Exception as exc:
            self.last_error = f"{type(exc).__name__}: {str(exc)[:160]}"
            if not self.cancel_event.is_set():
                try:
                    self.on_event(AsrEvent(self.generation, self.last_text, True))
                except Exception:
                    pass
