"""macOS AX position metadata, without inspecting any real UI or text."""
import pytest

from yuliu.system.macos import MacInput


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


def test_ax_caret_selection_and_focus_are_independent():
    mac = adapter((0, 0))
    first = mac.get_caret()
    assert first.editable and first.selection == (0, 0) and first.anchor == (41, 59)
    assert mac._as.reads.count("AXSelectedTextRange") == 1
    mac._as.attrs.update(AXSelectedTextRange=(3, 2), AXSelectedTextRanges=[(3, 2)])
    moved = mac.get_caret()
    assert moved.selection == (3, 5) and moved.token == first.token
    assert mac.still_same(first)
    mac._as.element = object()
    assert not mac.still_same(first)
    assert set(mac._as.reads) <= {"AXRole", "AXSubrole", "AXEnabled", "AXFocusedUIElement",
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
    assert mac.get_caret().selection == (13, 15)
    mac._as.attrs["AXSelectedTextRange"] = ax.AXValueCreate(ax.kAXValueCGPointType, (13, 2))
    assert mac.get_caret().selection is None
