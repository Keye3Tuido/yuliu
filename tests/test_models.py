import hashlib
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from yuliu.models import (
    ASR_MODEL,
    LLM_MODEL,
    DownloadCancelled,
    DownloadError,
    ModelFile,
    fetch_file,
    is_file_ready,
    model_status,
)


def _server(payload: bytes):
    hits = []
    lock = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            return

        def do_GET(self):
            with lock:
                hits.append(self.headers.get("Range"))
            rng = self.headers.get("Range")
            if rng and rng.startswith("bytes="):
                a, b = rng[6:].split("-", 1)
                start, end = int(a), min(int(b), len(payload) - 1)
                body = payload[start:end + 1]
                self.send_response(206)
                self.send_header("Content-Range", f"bytes {start}-{end}/{len(payload)}")
            else:
                body = payload
                self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, hits


def test_fetch_file_ranges_resume_and_hash(tmp_path):
    payload = bytes(range(256)) * (9 * 1024 + 37)
    sha = hashlib.sha256(payload).hexdigest()
    server, hits = _server(payload)
    try:
        url = f"http://127.0.0.1:{server.server_port}/model.bin"
        f = ModelFile("sub/model.bin", len(payload), sha, (url,))
        progress = []
        fetch_file(f, tmp_path, progress=lambda d, t: progress.append((d, t)),
                   chunk_bytes=512 * 1024, workers=4)
        dest = tmp_path / "sub/model.bin"
        assert dest.read_bytes() == payload
        assert progress[-1] == (len(payload), len(payload))
        assert hits and all(h and h.startswith("bytes=") for h in hits)
        # A second call trusts the digest and avoids requests.
        n = len(hits)
        fetch_file(f, tmp_path, chunk_bytes=512 * 1024, workers=4)
        assert len(hits) == n
        # Same-size corruption is detected and repaired.
        dest.write_bytes(b"\0" * len(payload))
        fetch_file(f, tmp_path, chunk_bytes=512 * 1024, workers=4)
        assert hashlib.sha256(dest.read_bytes()).hexdigest() == sha
    finally:
        server.shutdown()


def test_fetch_file_rejects_bad_digest(tmp_path):
    payload = b"abcd" * 1000
    server, _ = _server(payload)
    try:
        url = f"http://127.0.0.1:{server.server_port}/bad.bin"
        f = ModelFile("bad.bin", len(payload), "0" * 64, (url,))
        with pytest.raises(DownloadError):
            fetch_file(f, tmp_path, chunk_bytes=1536, workers=2)
        assert not (tmp_path / "bad.bin").exists()
    finally:
        server.shutdown()


def test_fetch_file_honours_cancel(tmp_path):
    payload = b"x" * 4096
    server, _ = _server(payload)
    try:
        url = f"http://127.0.0.1:{server.server_port}/c.bin"
        f = ModelFile("c.bin", len(payload), hashlib.sha256(payload).hexdigest(), (url,))
        ev = threading.Event()
        ev.set()
        with pytest.raises(DownloadCancelled):
            fetch_file(f, tmp_path, cancel=ev, chunk_bytes=1024, workers=2)
        assert not (tmp_path / "c.bin").exists()
    finally:
        server.shutdown()


def test_catalogue_and_ready_check(tmp_path):
    assert ASR_MODEL.total_bytes > 100_000_000
    assert ASR_MODEL.license == "Apache-2.0"
    assert all(f.sha256 and len(f.sha256) == 64 for f in ASR_MODEL.files)
    ok, missing = model_status(ASR_MODEL, tmp_path)
    assert not ok and missing == ASR_MODEL.total_bytes
    # Create the correct sizes only to test presence semantics.
    for f in ASR_MODEL.files:
        target = tmp_path / f.path
        target.parent.mkdir(parents=True, exist_ok=True)
        with open(target, "wb") as fh:
            fh.truncate(f.size)
    ok, missing = model_status(ASR_MODEL, tmp_path)
    assert ok and missing == 0
    assert is_file_ready(tmp_path / ASR_MODEL.files[0].path, ASR_MODEL.files[0].size)
    assert LLM_MODEL.files and LLM_MODEL.files[0].size > 100_000_000
