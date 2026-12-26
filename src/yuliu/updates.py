"""Stable GitHub releases only. No remote code or URLs from release notes."""
from __future__ import annotations

import hashlib
import json
import platform
import re
import socket
import ssl
import sys
import time
from http.client import HTTPException
from urllib.error import HTTPError, URLError
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from . import __version__

REPO = "Keye3Tuido/yuliu"
LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"
PAGE = f"https://github.com/{REPO}/releases/latest"
MAC = "Yuliu-macOS-arm64.zip"
WINDOWS = "Yuliu-Windows-x64.exe"
SUMS = "SHA256SUMS.txt"
INVENTORY = "platform-versions.json"
_PLATFORMS = {MAC: ("macos", "arm64"), WINDOWS: ("windows", "x64")}
_MAX_SIZE = 1536 * 1024 * 1024  # Three bundled models; match scripts/prepare_release.py.


class UpdateError(Exception):
    """Short, non-sensitive status suitable for display in Settings."""


@dataclass(frozen=True)
class Release:
    version: str
    name: str
    size: int
    sha256: str
    tag: str

    @property
    def url(self) -> str:
        return f"https://github.com/{REPO}/releases/download/{self.tag}/{self.name}"


def platform_asset() -> str | None:
    arch = platform.machine().lower()
    if sys.platform == "win32" and arch in ("amd64", "x86_64"):
        return WINDOWS
    if sys.platform == "darwin" and arch == "arm64":
        return MAC
    return None


def _version(value: str) -> tuple[int, ...]:
    if not re.fullmatch(r"(?:0|[1-9][0-9]{0,8})(?:\.(?:0|[1-9][0-9]{0,8})){2}", value):
        raise UpdateError("无法识别版本号。")
    return tuple(map(int, value.split(".")))


class _GitHubRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        url = urlsplit(newurl)
        if url.scheme != "https" or url.netloc not in {
            "release-assets.githubusercontent.com", "objects.githubusercontent.com",
            "github.com", "api.github.com",
        }:
            raise UpdateError("已拒绝非 GitHub 下载地址。")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class _Interrupted(UpdateError):
    """A transient transfer failure; preserve any previously received bytes."""


class _InvalidPackage(UpdateError):
    """A broken response; never append more bytes to this copy."""


def _network(operation, *args):
    # Only wrap socket operations. Local disk failures and cancellation must not retry.
    try:
        return operation(*args)
    except HTTPError as exc:
        exc.close()
        if exc.code == 416:
            raise _InvalidPackage("服务器拒绝续传（HTTP 416）。") from exc
        error = _Interrupted if exc.code in (408, 429, 500, 502, 503, 504) else UpdateError
        raise error(f"GitHub 更新请求失败（HTTP {exc.code}），请检查网络或代理后重试。") from exc
    except (OSError, HTTPException) as exc:
        cause = exc.reason if isinstance(exc, URLError) else exc
        if isinstance(cause, ssl.SSLCertVerificationError):
            raise UpdateError("GitHub 证书验证失败，请检查系统时间与代理证书。") from exc
        if isinstance(cause, socket.gaierror):
            reason = "无法解析 GitHub 域名"
        elif isinstance(cause, TimeoutError):
            reason = "连接 GitHub 超时"
        else:
            reason = "GitHub 连接失败或中断"
        raise _Interrupted(f"{reason}，请检查网络或代理后重试。") from exc


def _get(url: str, offset: int = 0):
    headers = {"User-Agent": f"Yuliu-Updater/{__version__}", "Accept-Encoding": "identity",
               "Cache-Control": "no-cache"}
    if offset:
        headers["Range"] = f"bytes={offset}-"
    request = Request(url, headers=headers)
    return build_opener(_GitHubRedirect).open(request, timeout=25)


def _read(url: str, limit: int) -> bytes:
    for attempt in range(3):
        try:
            with _network(_get, url) as response:
                data = _network(response.read, limit + 1)
                if len(data) > limit:
                    raise UpdateError("更新信息过大。")
                if getattr(response, "length", 0):
                    raise _Interrupted("GitHub 更新信息传输不完整。")
                return data
        except _Interrupted:
            if attempt == 2:
                raise
            time.sleep(0.5 * (attempt + 1))


def check_latest() -> Release | None:
    name = platform_asset()
    if not name:
        raise UpdateError("当前架构暂无自动更新包。")
    data = json.loads(_read(LATEST, 1024 * 1024))
    if data.get("draft") is not False or data.get("prerelease") is not False:
        return None
    tag = data["tag_name"]
    if not re.fullmatch(r"v[0-9]+[.][0-9]+[.][0-9]+|batch-[0-9]{4}-[0-9]{2}-[0-9]{2}-[0-9]{2,}", tag):
        return None
    assets = data["assets"]

    def asset(filename: str) -> dict:
        matches = [a for a in assets if a["name"] == filename and a["state"] == "uploaded"]
        url = f"https://github.com/{REPO}/releases/download/{tag}/{filename}"
        if len(matches) != 1 or matches[0]["browser_download_url"] != url:
            raise UpdateError("新版发布文件不完整，已保留当前版本。")
        return matches[0]

    manifest = asset(INVENTORY)
    raw = _read(manifest["browser_download_url"], 65536)
    if manifest.get("size") != len(raw) or manifest.get("digest") != "sha256:" + hashlib.sha256(raw).hexdigest():
        raise UpdateError("平台版本清单校验失败。")
    inventory = json.loads(raw)
    if (inventory.get("schema") != 1 or inventory.get("kind") != "release-inventory"
            or inventory.get("batch") != tag or not isinstance(inventory.get("platforms"), list)):
        raise UpdateError("平台版本清单与发布批次不匹配。")
    entries = [p for p in inventory["platforms"] if isinstance(p, dict)
               and (p.get("platform"), p.get("arch")) == _PLATFORMS[name]]
    if len(entries) != 1:
        raise UpdateError("发布清单缺少本平台的唯一版本记录。")
    entry = entries[0]
    version = entry.get("version")
    if not isinstance(version, str):
        raise UpdateError("平台版本号无效。")
    if _version(version) <= _version(__version__):
        return None

    package = asset(name)
    digest = package.get("digest") or ""
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", digest) or not 0 < package["size"] <= _MAX_SIZE:
        raise UpdateError("更新包缺少有效的 GitHub 校验信息。")
    if (entry.get("name") != name or entry.get("url") != package["browser_download_url"]
            or entry.get("size") != package["size"] or entry.get("sha256") != digest[7:]):
        raise UpdateError("本平台更新包与版本清单不一致。")
    sums = _read(asset(SUMS)["browser_download_url"], 16384).decode("utf-8-sig").splitlines()
    hashes = [parts[0] for line in sums if len(parts := line.split()) == 2 and parts[1] == name]
    if hashes != [digest[7:]]:
        raise UpdateError("GitHub 和发布清单的 SHA-256 不一致。")
    return Release(version, name, package["size"], digest[7:], tag)


def _digest(file: Path) -> str:
    digest = hashlib.sha256()
    with file.open("rb") as stream:
        while block := stream.read(1024 * 1024):
            digest.update(block)
    return digest.hexdigest()


def _check_response(response, offset: int, total: int) -> int:
    headers = getattr(response, "headers", {})
    status = getattr(response, "status", 200)
    if headers.get("Content-Type", "").split(";")[0].lower() in ("text/html", "application/json"):
        raise _InvalidPackage("收到网页或错误信息而非更新包，请检查代理或网络登录状态。")
    if status == 206:
        if not offset or headers.get("Content-Range") != f"bytes {offset}-{total - 1}/{total}":
            raise _InvalidPackage("GitHub 续传范围与更新包不符。")
    elif status == 200 and not headers.get("Content-Range"):
        offset = 0  # Some proxies ignore Range and return the entire file.
    else:
        raise _InvalidPackage("更新包响应状态或范围异常。")
    if headers.get("Content-Length", str(total - offset)) != str(total - offset):
        raise _InvalidPackage("更新包响应大小与发布记录不符。")
    return offset


def download(release: Release, folder: Path, progress) -> Path:
    """Resume only our own in-flight transfer in a private, exclusive stage."""
    path = folder / release.name
    count = 0
    restarted = False
    with path.open("xb") as output:
        for attempt in range(4):
            if attempt:
                progress(count, release.size)
                time.sleep(0.5 * attempt)
            try:
                args = (release.url, count) if count else (release.url,)
                with _network(_get, *args) as response:
                    if count != _check_response(response, count, release.size):
                        count = 0
                    if not count:
                        output.seek(0)
                        output.truncate()
                    while chunk := _network(response.read, 64 * 1024):
                        if count + len(chunk) > release.size:
                            raise _InvalidPackage("下载大小超过发布记录。")
                        output.write(chunk)
                        count += len(chunk)
                        progress(count, release.size)
                if count != release.size:
                    raise _Interrupted(f"下载中断，仅收到 {count}/{release.size} 字节，请检查网络或代理。")
                output.flush()
                if _digest(path) != release.sha256:
                    raise _InvalidPackage("更新包 SHA-256 不符，已拒绝安装。")
                return path
            except _Interrupted:
                if attempt == 3:
                    raise
                if count == release.size:
                    count = 0
            except _InvalidPackage:
                if restarted or attempt == 3:
                    raise
                restarted = True
                count = 0
