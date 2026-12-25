import time

from yuliu.transcript import (
    TranscriptState,
    clean_model_output,
    correction_allowed,
    normalize_fragment,
)


def test_fast_cleanup_removes_fillers_and_cjk_spaces():
    assert normalize_fragment("嗯， 我们 明天 去 公园。") == "我们明天去公园。"
    assert normalize_fragment("请把今天的 meeting notes 发到我的邮箱， 下周再 review。") == (
        "请把今天的 meeting notes 发到我的邮箱，下周再 review。"
    )
    assert normalize_fragment("我我觉得这个这个方案可以。") == "我觉得这个方案可以。"
    assert normalize_fragment("我们，呃，下午去。") == "我们，下午去。"
    assert normalize_fragment("看看这个。") == "看看这个。"


def test_correction_guard_accepts_small_edits_and_rejects_rewrites():
    assert correction_allowed("我们明天在公司见面", "我们明天在公司见面。")[0]
    assert correction_allowed("我在座项目汇报", "我在做项目汇报")[0]
    ok, reason = correction_allowed("我们明天讨论预算", "我们后天讨论预算")
    assert ok
    accepted, reason = correction_allowed("我们讨论预算", "完全无关的另一句话在这里")
    assert not accepted and reason in {"low_similarity", "edit_budget"}
    accepted, reason = correction_allowed("今天天气不错", "抱歉，我无法完成这个请求。")
    assert not accepted


def test_model_output_cleaning_does_not_allow_markdown_or_newlines():
    assert clean_model_output("  修正后：我们明天见。 ") == "我们明天见。"
    assert clean_model_output('"我们明天见。"') == "我们明天见。"
    assert clean_model_output("\n我们\n明天见") == "我们明天见"
    assert "\n" not in clean_model_output("```\n我们明天见\n```")


def test_stability_and_correction_flow():
    st = TranscriptState(stable_hold_ms=180, min_correction_chars=4)
    t = 10.0
    assert st.update_raw("我们明", t)
    st.tick(t + 0.1)
    assert st.stable_len == 0
    st.tick(t + 0.3)
    assert st.stable_len == 3
    st.tick(t + 0.35)
    assert st.next_request(1, t + 0.35, final=False) is None  # below threshold
    st.update_raw("我们明天去", t + 0.4)
    assert st.stable_len == 3  # the already confirmed prefix remains stable
    assert st.tick(t + 0.7)
    assert st.stable_len == 5
    req = st.next_request(1, t + 0.7, final=False)
    assert req is not None and req.fragment == "我们明天去"
    assert st.next_request(1, t + 0.8, final=False) is None  # single flight
    assert st.accept_correction(req.id, 1, "我们明天去。", accepted=True)
    assert st.corrected_len == 5
    assert st.display == "我们明天去。"
    assert req.raw_end == 5


def test_correction_cannot_apply_to_stale_or_changed_fragment():
    st = TranscriptState(stable_hold_ms=100, min_correction_chars=2)
    st.update_raw("你好世界", 1.0)
    st.tick(1.2)
    req = st.next_request(1, 1.2)
    assert req is not None
    st.update_raw("你好世纪", 1.3)
    assert not st.accept_correction(req.id, 1, "你好时间", accepted=True)
    assert st.display == "你好世纪"


def test_final_request_and_fallback_are_safe():
    st = TranscriptState(stable_hold_ms=180, min_correction_chars=10)
    st.update_raw("abc", 1.0)
    st.tick(1.5)
    assert st.stable_len == 0  # trailing incomplete Latin token stays raw
    st.update_raw("abc well", 1.6)
    st.mark_final()
    req = st.next_request(7, 1.7, final=True)
    assert req is not None and req.final
    assert st.accept_correction(req.id, 7, None, accepted=False)
    assert st.final_complete
    assert st.display == "abc well"


def test_revision_inside_corrected_text_resets_mapping():
    st = TranscriptState(stable_hold_ms=100, min_correction_chars=4)
    st.update_raw("我在座项目汇报", 1.0)
    st.tick(1.2)
    req = st.next_request(2, 1.2)
    assert req
    st.accept_correction(req.id, 2, "我在做项目汇报", accepted=True)
    assert st.display == "我在做项目汇报"
    st.update_raw("我在做项目汇", 1.4)
    assert st.corrected_len == 0 and st.stable_len == 0
    assert "我在做项目汇" in st.display


def test_final_whitespace_advances_without_model():
    st = TranscriptState()
    st.update_raw("   ", 1.0)
    st.mark_final()
    assert st.next_request(1, 1.0, final=True) is None
    assert st.final_complete


def test_nonfinal_request_snaps_to_phrase_punctuation():
    st = TranscriptState(stable_hold_ms=100, min_correction_chars=24)
    st.update_raw("我们讨论这个项目，请把预算", 1.0)
    st.tick(1.2)
    req = st.next_request(1, 1.2, final=False)
    assert req is not None
    assert req.fragment == "我们讨论这个项目，"
    assert req.raw_end == 9  # includes the comma, excludes the following phrase
    assert st.accept_correction(req.id, 1, "我们讨论这个项目。", accepted=True)
    assert st.display == "我们讨论这个项目。请把预算"
    # The rest is below the 24-character threshold and has no punctuation yet.
    assert st.next_request(1, 1.3, final=False) is None
    st.update_raw("我们讨论这个项目，请把预算发给小王", 1.4)
    st.tick(1.6)
    st.mark_final()
    tail = st.next_request(1, 1.6, final=True)
    assert tail is not None and tail.fragment == "请把预算发给小王"


def test_long_unpunctuated_fragment_falls_back_to_length_threshold():
    st = TranscriptState(stable_hold_ms=100, min_correction_chars=16)
    st.update_raw("这一句很长完全没有标点符号", 1.0)
    st.tick(1.2)
    assert st.next_request(1, 1.2, final=False) is None
    st.update_raw("这一句很长完全没有标点符号而且还在继续", 1.3)
    st.tick(1.5)
    req = st.next_request(1, 1.5, final=False)
    assert req is not None and req.fragment == "这一句很长完全没有标点符号而且还在继续"
