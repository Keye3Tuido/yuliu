"""Qt-facing state machine coordinating audio, ASR, AI edits and safe typing."""
from __future__ import annotations

import logging
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Callable

from PySide6.QtCore import QObject, QTimer, Signal, Slot

from . import audio as audio_module
from .audio import MicrophoneCapture, device_available
from .config import AppConfig, active_cleanup
from .editing import MAX_BACKSPACES_PER_UPDATE, compute_edit
from .hotkeys import HotkeyManager
from .system.base import CaretInfo, SystemInput
from .transcript import CorrectionOutcome, CorrectionRequest, TranscriptState

logger = logging.getLogger("yuliu")

IDLE = "idle"
LISTENING = "listening"
FINALIZING = "finalizing"
ERROR = "error"
# The local worker drains the stream with 1.5 s of trailing silence after stop;
# this budget also covers queued chunks, decoding and the final service request.
ASR_FINAL_GRACE_SECONDS = 4.0
# Offline segments can still be running when recording stops.
OFFLINE_FINAL_GRACE_SECONDS = 18.0


class _AsrBridge(QObject):
    update = Signal(int, str, bool)


class DictationController(QObject):
    state_changed = Signal(str)
    notice = Signal(str, str)
    preview_changed = Signal(str)
    anchor_changed = Signal(int, int, int)
    level_changed = Signal(float)
    rejected = Signal(int, int, int, str)
    correction_event = Signal(bool, str, float)
    session_finished = Signal(dict)

    def __init__(
        self,
        config: AppConfig,
        input_backend: SystemInput,
        asr=None,
        hotkeys: HotkeyManager | None = None,
        corrector=None,
        *,
        capture_factory: Callable[[int | None], MicrophoneCapture] = MicrophoneCapture,
        device_checker: Callable[[int | None], tuple[bool, str]] = device_available,
        parent: QObject | None = None,
    ):
        super().__init__(parent)
        self.config = config
        self.input = input_backend
        self._asr = asr
        self._hotkeys = hotkeys or HotkeyManager(
            config.toggle_shortcut, config.hold_key, config.hold_enabled
        )
        self._corrector = corrector
        self._corrector_ready = corrector is not None
        self._capture_factory = capture_factory
        self._device_checker = device_checker
        self.state = IDLE

        self._generation = 0
        self._transcript: TranscriptState | None = None
        self._inserted = ""
        self._preview = ""
        self._expected = 0
        self._frozen = True
        self._activation = ""
        self._target: CaretInfo | None = None
        self._capture: MicrophoneCapture | None = None
        self._worker = None
        self._cancel_event: threading.Event | None = None
        self._sentinel: object | None = None
        self._stop_requested_at: float | None = None
        self._final_event_received = False
        self._offline_pass = False
        self._final_hard_deadline = 0.0
        self._pending_future: Future | None = None
        self._pending_request: CorrectionRequest | None = None
        self._pending_started_at = 0.0
        self._segment_output = False
        self._position_id: int | None = None
        self._writes_blocked = False
        self._llm_failures_this_session = 0
        self._tick_count = 0
        self._executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="yuliu-llm")
        self._bridge = _AsrBridge(self)
        self._bridge.update.connect(self._on_asr_update)

        self._metrics: dict[str, object] = {}
        self._last_level = 0.0
        self._suppress_user_activity_until = 0.0
        self._bindings_dirty = False

        self._hotkeys.toggle.connect(self.request_toggle)
        self._hotkeys.hold_started.connect(self.request_hold_start)
        self._hotkeys.hold_released.connect(self.request_hold_stop)
        self._hotkeys.user_activity.connect(self._on_user_activity)
        self._hotkeys.error.connect(lambda message: self.notice.emit(message, "error"))

        self._timer = QTimer(self)
        self._timer.setInterval(80)
        self._timer.timeout.connect(self._on_tick)
        self._timer.start()

    # -- dependency updates ---------------------------------------------
    def set_asr(self, asr) -> None:
        self._asr = asr

    def set_corrector(self, corrector, *, ready: bool = True) -> None:
        self._corrector = corrector
        self._corrector_ready = bool(ready and corrector is not None)

    def update_config(self, config: AppConfig) -> None:
        previous = self.config
        self.config = config
        if self.state == IDLE and (
            previous.toggle_shortcut != config.toggle_shortcut
            or previous.hold_key != config.hold_key
            or previous.hold_enabled != config.hold_enabled
        ):
            try:
                self._hotkeys.update_bindings(config.toggle_shortcut, config.hold_key, config.hold_enabled)
            except ValueError as exc:
                self.notice.emit(f"快捷键设置未生效：{exc}", "error")
        elif self.state != IDLE and (
            previous.toggle_shortcut != config.toggle_shortcut
            or previous.hold_key != config.hold_key
            or previous.hold_enabled != config.hold_enabled
        ):
            self._bindings_dirty = True

    def _apply_pending_bindings(self) -> None:
        if not self._bindings_dirty:
            return
        self._bindings_dirty = False
        try:
            self._hotkeys.update_bindings(
                self.config.toggle_shortcut, self.config.hold_key, self.config.hold_enabled
            )
        except ValueError as exc:
            self.notice.emit(f"快捷键设置未生效：{exc}", "error")

    # -- public triggers -------------------------------------------------
    def request_toggle(self) -> None:
        if self.state == IDLE:
            self._try_start("toggle")
        elif self.state == LISTENING:
            self._request_stop()
        elif self.state == FINALIZING:
            # Stopping is a request to finish, not a request to discard pending
            # text. A repeated toggle must not bypass the drain/final correction.
            self.notice.emit("正在完成最后的识别与修正，请稍候…", "info")

    def request_hold_start(self) -> None:
        if self.state == IDLE:
            self._try_start("hold")
        # If a toggle session is already active, pressing a hold key does not
        # take ownership of it; only the original activation ends the session.

    def request_hold_stop(self) -> None:
        if self.state == LISTENING and self._activation == "hold":
            self._request_stop()

    def _on_user_activity(self) -> None:
        if self.state == LISTENING:
            self._abort("检测到键盘或鼠标操作，已结束本次听写", "info")
        elif self.state == FINALIZING:
            # Stopping recognition is not a request to discard the pending
            # local correction. Protect any new input the user just produced,
            # but keep correcting the captured transcript and publish a preview.
            self._block_final_writes(
                "检测到后续输入或点击，已停止写入输入框；正在继续完成本地修正。",
                "info",
            )

    # -- start / stop ----------------------------------------------------
    def _try_start(self, activation: str) -> bool:
        if self.state != IDLE:
            return False
        if self._asr is None or not bool(getattr(self._asr, "loaded", False)):
            self.notice.emit("识别模型尚未就绪。请稍候；若尚未安装，请在主窗口安装离线模型。", "warn")
            return False
        ok, reason = self._device_checker(self.config.microphone)
        if not ok:
            self.notice.emit("未开始：" + (reason or "没有可用麦克风"), "warn")
            return False
        try:
            allowed, p_reason = self.input.permissions_ok()
        except Exception as exc:
            allowed, p_reason = False, f"权限检查失败（{type(exc).__name__}）"
        if not allowed:
            self.notice.emit("未开始：" + (p_reason or "输入权限不可用"), "warn")
            return False
        try:
            info = self.input.get_caret()
        except Exception as exc:
            info = CaretInfo(False, reason=f"读取输入焦点失败（{type(exc).__name__}）")
        if not info.editable:
            why = info.reason or "当前不在可编辑的输入框内"
            self.notice.emit("未开始：" + why, "warn")
            self.rejected.emit(info.x, info.y, info.height, why)
            return False

        try:
            capture = self._capture_factory(self.config.microphone)
            capture.start()
        except Exception as exc:
            self.notice.emit("无法使用麦克风：" + str(exc)[:180], "error")
            return False

        now = time.monotonic()
        self._generation += 1
        generation = self._generation
        cleanup, target_language = active_cleanup(self.config)
        self._segment_output = bool(cleanup or target_language)
        self._transcript = TranscriptState(
            stable_hold_ms=self.config.stable_hold_ms,
            min_correction_chars=self.config.min_correction_chars,
            cleanup_prompt=cleanup,
            translation_target=target_language,
        )
        self._generation_started = now
        self._inserted = ""
        self._frozen = False
        self._activation = activation
        self._target = info
        self._preview = ""
        self._expected = info.insertion_index or 0
        self._capture = capture
        self._cancel_event = threading.Event()
        self._sentinel = object()
        self._stop_requested_at = None
        self._final_event_received = False
        self._offline_pass = self.config.asr_mode in ("dual", "sensevoice")
        self._final_hard_deadline = 0.0
        self._pending_future = None
        self._pending_request = None
        self._pending_started_at = 0.0
        self._position_id = info.position_id
        self._writes_blocked = info.selection_blocked
        if info.selection is None:
            self._writes_blocked |= not (info.collapsed or info.append_only)
        elif info.selection[0] < 0 or info.selection[0] != info.selection[1]:
            self._writes_blocked = True
        self._llm_failures_this_session = 0
        self._last_level = 0.0
        self._metrics = {
            "generation": generation,
            "activation": activation,
            "started_at": time.time(),
            "started_monotonic": now,
            "partial_updates": 0,
            "characters": 0,
            "first_partial_ms": None,
            "final_after_stop_ms": None,
            "total_after_stop_ms": None,
            "correction_attempts": 0,
            "corrections_applied": 0,
            "corrections_rejected": 0,
            "correction_latency_ms": [],
            "insertions": 0,
            "backspaces": 0,
        }

        def forward(event):
            # Called on the ASR worker thread; emitting a queued Qt signal is
            # the only cross-thread operation.
            self._bridge.update.emit(event.generation, event.text, event.final)

        try:
            self._worker = self._asr.start_worker(
                generation=generation,
                audio_queue=capture.audio_queue,
                sentinel=self._sentinel,
                cancel_event=self._cancel_event,
                on_event=forward,
            )
        except Exception as exc:
            try:
                capture.stop()
            except Exception:
                pass
            self._capture = None
            self._frozen = True
            self.notice.emit("无法启动流式识别：" + str(exc)[:180], "error")
            return False

        self.anchor_changed.emit(info.x, info.y, info.height)
        self.preview_changed.emit("")
        self._set_state(LISTENING)
        if self._writes_blocked:
            self.notice.emit("选区不明确，本次仅预览。可从主窗口复制结果。", "warn")
        elif info.append_only:
            self.notice.emit("输入框不提供选区信息，结束后只写入一次，不回删。", "info")
        elif info.relative_caret:
            self.notice.emit("正在聆听，逐字核对光标并原位修正。", "info")
        elif info.insertion_index is None:
            self.notice.emit("当前输入框仅追加稳定片段，不自动回删。", "info")
        elif activation == "hold":
            self.notice.emit("正在聆听。松开说话键结束。", "info")
        else:
            self.notice.emit("正在聆听。再次按快捷键结束。", "info")
        logger.info("dictation_started generation=%s activation=%s", generation, activation)
        return True

    def _request_stop(self) -> None:
        if self.state != LISTENING:
            return
        self._stop_requested_at = time.monotonic()
        self._detach_capture()
        self._set_state(FINALIZING)

    def _detach_capture(self) -> None:
        capture = self._capture
        self._capture = None
        if capture is not None:
            try:
                capture.stop()
            except Exception:
                pass
            sentinel = self._sentinel
            if sentinel is not None:
                try:
                    capture.audio_queue.put(sentinel)
                except Exception:
                    pass

    # -- ASR signal from the queued bridge ------------------------------
    @Slot(int, str, bool)
    def _on_asr_update(self, generation: int, text: str, final: bool) -> None:
        if generation != self._generation or self._transcript is None:
            return
        if self.state not in (LISTENING, FINALIZING) or self._final_event_received:
            return
        now = time.monotonic()
        if self.state == FINALIZING and final and not self._final_event_received:
            self._final_event_received = True
            self._metrics["final_after_stop_ms"] = (
                now - (self._stop_requested_at or now)
            ) * 1000.0
        elif self.state == FINALIZING and self._stop_requested_at is None:
            self._stop_requested_at = now
        changed = self._transcript.update_raw(text, now)
        if changed:
            if text:
                self._metrics["partial_updates"] = int(self._metrics.get("partial_updates", 0)) + 1
                if self._metrics.get("first_partial_ms") is None:
                    self._metrics["first_partial_ms"] = (now - self._generation_started) * 1000.0
            self._apply_desired()
        if final and self.state == FINALIZING:
            self._transcript.mark_final()
            self._final_hard_deadline = now + (
                self.config.final_correction_timeout_ms + 800
            ) / 1000.0
            if self._llm_active():
                self._advance_corrections(now, final=True)
            else:
                self._apply_desired()
            self._maybe_finalize()

    # -- timers / periodic checks ---------------------------------------
    def _on_tick(self) -> None:
        if self.state == IDLE:
            return
        now = time.monotonic()
        self._tick_count += 1
        if self._capture is not None:
            try:
                self._last_level = float(self._capture.get_level())
                self.level_changed.emit(max(0.0, min(1.0, self._last_level * 10.0)))
            except Exception:
                pass
        if self._target is not None and not self.input.still_same(self._target):
            if self.state == FINALIZING:
                self._block_final_writes(
                    "输入焦点已改变，已停止写入输入框；正在继续完成本地修正。",
                    "info",
                )
            else:
                self._abort("焦点已离开输入框，已停止听写", "warn")
                return
        # A full AX/UIA read is more expensive. It refreshes the caret anchor
        # and catches focus moves inside the same native window.
        if self._tick_count % 4 == 0 and not self._writes_blocked:
            if not self._refresh_target():
                return
        if self.state == LISTENING:
            self._transcript.tick(now)  # type: ignore[union-attr]
            self._advance_corrections(now, final=False)
            self._apply_desired()
        elif self.state == FINALIZING:
            if not self._final_event_received:
                grace = OFFLINE_FINAL_GRACE_SECONDS if self._offline_pass else ASR_FINAL_GRACE_SECONDS
                if self._stop_requested_at is not None and now - self._stop_requested_at > grace:
                    # The ASR worker did not deliver a final event. Freeze the
                    # last visible text and continue with the correction budget.
                    self._transcript.mark_final()  # type: ignore[union-attr]
                    self._final_event_received = True
                    self._final_hard_deadline = now + (
                        self.config.final_correction_timeout_ms + 800
                    ) / 1000.0
                    logger.warning("asr_final_timeout generation=%s", self._generation)
                    if not self._llm_active():
                        self._finish_now()
                        return
                else:
                    self._advance_corrections(now, final=False)
                    return
            self._advance_corrections(now, final=True)
            if _now_seconds(now) >= self._final_hard_deadline:
                if self._transcript is not None:
                    self._transcript.abandon_in_flight()
                    self._apply_desired()
                logger.info("final_correction_budget_exhausted generation=%s", self._generation)
                self._finish_now()
                return
            self._maybe_finalize()

    def _refresh_target(self) -> bool:
        if self._target is None:
            return False
        try:
            info = self.input.get_caret()
        except Exception:
            self._position_lost()
            return self.state == FINALIZING
        if not info.editable:
            if self.state == FINALIZING:
                self._block_final_writes(
                    "焦点已离开可编辑输入框，已停止写入；正在继续完成本地修正。",
                    "info",
                )
                return True
            self._abort("焦点已离开可编辑输入框，已停止听写", "warn")
            return False
        if self._target.token and info.token and info.token != self._target.token:
            if self.state == FINALIZING:
                self._block_final_writes(
                    "输入焦点已改变，已停止写入输入框；正在继续完成本地修正。",
                    "info",
                )
                return True
            self._abort("输入焦点已改变，已停止听写", "warn")
            return False
        if not self._matches_position(info):
            self._position_lost()
            return self.state == FINALIZING
        self.anchor_changed.emit(info.x, info.y, info.height)
        return True

    def _llm_active(self) -> bool:
        return (
            self._corrector is not None
            and self._corrector_ready
            and self.config.correction_enabled
            and self._llm_failures_this_session < 2
        )

    def _advance_corrections(self, now: float, *, final: bool) -> None:
        state = self._transcript
        if state is None:
            return
        timeout_ms = (
            self.config.final_correction_timeout_ms
            if final or self._segment_output
            else self.config.correction_timeout_ms
        )
        for _ in range(4):
            if self._pending_future is not None and state.in_flight is None:
                # A newer ASR snapshot superseded this segment. Its late result
                # must not displace a request for the revised prefix.
                self._pending_future.cancel()
                self._pending_future = self._pending_request = None
            if self._pending_future is not None:
                if self._pending_future.done():
                    future = self._pending_future
                    request = self._pending_request
                    self._pending_future = None
                    self._pending_request = None
                    try:
                        outcome = future.result()
                    except Exception as exc:
                        outcome = None
                        if request is not None:
                            state.accept_correction(
                                request.id, request.generation, None, accepted=False
                            )
                        self.notice.emit("本地修正暂时不可用，已保留原始识别结果。", "info")
                        logger.warning("correction_future_error type=%s", type(exc).__name__)
                    if outcome is not None:
                        self._handle_correction_outcome(outcome)
                    self._apply_desired()
                elif now - self._pending_started_at > timeout_ms / 1000.0 + 0.35:
                    abandoned = state.abandon_in_flight()
                    self._pending_future = None
                    self._pending_request = None
                    self._metrics["corrections_rejected"] = int(
                        self._metrics.get("corrections_rejected", 0)
                    ) + 1
                    logger.info("correction_timeout generation=%s", self._generation)
                    self._apply_desired()
                    if abandoned is None:
                        return
                else:
                    return
            if self._frozen or not self._llm_active():
                return
            request = state.next_request(self._generation, time.monotonic(), final=final)
            if request is None:
                return
            self._pending_request = request
            self._pending_started_at = time.monotonic()
            if final:
                # Apply the deadline to the current bounded fragment, not the
                # entire remaining transcript. Each completion advances the prefix.
                self._final_hard_deadline = self._pending_started_at + timeout_ms / 1000.0 + 0.8
            try:
                self._pending_future = self._executor.submit(
                    self._corrector.correct, request, timeout_ms  # type: ignore[union-attr]
                )
            except Exception as exc:
                self._pending_future = None
                self._pending_request = None
                state.abandon_in_flight()
                logger.warning("correction_submit_error type=%s", type(exc).__name__)
                return
            return

    def _handle_correction_outcome(self, outcome: CorrectionOutcome) -> None:
        state = self._transcript
        if state is None:
            return
        metrics = self._metrics
        metrics["correction_attempts"] = int(metrics.get("correction_attempts", 0)) + 1
        latencies = metrics.setdefault("correction_latency_ms", [])
        if isinstance(latencies, list):
            latencies.append(round(float(outcome.latency_ms), 1))
        if outcome.generation != self._generation:
            return
        accepted = state.accept_correction(
            outcome.request_id, outcome.generation, outcome.candidate,
            accepted=outcome.accepted,
        )
        if not accepted:
            return
        if outcome.accepted and outcome.candidate:
            metrics["corrections_applied"] = int(metrics.get("corrections_applied", 0)) + 1
        else:
            metrics["corrections_rejected"] = int(metrics.get("corrections_rejected", 0)) + 1
        if not outcome.model_used:
            self._llm_failures_this_session += 1
            logger.info("correction_llm_unavailable generation=%s", self._generation)
            if self._llm_failures_this_session >= 2:
                self.notice.emit("本地智能修正暂时不可用，已继续使用快速识别。", "info")
        else:
            self._llm_failures_this_session = 0
        self.correction_event.emit(bool(outcome.accepted), outcome.reason, float(outcome.latency_ms))
        logger.info(
            "correction_outcome accepted=%s reason=%s latency_ms=%.0f model_used=%s",
            outcome.accepted, outcome.reason, outcome.latency_ms, outcome.model_used,
        )

    def _position_lost(self) -> None:
        message = "光标或选区已变化，已停止写入。可在主窗口复制本段。"
        if self.state == FINALIZING:
            self._block_final_writes(message, "warn")
        else:
            self._abort(message, "warn")

    def _matches_position(self, info: CaretInfo, *, after_write: bool = False) -> bool:
        target = self._target
        if target is None or not target.token or info.token != target.token or not info.editable or info.secure:
            return False
        if info.selection_blocked:
            return False
        if target.character_index is not None and target.selection is None:
            return (info.selection is None and info.collapsed
                    and info.character_index == self._expected)
        if target.selection is None:
            if info.selection is not None:
                return False
            if target.append_only:
                return info.append_only
            if not (target.collapsed and info.collapsed):
                return False
            if target.relative_caret and not info.relative_caret:
                return False
            if after_write:
                self._position_id = info.position_id
                self._target = info
                return True
            if self._position_id is not None:
                return info.position_id == self._position_id
            return target.anchor == info.anchor
        return info.selection == (self._expected, self._expected)

    def _confirm_position(self, *, after_write: bool = False) -> bool:
        try:
            info = self.input.get_caret()
        except Exception:
            return False
        if not self._matches_position(info, after_write=after_write):
            return False
        self.anchor_changed.emit(info.x, info.y, info.height)
        return True

    def _relative_edit(self, count: int, text: str) -> bool:
        # No numeric offset: a confirmed forward step grants one backspace.
        # Each deletion must return to the exact preceding UIA boundary.
        for direction, chars in ((-1, range(count)), (1, text)):
            for char in chars:
                if direction < 0:
                    self.input.delete_backward(1)
                else:
                    self.input.type_text(char)
                info = self.input.get_caret()
                if (info.position_step != direction or info.position_id is None
                        or info.position_id == self._position_id
                        or not self._matches_position(info, after_write=True)):
                    return False
                self.anchor_changed.emit(info.x, info.y, info.height)
        return True

    def _apply_desired(self, *, terminal: bool = False) -> None:
        state = self._transcript
        if state is None or self._frozen:
            return
        desired = state.display
        if self._preview != desired:
            self._preview = desired
            self.preview_changed.emit(desired)
        if self._writes_blocked or self._target is None:
            return
        # Translation can expand a short sentence into hundreds of characters.
        # Commit completed segments instead of erasing the entire pending source.
        if self._target.append_only and not terminal:
            return
        untracked = self._target.insertion_index is None and not self._target.relative_caret
        if not terminal and (self._segment_output or untracked):
            if self._llm_active():
                desired = state.corrected
            elif self._target.insertion_index is None:
                desired = state.display if state.stable_len == len(state.raw) else self._inserted
        if desired == self._inserted:
            return
        if untracked and not desired.startswith(self._inserted):
            if terminal:
                self._position_lost()
            return
        plan = compute_edit(self._inserted, desired)
        if plan.backspaces > MAX_BACKSPACES_PER_UPDATE:
            if self.state == FINALIZING:
                self._block_final_writes("识别文本改动过大，请从主窗口复制结果。", "warn")
            else:
                self._abort("识别文本发生大幅改写，已停止以保护输入内容", "warn")
            return
        if not self._confirm_position():
            self._position_lost()
            return
        self._hotkeys.begin_injection()
        try:
            if self._target.relative_caret:
                if not self._relative_edit(plan.backspaces, plan.text):
                    self._position_lost()
                    return
            else:
                # One physical backspace can consume an entire grapheme. Check each
                # result before sending another key, including the replacement text.
                for char in reversed(self._inserted[-plan.backspaces:] if plan.backspaces else ""):
                    if self._target.insertion_index is None:
                        self._position_lost()
                        return
                    self._expected -= self._target.units(char)
                    if self._expected < self._target.insertion_index:
                        self._position_lost()
                        return
                    self.input.delete_backward(1)
                    if not self._confirm_position():
                        self._position_lost()
                        return
                if plan.text:
                    self.input.type_text(plan.text)
                    if self._target.insertion_index is not None:
                        self._expected += self._target.units(plan.text)
                    if not self._confirm_position(after_write=True):
                        self._position_lost()
                        return
        except Exception as exc:
            logger.warning("input_injection_failed type=%s", type(exc).__name__)
            if self.state == FINALIZING:
                self._block_final_writes("写入失败，请从主窗口复制结果。", "warn")
            else:
                self._abort("写入输入框失败，已停止听写", "error")
            return
        finally:
            self._hotkeys.end_injection()
        self._inserted = desired
        self._metrics["insertions"] = int(self._metrics.get("insertions", 0)) + 1
        self._metrics["backspaces"] = int(self._metrics.get("backspaces", 0)) + plan.backspaces
        self._metrics["characters"] = len(desired)


    def _maybe_finalize(self) -> None:
        if self.state != FINALIZING or self._transcript is None or not self._final_event_received:
            return
        if not self._llm_active() or self._transcript.final_complete:
            self._finish_now()

    def _block_final_writes(self, message: str, kind: str = "info") -> None:
        if self.state != FINALIZING or self._writes_blocked:
            return
        self._writes_blocked = True
        self._metrics["final_writes_blocked"] = True
        logger.info("final_writes_blocked generation=%s", self._generation)
        self.notice.emit(message, kind)

    def _abort(self, reason: str, kind: str = "info") -> None:
        if self.state == IDLE:
            return
        logger.info("dictation_aborted generation=%s kind=%s", self._generation, kind)
        self._frozen = True
        self._generation += 1
        if self._cancel_event is not None:
            self._cancel_event.set()
        self._detach_capture()
        self._pending_future = None
        self._pending_request = None
        self._set_state(IDLE)
        self._apply_pending_bindings()
        self.notice.emit(reason, kind)

    def _finish_now(self) -> None:
        if self.state == IDLE:
            return
        self._apply_desired(terminal=True)
        now = time.monotonic()
        if self._stop_requested_at is not None:
            self._metrics["total_after_stop_ms"] = (now - self._stop_requested_at) * 1000.0
        self._metrics["finished_at"] = time.time()
        if self._transcript is not None:
            self._metrics["recognized_chars"] = len(self._transcript.display)
            self._metrics["text"] = self._transcript.display  # memory only; never logged
        self._frozen = True
        self._generation += 1
        if self._cancel_event is not None:
            self._cancel_event.set()
        self._detach_capture()
        self._pending_future = None
        self._pending_request = None
        self._set_state(IDLE)
        self._apply_pending_bindings()
        summary = dict(self._metrics)
        summary.pop("text", None)  # session summary is safe to log or display
        self.session_finished.emit(summary)
        logger.info(
            "dictation_finished generation=%s chars=%s partials=%s stop_ms=%s attempts=%s applied=%s",
            summary.get("generation"), summary.get("recognized_chars"),
            summary.get("partial_updates"), round(float(summary.get("total_after_stop_ms") or 0)),
            summary.get("correction_attempts"), summary.get("corrections_applied"),
        )

    def _set_state(self, state: str) -> None:
        if state == self.state:
            return
        self.state = state
        self._hotkeys.set_session_active(state != IDLE)
        self.state_changed.emit(state)

    def shutdown(self) -> None:
        self._timer.stop()
        if self.state != IDLE:
            self._abort("应用正在退出", "info")
        try:
            self._hotkeys.stop()
        except Exception:
            pass
        self._executor.shutdown(wait=False, cancel_futures=True)


def _now_seconds(now: float) -> float:
    return now
