"""Generate the checked-in application icons from the same vector orb as the UI.

Run: python scripts/make_icons.py
"""
from __future__ import annotations

import io
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from PySide6.QtCore import QBuffer, QIODevice, Qt
from PySide6.QtGui import QGuiApplication
from yuliu.visuals import make_icon_pixmap


def png_bytes(size: int) -> bytes:
    pixmap = make_icon_pixmap(size)
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    pixmap.save(buffer, "PNG")
    return bytes(buffer.data())


def write_ico(path: Path, sizes=(16, 24, 32, 48, 64, 128, 256)) -> None:
    images = [(s, png_bytes(s)) for s in sizes]
    header = struct.pack("<HHH", 0, 1, len(images))
    offset = 6 + 16 * len(images)
    entries = b""
    data = b""
    for size, payload in images:
        entry_size = 0 if size >= 256 else size
        entries += struct.pack("<BBBBHHII", entry_size, entry_size, 0, 0, 1, 32, len(payload), offset)
        offset += len(payload)
        data += payload
    path.write_bytes(header + entries + data)


def write_icns(path: Path) -> None:
    chunks = [
        (b"icp4", png_bytes(16)), (b"icp5", png_bytes(32)), (b"icp6", png_bytes(64)),
        (b"ic07", png_bytes(128)), (b"ic08", png_bytes(256)), (b"ic09", png_bytes(512)),
        (b"ic10", png_bytes(1024)), (b"ic11", png_bytes(32)), (b"ic12", png_bytes(64)),
        (b"ic13", png_bytes(256)), (b"ic14", png_bytes(512)),
    ]
    body = b"".join(tag + struct.pack(">I", len(payload) + 8) + payload for tag, payload in chunks)
    path.write_bytes(b"icns" + struct.pack(">I", len(body) + 8) + body)


def main() -> None:
    app = QGuiApplication.instance() or QGuiApplication([])
    out = ROOT / "assets"
    out.mkdir(exist_ok=True)
    (out / "icon.png").write_bytes(png_bytes(512))
    write_ico(out / "icon.ico")
    write_icns(out / "icon.icns")
    print("wrote", out / "icon.png", out / "icon.ico", out / "icon.icns")


if __name__ == "__main__":
    main()
