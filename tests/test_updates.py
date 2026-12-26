import hashlib
import io
import json
import plistlib
import subprocess
import sys
import zipfile
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from PySide6.QtCore import QSettings

from yuliu import mac_identity as identity, update_install as install, updates as api
from yuliu.app import YuliuApp
from yuliu.system.macos import MacInput


@pytest.mark.parametrize("trusted,consent,receipt,expected", [
    (True, True, True, 0), (False, False, True, 0),
    (False, True, False, 0), (False, True, True, 1),
])
def test_update_repairs_only_stale_opted_in_grant(monkeypatch, trusted, consent, receipt, expected):
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(install, "__version__", "1.2.3")
    monkeypatch.setattr("yuliu.app.confirm_start", lambda _: receipt)
    monkeypatch.setattr("yuliu.app.consume_repair_choice", lambda _: consent)
    app = Mock(_hotkeys_started=False, _hotkeys_disabled=False, _renew_sent=False)
    app._input.permissions_ok.return_value = trusted, ""
    app._hotkeys.start.return_value = True
    app._refresh_permissions = lambda: YuliuApp._refresh_permissions(app)
    app._on_renew_permissions = lambda: YuliuApp._on_renew_permissions(app)
    YuliuApp._after_update(app, "stage")
    if expected:
        app._on_renew_permissions()  # Even a second click must not clear the new record.
        app._input.permissions_ok.return_value = True, ""
        YuliuApp._poll_permissions(app)
        app._hotkeys.start.assert_called_once()
    assert app._input.renew_accessibility.call_count == expected
    app._input.prompt_permissions.assert_not_called()


@pytest.mark.parametrize("trusted,identifier,reset", [(True, identity.BUNDLE_ID, False),
                                                   (False, identity.BUNDLE_ID, True),
                                                   (False, "com.example.other", False)])
def test_only_our_bundle_and_accessibility(monkeypatch, tmp_path, trusted, identifier, reset):
    contents = tmp_path / identity.BUNDLE / "Contents"
    exe = contents / "MacOS" / identity.BUNDLE[:-4]
    exe.parent.mkdir(parents=True)
    (contents / "Info.plist").write_bytes(plistlib.dumps({"CFBundleIdentifier": identifier}))
    backend = MacInput()
    # Always mock before enabling the simulated bundle; never touch real permissions.
    run = Mock()
    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(exe))
    monkeypatch.setattr(backend, "_load", lambda: True)
    backend._as = Mock(kAXTrustedCheckOptionPrompt="prompt")
    backend._as.AXIsProcessTrusted.return_value = trusted
    if identifier != identity.BUNDLE_ID:
        with pytest.raises(RuntimeError):
            backend.renew_accessibility()
    else:
        backend.renew_accessibility()
    if reset:
        assert run.call_args.args[0] == ["/usr/bin/tccutil", "reset", "Accessibility", identity.BUNDLE_ID]
        assert run.call_count == 1
        backend._as.AXIsProcessTrustedWithOptions.assert_called_once_with({"prompt": True})
    else:
        run.assert_not_called()
        backend._as.AXIsProcessTrustedWithOptions.assert_not_called()


def test_repair_receipt_is_bound_to_one_successful_launch(tmp_path, monkeypatch):
    target = tmp_path / identity.BUNDLE
    monkeypatch.setattr(install, "installation", lambda: target)
    monkeypatch.setattr(sys, "platform", "darwin")
    settings = QSettings(str(tmp_path / "preferences.ini"), QSettings.Format.IniFormat)
    monkeypatch.setattr(install, "QSettings", Mock(return_value=settings, Status=QSettings.Status))
    stage = tmp_path / ".yuliu-update-abc_123"
    stage.mkdir()
    assert not install.confirm_start("../" + stage.name)
    assert not install.confirm_start(stage.name)
    (stage / "version").write_text(install.__version__)
    assert install.confirm_start(stage.name)
    assert not install.confirm_start(stage.name)
    assert not install.consume_repair_choice(stage.name)
    settings.setValue("updates/repairAX", stage.name + ":" + install.__version__)
    assert not install.consume_repair_choice(stage.name + "x")
    assert install.consume_repair_choice(stage.name)
    assert not install.consume_repair_choice(stage.name)


@pytest.mark.parametrize("name", [api.WINDOWS, api.MAC])
def test_official_download_and_corruption(tmp_path, monkeypatch, name):
    data = b"local fixture"
    release = api.Release("2.10.1", name, len(data), hashlib.sha256(data).hexdigest(), "batch-2026-12-27-01")
    monkeypatch.setattr(api, "__version__", "2.9.8")
    monkeypatch.setattr(api, "platform_asset", lambda: name)
    assets = [dict(name=n, state="uploaded", size=len(data), digest="sha256:" + release.sha256,
                   browser_download_url=release.url.replace(name, n)) for n in (name, api.SUMS)]
    meta = dict(tag_name=release.tag, draft=False, prerelease=False, assets=assets)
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
    monkeypatch.setattr(api, "_get", lambda url: io.BytesIO(json.dumps(meta).encode() if url == api.LATEST else files[url]))
    assert api.check_latest() == release
    assert api.download(release, tmp_path, Mock()).read_bytes() == data
    bad = tmp_path / "bad"
    bad.mkdir()
    files[release.url] = data[:-1] + b"X"
    with pytest.raises(api.UpdateError):
        api.download(release, bad, Mock())

    # Exercise the declared package size without downloading a multi-model bundle.
    limit = 1536 * 1024 * 1024
    for size in (0, limit + 1, 1024**3, limit):
        assets[0]["size"] = entry["size"] = size
        raw = json.dumps(inventory).encode()
        assets[-1].update(size=len(raw), digest="sha256:" + hashlib.sha256(raw).hexdigest())
        files[manifest_url] = raw
        if 0 < size <= limit:
            assert api.check_latest().size == size
        else:
            with pytest.raises(api.UpdateError, match="GitHub 校验信息"):
                api.check_latest()

    assets[0]["browser_download_url"] = "https://example.org/other"
    with pytest.raises(api.UpdateError):
        api.check_latest()
    meta["prerelease"] = True
    assert api.check_latest() is None
    meta.update(prerelease=False, tag_name="../unsafe")
    assert api.check_latest() is None


@pytest.mark.parametrize("name", [api.MAC, api.WINDOWS])
def test_update_only_uses_current_platform(monkeypatch, name):
    monkeypatch.setattr(api, "__version__", "0.4.0")
    monkeypatch.setattr(api, "platform_asset", lambda: name)
    tag = "v9.0.0"  # Only a batch identifier, never the client version.
    url = f"https://github.com/{api.REPO}/releases/download/{tag}/{api.INVENTORY}"
    asset = dict(name=api.INVENTORY, state="uploaded", browser_download_url=url)
    meta = dict(draft=False, prerelease=False, tag_name=tag, assets=[asset])
    this = dict(platform="macos", arch="arm64", version="0.4.0")
    other = dict(platform="windows", arch="x64", version="9.0.0")
    if name == api.WINDOWS:
        this, other = other, this
        this["version"], other["version"] = "0.4.0", "9.0.0"
    def check(entries, *, corrupt=False):
        raw = json.dumps(dict(schema=1, kind="release-inventory", batch=tag, platforms=entries)).encode()
        asset.update(size=len(raw), digest="sha256:" + hashlib.sha256(raw).hexdigest())
        responses = {api.LATEST: json.dumps(meta).encode(), url: raw + (b" " if corrupt else b"")}
        monkeypatch.setattr(api, "_get", lambda u: io.BytesIO(responses[u]))
        return api.check_latest()

    assert check([other, this]) is None
    assert check([dict(this, version="0.3.2")]) is None
    for invalid in ([other], [this, this], [dict(this, arch="other")], [dict(this, version="bad")]):
        with pytest.raises(api.UpdateError):
            check(invalid)
    with pytest.raises(api.UpdateError):
        check([this], corrupt=True)


def test_zip_traversal_refused_before_extraction(tmp_path, monkeypatch):
    archive = tmp_path / api.MAC
    with zipfile.ZipFile(archive, "w") as package:
        package.writestr(identity.BUNDLE + "/../escape", "bad")
    called = Mock()
    monkeypatch.setattr(identity, "_run", called)
    with pytest.raises(api.UpdateError):
        identity.extract_mac(archive)
    called.assert_not_called()


@pytest.mark.parametrize("old,new", [(True, True), (True, False), (False, True)])
def test_ad_hoc_never_overwrites_stable_identity(tmp_path, monkeypatch, old, new):
    app = tmp_path / identity.BUNDLE
    (app / "Contents").mkdir(parents=True)
    (app / "Contents/Info.plist").write_bytes(plistlib.dumps(dict(
        CFBundleIdentifier=identity.BUNDLE_ID, CFBundleExecutable=identity.BUNDLE[:-4],
        CFBundleShortVersionString="1.2.3")))
    monkeypatch.setattr(identity, "_adhoc", Mock(side_effect=[old, new]))
    if old != new:
        with pytest.raises(api.UpdateError):
            identity.check_identity(tmp_path, app, "1.2.3")
    else:
        assert identity.check_identity(tmp_path, app, "1.2.3")


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS swap helper")
@pytest.mark.parametrize("starts", [False, True])
def test_mac_swap_in_isolated_directory(tmp_path, starts):
    target = tmp_path / "test copy.app"
    stage = tmp_path / ".yuliu-update-isolation"
    new = stage / identity.BUNDLE
    new.mkdir(parents=True)
    target.mkdir()
    (new / "build").write_text("new")
    (target / "build").write_text("old")
    # Replace LaunchServices with a synchronous stub; no real application is opened.
    stub = '/usr/bin/touch "$stage/started"' if starts else "false"
    script = install.MAC_SWAP.replace('/usr/bin/open -n "$target" --args --update-token "$token"', stub)
    script = script.replace('/usr/bin/open -n "$target"', "true")
    assert "/usr/bin/open" not in script
    subprocess.run(["/bin/bash", "-c", script, "test", str(target), str(stage), "2147483647",
                    stage.name, str(target.stat().st_ino)], timeout=10, check=True)
    assert (target / "build").read_text() == ("new" if starts else "old")


@pytest.mark.parametrize("old_trust,approved,checked,expected", [
    (True, True, True, True), (True, True, False, False),
    (False, True, True, False), (True, False, True, False),
])
def test_update_confirmation_owns_repair_choice(monkeypatch, old_trust, approved, checked, expected):
    from yuliu import update_ui as ui

    box = Mock()
    box.StandardButton.Yes, box.StandardButton.No = 1, 2
    box.return_value.exec.return_value = 1 if approved else 2
    check = Mock()
    check.return_value.isChecked.return_value = checked
    restart = Mock()
    monkeypatch.setattr(ui, "QMessageBox", box)
    monkeypatch.setattr(ui, "QCheckBox", check)
    monkeypatch.setattr(ui, "restart", restart)
    host = Mock()
    host._input.permissions_ok.return_value = old_trust, ""
    update = Mock(temporary_identity=True)
    view = SimpleNamespace(host=host, ready=update, window=Mock(), closed=False, _busy=lambda: False)
    ui.UpdateManager.install(view)
    assert bool(check.call_count) == old_trust
    if approved:
        restart.assert_called_once_with(update, repair_access=expected)
        host.quit_app.assert_called_once()
    else:
        restart.assert_not_called()
        host.quit_app.assert_not_called()


def test_busy_update_never_starts_install(monkeypatch):
    from yuliu import update_ui as ui

    restart = Mock()
    monkeypatch.setattr(ui, "restart", restart)
    view = SimpleNamespace(host=Mock(), ready=Mock(), window=Mock(), closed=False, _busy=lambda: True)
    ui.UpdateManager.install(view)
    restart.assert_not_called()
    view.host.quit_app.assert_not_called()


def test_bad_download_keeps_installed_file_and_cleans_stage(tmp_path, monkeypatch):
    exe = tmp_path / "original.exe"
    exe.write_bytes(b"original")
    monkeypatch.setattr(install, "installation", lambda: exe)
    monkeypatch.setattr(install, "platform_asset", lambda: api.WINDOWS)
    monkeypatch.setattr(api, "_get", lambda _: io.BytesIO(b"modified"))
    release = api.Release("2.0.0", api.WINDOWS, 8, "a" * 64, "v2.0.0")
    with pytest.raises(api.UpdateError):
        install.prepare(release, Mock())
    assert exe.read_bytes() == b"original"
    assert list(tmp_path.iterdir()) == [exe]


def test_reject_redirect_outside_github():
    with pytest.raises(api.UpdateError):
        api._GitHubRedirect().redirect_request(None, None, 302, "", {}, "https://example.org/test")
