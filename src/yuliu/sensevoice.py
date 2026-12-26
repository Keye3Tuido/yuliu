"""Bounded offline recognition alongside the live transducer."""
from __future__ import annotations

import re
import threading
import time
from collections import deque
from concurrent.futures import Future, ThreadPoolExecutor, wait
from pathlib import Path
from typing import Callable

import numpy as np

from yuliu.models import SENSE_MODEL

RATE = 16000
MAX_SAMPLES = 20 * RATE
FINISH_SECONDS = 15.0
Judge = Callable[[str, str], str]

_MULTI = re.compile("[ぁ-ヿ가-힣佢哋喺唔咗嘅啲嚟冇嘢咩嗰嘞]")
_NEGATION = re.compile(r"[不没無无未别否]|\b(?:no|not|never|don't)\b", re.I)
_PUNCT = re.compile("[，。！？；、,!?;.]")


def choose_candidate(live: str, second: str, judge: Judge | None = None) -> str:
    if not live:
        return second
    if not second or live == second or any(c.isdecimal() for c in live + second):
        return live
    if _MULTI.search(second) and not _MULTI.search(live) and not _NEGATION.search(live):
        return second
    # A text-only judge cannot resolve different names, words or negation.
    if judge is None or len(live) + len(second) > 300:
        return live
    if _PUNCT.sub("", live).strip() != _PUNCT.sub("", second).strip():
        return live
    try:
        if judge(live, second) == "B" and judge(second, live) == "A":
            return second
    except Exception:
        pass
    return live


class SenseVoice:
    def __init__(self, root: Path, num_threads: int):
        import sherpa_onnx

        model, tokens = (root / f.path for f in SENSE_MODEL.files)
        for path in (model, tokens):
            if not path.is_file():
                raise FileNotFoundError(path.name)
        self._rec = sherpa_onnx.OfflineRecognizer.from_sense_voice(
            model=str(model), tokens=str(tokens), num_threads=num_threads,
            language="auto", use_itn=True, provider="cpu",
        )
        self._lock = threading.Lock()

    def decode(self, samples: np.ndarray) -> str:
        # A timed-out native call can outlive its utterance. Never enter it twice.
        if not self._lock.acquire(blocking=False):
            raise RuntimeError("五语识别仍在处理上一段录音")
        try:
            stream = self._rec.create_stream()
            stream.accept_waveform(RATE, samples)
            self._rec.decode_stream(stream)
            return stream.result.text.strip()
        finally:
            self._lock.release()


class SenseSegments:
    """One utterance, with at most three independent audio slices in flight."""

    def __init__(self, model: SenseVoice, cancel: threading.Event):
        self._model = model
        self._cancel = cancel
        self._buffer = np.empty(MAX_SAMPLES, dtype=np.float32)
        self._size = self._quiet = 0
        self._jobs: deque[tuple[Future[str], float]] = deque()
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="yuliu-sensevoice")
        self._text = ""
        self._deadline = float("inf")

    def _result(self, job: Future[str], deadline: float) -> str:
        while not job.done():
            remaining = min(deadline, self._deadline) - time.monotonic()
            if self._cancel.is_set() or remaining <= 0:
                raise TimeoutError("五语识别已取消或超时")
            wait([job], timeout=min(remaining, 0.05))
        return job.result()

    def _collect(self) -> None:
        part = self._result(*self._jobs.popleft()).strip()
        if part:
            if self._text and part[0].isascii():
                self._text += " "
            self._text += part
            if len(self._text) > 8192:
                raise ValueError("五语识别结果过长")

    def preview(self) -> str:
        """Return only completed segments, without waiting for the decoder."""
        while self._jobs and self._jobs[0][0].done():
            self._collect()
        return self._text

    def append(self, samples: np.ndarray) -> None:
        # Detect 250 ms of quiet after 8 s; never feed more than 20 s.
        while len(samples) and not self._cancel.is_set():
            block = samples[:min(RATE // 50, MAX_SAMPLES - self._size)]
            self._buffer[self._size:self._size + len(block)] = block
            self._size += len(block)
            voiced = np.flatnonzero(np.abs(block) >= 320 / 32768)
            self._quiet = len(block) - 1 - int(voiced[-1]) if voiced.size else self._quiet + len(block)
            if self._size == MAX_SAMPLES or (self._size >= 8 * RATE and self._quiet >= RATE // 4):
                self._submit()
            samples = samples[len(block):]

    def _submit(self) -> None:
        if self._size >= RATE // 10 and self._quiet < self._size:
            if len(self._jobs) >= 3:
                self._collect()
            audio = self._buffer[:self._size].copy()
            job = self._pool.submit(self._model.decode, audio)
            job.add_done_callback(lambda _: audio.fill(0))
            # Bound backpressure even before the stop sentinel arrives.
            self._jobs.append((job, time.monotonic() + FINISH_SECONDS))
        self._size = self._quiet = 0

    def flush(self) -> None:
        self._deadline = time.monotonic() + FINISH_SECONDS
        self._submit()

    def finish(self, live: str, judge: Judge | None) -> str:
        while self._jobs:
            self._collect()
        if judge is None:
            return choose_candidate(live, self._text)

        def compare(a: str, b: str) -> str:
            if self._cancel.is_set() or time.monotonic() >= self._deadline:
                return ""
            return self._result(self._pool.submit(judge, a, b), self._deadline)

        return choose_candidate(live, self._text, compare)

    def close(self) -> None:
        self._buffer.fill(0)
        self._pool.shutdown(wait=False, cancel_futures=True)
