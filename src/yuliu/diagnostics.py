"""Read-only diagnostics shared by the CLI and documentation checks."""
from __future__ import annotations

import json
import platform
import sys
from pathlib import Path

from . import __version__
from .models import ASR_MODEL, LLM_MODEL, SENSE_MODEL, human_bytes, model_status


def device_summary() -> list[dict[str, object]]:
    try:
        from .audio import list_input_devices
        return [
            {"index": d.index, "name": d.name, "hostapi": d.hostapi,
             "channels": d.channels, "default": d.is_default}
            for d in list_input_devices()
        ]
    except Exception:
        return []


def collect(paths) -> dict[str, object]:
    from .local_llm import llm_available, runtime_spec
    asr_ready, asr_missing = model_status(ASR_MODEL, paths.models_dir)
    sense_ready, sense_missing = model_status(SENSE_MODEL, paths.models_dir)
    llm_ready, _ = llm_available(paths.models_dir)
    elevated = None
    try:
        from .system import get_system_input
        input_backend = get_system_input()
        permission_ok, permission_message = input_backend.permissions_ok()
        probe = getattr(input_backend, "is_elevated", None)
        if callable(probe):
            elevated = bool(probe())
    except Exception as exc:
        permission_ok, permission_message = False, type(exc).__name__
    return {
        "version": __version__,
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "data_dir": str(paths.home),
        "models_dir": str(paths.models_dir),
        "asr": {
            "model_id": ASR_MODEL.id,
            "ready_by_size": asr_ready,
            "missing_bytes": asr_missing,
            "license": ASR_MODEL.license,
        },
        "sensevoice": {"ready_by_size": sense_ready, "missing_bytes": sense_missing},
        "llm": {
            "model_id": LLM_MODEL.id,
            "model_title": LLM_MODEL.title,
            "ready": llm_ready,
            "license": LLM_MODEL.license,
            "runtime_spec": getattr(runtime_spec(), "id", None),
        },
        "input_permission": {
            "ok": permission_ok, "message": permission_message, "elevated": elevated,
        },
        "input_devices": device_summary(),
        "config_file": str(paths.config_file),
    }


def format_text(data: dict[str, object]) -> str:
    asr = data["asr"]  # type: ignore[index]
    llm = data["llm"]  # type: ignore[index]
    devices = data["input_devices"]  # type: ignore[index]
    permission = data["input_permission"]  # type: ignore[index]
    elevated = permission.get("elevated")
    lines = [
        f"语流 {data['version']}  ·  Python {data['python']}  ·  {data['platform']}",
        f"数据目录: {data['data_dir']}",
        f"模型目录: {data['models_dir']}",
        f"识别模型: {ASR_MODEL.title} — " + ("已安装（按文件大小）" if asr["ready_by_size"] else "未安装")
        + f"，缺 {human_bytes(asr['missing_bytes'])}",
        f"智能修正: {llm['model_title']} — " + ("模型与运行时已安装" if llm["ready"] else "尚未完整安装"),
        f"输入权限: " + ("正常" if permission["ok"] else str(permission["message"])),
        f"输入设备: {len(devices)} 个",
    ]
    if "sensevoice" in data:
        sense = data["sensevoice"]
        lines.insert(4, f"五语识别: {SENSE_MODEL.title} — " + ("已安装（按文件大小）" if sense["ready_by_size"]
                        else f"缺 {human_bytes(sense['missing_bytes'])}"))
    if elevated is not None:
        permission_text = (
            "管理员（已提权）" if elevated
            else "普通权限（未以管理员身份运行；如需在管理员窗口中听写，建议以管理员身份运行）"
        )
        lines.insert(-1, f"Windows 运行权限: {permission_text}")
    for d in devices:
        default = "（默认）" if d["default"] else ""
        lines.append(f"  [{d['index']}] {d['name']} · {d['hostapi']} {default}")
    return "\n".join(lines)
