import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from yuliu.correction import LocalChatCorrector, _completion_url, _preserve_boundaries, check_llm_health
from yuliu.transcript import CorrectionRequest


def _server(response_text, status=200, health=False, health_key=None, models=False):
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
                "choices": [{"message": {"role": "assistant", "content": response_text}}]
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
