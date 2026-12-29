# -*- mode: python ; coding: utf-8 -*-
"""macOS .app bundle spec for Yuliu.

Local and CI builds share this spec. See docs/04-macos-checklist.md.
"""
import os
import sys
from pathlib import Path
from PyInstaller.utils.hooks import collect_all, collect_submodules

SPEC_DIR = Path(SPECPATH).resolve()
ROOT = SPEC_DIR.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))
from scripts.bundle_models import model_datas
from yuliu import MACOS_VERSION

# Build updates off to the side; PyInstaller otherwise deletes the existing bundle.
if (Path(DISTPATH) / "Yuliu.app").exists():
    raise SystemExit("已有语流应用，请用 bash packaging/macos_update.sh 更新，或指定独立的 --distpath。")
if os.environ.get("YULIU_CODESIGN_IDENTITY"):
    os.environ["PYINSTALLER_STRICT_BUNDLE_CODESIGN_ERROR"] = "1"

datas = model_datas()
binaries = []
hiddenimports = []
for package in ("sherpa_onnx", "sounddevice"):
    d, b, h = collect_all(package)
    datas += d
    binaries += b
    hiddenimports += h
hiddenimports += collect_submodules("pynput")
hiddenimports += collect_submodules("yuliu")
# Device hotplug notifications use QMediaDevices; include QtMultimedia and its
# multimedia plugin even though the import in device_monitor.py is guarded.
hiddenimports += ["PySide6.QtMultimedia"]
# PyObjC modules are imported lazily by the macOS input/overlay path.
hiddenimports += ["ApplicationServices", "Quartz", "AppKit", "Foundation", "CoreFoundation"]

a = Analysis(
    [str(ROOT / "packaging" / "entry.py")],
    pathex=[str(ROOT / "src")],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Yuliu",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=os.environ.get("YULIU_CODESIGN_IDENTITY") or None,
    entitlements_file=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="Yuliu",
)
app = BUNDLE(
    coll,
    name="Yuliu.app",
    icon=str(ROOT / "assets" / "icon.icns"),
    bundle_identifier="io.yuliu.app",
    info_plist={
        "CFBundleDisplayName": "语流",
        "CFBundleName": "语流",
        "CFBundleShortVersionString": MACOS_VERSION,
        "CFBundleVersion": MACOS_VERSION,
        "NSHighResolutionCapable": True,
        "LSMinimumSystemVersion": "13.0",
        "LSUIElement": True,
        "NSMicrophoneUsageDescription": "语流需要访问麦克风，将你的语音在本机离线识别为文字。",
    },
)
