"""Explicit custom-URL model downloads (outside the pinned official files).

The default models keep their SHA-256 pinned installer. This module only handles
URLs the user explicitly typed for another model: a GGUF file for correction,
or for ASR either a sherpa-onnx directory base URL (four known filenames) or a
.zip/.tar.* archive. Custom files cannot be checked against a pinned digest;
we verify HTTP success and Content-Length where the server supplies it.
"""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import tarfile
import tempfile
import threading
import time
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

from .models import ASR_MODEL, LLM_MODEL, DownloadCancelled, DownloadError, default_asr_download_url

ProgressFn = "callable(done: int, total: int) -> None"


def validate_download_url(value: str) -> str:
    url = (value or "").strip()
    if not url or any(ch.isspace() for ch in url):
        raise ValueError("下载地址不能为空，也不能包含空格")
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("下载地址需要以 http:// 或 https:// 开头")
    return url


def is_default_asr_url(value: str) -> bool:
    return (value or "").strip().rstrip("/") == default_asr_download_url().rstrip("/")


def is_default_llm_url(value: str) -> bool:
    return (value or "").strip() in LLM_MODEL.files[0].urls


def custom_asr_destination(url: str, models_root: Path) -> Path:
    parent = Path(models_root).resolve() / "asr" / "custom"
    token = hashlib.sha256(url.strip().rstrip("/").encode("utf-8")).hexdigest()[:10]
    return parent / token


def custom_llm_destination(url: str, models_root: Path) -> Path:
    parent = Path(models_root).resolve() / "llm" / "custom"
    name = _url_name(url, "custom.gguf")
    if not name.lower().endswith(".gguf"):
        name += ".gguf"
    token = hashlib.sha256(url.strip().encode("utf-8")).hexdigest()[:10]
    return parent / f"{token}-{name}"


def _safe_name(value: str, fallback: str) -> str:
    name = Path(value).name
    name = re.sub(r"[^0-9A-Za-z\u4e00-\u9fff._-]+", "_", name).strip("._")
    if not name:
        name = fallback
    return name[:120]


def _url_name(url: str, fallback: str) -> str:
    return _safe_name(urllib.parse.unquote(urllib.parse.urlparse(url).path), fallback)


def _is_archive_url(url: str) -> bool:
    path = urllib.parse.urlparse(url).path.lower()
    return path.endswith((".zip", ".tar", ".tar.gz", ".tgz", ".tar.bz2", ".tbz2", ".tar.xz", ".txz"))


def _open_url(url: str, *, method: str = "GET", timeout: float = 35.0):
    request = urllib.request.Request(
        url, method=method, headers={"User-Agent": "Yuliu/0.2 (+local)", "Accept-Encoding": "identity"}
    )
    return urllib.request.urlopen(request, timeout=timeout)


def remote_size(url: str) -> int:
    """Best-effort Content-Length for progress totals; 0 when unavailable."""
    try:
        with _open_url(url, method="HEAD", timeout=12.0) as response:
            raw = response.headers.get("Content-Length")
            return int(raw) if raw and raw.isdigit() else 0
    except Exception:
        return 0


def download_url(
    url: str,
    destination: Path,
    *,
    progress=None,
    cancel: threading.Event | None = None,
    timeout: float = 35.0,
) -> int:
    """Download one URL to a sibling temp file, then atomically replace destination."""
    url = validate_download_url(url)
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temp = destination.with_name(destination.name + ".download")
    got = 0
    last_report = 0.0
    try:
        with _open_url(url, timeout=timeout) as response:
            total_raw = response.headers.get("Content-Length")
            total = int(total_raw) if total_raw and total_raw.isdigit() else 0
            with open(temp, "wb") as out:
                while True:
                    if cancel is not None and cancel.is_set():
                        raise DownloadCancelled("cancelled")
                    block = response.read(64 * 1024)
                    if not block:
                        break
                    out.write(block)
                    got += len(block)
                    if progress is not None:
                        now = time.monotonic()
                        if now - last_report >= 0.08:
                            last_report = now
                            progress(got, total or max(got, 1))
        if total and got != total:
            raise DownloadError(f"下载不完整：{got}/{total} 字节")
        if got <= 0:
            raise DownloadError("下载内容为空")
        os.replace(temp, destination)
        if progress is not None:
            progress(got, got)
        return got
    except (DownloadError, DownloadCancelled):
        raise
    except Exception as exc:
        raise DownloadError(f"下载失败：{type(exc).__name__}: {str(exc)[:160]}") from exc
    finally:
        try:
            temp.unlink(missing_ok=True)
        except OSError:
            pass


def _safe_extract(archive: Path, destination: Path) -> None:
    destination = destination.resolve()
    if zipfile.is_zipfile(archive):
        with zipfile.ZipFile(archive) as zf:
            for member in zf.infolist():
                target = (destination / member.filename).resolve()
                if not (target == destination or destination in target.parents):
                    raise DownloadError("压缩包包含不安全的路径")
            zf.extractall(destination)
        return
    try:
        with tarfile.open(archive, "r:*") as tf:
            for member in tf.getmembers():
                target = (destination / member.name).resolve()
                if not (target == destination or destination in target.parents):
                    raise DownloadError("压缩包包含不安全的路径")
            try:
                tf.extractall(destination, filter="data")
            except TypeError:
                tf.extractall(destination)
    except tarfile.ReadError as exc:
        raise DownloadError("不支持的模型压缩包；请使用 .zip/.tar.bz2/.tar.gz/.tar.xz") from exc


def _find_asr_dir(root: Path) -> Path:
    candidates: list[Path] = []
    for tokens in root.rglob("tokens.txt"):
        directory = tokens.parent
        if (any(directory.glob("encoder*.onnx")) and any(directory.glob("decoder*.onnx"))
                and any(directory.glob("joiner*.onnx"))):
            candidates.append(directory)
    if not candidates:
        raise DownloadError("压缩包中没有找到 sherpa-onnx 识别模型（tokens.txt 与 encoder/decoder/joiner onnx）")
    return sorted(candidates, key=lambda p: (len(p.parts), str(p)))[0]


def download_custom_asr(url: str, models_root: Path, *, progress=None, cancel: threading.Event | None = None) -> Path:
    """Download a custom recognition model; returns its local directory.

    Directory-base URLs (no archive suffix) download the four filenames the
    default X-ASR spec expects. Archive URLs are extracted and the first valid
    sherpa-onnx model directory is used.
    """
    url = validate_download_url(url)
    parent = Path(models_root).resolve() / "asr" / "custom"
    parent.mkdir(parents=True, exist_ok=True)
    dest = custom_asr_destination(url, models_root)
    work = Path(tempfile.mkdtemp(prefix=".asr-custom-", dir=parent))
    try:
        if _is_archive_url(url):
            archive = work / "model-archive"
            total = remote_size(url)
            download_url(
                url, archive, progress=(lambda done, got_total: progress(done, got_total or total or done))
                if progress is not None else None, cancel=cancel,
            )
            extracted = work / "extracted"
            extracted.mkdir()
            _safe_extract(archive, extracted)
            source = _find_asr_dir(extracted)
            staged = work / "ready"
            shutil.move(str(source), str(staged))
        else:
            base = url.rstrip("/") + "/"
            filenames = [Path(f.path).name for f in ASR_MODEL.files]
            sizes = [remote_size(base + name) for name in filenames]
            total = sum(sizes)
            staged = work / "ready"
            staged.mkdir()
            done_before = 0
            for name, size in zip(filenames, sizes):
                def part_progress(done, _this_total, *, base_done=done_before):
                    if progress is not None:
                        progress(base_done + done, max(total, base_done + _this_total))
                download_url(base + name, staged / name, progress=part_progress, cancel=cancel)
                done_before += (staged / name).stat().st_size
            if progress is not None:
                progress(done_before, max(done_before, total))
        _find_asr_dir(staged if staged.is_dir() else staged.parent)
        if dest.exists():
            shutil.rmtree(dest)
        os.replace(staged, dest)
        return dest
    finally:
        shutil.rmtree(work, ignore_errors=True)


def download_custom_llm(url: str, models_root: Path, *, progress=None, cancel: threading.Event | None = None) -> Path:
    """Download a custom GGUF file to models/llm/custom/<url-hash>-<name>."""
    url = validate_download_url(url)
    parsed = urllib.parse.urlparse(url)
    if not parsed.path.lower().endswith(".gguf"):
        raise ValueError("修正模型下载地址需要是 .gguf 文件直链")
    parent = Path(models_root).resolve() / "llm" / "custom"
    parent.mkdir(parents=True, exist_ok=True)
    name = _url_name(url, "custom.gguf")
    if not name.lower().endswith(".gguf"):
        name += ".gguf"
    dest = custom_llm_destination(url, models_root)
    work = Path(tempfile.mkdtemp(prefix=".llm-custom-", dir=parent))
    try:
        temp = work / name
        total = remote_size(url)
        download_url(
            url, temp,
            progress=(lambda done, got_total: progress(done, got_total or total or done))
            if progress is not None else None,
            cancel=cancel,
        )
        if temp.stat().st_size < 1024 * 1024:
            raise DownloadError("下载的 GGUF 文件过小，可能不是有效模型")
        os.replace(temp, dest)
        return dest
    finally:
        shutil.rmtree(work, ignore_errors=True)
