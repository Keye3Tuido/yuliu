"""Managed local llama.cpp server for low-latency offline text correction."""
from __future__ import annotations

import os
import secrets
import shutil
import socket
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .correction import check_llm_health
from .models import LLM_MODEL, ModelFile, ModelInstaller, ModelSpec, fetch_file

RUNTIME_RELEASE = "b13710"
_MACOS_SHA256 = "b7230e12bf630c17c6a152aed77c5c9f9e2e154203013c0e54d5c1be7febb55d"
ProxyPrefix = "https://ghproxy.net/"


def _github(url: str) -> tuple[str, str]:
    return (ProxyPrefix + url, url)


@dataclass(frozen=True)
class RuntimeSpec:
    id: str
    archive: ModelFile
    destination: str
    server_name: str


def runtime_spec() -> RuntimeSpec | None:
    if sys.platform == "win32":
        archive = ModelFile(
            f"runtime/llama-{RUNTIME_RELEASE}-win-cpu-x64.zip",
            27791539,
            "bcb60afc6f5d6ef4bb534fc150429d91862a2d1596aa6a7994a03464664593b8",
            _github(
                f"https://github.com/ggml-org/llama.cpp/releases/download/{RUNTIME_RELEASE}/"
                f"llama-{RUNTIME_RELEASE}-bin-win-cpu-x64.zip"
            ),
        )
        return RuntimeSpec(
            id="llama-cpp-win-cpu-x64",
            archive=archive,
            destination=f"runtime/llama-{RUNTIME_RELEASE}-win-cpu-x64",
            server_name="llama-server.exe",
        )
    if sys.platform == "darwin" and os.uname().machine == "arm64":
        if not _MACOS_SHA256:
            return None
        archive = ModelFile(
            f"runtime/llama-{RUNTIME_RELEASE}-macos-arm64.tar.gz",
            17924224,
            _MACOS_SHA256,
            _github(
                f"https://github.com/ggml-org/llama.cpp/releases/download/{RUNTIME_RELEASE}/"
                f"llama-{RUNTIME_RELEASE}-bin-macos-arm64.tar.gz"
            ),
        )
        return RuntimeSpec(
            id="llama-cpp-macos-arm64",
            archive=archive,
            destination=f"runtime/llama-{RUNTIME_RELEASE}-macos-arm64",
            server_name="llama-server",
        )
    return None


def find_llama_server(models_root: Path) -> Path | None:
    override = os.environ.get("YULIU_LLAMA_SERVER")
    if override and Path(override).is_file():
        return Path(override)
    spec = runtime_spec()
    if spec is not None:
        candidate = Path(models_root) / spec.destination / spec.server_name
        if candidate.is_file():
            return candidate
    exe_name = "llama-server.exe" if sys.platform == "win32" else "llama-server"
    root = Path(models_root) / "runtime"
    if root.is_dir():
        for candidate in root.rglob(exe_name):
            if candidate.is_file():
                return candidate
    return None


def runtime_ready(models_root: Path) -> bool:
    return find_llama_server(models_root) is not None


def llm_model_path(models_root: Path) -> Path:
    return Path(models_root) / LLM_MODEL.files[0].path


def llm_available(models_root: Path) -> tuple[bool, str]:
    if find_llama_server(models_root) is None:
        return False, "尚未安装本地修正运行时"
    path = llm_model_path(models_root)
    if not path.is_file() or path.stat().st_size != LLM_MODEL.files[0].size:
        return False, "尚未安装本地修正模型"
    return True, ""


def _safe_zip_extract(archive: Path, destination: Path) -> None:
    destination_resolved = destination.resolve()
    with zipfile.ZipFile(archive) as zf:
        for member in zf.infolist():
            target = (destination / member.filename).resolve()
            if not (target == destination_resolved or destination_resolved in target.parents):
                raise RuntimeError("压缩包包含不安全的路径")
        zf.extractall(destination)


def _safe_tar_extract(archive: Path, destination: Path) -> None:
    with tarfile.open(archive, "r:gz") as tf:
        for member in tf.getmembers():
            target = (destination / member.name).resolve()
            if not (target == destination.resolve() or destination.resolve() in target.parents):
                raise RuntimeError("压缩包包含不安全的路径")
        try:
            tf.extractall(destination, filter="data")
        except TypeError:
            tf.extractall(destination)


def extract_runtime_archive(archive: Path, destination: Path, server_name: str) -> Path:
    """Extract safely and normalise a possible single top-level directory."""
    destination = Path(destination)
    existing = destination / server_name
    if existing.is_file():
        return existing
    parent = destination.parent
    parent.mkdir(parents=True, exist_ok=True)
    temp = Path(tempfile.mkdtemp(prefix=".extract-", dir=str(parent)))
    try:
        if archive.suffix.lower() == ".zip":
            _safe_zip_extract(archive, temp)
        else:
            _safe_tar_extract(archive, temp)
        direct = temp / server_name
        if direct.is_file():
            payload = temp
        else:
            matches = sorted(temp.rglob(server_name), key=lambda p: len(p.parts))
            if not matches:
                raise RuntimeError("运行时压缩包中没有 llama-server")
            payload = matches[0].parent
            # Some archives nest files under a version directory.
            if payload != temp and not (payload / "llama-server.exe").exists():
                # Payload itself still contains the executable; use its dir.
                pass
        if destination.exists():
            shutil.rmtree(destination)
        if payload == temp:
            temp = temp.rename(parent / (".ready-" + destination.name))
            payload = temp
        shutil.move(str(payload), str(destination))
        found = destination / server_name
        if not found.is_file():
            candidates = list(destination.rglob(server_name))
            if not candidates:
                raise RuntimeError("运行时解压后缺少 llama-server")
            # Move nested directory contents up so later starts are simple.
            nested_root = candidates[0].parent
            for child in list(nested_root.iterdir()):
                shutil.move(str(child), str(destination / child.name))
            if sys.platform != "win32":
                found.chmod(0o755)
        else:
            if sys.platform != "win32":
                found.chmod(0o755)
        return destination / server_name
    finally:
        if temp.exists():
            shutil.rmtree(temp, ignore_errors=True)


def install_runtime(
    models_root: Path,
    *,
    progress: Callable[[int, int], None] | None = None,
    cancel: threading.Event | None = None,
) -> Path:
    spec = runtime_spec()
    if spec is None:
        raise RuntimeError("当前平台没有自动配置的 llama.cpp 运行时")
    root = Path(models_root)
    installer = ModelInstaller(root, workers=4)
    installer.install(
        ModelSpec(
            id=spec.id,
            title="llama.cpp server",
            description="Local OpenAI-compatible server for the correction model.",
            license="MIT",
            homepage="https://github.com/ggml-org/llama.cpp",
            files=(spec.archive,),
        ),
        progress=progress,
        cancel=cancel,
    )
    archive = root / spec.archive.path
    return extract_runtime_archive(archive, root / spec.destination, spec.server_name)


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class LlamaServerManager:
    """Own a loopback-only llama-server process for this app instance."""

    def __init__(self, models_root: Path, *, threads: int = 4):
        self.models_root = Path(models_root)
        self.threads = max(1, min(16, threads))
        self.process: subprocess.Popen | None = None
        self.base_url = ""
        self.api_key = ""
        self._active_model: Path | None = None
        self._lock = threading.Lock()

    def _server_path(self) -> Path:
        path = find_llama_server(self.models_root)
        if path is None:
            raise RuntimeError("未找到 llama-server。请先在设置中安装本地修正运行时。")
        return path

    def _model_path(self) -> Path:
        path = llm_model_path(self.models_root)
        if not path.is_file():
            raise RuntimeError("未找到本地修正模型。请先在设置中下载模型。")
        return path

    def check_ready(self) -> bool:
        return bool(self.base_url and self.api_key and check_llm_health(self.base_url, 0.8, self.api_key))

    def ensure_running(self, timeout: float = 75.0, *, model_path: Path | None = None) -> tuple[str, str]:
        with self._lock:
            model = Path(model_path).expanduser().resolve() if model_path is not None else self._model_path()
            if not model.is_file():
                raise RuntimeError(f"未找到本地修正模型：{model}")
            if (self.process is not None and self.process.poll() is None and self.check_ready()
                    and self._active_model == model):
                return self.base_url, self.api_key
            self._terminate_locked()
            server = self._server_path()
            port = _free_port()
            base_url = f"http://127.0.0.1:{port}"
            api_key = secrets.token_urlsafe(24)
            args = [
                str(server),
                "-m", str(model),
                "--host", "127.0.0.1",
                "--port", str(port),
                "-c", "6144",  # Room for the per-card Unicode prompt, utterance and translation.
                "-t", str(self.threads),
                "--parallel", "1",
                "--no-webui",
                "--api-key", api_key,
                "--cors-origins", "localhost",
                "--log-disable",
            ]
            if "qwen3" in model.name.lower():
                args += ["--reasoning-budget", "0"]
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0
            env = os.environ.copy()
            env.setdefault("LLAMA_ARG_LOG_DISABLE", "1")
            self.process = subprocess.Popen(
                args,
                cwd=str(server.parent),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=creationflags,
                start_new_session=(sys.platform != "win32"),
                env=env,
            )
            self._active_model = model
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                if self.process.poll() is not None:
                    code = self.process.returncode
                    self.process = None
                    self._active_model = None
                    raise RuntimeError(f"本地修正服务启动失败（退出码 {code}）")
                if check_llm_health(base_url, 0.7, api_key):
                    self.base_url = base_url
                    self.api_key = api_key
                    return base_url, api_key
                time.sleep(0.18)
            self._terminate_locked()
            raise RuntimeError("本地修正服务启动超时；请检查内存是否充足或重新安装运行时。")

    def _terminate_locked(self) -> None:
        proc = self.process
        self.process = None
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=3)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
        self.base_url = ""
        self.api_key = ""
        self._active_model = None

    def stop(self) -> None:
        with self._lock:
            self._terminate_locked()
