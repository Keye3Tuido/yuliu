"""macOS AX position metadata, without inspecting any real UI or text."""
import pytest

from yuliu.system.macos import MacInput


@pytest.mark.parametrize("during", [True, False])
def test_mac_stop_during_or_after_dictation_write(during):
    ns = pytest.importorskip("AppKit")
    q = pytest.importorskip("Quartz")
    from yuliu.hotkeys import HotkeyManager
    from yuliu.system.macos import MacHotkeys

    mgr = HotkeyManager("shift+cmd+space")
    mgr.set_session_active(True)
    seen = []
    mgr.toggle.connect(lambda: seen.append("toggle"))
    mgr.user_activity.connect(lambda: seen.append("edit"))
    listener = MacHotkeys(mgr._handle_press, mgr._handle_release, mgr._on_click, pytest.fail)
    listener.ns, listener.quartz = ns, q
    listener.mouse_mask = 0
    listener.modifiers = {"cmd": ns.NSEventModifierFlagCommand, "shift": ns.NSEventModifierFlagShift}

    def send(code, down, physical=False):
        event = q.CGEventCreateKeyboardEvent(None, code, down)
        q.CGEventSetFlags(event, 0)
        if physical:
            q.CGEventSetIntegerValueField(event, q.kCGEventSourceUnixProcessID, 0)
            q.CGEventSetFlags(event, q.kCGEventFlagMaskCommand | q.kCGEventFlagMaskShift)
        listener._dispatch(ns.NSEvent.eventWithCGEvent_(event))

    mgr.begin_injection()
    if not during:
        mgr.end_injection()
    send(49, True, physical=True)
    send(0, True)  # Our Unicode and backspace events must not release modifiers.
    send(0, False)
    send(51, True)
    send(51, False)
    send(49, True, physical=True)
    send(49, False, physical=True)
    assert seen == ["toggle"]
    if during:
        mgr.end_injection()
    send(49, True, physical=True)
    assert seen == ["toggle", "toggle"]

class FakeAX:
    kAXValueCFRangeType = 4
    kAXValueCGRectType = 3

    def __init__(self, selected):
        self.attrs = {"AXRole": "AXTextArea", "AXEnabled": True, "AXSelectedTextRange": selected}
        self.reads = []
        self.element = object()

    def AXIsProcessTrusted(self):
        return True

    def AXUIElementCreateSystemWide(self):
        return self

    def AXUIElementCopyAttributeValue(self, element, name, out):
        self.reads.append(name)
        if name == "AXFocusedUIElement":
            return 0, self.element
        return 0, self.attrs.get(name)

    def AXUIElementCopyParameterizedAttributeValue(self, element, name, value, out):
        self.reads.append(name)
        assert name == "AXBoundsForRange" and value is self.attrs["AXSelectedTextRange"]
        return 0, ((41, 59), (0, 22))

    def AXValueGetValue(self, value, kind, out):
        return kind in (3, 4), value

    def CFEqual(self, a, b):
        return a == b


def adapter(selected):
    mac = MacInput()
    mac._as = FakeAX(selected)
    return mac


@pytest.mark.parametrize("box", [((0, 0), (0, 18)), ((900, 300), (0, 20)), ((-600, 250), (0, 0))])
def test_invalid_range_uses_editor_on_left_display(box):
    mac = adapter((0, 0))
    ax = mac._as
    ax.kAXValueCGPointType, ax.kAXValueCGSizeType = 5, 6
    ax.AXValueGetValue = lambda value, kind, out: (True, value)
    ax.attrs.update(AXPosition=(-690, 200), AXSize=(380, 80))
    ax.AXUIElementCopyParameterizedAttributeValue = lambda *_: (0, box)
    assert mac.get_caret().anchor == (-682, 256)


def test_stale_range_uses_adjacent_glyph_without_changing_selection():
    mac = adapter((7, 0))
    ax = mac._as
    ax.AXValueCreate = lambda kind, value: value
    ax.AXUIElementCopyParameterizedAttributeValue = lambda el, name, r, out: (
        0, ((120, 180) if r == (6, 1) else (0, 0), (0, 16)))
    info = mac.get_caret()
    assert info.anchor == (120, 180) and info.selection == (7, 7)


@pytest.mark.parametrize("claims_writable", [False, True])
def test_text_is_unicode_without_ax_insert(monkeypatch, claims_writable):
    q = pytest.importorskip("Quartz")
    mac = adapter((2, 0))
    mac._quartz = q
    assert mac.get_caret().editable
    writes = []
    mac._as.AXUIElementIsAttributeSettable = lambda *args: (0, claims_writable)
    # Simulate Electron returning success without changing the document.
    mac._as.AXUIElementSetAttributeValue = lambda *args: writes.append(args) or 0
    sent, flags = [], []
    def capture(tap, event):
        if q.CGEventGetType(event) == q.kCGEventKeyDown:
            sent.append(q.CGEventKeyboardGetUnicodeString(event, 32, None, None)[1])
            flags.append(q.CGEventGetFlags(event))
    monkeypatch.setattr(q, "CGEventPost", capture)
    mac.type_text("Hello World，测试😀")
    assert "".join(sent) == "Hello World，测试😀"
    assert flags and not any(flags) and not writes


def test_text_marker_bounds_survive_feishu_zero_range():
    mac = adapter((406, 0))
    ax = mac._as
    ax.attrs.update(AXPosition=((1069, 111)), AXSize=((820, 1089)),
                    AXSelectedTextMarkerRange=object())
    ax.AXValueGetValue = lambda value, kind, out: (True, value)
    def bounds(el, name, value, out):
        assert el is ax.element
        if name == "AXBoundsForRange":
            return 0, ((0, 1169), (0, 0))
        assert name == "AXBoundsForTextMarkerRange" and value is ax.attrs["AXSelectedTextMarkerRange"]
        return 0, ((1119, 639), (0, 17))
    ax.AXUIElementCopyParameterizedAttributeValue = bounds
    info = mac.get_caret()
    assert info.editable and info.anchor == (1119, 639) and info.height == 17
    assert info.selection == (406, 406)


def test_ax_caret_selection_and_focus_are_independent():
    mac = adapter((0, 0))
    first = mac.get_caret()
    assert first.editable and first.selection == (0, 0) and first.anchor == (41, 59)
    assert mac._as.reads.count("AXSelectedTextRange") == 1
    mac._as.attrs.update(AXSelectedTextRange=(3, 2), AXSelectedTextRanges=[(3, 2)])
    moved = mac.get_caret()
    assert moved.selection is None and moved.append_only and moved.token == first.token
    assert mac.still_same(first)
    mac._as.element = object()
    assert not mac.still_same(first)
    assert set(mac._as.reads) <= {"AXRole", "AXSubrole", "AXEnabled", "AXFocusedUIElement",
                                  "AXPosition", "AXSize", "AXNumberOfCharacters",
                                  "AXSelectedTextRange", "AXSelectedTextRanges", "AXBoundsForRange"}


@pytest.mark.parametrize("value", [None, (-1, 0), (0, -1), (2**63 - 1, 0), (2**63 - 3, 4),
                                   (True, 1), (1, 2.0), ("3", 0), (), (2,), (2, 3, 4), object()])
def test_invalid_range_never_uses_coordinates(value):
    info = adapter(value).get_caret()
    assert info.editable and info.selection is None


@pytest.mark.parametrize("ranges", [[], [(2, 0), (4, 0)], [(4, 0)]])
def test_multiple_or_inconsistent_selections(ranges):
    mac = adapter((2, 0))
    mac._as.attrs["AXSelectedTextRanges"] = ranges
    assert mac.get_caret().selection is None


def test_mac_plural_range_without_primary_supports_revisions():
    mac = adapter(None)
    mac._as.attrs["AXSelectedTextRanges"] = [(13, 0)]
    assert mac.get_caret().insertion_index == 13
    mac._as.attrs["AXSelectedTextRanges"] = [(13, 0), (15, 0)]
    assert mac.get_caret().insertion_index is None


def test_range_object_and_missing_visual_anchor():
    class Range:
        location = 4
        length = 0

    mac = adapter(Range())
    mac._as.AXUIElementCopyParameterizedAttributeValue = lambda *_: (-1, None)
    info = mac.get_caret()
    assert info.editable and info.selection == (4, 4)


def test_failed_decode_does_not_trust_out_parameter():
    mac = adapter((7, 0))
    mac._as.AXValueGetValue = lambda *_: (False, (7, 0))
    assert mac.get_caret().selection is None


def test_secure_input_does_not_query_selection():
    mac = adapter((2, 0))
    mac._as.attrs["AXSubrole"] = "AXSecureTextField"
    info = mac.get_caret()
    assert info.secure and not info.editable and info.selection is None
    assert "AXSelectedTextRange" not in mac._as.reads


def test_real_pyobjc_cf_range_without_accessing_a_window():
    ax = pytest.importorskip("ApplicationServices")
    selected = ax.AXValueCreate(ax.kAXValueCFRangeType, (13, 2))
    mac = adapter(selected)
    mac._as.AXValueGetValue = ax.AXValueGetValue
    assert mac._selection(mac._as, mac._as.element, selected) == (13, 15)
    info = mac.get_caret()
    assert info.editable and info.append_only and info.selection is None
    mac._as.attrs["AXSelectedTextRange"] = ax.AXValueCreate(ax.kAXValueCGPointType, (13, 2))
    assert mac.get_caret().selection is None
