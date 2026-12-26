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
from yuliu.config import AppConfig, DEFAULT_CLEANUP_PROMPT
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

    def start(self): self.started = True; self.is_open = True
    def stop(self): self.stopped = True; self.is_open = False
    def get_level(self): return self.level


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


@pytest.mark.parametrize("attribute, value", [
    ("identity", 2), ("identity", None), ("subrole", "AXSecureTextField"),
    ("enabled", False), ("writable", False),
])
def test_mac_unsafe_focus_stops_before_insertion(env, mac_focus, attribute, value):
    controller, inp, *_ = env
    start(controller)
    setattr(mac_focus, attribute, value)
    controller._on_asr_update(controller._generation, "不能写入", False)
    assert controller.state == IDLE
    assert inp.text == ""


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
    assert not controller._refresh_target()
    assert controller.state == IDLE


@pytest.mark.parametrize("selection", [(0, 0), (1, 3), None])
def test_same_field_position_loss_blocks_revision(env, selection):
    c, inp, _, _, _, _, _, previews, _ = env
    start(c)
    c._on_asr_update(c._generation, "测试😀", False)
    assert inp.info.selection == (4, 4)
    inp.info = replace(inp.info, selection=selection)
    c._on_asr_update(c._generation, "新结果", False)
    assert c.state == IDLE and inp.text == "测试😀"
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
    assert inp.text == "原始结" and c.state == IDLE


@pytest.mark.parametrize("selection,collapsed,expected", [((1, 2), False, ""), (None, False, ""), (None, True, "终稿")])
def test_uncertain_caret_never_backspaces(env, selection, collapsed, expected):
    c, inp, _, _, _, _, _, previews, _ = env
    inp.info = replace(inp.info, selection=selection, collapsed=collapsed)
    start(c)
    c._on_asr_update(c._generation, "预览", False)
    assert not inp.text
    c.request_toggle()
    c._on_asr_update(c._generation, "终稿", True)
    assert c.state == IDLE and inp.text == expected and previews[-1] == "终稿"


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
    assert not c._refresh_target()
    assert c.state == IDLE and inp.text == "已经输入"


def test_editor_dropped_injected_text(env, monkeypatch):
    c, inp, *_ = env
    start(c)
    monkeypatch.setattr(inp, "type_text", lambda text: None)
    c._on_asr_update(c._generation, "文字", False)
    assert c.state == IDLE and inp.text == ""


def test_mac_identity_error_stops_without_writing(env, mac_focus, monkeypatch):
    controller, inp, *_ = env
    start(controller)

    def unavailable(*_args):
        raise RuntimeError("AX comparison unavailable")

    monkeypatch.setattr(mac_focus.adapter._as, "CFEqual", unavailable)
    controller._on_asr_update(controller._generation, "不写入", False)
    assert controller.state == IDLE and not inp.text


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


def test_focus_loss_freezes_text_without_waiting_for_ai(env):
    controller, inp, capture, asr, clock, notices, *_ = env
    start(controller)
    controller._on_asr_update(controller._generation, "我们明天在座项目汇报", False)
    inp.same = False
    clock.advance(0.05)
    controller._on_tick()
    assert controller.state == IDLE
    assert inp.text == "我们明天在座项目汇报"  # no final rewrite, existing text remains
    assert notices[-1][1] == "warn"


def test_user_activity_aborts_and_late_events_are_ignored(env):
    controller, inp, capture, asr, clock, notices, states, previews, rejected = env
    start(controller)
    controller._on_asr_update(controller._generation, "已经写入", False)
    controller._on_user_activity()
    assert controller.state == IDLE and capture.stopped
    old = controller._generation - 1
    controller._on_asr_update(old, "不该出现", True)
    assert inp.text == "已经写入"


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
    assert c.state == IDLE and inp.text == "甲乙"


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
def test_windows_without_range_provider_commits_once_unless_selection_change(env, blocked):
    c, inp, _, _, clock, *_ = env
    inp.info = replace(inp.info, selection=None, append_only=True)
    start(c)
    c._on_asr_update(c._generation, "部分结果", False)
    clock.advance(0.5)
    c._on_tick()
    assert not inp.text
    c.request_toggle()
    inp.info = replace(inp.info, selection_blocked=blocked)
    c._on_asr_update(c._generation, "完整结果", True)
    assert inp.text == ("" if blocked else "完整结果")
    assert inp.type_calls == int(not blocked)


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


def test_dual_streams_and_rechecks_revised_winner(env):
    controller, inp, _, _, clock, *_ = env
    controller.update_config(replace(controller.config, asr_mode="dual"))
    corrector = FakeCorrector()
    controller.set_corrector(corrector, ready=True)
    start(controller)
    gen = controller._generation
    controller._on_asr_update(gen, "我们在座项目汇报", False)
    clock.advance(0.3)
    controller._on_tick()
    assert wait_until(lambda: controller._pending_future.done())
    controller._on_tick()
    assert inp.text == "我们在做项目汇报" and not corrector.calls[0].final
    controller.request_toggle()
    clock.advance(5)
    controller._on_tick()
    assert controller.state == FINALIZING and len(corrector.calls) == 1
    controller._on_asr_update(gen, "我们正在做汇报。", True)
    controller._on_asr_update(gen, "迟到的副路", True)
    assert wait_until(lambda: controller._pending_future.done())
    controller._on_tick()
    assert len(corrector.calls) == 2 and corrector.calls[-1].fragment == "我们正在做汇报。"
    assert inp.text == "我们正在做汇报。"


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
    assert not request.final and request.fragment == text and request.cleanup_prompt == DEFAULT_CLEANUP_PROMPT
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
