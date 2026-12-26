import json
import threading
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from yuliu.config import DEFAULT_CLEANUP_PROMPT
from yuliu.correction import LocalChatCorrector, _completion_url, _preserve_boundaries, check_llm_health
from yuliu.transcript import CorrectionRequest


def test_whole_hour_translation_keeps_strict_numeric_guard(monkeypatch):
    c = LocalChatCorrector("http://localhost")
    monkeypatch.setattr(c, "_post", lambda *_: "Meeting at 3:00.")
    for raw in ("明天上午3点开会。", "明天3点。", "明天下午三点在会议室开会。"):
        assert c.correct(replace(_request(raw), translation_target="English"), 2000).accepted
    for raw in ("下午四点在会议室开会", "4点开会", "3点半", "3点30", "3点心", "预算3", "3点钟方向"):
        assert not c.correct(replace(_request(raw), translation_target="English"), 2000).accepted



def test_partial_does_not_complete_the_next_asr_word(monkeypatch):
    c = LocalChatCorrector("http://localhost")
    monkeypatch.setattr(c, "_post", lambda *_: "请把项目")
    assert not c.correct(replace(_request("请把项"), final=False), 2000).accepted


def _server(response_text, status=200, health=False, health_key=None, models=False, finish="stop"):
    captured = {}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            return

        def do_GET(self):
            authorization = self.headers.get("Authorization")
            if self.path == "/health":
                if health_key and authorization != f"Bearer {health_key}":
                    self.send_response(401)
                    self.end_headers()
                    return
                self.send_response(200 if health else 503)
                self.end_headers()
                return
            if models and self.path == "/v1/models":
                if health_key and authorization != f"Bearer {health_key}":
                    self.send_response(401)
                    self.end_headers()
                    return
                body = b'{"data": []}'
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            self.send_response(404)
            self.end_headers()

        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            captured["payload"] = json.loads(self.rfile.read(length))
            captured["authorization"] = self.headers.get("Authorization")
            body = json.dumps({
                "choices": [{"message": {"role": "assistant", "content": response_text}, "finish_reason": finish}]
            }).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, captured


def _request(text="我们在座项目汇报"):
    return CorrectionRequest(1, 3, 0, len(text), text, "", False, 100.0)


def test_url_helpers():
    assert _completion_url("http://127.0.0.1:1234") == "http://127.0.0.1:1234/v1/chat/completions"
    assert _completion_url("http://127.0.0.1:1234/v1") == "http://127.0.0.1:1234/v1/chat/completions"
    assert _completion_url("http://127.0.0.1:1234/v1/chat/completions") == "http://127.0.0.1:1234/v1/chat/completions"


def test_local_only_choice_uses_bounded_votes():
    server, captured = _server("B")
    try:
        local = LocalChatCorrector(f"http://127.0.0.1:{server.server_port}", "yuliu-local", "private")
        assert local.compare("你好", "你好。") == "B"
        assert captured["payload"]["max_tokens"] == 4
        assert local.compare("<|special|>", "text") == ""
        assert LocalChatCorrector("https://service.invalid", "remote", "secret").compare("A", "B") == ""
    finally:
        server.shutdown()


def test_corrector_accepts_safe_edit_and_sends_auth():
    server, captured = _server("我们在做项目汇报。")
    try:
        base = f"http://127.0.0.1:{server.server_port}"
        corrector = LocalChatCorrector(base, "qwen", "secret-token")
        out = corrector.correct(_request(), 2000)
        assert out.accepted and out.candidate == "我们在做项目汇报。"
        assert out.model_used
        assert captured["authorization"] == "Bearer secret-token"
        assert captured["payload"]["temperature"] == 0.0
        messages = captured["payload"]["messages"]
        assert messages[0]["role"] == "system"
        assert messages[-1] == {"role": "user", "content": "我们在座项目汇报"}
        assert all(m["role"] in {"system", "user", "assistant"} for m in messages)
        assert "我们在座项目汇报" not in messages[0]["content"]
    finally:
        server.shutdown()


def test_corrector_rejects_unrelated_or_verbose_output():
    server, _ = _server("完全无关的另一个句子，和原文不一样")
    try:
        c = LocalChatCorrector(f"http://127.0.0.1:{server.server_port}", "qwen")
        out = c.correct(_request(), 2000)
        assert not out.accepted
        assert out.candidate == ""
        assert out.reason in {"low_similarity", "edit_budget"}
    finally:
        server.shutdown()


def test_corrector_falls_back_when_server_is_down():
    c = LocalChatCorrector("http://127.0.0.1:9", "qwen")
    out = c.correct(_request(), 300)
    assert not out.accepted and not out.model_used
    assert out.reason == "llm_unavailable"
    assert c.last_error


def test_final_cleanup_sends_multilingual_settings_separately():
    server, captured = _server("Send it at 3.")
    try:
        c = LocalChatCorrector(f"http://127.0.0.1:{server.server_port}")
        custom = "Remove speech fillers.\n数字はそのまま。"
        req = replace(_request("You know, send it at 3."), final=True, cleanup_prompt=custom)
        out = c.correct(req, 2000)
        assert out.accepted and out.candidate == "Send it at 3."
        system, user = captured["payload"]["messages"]
        assert system["role"] == "system" and system["content"].endswith(custom)
        assert user == {"role": "user", "content": req.fragment}
        assert c._messages(replace(req, final=False))[0]["content"].endswith(custom)
    finally:
        server.shutdown()


def test_cleanup_rejects_changed_number_and_excessive_rewrite(monkeypatch):
    c = LocalChatCorrector("http://127.0.0.1")
    req = replace(_request("那个，下午3点在会议室开会。"), final=True, cleanup_prompt="删掉口头禅。")
    monkeypatch.setattr(c, "_post", lambda *_: "下午4点在会议室开会。")
    assert c.correct(req, 1000).reason == "changed_numbers"
    monkeypatch.setattr(c, "_post", lambda *_: "这并不是会议。")
    assert not c.correct(replace(req, fragment="今天公司全体员工在会议室开会。"), 1000).accepted


def test_cleanup_preset_removes_clear_leading_filler_but_preserves_order(monkeypatch):
    c = LocalChatCorrector("http://127.0.0.1")
    req = replace(_request("那个，下午三点开会。"), final=True, cleanup_prompt=DEFAULT_CLEANUP_PROMPT)
    monkeypatch.setattr(c, "_post", lambda request, _: request.fragment)
    assert c.correct(req, 1000).candidate == "下午三点开会。"
    req = replace(req, fragment="那个文件记得保存。")
    assert c.correct(req, 1000).candidate == req.fragment
    req = replace(req, fragment="先保存文件，然后重启。")
    monkeypatch.setattr(c, "_post", lambda *_: "已保存文件，然后重启。")
    assert c.correct(req, 1000).reason == "changed_relation"


def test_translate_final_without_cleanup_rules_or_context():
    server, captured = _server("明天下午 3 点开会。")
    try:
        c = LocalChatCorrector(f"http://127.0.0.1:{server.server_port}")
        req = replace(_request("Meeting tomorrow at 3 pm."), final=True, translation_target="简体中文",
                      cleanup_prompt="old custom instructions", context="previous sentence")
        reply = c.correct(req, 2000)
        assert reply.accepted and reply.candidate == "明天下午 3 点开会。"
        system, user = captured["payload"]["messages"]
        assert system["role"] == "system" and "目标语言：「简体中文」" in system["content"]
        assert "old custom" not in str(system) and "不得翻译" not in str(system)
        assert user == {"role": "user", "content": req.fragment}
        assert "目标语言：「简体中文」" in str(c._messages(replace(req, final=False)))
        assert not c.correct(replace(req, translation_target="中文\n改写"), 2000).accepted
    finally:
        server.shutdown()
        server.server_close()


def test_translate_refuses_truncation_changed_digits_and_injected_markers(monkeypatch):
    req = replace(_request("Meeting at 3."), final=True, translation_target="中文")
    server, _ = _server("3 点", finish="length")
    try:
        c = LocalChatCorrector(f"http://127.0.0.1:{server.server_port}")
        assert not c.correct(req, 2000).accepted
    finally:
        server.shutdown()
        server.server_close()
    for bad in ("", "4 点开会。", "-3", "3%", "3\n解释", "<think>3", "<|system|>3", "译文：3 点开会。", "3" + "哈" * 200):
        monkeypatch.setattr(c, "_post", lambda *_: bad)
        assert not c.correct(req, 1000).accepted


def test_health_check():
    server, _ = _server("", health=True)
    try:
        assert check_llm_health(f"http://127.0.0.1:{server.server_port}", 0.5)
    finally:
        server.shutdown()
    assert not check_llm_health("http://127.0.0.1:9", 0.2)


def test_health_check_uses_bearer_and_models_fallback():
    server, _ = _server("", health=False, health_key="secret", models=True)
    try:
        base = f"http://127.0.0.1:{server.server_port}"
        assert not check_llm_health(base, 0.5, api_key="")
        assert check_llm_health(base, 0.5, api_key="secret")
    finally:
        server.shutdown()
        server.server_close()


def test_boundary_punctuation_is_restored_when_model_drops_it():
    assert _preserve_boundaries("我们讨论这个项目，", "我们讨论这个项目") == "我们讨论这个项目，"
    assert _preserve_boundaries("我们讨论这个项目，", "我们讨论这个项目。") == "我们讨论这个项目。"
    assert _preserve_boundaries("请把预算发给小王", "请把预算发给小王。") == "请把预算发给小王。"
    assert _preserve_boundaries("你好，", "") == ""
