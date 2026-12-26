"""Stable GitHub releases only. No remote code or URLs from release notes."""
from __future__ import annotations

import hashlib
import json
import platform
import re
import sys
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


def _get(url: str):
    request = Request(url, headers={"User-Agent": f"Yuliu-Updater/{__version__}"})
    return build_opener(_GitHubRedirect).open(request, timeout=25)


def _read(url: str, limit: int) -> bytes:
    with _get(url) as response:
        data = response.read(limit + 1)
        if len(data) > limit:
            raise UpdateError("更新信息过大。")
        return data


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


def download(release: Release, folder: Path, progress) -> Path:
    """Use a private staging directory on the installation volume; never overwrite the live app."""
    path = folder / release.name
    sha = hashlib.sha256()
    count = 0
    with _get(release.url) as response, path.open("xb") as output:
        while chunk := response.read(256 * 1024):
            count += len(chunk)
            if count > release.size:
                raise UpdateError("下载大小超过发布记录。")
            output.write(chunk)
            sha.update(chunk)
            progress(count, release.size)
    if count != release.size or sha.hexdigest() != release.sha256:
        raise UpdateError("下载不完整或 SHA-256 不符，已取消更新。")
    return path
