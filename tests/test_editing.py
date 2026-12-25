from yuliu.editing import compute_edit


def test_minimal_suffix_edit():
    plan = compute_edit("我们明天", "我们明天去公园")
    assert plan.backspaces == 0 and plan.text == "去公园"
    plan = compute_edit("我们明天去公园", "我们明天去商场")
    assert plan.backspaces == 2 and plan.text == "商场"
    plan = compute_edit("我们明天", "我们明后天")
    assert plan.backspaces == 1 and plan.text == "后天"
    assert compute_edit("相同", "相同").empty


def test_edit_never_deletes_more_than_session_text():
    plan = compute_edit("abc", "")
    assert plan.backspaces == 3 and plan.text == ""
    plan = compute_edit("", "新文字")
    assert plan.backspaces == 0 and plan.text == "新文字"


def test_surrogate_pair_not_split():
    plan = compute_edit("ok 😀", "ok 😁")
    assert plan.backspaces == 1 and plan.text == "😁"
