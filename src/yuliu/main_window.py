"""Main window: a calm home, model manager and settings in three pages."""
from __future__ import annotations

import sys
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpacerItem,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from . import __version__
from .config import AppConfig, default_toggle_shortcut
from .hotkey_capture import ShortcutCaptureButton
from .hotkey_conflicts import find_hotkey_conflict
from .hotkeys import format_shortcut, normalize_hold_key, parse_shortcut
from .model_cards import MODEL_SOURCES
from .models import ASR_MODEL, SENSE_MODEL, human_bytes
from .theme import COLORS, set_inline_status
from .updates import PAGE as RELEASES_PAGE
from .visuals import OrbView, make_icon


def _autostart_default_note() -> str:
    if sys.platform == "win32":
        return ("登录后自动驻留系统托盘，按快捷键就能听写。以管理员身份运行时，"
                "开机自启也会使用管理员权限且登录时不弹 UAC。不会自动打开主窗口。")
    return "登录后自动驻留系统托盘 / 菜单栏，按快捷键就能听写。不会自动打开主窗口。"


def _label(text: str = "", role: str = "", *, wrap: bool = False) -> QLabel:
    label = QLabel(text)
    if role:
        label.setObjectName(role)
    if wrap:
        label.setWordWrap(True)
    return label


def _vbox(margins: tuple[int, int, int, int] = (0, 0, 0, 0), spacing: int = 0) -> QVBoxLayout:
    box = QVBoxLayout()
    box.setContentsMargins(*margins)
    box.setSpacing(spacing)
    return box


def _hbox(margins: tuple[int, int, int, int] = (0, 0, 0, 0), spacing: int = 0) -> QHBoxLayout:
    box = QHBoxLayout()
    box.setContentsMargins(*margins)
    box.setSpacing(spacing)
    return box


class _NoWheelComboBox(QComboBox):
    """A dropdown that never changes its selection from mouse-wheel scrolling."""

    def wheelEvent(self, event) -> None:
        event.ignore()


class MainWindow(QMainWindow):
    asr_action_requested = Signal()
    llm_action_requested = Signal()
    settings_saved = Signal(object)
    permissions_requested = Signal()
    permissions_rechecked = Signal()
    update_requested = Signal()
    devices_refresh_requested = Signal()
    hidden_to_tray = Signal()
    close_to_quit = Signal()
    shortcut_capture_changed = Signal(bool)
    open_asr_models_requested = Signal()
    open_llm_models_requested = Signal()
    model_state_changed = Signal(str)

    def __init__(self, config: AppConfig, paths, parent=None):
        super().__init__(parent)
        self.base_config = config
        self.paths = paths
        self._last_text = ""
        self._state = "idle"
        self._devices = []
        self._hide_on_close = False
        self._autostart_supported = True
        self._force_close = False
        self._asr_state = "missing"
        self._llm_state = "disabled"
        self._copy_reset_timer = QTimer(self)
        self._copy_reset_timer.setSingleShot(True)

        self.setWindowTitle("语流 · 离线语音输入")
        self.setWindowIcon(make_icon())
        self.resize(1080, 780)
        self.setMinimumSize(980, 680)

        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        root_layout = QHBoxLayout(root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        self._build_sidebar(root_layout)
        self._build_content(root_layout)
        self._apply_config_to_ui(config)
        self.set_state("idle")
        self._set_default_model_texts()

    # -- construction helpers -------------------------------------------
    def _build_sidebar(self, root_layout: QHBoxLayout) -> None:
        sidebar = QWidget()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(216)
        box = _vbox((20, 24, 20, 20), 8)

        brand = _hbox(spacing=12)
        brand.setContentsMargins(4, 0, 0, 8)
        mark = QLabel()
        mark.setPixmap(make_icon_pixmap_safe(54))
        mark.setFixedSize(54, 54)
        brand.addWidget(mark, 0, Qt.AlignmentFlag.AlignVCenter)
        names = _vbox(spacing=1)
        names.addWidget(_label("语流", "brandName"))
        names.addWidget(_label("YULIU · 离线语音输入", "brandSub"))
        brand.addLayout(names, 1)
        box.addLayout(brand)
        box.addSpacing(20)

        self.nav_buttons = []
        self.nav_group = QButtonGroup(self)
        for i, text in enumerate(("离线听写", "模型与修正", "设置")):
            button = QPushButton(text)
            button.setObjectName("navButton")
            button.setCheckable(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setMinimumHeight(44)
            self.nav_group.addButton(button, i)
            self.nav_buttons.append(button)
            box.addWidget(button)
        self.nav_buttons[0].setChecked(True)
        self.nav_group.idClicked.connect(self._switch_page)

        box.addStretch(1)
        tip = _label("录音不落盘\n转写不离开本机\n无账号 · 无遥测", "brandFooter", wrap=True)
        tip.setStyleSheet("line-height: 1.6;")
        box.addWidget(tip)
        box.addSpacing(12)
        box.addWidget(_label("v" + __version__ + " · MIT", "brandFooter"))
        sidebar.setLayout(box)
        root_layout.addWidget(sidebar)

    def _build_content(self, root_layout: QHBoxLayout) -> None:
        right = QWidget()
        right.setObjectName("root")
        v = QVBoxLayout(right)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.stack = QStackedWidget()
        v.addWidget(self.stack, 1)

        footer = QFrame()
        footer.setStyleSheet("QFrame { background: #070C16; border-top: 1px solid #152137; }")
        fbox = _hbox((34, 9, 34, 9), 10)
        self.notice_dot = QLabel("●")
        self.notice_dot.setStyleSheet("color: #697B96; font-size: 10px;")
        fbox.addWidget(self.notice_dot)
        self.notice_label = QLabel("随时可以开始听写。")
        self.notice_label.setStyleSheet("color: #98A9C4; font-size: 12px;")
        self.notice_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.notice_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        fbox.addWidget(self.notice_label, 1)
        self.footer_keys = QLabel("")
        self.footer_keys.setStyleSheet("color: #63758F; font-size: 11px;")
        fbox.addWidget(self.footer_keys)
        footer.setLayout(fbox)
        v.addWidget(footer)
        root_layout.addWidget(right, 1)

        self.stack.addWidget(self._build_home_page())
        self.stack.addWidget(self._build_models_page())
        self.stack.addWidget(self._build_settings_page())

    def _new_scroll_page(self) -> tuple[QScrollArea, QVBoxLayout]:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = QWidget()
        body.setObjectName("pageBody")
        box = _vbox((34, 28, 34, 30), 16)
        body.setLayout(box)
        scroll.setWidget(body)
        return scroll, box

    def _card(self, margins: tuple[int, int, int, int] = (22, 20, 22, 20), spacing: int = 10) -> tuple[QFrame, QVBoxLayout]:
        frame = QFrame()
        frame.setObjectName("card")
        box = _vbox(margins, spacing)
        frame.setLayout(box)
        return frame, box

    def _page_header(self, box: QVBoxLayout, title: str, subtitle: str) -> None:
        box.addWidget(_label(title, "pageTitle"))
        sub = _label(subtitle, "pageSub", wrap=True)
        box.addWidget(sub)
        box.addSpacing(2)

    # -- home page -------------------------------------------------------
    def _build_home_page(self) -> QScrollArea:
        scroll, box = self._new_scroll_page()
        title_row = _hbox(spacing=12)
        title_col = _vbox(spacing=2)
        title_col.addWidget(_label("离线听写", "pageTitle"))
        title_col.addWidget(_label("语音只在本机处理，不保存录音。", "pageSub"))
        title_row.addLayout(title_col, 1)
        self.state_pill = QLabel()
        self.state_pill.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title_row.addWidget(self.state_pill, 0, Qt.AlignmentFlag.AlignTop)
        box.addLayout(title_row)
        box.addSpacing(2)

        self.home_perm_hint = _label(
            "尚未获得辅助功能权限。请到“设置”中完成授权，才能读取输入焦点和监听全局快捷键。",
            "fieldLabel", wrap=True)
        self.home_perm_hint.setStyleSheet("color: #FFD27D; background: #2B2415; border: 1px solid #5A4A25; border-radius: 10px; padding: 10px 12px;")
        self.home_perm_hint.hide()
        box.addWidget(self.home_perm_hint)

        self.home_asr_banner = QFrame()
        self.home_asr_banner.setStyleSheet("QFrame { background: #2C2517; border: 1px solid #5E4B26; border-radius: 11px; }")
        banner_box = _hbox((14, 10, 12, 10), 12)
        self.home_asr_banner_text = _label("", "fieldLabel", wrap=True)
        self.home_asr_banner_text.setStyleSheet("color: #FFE1A6; background: transparent; border: none;")
        banner_box.addWidget(self.home_asr_banner_text, 1)
        self.home_asr_action = QPushButton("修复模型")
        self.home_asr_action.setObjectName("primaryButton")
        self.home_asr_action.setCursor(Qt.CursorShape.PointingHandCursor)
        self.home_asr_action.clicked.connect(self.asr_action_requested.emit)
        banner_box.addWidget(self.home_asr_action)
        self.home_asr_banner.setLayout(banner_box)
        self.home_asr_banner.hide()
        box.addWidget(self.home_asr_banner)

        hero, hero_box = self._card((24, 22, 24, 22), 0)
        row = _hbox(spacing=24)
        self.hero_orb = OrbView(118)
        row.addWidget(self.hero_orb, 0, Qt.AlignmentFlag.AlignVCenter)
        col = _vbox(spacing=8)
        self.state_title = _label("准备好听写了", "bigState")
        self.state_desc = _label("在任意应用的可编辑输入框中停好光标，然后按下快捷键。", "heroLead", wrap=True)
        col.addWidget(self.state_title)
        col.addWidget(self.state_desc)
        col.addSpacing(8)
        chips = _hbox(spacing=12)
        toggle_chip, toggle_inner = self._shortcut_chip()
        self.toggle_key_label = toggle_inner["key"]
        self.toggle_hint_label = toggle_inner["hint"]
        hold_chip, hold_inner = self._shortcut_chip()
        self.hold_key_label = hold_inner["key"]
        self.hold_hint_label = hold_inner["hint"]
        self.hold_chip = hold_chip
        chips.addWidget(toggle_chip, 1)
        chips.addWidget(hold_chip, 1)
        col.addLayout(chips)
        note = _label("在可编辑输入框内开始听写。移动光标或切换可写输入框时继续录音。", "tiny", wrap=True)
        col.addWidget(note)
        row.addLayout(col, 1)
        hero_box.addLayout(row)
        box.addWidget(hero)

        bottom = _hbox(spacing=16)
        last_card, last_box = self._card((22, 18, 22, 18), 8)
        top = _hbox(spacing=8)
        top.addWidget(_label("上次听写", "cardTitle"))
        top.addStretch(1)
        self.copy_button = QPushButton("复制")
        self.copy_button.setObjectName("ghostButton")
        self.copy_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.copy_button.clicked.connect(self._copy_last_text)
        self.copy_button.setEnabled(False)
        top.addWidget(self.copy_button)
        last_box.addLayout(top)
        self.last_text_label = _label("开始一次听写后，识别出的文字会显示在这里。", "lastText", wrap=True)
        self.last_text_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.last_text_label.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.last_text_label.setMinimumHeight(86)
        last_box.addWidget(self.last_text_label, 1)
        self.last_count_label = _label("仅本次运行保留，不写入磁盘。", "tiny")
        last_box.addWidget(self.last_count_label)
        bottom.addWidget(last_card, 3)

        status_card, status_box = self._card((22, 18, 22, 18), 10)
        status_box.addWidget(_label("此刻的状态", "cardTitle"))
        self.home_mic_label = self._status_row(status_box, "麦克风")
        self.home_asr_mode = self._status_row(status_box, "识别模式")
        self.home_asr_pill = QLabel()
        self.home_asr_pill.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._add_row_widget(status_box, "离线识别", self.home_asr_pill)
        self.home_llm_pill = QLabel()
        self.home_llm_pill.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._add_row_widget(status_box, "智能修正", self.home_llm_pill)
        self.home_network_label = self._add_plain_row(status_box, "网络", "默认本地 · 无云端请求")
        status_box.addStretch(1)
        bottom.addWidget(status_card, 2)
        box.addLayout(bottom)
        box.addStretch(1)

        self.copy_reset_timer = QTimer(self)
        self.copy_reset_timer.setSingleShot(True)
        self.copy_reset_timer.timeout.connect(lambda: self.copy_button.setText("复制"))
        return scroll

    def _shortcut_chip(self) -> tuple[QFrame, dict[str, QLabel]]:
        frame = QFrame()
        frame.setObjectName("chip")
        frame.setMinimumHeight(74)
        box = _vbox((14, 10, 14, 10), 2)
        key = _label("—", "chipKey")
        hint = _label("", "chipHint", wrap=True)
        box.addWidget(key)
        box.addWidget(hint)
        frame.setLayout(box)
        return frame, {"key": key, "hint": hint}

    def _status_row(self, parent_box: QVBoxLayout, name: str) -> QLabel:
        row = _hbox(spacing=10)
        label = _label(name, "muted")
        label.setFixedWidth(82)
        row.addWidget(label)
        value = _label("—", "fieldLabel", wrap=True)
        value.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        row.addWidget(value, 1)
        parent_box.addLayout(row)
        return value

    def _add_row_widget(self, parent_box: QVBoxLayout, name: str, widget: QWidget) -> None:
        row = _hbox(spacing=10)
        label = _label(name, "muted")
        label.setFixedWidth(82)
        row.addWidget(label)
        row.addWidget(widget, 0, Qt.AlignmentFlag.AlignLeft)
        row.addStretch(1)
        parent_box.addLayout(row)

    def _add_plain_row(self, parent_box: QVBoxLayout, name: str, value: str) -> QLabel:
        label = self._status_row(parent_box, name)
        label.setText(value)
        return label

    def _set_default_model_texts(self) -> None:
        self.set_asr_status("loading", "正在检查离线识别模型。")
        self.set_llm_status("disabled", "尚未检查本地修正模型。")

    # -- models page -----------------------------------------------------
    def _build_models_page(self) -> QScrollArea:
        scroll, box = self._new_scroll_page()
        self._page_header(box, "模型", "语音识别可在 X-ASR 与 SenseVoiceSmall 中二选一；文字校对使用固定的随包模型。")

        asr_card, asr_box = self._card()
        top = _hbox(spacing=12)
        info = _vbox(spacing=5)
        info.addWidget(_label("语音识别模型", "cardTitle"))
        self.asr_mode_label = _label("", "fieldLabel", wrap=True)
        info.addWidget(self.asr_mode_label)
        info.addWidget(_label(MODEL_SOURCES["asr"], "tiny", wrap=True))
        info.addWidget(_label(MODEL_SOURCES["sensevoice"], "tiny", wrap=True))
        top.addLayout(info, 1)
        self.asr_badge = QLabel()
        self.asr_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        top.addWidget(self.asr_badge, 0, Qt.AlignmentFlag.AlignTop)
        asr_box.addLayout(top)
        self.asr_message_label = _label("", "muted", wrap=True)
        asr_box.addWidget(self.asr_message_label)
        self.asr_progress = QProgressBar()
        self.asr_progress.setTextVisible(False)
        self.asr_progress.hide()
        asr_box.addWidget(self.asr_progress)
        asr_buttons = _hbox(spacing=10)
        self.asr_action = QPushButton("修复识别模型")
        self.asr_action.setObjectName("primaryButton")
        self.asr_action.setCursor(Qt.CursorShape.PointingHandCursor)
        self.asr_action.clicked.connect(self.asr_action_requested.emit)
        asr_buttons.addWidget(self.asr_action)
        self.open_asr_models_button = QPushButton("选择语音识别模型")
        self.open_asr_models_button.setObjectName("secondaryButton")
        self.open_asr_models_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.open_asr_models_button.clicked.connect(self.open_asr_models_requested.emit)
        asr_buttons.addWidget(self.open_asr_models_button)
        asr_buttons.addStretch(1)
        asr_box.addLayout(asr_buttons)
        box.addWidget(asr_card)

        llm_card, llm_box = self._card()
        top = _hbox(spacing=12)
        info = _vbox(spacing=5)
        info.addWidget(_label("本地纠错模型", "cardTitle"))
        info.addWidget(_label("Qwen3.5 0.8B · 固定校对模型", "muted", wrap=True))
        info.addWidget(_label(MODEL_SOURCES["llm"], "tiny", wrap=True))
        top.addLayout(info, 1)
        self.llm_badge = QLabel()
        self.llm_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        top.addWidget(self.llm_badge, 0, Qt.AlignmentFlag.AlignTop)
        llm_box.addLayout(top)
        self.llm_message_label = _label("", "muted", wrap=True)
        llm_box.addWidget(self.llm_message_label)
        self.llm_progress = QProgressBar()
        self.llm_progress.setTextVisible(False)
        self.llm_progress.hide()
        llm_box.addWidget(self.llm_progress)
        llm_buttons = _hbox(spacing=10)
        self.llm_action = QPushButton("安装本地修正组件")
        self.llm_action.setObjectName("primaryButton")
        self.llm_action.setCursor(Qt.CursorShape.PointingHandCursor)
        self.llm_action.clicked.connect(self.llm_action_requested.emit)
        llm_buttons.addWidget(self.llm_action)
        self.open_llm_models_button = QPushButton("打开本地纠错窗口")
        self.open_llm_models_button.setObjectName("secondaryButton")
        self.open_llm_models_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.open_llm_models_button.clicked.connect(self.open_llm_models_requested.emit)
        self.open_llm_models_button.hide()
        llm_buttons.addWidget(self.open_llm_models_button)
        llm_buttons.addStretch(1)
        llm_box.addLayout(llm_buttons)
        box.addWidget(llm_card)

        guide_card, guide_box = self._card()
        guide_box.addWidget(_label("卡片怎样用", "sectionTitle"))
        guide = QLabel(
            "<div style='line-height:165%'>"
            "• 语音识别在 X-ASR 与 SenseVoiceSmall 中二选一，不能同时启用。<br>"
            "• 文字校对固定使用随包 Qwen，只做错字、漏词、重复词和标点校对。<br>"
            "• 不提供文字模型配置、整理模板、翻译或自定义提示词。"
            "</div>"
        )
        guide.setObjectName("muted")
        guide.setWordWrap(True)
        guide.setTextFormat(Qt.TextFormat.RichText)
        guide_box.addWidget(guide)
        box.addWidget(guide_card)

        note = _label(
            "模型属于各自项目，许可见模型主页；它们不改变语流应用代码的 MIT 许可。",
            "tiny", wrap=True)
        box.addWidget(note)
        box.addStretch(1)
        return scroll

    def _build_settings_page(self) -> QScrollArea:
        scroll, box = self._new_scroll_page()
        self._page_header(box, "设置", "快捷键、麦克风、修正与后台运行。保存后立即生效，并在下次听写时使用。")

        perm_card, perm_box = self._card((18, 13, 18, 13), 8)
        row = _hbox(spacing=12)
        self.perm_summary = _label("正在检查系统权限…", "muted", wrap=True)
        row.addWidget(self.perm_summary, 1)
        self.perm_button = QPushButton("授权辅助功能" if sys.platform == "darwin" else "授权并重新检查")
        self.perm_button.setObjectName("secondaryButton")
        self.perm_button.setCursor(Qt.CursorShape.PointingHandCursor)
        if sys.platform == "darwin":
            self.perm_button.setToolTip("创建新的辅助功能授权，或清理语流旧的授权记录后重新请求；不影响其他应用或麦克风。")
        self.perm_button.clicked.connect(self.permissions_requested.emit)
        row.addWidget(self.perm_button)
        self.check_perm_button = QPushButton("重新检查")
        self.check_perm_button.setObjectName("secondaryButton")
        self.check_perm_button.setToolTip("只检查当前权限，不发起授权或打开系统设置")
        self.check_perm_button.clicked.connect(self.permissions_rechecked.emit)
        self.check_perm_button.setVisible(sys.platform == "darwin")
        row.addWidget(self.check_perm_button)
        perm_box.addLayout(row)
        box.addWidget(perm_card)

        trigger_card, trigger_box = self._card()
        trigger_box.addWidget(_label("触发方式", "sectionTitle"))
        form = QGridLayout()
        form.setHorizontalSpacing(16)
        form.setVerticalSpacing(7)
        form.setColumnStretch(1, 1)

        form.addWidget(_label("切换快捷键", "fieldLabel"), 0, 0)
        self.toggle_capture = ShortcutCaptureButton("toggle", "ctrl+alt+space")
        form.addWidget(self.toggle_capture, 0, 1)
        form.addWidget(_label("点击按钮后直接按下组合键（例如 Ctrl+Alt+Space）；Esc 取消。与长按键重叠、缺少修饰键、系统保留或已被占用的组合会提示并阻止保存。", "tiny", wrap=True), 1, 1)

        form.addWidget(_label("按住说话", "fieldLabel"), 2, 0)
        hold_row = _hbox(spacing=10)
        self.hold_capture = ShortcutCaptureButton("hold", "f8")
        hold_row.addWidget(self.hold_capture, 1)
        self.hold_enabled_check = QCheckBox("启用长按说话")
        hold_row.addWidget(self.hold_enabled_check)
        form.addLayout(hold_row, 2, 1)
        form.addWidget(_label("点击按钮后按下 F1-F24、单个修饰键（如 Alt）或 Caps Lock；字母或空格会干扰正常输入，因此不接受。", "tiny", wrap=True), 3, 1)
        trigger_box.addLayout(form)
        self.shortcut_error = _label("", "tiny", wrap=True)
        self.shortcut_error.setStyleSheet("color: #FF9E9E;")
        self.shortcut_error.hide()
        trigger_box.addWidget(self.shortcut_error)
        reset_row = _hbox(spacing=10)
        reset_row.addStretch(1)
        self.reset_shortcut_button = QPushButton("恢复默认快捷键")
        self.reset_shortcut_button.setObjectName("ghostButton")
        self.reset_shortcut_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.reset_shortcut_button.clicked.connect(self._reset_shortcuts)
        reset_row.addWidget(self.reset_shortcut_button)
        trigger_box.addLayout(reset_row)
        self.toggle_capture.capture_error.connect(self._show_shortcut_error)
        self.hold_capture.capture_error.connect(self._show_shortcut_error)
        self.toggle_capture.capture_state_changed.connect(self._clear_shortcut_error)
        self.hold_capture.capture_state_changed.connect(self._clear_shortcut_error)
        self.toggle_capture.capture_state_changed.connect(self.shortcut_capture_changed)
        self.hold_capture.capture_state_changed.connect(self.shortcut_capture_changed)
        self.hold_enabled_check.toggled.connect(self.hold_capture.setEnabled)
        self.hold_enabled_check.toggled.connect(lambda enabled: None if enabled else self.hold_capture.cancel_capture())
        self.toggle_capture.captured.connect(self._on_shortcut_captured)
        self.hold_capture.captured.connect(self._on_shortcut_captured)
        self.hold_enabled_check.toggled.connect(self._on_hold_enabled_toggled)
        box.addWidget(trigger_card)

        mic_card, mic_box = self._card()
        mic_box.addWidget(_label("麦克风", "sectionTitle"))
        mic_row = _hbox(spacing=10)
        self.mic_combo = _NoWheelComboBox()
        self.mic_combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.mic_combo.setMaxVisibleItems(14)
        mic_row.addWidget(self.mic_combo, 1)
        self.mic_refresh_button = QPushButton("刷新设备")
        self.mic_refresh_button.setObjectName("secondaryButton")
        self.mic_refresh_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.mic_refresh_button.clicked.connect(self.devices_refresh_requested.emit)
        mic_row.addWidget(self.mic_refresh_button)
        mic_box.addLayout(mic_row)
        self.mic_hint = _label(
            "默认使用系统输入设备。麦克风接入或移除时列表会自动刷新；所选麦克风不可用时会重扫，仍不可用则切换到系统默认设备。",
            "tiny", wrap=True)
        mic_box.addWidget(self.mic_hint)
        box.addWidget(mic_card)

        startup_card, startup_box = self._card()
        startup_box.addWidget(_label("启动与后台", "sectionTitle"))
        self.autostart_check = QCheckBox("开机时自动启动语流（后台运行）")
        startup_box.addWidget(self.autostart_check)
        self.autostart_note = _label(
            _autostart_default_note(), "tiny", wrap=True)
        startup_box.addWidget(self.autostart_note)
        self.background_check = QCheckBox("关闭主窗口后继续在后台运行（系统托盘 / 菜单栏）")
        startup_box.addWidget(self.background_check)
        startup_box.addWidget(_label(
            "取消勾选后，关闭主窗口会退出语流，快捷键也随之停止；需要彻底退出时始终可使用托盘菜单的“退出”。",
            "tiny", wrap=True))
        box.addWidget(startup_card)

        updates, update_box = self._card()
        row = _hbox(spacing=12)
        row.addWidget(_label("软件更新  ·  v" + __version__, "sectionTitle"), 1)
        self.update_button = QPushButton("检查更新")
        self.update_button.setObjectName("secondaryButton")
        self.update_button.clicked.connect(self.update_requested.emit)
        row.addWidget(self.update_button)
        update_box.addLayout(row)
        self.auto_update_check = QCheckBox("自动检查并下载 GitHub 正式版，确认后重启安装")
        update_box.addWidget(self.auto_update_check)
        self.update_status = _label("仅访问 GitHub 获取版本和安装包，不发送听写内容。", "tiny", wrap=True)
        self.update_status.setTextFormat(Qt.TextFormat.PlainText)
        update_box.addWidget(self.update_status)
        self.update_manual_link = QLabel()
        self.update_manual_link.setTextFormat(Qt.TextFormat.RichText)
        self.update_manual_link.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
        self.update_manual_link.setOpenExternalLinks(True)
        self.update_manual_link.setText(
            f'<a href="{RELEASES_PAGE}" style="color: {COLORS["ACCENT"]}; font-weight: 600;">'
            "打开 GitHub 发布页手动更新</a>"
        )
        self.update_manual_link.hide()
        update_box.addWidget(self.update_manual_link)
        self.update_progress = QProgressBar()
        self.update_progress.setRange(0, 100)
        self.update_progress.hide()
        update_box.addWidget(self.update_progress)
        box.addWidget(updates)

        corr_card, corr_box = self._card()
        corr_box.addWidget(_label("识别与智能修正", "sectionTitle"))
        self.settings_asr_mode = _label("", "muted", wrap=True)
        corr_box.addWidget(self.settings_asr_mode)
        self.correction_check = QCheckBox("启用本地 AI 修正")
        corr_box.addWidget(self.correction_check)
        corr_box.addWidget(_label("固定使用随包模型进行校对，不提供模型或提示词配置。", "tiny", wrap=True))
        box.addWidget(corr_card)

        save_row = _hbox(spacing=12)
        self.save_button = QPushButton("保存设置")
        self.save_button.setObjectName("primaryButton")
        self.save_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.save_button.clicked.connect(self._on_save_clicked)
        save_row.addWidget(self.save_button)
        self.reset_settings_button = QPushButton("恢复默认设置")
        self.reset_settings_button.setObjectName("secondaryButton")
        self.reset_settings_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.reset_settings_button.clicked.connect(self._reset_settings_defaults)
        save_row.addWidget(self.reset_settings_button)
        self.settings_feedback = _label("", "muted")
        save_row.addWidget(self.settings_feedback, 1)
        box.addLayout(save_row)

        about_card, about_box = self._card()
        about_box.addWidget(_label("隐私与数据", "sectionTitle"))
        about = QLabel(
            "<div style='line-height:165%'>"
            "• 音频只在内存中处理，不保存录音文件。<br>"
            "• 不保存转写历史；主窗口显示的“上次听写”只存在于本次运行。<br>"
            "• 日志只包含状态、耗时和错误类型，不包含转写正文。<br>"
            "• 语音识别和文字修正在本机完成。<br>"
            "• 开启软件更新后会访问 GitHub 检查版本和下载程序，不会上传音频、转写或模型。"
            "</div>"
        )
        about.setObjectName("muted")
        about.setTextFormat(Qt.TextFormat.RichText)
        about.setWordWrap(True)
        about_box.addWidget(about)
        about_box.addWidget(_label("语流 " + __version__ + " · MIT License · 数据目录：" + str(self.paths.home), "tiny", wrap=True))
        box.addWidget(about_card)
        box.addStretch(1)
        return scroll

    # -- sidebar / generic slots ----------------------------------------
    def _switch_page(self, index: int) -> None:
        self.stack.setCurrentIndex(int(index))

    def show_page(self, index: int) -> None:
        self.stack.setCurrentIndex(int(index))
        if 0 <= index < len(self.nav_buttons):
            self.nav_buttons[index].setChecked(True)

    def set_hide_on_close(self, enabled: bool) -> None:
        self._hide_on_close = bool(enabled)

    def set_update_status(self, message: str, action: str = "检查更新", *, busy: bool = False) -> None:
        self.update_status.setText(message)
        self.update_button.setText(action)
        self.update_button.setEnabled(not busy)
        self.update_progress.hide()
        self.update_manual_link.hide()

    def show_update_manual_link(self) -> None:
        self.update_manual_link.show()

    def set_update_progress(self, done: int, total: int) -> None:
        self.update_progress.setVisible(total > 0)
        if total:
            self.update_progress.setValue(min(100, done * 100 // total))
        else:
            self.update_status.setText("正在检查安装包和应用身份…")

    def set_autostart_availability(self, supported: bool, reason: str = "") -> None:
        self._autostart_supported = bool(supported)
        if supported:
            self.autostart_check.setEnabled(True)
            self.autostart_note.setText(_autostart_default_note())
        else:
            self.autostart_check.setChecked(False)
            self.autostart_check.setEnabled(False)
            self.autostart_note.setText(reason or "当前平台未实现开机自启（支持 Windows 与 macOS）。")

    def force_close(self) -> None:
        self._force_close = True
        self.close()

    def closeEvent(self, event) -> None:
        if self._hide_on_close and not self._force_close:
            event.ignore()
            self.hide()
            self.hidden_to_tray.emit()
        else:
            event.accept()
            if not self._force_close:
                self.close_to_quit.emit()

    # -- external status setters ----------------------------------------
    def show_notice(self, message: str, kind: str = "info") -> None:
        color = {"info": COLORS["ACCENT"], "success": COLORS["GREEN"],
                 "warn": COLORS["AMBER"], "error": COLORS["RED"]}.get(kind, COLORS["MUTED"])
        self.notice_label.setText(message)
        self.notice_label.setStyleSheet(f"color: {color}; font-size: 12px;")
        self.notice_dot.setStyleSheet(f"color: {color}; font-size: 10px;")

    def set_state(self, state: str) -> None:
        self._state = state
        if self.notice_label.text().startswith(("正在聆听。", "正在收尾。")):
            if state == "finalizing":
                self.show_notice("正在收尾。正在完成最后的语音识别。")
            elif state == "idle":
                self.show_notice("听写已结束，随时可以再次开始。", "success")
        if state == "listening":
            set_inline_status(self.state_pill, "● 正在聆听", "info")
            self.state_title.setText("正在聆听…")
            timing = "长语音分段显示文字" if self.base_config.asr_mode == "sensevoice" else "实时显示文字"
            self.state_desc.setText(f"请自然说话，{timing}。再次按快捷键或松开长按键即可结束。")
            self.hero_orb.set_mode("listening")
        elif state == "finalizing":
            set_inline_status(self.state_pill, "● 正在收尾", "info")
            self.state_title.setText("正在收尾…")
            self.state_desc.setText("正在处理最后的语音。此时继续输入、点击或切换焦点会停止改写输入框。最终结果可在上次听写中查看。")
            self.hero_orb.set_mode("finalizing")
        else:
            set_inline_status(self.state_pill, "待命", "neutral")
            self.state_title.setText("准备好听写了")
            self.state_desc.setText("在任意应用的可编辑输入框中停好光标，然后按下快捷键。")
            self.hero_orb.set_mode("ready")

    def set_level(self, level: float) -> None:
        self.hero_orb.set_level(level)

    def set_devices(self, devices, selected: int | None) -> None:
        self._devices = list(devices)
        self.mic_combo.blockSignals(True)
        self.mic_combo.clear()
        self.mic_combo.addItem("系统默认输入设备", None)
        for device in self._devices:
            self.mic_combo.addItem(device.label(), device.index)
        found = False
        if selected is not None:
            for i in range(self.mic_combo.count()):
                if self.mic_combo.itemData(i) == selected:
                    self.mic_combo.setCurrentIndex(i)
                    found = True
                    break
        if not found and selected is not None:
            self.mic_combo.addItem(f"已失效的设备（#{selected}）", selected)
            self.mic_combo.setCurrentIndex(self.mic_combo.count() - 1)
        if selected is None:
            self.mic_combo.setCurrentIndex(0)
        self.mic_combo.blockSignals(False)
        self._update_microphone_summary(selected)

    def _update_microphone_summary(self, selected: int | None) -> None:
        if not self._devices:
            self.home_mic_label.setText("没有检测到输入设备")
            self.home_mic_label.setStyleSheet("color: #FF9E9E;")
            return
        if selected is None:
            default = next((d for d in self._devices if d.is_default), self._devices[0])
            self.home_mic_label.setText(default.name)
        else:
            device = next((d for d in self._devices if d.index == selected), None)
            self.home_mic_label.setText(device.name if device is not None else "所选麦克风不可用")
            if device is None:
                self.home_mic_label.setStyleSheet("color: #FF9E9E;")
            else:
                self.home_mic_label.setStyleSheet("")

    def set_permission_status(
        self, ok: bool, message: str, *, can_request: bool = True,
        suggestion: str = "",
    ) -> None:
        if ok:
            self.perm_summary.setText(
                suggestion or "权限正常：可以读取输入焦点并监听全局快捷键。"
            )
            self.perm_button.hide()
            if suggestion:
                self.home_perm_hint.setText(suggestion)
                self.home_perm_hint.show()
            else:
                self.home_perm_hint.hide()
        else:
            self.perm_summary.setText(message or "需要辅助功能权限才能读取输入焦点并监听快捷键。")
            self.perm_button.setVisible(can_request)
            self.home_perm_hint.setText("请到语流的“设置”页查看输入权限，已授权可直接点击“重新检查”。")
            self.home_perm_hint.show()

    def set_asr_status(self, status: str, message: str) -> None:
        self._asr_state = status
        self.asr_message_label.setText(message)
        self.model_state_changed.emit("asr")
        if status == "missing":
            set_inline_status(self.asr_badge, "未安装", "warn")
            self.asr_progress.hide()
            self.asr_action.setText("修复识别模型")
            self.asr_action.setEnabled(True)
            self.asr_action.show()
            set_inline_status(self.home_asr_pill, "未安装", "warn")
            self.home_asr_banner_text.setText(message or "离线识别模型尚未就绪。")
            self.home_asr_action.setText("修复模型")
            self.home_asr_action.setEnabled(True)
            self.home_asr_action.show()
            self.home_asr_banner.show()
        elif status == "installing":
            set_inline_status(self.asr_badge, "准备中", "info")
            self.asr_progress.setRange(0, 1000)
            self.asr_progress.setValue(0)
            self.asr_progress.show()
            self.asr_action.setText("正在准备识别模型…")
            self.asr_action.setEnabled(False)
            self.asr_action.show()
            set_inline_status(self.home_asr_pill, "准备中", "info")
            self.home_asr_banner_text.setText("正在准备识别模型…")
            self.home_asr_action.hide()
            self.home_asr_banner.show()
        elif status == "loading":
            set_inline_status(self.asr_badge, "载入中", "info")
            self.asr_progress.setRange(0, 0)
            self.asr_progress.show()
            self.asr_action.hide()
            set_inline_status(self.home_asr_pill, "载入中", "info")
            self.home_asr_banner.hide()
        elif status == "ready":
            set_inline_status(self.asr_badge, "已就绪", "good")
            self.asr_progress.hide()
            self.asr_action.hide()
            set_inline_status(self.home_asr_pill, "已就绪", "good")
            self.home_asr_banner.hide()
        else:  # error
            set_inline_status(self.asr_badge, "需要处理", "bad")
            self.asr_progress.hide()
            self.asr_action.setText("重新载入 / 检查模型")
            self.asr_action.setEnabled(True)
            self.asr_action.show()
            set_inline_status(self.home_asr_pill, "未就绪", "bad")
            self.home_asr_banner_text.setText(message)
            self.home_asr_action.setText("重试")
            self.home_asr_action.setEnabled(True)
            self.home_asr_action.show()
            self.home_asr_banner.show()

    def set_asr_progress(self, done: int, total: int) -> None:
        if self._asr_state != "installing":
            return
        pct = max(0.0, min(100.0, 100.0 * done / max(1, total)))
        self.asr_progress.setRange(0, 1000)
        self.asr_progress.setValue(int(pct * 10))
        set_inline_status(self.asr_badge, f"准备中 {pct:.0f}%", "info")
        self.asr_action.setText(f"正在准备识别模型… {pct:.0f}%")
        self.home_asr_banner_text.setText(
            f"正在准备识别模型… {human_bytes(done)} / {human_bytes(total)}")

    def set_llm_status(self, status: str, message: str) -> None:
        self._llm_state = status
        self.llm_message_label.setText(message)
        self.model_state_changed.emit("llm")
        if status == "missing":
            set_inline_status(self.llm_badge, "未安装", "warn")
            self.llm_progress.hide()
            self.llm_action.setText("安装本地修正组件")
            self.llm_action.setEnabled(True)
            self.llm_action.show()
            set_inline_status(self.home_llm_pill, "未安装", "warn")
        elif status == "installing":
            set_inline_status(self.llm_badge, "准备中", "info")
            self.llm_progress.setRange(0, 1000)
            self.llm_progress.setValue(0)
            self.llm_progress.show()
            self.llm_action.setText("正在准备本地修正组件…")
            self.llm_action.setEnabled(False)
            self.llm_action.show()
            set_inline_status(self.home_llm_pill, "准备中", "info")
        elif status == "starting":
            set_inline_status(self.llm_badge, "启动中", "info")
            self.llm_progress.hide()
            self.llm_action.setText("正在启动本地修正模型…")
            self.llm_action.setEnabled(False)
            self.llm_action.show()
            set_inline_status(self.home_llm_pill, "启动中", "info")
        elif status == "ready":
            set_inline_status(self.llm_badge, "已就绪", "good")
            self.llm_progress.hide()
            self.llm_action.hide()
            set_inline_status(self.home_llm_pill, "已就绪", "good")
        elif status == "disabled":
            set_inline_status(self.llm_badge, "已关闭", "neutral")
            self.llm_progress.hide()
            self.llm_action.hide()
            set_inline_status(self.home_llm_pill, "已关闭", "neutral")
        else:  # error
            set_inline_status(self.llm_badge, "需要处理", "bad")
            self.llm_progress.hide()
            self.llm_action.setText("重试本地修正")
            self.llm_action.setEnabled(True)
            self.llm_action.show()
            set_inline_status(self.home_llm_pill, "不可用", "bad")

    def set_llm_progress(self, done: int, total: int) -> None:
        if self._llm_state != "installing":
            return
        pct = max(0.0, min(100.0, 100.0 * done / max(1, total)))
        self.llm_progress.setRange(0, 1000)
        self.llm_progress.setValue(int(pct * 10))
        set_inline_status(self.llm_badge, f"准备中 {pct:.0f}%", "info")
        self.llm_action.setText(f"正在准备本地修正组件… {pct:.0f}%")
        self.llm_message_label.setText(
            f"正在准备本地修正模型与运行时… {human_bytes(done)} / {human_bytes(total)}")

    def preview_changed(self, text: str) -> None:
        self._last_text = text or ""
        if not text:
            self.last_text_label.setText("开始一次听写后，识别出的文字会显示在这里。")
            self.last_text_label.setStyleSheet("color: #71839E;")
            self.last_count_label.setText("仅本次运行保留，不写入磁盘。")
            self.copy_button.setEnabled(False)
            return
        self.last_text_label.setStyleSheet("")
        shown = text if len(text) <= 420 else "…" + text[-420:]
        self.last_text_label.setText(shown)
        self.last_count_label.setText(f"{len(text)} 个字符 · 仅本次运行保留，不写入磁盘。")
        self.copy_button.setEnabled(True)

    def _copy_last_text(self) -> None:
        if not self._last_text:
            return
        clipboard = QGuiApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(self._last_text)
            self.copy_button.setText("已复制")
            self.copy_reset_timer.start(1700)

    # -- settings helpers ------------------------------------------------
    def set_model_config(self, cfg: AppConfig) -> None:
        """Refresh model choices without resetting pending edits on the settings page."""
        self.base_config = cfg
        mode, detail, size = {
            "default": ("X-ASR", "实时识别普通话和英语", ASR_MODEL.total_bytes),
            "sensevoice": ("SenseVoiceSmall", "结束听写时整句识别，另支持粤语、日语和韩语", SENSE_MODEL.total_bytes),
            "dual": ("X-ASR + SenseVoiceSmall", "双开：X-ASR 实时识别，SenseVoiceSmall 收尾复核",
                     ASR_MODEL.total_bytes + SENSE_MODEL.total_bytes),
        }[cfg.asr_mode]
        self.home_asr_mode.setText(mode)
        self.asr_mode_label.setText(f"当前：{mode} · {human_bytes(size)} · {detail}")
        self.settings_asr_mode.setText(f"识别模式：{mode}。可在模型页切换 X-ASR 或 SenseVoiceSmall。")

    def _apply_config_to_ui(self, cfg: AppConfig) -> None:
        self.set_model_config(cfg)
        try:
            toggle_tokens = parse_shortcut(cfg.toggle_shortcut)
            toggle_text = "+".join(toggle_tokens)
        except ValueError:
            toggle_tokens = parse_shortcut(default_toggle_shortcut())
            toggle_text = "+".join(toggle_tokens)
        try:
            hold = normalize_hold_key(cfg.hold_key)
        except ValueError:
            hold = "f8"
        self.toggle_capture.set_spec(toggle_text)
        self.hold_capture.set_spec(hold)
        self.hold_enabled_check.setChecked(bool(cfg.hold_enabled))
        self.hold_capture.setEnabled(bool(cfg.hold_enabled))
        self.correction_check.setChecked(bool(cfg.correction_enabled))
        self.autostart_check.setChecked(bool(cfg.autostart) and self._autostart_supported)
        self.background_check.setChecked(bool(cfg.continue_in_background))
        self.auto_update_check.setChecked(cfg.auto_update)
        self.toggle_key_label.setText(format_shortcut(toggle_tokens))
        self.toggle_hint_label.setText("按一次开始 · 再按一次停止")
        if cfg.hold_enabled:
            self.hold_key_label.setText(format_shortcut((hold,)))
            self.hold_hint_label.setText("按住说话 · 松开停止")
            self.hold_chip.setEnabled(True)
        else:
            self.hold_key_label.setText("已关闭")
            self.hold_hint_label.setText("可在设置中开启长按说话")
            self.hold_chip.setEnabled(False)
        self.footer_keys.setText(format_shortcut(toggle_tokens) + (" · " + format_shortcut((hold,)) if cfg.hold_enabled else ""))
        self._update_network_summary(cfg)
        self._validate_shortcut_conflicts(show=True)

    def _collect_config(self) -> AppConfig:
        toggle_tokens = parse_shortcut(self.toggle_capture.value())
        hold = normalize_hold_key(self.hold_capture.value())
        conflict = find_hotkey_conflict(
            "+".join(toggle_tokens), hold, hold_enabled=bool(self.hold_enabled_check.isChecked()))
        if conflict:
            raise ValueError(conflict)
        microphone = self.mic_combo.currentData()
        if microphone is not None:
            try:
                microphone = int(microphone)
            except (TypeError, ValueError):
                microphone = None
        # Model/service fields (including card lists and active ids) belong to
        # the two separate model windows and are carried by base_config.
        return replace(
            self.base_config,
            toggle_shortcut="+".join(toggle_tokens),
            hold_key=hold,
            hold_enabled=bool(self.hold_enabled_check.isChecked()),
            microphone=microphone,
            correction_enabled=bool(self.correction_check.isChecked()),
            autostart=bool(self.autostart_check.isChecked()) and self._autostart_supported,
            continue_in_background=bool(self.background_check.isChecked()),
            auto_update=self.auto_update_check.isChecked(),
        )

    def _save_config_from(self, feedback: QLabel, pending: str) -> None:
        try:
            cfg = self._collect_config()
        except ValueError as exc:
            self.shortcut_error.setText(str(exc))
            self.shortcut_error.show()
            return
        self.shortcut_error.hide()
        self.settings_feedback.setText(pending)
        feedback.setText(pending)
        self.settings_saved.emit(cfg)

    def _on_save_clicked(self) -> None:
        self._save_config_from(self.settings_feedback, "正在保存…")

    def mark_settings_saved(self, cfg: AppConfig) -> None:
        self._apply_config_to_ui(cfg)
        self.settings_feedback.setText("已保存")
        QTimer.singleShot(2500, lambda: self.settings_feedback.setText(""))

    def _shortcut_conflict_message(self) -> str:
        try:
            return find_hotkey_conflict(
                self.toggle_capture.value(), self.hold_capture.value(),
                hold_enabled=bool(self.hold_enabled_check.isChecked())) or ""
        except ValueError as exc:
            return str(exc)

    def _validate_shortcut_conflicts(self, *, show: bool = True) -> bool:
        message = self._shortcut_conflict_message()
        if message:
            if show:
                self._show_shortcut_error(message)
            return False
        if show:
            self._clear_shortcut_error()
        return True

    def _on_shortcut_captured(self, *_args) -> None:
        self._validate_shortcut_conflicts(show=True)

    def _on_hold_enabled_toggled(self, *_args) -> None:
        self._validate_shortcut_conflicts(show=True)

    def _show_shortcut_error(self, message: str) -> None:
        self.shortcut_error.setText(message)
        self.shortcut_error.show()

    def _clear_shortcut_error(self, *_args) -> None:
        self.shortcut_error.hide()

    def _update_network_summary(self, cfg: AppConfig) -> None:
        usage = "本地听写"
        if cfg.auto_update and getattr(sys, "frozen", False):
            usage += " · GitHub 更新"
        self.home_network_label.setText(usage)

    def _reset_shortcuts(self) -> None:
        self.toggle_capture.set_spec(default_toggle_shortcut())
        self.hold_capture.set_spec("f8")
        self.hold_enabled_check.setChecked(True)
        self.settings_feedback.setText("已恢复默认快捷键，点击“保存设置”后生效")
        self._clear_shortcut_error()

    def _reset_settings_defaults(self) -> None:
        cfg = AppConfig()
        self._apply_config_to_ui(cfg)
        self.autostart_check.setChecked(False if not self._autostart_supported else cfg.autostart)
        self.mic_combo.setCurrentIndex(0)
        self.settings_feedback.setText("已填入默认值，点击“保存设置”后生效")
        self._clear_shortcut_error()


def make_icon_pixmap_safe(size: int):
    from .visuals import make_icon_pixmap
    return make_icon_pixmap(size)
