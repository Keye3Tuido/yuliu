import queue
import threading

import numpy as np

from yuliu.asr import AsrEvent, AsrWorker, FINAL_DRAIN_SECONDS, SAMPLE_RATE, _finish_with_drain


class _Stream:
    def __init__(self):
        self.silence = 0
        self.audio = 0
        self.finished = False

    def accept_waveform(self, rate, samples):
        if np.any(samples):
            self.audio += len(samples)
        else:
            self.silence += len(samples)

    def input_finished(self):
        self.finished = True


class _Recognizer:
    def create_stream(self):
        return _Stream()

    def is_ready(self, stream):
        return False

    def decode_stream(self, stream):
        pass

    def get_result(self, stream):
        if stream.silence >= int(0.8 * SAMPLE_RATE):
            return " 前面 "
        if stream.silence >= int(0.4 * SAMPLE_RATE):
            return " 前 "
        return ""


def test_finish_with_drain_feeds_enough_silence_and_reports_changes():
    rec = _Recognizer()
    stream = rec.create_stream()
    changes = []
    final = _finish_with_drain(rec, stream, "", on_change=changes.append)
    assert final == "前面"
    assert changes == ["前", "前面"]
    assert stream.silence == int(round(FINAL_DRAIN_SECONDS * SAMPLE_RATE))
    assert stream.finished


def test_asr_worker_emits_trailing_words_before_final_event():
    rec = _Recognizer()
    q = queue.Queue()
    sentinel = object()
    events = []
    worker = AsrWorker(
        recognizer=rec, generation=7, audio_queue=q, sentinel=sentinel,
        cancel_event=threading.Event(), on_event=events.append,
    )
    q.put(np.ones(1600, dtype=np.float32))
    q.put(sentinel)
    worker.start()
    worker.join(timeout=2)
    assert not worker.is_alive()
    assert events[0] == AsrEvent(7, "前", False)
    assert events[-2] == AsrEvent(7, "前面", False)
    assert events[-1] == AsrEvent(7, "前面", True)
