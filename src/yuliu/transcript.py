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
MAX_FRAGMENT_CHARS = 64
_BREAKS = "，。！？；：、,.!?;:"
_TOKEN_CHAR = re.compile(r"[A-Za-z0-9_]")
_ASCII_WORD = re.compile(r"[A-Za-z0-9]+")
_TIME_END = re.compile(r"(?:上午|下午|晚上|中午|凌晨)?[0-9零〇一二三四五六七八九十两点时分半秒年月日号:：]+$")
_PUNCT_MAP = str.maketrans("。！？，；：", ".!?,;:")
_TERMINAL_TAIL = re.compile("[" + re.escape(_BREAKS) + "]+$")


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
    if len(_ASCII_WORD.findall(candidate)) < len(_ASCII_WORD.findall(raw)):
        return False, "joined_words"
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
        # Terminal punctuation a non-final correction added to a pause-delimited
        # fragment. Keep it out of the written prefix: drop it if speech goes on,
        # write it when the utterance ends at that point.
        self._soft_tail = ""
        self._changed_at = 0.0
        self._next_id = 1
        # Monotonic (first seen, raw end) snapshots of the unstable suffix.
        self._pending: list[tuple[float, int]] = []
        self._held = 0
        # Raw and rendered offsets differ after translation or cleanup.
        self._boundaries: list[tuple[int, int]] = [(0, 0)]
        # Settings are fixed per transcript. Keep only accepted pieces, never
        # joined output: spacing and punctuation belong to the current boundary.
        self._accepted: dict[tuple[int, bool, str, str], str] = {}

    # -- ASR updates -----------------------------------------------------
    def update_raw(self, text: str, now: float) -> bool:
        text = text or ""
        if text == self.raw:
            return False
        self._soft_tail = ""
        common = 0
        for before, after in zip(self.raw, text):
            if before != after:
                break
            common += 1
        self.raw = text
        # A replaced separator can extend a previously complete word.
        if (common == self.corrected_len and 0 < common < len(text)
                and self._token_at(common - 1) and self._token_at(common)):
            common -= 1
        if common < self.corrected_len:
            # Never slice a translation at a raw character index. Only replay
            # the touched segment and its successors, not the entire session.
            while self._boundaries[-1][0] > common:
                self._boundaries.pop()
            self.corrected_len, rendered = self._boundaries[-1]
            self.corrected = self.corrected[:rendered]
            self.stable_len = self._held = self.corrected_len
        self.stable_len = min(self.stable_len, common)
        self._held = min(self._held, common)
        while self._pending and self._pending[-1][1] >= common:
            seen, _ = self._pending.pop()
            if (self._pending[-1][1] if self._pending else self._held) < common:
                self._pending.append((seen, common))
                break
        if len(text) > (self._pending[-1][1] if self._pending else self._held):
            self._pending.append((now, len(text)))
        self.stable_len = self._word_boundary(self.stable_len)
        if self.in_flight and self.in_flight.raw_end > self.stable_len:
            self.in_flight = None
        self._changed_at = now
        return True

    def tick(self, now: float) -> bool:
        """Age each prefix independently, even if ASR never stops appending."""
        while self._pending and now >= self._pending[0][0] + self.stable_hold_ms / 1000:
            _, self._held = self._pending.pop(0)
        candidate = self._held
        if not self._final_mode:
            candidate = self._word_boundary(candidate)
        if candidate <= self.stable_len:
            return False
        self.stable_len = candidate
        return True

    def _token_at(self, index: int) -> bool:
        # Decimal points, times and host names are not sentence boundaries.
        return bool(_TOKEN_CHAR.fullmatch(self.raw[index]) or (
            self.raw[index] in ".,:/@-'" and 0 < index < len(self.raw) - 1
            and _TOKEN_CHAR.fullmatch(self.raw[index - 1])
            and _TOKEN_CHAR.fullmatch(self.raw[index + 1])))

    def _word_boundary(self, end: int) -> int:
        # A trailing ASCII token may still grow. Do not split it at a hold
        # boundary or at the per-request limit.
        if end == len(self.raw) or self._token_at(end):
            while end > self.corrected_len and self._token_at(end - 1):
                end -= 1
        return end

    def mark_final(self) -> None:
        self._final_mode = True
        self.stable_len = len(self.raw)

    @property
    def final_mode(self) -> bool:
        return self._final_mode

    @property
    def final_complete(self) -> bool:
        return self._final_mode and self.in_flight is None and self.corrected_len >= self.stable_len

    def _translation_end(self, end: int, now: float, final: bool) -> int:
        """Prefer full sentences. Keep context on both sides of a forced split."""
        start = self.corrected_len
        if final and end == len(self.raw):
            return end
        # Keep at least eight characters for the next request on a hard cap.
        if end < len(self.raw) and len(self.raw) - end < 8 and self.stable_len > end:
            earlier = self._word_boundary(len(self.raw) - 8)
            if earlier > start:
                end = earlier
        sentence = clause = start
        count = 0
        for i in range(start, end):
            ch = self.raw[i]
            count += ch.isalnum()
            if ch in _BREAKS and not self._token_at(i):
                if ch in "。！？.!?" and count >= 2:
                    sentence = i + 1
                elif ch in "，；,;" and count >= 8:
                    clause = i + 1
        if sentence > start:
            return sentence
        if clause > start:
            return clause
        if end == len(self.raw) and now >= self._changed_at + 0.8 and count >= 8:
            if not _TIME_END.search(self.raw[start:end]):
                return end
        # Continuous unpunctuated speech: hold the tail rather than sending
        # every newly stable word. Avoid leaving a numeric expression split.
        if end == self.stable_len:
            if count < 32:
                return start
            end = self._word_boundary(end - 8)
        match = _TIME_END.search(self.raw[start:end])
        if match and match.start() > 0:
            end = start + match.start()
        return end

    def _repeated_boundary(self, tail: str) -> bool:
        if not self.corrected or not tail or tail[0] not in _BREAKS:
            return False
        if self.raw[self.corrected_len - 1] in _BREAKS:
            return False
        if self._translation_target:
            return self.corrected[-1].translate(_PUNCT_MAP) == tail[0].translate(_PUNCT_MAP)
        return self.corrected[-1] == tail[0]

    # -- correction requests --------------------------------------------
    def next_request(self, generation: int, now: float, *, final: bool = False) -> CorrectionRequest | None:
        if final:
            self.mark_final()
        if self.in_flight is not None:
            return None
        while self.corrected_len < self.stable_len:
            start = self.corrected_len
            if self._translation_target and self._repeated_boundary(self.raw[start]):
                self._commit(start + 1, "")
                continue
            end = min(start + MAX_FRAGMENT_CHARS, self.stable_len)
            if end < self.stable_len:
                end = self._word_boundary(end)
                if end == start:
                    # An oversized identifier is safer left verbatim than
                    # split into words or sent as an unbounded final request.
                    while end < self.stable_len and self._token_at(end):
                        end += 1
                    self._commit(end, self.raw[start:end])
                    continue
            part = self.raw[start:end]
            if self._translation_target:
                end = self._translation_end(end, now, final)
                if end <= start:
                    return None
            elif not final or end < self.stable_len:
                punctuation = max((i for i, ch in enumerate(part)
                                   if ch in _BREAKS and not self._token_at(start + i)), default=-1)
                if punctuation > 0:
                    end = start + punctuation + 1
            prepared = normalize_fragment(self.raw[start:end])
            if not prepared or not prepared.strip(_BREAKS):
                self._commit(end, prepared)
                continue
            if not self._translation_target and not final and end == self.stable_len and prepared[-1] not in _BREAKS:
                threshold = self.min_correction_chars
                if now >= self._changed_at + 0.350:
                    threshold = min(threshold, 4)
                if len(prepared.replace(" ", "")) < min(threshold, MAX_FRAGMENT_CHARS):
                    return None
            context = self.corrected[-self.context_chars:]
            cached = self._accepted.get((generation, final, context, prepared))
            if cached is not None:
                piece, soft = self._hold_soft_tail(prepared, cached, final=final)
                self._commit(end, piece)
                if soft and end == len(self.raw):
                    self._soft_tail = soft
                continue
            break
        else:
            return None
        request = CorrectionRequest(
            id=self._next_id,
            generation=generation,
            raw_start=self.corrected_len,
            raw_end=end,
            fragment=prepared,
            context=context,
            final=bool(final),
            created_at=now,
            cleanup_prompt=self._cleanup_prompt,
            translation_target=self._translation_target,
        )
        self._next_id += 1
        self.in_flight = request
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
            if piece:
                if len(self._accepted) >= 64:
                    self._accepted.pop(next(iter(self._accepted)))
                self._accepted[(generation, req.final, req.context, req.fragment)] = piece
        else:
            piece = req.fragment
        piece, soft = self._hold_soft_tail(req.fragment, piece or req.fragment, final=req.final)
        self._commit(req.raw_end, piece)
        if soft and req.raw_end == len(self.raw):
            self._soft_tail = soft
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
                self._commit(req.raw_end, req.fragment)
        return req

    def _commit(self, end: int, piece: str) -> None:
        self._soft_tail = ""
        self.corrected = self._join(piece)
        self.corrected_len = end
        self._boundaries.append((end, len(self.corrected)))

    def _hold_soft_tail(self, fragment: str, piece: str, *, final: bool) -> tuple[str, str]:
        """Split terminal punctuation the model added to a still-open fragment.

        The proofreader sees only a pause-delimited prefix and may finish an
        unfinished word (为什么有什 -> 为什么有什？). Committing that mark would
        split the word once the ASR continues. Hold it as a provisional tail.
        Punctuation already supplied by the ASR stays in the body.
        """
        if (final or not piece or self._translation_target or self._cleanup_prompt
                or _TERMINAL_TAIL.search(fragment)):
            return piece, ""
        match = _TERMINAL_TAIL.search(piece)
        if match is None:
            return piece, ""
        body = piece[:match.start()].rstrip()
        return (body, match.group(0)) if body else (piece, "")

    def _join(self, tail: str) -> str:
        # ASR may append punctuation after the model already supplied it.
        if self._repeated_boundary(tail):
            tail = tail[1:]
        if self.corrected.endswith((".", "?", "!", ",", ":", ";")) and tail and _is_ascii_alnum(tail[0]):
            return self.corrected + " " + tail
        return join_text(self.corrected, tail)

    @property
    def display(self) -> str:
        if not self.raw:
            return ""
        tail = normalize_fragment(self.raw[self.corrected_len:], strip=False)
        if self._final_mode and self._soft_tail and not tail:
            return (self.corrected + self._soft_tail).strip()
        return self._join(tail).strip()

    @property
    def stable_display(self) -> str:
        """Text that will no longer be revised by incoming ASR hypotheses.

        Append-only targets cannot backspace, so they stream this prefix (or
        the model-corrected prefix) instead of the unstable tail.
        """
        if not self.raw:
            return ""
        tail = normalize_fragment(self.raw[self.corrected_len:self.stable_len], strip=False)
        return self._join(tail).strip()

    def snapshot(self) -> dict[str, object]:
        return {
            "raw": self.raw,
            "stable_len": self.stable_len,
            "corrected_len": self.corrected_len,
            "corrected": self.corrected,
            "in_flight": self.in_flight.id if self.in_flight else None,
        }
