"""Offline streaming ASR through sherpa-onnx's online Zipformer transducer."""
from __future__ import annotations

import queue
import threading
import time
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import numpy as np
from yuliu.models import ASR_MODEL

SAMPLE_RATE = 16000
BLOCK_SAMPLES = 1600  # 100 ms
# The streaming transducer needs trailing silence to emit its last frames. Earlier
# experiments with a 0.24 s tail dropped words when speech stopped mid-sentence;
# 1.5 s matched a 2.5 s tail at every tested cut point. This silence is fed only
# after the user stops and is decoded in small steps so trailing words appear
# progressively during finalization.
FINAL_DRAIN_SECONDS = 1.5
FINAL_DRAIN_STEP_SAMPLES = 1600  # 100 ms


class AsrUnavailable(RuntimeError):
    pass


@dataclass(frozen=True)
class AsrEvent:
    generation: int
    text: str
    final: bool


@dataclass(frozen=True)
class AsrPaths:
    directory: Path
    tokens: Path
    encoder: Path
    decoder: Path
    joiner: Path


def _find_model_file(directory: Path, preferred: tuple[str, ...], pattern: str) -> Path:
    for name in preferred:
        candidate = directory / name
        if candidate.is_file():
            return candidate
    matches = sorted(directory.glob(pattern))
    if matches:
        return matches[0]
    return directory / preferred[0]


def resolve_asr_paths(models_root: Path, model_dir: Path | None = None) -> AsrPaths:
    """Use the installed default, or a user-selected sherpa-onnx model directory."""
    if model_dir is not None:
        directory = Path(model_dir).expanduser().resolve()
    else:
        base = ASR_MODEL.files[0].path
        directory = Path(models_root) / Path(base).parent
    if not directory.is_dir():
        raise AsrUnavailable(f"识别模型目录不存在：{directory}")
    paths = AsrPaths(
        directory=directory,
        tokens=_find_model_file(directory, ("tokens.txt",), "tokens*.txt"),
        encoder=_find_model_file(directory, ("encoder.int8.onnx", "encoder.onnx"), "encoder*.onnx"),
        decoder=_find_model_file(directory, ("decoder.onnx", "decoder.int8.onnx"), "decoder*.onnx"),
        joiner=_find_model_file(directory, ("joiner.int8.onnx", "joiner.onnx"), "joiner*.onnx"),
    )
    for path in (paths.tokens, paths.encoder, paths.decoder, paths.joiner):
        if not path.is_file():
            raise AsrUnavailable(f"流式识别模型文件缺失：{path.name}")
    return paths


def _finish_with_drain(recognizer, stream, last_text: str, *,
                      on_change: Callable[[str], None] | None = None,
                      cancel_event: threading.Event | None = None) -> str | None:
    """Feed trailing silence, emit changing text, then finish the stream.

    Returns None when cancelled. The caller emits the final event afterwards.
    """
    step = np.zeros(FINAL_DRAIN_STEP_SAMPLES, dtype=np.float32)
    steps = max(1, int(round(FINAL_DRAIN_SECONDS * SAMPLE_RATE / FINAL_DRAIN_STEP_SAMPLES)))
    for _ in range(steps):
        if cancel_event is not None and cancel_event.is_set():
            return None
        stream.accept_waveform(SAMPLE_RATE, step)
        while recognizer.is_ready(stream):
            recognizer.decode_stream(stream)
        text = recognizer.get_result(stream).strip()
        if text != last_text:
            last_text = text
            if on_change is not None:
                on_change(text)
    if cancel_event is not None and cancel_event.is_set():
        return None
    stream.input_finished()
    while recognizer.is_ready(stream):
        recognizer.decode_stream(stream)
    return recognizer.get_result(stream).strip()


def read_wav_16k(path: str | Path) -> np.ndarray:
    """Read PCM WAV and return mono float32 at 16 kHz."""
    with wave.open(str(path), "rb") as w:
        channels = w.getnchannels()
        width = w.getsampwidth()
        rate = w.getframerate()
        frames = w.readframes(w.getnframes())
    if width == 2:
        data = np.frombuffer(frames, dtype="<i2").astype(np.float32) / 32768.0
    elif width == 1:
        data = (np.frombuffer(frames, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
    else:
        raise ValueError("仅支持 8/16-bit PCM WAV")
    if channels > 1:
        data = data.reshape(-1, channels).mean(axis=1)
    if rate != SAMPLE_RATE:
        n = max(1, int(round(len(data) * SAMPLE_RATE / rate)))
        data = np.interp(np.linspace(0, len(data) - 1, n), np.arange(len(data)), data).astype(np.float32)
    return np.ascontiguousarray(data, dtype=np.float32)


class StreamingAsr:
    """Owns the loaded recognizer; each session gets an independent worker."""

    def __init__(self, models_root: Path, *, num_threads: int = 2, model_dir: Path | None = None):
        self.models_root = Path(models_root)
        self.num_threads = max(1, num_threads)
        self.model_dir = Path(model_dir).expanduser().resolve() if model_dir is not None else None
        self.paths: AsrPaths | None = None
        self.recognizer = None
        self.load_seconds = 0.0

    @property
    def loaded(self) -> bool:
        return self.recognizer is not None

    def load(self) -> None:
        if self.recognizer is not None:
            return
        started = time.perf_counter()
        self.paths = resolve_asr_paths(self.models_root, self.model_dir)
        try:
            import sherpa_onnx
        except Exception as exc:
            raise AsrUnavailable(f"无法加载 sherpa-onnx：{exc}") from exc
        try:
            self.recognizer = sherpa_onnx.OnlineRecognizer.from_transducer(
                tokens=str(self.paths.tokens),
                encoder=str(self.paths.encoder),
                decoder=str(self.paths.decoder),
                joiner=str(self.paths.joiner),
                num_threads=self.num_threads,
                model_type="zipformer2",
                provider="cpu",
                decoding_method="greedy_search",
                enable_endpoint_detection=False,
            )
        except Exception as exc:
            raise AsrUnavailable(f"流式识别模型加载失败：{exc}") from exc
        self.load_seconds = time.perf_counter() - started

    def warmup(self) -> None:
        if self.recognizer is None:
            self.load()
        # Decode a fraction of a second once so the first session avoids lazy init.
        stream = self.recognizer.create_stream()
        stream.accept_waveform(SAMPLE_RATE, np.zeros(SAMPLE_RATE // 4, dtype=np.float32))
        stream.input_finished()
        while self.recognizer.is_ready(stream):
            self.recognizer.decode_stream(stream)
        _ = self.recognizer.get_result(stream)

    def start_worker(
        self,
        *,
        generation: int,
        audio_queue: "queue.Queue[np.ndarray | object]",
        sentinel: object,
        cancel_event: threading.Event,
        on_event: Callable[[AsrEvent], None],
    ) -> "AsrWorker":
        if self.recognizer is None:
            self.load()
        worker = AsrWorker(
            recognizer=self.recognizer,
            generation=generation,
            audio_queue=audio_queue,
            sentinel=sentinel,
            cancel_event=cancel_event,
            on_event=on_event,
        )
        worker.start()
        return worker

    def transcribe_file(self, path: str | Path, *, feed_blocks: bool = False, on_partial: Callable[[str], None] | None = None) -> str:
        """Synchronous helper used by CLI diagnostics and benchmarks."""
        samples = read_wav_16k(path)
        return self.transcribe_samples(samples, feed_blocks=feed_blocks, on_partial=on_partial)

    def transcribe_samples(self, samples: np.ndarray, *, feed_blocks: bool = False, on_partial: Callable[[str], None] | None = None) -> str:
        if self.recognizer is None:
            self.load()
        stream = self.recognizer.create_stream()
        last = ""
        block = BLOCK_SAMPLES if feed_blocks else 1600
        for i in range(0, len(samples), block):
            stream.accept_waveform(SAMPLE_RATE, samples[i:i + block])
            while self.recognizer.is_ready(stream):
                self.recognizer.decode_stream(stream)
            text = self.recognizer.get_result(stream).strip()
            if text != last:
                last = text
                if on_partial is not None:
                    on_partial(text)
        final_text = _finish_with_drain(self.recognizer, stream, last, on_change=on_partial)
        return final_text or ""


class AsrWorker(threading.Thread):
    """Feed one zh/en stream, emit partials, then flush the final result."""

    def __init__(
        self,
        *,
        recognizer: object,
        generation: int,
        audio_queue: "queue.Queue[np.ndarray | object]",
        sentinel: object,
        cancel_event: threading.Event,
        on_event: Callable[[AsrEvent], None],
    ):
        super().__init__(name="yuliu-asr", daemon=True)
        self.recognizer = recognizer
        self.generation = generation
        self.audio_queue = audio_queue
        self.sentinel = sentinel
        self.cancel_event = cancel_event
        self.on_event = on_event
        self.last_text = ""
        self.processed_samples = 0

    def _emit(self, text: str, final: bool = False) -> None:
        self.on_event(AsrEvent(self.generation, text, final))

    def _decode_ready(self, stream: object) -> str:
        rec = self.recognizer
        while rec.is_ready(stream):  # type: ignore[attr-defined]
            rec.decode_stream(stream)  # type: ignore[attr-defined]
        return rec.get_result(stream).strip()  # type: ignore[attr-defined]

    def run(self) -> None:
        try:
            rec = self.recognizer
            stream = rec.create_stream()  # type: ignore[attr-defined]
            while True:
                if self.cancel_event.is_set():
                    return
                try:
                    chunk = self.audio_queue.get(timeout=0.05)
                except queue.Empty:
                    continue
                if chunk is self.sentinel:
                    break
                samples = np.asarray(chunk, dtype=np.float32)
                if len(samples) == 0:
                    continue
                stream.accept_waveform(SAMPLE_RATE, samples)
                self.processed_samples += len(samples)
                text = self._decode_ready(stream)
                if text != self.last_text:
                    self.last_text = text
                    self._emit(text)
            if self.cancel_event.is_set():
                return
            # Keep decoding after the user stops: the transducer needs trailing
            # silence to emit its pending frames. Emit each change as a partial
            # so text caught up after stop appears progressively.
            def drained(text: str) -> None:
                self.last_text = text
                self._emit(text)

            final_text = _finish_with_drain(
                rec, stream, self.last_text, on_change=drained,
                cancel_event=self.cancel_event)
            if final_text is None or self.cancel_event.is_set():
                return
            self.last_text = final_text
            self._emit(final_text, final=True)
        except Exception:
            # The controller will observe the missing final event and recover
            # via its finalization timer; keep the worker thread quiet.
            return
