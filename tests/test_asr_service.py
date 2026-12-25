import json
import queue
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import numpy as np
import pytest

from yuliu.asr_service import ServiceAsr, check_asr_service, transcribe_http, transcription_url


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length)
        self.server.bodies.append(body)
        text = self.server.texts.pop(0) if self.server.texts else "最终结果"
        try:
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"text": text}, ensure_ascii=False).encode("utf-8"))
        except (BrokenPipeError, ConnectionResetError):
            pass


def _serve(texts):
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    server.texts = list(texts)
    server.bodies = []
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_address[1]}/v1"


def test_transcription_url_variants():
    assert transcription_url("http://127.0.0.1:9000/v1") == "http://127.0.0.1:9000/v1/audio/transcriptions"
    assert transcription_url("http://127.0.0.1:9000/v1/") == "http://127.0.0.1:9000/v1/audio/transcriptions"
    assert transcription_url("http://127.0.0.1:9000/v1/audio/transcriptions").endswith("/v1/audio/transcriptions")
    with pytest.raises(ValueError):
        transcription_url("  ")


def test_transcribe_http_posts_multipart_wav_and_returns_text():
    server, base = _serve(["识别成功"])
    try:
        text = transcribe_http(base, np.zeros(1600, dtype=np.float32), model="mock-whisper", timeout=2)
        assert text == "识别成功"
        body = server.bodies[0]
        assert b'name="model"' in body and b"mock-whisper" in body
        assert b"RIFF" in body and b'filename="audio.wav"' in body
        ok, message = check_asr_service(base, model="mock-whisper", timeout=2)
        assert ok and message == ""
    finally:
        server.shutdown()
        server.server_close()


def test_service_asr_worker_emits_partial_then_final():
    # The first response is consumed by load(); then the worker gets a partial.
    server, base = _serve(["", "部分文本"])
    try:
        provider = ServiceAsr(base, model="mock-whisper", partial_interval_s=0.3, request_timeout_s=2.0)
        provider.load()
        events = []
        done = threading.Event()

        def on_event(event):
            events.append(event)
            if event.final:
                done.set()

        audio_queue = queue.Queue()
        sentinel = object()
        provider.start_worker(
            generation=4, audio_queue=audio_queue, sentinel=sentinel,
            cancel_event=threading.Event(), on_event=on_event,
        )
        audio_queue.put(np.zeros(16000 * 2 // 10, dtype=np.float32))
        time.sleep(0.5)
        audio_queue.put(sentinel)
        assert done.wait(3), events
        assert any((not event.final) and event.text == "部分文本" for event in events)
        assert events[-1].final and events[-1].text == "最终结果"
        assert server.bodies, "probe request was not received"
    finally:
        server.shutdown()
        server.server_close()
