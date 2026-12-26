"""Generate release metadata for three already verified, locally staged packages."""

import argparse
import hashlib
import json
from pathlib import Path
import re


REPO = "Keye3Tuido/yuliu"
VERSION = r"(?:0|[1-9][0-9]{0,8})(?:[.](?:0|[1-9][0-9]{0,8})){2}"
MAX_DESKTOP_SIZE = 1536 * 1024 * 1024  # Match the desktop updater in src/yuliu/updates.py.


def asset(directory, batch, platform, arch, name, version, commit, **extra):
    if not re.fullmatch(VERSION, version):
        raise ValueError(f"{platform}: expected X.Y.Z, got {version!r}")
    if not re.fullmatch(r"[0-9a-f]{40}", commit) or commit == "0" * 40:
        raise ValueError(f"{platform}: supply the full source commit SHA")
    file = directory / name
    if file.is_symlink() or not file.is_file():
        raise ValueError(f"{platform}: expected a regular staged file: {file}")
    size = file.stat().st_size
    if size <= 0 or (platform != "android" and size > MAX_DESKTOP_SIZE):
        raise ValueError(f"{platform}: unsupported asset size {size}: {file}")
    sha256 = hashlib.sha256()
    hashed_size = 0
    with file.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            sha256.update(block)
            hashed_size += len(block)
    if hashed_size != size:
        raise ValueError(f"{platform}: staged file changed while hashing: {file}")
    return {
        "platform": platform,
        "arch": arch,
        "version": version,
        **extra,
        "name": name,
        "size": size,
        "sha256": sha256.hexdigest(),
        "url": f"https://github.com/{REPO}/releases/download/{batch}/{name}",
        "sourceCommit": commit,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("batch", help="GitHub Release tag, vX.Y.Z for legacy desktop compatibility")
    parser.add_argument("directory", type=Path, help="directory holding the verified release files")
    parser.add_argument("--macos", nargs=2, required=True, metavar=("VERSION", "SOURCE_COMMIT"))
    parser.add_argument("--windows", nargs=2, required=True, metavar=("VERSION", "SOURCE_COMMIT"))
    parser.add_argument("--android", nargs=3, required=True,
                        metavar=("VERSION", "VERSION_CODE", "SOURCE_COMMIT"))
    args = parser.parse_args()
    try:
        if not re.fullmatch("v" + VERSION + r"|batch-[0-9]{4}-[0-9]{2}-[0-9]{2}-[0-9]{2,}", args.batch):
            raise ValueError("expected vX.Y.Z or batch-YYYY-MM-DD-NN")
        version, code, commit = args.android
        if not re.fullmatch(r"[1-9][0-9]{0,9}", code) or int(code) > 2_100_000_000:
            raise ValueError("Android versionCode must be a positive integer up to 2100000000")
        packages = [
            asset(args.directory, args.batch, "macos", "arm64", "Yuliu-macOS-arm64.zip", *args.macos),
            asset(args.directory, args.batch, "windows", "x64", "Yuliu-Windows-x64.exe", *args.windows),
            asset(args.directory, args.batch, "android", "arm64-v8a",
                  f"Yuliu-Android-v{version}-arm64.apk", version, commit, versionCode=int(code)),
        ]
        manifest = {"schema": 1, "kind": "release-inventory", "batch": args.batch, "platforms": packages}
        sums = "".join(f'{p["sha256"]}  {p["name"]}\n' for p in packages)
        (args.directory / "SHA256SUMS.txt").write_text(sums, encoding="utf-8", newline="\n")
        (args.directory / "platform-versions.json").write_text(
            json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n",
        )
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
