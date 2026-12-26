"""Prepare (--download) or verify the offline PyInstaller payload. Run from the repo root."""
from __future__ import annotations

import argparse
from dataclasses import replace
import hashlib
import os
from pathlib import Path

from yuliu import models
from yuliu.local_llm import runtime_spec
from yuliu.paths import AppPaths

LICENSES = Path(__file__).resolve().parents[1] / "android" / "licenses"
LICENSE_FILES = (
    "models-Apache-2.0.txt", "models-NOTICE.txt", "SenseVoice-MODEL_LICENSE.md",
    "upstream/llama-LICENSE.txt", "upstream/llama-cpp-httplib-LICENSE.txt",
    "upstream/llama-jsonhpp-LICENSE.txt", "upstream/llama-rotate-bits-LICENSE.txt",
    "upstream/llama-sha256-LICENSE.txt", "upstream/llama-xxhash-LICENSE.txt",
)


def payload(*, download: bool = False, check_sources: bool = True):
    runtime = runtime_spec()
    if runtime is None:
        raise RuntimeError("No pinned llama.cpp runtime for this platform")
    root = AppPaths.default().models_dir
    supplied = os.environ.get("YULIU_SENSEVOICE_DIR")
    regular = (*models.ASR_MODEL.files, *models.LLM_MODEL.files, runtime.archive)
    if download:
        for asset in regular:
            # Prefer the official host over mirrors/proxies on GitHub runners.
            models.fetch_file(replace(asset, urls=asset.urls[::-1]), root)
        if not supplied:
            models.install_sensevoice(root)

    for asset in (*regular, *models.SENSE_MODEL.files):
        source = root / asset.path
        if supplied and asset in models.SENSE_MODEL.files:
            source = Path(supplied).expanduser().resolve() / asset.name
        if check_sources and (not models.is_file_ready(source, asset.size)
                              or models.sha256_file(source) != asset.sha256):
            raise ValueError(f"Missing or invalid file (size/SHA-256): {source}. "
                             "Run python scripts/bundle_models.py --download to prepare assets.")
        yield source, Path("bundled-models") / asset.path, asset.sha256

    for name in LICENSE_FILES:
        source = LICENSES / name
        if not source.is_file() or not source.stat().st_size:
            raise ValueError(f"Missing license: {source}")
        yield source, Path("bundled-models/licenses") / name, models.sha256_file(source)


def model_datas() -> list[tuple[str, str]]:
    """Specs must never download assets or silently omit missing models."""
    return [(str(source), str(target.parent)) for source, target, _ in payload()]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--download", action="store_true", help="fetch missing pinned assets")
    action.add_argument("--verify", type=Path, help="check a built Windows EXE or macOS .app")
    args = parser.parse_args()
    archive = None
    if args.verify and args.verify.is_file():
        from PyInstaller.archive.readers import CArchiveReader
        archive = CArchiveReader(str(args.verify))
    for _, target, digest in payload(download=args.download, check_sources=args.verify is None):
        if archive is not None:
            actual = hashlib.sha256(archive.extract(str(target))).hexdigest()
        elif args.verify:
            # PyInstaller links pure data directories from Frameworks to Resources.
            contents = args.verify / "Contents"
            resource = contents / "Resources" / target
            if not resource.samefile(contents / "Frameworks" / target):
                raise ValueError(f"Missing PyInstaller resource link: {target}")
            actual = models.sha256_file(resource)
        else:
            actual = digest
        if actual != digest:
            raise ValueError(f"Incorrect packaged SHA-256: {target}")
        print(digest, target)


if __name__ == "__main__":
    main()
