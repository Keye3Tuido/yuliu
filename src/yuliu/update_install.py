"""Stage on the destination volume, then let an OS helper wait for the frozen app to quit."""
from __future__ import annotations

import errno
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QSettings

from . import __version__
from .mac_identity import BUNDLE, check_identity, extract_mac
from .updates import MAC, WINDOWS, Release, UpdateError, download, platform_asset


def installation() -> Path | None:
    if not getattr(sys, "frozen", False):
        return None
    exe = Path(sys.executable).absolute()
    if platform_asset() == WINDOWS and exe.suffix.lower() == ".exe":
        return exe
    if platform_asset() == MAC and exe.parts[-3:-1] == ("Contents", "MacOS"):
        app = exe.parents[2]
        if app.suffix == ".app" and "/AppTranslocation/" not in str(app):
            return app
    return None


def _check_exe(file: Path) -> None:
    with file.open("rb") as stream:
        if stream.read(2) == b"MZ":
            stream.seek(60)
            stream.seek(int.from_bytes(stream.read(4), "little"))
            if stream.read(6) == b"PE\0\0\x64\x86":
                return
    raise UpdateError("更新包不是有效的 Windows x64 程序。")


@dataclass(frozen=True)
class PendingUpdate:
    release: Release
    target: Path
    stage: Path
    temporary_identity: bool = False

    def discard(self) -> None:
        shutil.rmtree(self.stage, ignore_errors=True)


def storage_error(exc: OSError) -> UpdateError:
    if exc.errno in (errno.ENOSPC, getattr(errno, "EDQUOT", -1)) or getattr(exc, "winerror", None) == 112:
        return UpdateError("安装磁盘空间或配额不足，请清理空间后重试。")
    if isinstance(exc, PermissionError) or exc.errno == errno.EROFS:
        return UpdateError("安装目录只读或没有写入权限，请移至可写目录或手动更新。")
    if isinstance(exc, (FileNotFoundError, NotADirectoryError)):
        return UpdateError("安装目录或更新文件已不存在，请确认安装位置后重试。")
    return UpdateError("无法读写更新暂存文件，请检查安装磁盘是否可用。")


def _check_space(stage: Path, required: int) -> None:
    # Keep headroom for filesystem overhead, receipts and the swap helper.
    required += 16 * 1024**2
    free = shutil.disk_usage(stage).free
    if free < required:
        raise UpdateError(f"安装磁盘空间不足，需要约 {required / 1024**2:.0f} MiB，"
                          f"当前可用 {free / 1024**2:.0f} MiB。")


def prepare(release: Release, progress) -> PendingUpdate:
    target = installation()
    if target is None or target.is_symlink() or release.name != platform_asset():
        raise UpdateError("请将正式版移到可写的安装目录后重试。")
    try:
        stage = Path(tempfile.mkdtemp(prefix=".yuliu-update-", dir=target.parent))
    except OSError as exc:
        raise storage_error(exc) from exc
    temporary_identity = False
    try:
        _check_space(stage, release.size)
        file = download(release, stage, progress)
        progress(0, 0)
        if release.name == MAC:
            with zipfile.ZipFile(file) as archive:
                _check_space(stage, sum(entry.file_size for entry in archive.infolist()))
            temporary_identity = check_identity(target, extract_mac(file), release.version)
            file.unlink()
        else:
            _check_space(stage, 0)
            _check_exe(file)
        return PendingUpdate(release, target, stage, temporary_identity)
    except Exception as exc:
        shutil.rmtree(stage, ignore_errors=True)
        if isinstance(exc, OSError):
            raise storage_error(exc) from exc
        if isinstance(exc, zipfile.BadZipFile):
            raise UpdateError("Mac 更新压缩包损坏，已拒绝安装。") from exc
        raise


def confirm_start(token: str) -> bool:
    # A child may only acknowledge an existing, version-bound sibling stage.
    target = installation()
    if not target or not token.startswith(".yuliu-update-") or not token.isascii():
        return False
    if not token.removeprefix(".yuliu-update-").replace("_", "").isalnum():
        return False
    stage = target.parent / token
    try:
        if not stage.is_symlink() and (stage / "version").read_text(encoding="ascii") == __version__:
            (stage / "started").touch(exist_ok=False)
            return True
    except (OSError, UnicodeError):
        pass
    return False


def consume_repair_choice(token: str) -> bool:
    """Only consume after validating the one-time startup receipt."""
    if sys.platform != "darwin":
        return False
    settings = QSettings()
    if settings.value("updates/repairAX") != token + ":" + __version__:
        return False
    settings.remove("updates/repairAX")
    settings.sync()
    return settings.status() == QSettings.Status.NoError


def restart(update: PendingUpdate, *, repair_access: bool = False) -> None:
    target, stage, release = update.target, update.stage, update.release
    if target != installation() or stage.parent != target.parent or stage.is_symlink():
        raise UpdateError("安装目录已变化，请重新检查。")
    (stage / "version").write_text(release.version, encoding="ascii")
    env = dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1")
    kwargs = dict(cwd=target.parent, env=env, stdin=subprocess.DEVNULL,
                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if release.name == MAC:
        if check_identity(target, stage / BUNDLE, release.version) != update.temporary_identity:
            raise UpdateError("安装身份已变化，请重新检查。")
        if repair_access and update.temporary_identity:
            # Only the old app can carry the user's choice over, not a CLI argument.
            settings = QSettings()
            settings.setValue("updates/repairAX", stage.name + ":" + release.version)
            settings.sync()
            if settings.status() != QSettings.Status.NoError:
                raise UpdateError("未能保存本次授权修复选择，尚未替换。")
        args = ["/bin/bash", "-c", MAC_SWAP, "update", str(target), str(stage),
                str(os.getpid()), stage.name, str(target.stat().st_ino)]
        subprocess.Popen(args, start_new_session=True, **kwargs)
    elif release.name == WINDOWS:
        ps = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        if not ps.is_file():
            raise UpdateError("未找到系统 PowerShell，请在发布页手动更新。")
        env.update(YULIU_TARGET=str(target), YULIU_STAGE=str(stage), YULIU_PARENT=str(os.getpid()),
                   YULIU_SHA=release.sha256, YULIU_TOKEN=stage.name)
        subprocess.Popen([str(ps), "-NoProfile", "-NonInteractive", "-Command", WINDOWS_SWAP],
                         creationflags=subprocess.CREATE_NO_WINDOW, **kwargs)
    else:
        raise UpdateError("更新包与当前平台不匹配。")


MAC_SWAP = r'''
set -eu
target=$1; stage=$2; pid=$3; token=$4; old_id=$5
new="$stage/Yuliu.app"
backup="$stage/previous.bundle"
for ((i=0; i<300; i++)); do
    kill -0 "$pid" 2>/dev/null || break
    /bin/sleep 0.1
done
if kill -0 "$pid" 2>/dev/null; then exit 1; fi
[[ "$(/usr/bin/stat -f %i "$target")" == "$old_id" ]] || exit 2
/bin/mv "$target" "$backup"
if /bin/mv "$new" "$target" && /usr/bin/open -n "$target" --args --update-token "$token"; then
    for ((i=0; i<600; i++)); do
        if [[ -f "$stage/started" ]]; then
            /bin/rm -rf -- "$stage"
            exit 0
        fi
        /bin/sleep 0.1
    done
    # A slow but running application must never be replaced underneath the user.
    if /usr/bin/pgrep -x Yuliu >/dev/null; then exit 3; fi
fi
if [[ -e "$target" ]]; then /bin/mv "$target" "$stage/rejected.bundle"; fi
/bin/mv "$backup" "$target"
/usr/bin/open -n "$target"
'''

WINDOWS_SWAP = r'''
$ErrorActionPreference = 'Stop'
$target = $env:YULIU_TARGET
$stage = $env:YULIU_STAGE
$new = Join-Path $stage 'Yuliu-Windows-x64.exe'
$backup = Join-Path $stage 'previous.exe'
$ready = Join-Path $stage 'started'
$proc = Get-Process -Id $env:YULIU_PARENT -ErrorAction SilentlyContinue
if ($proc -and !$proc.WaitForExit(30000)) { throw 'Previous process did not exit' }
# Windows PowerShell can run without the Get-FileHash cmdlet. Keep the final check fail-closed.
$sha256 = [System.Security.Cryptography.SHA256]::Create()
try {
    $inputFile = [IO.File]::OpenRead($new)
    try { $digest = [BitConverter]::ToString($sha256.ComputeHash($inputFile)).Replace('-', '') }
    finally { $inputFile.Dispose() }
} finally { $sha256.Dispose() }
if ($digest -ne $env:YULIU_SHA) { throw 'Staged SHA256 mismatch' }
# The PyInstaller onefile bootloader can outlive the GUI and briefly lock the image.
for ($i=0; $i -lt 100; $i++) {
    try {
        [IO.File]::Replace($new, $target, $backup)
        break
    } catch [IO.IOException] { Start-Sleep -Milliseconds 150 }
}
if (!(Test-Path -LiteralPath $backup)) { throw 'Cannot replace the installed executable' }
try {
    $child = Start-Process -FilePath $target -ArgumentList @('--update-token', $env:YULIU_TOKEN) -PassThru
    for ($i=0; $i -lt 600; $i++) {
        if (Test-Path -LiteralPath $ready) {
            Remove-Item -LiteralPath $stage -Force -Recurse
            exit 0
        }
        if ($child.HasExited) { break }
        Start-Sleep -Milliseconds 100
    }
    if (!$child.HasExited) { exit 4 }
} catch { if ($child -and !$child.HasExited) { exit 4 } }
[IO.File]::Replace($backup, $target, (Join-Path $stage 'failed.exe'))
Start-Process -FilePath $target
'''
