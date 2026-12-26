"""Offline provisioning of the desktop model bundle."""
from __future__ import annotations

import sys
from pathlib import Path

from .local_llm import extract_runtime_archive, runtime_spec
from .models import (
    ASR_MODEL, LLM_MODEL, SENSE_MODEL, DownloadError, ProgressFn, verified_file, write_verified,
)


class BundleError(DownloadError):
    def __init__(self, failures: dict[str, str]):
        self.failures = failures
        super().__init__("内置资源准备失败：" + "；".join(failures.values()))


def bundled_root() -> Path | None:
    base = getattr(sys, "_MEIPASS", None)
    if not base:
        return None
    return Path(base) / "bundled-models"


def prepare_bundled(root: Path, progress: ProgressFn | None = None) -> None:
    """Verify or repair each independent asset before reporting any failures."""
    source = bundled_root()
    if source is None:
        return
    runtime = runtime_spec()
    files = ASR_MODEL.files + SENSE_MODEL.files + LLM_MODEL.files
    if runtime is not None:
        files += (runtime.archive,)
    total = sum(item.size for item in files)
    done = 0
    failures = {}
    for item in files:
        try:
            if not verified_file(root, item):
                with (source / item.path).open("rb") as stream:
                    write_verified(root, item, stream)
            if runtime is not None and item == runtime.archive:
                extract_runtime_archive(root / item.path, root / runtime.destination, runtime.server_name)
        except Exception as exc:
            group = next((spec for spec in (ASR_MODEL, SENSE_MODEL) if item in spec.files), LLM_MODEL)
            failures.setdefault(group.id, f"{item.path}：{exc}")
            continue
        done += item.size
        if progress is not None:
            progress(done, total)
    if failures:
        raise BundleError(failures)
