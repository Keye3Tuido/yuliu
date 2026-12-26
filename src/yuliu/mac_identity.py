"""Check update continuity for Mac users before quitting or moving the installed app."""
from __future__ import annotations

import os
import plistlib
import stat
import subprocess
import zipfile
from pathlib import Path

from .updates import UpdateError

BUNDLE = "Yuliu.app"
BUNDLE_ID = "io.yuliu.app"


def _run(*args: str | Path) -> str:
    try:
        result = subprocess.run(args, capture_output=True, text=True, timeout=90, check=True)
    except (OSError, subprocess.SubprocessError) as exc:
        raise UpdateError("Mac 签名、身份或解压检查未通过，旧版未改动。") from exc
    return result.stdout + result.stderr


def _adhoc(app: Path) -> bool:
    rule = f'identifier "{BUNDLE_ID}"'
    _run("/usr/bin/codesign", "--verify", "--deep", "--strict", "-R=" + rule, app)
    return "Signature=adhoc" in _run("/usr/bin/codesign", "-dv", app).splitlines()


def _requirement(app: Path) -> str:
    text = _run("/usr/bin/codesign", "-d", "-r-", app)
    for line in text.splitlines():
        if line.startswith("designated => ") and "cdhash" not in line:
            return line.removeprefix("designated => ")
    raise UpdateError("无法确认原应用签名，已取消自动替换。")


def check_identity(installed: Path, candidate: Path, version: str) -> bool:
    """Return whether this update needs an explicit ad-hoc migration warning."""
    with (candidate / "Contents/Info.plist").open("rb") as stream:
        info = plistlib.load(stream)
    if (info.get("CFBundleIdentifier") != BUNDLE_ID or info.get("CFBundleExecutable") != BUNDLE[:-4]
            or info.get("CFBundleShortVersionString") != version):
        raise UpdateError("下载的应用标识或版本不符。")
    old, new = _adhoc(installed), _adhoc(candidate)
    if old and new:
        # Ad-hoc releases rely on the hard-coded GitHub origin + both SHA-256 checks.
        # This is not evidence that macOS will retain privacy permissions.
        return True
    if old != new:
        raise UpdateError("签名类型不同，不能直接覆盖。请保留原版并使用匹配的构建。")
    for app, previous in ((candidate, installed), (installed, candidate)):
        _run("/usr/bin/codesign", "--verify", "--strict", "-R=" + _requirement(previous), app)
    _run("/usr/sbin/spctl", "--assess", "--type", "execute", candidate)
    return False


def extract_mac(archive: Path) -> Path:
    # PyInstaller bundles contain framework symlinks. Only allow links within the app,
    # never symlink ancestors of another archive entry. ditto retains resource forks.
    links, paths = set(), set()
    size = 0
    with zipfile.ZipFile(archive) as z:
        for entry in z.infolist():
            path = Path(entry.filename)
            size += entry.file_size
            if (size > 2 * 1024**3 or path.is_absolute() or ".." in path.parts
                    or not path.parts or path.parts[0] not in (BUNDLE, "__MACOSX")):
                raise UpdateError("更新压缩包包含异常路径或大小。")
            paths.add(path)
            if stat.S_ISLNK(entry.external_attr >> 16):
                if entry.file_size > 4096 or path.parts[0] != BUNDLE:
                    raise UpdateError("无效的应用链接。")
                dest = Path(os.path.normpath(path.parent / os.fsdecode(z.read(entry))))
                if not dest.is_relative_to(BUNDLE):
                    raise UpdateError("更新包中的链接指向应用之外。")
                links.add(path)
        if any(links.intersection(p.parents) for p in paths):
            raise UpdateError("更新包试图穿过符号链接写入。")
    _run("/usr/bin/ditto", "-x", "-k", archive, archive.parent)
    return archive.parent / BUNDLE
