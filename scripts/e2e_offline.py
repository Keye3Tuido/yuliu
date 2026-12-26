"""Real-model offline e2e harness (does not create a window or use OS input).

Requires WAV, downloaded ASR model and (unless --no-llm) Qwen + llama.cpp.
The target field is an in-memory fake that records the same insert/backspace
operations the controller would send. It therefore verifies recognition,
transcript correction and diff typing logic without taking foreground focus.

Example:
    python scripts/e2e_offline.py sample.wav
    python scripts/e2e_offline.py sample.wav --no-llm
"""
from __future__ import annotations

import argparse
import queue
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from PySide6.QtCore import QCoreApplication

from yuliu.asr import StreamingAsr, read_wav_16k
from yuliu.audio import MicrophoneCapture
from yuliu.config import AppConfig
from yuliu.controller import DictationController
from yuliu.correction import LocalChatCorrector
from yuliu.local_llm import LlamaServerManager
from yuliu.paths import AppPaths
from yuliu.system.base import CaretInfo


class FakeCapture(MicrophoneCapture):
    def __init__(self, _device):
        self.device = _device
        self.audio_queue = queue.Queue()
        self.level = 0.03
        self.started = False
        self.stopped = False
        self.is_open = False

    def start(self):
        self.started = True
        self.is_open = True

    def stop(self):
        self.stopped = True
        self.is_open = False

    def get_level(self):
        return self.level


class FakeInput:
    """Only the session-owned text exists here; no pre-existing user text."""

    def __init__(self):
        self.text = ""
        self.info = CaretInfo(True, 200, 200, 24, "offline-e2e:token", control="FakeEdit", selection=(0, 0))
        self.type_calls = 0
        self.delete_calls = 0

    def permissions_ok(self):
        return True, ""

    def prompt_permissions(self):
        return

    def get_caret(self):
        offset = len(self.text.encode("utf-16-le")) // 2
        return CaretInfo(True, 200, 200, 24, self.info.token, control=self.info.control, selection=(offset, offset))

    def still_same(self, _info):
        return True

    def type_text(self, text):
        self.text += text
        self.type_calls += 1

    def delete_backward(self, count):
        assert 0 <= count <= len(self.text)
        self.text = self.text[:-count] if count else self.text
        self.delete_calls += 1


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("wav", type=Path)
    parser.add_argument("--no-llm", action="store_true")
    parser.add_argument("--models-dir", type=Path, default=None)
    args = parser.parse_args()
    app = QCoreApplication([])
    paths = AppPaths.default()
    if args.models_dir is not None:
        from dataclasses import replace
        paths = replace(paths, models_dir=args.models_dir.expanduser().resolve())
    root = paths.models_dir

    asr = StreamingAsr(root, num_threads=2)
    t = time.perf_counter()
    asr.load()
    asr.warmup()
    print("ASR_LOAD_S", round(time.perf_counter() - t, 2), flush=True)

    manager = None
    corrector = None
    if not args.no_llm:
        manager = LlamaServerManager(root, threads=8)
        url, key = manager.ensure_running(timeout=75)
        corrector = LocalChatCorrector(url, api_key=key)

    capture = FakeCapture(None)
    fake_input = FakeInput()
    cfg = AppConfig(correction_enabled=not args.no_llm)
    controller = DictationController(
        cfg, fake_input, asr, corrector=corrector,
        capture_factory=lambda d: capture, device_checker=lambda d: (True, ""),
    )
    notices = []
    controller.notice.connect(lambda message, kind: (notices.append((kind, message)), print("NOTICE", kind, message, flush=True)))
    controller.state_changed.connect(lambda state: print("STATE", state, flush=True))
    try:
        controller.request_toggle()
        assert controller.state == "listening"
        samples = read_wav_16k(args.wav)
        started = time.perf_counter()
        for i in range(0, len(samples), 1600):
            capture.audio_queue.put(samples[i:i + 1600])
            capture.level = 0.15
            due = (i + 1600) / 16000.0 - (time.perf_counter() - started)
            if due > 0:
                end = time.perf_counter() + due
                while time.perf_counter() < end:
                    app.processEvents()
                    time.sleep(0.005)
            else:
                app.processEvents()
        print("AUDIO_DONE", round(time.perf_counter() - started, 2), "field=", repr(fake_input.text), flush=True)
        time.sleep(0.35)
        app.processEvents()
        controller.request_toggle()
        deadline = time.monotonic() + 12
        while controller.state != "idle" and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(0.01)
        print("FINAL_STATE", controller.state, flush=True)
        print("FINAL_TEXT", fake_input.text, flush=True)
        metrics = {k: v for k, v in controller._metrics.items() if k != "text"}
        print("METRICS", metrics, flush=True)
        return 0 if controller.state == "idle" else 1
    finally:
        controller.shutdown()
        if manager is not None:
            manager.stop()


if __name__ == "__main__":
    raise SystemExit(main())
