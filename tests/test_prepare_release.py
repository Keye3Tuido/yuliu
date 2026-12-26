import hashlib
import json
from pathlib import Path
import subprocess
import sys

import pytest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "prepare_release.py"
NAMES = ("Yuliu-macOS-arm64.zip", "Yuliu-Windows-x64.exe", "Yuliu-Android-v0.3.5-arm64.apk")


def prepare(directory, *, batch="v0.4.0", android_code="5", android_commit="a" * 40):
    return subprocess.run(
        [sys.executable, str(SCRIPT), batch, str(directory),
         "--macos", "0.4.0", "a" * 40,
         "--windows", "0.3.2", "a" * 40,
         "--android", "0.3.5", android_code, android_commit],
        capture_output=True, text=True, check=False,
    )


@pytest.mark.parametrize("batch, android_commit", [("v0.4.0", "a" * 40), ("batch-2026-12-28-01", "b" * 40)])
def test_staged_assets_produce_legacy_checksums_and_independent_versions(tmp_path, batch, android_commit):
    for name in NAMES:
        (tmp_path / name).write_bytes(name.encode())
    result = prepare(tmp_path, batch=batch, android_commit=android_commit)
    assert result.returncode == 0, result.stderr
    assert json.loads((tmp_path / "platform-versions.json").read_text()) == {
        "schema": 1, "kind": "release-inventory", "batch": batch,
        "platforms": [
            {"platform": platform, "arch": arch, "version": version, "sourceCommit": commit,
             "name": name, "size": len(name), "sha256": hashlib.sha256(name.encode()).hexdigest(),
             "url": f"https://github.com/Keye3Tuido/yuliu/releases/download/{batch}/{name}", **more}
            for name, platform, arch, version, commit, more in zip(
                NAMES, ("macos", "windows", "android"), ("arm64", "x64", "arm64-v8a"),
                ("0.4.0", "0.3.2", "0.3.5"), ("a" * 40, "a" * 40, android_commit),
                ({}, {}, {"versionCode": 5}),
            )
        ],
    }
    assert (tmp_path / "SHA256SUMS.txt").read_bytes() == b"".join(
        f"{hashlib.sha256(name.encode()).hexdigest()}  {name}\n".encode() for name in NAMES
    )


@pytest.mark.parametrize("platform, arch, name", [("macos", "arm64", NAMES[0]), ("windows", "x64", NAMES[1])])
def test_desktop_bundle_size_limit(tmp_path, monkeypatch, platform, arch, name):
    monkeypatch.syspath_prepend(str(SCRIPT.parent))
    import prepare_release

    assert prepare_release.MAX_DESKTOP_SIZE == 1536 * 1024 * 1024
    # Scale the limit down to exercise real file hashing at the boundary.
    monkeypatch.setattr(prepare_release, "MAX_DESKTOP_SIZE", 8)
    args = (tmp_path, "v0.4.0", platform, arch, name, "0.4.0", "a" * 40)
    (tmp_path / name).write_bytes(b"12345678")
    assert prepare_release.asset(*args)["size"] == 8
    (tmp_path / name).write_bytes(b"123456789")
    with pytest.raises(ValueError, match="unsupported asset size"):
        prepare_release.asset(*args)


@pytest.mark.parametrize("missing, options", [
    (True, {}),
    (False, {"batch": "../v0.4.0"}),
    (False, {"android_code": "0"}),
    (False, {"android_commit": "abcd"}),
])
def test_invalid_inputs_do_not_produce_metadata(tmp_path, missing, options):
    for name in NAMES[:-1] if missing else NAMES:
        (tmp_path / name).write_bytes(b"package")
    if missing:
        (tmp_path / NAMES[-1]).with_suffix(".zip").write_bytes(b"legacy package")
    result = prepare(tmp_path, **options)
    assert result.returncode != 0
    assert not (tmp_path / "platform-versions.json").exists()
    assert not (tmp_path / "SHA256SUMS.txt").exists()
