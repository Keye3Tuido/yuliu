import queue
import threading
from unittest.mock import Mock

import numpy as np
import pytest

from yuliu import asr, sensevoice
from yuliu.asr import AsrEvent, AsrUnavailable, MultiAsr, SAMPLE_RATE
from yuliu.sensevoice import choose_candidate


@pytest.mark.parametrize("live,second", [
    ("听见他早上", "听日下昼三点我哋喺会议室开会。"),
    ("Asuno kai", "明日の会議"), ("test", "회의 시작"), ("", "五语"),
])
def test_clear_language_signals(live, second):
    assert choose_candidate(live, second) == second


@pytest.mark.parametrize("live,second", [
    ("小王", "小黄"), ("不要取消", "要取消"), ("不要取消", "明日の会議"),
    ("Do NOT cancel", "회의 시작"), ("下午三点", "明日4時です"),
    ("下午3点", "下午4点"), ("1.5", "15"), ("-3", "3"), ("３", "３。"),
    ("hello", ""), ("a" * 150, "a" * 150 + "."),
])
def test_risky_changes_never_reach_judge(live, second):
    judge = Mock(return_value="B")
    assert choose_candidate(live, second, judge) == live
    judge.assert_not_called()


def test_judge_must_agree_in_both_orders():
    orders = []

    def judge(a, b):
        orders.append((a, b))
        return "A" if a.endswith("。") else "B"

    assert choose_candidate("你好", "你好。", judge) == "你好。"
    assert orders == [("你好", "你好。"), ("你好。", "你好")]
    assert choose_candidate("你好", "你好。", lambda a, b: "B") == "你好"
    assert choose_candidate("你好", "你好。", Mock(side_effect=RuntimeError)) == "你好"


def test_sense_only_loads_offline_api(tmp_path, monkeypatch):
    import sherpa_onnx

    directory = tmp_path / "asr/sensevoice"
    directory.mkdir(parents=True)
    for name in ("model.int8.onnx", "tokens.txt"):
        (directory / name).touch()
    create = Mock()
    stream = create.return_value.create_stream.return_value
    stream.result.text = " こんにちは "
    monkeypatch.setattr(sherpa_onnx.OfflineRecognizer, "from_sense_voice", create)
    monkeypatch.setattr(asr, "StreamingAsr", Mock(side_effect=AssertionError))
    engine = MultiAsr(tmp_path, mode="sensevoice", num_threads=3)
    assert not engine.loaded
    engine.warmup()
    assert engine.loaded and not engine.degraded
    audio = np.ones(22 * SAMPLE_RATE, dtype=np.float32)
    monkeypatch.setattr(asr, "read_wav_16k", lambda path: audio)
    assert engine.transcribe_file("example.wav") == "こんにちはこんにちは"
    assert engine.transcribe_samples(np.zeros(SAMPLE_RATE)) == ""
    assert np.all(audio == 1)
    create.assert_called_once_with(model=str(directory / "model.int8.onnx"),
                                   tokens=str(directory / "tokens.txt"), num_threads=3,
                                   language="auto", use_itn=True, provider="cpu")
    assert [len(c.args[1]) for c in stream.accept_waveform.call_args_list] == [4000, 320000, 32000]


@pytest.fixture
def live(monkeypatch):
    rec = Mock()
    rec.is_ready.return_value = False
    rec.get_result.return_value = "你好"
    monkeypatch.setattr(asr.StreamingAsr, "load", lambda self: setattr(self, "recognizer", rec))
    return rec


def test_missing_secondary_degrades_only_dual(tmp_path, live):
    with pytest.raises(AsrUnavailable):
        MultiAsr(tmp_path, mode="sensevoice").load()
    engine = MultiAsr(tmp_path, mode="dual")
    assert engine.transcribe_samples(np.ones(1600)) == "你好"
    assert engine.loaded and engine.degraded


def start(engine):
    events = []
    worker = engine.start_worker(generation=17, audio_queue=queue.Queue(), sentinel=object(),
                                 cancel_event=threading.Event(), on_event=events.append)
    return worker, events


def test_background_segment_emits_before_stop_in_sense_only(tmp_path, monkeypatch):
    started = threading.Event()
    sizes = []

    def decode(audio):
        sizes.append(len(audio))
        started.set()
        return "hello"

    model = Mock(decode=decode)
    monkeypatch.setattr(asr, "SenseVoice", lambda *args: model)
    worker, events = start(MultiAsr(tmp_path, mode="sensevoice"))
    worker.audio_queue.put(np.ones(SAMPLE_RATE * 8))
    worker.audio_queue.put(np.zeros(SAMPLE_RATE // 4))
    assert started.wait(2)
    worker.audio_queue.put(np.ones(1600))
    worker.audio_queue.put(worker.sentinel)
    worker.join(2)
    assert not worker.is_alive()
    assert sizes == [132000, 1600]
    assert events == [AsrEvent(17, "hello", False), AsrEvent(17, "hello hello", True)]


def test_short_secondary_runs_during_drain(tmp_path, monkeypatch, live):
    started = threading.Event()
    draining = threading.Event()

    def decode(audio):
        started.set()
        assert draining.wait(2)
        return "你好。"

    def accept(rate, audio):
        if not np.any(audio):
            assert started.wait(2)
            draining.set()

    live.create_stream.return_value.accept_waveform.side_effect = accept
    monkeypatch.setattr(asr, "SenseVoice", lambda *args: Mock(decode=decode))
    engine = MultiAsr(tmp_path, mode="dual", judge=lambda a, b: "B" if b.endswith("。") else "A")
    worker, events = start(engine)
    worker.audio_queue.put(np.ones(1600))
    worker.audio_queue.put(worker.sentinel)
    worker.join(3)
    assert not worker.is_alive() and not engine.degraded
    assert events == [AsrEvent(17, "你好", False), AsrEvent(17, "你好。", True)]


@pytest.mark.parametrize("cancel", [True, False])
def test_secondary_timeout_or_cancel(tmp_path, live, monkeypatch, cancel):
    started = threading.Event()
    release = threading.Event()

    def decode(audio):
        started.set()
        release.wait(3)
        return "明日の会議"

    monkeypatch.setattr(asr, "SenseVoice", lambda *args: Mock(decode=decode))
    if not cancel:
        monkeypatch.setattr(sensevoice, "FINISH_SECONDS", 0.1)
    engine = MultiAsr(tmp_path, mode="dual")
    worker, events = start(engine)
    try:
        worker.audio_queue.put(np.ones(1600))
        worker.audio_queue.put(worker.sentinel)
        assert started.wait(1)
        if cancel:
            worker.cancel_event.set()
        worker.join(1)
        assert not worker.is_alive()
        assert events[0] == AsrEvent(17, "你好", False)
        if cancel:
            assert len(events) == 1
        else:
            assert events[-1] == AsrEvent(17, "你好", True)
            assert engine.degraded
    finally:
        release.set()


def test_failed_pass_does_not_poison_next_session(tmp_path, live, monkeypatch):
    model = Mock()
    model.decode.side_effect = [RuntimeError(), "明日の会議"]
    monkeypatch.setattr(asr, "SenseVoice", lambda *args: model)
    engine = MultiAsr(tmp_path, mode="dual")
    assert engine.transcribe_samples(np.ones(1600)) == "你好"
    assert engine.degraded
    assert engine.transcribe_samples(np.ones(1600)) == "明日の会議"
    assert not engine.degraded


def test_judge_timeout_keeps_live_and_skips_reverse_call(tmp_path, live, monkeypatch):
    release = threading.Event()
    model = Mock()
    model.decode.return_value = "你好。"
    monkeypatch.setattr(asr, "SenseVoice", lambda *args: model)
    monkeypatch.setattr(sensevoice, "FINISH_SECONDS", 0.2)
    judge = Mock(side_effect=lambda a, b: release.wait(3) or "B")
    engine = MultiAsr(tmp_path, mode="dual", judge=judge)
    worker, events = start(engine)
    try:
        worker.audio_queue.put(np.ones(1600))
        worker.audio_queue.put(worker.sentinel)
        worker.join(1)
        assert not worker.is_alive() and not engine.degraded
        assert events[-1] == AsrEvent(17, "你好", True)
        judge.assert_called_once_with("你好", "你好。")
    finally:
        release.set()
