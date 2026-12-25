import threading
import zipfile
from contextlib import contextmanager
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from yuliu.asr import resolve_asr_paths
from yuliu.model_sources import (
    custom_asr_destination,
    custom_llm_destination,
    download_custom_asr,
    download_custom_llm,
    validate_download_url,
)


class _Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *_args):
        pass


@contextmanager
def _serve(directory: Path):
    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(_Quiet, directory=str(directory)))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}/"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def _asr_files(directory: Path) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "tokens.txt").write_text("tokens", encoding="utf-8")
    for name in ("encoder.int8.onnx", "decoder.onnx", "joiner.int8.onnx"):
        (directory / name).write_bytes(b"fake onnx " + name.encode())


def test_custom_asr_base_url_downloads_expected_files(tmp_path):
    served = tmp_path / "served"
    _asr_files(served)
    models_root = tmp_path / "models"
    reports = []
    with _serve(served) as base:
        dest = download_custom_asr(base, models_root, progress=lambda d, t: reports.append((d, t)))
    assert dest == custom_asr_destination(base, models_root)
    assert resolve_asr_paths(models_root, dest).encoder.name == "encoder.int8.onnx"
    assert (dest / "tokens.txt").read_text(encoding="utf-8") == "tokens"
    assert reports and reports[-1][0] == reports[-1][1]


def test_custom_asr_archive_extracts_nested_model_directory(tmp_path):
    served = tmp_path / "served"
    served.mkdir()
    archive = served / "model.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("bundle/model/tokens.txt", "tokens")
        zf.writestr("bundle/model/encoder.onnx", b"encoder")
        zf.writestr("bundle/model/decoder.onnx", b"decoder")
        zf.writestr("bundle/model/joiner.onnx", b"joiner")
    models_root = tmp_path / "models"
    with _serve(served) as base:
        url = base + "model.zip"
        dest = download_custom_asr(url, models_root)
    assert dest == custom_asr_destination(url, models_root)
    assert resolve_asr_paths(models_root, dest).encoder.name == "encoder.onnx"
    assert not list(models_root.rglob("model.zip"))


def test_custom_llm_gguf_download_and_extension_validation(tmp_path):
    served = tmp_path / "served"
    served.mkdir()
    payload = b"G" * (1024 * 1024 + 17)
    (served / "other-model.gguf").write_bytes(payload)
    models_root = tmp_path / "models"
    with _serve(served) as base:
        url = base + "other-model.gguf"
        dest = download_custom_llm(url, models_root)
        assert dest == custom_llm_destination(url, models_root)
        assert dest.read_bytes() == payload
        with pytest.raises(ValueError):
            download_custom_llm(base + "not-a-model.zip", models_root)


def test_asr_path_discovery_accepts_unquantized_filenames(tmp_path):
    directory = tmp_path / "model"
    directory.mkdir()
    (directory / "tokens.txt").write_text("tokens", encoding="utf-8")
    for name in ("encoder.onnx", "decoder.onnx", "joiner.onnx"):
        (directory / name).write_bytes(b"x")
    paths = resolve_asr_paths(tmp_path, directory)
    assert paths.directory == directory.resolve()
    assert paths.encoder.name == "encoder.onnx"
    assert paths.decoder.name == "decoder.onnx"
    assert paths.joiner.name == "joiner.onnx"


def test_download_url_validation_rejects_non_http_or_whitespace():
    assert validate_download_url("https://example.test/model.gguf").startswith("https://")
    for bad in ("", "ftp://example.test/model.gguf", "https://example.test/a b.gguf", "not-a-url"):
        with pytest.raises(ValueError):
            validate_download_url(bad)
