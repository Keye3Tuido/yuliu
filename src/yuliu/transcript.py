"""Incremental transcript state, fast cleanup and guarded AI edits.

The state owns only text produced by the current dictation session. ASR results
can revise their unstable tail; AI correction sees only a confirmed raw range
and may replace it only through acceptance checks performed by the caller.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from difflib import SequenceMatcher

CJK = r"\u3400-\u9fff"
CJK_PUNCT = "，。！？；：、（）【】《》“”‘’…—"
_CN_PUNCT_CLASS = re.escape(CJK_PUNCT)
_FILLER_START = re.compile(r"^(?:(?:嗯+|呃+|额+)[，,、。．.\s]*)+")
_FILLER_BETWEEN = re.compile(r"([，。！？；：、])(?:嗯+|呃+|额+)([，。！？；：、])")
_FILLER_END = re.compile(r"[，,、]?\s*(?:嗯+|呃+|额+)\s*$")
_FENCE = chr(96) * 3


def _strip_fillers(text: str) -> str:
    text = _FILLER_START.sub("", text)
    text = _FILLER_BETWEEN.sub(lambda m: m.group(1), text)
    text = _FILLER_END.sub("", text)
    return text


def normalize_fragment(text: str, *, strip: bool = True) -> str:
    """Apply only fast, deterministic typographic cleanup.

    It intentionally does not guess homophones or rewrite wording. That work
    belongs to the local model and its edit guard.
    """
    text = text.replace("\r", " ").replace("\n", " ").replace("\t", " ")
    text = re.sub(r"\s+", " ", text)
    # Chinese punctuation does not need surrounding spaces.
    text = re.sub(r"\s+([" + _CN_PUNCT_CLASS + r"])", r"\1", text)
    text = re.sub(r"([" + _CN_PUNCT_CLASS + r"])\s+", r"\1", text)
    text = re.sub(r"([（《【“‘])\s+", r"\1", text)
    # The model often puts spaces between Chinese characters.
    text = re.sub(r"(?<=[" + CJK + r"])\s+(?=[" + CJK + r"])", "", text)
    text = _strip_fillers(text)
    # Common spoken repetitions. Deliberately limited to function words;
    # lexical reduplication such as 看看 / 常常 is left unchanged.
    words = "我们|你们|他们|这个|那个|就是|然后|所以|但是|因为|可以|其实|的话|一个"
    text = re.sub(r"(?P<w>" + words + r")(?:[，,\s]*(?P=w))+", lambda m: m.group("w"), text)
    text = re.sub(r"(我|你|他|她|它|是|的|了)(?:[，,\s]*\1)+", lambda m: m.group(1), text)
    text = re.sub(r"([，。！？；：、])\1+", r"\1", text)
    # After the replacements, an interjection can become exposed again.
    text = _strip_fillers(text)
    text = re.sub(r"\s+", " ", text)
    return text.strip() if strip else text


def _is_ascii_letter(ch: str) -> bool:
    return ch.isascii() and ch.isalpha()


def _is_ascii_alnum(ch: str) -> bool:
    return ch.isascii() and ch.isalnum()


def join_text(left: str, right: str) -> str:
    """Join two already-normalised fragments without inventing words."""
    if not left:
        return right
    if not right:
        return left
    # A Chinese punctuation mark at the join owns its spacing; do not leave a
    # stray space after it just because the raw tail started on a chunk edge.
    if left[-1] in CJK_PUNCT:
        return left + right.lstrip()
    if right[0] in CJK_PUNCT:
        return left.rstrip() + right
    if left[-1].isspace() or right[0].isspace():
        return left + right
    a, b = left[-1], right[0]
    cjk_han = lambda c: "\u3400" <= c <= "\u9fff"
    if (_is_ascii_letter(a) and cjk_han(b)) or (cjk_han(a) and _is_ascii_letter(b)):
        return left + " " + right
    if _is_ascii_alnum(a) and _is_ascii_alnum(b):
        return left + " " + right
    return left + right


_MODEL_LABEL = re.compile(r"^(?:修正后|修正结果|改写后|输出|答案|corrected|output)\s*[:：]\s*", re.I)


def clean_model_output(value: str) -> str:
    """Remove typical wrapper noise without trusting or parsing the model."""
    if not isinstance(value, str):
        return ""
    value = value.replace("\r", "\n").strip()
    if "</think>" in value:
        value = value.rsplit("</think>", 1)[1].strip()
    if value.startswith(_FENCE):
        value = re.sub(r"^" + _FENCE + r"[^\n]*\n?", "", value)
        value = re.sub(r"\n?" + _FENCE + r"$", "", value).strip()
    value = _MODEL_LABEL.sub("", value).strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'“”‘’「」":
        if value[0] in "“‘「":
            value = value[1:-1].strip()
        elif value[0] in "\"'":
            value = value[1:-1].strip()
    # The UI inserts text; never allow a model result to add newlines.
    value = re.sub(r"\s*\n+\s*", " ", value).strip()
    return normalize_fragment(value)


def correction_allowed(raw: str, candidate: str) -> tuple[bool, str]:
    """Conservative edit budget for a model-proposed replacement fragment."""
    raw = normalize_fragment(raw)
    candidate = normalize_fragment(candidate)
    if not raw or not candidate:
        return False, "empty"
    if "\n" in candidate or "\r" in candidate or "\t" in candidate:
        return False, "control_character"
    if len(raw) <= 1 and candidate != raw:
        return False, "too_short"
    if len(candidate) > len(raw) * 1.6 + 8:
        return False, "grew_too_much"
    if len(raw) - len(candidate) > len(raw) * 0.4 + 4:
        return False, "shrunk_too_much"
    for phrase in ("作为AI", "作为 AI", "抱歉，我", "无法完成", "以下是修正", "希望这对你"):
        if phrase in candidate and phrase not in raw:
            return False, "assistant_text"
    if candidate == raw:
        return True, "unchanged"
    ratio = SequenceMatcher(None, raw, candidate).ratio()
    if ratio < 0.62:
        return False, "low_similarity"
    matcher = SequenceMatcher(None, raw, candidate)
    changed = sum(max(i2 - i1, j2 - j1) for tag, i1, i2, j1, j2 in matcher.get_opcodes() if tag != "equal")
    budget = max(3, min(32, math.ceil(len(raw) * 0.34) + 1))
    if changed > budget:
        return False, "edit_budget"
    return True, "ok"


@dataclass
class CorrectionRequest:
    id: int
    generation: int
    raw_start: int
    raw_end: int
    fragment: str
    context: str
    final: bool
    created_at: float
    cleanup_prompt: str = ""
    translation_target: str = ""


@dataclass
class CorrectionOutcome:
    request_id: int
    generation: int
    candidate: str
    accepted: bool
    reason: str
    latency_ms: float
    model_used: bool = True
    fallback_error: str = ""


class TranscriptState:
    """Pure state machine for a single dictation session.

    corrected is the model/fast-normalised text for raw[0:corrected_len].
    Everything after corrected_len is displayed via fast normalisation and can
    still be replaced by newer ASR results.
    """

    def __init__(self, *, stable_hold_ms: int = 180, min_correction_chars: int = 6,
                 context_chars: int = 80, cleanup_prompt: str = "", translation_target: str = ""):
        self.stable_hold_ms = stable_hold_ms
        self.min_correction_chars = min_correction_chars
        self.context_chars = context_chars
        self._cleanup_prompt = cleanup_prompt
        self._translation_target = translation_target
        self.raw = ""
        self.stable_len = 0
        self.corrected_len = 0
        self.corrected = ""
        self.in_flight: CorrectionRequest | None = None
        self._final_mode = False
        self._last_raw = ""
        self._changed_at = 0.0
        self._next_id = 1
        self._last_request_at = 0.0

    # -- ASR updates -----------------------------------------------------
    def update_raw(self, text: str, now: float) -> bool:
        text = text or ""
        if text == self.raw:
            return False
        old = self.raw
        common = 0
        limit = min(len(old), len(text))
        while common < limit and old[common] == text[common]:
            common += 1
        if common < self.corrected_len:
            # An ASR revision touched text already rewritten by the model.
            # Mapping through an arbitrary AI edit is unsafe; re-earn the
            # prefix and correct it again.
            self.corrected_len = 0
            self.corrected = ""
            self.stable_len = 0
            self.in_flight = None
        else:
            if self.stable_len > common:
                self.stable_len = max(self.corrected_len, common)
            if self.in_flight is not None and self.in_flight.raw_end > common:
                self.in_flight = None
        self.raw = text
        self._last_raw = text
        self._changed_at = now
        return True

    def tick(self, now: float) -> bool:
        """Promote a prefix that has stayed unchanged for the hold window."""
        if not self.raw:
            return False
        if self._last_raw != self.raw:
            self._last_raw = self.raw
            self._changed_at = now
            return False
        if (now - self._changed_at) * 1000.0 < self.stable_hold_ms:
            return False
        candidate = len(self.raw)
        # Do not hand an incomplete Latin word to the proofreader.
        match = re.search(r"[A-Za-z0-9_]+$", self.raw)
        if match and not self._final_mode:
            candidate = match.start()
        if candidate <= self.stable_len:
            return False
        self.stable_len = candidate
        return True

    def mark_final(self) -> None:
        self._final_mode = True
        self.stable_len = len(self.raw)

    @property
    def final_mode(self) -> bool:
        return self._final_mode

    @property
    def final_complete(self) -> bool:
        return self._final_mode and self.in_flight is None and self.corrected_len >= self.stable_len

    # -- correction requests --------------------------------------------
    def next_request(self, generation: int, now: float, *, final: bool = False) -> CorrectionRequest | None:
        if self.in_flight is not None or (not final and (self._cleanup_prompt or self._translation_target)):
            return None
        if final:
            self.mark_final()
        if self.stable_len <= self.corrected_len:
            return None
        raw_piece = self.raw[self.corrected_len:self.stable_len]
        raw_end = self.stable_len
        if not final:
            # Prefer a real phrase boundary inside the stable prefix instead of
            # letting the minimum-length shortcut split a phrase in the middle.
            punct_positions = [i for i, ch in enumerate(raw_piece) if ch in "，。！？；：、,.!?;:"]
            if punct_positions and punct_positions[-1] > 0:
                raw_end = self.corrected_len + punct_positions[-1] + 1
            else:
                prepared_try = normalize_fragment(raw_piece, strip=True)
                nonspace = len(re.sub(r"\s", "", prepared_try))
                if nonspace < self.min_correction_chars:
                    return None
        raw_piece = self.raw[self.corrected_len:raw_end]
        prepared = normalize_fragment(raw_piece, strip=True)
        if not prepared:
            self.corrected_len = raw_end
            return None
        request = CorrectionRequest(
            id=self._next_id,
            generation=generation,
            raw_start=self.corrected_len,
            raw_end=raw_end,
            fragment=prepared,
            context=self.corrected[-self.context_chars:],
            final=bool(final),
            created_at=now,
            cleanup_prompt=self._cleanup_prompt,
            translation_target=self._translation_target,
        )
        self._next_id += 1
        self.in_flight = request
        self._last_request_at = now
        return request

    def accept_correction(self, request_id: int, generation: int, candidate: str | None, *, accepted: bool) -> bool:
        req = self.in_flight
        if req is None or req.id != request_id or req.generation != generation:
            return False
        if req.raw_start != self.corrected_len or req.raw_end > self.stable_len or req.raw_end > len(self.raw):
            self.in_flight = None
            return False
        current_raw = self.raw[req.raw_start:req.raw_end]
        if normalize_fragment(current_raw, strip=True) != req.fragment:
            self.in_flight = None
            return False
        if accepted and candidate:
            piece = normalize_fragment(clean_model_output(candidate), strip=True)
        else:
            piece = req.fragment
        self.corrected = join_text(self.corrected, piece)
        self.corrected_len = req.raw_end
        self.in_flight = None
        return True

    def abandon_in_flight(self) -> CorrectionRequest | None:
        """Drop a pending request and keep its raw text, e.g. after timeout."""
        req = self.in_flight
        if req is None:
            return None
        self.in_flight = None
        if req.raw_start == self.corrected_len and req.raw_end <= len(self.raw):
            if normalize_fragment(self.raw[req.raw_start:req.raw_end], strip=True) == req.fragment:
                self.corrected = join_text(self.corrected, req.fragment)
                self.corrected_len = req.raw_end
        return req

    @property
    def display(self) -> str:
        if not self.raw:
            return ""
        tail = normalize_fragment(self.raw[self.corrected_len:], strip=False)
        return join_text(self.corrected, tail).strip()

    def snapshot(self) -> dict[str, object]:
        return {
            "raw": self.raw,
            "stable_len": self.stable_len,
            "corrected_len": self.corrected_len,
            "corrected": self.corrected,
            "in_flight": self.in_flight.id if self.in_flight else None,
        }
