"""Visual language for Yuliu: dark ink surfaces with a cyan/violet voice orb."""
from __future__ import annotations

from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication, QLabel

COLORS = {
    "BG": "#090E1A", "SIDEBAR": "#080E1B", "PANEL": "#111A2D", "PANEL2": "#16233A",
    "INSET": "#0B1425", "BORDER": "#20304A", "BORDER2": "#2B3F5D", "TEXT": "#F2F7FF",
    "MUTED": "#98A9C4", "DIM": "#697B96", "ACCENT": "#63E4FF", "ACCENT_DARK": "#04151F",
    "VIOLET": "#9D83FF", "GREEN": "#62E5AA", "AMBER": "#FFD27D", "RED": "#FF8D8D",
    "ORANGE": "#FF9A6B",
}

_QSS = """
* {
    font-family: "Microsoft YaHei UI", "Segoe UI", "PingFang SC", "Noto Sans CJK SC", sans-serif;
    color: @TEXT@;
    font-size: 13px;
}
QMainWindow, QWidget#root { background: @BG@; }
QWidget#sidebar { background: @SIDEBAR@; border-right: 1px solid #152035; }
QWidget#pageBody { background: transparent; }
QLabel#brandName { font-size: 24px; font-weight: 800; letter-spacing: 2px; }
QLabel#brandSub { color: @MUTED@; font-size: 11px; letter-spacing: 1px; }
QLabel#pageTitle { font-size: 27px; font-weight: 800; }
QLabel#pageSub { color: @MUTED@; font-size: 13px; }
QLabel#sectionTitle { font-size: 17px; font-weight: 700; }
QLabel#cardTitle { font-size: 15px; font-weight: 700; }
QLabel#muted { color: @MUTED@; font-size: 13px; }
QLabel#tiny { color: @DIM@; font-size: 11px; }
QLabel#bigState { font-size: 27px; font-weight: 800; }
QLabel#heroLead { font-size: 15px; color: #C7D6EC; }
QLabel#brandFooter { color: @DIM@; font-size: 11px; }
QLabel#chipKey { font-family: "Cascadia Code", "SF Mono", "Consolas", monospace; font-size: 19px; font-weight: 700; color: #9BF1FF; }
QLabel#chipHint { color: @MUTED@; font-size: 12px; }
QLabel#lastText { color: #D9E6F9; font-size: 15px; }
QLabel#fieldLabel { color: #B8C8DF; font-size: 12px; font-weight: 600; }
QLabel#pathHint { color: @DIM@; font-size: 11px; }
QFrame#card { background: @PANEL@; border: 1px solid @BORDER@; border-radius: 16px; }
QFrame#insetCard { background: @INSET@; border: 1px solid #1B2C45; border-radius: 12px; }
QFrame#chip { background: #0B182A; border: 1px solid #203854; border-radius: 12px; }
QFrame#thinDivider { background: #1A2940; max-height: 1px; min-height: 1px; border: none; }
QPushButton { outline: none; }
QPushButton#navButton {
    text-align: left; padding: 11px 16px; border-radius: 10px;
    border: 1px solid transparent; background: transparent; color: #91A5C1;
    font-size: 14px; font-weight: 600;
}
QPushButton#navButton:hover { background: #101C30; color: #EAF5FF; }
QPushButton#navButton:checked { background: #152742; color: #EFFCFF; border: 1px solid #244665; }
QPushButton#primaryButton {
    background: @ACCENT@; color: @ACCENT_DARK@; border: none; border-radius: 10px;
    padding: 10px 18px; font-weight: 800;
}
QPushButton#primaryButton:hover { background: #93EFFF; }
QPushButton#primaryButton:pressed { background: #3BC7EC; }
QPushButton#secondaryButton {
    background: #172840; color: #DCEBFF; border: 1px solid #2B4262;
    border-radius: 10px; padding: 9px 15px; font-weight: 600;
}
QPushButton#secondaryButton:hover { background: #1D3352; border-color: #3B587E; }
QPushButton#ghostButton {
    background: transparent; color: @MUTED@; border: none; padding: 8px 10px; border-radius: 8px;
}
QPushButton#ghostButton:hover { color: @TEXT@; background: #132238; }
QPushButton:disabled { background: #172235; color: #60718A; border: 1px solid #26364E; }
QPushButton#linkButton { background: transparent; border: none; color: @ACCENT@; padding: 4px 0; text-align: left; }
QLineEdit, QPlainTextEdit, QComboBox {
    background: @INSET@; color: @TEXT@; border: 1px solid #283A56; border-radius: 9px;
    padding: 9px 12px; selection-background-color: #2D7F9B; selection-color: white; min-height: 18px;
}
QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus { border: 1px solid @ACCENT@; }
QLineEdit:disabled, QComboBox:disabled { color: #6C7D95; background: #0D1727; }
QComboBox::drop-down { border: none; width: 26px; }
QComboBox QAbstractItemView { background: #111D30; color: @TEXT@; border: 1px solid #29405E; selection-background-color: #1C3A58; outline: 0; padding: 4px; }
QCheckBox { color: #D5E3F6; spacing: 8px; }
QCheckBox::indicator { width: 17px; height: 17px; border-radius: 5px; border: 1px solid #36516F; background: @INSET@; }
QCheckBox::indicator:checked { background: @ACCENT@; border-color: @ACCENT@; }
QProgressBar { background: @INSET@; border: none; border-radius: 5px; min-height: 9px; max-height: 9px; text-align: center; color: transparent; }
QProgressBar::chunk { border-radius: 5px; background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #54D8FF, stop:1 #A689FF); }
QScrollArea { border: none; background: transparent; }
QScrollArea > QWidget > QWidget { background: transparent; }
QScrollBar:vertical { background: transparent; width: 8px; margin: 4px 1px 4px 1px; }
QScrollBar::handle:vertical { background: #2A3B55; min-height: 30px; border-radius: 4px; }
QScrollBar::handle:vertical:hover { background: #3B5374; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; background: transparent; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
QToolTip { background: #101B2E; color: #EAF4FF; border: 1px solid #2A4160; padding: 6px; }
QMenu { background: #111B2E; color: #E8F1FF; border: 1px solid #2A3D59; padding: 6px; }
QMenu::item { padding: 7px 22px 7px 12px; border-radius: 6px; }
QMenu::item:selected { background: #1B3452; }
QMenu::separator { height: 1px; background: #22334D; margin: 5px 8px; }
QMessageBox {
    background: @PANEL@;
}
QMessageBox QLabel {
    color: @TEXT@;
    background: transparent;
    font-size: 13px;
}
QMessageBox QLabel#qt_msgbox_informativelabel { color: #C7D6EC; }
QMessageBox QCheckBox { color: #D5E3F6; }
QMessageBox QPushButton {
    background: #172840; color: #DCEBFF; border: 1px solid #2B4262;
    border-radius: 8px; padding: 7px 18px; min-width: 76px; font-weight: 600;
}
QMessageBox QPushButton:hover { background: #1D3352; border-color: #3B587E; }
QMessageBox QPushButton:default {
    background: @ACCENT@; color: @ACCENT_DARK@; border: 1px solid @ACCENT@; font-weight: 800;
}
QMessageBox QPushButton:default:hover { background: #93EFFF; }
"""


def stylesheet() -> str:
    text = _QSS
    for key, value in COLORS.items():
        text = text.replace("@" + key + "@", value)
    return text


def apply_theme(app: QApplication) -> None:
    app.setStyle("Fusion")
    font = QFont()
    font.setFamilies(["Microsoft YaHei UI", "Segoe UI", "PingFang SC", "Noto Sans CJK SC"])
    font.setPointSize(10)
    app.setFont(font)
    app.setStyleSheet(stylesheet())


def set_inline_status(label: QLabel, text: str, tone: str = "neutral") -> None:
    palette = {
        "neutral": ("#17243A", "#9DB0CA", "#2B3D58"),
        "good": ("#102B2A", "#7BF1C2", "#1D514A"),
        "warn": ("#302816", "#FFD685", "#5C4B25"),
        "bad": ("#341D22", "#FF9E9E", "#5B2C35"),
        "info": ("#12283A", "#8DEBFF", "#234E68"),
    }
    bg, fg, border = palette.get(tone, palette["neutral"])
    label.setStyleSheet(
        f"QLabel {{ background: {bg}; color: {fg}; border: 1px solid {border}; "
        f"border-radius: 10px; padding: 3px 10px; font-size: 11px; font-weight: 700; }}"
    )
    label.setText(text)
