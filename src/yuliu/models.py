"""Pinned model catalogue and a resumable ranged downloader.

Model files live outside Git. Network access happens only for an explicit
install action; all inference paths read these files locally.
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
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO, Callable, Iterable

ProgressFn = Callable[[int, int], None]


class DownloadError(RuntimeError):
    pass


class DownloadCancelled(DownloadError):
    pass


@dataclass(frozen=True)
class ModelFile:
    path: str
    size: int
    sha256: str
    urls: tuple[str, ...]

    @property
    def name(self) -> str:
        return Path(self.path).name


@dataclass(frozen=True)
class ModelSpec:
    id: str
    title: str
    description: str
    license: str
    homepage: str
    files: tuple[ModelFile, ...]
    required: bool = False

    @property
    def total_bytes(self) -> int:
        return sum(f.size for f in self.files)

    def missing_files(self, root: Path) -> list[ModelFile]:
        return [f for f in self.files if not is_file_ready(root / f.path, f.size)]

    def is_ready(self, root: Path) -> bool:
        return not self.missing_files(root)


def is_file_ready(path: Path, size: int) -> bool:
    try:
        return path.is_file() and path.stat().st_size == size
    except OSError:
        return False


def sha256_file(path: Path, cancel: threading.Event | None = None) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            if cancel is not None and cancel.is_set():
                raise DownloadCancelled("cancelled")
            block = f.read(1024 * 1024)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


_ASR_REPO = "lorneluo/sherpa-onnx-x-asr-480ms-streaming-zipformer-transducer-zh-en-punct-int8-2026-06-05"
_ASR_REV = "main"


def _mirrored_urls(repo: str, filename: str) -> tuple[str, ...]:
    return (
        f"https://hf-mirror.com/{repo}/resolve/{_ASR_REV}/{filename}",
        f"https://huggingface.co/{repo}/resolve/{_ASR_REV}/{filename}",
    )


ASR_MODEL = ModelSpec(
    id="x-asr-480ms-zh-en-punct-int8",
    title="X-ASR 480 ms · 中英双语流式识别",
    description="Zipformer 流式转导模型，int8，自带标点与英文大小写。约 480 ms 分块，适合实时听写。",
    license="Apache-2.0",
    homepage="https://github.com/Gilgamesh-J/X-ASR",
    required=True,
    files=(
        ModelFile("asr/x-asr-480ms-zh-en-punct/tokens.txt", 58806,
                  "b818a60878b9aae978cbb8ad594acbd403d76d1af2e31ef4197c84e2dbdba27c",
                  _mirrored_urls(_ASR_REPO, "tokens.txt")),
        ModelFile("asr/x-asr-480ms-zh-en-punct/decoder.onnx", 11309084,
                  "a1cbc9eac2d5e3fb6617a218c67ad6daaa7f4e0fd225f08b2c22ab0413c8c257",
                  _mirrored_urls(_ASR_REPO, "decoder.onnx")),
        ModelFile("asr/x-asr-480ms-zh-en-punct/joiner.int8.onnx", 2581422,
                  "aedb7fa697b2ab43f20499826fff7c997eea7d67db77be97769aeeeb726e63b3",
                  _mirrored_urls(_ASR_REPO, "joiner.int8.onnx")),
        ModelFile("asr/x-asr-480ms-zh-en-punct/encoder.int8.onnx", 155278641,
                  "908596dcc137a73b95be908ca55e88caa1b3dbbe8027c171615f4b0609c5eb1e",
                  _mirrored_urls(_ASR_REPO, "encoder.int8.onnx")),
    ),
)

_SENSE_PACK = "sherpa-onnx-sense-voice-zh-en-ja-ko-yue-int8-2024-07-17"
_SENSE_ARCHIVE = ModelFile(
    f"{_SENSE_PACK}.tar.bz2", 163002883,
    "7d1efa2138a65b0b488df37f8b89e3d91a60676e416f515b952358d83dfd347e",
    (f"https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/{_SENSE_PACK}.tar.bz2",),
)
SENSE_MODEL = ModelSpec(
    id="sensevoice-small-int8-2024-07-17",
    title="SenseVoiceSmall · 五语识别",
    description="支持普通话、英语、粤语、日语和韩语，结束后输出整句。",
    license="FunASR Model License v1.1",
    homepage="https://huggingface.co/FunAudioLLM/SenseVoiceSmall",
    files=(
        ModelFile("asr/sensevoice/model.int8.onnx", 239233841,
                  "c71f0ce00bec95b07744e116345e33d8cbbe08cef896382cf907bf4b51a2cd51", ()),
        ModelFile("asr/sensevoice/tokens.txt", 315894,
                  "f449eb28dc567533d7fa59be34e2abca8784f771850c78a47fb731a31429a1dc", ()),
    ),
)

_QWEN_REPO = "bartowski/Qwen_Qwen3.5-0.8B-GGUF"
_QWEN_FILE = "Qwen_Qwen3.5-0.8B-Q4_K_M.gguf"
LLM_MODEL = ModelSpec(
    id="qwen3.5-0.8b-instruct-q4-k-m",
    title="Qwen3.5 0.8B Instruct · 本地智能修正",
    description="量化到 4 bit 的本地小模型，只做短片段的最小纠错。需要 llama.cpp b13710 运行时。",
    license="Apache-2.0",
    homepage="https://huggingface.co/bartowski/Qwen_Qwen3.5-0.8B-GGUF",
    files=(
        ModelFile(
            f"llm/{_QWEN_FILE}", 579615840,
            "fb044e93939a70469c905781334f5de1e6c8b608ced6cbc8c9249bd4127d9526",
            (f"https://hf-mirror.com/{_QWEN_REPO}/resolve/main/{_QWEN_FILE}",
             f"https://huggingface.co/{_QWEN_REPO}/resolve/main/{_QWEN_FILE}"),
        ),
    ),
)


def default_asr_download_url() -> str:
    """The current default model location, expressed as a directory base URL."""
    return ASR_MODEL.files[0].urls[0].rsplit("/", 1)[0] + "/"


def default_llm_download_url() -> str:
    """The current default GGUF download URL (mirror first, official fallback)."""
    return LLM_MODEL.files[0].urls[0]


def _range_part_path(parts_dir: Path, index: int) -> Path:
    return parts_dir / f"{index:05d}.part"


def _download_part(
    urls: tuple[str, ...],
    start: int,
    end: int,
    out: Path,
    cancel: threading.Event | None,
    on_bytes: Callable[[int], None],
    read_timeout: float = 35.0,
) -> None:
    expected = end - start + 1
    errors: list[str] = []
    for url in urls:
        for attempt in range(2):
            if cancel is not None and cancel.is_set():
                raise DownloadCancelled("cancelled")
            try:
                req = urllib.request.Request(
                    url,
                    headers={
                        "User-Agent": "Yuliu/0.1 (+https://github.com/)",
                        "Range": f"bytes={start}-{end}",
                        "Accept-Encoding": "identity",
                    },
                )
                with urllib.request.urlopen(req, timeout=read_timeout) as resp:
                    status = getattr(resp, "status", 200)
                    if status != 206 and not (status == 200 and start == 0 and end == expected - 1):
                        raise DownloadError(f"range response status {status}")
                    got = 0
                    with open(out, "wb") as fh:
                        while got < expected:
                            if cancel is not None and cancel.is_set():
                                raise DownloadCancelled("cancelled")
                            block = resp.read(min(64 * 1024, expected - got))
                            if not block:
                                break
                            fh.write(block)
                            got += len(block)
                            on_bytes(len(block))
                    if got != expected:
                        raise DownloadError(f"short range: {got}/{expected}")
                    return
            except DownloadCancelled:
                raise
            except Exception as exc:
                errors.append(f"{type(exc).__name__}: {str(exc)[:90]}")
                time.sleep(0.4)
    raise DownloadError("range failed: " + "; ".join(errors[-3:]))


def fetch_file(
    model_file: ModelFile,
    root: Path,
    *,
    progress: ProgressFn | None = None,
    cancel: threading.Event | None = None,
    chunk_bytes: int = 4 * 1024 * 1024,
    workers: int = 6,
) -> None:
    """Fetch one pinned file with HTTP range parallelism and SHA-256 check."""
    dest = root / model_file.path
    if dest.is_file() and dest.stat().st_size == model_file.size:
        if sha256_file(dest, cancel) == model_file.sha256:
            if progress is not None:
                progress(model_file.size, model_file.size)
            return
    dest.parent.mkdir(parents=True, exist_ok=True)
    parts = dest.parent / (dest.name + ".parts")
    parts.mkdir(exist_ok=True)
    total = model_file.size
    ranges = [(i, start, min(start + chunk_bytes, total) - 1) for i, start in enumerate(range(0, total, chunk_bytes))]
    done = [0] * len(ranges)
    lock = threading.Lock()

    def report(delta: int, idx: int) -> None:
        with lock:
            done[idx] += delta
            if progress is not None:
                progress(min(total, sum(done)), total)

    def job(idx: int, start: int, end: int) -> None:
        expected = end - start + 1
        out = _range_part_path(parts, idx)
        if out.is_file() and out.stat().st_size == expected:
            with lock:
                done[idx] = expected
                if progress is not None:
                    progress(min(total, sum(done)), total)
            return
        got = [0]

        def on_bytes(n: int) -> None:
            got[0] += n
            report(n, idx)

        try:
            _download_part(model_file.urls, start, end, out, cancel, on_bytes)
        except BaseException:
            # Keep only complete parts; a retry starts this part from scratch.
            try:
                out.unlink()
            except OSError:
                pass
            raise

    try:
        with ThreadPoolExecutor(max_workers=max(1, min(workers, len(ranges)))) as pool:
            futures = [pool.submit(job, i, s, e) for i, s, e in ranges]
            for future in as_completed(futures):
                future.result()
    except Exception:
        raise
    tmp = dest.with_name(dest.name + ".assembling")
    digest = hashlib.sha256()
    try:
        with open(tmp, "wb") as out_f:
            for i, start, end in ranges:
                part = _range_part_path(parts, i)
                with open(part, "rb") as in_f:
                    while True:
                        block = in_f.read(1024 * 1024)
                        if not block:
                            break
                        out_f.write(block)
                        digest.update(block)
        if digest.hexdigest() != model_file.sha256:
            raise DownloadError(f"sha256 mismatch for {model_file.name}")
        os.replace(tmp, dest)
    finally:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
    shutil.rmtree(parts, ignore_errors=True)
    if progress is not None:
        progress(total, total)


def verified_file(root: Path, item: ModelFile) -> bool:
    path = root / item.path
    return is_file_ready(path, item.size) and sha256_file(path) == item.sha256


def write_verified(root: Path, item: ModelFile, source: BinaryIO) -> None:
    """Publish only complete, pinned content, even if the source changes mid-copy."""
    dest = root / item.path
    dest.parent.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256()
    out = tempfile.NamedTemporaryFile(dir=dest.parent, delete=False)
    tmp = Path(out.name)
    try:
        with out:
            while block := source.read(1024 * 1024):
                if out.tell() + len(block) > item.size:
                    raise DownloadError(f"文件过大：{item.path}")
                digest.update(block)
                out.write(block)
            if out.tell() != item.size or digest.hexdigest() != item.sha256:
                raise DownloadError(f"文件校验失败：{item.path}")
        os.replace(tmp, dest)
    finally:
        tmp.unlink(missing_ok=True)


def install_sensevoice(root: Path, progress: ProgressFn | None = None) -> None:
    """Install from an explicit local directory or the official, pinned tarball."""
    supplied = os.getenv("YULIU_SENSEVOICE_DIR")
    try:
        missing = [item for item in SENSE_MODEL.files if not verified_file(root, item)]
        total = SENSE_MODEL.total_bytes if supplied or not missing else _SENSE_ARCHIVE.size
        if supplied:
            for item in missing:
                with (Path(supplied) / item.name).open("rb") as source:
                    write_verified(root, item, source)
        elif missing:
            with tempfile.TemporaryDirectory() as work:
                fetch_file(_SENSE_ARCHIVE, Path(work), progress=progress,
                           chunk_bytes=_SENSE_ARCHIVE.size)
                with tarfile.open(Path(work) / _SENSE_ARCHIVE.path, "r:bz2") as archive:
                    for item in missing:
                        member = archive.getmember(f"{_SENSE_PACK}/{item.name}")
                        if not member.isfile() or member.size != item.size:
                            raise DownloadError(f"归档成员无效：{item.name}")
                        with archive.extractfile(member) as source:
                            write_verified(root, item, source)
    except (OSError, EOFError, KeyError, tarfile.TarError, DownloadError) as exc:
        raise DownloadError(f"安装 SenseVoiceSmall 失败：{exc}") from exc
    if progress is not None:
        progress(total, total)


class ModelInstaller:
    """Install or verify a ModelSpec; safe to call from a worker thread."""

    def __init__(self, root: Path, *, chunk_bytes: int = 4 * 1024 * 1024, workers: int = 6):
        self.root = Path(root)
        self.chunk_bytes = chunk_bytes
        self.workers = workers

    def install(
        self,
        spec: ModelSpec,
        *,
        progress: ProgressFn | None = None,
        cancel: threading.Event | None = None,
    ) -> None:
        total = spec.total_bytes
        completed = 0
        last_report = [0.0]

        for model_file in spec.files:
            if cancel is not None and cancel.is_set():
                raise DownloadCancelled("cancelled")

            def file_progress(done: int, size: int, base: int = completed) -> None:
                nonlocal last_report
                if progress is not None:
                    now = time.monotonic()
                    if now - last_report[0] >= 0.08 or done >= size:
                        last_report[0] = now
                        progress(min(total, base + done), total)

            fetch_file(
                model_file,
                self.root,
                progress=file_progress,
                cancel=cancel,
                chunk_bytes=self.chunk_bytes,
                workers=self.workers,
            )
            completed += model_file.size
            if progress is not None:
                progress(min(total, completed), total)

    def verify(self, spec: ModelSpec, cancel: threading.Event | None = None) -> list[str]:
        """Return names of files that do not match their pinned digest."""
        bad: list[str] = []
        for f in spec.files:
            path = self.root / f.path
            if not path.is_file() or path.stat().st_size != f.size or sha256_file(path, cancel) != f.sha256:
                bad.append(f.name)
        return bad


def model_status(spec: ModelSpec, root: Path) -> tuple[bool, int]:
    """(ready by presence/size, missing bytes) without hashing large files."""
    missing = spec.missing_files(root)
    return not missing, sum(f.size for f in missing)


def human_bytes(n: int) -> str:
    value = float(n)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} GB"
