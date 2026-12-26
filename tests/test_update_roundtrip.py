"""Exercise the native updater on disposable fixtures, never the installed app or GitHub."""
import hashlib
import io
import json
import plistlib
import shlex
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from yuliu import __version__, mac_identity, update_install as install, update_ui as ui, updates as api

CHILD = Path(__file__).with_name("update_fixture.py")
MAC_EXE = Path("Contents/MacOS") / mac_identity.BUNDLE[:-4]


def build_mac(app, version):
    binary = app / MAC_EXE
    binary.parent.mkdir(parents=True)
    (app / "Contents/Info.plist").write_bytes(plistlib.dumps(dict(
        CFBundleExecutable=binary.name, CFBundleIdentifier=mac_identity.BUNDLE_ID,
        CFBundlePackageType="APPL", CFBundleShortVersionString=version, CFBundleVersion=version)))
    python = shlex.quote(sys.executable)
    script = f'#!/bin/sh\nexec {python} {shlex.quote(str(CHILD))} "$0" "$@"\n'
    binary.write_text(script)
    binary.chmod(0o755)
    subprocess.run(["/usr/bin/codesign", "--sign", "-", "--force", str(app)], check=True)


@pytest.fixture(scope="module")
def windows_exe(tmp_path_factory):
    if sys.platform != "win32":
        return None
    folder = tmp_path_factory.mktemp("win-fixture")
    subprocess.run([sys.executable, "-m", "PyInstaller", "--onefile", "--noconfirm",
                    "--log-level", "WARN", "--noupx", "--name", "upgrade-probe",
                    "--paths", str(Path(__file__).parents[1] / "src"), str(CHILD)],
                   cwd=folder, check=True, timeout=300)
    return folder / "dist/upgrade-probe.exe"


def stage_and_restart(root):
    """Run as the outgoing process, so the real OS helper has to wait for its exit."""
    name = api.platform_asset()
    target = root / (mac_identity.BUNDLE if name == api.MAC else "portable copy.exe")
    sys.frozen = True
    sys.executable = str(target / MAC_EXE if name == api.MAC else target)
    if name == api.MAC:
        # Do not register a second copy of the real bundle ID in LaunchServices.
        launcher = '"$target/Contents/MacOS/' + MAC_EXE.name + '"'
        install.MAC_SWAP = install.MAC_SWAP.replace('/usr/bin/open -n "$target" --args', launcher).replace(
            '/usr/bin/open -n "$target"', launcher)
        assert "/usr/bin/open" not in install.MAC_SWAP
    data = (root / name).read_bytes()
    release = api.Release(__version__, name, len(data), hashlib.sha256(data).hexdigest(), "v" + __version__)
    assets = [dict(name=n, state="uploaded", digest="sha256:" + release.sha256, size=len(data),
                   browser_download_url=release.url.replace(name, n)) for n in (name, api.SUMS)]
    metadata = dict(draft=False, prerelease=False, tag_name="v" + release.version, assets=assets)
    files = {release.url: data, assets[1]["browser_download_url"]: f"{release.sha256}  {name}".encode()}
    platform_id, arch = ("macos", "arm64") if name == api.MAC else ("windows", "x64")
    entry = dict(platform=platform_id, arch=arch, version=release.version, name=name, size=len(data),
                 sha256=release.sha256, url=release.url)
    inventory = dict(schema=1, kind="release-inventory", batch=release.tag, platforms=[entry])
    raw = json.dumps(inventory).encode()
    manifest_url = release.url.replace(name, api.INVENTORY)
    assets.append(dict(name=api.INVENTORY, state="uploaded", digest="sha256:" + hashlib.sha256(raw).hexdigest(),
                       size=len(raw), browser_download_url=manifest_url))
    files[manifest_url] = raw
    files[api.LATEST] = json.dumps(metadata).encode()
    api.__version__ = "0.0.1"
    api._get = lambda url: io.BytesIO(files[url])
    host = SimpleNamespace(config=SimpleNamespace(auto_update=True), window=Mock(), tray=None)
    manager = SimpleNamespace(host=host, window=host.window, ready=None, busy=False, closed=False)
    manager.cancel = threading.Event()
    manager.check = lambda **args: ui.UpdateManager.check(manager, **args)

    def run(key, worker):
        assert key == ui.KEY
        result = worker(Mock())
        ui.UpdateManager.finished(manager, True, result)

    host.tasks = SimpleNamespace(run=run)
    ui.UpdateManager.automatic(manager)
    assert manager.ready and manager.ready.release == release, host.window.mock_calls
    assert install.installation() == target
    print("AUTO_CHECK_DOWNLOAD_VERIFY_OK", flush=True)
    if sys.platform == "win32":
        if (root / "tamper").is_file():
            # Corrupt only the disposable staged copy, after both download checks.
            with (manager.ready.stage / name).open("ab") as staged:
                staged.write(b"!")
        # The outgoing process exits before the helper. Keep both streams out of its
        # capture pipes so pytest can report PowerShell and child startup failures.
        spawn = subprocess.Popen

        def trace_helper(*args, **kwargs):
            with (root / "helper.log").open("wb") as log:
                return spawn(*args, **dict(kwargs, stdout=log, stderr=log))

        with patch.object(subprocess, "Popen", trace_helper):
            install.restart(manager.ready)
    else:
        install.restart(manager.ready)


@pytest.mark.skipif(not api.platform_asset(), reason="requires native arm64 Mac or x64 Windows")
@pytest.mark.parametrize("starts", [True, False], ids=["restart", "rollback"])
def test_native_update_roundtrip(tmp_path, windows_exe, starts):
    root = tmp_path / "更新 test space"
    root.mkdir()
    sentinel = root / "settings-and-models"
    sentinel.write_bytes(b"must survive")
    if not starts:
        (root / "refuse").touch()
    if sys.platform == "darwin":
        target = root / mac_identity.BUNDLE
        build_mac(target, "0.0.1")
        new = tmp_path / mac_identity.BUNDLE
        build_mac(new, __version__)
        subprocess.run(["/usr/bin/ditto", "-c", "-k", "--keepParent", str(new), str(root / api.MAC)], check=True)
    else:
        target = root / "portable copy.exe"
        shutil.copyfile(windows_exe, target)
        shutil.copyfile(windows_exe, root / api.WINDOWS)
    original_inode = target.stat().st_ino
    result = subprocess.run([sys.executable, str(Path(__file__).resolve()), str(root)],
                            timeout=120, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert "AUTO_CHECK_DOWNLOAD_VERIFY_OK" in result.stdout
    marker = root / ("restarted" if starts else "restored")
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        stages = list(root.glob(".yuliu-update-*"))
        if marker.exists() and (not starts or not stages):
            break
        time.sleep(0.15)
    if not marker.is_file():
        log = root / "helper.log"
        detail = log.read_bytes().decode("utf-8", errors="replace")[-3000:] if log.is_file() else ""
        pytest.fail(f"No {marker.name}; target changed={target.stat().st_ino != original_inode}; "
                    f"files={[str(p.relative_to(root)) for p in root.rglob('*')]}; helper={detail}")
    print(sys.platform, "auto-check, verified download, swap,", marker.name, "OK")
    assert (target.stat().st_ino != original_inode) == starts
    assert sentinel.read_bytes() == b"must survive"
    assert not (root / ("restored" if starts else "restarted")).exists()
    if starts:
        assert not stages
    else:
        assert len(stages) == 1 and not (stages[0] / "started").exists()
    if sys.platform == "darwin":
        info = plistlib.loads((target / "Contents/Info.plist").read_bytes())
        assert info["CFBundleShortVersionString"] == (__version__ if starts else "0.0.1")


@pytest.mark.skipif(sys.platform != "win32", reason="requires Windows PowerShell")
def test_windows_rechecks_before_swap(tmp_path, windows_exe):
    root = tmp_path / "校验 test space"
    root.mkdir()
    target = root / "portable copy.exe"
    shutil.copyfile(windows_exe, target)
    shutil.copyfile(windows_exe, root / api.WINDOWS)
    original = target.stat().st_ino
    (root / "tamper").touch()
    result = subprocess.run([sys.executable, str(Path(__file__).resolve()), str(root)],
                            timeout=120, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert "AUTO_CHECK_DOWNLOAD_VERIFY_OK" in result.stdout
    deadline = time.monotonic() + 30
    log = root / "helper.log"
    while time.monotonic() < deadline:
        if log.exists() and b"Staged SHA256 mismatch" in log.read_bytes():
            break
        time.sleep(0.15)
    assert b"Staged SHA256 mismatch" in log.read_bytes(), log.read_bytes()[-1500:]
    assert target.stat().st_ino == original
    assert not list(root.glob("*-entry"))
    assert not list(root.rglob("previous.exe"))
    print("win32 changed package refused before swap OK")


if __name__ == "__main__":
    stage_and_restart(Path(sys.argv[1]))
