import hashlib
import io
import sys
import tarfile
import urllib.request
import zipfile
from dataclasses import replace

import pytest

from yuliu import bundled_models as bundled, models
from yuliu.local_llm import RuntimeSpec


def pinned(path, data):
    return models.ModelFile(path, len(data), hashlib.sha256(data).hexdigest(), ())


@pytest.fixture
def small_models(monkeypatch):
    def deny_network(*args, **kwargs):
        pytest.fail("离线准备不应联网")

    monkeypatch.setattr(urllib.request, "urlopen", deny_network)
    for key in ("ASR_MODEL", "SENSE_MODEL", "LLM_MODEL"):
        spec = getattr(models, key)
        files = tuple(pinned(f.path, f.path.encode()) for f in spec.files)
        for module in (models, bundled):
            monkeypatch.setattr(module, key, replace(spec, files=files))


@pytest.fixture
def bundle(tmp_path, small_models, monkeypatch):
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    source = tmp_path / "bundled-models"
    for spec in (models.ASR_MODEL, models.SENSE_MODEL, models.LLM_MODEL):
        for item in spec.files:
            path = source / item.path
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(item.path.encode())
    path = source / "runtime/test.zip"
    path.parent.mkdir()
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("payload/llama-server.exe", b"server")
    runtime = RuntimeSpec("test", pinned("runtime/test.zip", path.read_bytes()),
                          "runtime/test", "llama-server.exe")
    monkeypatch.setattr(bundled, "runtime_spec", lambda: runtime)
    return source


def test_source_checkout_without_bundle(tmp_path, monkeypatch):
    monkeypatch.delattr(sys, "_MEIPASS", raising=False)
    assert bundled.bundled_root() is None
    bundled.prepare_bundled(tmp_path)
    assert not list(tmp_path.iterdir())


def test_missing_frozen_bundle_is_not_a_source_checkout(tmp_path, monkeypatch, small_models):
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    assert bundled.bundled_root() == tmp_path / "bundled-models"
    with pytest.raises(models.DownloadError, match="内置资源准备失败"):
        bundled.prepare_bundled(tmp_path / "cache")


def test_offline_install_reuse_and_repair(tmp_path, bundle):
    root = tmp_path / "cache"
    events = []
    assert bundled.bundled_root() == bundle
    bundled.prepare_bundled(root, lambda d, t: events.append((d, t)))
    assert len(events) == 8
    assert events == sorted(events)
    assert events[-1][0] == events[-1][1]
    assert (root / "runtime/test/llama-server.exe").read_bytes() == b"server"
    for spec in (models.ASR_MODEL, models.SENSE_MODEL, models.LLM_MODEL):
        assert not models.ModelInstaller(root).verify(spec)
    kept = root / models.LLM_MODEL.files[0].path
    mtime = kept.stat().st_mtime_ns
    (bundle / models.LLM_MODEL.files[0].path).unlink()
    item = models.SENSE_MODEL.files[0]
    (root / item.path).write_bytes(b"!" * item.size)
    (root / "runtime/test.zip").write_bytes(b"!")
    bundled.prepare_bundled(root)
    assert kept.stat().st_mtime_ns == mtime
    assert models.verified_file(root, item)
    assert models.verified_file(root, bundled.runtime_spec().archive)


def test_bad_bundle_does_not_block_other_models(tmp_path, bundle):
    root = tmp_path / "cache"
    item = models.ASR_MODEL.files[0]
    (bundle / item.path).write_bytes(b"!" * item.size)
    with pytest.raises(models.DownloadError, match="文件校验失败"):
        bundled.prepare_bundled(root)
    assert not (root / item.path).exists()
    assert not models.ASR_MODEL.is_ready(root)
    assert models.SENSE_MODEL.is_ready(root) and models.LLM_MODEL.is_ready(root)
    assert (root / "runtime/test/llama-server.exe").is_file()


def test_local_sensevoice_directory_is_authoritative(tmp_path, bundle, monkeypatch):
    supplied = bundle / "asr/sensevoice"
    monkeypatch.setenv("YULIU_SENSEVOICE_DIR", str(supplied))
    root = tmp_path / "cache"
    item = models.SENSE_MODEL.files[0]
    (supplied / item.name).write_bytes(b"!" * item.size)
    with pytest.raises(models.DownloadError, match="校验失败"):
        models.install_sensevoice(root)
    (supplied / item.name).write_bytes(item.path.encode())
    models.install_sensevoice(root)
    assert not models.ModelInstaller(root).verify(models.SENSE_MODEL)
    monkeypatch.delenv("YULIU_SENSEVOICE_DIR")
    models.install_sensevoice(root)


@pytest.mark.parametrize("fault", [None, "symlink", "digest"])
def test_pinned_archive_and_safe_members(tmp_path, small_models, monkeypatch, fault):
    monkeypatch.delenv("YULIU_SENSEVOICE_DIR", raising=False)
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode="w:bz2") as archive:
        archive.addfile(tarfile.TarInfo("../unexpected"))
        for item in models.SENSE_MODEL.files:
            member = tarfile.TarInfo(f"{models._SENSE_PACK}/{item.name}")
            if fault == "symlink":
                member.type = tarfile.SYMTYPE
                member.linkname = "../unexpected"
                archive.addfile(member)
            else:
                member.size = item.size
                archive.addfile(member, io.BytesIO(item.path.encode()))
    raw = data.getvalue()
    spec = pinned("test.tar.bz2", raw)
    urls = models._SENSE_ARCHIVE.urls
    assert urls[0].endswith("2024-07-17.tar.bz2")
    monkeypatch.setattr(models, "_SENSE_ARCHIVE", replace(spec, urls=urls))
    monkeypatch.setattr(urllib.request, "urlopen",
                        lambda *a, **kw: io.BytesIO(b"!" * len(raw) if fault == "digest" else raw))
    if fault:
        with pytest.raises(models.DownloadError, match="安装 SenseVoiceSmall 失败"):
            models.install_sensevoice(tmp_path)
        assert not models.SENSE_MODEL.is_ready(tmp_path)
    else:
        events = []
        models.install_sensevoice(tmp_path, lambda d, t: events.append((d, t)))
        assert events[-1] == (len(raw), len(raw))
        assert not models.ModelInstaller(tmp_path).verify(models.SENSE_MODEL)
    assert not (tmp_path / "unexpected").exists()
