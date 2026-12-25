"""Render documentation screenshots without showing or activating any window.

Run: python scripts/render_screenshots.py
The widgets are polished and painted with QWidget.grab(); they are never shown,
so the foreground application and the user's cursor are untouched.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from PySide6.QtCore import QCoreApplication, QObject, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPixmap
from PySide6.QtWidgets import QApplication

from yuliu.audio import list_input_devices
from yuliu.config import AppConfig
from yuliu.main_window import MainWindow
from yuliu.model_cards import default_card, normalize_card
from yuliu.model_windows import ModelCardsWindow
from yuliu.overlay import FloatingOverlay, HEIGHT, WIDTH
from yuliu.paths import AppPaths
from yuliu.theme import apply_theme, COLORS


class DummyController(QObject):
    state_changed = Signal(str)
    level_changed = Signal(float)
    anchor_changed = Signal(int, int, int)
    rejected = Signal(int, int, int, str)
    correction_event = Signal(bool, str, float)


def render_window(window: MainWindow, page: int, name: str, out: Path, listening: bool = False) -> None:
    window.show_page(page)
    window.resize(1080, 780)
    if listening:
        window.set_state("listening")
        window.set_level(0.58)
    window.ensurePolished()
    window.layout().activate()
    QCoreApplication.processEvents()
    pixmap = window.grab()
    pixmap.save(str(out / name))
    window.set_state("idle")
    print("wrote", out / name, pixmap.width(), pixmap.height())


def render_overlay_sheet(out: Path) -> None:
    dummy = DummyController()
    overlay = FloatingOverlay(dummy)
    states = [
        ("listening", "正在聆听 · 声波随麦克风电平跳动", 1.2, 0.62, ""),
        ("finalizing", "正在收尾 · 最后文字与本地修正", 2.3, 0.2, ""),
        ("rejected", "当前不在输入框内 · 2 秒提示", 0.0, 0.0, "当前不在输入框内"),
        ("idle", "待命 · 下一次听写前隐藏", 0.9, 0.0, ""),
    ]
    sheet = QImage(1550, 930, QImage.Format.Format_ARGB32_Premultiplied)
    sheet.fill(QColor("#090E1A"))
    painter = QPainter(sheet)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setPen(QColor("#F2F7FF"))
    title = QFont("Microsoft YaHei UI")
    title.setPixelSize(52); title.setBold(True)
    painter.setFont(title)
    painter.drawText(70, 100, "光标旁的悬浮状态 Logo")
    sub = QFont("Microsoft YaHei UI"); sub.setPixelSize(26)
    painter.setFont(sub); painter.setPen(QColor("#98A9C4"))
    painter.drawText(70, 150, f"迷你胶囊 {WIDTH} × {HEIGHT} 逻辑像素 · 点击穿透 · 不抢焦点 · 静态帧")
    for idx, (state, caption, phase, level, notice) in enumerate(states):
        col = idx % 2; row = idx // 2
        x = 72 + col * 750; y = 230 + row * 300
        overlay._state = state
        overlay._phase = phase
        overlay._level = level
        overlay._level_target = level
        overlay._notice_text = notice
        overlay.resize(WIDTH, HEIGHT)
        pm = QPixmap(WIDTH, HEIGHT)
        pm.fill(Qt.GlobalColor.transparent)
        overlay.render(pm)
        pm = pm.scaled(472, 112, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        painter.drawPixmap(x, y, pm)
        painter.setFont(sub)
        painter.setPen(QColor("#B8C8DF"))
        painter.drawText(x + 4, y + 170, caption)
    painter.end()
    sheet.save(str(out / "overlay-states.png"))
    print("wrote", out / "overlay-states.png")



class DummyModelApp:
    """Read-only app facade for rendering the two model manager windows."""

    def __init__(self, kind: str, cards: list[dict], status: str):
        self.kind = kind
        self.cards = cards
        self.status = status

    def model_window_cards(self, _kind):
        return self.cards

    def active_model_card_id(self, _kind):
        return "default"

    def model_window_status(self, _kind):
        return "ready", self.status

    def downloaded_model_options(self, _kind):
        return [{"value": "", "label": "默认本地模型", "exists": True, "is_default": True}]

    def model_download_target(self, _kind, _url):
        return ""

    def add_model_card(self, *_args):
        pass

    def update_model_card(self, *_args):
        pass

    def use_model_card(self, *_args):
        pass

    def delete_model_card(self, *_args):
        pass


def render_model_windows(out: Path) -> None:
    asr_cards = [default_card("asr"),
                 normalize_card("asr", {"name": "公司识别服务", "origin": "service",
                                         "url": "http://127.0.0.1:8000/v1", "service_model": "whisper-1"}),
                 normalize_card("asr", {"name": "自定义流式模型", "origin": "download",
                                         "url": "https://example.test/asr-streaming.tar.bz2"})]
    llm_cards = [default_card("llm"),
                 normalize_card("llm", {"name": "本机 Ollama 修正服务", "origin": "service",
                                         "url": "http://127.0.0.1:11434/v1", "service_model": "qwen3.5:0.8b"}),
                 normalize_card("llm", {"name": "其他本地纠错模型", "origin": "download",
                                         "url": "https://example.test/qwen-other.gguf"})]
    for kind, cards, status, filename in (
        ("asr", asr_cards, "流式模型已载入。中英混说会自动识别，识别文字会边听边写入输入框。", "models-asr.png"),
        ("llm", llm_cards, "本地修正模型已启动。停顿后的稳定片段会被小幅纠正，超时会保留原文。", "models-llm.png"),
    ):
        window = ModelCardsWindow(kind, DummyModelApp(kind, cards, status))
        window.resize(860, 760)
        window.refresh()
        window.ensurePolished()
        window.layout().activate()
        QCoreApplication.processEvents()
        pixmap = window.grab()
        pixmap.save(str(out / filename))
        print("wrote", out / filename, pixmap.width(), pixmap.height())
        window.hide()


def main() -> None:
    app = QApplication.instance() or QApplication([])
    apply_theme(app)
    paths = AppPaths.default()
    window = MainWindow(AppConfig(), paths)
    window.set_devices(list_input_devices(), None)
    window.set_permission_status(True, "")
    window.set_asr_status("ready", "流式模型已载入。中英混说会自动识别，识别文字会边听边写入输入框。")
    window.set_llm_status("ready", "本地修正模型已启动。停顿后的稳定片段会被小幅纠正，超时会保留原文。")
    window.preview_changed("我们明天上午十点在会议室讨论这个项目。请把第三季度的预算发给小王")
    out = ROOT / "docs" / "assets"
    out.mkdir(parents=True, exist_ok=True)
    render_window(window, 0, "home.png", out)
    render_window(window, 0, "home-listening.png", out, listening=True)
    render_window(window, 1, "models.png", out)
    render_window(window, 2, "settings.png", out)
    render_model_windows(out)
    render_overlay_sheet(out)
    window.close()


if __name__ == "__main__":
    main()
