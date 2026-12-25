# -*- mode: python ; coding: utf-8 -*-
"""macOS .app bundle spec for Yuliu.

This path is implemented and exercised by the GitHub Actions macOS job; it has
not yet been validated on a local Apple Silicon machine. See docs/04-macos-checklist.md.
"""
import sys
from pathlib import Path
from PyInstaller.utils.hooks import collect_all, collect_submodules

SPEC_DIR = Path(SPECPATH).resolve()
ROOT = SPEC_DIR.parent

datas = []
binaries = []
hiddenimports = []
for package in ("sherpa_onnx", "sounddevice"):
    d, b, h = collect_all(package)
    datas += d
    binaries += b
    hiddenimports += h
hiddenimports += collect_submodules("pynput")
hiddenimports += collect_submodules("yuliu")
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
    codesign_identity=None,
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
        "CFBundleName": "Yuliu",
        "CFBundleShortVersionString": "0.2.0",
        "CFBundleVersion": "0.2.0",
        "NSHighResolutionCapable": True,
        "LSMinimumSystemVersion": "13.0",
        "LSUIElement": True,
        "NSMicrophoneUsageDescription": "语流需要访问麦克风，将你的语音在本机离线识别为文字。",
    },
)
