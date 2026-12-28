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


def test_correction_guard_rejects_merging_ascii_words():
    for raw, candidate in (
        ("we are scared to be lonely", "Weared to be lonely"),
        ("we're scared to be lonely", "Weared to be lonely"),
        ("hello world", "helloworld"),
    ):
        allowed, reason = correction_allowed(raw, candidate)
        assert not allowed and reason == "joined_words"
    assert correction_allowed("we are ready", "we are ready.")[0]
    assert correction_allowed("we are ready", "we're ready")[0]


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
    assert st.display == "我们明天去"  # model-added stop waits for the utterance end
    assert req.raw_end == 5
    assert st.next_request(1, t + 0.9, final=True) is None
    assert st.display == "我们明天去。"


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


def test_continuous_appends_age_only_unchanged_prefix():
    st = TranscriptState(stable_hold_ms=180, min_correction_chars=4)
    st.update_raw("第一段话尚未", 0)
    st.update_raw("第一段话新", 0.08)
    st.update_raw("第一段话新内容", 0.16)
    assert st.tick(0.19)
    req = st.next_request(1, 0.19)
    assert req.fragment == "第一段话"
    assert st.next_request(1, 0.20) is None
    st.update_raw("第一段话新内容继续", 0.21)
    assert st.accept_correction(req.id, 1, "开头。", accepted=True)
    assert st.display == "开头新内容继续"


def test_pause_allows_short_stable_segment_but_not_immediate_submission():
    st = TranscriptState(stable_hold_ms=180, min_correction_chars=24)
    st.update_raw("下午开会", 0)
    assert st.tick(0.2)
    assert st.next_request(1, 0.349) is None
    assert st.next_request(1, 0.35).fragment == "下午开会"


def test_cleanup_and_translation_stream_in_order_then_only_send_final_tail():
    for settings in ({"cleanup_prompt": "精简"}, {"cleanup_prompt": "自定义"}, {"translation_target": "English"}):
        st = TranscriptState(**settings)
        st.update_raw("第一句。第二句", 0)
        st.tick(0.2)
        first = st.next_request(3, 0.2)
        assert first.fragment == "第一句。" and not first.final
        assert first.cleanup_prompt == settings.get("cleanup_prompt", "")
        assert first.translation_target == settings.get("translation_target", "")
        st.mark_final()
        assert st.next_request(3, 0.25, final=True) is None
        assert st.accept_correction(first.id, 3, "First.", accepted=True)
        last = st.next_request(3, 0.3, final=True)
        assert last.final and last.fragment == "第二句"
        assert st.accept_correction(last.id, 3, "Second.", accepted=True)
        assert st.display == "First. Second." and st.final_complete


def test_asr_revises_only_touched_segment_after_length_changing_rewrite():
    st = TranscriptState(cleanup_prompt="精简")
    prefix = "明天下午开项目会议。"
    for index, (text, candidate) in enumerate([(prefix, "明天开会。"), (prefix + "我来主持。", "由我主持。")]):
        st.update_raw(text, index)
        st.tick(index + 0.2)
        req = st.next_request(1, index + 0.2)
        assert st.accept_correction(req.id, 1, candidate, accepted=True)
    st.update_raw(prefix + "小李主持。", 2)
    assert st.display == "明天开会。小李主持。"
    last = st.next_request(1, 2, final=True)
    assert last.raw_start == len(prefix) and last.fragment == "小李主持。"
    assert st.abandon_in_flight() == last
    assert not st.accept_correction(last.id, 1, "迟到", accepted=True)
    assert st.final_complete and st.display == "明天开会。小李主持。"


def test_repeated_final_chunks_reuse_matching_context_without_dropping_text():
    for settings in ({}, {"cleanup_prompt": "精简"}, {"translation_target": "英文"}):
        st = TranscriptState(**settings)
        chunk = "甲乙丙丁" * 16
        st.update_raw(chunk * 22, 0)
        calls = 0
        while (req := st.next_request(1, 0, final=True)) is not None:
            calls += 1
            assert st.accept_correction(req.id, 1, req.fragment, accepted=True)
        assert calls == 3  # Empty, 64 and then identical 80-character contexts.
        assert st.final_complete and st.display == chunk * 22


def test_rejected_or_different_stage_requests_are_not_reused():
    st = TranscriptState(context_chars=1)
    for i in range(3):
        st.update_raw("甲。" * (i + 1), i)
        st.tick(i + 0.2)
        req = st.next_request(1, i + 0.2)
        assert req and st.accept_correction(req.id, 1, "乙。", accepted=i != 1)
    st.update_raw("甲。" * 4, 3)
    assert st.next_request(1, 3, final=True).fragment == "甲。"
    assert st.display == "乙。甲。乙。甲。"


def test_unpunctuated_live_and_final_requests_are_bounded_without_loss():
    text = "甲乙丙丁" * 55
    st = TranscriptState(translation_target="英文")
    st.update_raw(text, 0)
    st.tick(0.2)
    requests = []
    while not st.final_complete:
        req = st.next_request(1, 0.2, final=bool(requests))
        assert req and 0 < len(req.fragment) <= 64
        requests.append(req.fragment)
        assert st.abandon_in_flight() == req
        assert st.display == text
    assert "".join(requests) == text


def test_no_duplicate_when_asr_punctuation_arrives_after_correction():
    st = TranscriptState(min_correction_chars=4)
    st.update_raw("需要复核", 0)
    st.tick(0.2)
    req = st.next_request(1, 0.2)
    assert st.accept_correction(req.id, 1, "需要复核。", accepted=True)
    st.update_raw("需要复核。", 0.3)
    assert st.display == "需要复核。"
    assert st.next_request(1, 0.3, final=True) is None
    assert st.display == "需要复核。" and st.final_complete


def test_pause_added_question_mark_is_dropped_when_speech_continues():
    st = TranscriptState(min_correction_chars=4)
    st.update_raw("为什么有什", 0)
    assert st.tick(1.0)
    req = st.next_request(1, 1.0)
    assert req is not None and req.fragment == "为什么有什"
    assert st.accept_correction(req.id, 1, "为什么有什？", accepted=True)
    assert st.display == "为什么有什"
    st.update_raw("为什么有什么问题吗？", 1.1)
    final = st.next_request(1, 1.2, final=True)
    assert final is not None and final.fragment == "么问题吗？"
    assert st.accept_correction(final.id, 1, "么问题吗？", accepted=True)
    assert st.next_request(1, 1.3, final=True) is None
    assert st.display == "为什么有什么问题吗？"


def test_pause_added_punctuation_survives_when_dictation_stops():
    st = TranscriptState(min_correction_chars=4)
    st.update_raw("为什么有什么问题吗", 0)
    assert st.tick(1.0)
    req = st.next_request(1, 1.0)
    assert req is not None and req.fragment == "为什么有什么问题吗"
    assert st.accept_correction(req.id, 1, "为什么有什么问题吗？", accepted=True)
    assert st.display == "为什么有什么问题吗"
    assert st.next_request(1, 1.1, final=True) is None
    assert st.display == "为什么有什么问题吗？" and st.final_complete


def test_asr_punctuation_already_in_fragment_is_not_held_back():
    st = TranscriptState(min_correction_chars=4)
    st.update_raw("我们下午去公园吧，", 0)
    assert st.tick(1.0)
    req = st.next_request(1, 1.0)
    assert st.accept_correction(req.id, 1, "我们下午去公园吧。", accepted=True)
    assert st.display == "我们下午去公园吧。"


def test_pause_punctuation_does_not_land_when_asr_already_continued():
    st = TranscriptState(min_correction_chars=4)
    st.update_raw("为什么有什", 0)
    assert st.tick(1.0)
    req = st.next_request(1, 1.0)
    assert req is not None and req.fragment == "为什么有什"
    st.update_raw("为什么有什么问题吗", 0.99)
    assert st.accept_correction(req.id, 1, "为什么有什？", accepted=True)
    assert st.display == "为什么有什么问题吗"
    tail = st.next_request(1, 1.1, final=True)
    assert tail is not None and tail.fragment == "么问题吗"
    assert st.accept_correction(tail.id, 1, "么问题吗？", accepted=True)
    assert st.display == "为什么有什么问题吗？"


def test_long_identifiers_stay_intact_and_do_not_block_following_sentence():
    token = "A" * 100
    st = TranscriptState()
    st.update_raw(token + " Next sentence.", 0)
    req = st.next_request(1, 0.1, final=True)
    assert req.fragment == "Next sentence."
    st.abandon_in_flight()
    assert st.final_complete and st.display == st.raw


def test_truncation_inside_old_correction_restarts_stability_window():
    st = TranscriptState(min_correction_chars=4)
    st.update_raw("下午三点开会", 0)
    st.tick(0.2)
    req = st.next_request(3, 0.2)
    st.accept_correction(req.id, 3, "下午三点开会。", accepted=True)
    st.update_raw("下午三点", 0.3)
    assert st.tick(0.5)
    assert st.next_request(3, 0.5).fragment == "下午三点"


def test_partial_latin_revision_and_decimal_are_not_phrase_boundaries():
    st = TranscriptState(min_correction_chars=2)
    st.update_raw("hello there", 0)
    st.tick(0.2)
    req = st.next_request(1, 0.2)
    assert req.fragment == "hello"
    st.update_raw("help me", 0.25)
    assert not st.accept_correction(req.id, 1, "bad", accepted=True)
    assert st.next_request(1, 0.26) is None
    st.update_raw("明天12:30讨论3.14版本", 0.3)
    st.tick(0.5)
    assert st.next_request(1, 0.5).fragment == st.raw


def test_revised_word_boundary_invalidates_earlier_correction():
    st = TranscriptState(min_correction_chars=2, cleanup_prompt="自定义")
    st.update_raw("book now", 0)
    st.tick(0.2)
    req = st.next_request(1, 0.2)
    assert st.accept_correction(req.id, 1, "预订", accepted=True)
    st.update_raw("bookstore", 0.3)
    assert st.display == "bookstore"
    assert st.next_request(1, 0.3, final=True).fragment == "bookstore"


def test_translation_waits_for_time_and_place_before_commit():
    st = TranscriptState(translation_target="English")
    for i, prefix in enumerate(("我们明天下午", "我们明天下午三点", "我们明天下午三点在会议室")):
        st.update_raw(prefix, i)
        st.tick(i + 0.4)
        assert st.next_request(1, i + 0.4) is None
    text = "我们明天下午三点在会议室开会"
    st.update_raw(text, 3)
    st.tick(3.2)
    req = st.next_request(1, 3.9)
    assert req.fragment == text
    st.update_raw(text + "。", 4)
    assert st.accept_correction(req.id, 1, "Meeting at three.", accepted=True)
    assert st.display == "Meeting at three."
    assert st.next_request(1, 4.1, final=True) is None
    assert st.final_complete and st.display == "Meeting at three."


def test_translation_defers_unfinished_time_and_joins_tiny_clause():
    st = TranscriptState(translation_target="English")
    st.update_raw("你好，我们明天下午3:30", 0)
    st.tick(0.5)
    assert st.next_request(1, 1) is None
    st.update_raw("你好，我们明天下午3:30再打电话。下一段", 1.1)
    st.tick(1.4)
    assert st.next_request(1, 1.4).fragment == "你好，我们明天下午3:30再打电话。"


def test_translation_retains_context_and_does_not_split_a_time():
    st = TranscriptState(translation_target="English")
    text = "甲" * 21 + "下午三点在会议室开会以后再给我打电话"
    st.update_raw(text, 0)
    st.tick(0.2)
    req = st.next_request(1, 0.2)
    assert req and len(text) - req.raw_end >= 8
    assert "下午" in text[req.raw_end:] or "下午三点" in req.fragment
    st.abandon_in_flight()
    tail = st.next_request(1, 0.3, final=True)
    assert req.fragment + tail.fragment == text


def test_translation_hard_limit_does_not_orphan_final_character():
    st = TranscriptState(translation_target="English")
    text = "甲" * 62 + "打电话"
    st.update_raw(text, 0)
    req = st.next_request(1, 0, final=True)
    st.abandon_in_flight()
    tail = st.next_request(1, 0, final=True)
    assert req.fragment + tail.fragment == text
    assert len(req.fragment) <= 64 and len(tail.fragment) >= 8
