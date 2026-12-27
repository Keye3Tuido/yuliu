import hashlib
import json
from pathlib import Path
import sys

import pytest

pytest.importorskip("tomllib")  # GitHub release runners use Python 3.12.
with pytest.MonkeyPatch.context() as patch:
    patch.syspath_prepend(str(Path(__file__).resolve().parents[1]))
    from scripts import release_preflight as pre


def test_synced_release_inputs(tmp_path):
    (tmp_path / "pyproject.toml").write_text('[project]\nversion="1.2.3"')
    for path, text in {
        "src/yuliu/__init__.py": 'WINDOWS_VERSION="1.2.3"\nMACOS_VERSION="1.2.3"',
        "android/app/src/main/AndroidManifest.xml": '<manifest xmlns:a="http://schemas.android.com/apk/res/android" a:versionName="1.2.3" a:versionCode="8"/>',
        "docs/releases/v1.2.3.md": "## 语流 v1.2.3\n",
    }.items():
        f = tmp_path / path
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text, encoding="utf-8")
    pre.versions(tmp_path, "v1.2.3", "8")
    for tag, code in [("v1.2.3", "7"), ("v1.2.4", "8"), ("../v1.2.3", "8")]:
        with pytest.raises(ValueError):
            pre.versions(tmp_path, tag, code)
    f.unlink()
    with pytest.raises(ValueError, match="notes"):
        pre.versions(tmp_path, "v1.2.3", "8")


def test_draft_visibility_and_integrity(tmp_path, monkeypatch):
    assets = []
    for name in ("Yuliu-Windows-x64.exe", "Yuliu-macOS-arm64.zip", "Yuliu-Android-v1.2.3-arm64.apk",
                 "platform-versions.json", "SHA256SUMS.txt"):
        data = (json.dumps({"platforms": [{"platform": "android",
                                         "name": "Yuliu-Android-v1.2.3-arm64.apk"}]}).encode()
                if name == "platform-versions.json" else b"data")
        (tmp_path / name).write_bytes(data)
        assets.append(dict(name=name, state="uploaded", size=len(data),
                           digest="sha256:" + hashlib.sha256(data).hexdigest()))
    draft = dict(tag_name="v1.2.3", draft=True, target_commitish="a" * 40, assets=assets, html_url="test")
    responses = iter([[], [dict(draft, assets=assets[:2])], [draft]])
    def api(endpoint):
        assert endpoint.startswith("releases?")
        return next(responses, [draft])
    monkeypatch.setattr(pre, "api", api)
    monkeypatch.setattr(pre.time, "sleep", lambda _: None)
    pre.verify_draft("v1.2.3", "a" * 40, tmp_path)
    with pytest.raises(ValueError, match="already exists"):
        pre.available("v1.2.3")
    with pytest.raises(ValueError, match="source"):
        pre.verify_draft("v1.2.3", "b" * 40, tmp_path)
    assets[0]["digest"] = "sha256:bad"
    with pytest.raises(ValueError, match="verification failed"):
        pre.verify_draft("v1.2.3", "a" * 40, tmp_path)


def test_android_header_fallback_still_verifies_digest():
    workflow = (pre.ROOT / ".github/workflows/android-sign.yml").read_text(encoding="utf-8")
    header = workflow.split("header=", 1)[1].split("- name: Build", 1)[0]
    first, fallback = header.split("; then", 1)
    assert "Authorization: Bearer $GH_TOKEN" in first and "api.github.com" in first
    assert "raw.githubusercontent.com" in fallback and "$GH_TOKEN" not in fallback
    assert "HEADER_SHA" in fallback and "sha256sum --check" in fallback


def test_preflight_precedes_build_and_upload():
    workflows = pre.ROOT / ".github/workflows"
    for name, count in [("android-sign", 1), ("release", 2)]:
        text = (workflows / f"{name}.yml").read_text(encoding="utf-8")
        assert text.count("scripts/release_preflight.py") == count
        assert text.index("scripts/release_preflight.py") < text.index("--download" if count == 2 else "sdkmanager")
    publish = (workflows / "publish-release.yml").read_text(encoding="utf-8")
    assert publish.index("--remote") < publish.index("download-artifact@")
    assert publish.index("gh release upload") < publish.index("--verify-draft")
    assert 'cp "$APK" "release/Yuliu-Android-v${VERSION}-arm64.apk"' in publish
    uploads = [line.split() for line in publish.splitlines() if line.strip().startswith("gh release upload")]
    assert uploads[:1] == [[
        "gh", "release", "upload", '"$TAG"',
        '"release/Yuliu-Windows-x64.exe"', '"release/Yuliu-macOS-arm64.zip"',
        '"release/Yuliu-Android-v${VERSION}-arm64.apk"',
        '"release/platform-versions.json"', '"release/SHA256SUMS.txt"',
        "--repo", '"$GITHUB_REPOSITORY"',
    ]]
    assert uploads[1:] == [[part for part in uploads[0] if "macOS" not in part]]
    assert "Yuliu-Android-v${VERSION}-arm64.zip" not in publish


def test_local_mac_draft_guard(monkeypatch):
    sha, digest = "a" * 40, "b" * 64
    asset = dict(name="Yuliu-macOS-arm64.zip", state="uploaded", size=999, id=12, digest="sha256:" + digest)
    draft = dict(draft=True, prerelease=False, target_commitish=sha, assets=[asset])
    monkeypatch.setattr(pre, "release_for", lambda tag: draft)
    monkeypatch.setattr(pre, "api", lambda endpoint: [])
    assert pre.local_mac_asset("v0.4.4", sha, digest) == 12
    for change in (dict(draft=False), dict(prerelease=True), dict(target_commitish="c" * 40),
                   dict(assets=[asset, asset]), dict(assets=[dict(asset, digest="sha256:" + "0" * 64)])):
        with monkeypatch.context() as patch:
            patch.setattr(pre, "release_for", lambda tag: {**draft, **change})
            with pytest.raises(ValueError):
                pre.local_mac_asset("v0.4.4", sha, digest)
    monkeypatch.setattr(pre, "api", lambda endpoint: [{"ref": "refs/tags/v0.4.4"}])
    with pytest.raises(ValueError):
        pre.local_mac_asset("v0.4.4", sha, digest)

def test_draft_accepts_batch_tag_with_unchanged_android_asset(tmp_path, monkeypatch):
    files = {
        "Yuliu-Windows-x64.exe": b"exe", "Yuliu-macOS-arm64.zip": b"mac",
        "Yuliu-Android-v0.4.6-arm64.apk": b"apk", "SHA256SUMS.txt": b"sums",
    }
    assets = []
    for name, data in files.items():
        (tmp_path / name).write_bytes(data)
        assets.append(dict(name=name, state="uploaded", size=len(data),
                           digest="sha256:" + hashlib.sha256(data).hexdigest()))
    manifest = json.dumps({"platforms": [
        {"platform": "macos", "name": "Yuliu-macOS-arm64.zip"},
        {"platform": "windows", "name": "Yuliu-Windows-x64.exe"},
        {"platform": "android", "name": "Yuliu-Android-v0.4.6-arm64.apk"},
    ]}).encode()
    (tmp_path / "platform-versions.json").write_bytes(manifest)
    assets.append(dict(name="platform-versions.json", state="uploaded", size=len(manifest),
                       digest="sha256:" + hashlib.sha256(manifest).hexdigest()))
    draft = dict(tag_name="batch-2026-12-27-01", draft=True, target_commitish="a" * 40,
                 assets=assets, html_url="test")
    monkeypatch.setattr(pre, "api", lambda endpoint: [draft])
    monkeypatch.setattr(pre.time, "sleep", lambda _: None)
    pre.verify_draft(draft["tag_name"], "a" * 40, tmp_path)
