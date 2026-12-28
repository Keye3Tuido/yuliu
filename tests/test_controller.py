import os
import queue
import sys
import threading
import time
from dataclasses import replace
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QCoreApplication

from yuliu.asr import AsrEvent
from yuliu.config import AppConfig
from yuliu.controller import DictationController, FINALIZING, IDLE, LISTENING
from yuliu.system.base import CaretInfo
from yuliu.system.macos import MacInput
from yuliu.transcript import CorrectionOutcome

app = QCoreApplication.instance() or QCoreApplication([])


class Clock:
    def __init__(self): self.now = 100.0
    def __call__(self): return self.now
    def advance(self, seconds): self.now += seconds


class FakeInput:
    def __init__(self):
        self.text = ""
        self.info = CaretInfo(True, 100, 200, 24, "123:456:rid", selection=(0, 0), control="EditControl:Fake")
        self.same = True
        self.fail_typing = False
        self.type_calls = 0

    def permissions_ok(self): return True, ""
    def prompt_permissions(self): pass
    def get_caret(self): return self.info
    def still_same(self, info): return self.same and info.token == self.info.token
    def type_text(self, text):
        if self.fail_typing: raise RuntimeError("no")
        self.text += text; self.type_calls += 1
        self._move()

    def _move(self):
        offset = len(self.text.encode("utf-16-le")) // 2
        if self.info.selection is None:
            return
        self.info = replace(self.info, selection=(offset, offset))

    def delete_backward(self, count):
        assert count <= len(self.text)
        self.text = self.text[:-count]
        self._move()


class FakeCapture:
    def __init__(self, device):
        self.device = device
        self.audio_queue = queue.Queue()
        self.level = 0.2
        self.started = False
        self.stopped = False
        self.is_open = False
        self.healthy_stream = True

    def start(self): self.started = True; self.is_open = True
    def stop(self): self.stopped = True; self.is_open = False
    def get_level(self): return self.level
    def healthy(self): return self.healthy_stream


class DummyWorker:
    def __init__(self): self.alive = True


class FakeAsr:
    loaded = True
    def __init__(self): self.on_event = None
    def start_worker(self, **kwargs):
        self.on_event = kwargs["on_event"]
        self.generation = kwargs["generation"]
        return DummyWorker()
    def emit(self, text, final=False):
        assert self.on_event is not None
        self.on_event(AsrEvent(self.generation, text, final))


class FakeCorrector:
    def __init__(self):
        self.calls = []
        self.mutate = lambda req: (req.fragment.replace("在座", "在做"), True, "ok", True, "")
        self.delay = 0.0

    def correct(self, req, timeout_ms):
        self.calls.append(req)
        if self.delay: time.sleep(self.delay)
        candidate, accepted, reason, used, error = self.mutate(req)
        return CorrectionOutcome(req.id, req.generation, candidate if accepted else "",
                                 accepted, reason, 8.5, used, error)


class BlockingCorrector(FakeCorrector):
    def __init__(self):
        super().__init__()
        self.release = threading.Event()

    def correct(self, req, timeout_ms):
        assert self.release.wait(2.0)
        return super().correct(req, timeout_ms)


@pytest.fixture
def env(monkeypatch):
    clock = Clock()
    fake_time = SimpleNamespace(monotonic=clock, time=time.time)
    monkeypatch.setattr("yuliu.controller.time", fake_time)
    monkeypatch.setattr("yuliu.hotkeys.time", fake_time)
    inp = FakeInput()
    capture = FakeCapture(None)

    def factory(device): return capture
    cfg = AppConfig(asr_mode="default", min_correction_chars=2, stable_hold_ms=100,
                    correction_timeout_ms=500, final_correction_timeout_ms=700)
    asr = FakeAsr()
    notices=[]; states=[]; previews=[]; rejected=[]
    controller = DictationController(cfg, inp, asr, corrector=None,
                                     capture_factory=factory,
                                     device_checker=lambda d: (True, ""))
    controller.notice.connect(lambda m,k: notices.append((m,k)))
    controller.state_changed.connect(states.append)
    controller.preview_changed.connect(previews.append)
    controller.rejected.connect(lambda *a: rejected.append(a))
    yield controller, inp, capture, asr, clock, notices, states, previews, rejected
    controller.shutdown()


def wait_until(predicate, timeout=2.0):
    deadline = time.perf_counter() + timeout
    while time.perf_counter() < deadline:
        if predicate(): return True
        time.sleep(0.01)
    return False


def start(controller):
    assert controller._try_start("toggle")
    assert controller.state == LISTENING


@pytest.fixture
def mac_focus(env, monkeypatch):
    """AX returns a fresh bridge object per read, even for one text field."""
    _, fake, *_ = env
    adapter = MacInput()
    field = SimpleNamespace(adapter=adapter, identity=1, subrole=None, enabled=True, writable=True, x=40)
    wrappers = []

    def focused(_api):
        # Retain the proxies to make Python address reuse impossible.
        proxy = SimpleNamespace(identity=field.identity)
        wrappers.append(proxy)
        return proxy if field.identity is not None else None

    adapter._as = SimpleNamespace(
        CFEqual=lambda a, b: a.identity == b.identity,
        AXUIElementIsAttributeSettable=lambda *_: (0, field.writable),
    )
    monkeypatch.setattr(adapter, "permissions_ok", lambda: (True, ""))
    monkeypatch.setattr(adapter, "_focused_element", focused)
    monkeypatch.setattr(adapter, "_attr", lambda api, obj, key: {
        "AXRole": "AXTextField", "AXSubrole": field.subrole, "AXEnabled": field.enabled,
    }.get(key))
    monkeypatch.setattr(adapter, "_caret_box", lambda *_: (field.x, 50, 20))
    monkeypatch.setattr(adapter, "_selection", lambda *_: fake.info.selection)
    monkeypatch.setattr(fake, "get_caret", adapter.get_caret)
    monkeypatch.setattr(fake, "still_same", adapter.still_same)
    return field


@pytest.mark.parametrize("activation", ["hold", "toggle"])
def test_mac_same_field_survives_first_tick_refresh_and_write(env, mac_focus, activation):
    controller, inp, *_ = env
    assert controller._try_start(activation)
    for i in range(12):
        mac_focus.x += 1  # advancing the caret must not change the target
        controller._on_tick()
        assert controller.state == LISTENING
    controller._on_asr_update(controller._generation, "测试", False)
    assert inp.text == "测试"
    assert controller._refresh_target()


def test_mac_secure_focus_pauses_without_ending_dictation(env, mac_focus):
    controller, inp, *_ = env
    start(controller)
    mac_focus.subrole = "AXSecureTextField"
    controller._on_asr_update(controller._generation, "不能写入", False)
    assert controller.state == LISTENING
    assert inp.text == ""


def test_mac_unreadable_ax_focus_still_streams_to_frontmost(env, mac_focus):
    controller, inp, _, _, clock, *_ = env
    start(controller)
    mac_focus.identity = None
    controller._on_asr_update(controller._generation, "仍要写入", False)
    assert controller.state == LISTENING
    clock.advance(0.5)
    controller._on_tick()
    assert inp.text == "仍要写入"


@pytest.mark.parametrize("attribute, value", [("enabled", False), ("writable", False)])
def test_mac_focus_metadata_does_not_veto_terminal_output(env, mac_focus, attribute, value):
    controller, inp, *_ = env
    start(controller)
    setattr(mac_focus, attribute, value)
    controller._on_asr_update(controller._generation, "可以写入", False)
    assert controller.state == LISTENING
    controller.request_toggle()
    controller._on_asr_update(controller._generation, "可以写入。", True)
    assert controller.state == IDLE
    assert inp.text == "可以写入。"


@pytest.mark.skipif(sys.platform != "darwin", reason="requires native AX objects")
def test_mac_native_wrapper_identity(env, mac_focus, monkeypatch):
    import ApplicationServices as ax

    # Create references to this test process only. No desktop or input access.
    controller = env[0]
    adapter = mac_focus.adapter
    wrappers = [ax.AXUIElementCreateApplication(os.getpid()) for _ in range(20)]
    elements = iter([*wrappers, ax.AXUIElementCreateSystemWide()])
    monkeypatch.setattr(adapter, "_focused_element", lambda _: next(elements))
    monkeypatch.setattr(adapter._as, "CFEqual", ax.CFEqual)
    start(controller)
    for _ in wrappers[1:]:
        assert controller._refresh_target()
    assert controller._refresh_target()
    assert controller.state == LISTENING


@pytest.mark.parametrize("selection", [(0, 0), (1, 3), None])
def test_same_field_position_loss_blocks_revision(env, selection):
    c, inp, _, _, _, _, _, previews, _ = env
    start(c)
    c._on_asr_update(c._generation, "测试😀", False)
    assert inp.info.selection == (4, 4)
    inp.info = replace(inp.info, selection=selection)
    c._on_asr_update(c._generation, "新结果", False)
    assert c.state == LISTENING and inp.text == "测试😀"
    assert previews[-1] == "新结果"


def test_caret_moves_during_backspaces(env, monkeypatch):
    c, inp, *_ = env
    start(c)
    c._on_asr_update(c._generation, "原始结果", False)
    delete = inp.delete_backward
    def moved(n):
        delete(n)
        inp.info = replace(inp.info, selection=(1, 1))
    monkeypatch.setattr(inp, "delete_backward", moved)
    c._on_asr_update(c._generation, "新结果", False)
    assert inp.text == "原始结" and c.state == LISTENING


@pytest.mark.parametrize("selection,collapsed,expected", [((1, 2), False, "终稿"), (None, False, ""), (None, True, "终稿")])
def test_uncertain_caret_never_backspaces(env, selection, collapsed, expected):
    c, inp, _, _, _, _, _, previews, _ = env
    inp.info = replace(inp.info, selection=selection, collapsed=collapsed)
    start(c)
    c._on_asr_update(c._generation, "预览", False)
    assert not inp.text
    c.request_toggle()
    c._on_asr_update(c._generation, "终稿", True)
    assert c.state == IDLE and inp.text == expected and previews[-1] == "终稿"


@pytest.mark.parametrize("final_only", [False, True])
def test_live_selection_streams_as_append_only_focus_input(env, final_only):
    c, inp, _, _, clock, *_ = env
    inp.text = "前win"
    inp.info = replace(inp.info, selection=(1, 4), text_length=4)
    type_text = inp.type_text

    def type_over_selection(text):
        selection = inp.info.selection
        if selection is not None and selection[0] != selection[1]:
            inp.text = inp.text[:selection[0]]
        type_text(text)

    inp.type_text = type_over_selection
    start(c)
    assert c._target.append_only and not c._writes_blocked
    if not final_only:
        c._on_asr_update(c._generation, "初稿", False)
        clock.advance(0.5)
        c._on_tick()
        assert inp.text == "前初稿"
    c.request_toggle()
    c._on_asr_update(c._generation, "初稿终稿", True)
    assert inp.text == "前初稿终稿"
    assert inp.type_calls == (1 if final_only else 2)


def test_manual_selection_midway_does_not_backspace(env, monkeypatch):
    c, inp, _, _, clock, *_ = env
    start(c)
    c._on_asr_update(c._generation, "第一段", False)
    clock.advance(0.5)
    c._on_tick()
    assert inp.text == "第一段"
    inp.delete_backward = lambda count: (_ for _ in ()).throw(AssertionError("must not delete"))
    inp.info = replace(inp.info, selection=(0, 3))
    c._on_asr_update(c._generation, "第一段接着", False)
    clock.advance(0.5)
    c._on_tick()
    assert c.state == LISTENING
    assert "接着" in inp.text

def test_late_final_cannot_replace_after_same_field_jump(env):
    c, inp, _, _, _, _, _, previews, _ = env
    start(c)
    c._on_asr_update(c._generation, "草稿", False)
    c.request_toggle()
    inp.info = replace(inp.info, selection=(0, 0))
    c._on_asr_update(c._generation, "终稿", True)
    assert c.state == IDLE and inp.text == "草稿" and previews[-1] == "终稿"


def test_lost_probe_never_reanchors_during_refresh(env, monkeypatch):
    c, inp, *_ = env
    start(c)
    c._on_asr_update(c._generation, "已经输入", False)
    def unavailable():
        raise RuntimeError("lost selection")
    monkeypatch.setattr(inp, "get_caret", unavailable)
    assert c._refresh_target()
    assert c.state == LISTENING and inp.text == "已经输入" and c._writes_blocked


def test_editor_dropped_injected_text(env, monkeypatch):
    c, inp, *_ = env
    start(c)
    monkeypatch.setattr(inp, "type_text", lambda text: None)
    c._on_asr_update(c._generation, "文字", False)
    assert c.state == LISTENING and inp.text == ""


def test_mac_identity_error_stops_without_writing(env, mac_focus, monkeypatch):
    controller, inp, *_ = env
    start(controller)

    def unavailable(*_args):
        raise RuntimeError("AX comparison unavailable")

    monkeypatch.setattr(mac_focus.adapter._as, "CFEqual", unavailable)
    controller._on_asr_update(controller._generation, "不写入", False)
    assert controller.state == LISTENING and not inp.text


def test_start_types_partials_and_stop_finalizes(env):
    controller, inp, capture, asr, clock, *_ = env
    start(controller)
    assert capture.started
    assert "listening" in env[6]
    controller._on_asr_update(controller._generation, "我们明", False)
    assert inp.text == "我们明"
    controller._on_asr_update(controller._generation, "我们明天去公园", False)
    assert inp.text == "我们明天去公园"
    gen = controller._generation
    controller.request_toggle()
    assert controller.state == FINALIZING and capture.stopped
    assert capture.audio_queue.get_nowait() is controller._sentinel
    clock.advance(0.2)
    controller._on_asr_update(gen, "我们明天去公园。", True)
    assert controller.state == IDLE
    assert inp.text == "我们明天去公园。"
    assert env[7][-1] == "我们明天去公园。"
    controller._on_asr_update(gen, "迟到的结果", False)
    assert inp.text == "我们明天去公园。"


@pytest.mark.parametrize("final", [False, True])
def test_mac_delayed_ax_ack_does_not_split_english_or_replay(env, monkeypatch, final):
    c, inp, _, _, _, notices, _, previews, _ = env
    inp.name = "macos"
    monkeypatch.setattr("yuliu.controller.time.sleep", lambda _: None, raising=False)
    start(c)
    c._on_asr_update(c._generation, "I want someone", False)
    original = inp.type_text
    stale = []
    def delayed(text):
        stale.append(inp.info)
        original(text)
    monkeypatch.setattr(inp, "type_text", delayed)
    monkeypatch.setattr(inp, "get_caret", lambda: stale.pop() if stale else inp.info)
    if final:
        c.request_toggle()
    c._on_asr_update(c._generation, "I want someone that", final)
    if not final:
        c._on_asr_update(c._generation, "I want someone that works", False)
    assert not c._writes_blocked and not c._new_span
    assert inp.text == previews[-1] == ("I want someone that" if final else "I want someone that works")
    assert inp.type_calls == (2 if final else 3)


@pytest.mark.parametrize("late", [True, False])
def test_mac_missing_update_does_not_consume_english_words(env, monkeypatch, late):
    c, inp, _, _, clock, _, _, previews, _ = env
    inp.name = "macos"
    monkeypatch.setattr("yuliu.controller.time.sleep", lambda _: None, raising=False)
    monkeypatch.setattr(inp, "get_caret", lambda: replace(inp.info, text_length=len(inp.text)))
    start(c)
    write = inp.type_text
    c._on_asr_update(c._generation, "making", False)
    monkeypatch.setattr(inp, "type_text", lambda text: None)
    c._on_asr_update(c._generation, "making you", False)
    if late:
        write(" you")
    monkeypatch.setattr(inp, "type_text", write)
    clock.advance(0.15)
    c._on_asr_update(c._generation, "making you just", False)
    assert inp.text == previews[-1] == "making you just"
    c.request_toggle()
    c._on_asr_update(c._generation, "making you just.", True)
    assert inp.text == previews[-1] == "making you just."


def test_mac_no_replay_after_failed_insert_and_manual_edit(env, monkeypatch):
    c, inp, *_ = env
    inp.name = "macos"
    monkeypatch.setattr("yuliu.controller.time.sleep", lambda _: None, raising=False)
    monkeypatch.setattr(inp, "get_caret", lambda: replace(inp.info, text_length=len(inp.text)))
    start(c)
    write = inp.type_text
    c._on_asr_update(c._generation, "making", False)
    monkeypatch.setattr(inp, "type_text", lambda text: None)
    c._on_asr_update(c._generation, "making you", False)
    c._on_user_activity()
    write(" manual ")
    monkeypatch.setattr(inp, "type_text", write)
    c._on_asr_update(c._generation, "making you just", False)
    assert inp.text == "making manual just"


def test_tick_during_insert_does_not_split_same_field(env, monkeypatch):
    c, inp, *_ = env
    start(c)
    write = inp.type_text
    def nested(text):
        write(text)
        c._tick_count = 3
        c._on_tick()
    monkeypatch.setattr(inp, "type_text", nested)
    c._on_asr_update(c._generation, "making", False)
    assert not c._raw_prefix
    c._on_user_activity()
    c._on_asr_update(c._generation, "making you just", False)
    assert inp.text == "making you just"


@pytest.mark.parametrize("selection_lost", [False, True])
def test_windows_same_field_after_temporary_selection_block_keeps_english_space(env, selection_lost):
    c, inp, _, _, _, _, _, previews, _ = env
    inp.name = "windows"
    start(c)
    c._on_asr_update(c._generation, "hello world", False)
    assert inp.text == "hello world"
    original = inp.info
    blocked = replace(original, selection_blocked=True)
    if selection_lost:
        blocked = replace(blocked, selection=None, collapsed=False)
    inp.info = blocked
    for _ in range(4):
        c._on_tick()
    assert c._writes_blocked
    inp.info = original
    c._on_tick()
    assert not c._writes_blocked
    c._on_asr_update(c._generation, "hello world again", False)
    assert previews[-1] == "hello world again"
    assert inp.text == "hello world again"


@pytest.mark.parametrize("final", [False, True])
def test_windows_stale_caret_read_after_write_is_retried(env, monkeypatch, final):
    c, inp, _, _, _, _, _, previews, _ = env
    inp.name = "windows"
    start(c)
    c._on_asr_update(c._generation, "hello world", False)
    original_type = inp.type_text
    original_get = inp.get_caret
    state = {"arm": False, "stale": None}

    def type_text(text):
        before = inp.info
        original_type(text)
        if state["arm"]:
            state["stale"] = before
            state["arm"] = False

    def get_caret():
        if state["stale"] is not None:
            old = state["stale"]
            state["stale"] = None
            return old
        return original_get()

    monkeypatch.setattr(inp, "type_text", type_text)
    monkeypatch.setattr(inp, "get_caret", get_caret)
    monkeypatch.setattr("yuliu.controller.time.sleep", lambda _: None, raising=False)
    text = "hello world again"
    if final:
        c.request_toggle()
    state["arm"] = True
    c._on_asr_update(c._generation, text, final)
    assert inp.text == previews[-1] == text
    assert not c._metrics.get("final_writes_blocked")
    if final:
        assert c.state == IDLE


def test_windows_stale_caret_before_final_write_is_retried(env, monkeypatch):
    c, inp, _, _, _, _, _, previews, _ = env
    inp.name = "windows"
    start(c)
    c._on_asr_update(c._generation, "hello world", False)
    original_get = inp.get_caret
    stale = inp.info
    armed = [True]

    def get_caret():
        if armed[0]:
            armed[0] = False
            return stale
        return original_get()

    monkeypatch.setattr(inp, "get_caret", get_caret)
    monkeypatch.setattr("yuliu.controller.time.sleep", lambda _: None, raising=False)
    c.request_toggle()
    c._on_asr_update(c._generation, "hello world again", True)
    assert previews[-1] == "hello world again"
    assert inp.text == "hello world again"
    assert not c._metrics.get("final_writes_blocked")


def test_english_preview_keeps_spaces_across_editor_changes(env):
    c, inp, _, _, _, _, _, previews, _ = env
    start(c)
    text = "I want someone"
    c._on_asr_update(c._generation, text, False)
    for token, part in enumerate([" that works.", " Thinking of", " you"]):
        inp.text = ""
        inp.info = replace(inp.info, token=str(token), selection=(0, 0))
        text += part
        c._on_asr_update(c._generation, text, False)
        assert inp.text == part.strip()
        assert previews[-1] == text


def test_windows_moving_caret_keeps_capture_and_limits_revisions(env):
    c, inp, capture, _, _, _, _, previews, _ = env
    inp.name = "windows"
    start(c)
    c._on_asr_update(c._generation, "旧句", False)
    inp.text = "人工文字"
    inp._move()
    c._on_user_activity()
    c._on_tick()
    assert c.state == LISTENING and not capture.stopped
    c._on_asr_update(c._generation, "旧句新字", False)
    c._on_asr_update(c._generation, "旧句新词", False)
    assert inp.text == "人工文字新词" and previews[-1] == "旧句新词"
    c.request_toggle()
    c._on_asr_update(c._generation, "旧句新词。", True)
    assert c.state == IDLE and capture.stopped and inp.text == "人工文字新词。"


def test_windows_change_editors_never_replays_old_text(env):
    c, inp, capture, _, clock, *_ = env
    inp.name = "windows"
    start(c)
    c._on_asr_update(c._generation, "旧框", False)
    inp.text = ""
    inp.info = replace(inp.info, token="other", selection=(0, 0))
    c._on_tick()
    c._on_asr_update(c._generation, "旧框新框", False)
    assert inp.text == "新框" and not capture.stopped
    type_text = inp.type_text

    def type_over_selection(text):
        selection = inp.info.selection
        if selection is not None and selection[0] != selection[1]:
            inp.text = inp.text[:selection[0]]
        type_text(text)

    inp.type_text = type_over_selection
    inp.info = replace(inp.info, selection=(0, 2))
    c._on_asr_update(c._generation, "旧框新框暂停", False)
    clock.advance(0.5)
    c._on_tick()
    assert inp.text == "暂停" and c.state == LISTENING
    c._on_asr_update(c._generation, "旧框新框暂停恢复", False)
    clock.advance(0.5)
    c._on_tick()
    assert inp.text == "暂停恢复" and c.state == LISTENING


def test_windows_caret_jump_without_click_is_not_stop(env):
    c, inp, capture, *_ = env
    inp.name = "windows"
    start(c)
    c._on_asr_update(c._generation, "原来", False)
    inp.info = replace(inp.info, selection=(0, 0))
    inp.text = ""
    c._on_asr_update(c._generation, "原来继续", False)
    assert inp.text == "继续" and not capture.stopped
    inp.info = replace(inp.info, secure=True)
    c._on_asr_update(c._generation, "原来继续敏感", False)
    assert c.state == LISTENING and not capture.stopped and inp.text == "继续"


def test_windows_focus_settles_and_missing_position_does_not_abort(env, monkeypatch):
    c, inp, capture, *_ = env
    inp.name = "windows"
    monkeypatch.setattr("yuliu.controller.time.sleep", lambda _: None, raising=False)
    reads = iter([CaretInfo(False), inp.info])
    monkeypatch.setattr(inp, "get_caret", lambda: next(reads, inp.info))
    start(c)
    inp.info = replace(inp.info, selection=None, selection_blocked=True)
    c._on_asr_update(c._generation, "暂缓", False)
    assert not inp.text and not capture.stopped
    inp.info = CaretInfo(False, reason="只读")
    c._on_tick()
    assert c.state == LISTENING and not capture.stopped and not inp.text


def test_not_editable_does_not_open_microphone(env):
    controller, inp, capture, asr, clock, notices, states, previews, rejected = env
    inp.info = CaretInfo(False, reason="当前焦点不是编辑框")
    assert not controller._try_start("toggle")
    assert controller.state == IDLE and not capture.started
    assert rejected and "不是编辑框" in rejected[-1][3]
    assert any("未开始" in m for m,k in notices)


def test_no_microphone_does_not_start(env):
    controller, inp, capture, *_ = env
    controller._device_checker = lambda d: (False, "未检测到可用麦克风")
    assert not controller._try_start("toggle")
    assert controller.state == IDLE and not capture.started


def test_unavailable_selected_microphone_refreshes_then_uses_default(env):
    controller, inp, capture, asr, clock, notices, *_ = env
    controller.config = replace(controller.config, microphone=7)
    refreshed, switched, chosen = [], [], []
    controller._device_refresher = lambda: refreshed.append(True)
    controller._default_device_switcher = lambda: switched.append(True)
    controller._device_checker = lambda device: (device is None, "" if device is None else "所选麦克风不存在")
    controller._capture_factory = lambda device: chosen.append(device) or capture
    assert controller._try_start("toggle")
    assert controller.state == LISTENING
    assert refreshed == [True] and switched == [True] and chosen == [None]
    assert controller.config.microphone is None
    assert any("切换到系统默认输入设备" in message for message, _ in notices)


def test_refresh_recovers_selected_microphone_without_switching(env):
    controller, inp, capture, asr, clock, notices, *_ = env
    controller.config = replace(controller.config, microphone=7)
    available = {"value": False}
    refreshed, switched, chosen = [], [], []
    def refresh():
        refreshed.append(True)
        available["value"] = True
    controller._device_refresher = refresh
    controller._default_device_switcher = lambda: switched.append(True)
    controller._device_checker = lambda device: (device == 7 and available["value"], "")
    controller._capture_factory = lambda device: chosen.append(device) or capture
    assert controller._try_start("toggle")
    assert refreshed == [True] and switched == [] and chosen == [7]
    assert controller.config.microphone == 7
    assert any("已自动刷新输入设备列表" in message for message, _ in notices)


def test_capture_open_failure_refreshes_and_falls_back_to_default(env):
    controller, inp, capture, asr, clock, notices, *_ = env
    controller.config = replace(controller.config, microphone=7)
    refreshed, switched, chosen = {"done": False}, [], []
    controller._device_refresher = lambda: refreshed.__setitem__("done", True)
    controller._default_device_switcher = lambda: switched.append(True)
    def checker(device):
        if not refreshed["done"]:
            return True, ""
        return device is None, "" if device is None else "不可用"
    controller._device_checker = checker
    class Broken(FakeCapture):
        def start(self):
            raise RuntimeError("无法打开麦克风")
    broken = Broken(7)
    good = FakeCapture(None)
    def factory(device):
        chosen.append(device)
        return broken if device == 7 else good
    controller._capture_factory = factory
    assert controller._try_start("toggle")
    assert controller.state == LISTENING
    assert chosen == [7, None] and switched == [True]
    assert controller.config.microphone is None and good.started
    assert any("切换到系统默认输入设备" in message for message, _ in notices)


def test_microphone_loss_during_dictation_stops_and_refreshes(env):
    controller, inp, capture, asr, clock, notices, *_ = env
    start(controller)
    controller._capture.healthy = lambda: False
    refreshed = []
    controller._device_refresher = lambda: refreshed.append(True)
    controller._device_checker = lambda device: (True, "")
    controller._on_tick()
    assert controller.state == FINALIZING
    assert refreshed == [True]
    assert any("麦克风连接异常" in message for message, _ in notices)


def test_focus_loss_freezes_text_without_waiting_for_ai(env):
    controller, inp, capture, asr, clock, notices, *_ = env
    start(controller)
    controller._on_asr_update(controller._generation, "我们明天在座项目汇报", False)
    inp.info = CaretInfo(False, reason="只读")
    inp.same = False
    clock.advance(0.05)
    controller._on_tick()
    assert controller.state == LISTENING
    assert inp.text == "我们明天在座项目汇报"  # no final rewrite, existing text remains
    assert notices[-1][1] == "info"
    assert "继续聆听" in notices[-1][0]


def test_user_activity_keeps_audio_but_cannot_edit_previous_span(env):
    controller, inp, capture, asr, clock, notices, states, previews, rejected = env
    start(controller)
    controller._on_asr_update(controller._generation, "已经写入", False)
    controller._on_user_activity()
    assert controller.state == LISTENING and not capture.stopped
    controller._on_asr_update(controller._generation, "已经写入后续", False)
    assert inp.text == "已经写入后续"


def test_correction_replaces_stable_prefix_after_debounce(env):
    controller, inp, capture, asr, clock, notices, states, previews, rejected = env
    corrector = FakeCorrector()
    controller.set_corrector(corrector, ready=True)
    start(controller)
    gen = controller._generation
    controller._on_asr_update(gen, "我们在座项目汇报", False)
    assert inp.text == "我们在座项目汇报"
    clock.advance(0.2)
    controller._on_tick()  # stable prefix is promoted; one correction is submitted
    assert wait_until(lambda: controller._pending_future is not None and controller._pending_future.done())
    clock.advance(0.05)
    controller._on_tick()  # consume the outcome and perform the minimal diff
    assert inp.text == "我在做项目汇报" or inp.text == "我们在做项目汇报"
    # The fake replaces 在座→在做; exact output follows the transcript state.
    assert "在做" in inp.text
    assert corrector.calls
    req = corrector.calls[0]
    assert req.fragment == "我们在座项目汇报"


def test_rejected_correction_keeps_raw_text(env):
    controller, inp, capture, asr, clock, notices, states, previews, rejected = env
    corrector = FakeCorrector()
    corrector.mutate = lambda req: ("完全不同的内容", False, "edit_budget", True, "")
    controller.set_corrector(corrector, ready=True)
    start(controller)
    controller._on_asr_update(controller._generation, "我们在座项目汇报", False)
    clock.advance(0.2); controller._on_tick()
    assert wait_until(lambda: controller._pending_future is not None and controller._pending_future.done())
    clock.advance(0.05); controller._on_tick()
    assert inp.text == "我们在座项目汇报"


def test_two_llm_failures_disable_ai_for_session(env):
    controller, inp, capture, asr, clock, notices, states, previews, rejected = env
    corrector = FakeCorrector()
    corrector.mutate = lambda req: ("", False, "llm_unavailable", False, "timeout")
    controller.set_corrector(corrector, ready=True)
    start(controller)
    controller._on_asr_update(controller._generation, "我们在座项目汇报", False)
    clock.advance(0.2); controller._on_tick()
    assert wait_until(lambda: controller._pending_future is not None and controller._pending_future.done())
    clock.advance(0.05); controller._on_tick()
    # No more requests because the second failure would be triggered by text growth.
    controller._on_asr_update(controller._generation, "我们在座项目汇报一下", False)
    clock.advance(0.2); controller._on_tick()
    assert wait_until(lambda: controller._pending_future is not None and controller._pending_future.done())
    clock.advance(0.05); controller._on_tick()
    assert len(corrector.calls) <= 2
    assert not controller._llm_active()


def test_hold_release_does_not_stop_toggle_session(env):
    controller, inp, capture, asr, clock, *_ = env
    start(controller)
    controller._activation = "toggle"
    controller.request_hold_stop()
    assert controller.state == LISTENING


def test_hold_starts_and_releases(env):
    controller, inp, capture, asr, clock, *_ = env
    assert controller._try_start("hold")
    controller.request_hold_stop()
    assert controller.state == FINALIZING
    gen = controller._generation
    controller._on_asr_update(gen, "", True)
    assert controller.state == IDLE


def test_repeated_toggle_during_finalizing_does_not_discard_pending_text(env):
    controller, inp, capture, asr, clock, notices, *_ = env
    start(controller)
    gen = controller._generation
    controller._on_asr_update(gen, "我们明天去", False)
    controller.request_toggle()
    assert controller.state == FINALIZING
    controller.request_toggle()  # an impatient second tap must not force-finish
    assert controller.state == FINALIZING
    assert any("正在完成" in message for message, _kind in notices)
    controller._on_asr_update(gen, "我们明天去公园。", True)
    assert controller.state == IDLE
    assert inp.text == "我们明天去公园。"


def test_final_asr_grace_covers_the_post_stop_drain(env):
    controller, inp, capture, asr, clock, notices, *_ = env
    start(controller)
    controller.request_toggle()
    clock.advance(3.9)
    controller._on_tick()
    assert controller.state == FINALIZING
    clock.advance(0.2)
    controller._on_tick()
    assert controller.state == IDLE


def _exercise_editor(env, backend, check):
    c, _, _, _, clock, *_ = env
    c.input = backend
    c.set_corrector(FakeCorrector())
    info = backend.get_caret()
    assert info.editable and not info.selection_blocked, info
    start(c)
    c._on_asr_update(c._generation, "我们在座位", False)
    check("原文我们在座位")
    c._on_asr_update(c._generation, "我们在座。", False)
    check("原文我们在座。")
    clock.advance(0.4)
    c._on_tick()
    assert wait_until(lambda: c._pending_future is not None and c._pending_future.done())
    c._on_tick()
    check("原文我们在做。")
    assert c.state == LISTENING
    c.request_toggle()
    c._on_asr_update(c._generation, "我们在座。", True)
    check("原文我们在做。")
    assert c.state == IDLE


@pytest.mark.skipif(sys.platform != "win32", reason="requires Windows desktop")
def test_windows_wpf_uia_rewrites_own_textbox(env):
    hosted = os.getenv("GITHUB_ACTIONS") == "true" and os.getenv("RUNNER_ENVIRONMENT") == "github-hosted"
    if not hosted and os.getenv("YULIU_TEST_ISOLATED_DESKTOP") != "1":
        pytest.skip("requires isolated foreground desktop")
    import subprocess
    import uiautomation as auto
    from yuliu.system import windows

    # WPF exposes TextPattern rather than Win32 Edit offsets. Run a separate
    # process to exercise the system provider and its real message loop.
    script = """
Add-Type -AssemblyName PresentationFramework
$w = New-Object System.Windows.Window
$w.Title = "Yuliu isolated UIA test"
$w.Width = 480; $w.Height = 120
$box = New-Object System.Windows.Controls.TextBox
$box.Text = "ABC"; $box.CaretIndex = 3
$w.Content = $box
$w.Add_ContentRendered({ [void]$w.Activate(); [void]$box.Focus(); $box.CaretIndex = 3 })
[void]$w.ShowDialog()
"""
    proc = subprocess.Popen(["powershell.exe", "-NoProfile", "-STA", "-Command", script])
    try:
        backend = windows.WindowsInput()
        def focused():
            quick = backend._quick()
            return (quick and quick[1] == proc.pid and backend.get_caret().editable)
        assert wait_until(focused, timeout=15), proc.poll()
        info = backend.get_caret()
        assert info.selection is None and info.collapsed and not info.selection_blocked, info
        def check(expected):
            assert backend._quick()[1] == proc.pid
            ctrl = auto.GetFocusedControl()
            assert ctrl.ProcessId == proc.pid
            assert ctrl.GetValuePattern().Value == "ABC" + expected[2:]
        check("原文")
        _exercise_editor(env, backend, check)
    finally:
        proc.terminate()
        proc.wait(timeout=5)


@pytest.mark.skipif(sys.platform != "win32", reason="requires Windows desktop")
def test_real_windows_controller_rewrites_in_focused_edit(env, capsys):
    """Use the product focus probe and SendInput, not a hand-coded key sequence."""
    hosted = os.getenv("GITHUB_ACTIONS") == "true" and os.getenv("RUNNER_ENVIRONMENT") == "github-hosted"
    if not hosted and os.getenv("YULIU_TEST_ISOLATED_DESKTOP") != "1":
        pytest.skip("requires isolated foreground desktop")
    import ctypes
    import subprocess
    from yuliu.system import windows

    # Keep the message pump independent of pytest and its COM apartment.
    script = """
import ctypes
from ctypes import wintypes
api = ctypes.WinDLL("user32", use_last_error=True)
api.CreateWindowExW.restype = ctypes.c_void_p
hwnd = ctypes.c_void_p(api.CreateWindowExW(0, "Edit", "", 0x80000080, 10, 10, 480, 60,
                                         None, None, None, None))
assert hwnd.value
api.ShowWindow(hwnd, 5)
api.SetForegroundWindow(hwnd)
api.SetFocus(hwnd)
msg = wintypes.MSG()
while api.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
    api.TranslateMessage(ctypes.byref(msg))
    api.DispatchMessageW(ctypes.byref(msg))
"""
    proc = subprocess.Popen([sys.executable, "-c", script])
    try:
        backend = windows.WindowsInput()
        def focused():
            quick = backend._quick()
            return quick and quick[1] == proc.pid and quick[0] == quick[2]
        assert wait_until(focused, timeout=10), proc.poll()
        hwnd = backend._quick()[2]
        api = ctypes.WinDLL("user32", use_last_error=True)
        def check(text):
            assert focused() and backend._quick()[2] == hwnd
            buf = ctypes.create_unicode_buffer(64)
            result = ctypes.c_size_t()
            assert api.SendMessageTimeoutW(ctypes.c_void_p(hwnd), 0x000D, len(buf), buf,
                                           2, 1000, ctypes.byref(result))  # WM_GETTEXT
            assert buf.value == text

        assert backend.get_caret().selection == (0, 0)
        assert focused()
        started = time.perf_counter()
        backend.type_text("原文")
        def prefix_ready():
            assert focused() and backend._quick()[2] == hwnd
            try:
                return windows._native_selection(hwnd, hwnd) == (2, 2)
            except windows.InputError as exc:
                # Only the test fixture waits for a cold prefix. The controller
                # still has to pass every check using its normal time budget.
                if time.perf_counter() - started > 2:
                    raise AssertionError((proc.poll(), backend._quick(), str(exc))) from exc
                return False
        assert wait_until(prefix_ready, timeout=3)
        elapsed = time.perf_counter() - started
        with capsys.disabled():
            print(f"cold Edit prefix: {elapsed * 1000:.1f} ms", flush=True)
        check("原文")
        _exercise_editor(env, backend, check)
    finally:
        proc.terminate()
        proc.wait(timeout=5)


@pytest.mark.parametrize("backend", ["mac", "windows-uia", "windows-edit"])
def test_live_hypothesis_and_ai_rewrite_own_suffix(env, backend, request, monkeypatch):
    c, inp, _, _, clock, *_ = env
    inp.text = "原文😀"
    if backend == "windows-uia":
        inp.info = replace(inp.info, selection=None, collapsed=True, character_index=len(inp.text))
        def move():
            inp.info = replace(inp.info, character_index=len(inp.text), x=inp.info.x + 6)
        monkeypatch.setattr(inp, "_move", move)
    else:
        inp._move()
        if backend == "mac":
            request.getfixturevalue("mac_focus")
    c.set_corrector(FakeCorrector())
    start(c)
    c._on_asr_update(c._generation, "我们在做错了", False)
    assert inp.text == "原文😀我们在做错了"
    c._on_asr_update(c._generation, "我们在座。", False)
    assert inp.text == "原文😀我们在座。"
    clock.advance(0.4)
    c._on_tick()
    assert wait_until(lambda: c._pending_future is not None and c._pending_future.done())
    c._on_tick()
    assert inp.text == "原文😀我们在做。" and c.state == LISTENING
    c.request_toggle()
    c._on_asr_update(c._generation, "我们在座。", True)
    assert inp.text == "原文😀我们在做。" and c.state == IDLE


@pytest.mark.parametrize("moved", [None, 0, 55])
def test_uia_lost_position_stops_before_second_backspace(env, monkeypatch, moved):
    c, inp, *_ = env
    inp.info = replace(inp.info, selection=None, collapsed=True, character_index=2)
    def move():
        inp.info = replace(inp.info, character_index=2 + len(inp.text) if len(inp.text) == 3 else moved)
    monkeypatch.setattr(inp, "_move", move)
    start(c)
    c._on_asr_update(c._generation, "甲乙丙", False)
    c._on_asr_update(c._generation, "修订", False)
    assert c.state == LISTENING and inp.text == "甲乙"


def test_windows_relative_caret_revises_then_stops_on_manual_jump(env, monkeypatch):
    c, inp, _, _, clock, *_ = env
    inp.info = replace(inp.info, selection=None, collapsed=True, position_id=10)
    previous = 0
    def move():
        nonlocal previous
        step = len(inp.text) - previous
        previous = len(inp.text)
        assert abs(step) == 1
        inp.info = replace(inp.info, position_id=inp.info.position_id + 1, position_step=step)
    monkeypatch.setattr(inp, "_move", move)
    c.set_corrector(FakeCorrector())
    start(c)
    for raw, expected in [("我们在座。", "我们在做。"), ("我们在座。继续说话。", "我们在做。继续说话。")]:
        c._on_asr_update(c._generation, raw, False)
        if raw == "我们在座。":
            assert inp.text == raw
        clock.advance(0.4)
        c._on_tick()
        assert wait_until(lambda: c._pending_future is not None and c._pending_future.done())
        c._on_tick()
        assert inp.text == expected and c.state == LISTENING
    inp.info = replace(inp.info, position_id=99)
    c.request_toggle()
    c._on_asr_update(c._generation, raw + "新内容。", True)
    assert wait_until(lambda: c._pending_future is not None and c._pending_future.done())
    c._on_tick()
    assert inp.text == expected and c.state == IDLE


@pytest.mark.parametrize("blocked", [False, True])
def test_windows_without_range_provider_streams_while_focused(env, blocked):
    c, inp, _, _, clock, *_ = env
    inp.info = replace(inp.info, selection=None, append_only=True, selection_blocked=blocked)
    start(c)
    c._on_asr_update(c._generation, "部分结果", False)
    clock.advance(0.5)
    c._on_tick()
    assert inp.text == ("" if blocked else "部分结果")
    if blocked:
        return
    c.request_toggle()
    c._on_asr_update(c._generation, "部分结果完整内容", True)
    assert inp.text == "部分结果完整内容"
    assert inp.type_calls == 2


def test_focus_loss_mid_dictation_keeps_listening_and_resumes(env):
    c, inp, _, _, clock, notices, *_ = env
    start(c)
    c._on_asr_update(c._generation, "第一段", False)
    clock.advance(0.5)
    c._on_tick()
    assert inp.text == "第一段"
    inp.info = CaretInfo(False, token="123:456:secure", secure=True, reason="密码或安全输入框不支持听写")
    clock.advance(0.1)
    c._on_tick()
    assert c.state == LISTENING
    assert any("继续聆听" in message for message, _ in notices)
    inp.text = ""
    inp.info = CaretInfo(True, 50, 60, 24, "789:999:qq", selection=None, append_only=True)
    clock.advance(0.1)
    c._on_tick()
    assert c.state == LISTENING
    c._on_asr_update(c._generation, "第一段第二段", False)
    clock.advance(0.5)
    c._on_tick()
    assert inp.text == "第二段"


def test_append_only_accepts_precise_token_after_generic_start(env):
    c, inp, _, _, clock, *_ = env
    inp.info = CaretInfo(True, 100, 200, 24, "10:30", selection=None, append_only=True)
    start(c)
    c._on_asr_update(c._generation, "部分结果", False)
    clock.advance(0.5)
    c._on_tick()
    assert inp.text == "部分结果"
    inp.info = CaretInfo(True, 100, 200, 24, "10:30:uia:12,4", selection=None,
                         collapsed=True, character_index=len(inp.text))
    c._on_asr_update(c._generation, "部分结果继续", False)
    clock.advance(0.5)
    c._on_tick()
    assert inp.text == "部分结果继续"
    assert c.state == LISTENING


def test_append_only_survives_uia_upgrade_to_character_index(env):
    c, inp, _, _, clock, *_ = env
    inp.info = replace(inp.info, selection=None, append_only=True)
    start(c)
    c._on_asr_update(c._generation, "部分结果", False)
    clock.advance(0.5)
    c._on_tick()
    assert inp.text == "部分结果"
    # UIA begins reporting a collapsed caret index after the first write.
    inp.info = replace(inp.info, selection=None, collapsed=True, append_only=False,
                       character_index=len(inp.text))
    c._on_asr_update(c._generation, "部分结果继续", False)
    clock.advance(0.5)
    c._on_tick()
    assert inp.text == "部分结果继续"
    assert c.state == LISTENING


def test_append_only_revision_never_backspaces(env):
    c, inp, _, _, clock, *_ = env
    inp.info = replace(inp.info, selection=None, append_only=True)
    start(c)
    c._on_asr_update(c._generation, "第一段内容", False)
    clock.advance(0.5)
    c._on_tick()
    assert inp.text == "第一段内容"
    inp.delete_backward = lambda count: (_ for _ in ()).throw(AssertionError("must not delete"))
    c.request_toggle()
    c._on_asr_update(c._generation, "完全不同", True)
    assert inp.text == "第一段内容"
    assert c.state == IDLE


def test_switch_focus_midway_streams_to_new_append_only_target(env):
    c, inp, _, _, clock, *_ = env
    start(c)
    c._on_asr_update(c._generation, "第一段", False)
    clock.advance(0.5)
    c._on_tick()
    assert inp.text == "第一段"
    # Focus moves mid-dictation to another app's append-only editor (e.g. QQ).
    inp.text = ""
    inp.info = CaretInfo(True, 50, 60, 24, "789:999:qq", selection=None, append_only=True)
    clock.advance(0.1)
    c._on_tick()
    assert c.state == LISTENING
    c._on_asr_update(c._generation, "第一段第二段", False)
    clock.advance(0.5)
    c._on_tick()
    assert inp.text == "第二段"


def test_append_only_streams_model_corrected_fragments(env):
    c, inp, _, _, clock, *_ = env
    inp.info = replace(inp.info, selection=None, append_only=True)
    corrector = FakeCorrector()
    c.set_corrector(corrector, ready=True)
    start(c)
    c._on_asr_update(c._generation, "我们在座项目汇报，", False)
    assert inp.text == ""
    clock.advance(0.2)
    c._on_tick()
    assert wait_until(lambda: c._pending_future is not None and c._pending_future.done())
    clock.advance(0.05)
    c._on_tick()
    assert inp.text == "我们在做项目汇报，"
    c._on_asr_update(c._generation, "我们在座项目汇报，然后开始测试。", False)
    clock.advance(0.2)
    c._on_tick()
    assert wait_until(lambda: c._pending_future is not None and c._pending_future.done())
    clock.advance(0.05)
    c._on_tick()
    assert inp.text == "我们在做项目汇报，然后开始测试。"
    assert inp.type_calls == 2


def test_long_translation_publishes_in_order_with_per_segment_budget(env, monkeypatch):
    c, inp, _, _, clock, *_ = env
    monkeypatch.setattr("yuliu.controller.active_cleanup", lambda cfg: ("", "English"))
    corrector = FakeCorrector()
    corrector.mutate = lambda req: ("Done.", True, "ok", True, "")
    c.set_corrector(corrector)
    start(c)
    c.request_toggle()
    c._on_asr_update(c._generation, "明天开会。" * 70, True)
    for _ in range(15):
        if c.state == IDLE:
            break
        assert wait_until(lambda: c._pending_future is not None and c._pending_future.done())
        clock.advance(0.6)
        c._on_tick()
    assert c.state == IDLE and len(corrector.calls) > 4
    assert "".join(r.fragment for r in corrector.calls) == "明天开会。" * 70
    assert inp.text.count("Done.") == len(corrector.calls) and "明天" not in inp.text


def test_base_edit_deadline_is_shared_by_all_pending_fragments(env):
    c, inp, _, _, clock, *_ = env
    corrector = FakeCorrector()
    c.set_corrector(corrector)
    start(c)
    c.request_toggle()
    raw = "今天开会。" * 48
    c._on_asr_update(c._generation, raw, True)
    deadline = c._final_hard_deadline
    assert wait_until(lambda: c._pending_future.done())
    clock.advance(0.2)
    c._on_tick()
    assert c.state == FINALIZING and c._final_hard_deadline == deadline
    clock.advance(0.4)
    c._on_tick()
    assert c.state == IDLE and inp.text == raw
    assert len(corrector.calls) <= 2


def test_pending_audio_drain_still_advances_stable_speech(env):
    c, _, _, _, clock, *_ = env
    c.set_corrector(FakeCorrector())
    start(c)
    c._on_asr_update(c._generation, "开会前准备材料。", False)
    c.request_toggle()
    clock.advance(0.25)
    c._on_tick()
    assert c._pending_future is not None and not c._final_event_received


def test_mac_switch_editor_continues_only_new_segment(env, mac_focus):
    c, inp, capture, *_ = env
    start(c)
    c._on_asr_update(c._generation, "原内容", False)
    mac_focus.identity = 2
    inp.text = ""
    inp._move()
    c._on_asr_update(c._generation, "原内容新输入", False)
    assert inp.text == "新输入" and c.state == LISTENING and not capture.stopped


def test_windows_brief_focus_gap_does_not_stop_or_replay(env):
    c, inp, capture, _, clock, *_ = env
    inp.name = "windows"
    start(c)
    old = inp.info
    inp.info = CaretInfo(False, transient=True)
    c._on_tick()
    assert not capture.stopped and c._writes_blocked
    clock.advance(0.1)
    inp.info = old
    c._on_tick()
    c._on_asr_update(c._generation, "继续", False)
    assert c.state == LISTENING and inp.text == "继续"
    inp.info = CaretInfo(False, transient=True)
    c._on_tick()
    clock.advance(0.4)
    c._on_tick()
    assert not capture.stopped and c.state == LISTENING and c._writes_blocked


def test_final_corrections_coalesce_into_one_write(env):
    c, inp, _, _, clock, *_ = env
    c.set_corrector(FakeCorrector())
    start(c)
    c.request_toggle()
    clock.advance(0.05)
    c._on_asr_update(c._generation, "明天开会。" * 30, True)
    for _ in range(10):
        if c.state == IDLE:
            break
        assert wait_until(lambda: c._pending_future.done())
        clock.advance(0.02)
        c._on_tick()
    assert c.state == IDLE and inp.type_calls == 1
    assert inp.text == "明天开会。" * 30
    assert c._metrics["final_after_stop_ms"] == pytest.approx(50)
    assert c._metrics["post_asr_ms"] > 0


def test_dual_mode_is_no_longer_selectable():
    assert AppConfig.from_dict({"asr_mode": "dual"}).with_builtin_models().asr_mode == "default"
    assert AppConfig.from_dict({"asr_mode": "sensevoice"}).with_builtin_models().asr_mode == "sensevoice"
    assert AppConfig.from_dict({"asr_mode": "default"}).with_builtin_models().asr_mode == "default"



def test_final_correction_is_applied_after_stop(env):
    controller, inp, capture, asr, clock, notices, *_ = env
    corrector = FakeCorrector()
    controller.set_corrector(corrector, ready=True)
    start(controller)
    gen = controller._generation
    controller._on_asr_update(gen, "我们在座项目汇报", False)
    controller.request_toggle()
    controller._on_asr_update(gen, "我们在座项目汇报。", True)
    assert controller.state == FINALIZING
    assert wait_until(lambda: controller._pending_future is not None and controller._pending_future.done())
    clock.advance(0.05)
    controller._on_tick()
    assert "在做" in inp.text
    assert controller.state == IDLE


@pytest.mark.parametrize("accepted", [True, False])
def test_cleanup_streams_with_raw_fallback(env, accepted):
    controller, inp, _, _, clock, *_ = env
    controller.update_config(replace(controller.config, cleanup_enabled=True))
    corrector = FakeCorrector()
    corrector.mutate = lambda _: ("下午三点开会。", accepted, "test", True, "")
    controller.set_corrector(corrector)
    start(controller)
    generation = controller._generation
    text = "那个，下午三点开会。"
    controller._on_asr_update(generation, text, False)
    clock.advance(0.2)
    controller._on_tick()
    assert wait_until(lambda: controller._pending_future.done())
    controller._on_tick()
    assert inp.text == ("下午三点开会。" if accepted else text)
    controller.request_toggle()
    controller._on_asr_update(generation, text, True)
    assert controller._pending_future is None
    controller._on_tick()
    assert controller.state == IDLE and len(corrector.calls) == 1
    request = corrector.calls[0]
    assert not request.final and request.fragment == text and request.cleanup_prompt == ""
    assert inp.text == ("下午三点开会。" if accepted else text)


def test_translation_uses_snapshot_and_commits_before_stop(env, monkeypatch):
    controller, inp, _, _, clock, *_ = env
    monkeypatch.setattr("yuliu.controller.active_cleanup", lambda cfg: ("", "中文"))
    corrector = FakeCorrector()
    corrector.mutate = lambda _: ("请关门。", True, "ok", True, "")
    controller.set_corrector(corrector)
    start(controller)
    monkeypatch.setattr("yuliu.controller.active_cleanup", lambda cfg: ("", "English"))
    gen, text = controller._generation, "Please close the door."
    controller._on_asr_update(gen, text, False)
    clock.advance(0.25)
    controller._on_tick()
    assert wait_until(lambda: controller._pending_future.done())
    controller._on_tick()
    assert inp.text == "请关门。" and controller.state == LISTENING
    controller.request_toggle()
    controller._on_asr_update(gen, text, True)
    assert controller._pending_future is None
    controller._on_tick()
    assert inp.text == "请关门。" and len(corrector.calls) == 1
    assert corrector.calls[0].translation_target == "中文" and not corrector.calls[0].cleanup_prompt


@pytest.mark.parametrize("activation", ["hold", "toggle"])
def test_local_correction_finishes_after_stop_when_user_activity_arrives(env, activation):
    controller, inp, capture, asr, clock, notices, states, previews, rejected = env
    corrector = BlockingCorrector()
    controller.set_corrector(corrector, ready=True)
    assert controller._try_start(activation)
    gen = controller._generation
    controller._on_asr_update(gen, "我们在座项目汇报", False)
    clock.advance(0.2)
    controller._on_tick()
    assert controller._pending_future is not None
    if activation == "hold":
        controller.request_hold_stop()
    else:
        controller.request_toggle()
    assert controller.state == FINALIZING
    # The user starts typing again after releasing F8 while the local model is
    # still working. Its new text must be protected, but the model result must
    # not be discarded along with the session.
    inp.text += "接下来"
    controller._on_user_activity()
    assert controller.state == FINALIZING
    assert controller._writes_blocked
    controller._on_asr_update(gen, "我们在座项目汇报。", True)
    corrector.release.set()
    assert wait_until(lambda: controller._pending_future is not None and controller._pending_future.done())
    for _ in range(4):
        if controller.state == IDLE:
            break
        clock.advance(0.05)
        controller._on_tick()
        if controller.state == FINALIZING and controller._pending_future is not None:
            assert wait_until(lambda: controller._pending_future.done())
    assert controller.state == IDLE
    assert "在做" in controller._transcript.display
    assert "在做" in previews[-1]
    assert inp.text == "我们在座项目汇报接下来"
    assert any("继续完成本地修正" in message for message, _kind in notices)


@pytest.mark.parametrize("native", [False, True])
def test_toggle_hotkey_stop_keeps_local_correction_after_releasing_keys(env, native):
    """Exercise the real toggle shortcut sequence, not just the controller method."""
    controller, inp, capture, asr, clock, notices, states, previews, rejected = env
    corrector = BlockingCorrector()
    controller.set_corrector(corrector, ready=True)
    hotkeys = controller._hotkeys
    hotkeys.update_bindings("ctrl+alt+space", controller.config.hold_key, controller.config.hold_enabled)
    hotkeys._native_hotkeys_active = native

    def press_toggle():
        for token in ("ctrl", "alt", "space"):
            hotkeys._handle_press(token)
        if native:
            # Windows RegisterHotKey delivers the combination independently of
            # the pynput hook; the hook must not double-emit or abort.
            hotkeys._on_native_toggle()

    press_toggle()
    assert controller.state == LISTENING
    for token in ("space", "alt", "ctrl"):
        hotkeys._handle_release(token)

    gen = controller._generation
    controller._on_asr_update(gen, "我们在座项目汇报", False)
    clock.advance(0.2)
    controller._on_tick()
    assert controller._pending_future is not None

    # Second press of the toggle shortcut ends listening. Releasing the
    # shortcut keys must not discard the correction already in flight.
    press_toggle()
    assert controller.state == FINALIZING
    for token in ("space", "alt", "ctrl"):
        hotkeys._handle_release(token)
    assert controller.state == FINALIZING
    assert controller._generation == gen

    inp.text += "x"  # the user immediately types in the field
    hotkeys._handle_press("x")
    hotkeys._handle_release("x")
    assert controller._writes_blocked
    controller._on_asr_update(gen, "我们在座项目汇报。", True)
    corrector.release.set()
    assert wait_until(lambda: controller._pending_future is not None and controller._pending_future.done())
    for _ in range(4):
        if controller.state == IDLE:
            break
        clock.advance(0.05)
        controller._on_tick()
        if controller.state == FINALIZING and controller._pending_future is not None:
            assert wait_until(lambda: controller._pending_future.done())
    assert controller.state == IDLE
    assert "在做" in controller._transcript.display
    assert "在做" in previews[-1]
    assert inp.text == "我们在座项目汇报x"


def test_focus_loss_after_stop_keeps_correcting_without_writing(env):
    controller, inp, capture, asr, clock, notices, states, previews, rejected = env
    corrector = BlockingCorrector()
    controller.set_corrector(corrector, ready=True)
    start(controller)
    gen = controller._generation
    controller._on_asr_update(gen, "我们在座项目汇报", False)
    clock.advance(0.2)
    controller._on_tick()
    assert controller._pending_future is not None
    controller.request_toggle()
    inp.same = False
    clock.advance(0.1)
    controller._on_tick()
    assert controller.state == FINALIZING
    assert controller._writes_blocked
    controller._on_asr_update(gen, "我们在座项目汇报。", True)
    corrector.release.set()
    assert wait_until(lambda: controller._pending_future is not None and controller._pending_future.done())
    for _ in range(4):
        if controller.state == IDLE:
            break
        clock.advance(0.05)
        controller._on_tick()
        if controller.state == FINALIZING and controller._pending_future is not None:
            assert wait_until(lambda: controller._pending_future.done())
    assert controller.state == IDLE
    assert "在做" in controller._transcript.display
    assert "在做" in previews[-1]
    assert inp.text == "我们在座项目汇报"
    assert any("继续完成本地修正" in message for message, _kind in notices)
