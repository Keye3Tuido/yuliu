"""Windows global hotkeys driven by the OS hotkey message queue.

RegisterHotKey is serviced by the system for every foreground application and
does not require a low-level keyboard hook. That matters because Windows UIPI
does not deliver hooked input from an elevated foreground window to a
normal-integrity process. The message loop runs on its own daemon thread; hotkey
callbacks are invoked on that thread, like the pynput callbacks used elsewhere.

Hold-to-talk has no key-up message from RegisterHotKey. For ordinary windows
we poll the key state; if UIPI hides that state, keyboard auto-repeat messages
act as a heartbeat and a silence window marks the release. This keeps F8
presses visible even when the focused app is elevated, without an admin hook.
"""
from __future__ import annotations

import ctypes
import logging
import sys
import threading
import time
from dataclasses import dataclass
from typing import Callable

logger = logging.getLogger("yuliu")

WM_QUIT = 0x0012
WM_HOTKEY = 0x0312
WM_TIMER = 0x0113
HOTKEY_ID_TOGGLE = 0x5941
HOTKEY_ID_HOLD = 0x5942
TIMER_ID = 0x5943
TIMER_INTERVAL_MS = 15
ERROR_HOTKEY_ALREADY_REGISTERED = 1409

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000

SPI_GETKEYBOARDSPEED = 0x000A
SPI_GETKEYBOARDDELAY = 0x0016
VK_CONTROL = 0x11
VK_MENU = 0x12
VK_SHIFT = 0x10
VK_LWIN = 0x5B
VK_CAPITAL = 0x14

_MODIFIER_FLAGS = {"ctrl": MOD_CONTROL, "alt": MOD_ALT, "shift": MOD_SHIFT, "cmd": MOD_WIN}
_SPECIAL_VK = {
    "space": 0x20, "enter": 0x0D, "tab": 0x09, "esc": 0x1B,
    "caps_lock": VK_CAPITAL, "ctrl": VK_CONTROL, "alt": VK_MENU,
    "shift": VK_SHIFT, "cmd": VK_LWIN,
}
_RELEASE_MARGIN_SECONDS = 0.18
_RELEASE_COOLDOWN_SECONDS = 0.06


def keyboard_repeat_timing(delay_setting: int, speed_setting: int) -> tuple[float, float]:
    """Map Windows keyboard settings to (initial delay, repeat period) seconds.

    SPI_GETKEYBOARDDELAY is 0..3 for 250/500/750/1000 ms. The repeat speed
    range is 0..31 for roughly 2.5..30 characters per second.
    """
    delay_setting = max(0, min(3, int(delay_setting)))
    speed_setting = max(0, min(31, int(speed_setting)))
    delay = 0.25 * (delay_setting + 1)
    rate = 2.5 + speed_setting * (30.0 - 2.5) / 31.0
    return delay, 1.0 / rate


def token_vk(token: str) -> int | None:
    """Return the virtual-key code for a Yuliu key token."""
    if len(token) == 1 and token.isascii() and token.isalnum():
        return ord(token.upper())
    if token in _SPECIAL_VK:
        return _SPECIAL_VK[token]
    if token.startswith("f") and token[1:].isdigit() and 1 <= int(token[1:]) <= 24:
        return 0x70 + int(token[1:]) - 1
    return None


@dataclass
class HoldReleaseTracker:
    """Decide when a registered hold key has been released.

    The tracker is deliberately pure so the different Windows visibility cases
    can be tested without a real keyboard hook or elevated window.
    """

    delay_s: float = 0.5
    period_s: float = 0.033
    margin_s: float = _RELEASE_MARGIN_SECONDS
    cooldown_s: float = _RELEASE_COOLDOWN_SECONDS
    active: bool = False
    saw_key_down: bool = False
    deadline: float = 0.0
    cooldown_until: float = 0.0

    def press(self, now: float, key_is_down: bool) -> bool:
        """Consume one WM_HOTKEY for the hold key; True starts a new hold."""
        if now < self.cooldown_until:
            return False
        if self.active:
            # An auto-repeat message means the key is still held. If UIPI hides
            # GetAsyncKeyState, this heartbeat is the only release signal.
            self.saw_key_down = self.saw_key_down or bool(key_is_down)
            self.deadline = now + self.period_s + self.margin_s
            return False
        self.active = True
        self.saw_key_down = bool(key_is_down)
        self.deadline = now + self.delay_s + self.period_s + self.margin_s
        return True

    def poll(self, now: float, key_is_down: bool) -> bool:
        """Return True exactly once when the current hold ends."""
        if not self.active:
            return False
        if key_is_down:
            self.saw_key_down = True
            return False
        if self.saw_key_down:
            # We have previously seen this key down through GetAsyncKeyState,
            # so a zero now is a real release (even with auto-repeat disabled).
            return self._release(now)
        if now >= self.deadline:
            # GetAsyncKeyState stayed hidden (typical for an elevated target),
            # so no repeat heartbeat arrived for a full release window.
            return self._release(now)
        return False

    def release_early(self, now: float) -> bool:
        """Finish a hold reported by the fallback listener, if still active."""
        if not self.active:
            return False
        return self._release(now)

    def _release(self, now: float) -> bool:
        self.active = False
        self.saw_key_down = False
        self.deadline = 0.0
        self.cooldown_until = now + self.cooldown_s
        return True


@dataclass(frozen=True)
class _Binding:
    kind: str
    hotkey_id: int
    modifiers: int
    vk: int
    keys: tuple[str, ...]


if sys.platform == "win32":
    from ctypes import wintypes

    _user32 = ctypes.WinDLL("user32", use_last_error=True)
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
    _user32.RegisterHotKey.restype = wintypes.BOOL
    _user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
    _user32.UnregisterHotKey.restype = wintypes.BOOL
    _user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
    _user32.GetMessageW.restype = ctypes.c_int
    _user32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
    _user32.DispatchMessageW.restype = ctypes.c_ssize_t
    _user32.PeekMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT, wintypes.UINT]
    _user32.PeekMessageW.restype = wintypes.BOOL
    _user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    _user32.PostThreadMessageW.restype = wintypes.BOOL
    _TIMERPROC = ctypes.WINFUNCTYPE(
        None, wintypes.HWND, wintypes.UINT, ctypes.c_size_t, wintypes.DWORD
    )
    _user32.SetTimer.argtypes = [wintypes.HWND, ctypes.c_size_t, wintypes.UINT, _TIMERPROC]
    _user32.SetTimer.restype = ctypes.c_size_t
    _user32.KillTimer.argtypes = [wintypes.HWND, ctypes.c_size_t]
    _user32.KillTimer.restype = wintypes.BOOL
    _user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
    _user32.GetAsyncKeyState.restype = ctypes.c_short
    _user32.SystemParametersInfoW.argtypes = [wintypes.UINT, wintypes.UINT, ctypes.c_void_p, wintypes.UINT]
    _user32.SystemParametersInfoW.restype = wintypes.BOOL
    _kernel32.GetCurrentThreadId.argtypes = []
    _kernel32.GetCurrentThreadId.restype = wintypes.DWORD
else:  # pragma: no cover - the module is imported lazily on Windows only
    _user32 = None
    _kernel32 = None


def _key_is_down(vk: int) -> bool:
    try:
        return bool(int(_user32.GetAsyncKeyState(int(vk))) & 0x8000)
    except Exception:
        return False


def _system_repeat_timing() -> tuple[float, float]:
    delay_setting = 1
    speed_setting = 31
    try:
        delay = wintypes.DWORD()
        speed = wintypes.DWORD()
        if _user32.SystemParametersInfoW(SPI_GETKEYBOARDDELAY, 0, ctypes.byref(delay), 0):
            delay_setting = int(delay.value)
        if _user32.SystemParametersInfoW(SPI_GETKEYBOARDSPEED, 0, ctypes.byref(speed), 0):
            speed_setting = int(speed.value)
    except Exception:
        pass
    return keyboard_repeat_timing(delay_setting, speed_setting)


def _build_bindings(toggle_tokens: tuple[str, ...], hold_tokens: tuple[str, ...] | None) -> list[_Binding]:
    bindings: list[_Binding] = []
    toggle_vk = token_vk(toggle_tokens[-1])
    if toggle_vk is None:
        raise ValueError("Unsupported toggle key")
    toggle_modifiers = 0
    for token in toggle_tokens[:-1]:
        toggle_modifiers |= _MODIFIER_FLAGS.get(token, 0)
    bindings.append(_Binding("toggle", HOTKEY_ID_TOGGLE, toggle_modifiers | MOD_NOREPEAT,
                             toggle_vk, tuple(toggle_tokens)))
    if hold_tokens:
        hold_vk = token_vk(hold_tokens[0])
        if hold_vk is None:
            raise ValueError("Unsupported hold key")
        # Deliberately leave out MOD_NOREPEAT: repeat messages are the
        # fallback heartbeat that lets a normal-integrity process observe a
        # hold ending over an elevated window.
        bindings.append(_Binding("hold", HOTKEY_ID_HOLD, 0, hold_vk, tuple(hold_tokens)))
    return bindings


class WindowsHotkeyListener:
    """Own a thread that registers and delivers Windows global hotkeys."""

    def __init__(
        self,
        toggle_tokens: tuple[str, ...],
        hold_tokens: tuple[str, ...] | None,
        *,
        on_toggle: Callable[[], None],
        on_hold_start: Callable[[], None],
        on_hold_release: Callable[[], None],
    ) -> None:
        self._toggle_tokens = tuple(toggle_tokens)
        self._hold_tokens = tuple(hold_tokens) if hold_tokens else None
        self._on_toggle = on_toggle
        self._on_hold_start = on_hold_start
        self._on_hold_release = on_hold_release
        self._thread: threading.Thread | None = None
        self._thread_id = 0
        self._ready: threading.Event | None = None
        self._lock = threading.Lock()
        self._hold = HoldReleaseTracker()
        self._hold_vk: int | None = None
        self._bindings: list[_Binding] = []
        self.last_error = ""
        if sys.platform != "win32":
            self.last_error = "Windows global hotkeys are only available on Windows"

    @property
    def running(self) -> bool:
        return bool(self._thread is not None and self._thread.is_alive())

    def start(self) -> bool:
        if self.running:
            return True
        if sys.platform != "win32":
            return False
        self.last_error = ""
        try:
            self._bindings = _build_bindings(self._toggle_tokens, self._hold_tokens)
        except Exception as exc:
            self.last_error = "无法解析全局快捷键：" + str(exc)
            return False
        self._hold_vk = self._bindings[1].vk if len(self._bindings) > 1 else None
        with self._lock:
            self._hold = HoldReleaseTracker()
        self._ready = threading.Event()
        self._thread = threading.Thread(
            target=self._run, name="yuliu-windows-hotkeys", daemon=True
        )
        self._thread.start()
        if not self._ready.wait(2.0):
            self.last_error = "Windows 全局快捷键线程未在预期时间就绪"
            return False
        if self.last_error:
            self._thread.join(timeout=0.5)
            self._thread = None
            return False
        return True

    def stop(self) -> None:
        thread = self._thread
        if thread is None:
            return
        try:
            if self._thread_id:
                _user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
        except Exception:
            pass
        thread.join(timeout=1.0)
        if thread.is_alive():
            logger.warning("windows_hotkeys_thread_stop_timeout")
        self._thread = None
        with self._lock:
            self._hold = HoldReleaseTracker()

    def release_early(self, kind: str = "hold") -> None:
        """Use a pynput release, when available, to end a hold immediately."""
        if kind != "hold":
            return
        with self._lock:
            should_release = self._hold.release_early(time.monotonic())
        if should_release:
            self._invoke(self._on_hold_release)

    # -- worker thread ----------------------------------------------------
    def _run(self) -> None:
        registered: list[int] = []
        timer = 0
        try:
            self._thread_id = int(_kernel32.GetCurrentThreadId())
            # Create this thread's message queue before publishing the id.
            peek = wintypes.MSG()
            _user32.PeekMessageW(ctypes.byref(peek), None, 0, 0, 0)
            for binding in self._bindings:
                if not _user32.RegisterHotKey(None, binding.hotkey_id, binding.modifiers, binding.vk):
                    error = ctypes.get_last_error()
                    label = "切换快捷键" if binding.kind == "toggle" else "长按说话键"
                    reason = "已被其他程序注册" if error == ERROR_HOTKEY_ALREADY_REGISTERED else f"Windows 错误 {error}"
                    self.last_error = f"{label}注册失败：{reason}。"
                    self._ready.set()
                    return
                registered.append(binding.hotkey_id)
            delay, period = _system_repeat_timing()
            with self._lock:
                self._hold.delay_s = delay
                self._hold.period_s = period
            # A thread timer with no HWND needs an explicit callback; passing
            # NULL here silently creates no notification at all.
            timer_proc = _TIMERPROC(lambda *_args: self._check_hold(time.monotonic()))
            timer = int(_user32.SetTimer(None, TIMER_ID, TIMER_INTERVAL_MS, timer_proc))
            if not timer:
                self.last_error = f"Windows 全局快捷键计时器启动失败（错误 {ctypes.get_last_error()}）。"
                self._ready.set()
                return
            self._ready.set()
            msg = wintypes.MSG()
            while True:
                result = int(_user32.GetMessageW(ctypes.byref(msg), None, 0, 0))
                if result <= 0:
                    break
                if msg.message == WM_HOTKEY:
                    self._handle_hotkey(int(msg.wParam))
                # Timer callbacks for a thread timer are dispatched through
                # the special WM_TIMER message; ignoring it leaves SetTimer
                # registered but the callback is never invoked.
                _user32.DispatchMessageW(ctypes.byref(msg))
        except Exception as exc:
            if self._ready is not None and not self._ready.is_set():
                self.last_error = f"Windows 全局快捷键启动失败：{type(exc).__name__}"
        finally:
            try:
                if timer:
                    _user32.KillTimer(None, timer)
                for hotkey_id in registered:
                    _user32.UnregisterHotKey(None, hotkey_id)
            except Exception:
                pass
            if self._ready is not None and not self._ready.is_set():
                if not self.last_error:
                    self.last_error = "Windows 全局快捷键启动失败"
                self._ready.set()

    def _handle_hotkey(self, hotkey_id: int) -> None:
        binding = next((item for item in self._bindings if item.hotkey_id == hotkey_id), None)
        if binding is None:
            return
        if binding.kind == "toggle":
            # MOD_NOREPEAT gives exactly one message per physical press, so this
            # path also covers elevated foreground windows without a key-up hook.
            self._invoke(self._on_toggle)
            return
        now = time.monotonic()
        key_down = _key_is_down(binding.vk)
        with self._lock:
            start = self._hold.press(now, key_down)
        if start:
            self._invoke(self._on_hold_start)

    def _check_hold(self, now: float) -> None:
        if self._hold_vk is None:
            return
        key_down = _key_is_down(self._hold_vk)
        with self._lock:
            release = self._hold.poll(now, key_down)
        if release:
            self._invoke(self._on_hold_release)

    @staticmethod
    def _invoke(callback: Callable[[], None]) -> None:
        try:
            callback()
        except Exception as exc:
            logger.warning("windows_hotkey_callback_failed type=%s", type(exc).__name__)
