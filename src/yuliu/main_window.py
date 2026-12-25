"""Main window: a calm home, model manager and settings in three pages."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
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
from .model_sources import validate_download_url
from .models import (
    ASR_MODEL, LLM_MODEL, default_asr_download_url, default_llm_download_url, human_bytes,
)
from .theme import COLORS, set_inline_status
from .visuals import OrbView, make_icon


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


class MainWindow(QMainWindow):
    asr_action_requested = Signal()
    llm_action_requested = Signal()
    settings_saved = Signal(object)
    permissions_requested = Signal()
    devices_refresh_requested = Signal()
    hidden_to_tray = Signal()
    close_to_quit = Signal()
    shortcut_capture_changed = Signal(bool)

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
        for i, text in enumerate(("实时听写", "模型与修正", "设置")):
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
        title_col.addWidget(_label("实时听写", "pageTitle"))
        title_col.addWidget(_label("说到，字就到。语音只在你的电脑里流动。", "pageSub"))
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
        self.home_asr_banner_text = _label("离线识别模型尚未安装。下载一次后即可离线听写。", "fieldLabel", wrap=True)
        self.home_asr_banner_text.setStyleSheet("color: #FFE1A6; background: transparent; border: none;")
        banner_box.addWidget(self.home_asr_banner_text, 1)
        self.home_asr_action = QPushButton("安装模型")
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
        note = _label("只有当麦克风可用且焦点位于可编辑输入框时才会开始；离开焦点会自动结束。", "tiny", wrap=True)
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
        self.set_asr_status("missing", "尚未安装离线识别模型。")
        self.set_llm_status("disabled", "尚未检查本地修正服务。")

    # -- models page -----------------------------------------------------
    def _build_models_page(self) -> QScrollArea:
        scroll, box = self._new_scroll_page()
        self._page_header(box, "模型与修正", "模型文件有大小，因此不放进代码仓库：首次由你主动下载并校验，之后完全离线。")

        asr_card, asr_box = self._card()
        top = _hbox(spacing=12)
        info = _vbox(spacing=5)
        info.addWidget(_label("流式语音识别", "cardTitle"))
        self.asr_meta_label = _label(
            "X-ASR 480 ms · 中英双语 · int8 · 标点与大小写 · Apache-2.0", "muted", wrap=True)
        info.addWidget(self.asr_meta_label)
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

        asr_grid = QGridLayout()
        asr_grid.setHorizontalSpacing(12)
        asr_grid.setVerticalSpacing(7)
        asr_grid.setColumnStretch(1, 1)
        asr_grid.addWidget(_label("识别来源", "fieldLabel"), 0, 0)
        self.asr_source_combo = QComboBox()
        self.asr_source_combo.addItem("本地模型", "local")
        self.asr_source_combo.addItem("服务地址", "service")
        asr_grid.addWidget(self.asr_source_combo, 0, 1)
        asr_grid.addWidget(_label("模型目录", "fieldLabel"), 1, 0)
        asr_dir_row = _hbox(spacing=8)
        self.asr_model_path_edit = QLineEdit()
        self.asr_model_path_edit.setPlaceholderText("留空使用已下载的默认模型，或选择其他 sherpa-onnx 模型目录")
        asr_dir_row.addWidget(self.asr_model_path_edit, 1)
        self.asr_model_browse = QPushButton("浏览…")
        self.asr_model_browse.setObjectName("secondaryButton")
        self.asr_model_browse.setCursor(Qt.CursorShape.PointingHandCursor)
        self.asr_model_browse.clicked.connect(self._browse_asr_model_dir)
        asr_dir_row.addWidget(self.asr_model_browse)
        asr_grid.addLayout(asr_dir_row, 1, 1)
        asr_grid.addWidget(_label("服务地址", "fieldLabel"), 2, 0)
        self.asr_service_url_edit = QLineEdit()
        self.asr_service_url_edit.setPlaceholderText("OpenAI 兼容，例如 http://127.0.0.1:8000/v1")
        asr_grid.addWidget(self.asr_service_url_edit, 2, 1)
        asr_grid.addWidget(_label("服务模型名", "fieldLabel"), 3, 0)
        self.asr_service_model_edit = QLineEdit()
        self.asr_service_model_edit.setPlaceholderText("whisper-1")
        asr_grid.addWidget(self.asr_service_model_edit, 3, 1)
        asr_grid.addWidget(_label("下载地址", "fieldLabel"), 4, 0)
        asr_url_row = _hbox(spacing=8)
        self.asr_download_url_edit = QLineEdit()
        self.asr_download_url_edit.setPlaceholderText(default_asr_download_url())
        asr_url_row.addWidget(self.asr_download_url_edit, 1)
        self.asr_url_default_button = QPushButton("恢复默认")
        self.asr_url_default_button.setObjectName("secondaryButton")
        self.asr_url_default_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.asr_url_default_button.clicked.connect(self._reset_asr_download_url)
        asr_url_row.addWidget(self.asr_url_default_button)
        asr_grid.addLayout(asr_url_row, 4, 1)
        asr_grid.addWidget(_label("压缩包直链（.tar.bz2/.tar.gz/.zip）或模型目录基址（末尾带 /，需含 tokens.txt、encoder.int8.onnx、decoder.onnx、joiner.int8.onnx）。服务需实现 /v1/audio/transcriptions；API key 可用 YULIU_ASR_API_KEY。", "tiny", wrap=True), 5, 0, 1, 2)
        asr_box.addLayout(asr_grid)
        action_row = _hbox(spacing=10)
        self.asr_action = QPushButton("下载识别模型")
        self.asr_action.setObjectName("primaryButton")
        self.asr_action.setCursor(Qt.CursorShape.PointingHandCursor)
        self.asr_action.clicked.connect(self.asr_action_requested.emit)
        action_row.addWidget(self.asr_action)
        action_row.addStretch(1)
        asr_box.addLayout(action_row)
        box.addWidget(asr_card)

        llm_card, llm_box = self._card()
        top = _hbox(spacing=12)
        info = _vbox(spacing=5)
        info.addWidget(_label("本地 AI 修正", "cardTitle"))
        self.llm_meta_label = _label(
            LLM_MODEL.title + " · " + LLM_MODEL.license + " · 默认仅通过本机回环地址调用", "muted", wrap=True)
        info.addWidget(self.llm_meta_label)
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

        llm_grid = QGridLayout()
        llm_grid.setHorizontalSpacing(12)
        llm_grid.setVerticalSpacing(7)
        llm_grid.setColumnStretch(1, 1)
        llm_grid.addWidget(_label("修正来源", "fieldLabel"), 0, 0)
        self.llm_source_combo = QComboBox()
        self.llm_source_combo.addItem("本地模型", "local")
        self.llm_source_combo.addItem("服务地址", "service")
        llm_grid.addWidget(self.llm_source_combo, 0, 1)
        llm_grid.addWidget(_label("模型地址", "fieldLabel"), 1, 0)
        llm_file_row = _hbox(spacing=8)
        self.llm_model_path_edit = QLineEdit()
        self.llm_model_path_edit.setPlaceholderText("留空使用已下载的默认模型，或选择其他 GGUF 文件")
        llm_file_row.addWidget(self.llm_model_path_edit, 1)
        self.llm_model_browse = QPushButton("浏览…")
        self.llm_model_browse.setObjectName("secondaryButton")
        self.llm_model_browse.setCursor(Qt.CursorShape.PointingHandCursor)
        self.llm_model_browse.clicked.connect(self._browse_llm_model_file)
        llm_file_row.addWidget(self.llm_model_browse)
        llm_grid.addLayout(llm_file_row, 1, 1)
        llm_grid.addWidget(_label("服务地址", "fieldLabel"), 2, 0)
        self.llm_service_url_edit = QLineEdit()
        self.llm_service_url_edit.setPlaceholderText("OpenAI 兼容，例如 http://127.0.0.1:11434/v1")
        llm_grid.addWidget(self.llm_service_url_edit, 2, 1)
        llm_grid.addWidget(_label("服务模型名", "fieldLabel"), 3, 0)
        self.llm_service_model_edit = QLineEdit()
        self.llm_service_model_edit.setPlaceholderText("yuliu-local（Ollama 等请填实际模型名）")
        llm_grid.addWidget(self.llm_service_model_edit, 3, 1)
        llm_grid.addWidget(_label("下载地址", "fieldLabel"), 4, 0)
        llm_url_row = _hbox(spacing=8)
        self.llm_download_url_edit = QLineEdit()
        self.llm_download_url_edit.setPlaceholderText(default_llm_download_url())
        llm_url_row.addWidget(self.llm_download_url_edit, 1)
        self.llm_url_default_button = QPushButton("恢复默认")
        self.llm_url_default_button.setObjectName("secondaryButton")
        self.llm_url_default_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.llm_url_default_button.clicked.connect(self._reset_llm_download_url)
        llm_url_row.addWidget(self.llm_url_default_button)
        llm_grid.addLayout(llm_url_row, 4, 1)
        llm_grid.addWidget(_label("模型地址是本地 GGUF 文件；服务地址需支持 /v1/chat/completions，API key 可用 YULIU_LLM_API_KEY。自定义下载地址应是 .gguf 直链；默认模型使用内置 SHA-256。", "tiny", wrap=True), 5, 0, 1, 2)
        llm_box.addLayout(llm_grid)
        action_row = _hbox(spacing=10)
        self.llm_action = QPushButton("安装本地修正组件")
        self.llm_action.setObjectName("primaryButton")
        self.llm_action.setCursor(Qt.CursorShape.PointingHandCursor)
        self.llm_action.clicked.connect(self.llm_action_requested.emit)
        action_row.addWidget(self.llm_action)
        action_row.addStretch(1)
        llm_box.addLayout(action_row)
        box.addWidget(llm_card)

        model_save_row = _hbox(spacing=10)
        self.model_save_button = QPushButton("保存模型配置")
        self.model_save_button.setObjectName("primaryButton")
        self.model_save_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.model_save_button.clicked.connect(self._on_model_save_clicked)
        model_save_row.addWidget(self.model_save_button)
        self.model_feedback = _label("", "muted")
        model_save_row.addWidget(self.model_feedback, 1)
        box.addLayout(model_save_row)
        self.model_error = _label("", "tiny", wrap=True)
        self.model_error.setStyleSheet("color: #FF9E9E;")
        self.model_error.hide()
        box.addWidget(self.model_error)

        self.asr_source_combo.currentIndexChanged.connect(self._update_model_source_enabled)
        self.llm_source_combo.currentIndexChanged.connect(self._update_model_source_enabled)

        guide_card, guide_box = self._card()
        guide_box.addWidget(_label("修正怎样避免帮倒忙", "sectionTitle"))
        guide = QLabel(
            "<div style='line-height:165%'>"
            "• 识别结果先写入输入框，不等待模型。<br>"
            "• 停顿后的稳定片段才交给本地模型做最小纠错；常见口头填充词由快路径立即清理。<br>"
            "• 每次修改有字符与差异预算；相似度不足、扩写、解释或超时的结果一律丢弃，保留原文。<br>"
            "• 手动按键、鼠标点击或焦点离开会立刻结束会话，此后不再改写任何文字。"
            "</div>"
        )
        guide.setObjectName("muted")
        guide.setWordWrap(True)
        guide.setTextFormat(Qt.TextFormat.RichText)
        guide_box.addWidget(guide)
        box.addWidget(guide_card)

        note = _label(
            "模型属于各自项目，许可见模型主页；它们不改变语流应用代码的 MIT 许可。默认识别与修正都在本机运行；下载 URL 与服务地址只在你主动操作或保存配置后使用。",
            "tiny", wrap=True)
        box.addWidget(note)
        box.addStretch(1)
        return scroll

    # -- model source config helpers ------------------------------------
    def _browse_asr_model_dir(self) -> None:
        start = self.asr_model_path_edit.text().strip() or str(self.paths.home)
        path = QFileDialog.getExistingDirectory(self, "选择本地识别模型目录", start)
        if path:
            self.asr_model_path_edit.setText(path)
            index = self.asr_source_combo.findData("local")
            if index >= 0:
                self.asr_source_combo.setCurrentIndex(index)

    def _browse_llm_model_file(self) -> None:
        start = self.llm_model_path_edit.text().strip() or str(self.paths.home)
        path, _filter = QFileDialog.getOpenFileName(
            self, "选择本地修正模型", start, "GGUF 模型 (*.gguf);;所有文件 (*)")
        if path:
            self.llm_model_path_edit.setText(path)
            index = self.llm_source_combo.findData("local")
            if index >= 0:
                self.llm_source_combo.setCurrentIndex(index)

    def _reset_asr_download_url(self) -> None:
        self.asr_download_url_edit.setText(default_asr_download_url())

    def _reset_llm_download_url(self) -> None:
        self.llm_download_url_edit.setText(default_llm_download_url())

    def _update_model_source_enabled(self, *_args) -> None:
        try:
            asr_local = self.asr_source_combo.currentData() != "service"
            llm_local = self.llm_source_combo.currentData() != "service"
            for widget, enabled in (
                (self.asr_model_path_edit, asr_local), (self.asr_model_browse, asr_local),
                (self.asr_service_url_edit, not asr_local), (self.asr_service_model_edit, not asr_local),
                (self.llm_model_path_edit, llm_local), (self.llm_model_browse, llm_local),
                (self.llm_service_url_edit, not llm_local), (self.llm_service_model_edit, not llm_local),
            ):
                widget.setEnabled(enabled)
        except AttributeError:
            # Called during construction before every field exists.
            return

    def _on_model_save_clicked(self) -> None:
        self._save_config_from(self.model_feedback, "正在保存模型配置…")

    # -- settings page ---------------------------------------------------
    def _build_settings_page(self) -> QScrollArea:
        scroll, box = self._new_scroll_page()
        self._page_header(box, "设置", "快捷键、麦克风、修正与后台运行。保存后立即生效，并在下次听写时使用。")

        perm_card, perm_box = self._card((18, 13, 18, 13), 8)
        row = _hbox(spacing=12)
        self.perm_summary = _label("正在检查系统权限…", "muted", wrap=True)
        row.addWidget(self.perm_summary, 1)
        self.perm_button = QPushButton("授权并重新检查")
        self.perm_button.setObjectName("secondaryButton")
        self.perm_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.perm_button.clicked.connect(self.permissions_requested.emit)
        row.addWidget(self.perm_button)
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
        self.mic_combo = QComboBox()
        self.mic_combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.mic_combo.setMaxVisibleItems(14)
        mic_row.addWidget(self.mic_combo, 1)
        self.mic_refresh_button = QPushButton("刷新设备")
        self.mic_refresh_button.setObjectName("secondaryButton")
        self.mic_refresh_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.mic_refresh_button.clicked.connect(self.devices_refresh_requested.emit)
        mic_row.addWidget(self.mic_refresh_button)
        mic_box.addLayout(mic_row)
        self.mic_hint = _label("默认使用系统输入设备。只有设备可用、麦克风能成功打开时才会开始听写。", "tiny", wrap=True)
        mic_box.addWidget(self.mic_hint)
        box.addWidget(mic_card)

        startup_card, startup_box = self._card()
        startup_box.addWidget(_label("启动与后台", "sectionTitle"))
        self.autostart_check = QCheckBox("开机时自动启动语流（后台运行）")
        startup_box.addWidget(self.autostart_check)
        self.autostart_note = _label(
            "登录后自动驻留系统托盘 / 菜单栏，按快捷键就能听写。不会自动打开主窗口。", "tiny", wrap=True)
        startup_box.addWidget(self.autostart_note)
        self.background_check = QCheckBox("关闭主窗口后继续在后台运行（系统托盘 / 菜单栏）")
        startup_box.addWidget(self.background_check)
        startup_box.addWidget(_label(
            "取消勾选后，关闭主窗口会退出语流，快捷键也随之停止；需要彻底退出时始终可使用托盘菜单的“退出”。",
            "tiny", wrap=True))
        box.addWidget(startup_card)

        corr_card, corr_box = self._card()
        corr_box.addWidget(_label("智能修正", "sectionTitle"))
        self.correction_check = QCheckBox("启用本地 AI 修正（识别文字会先上屏，不等待模型）")
        corr_box.addWidget(self.correction_check)
        corr_box.addWidget(_label("修正模型与识别模型的来源（本地模型 / 服务地址）和下载地址在“模型与修正”页配置。保存后会立即重载相应模型。", "tiny", wrap=True))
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
            "• 音频只在内存中经过流式识别，不保存录音文件。<br>"
            "• 不保存转写历史；主窗口显示的“上次听写”只存在于本次运行。<br>"
            "• 日志只包含状态、耗时和错误类型，不包含转写正文。<br>"
            "• 默认使用本机模型，不发送云端请求；如果你配置了服务地址，识别或修正请求会发送到该地址。"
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

    def set_autostart_availability(self, supported: bool, reason: str = "") -> None:
        self._autostart_supported = bool(supported)
        if supported:
            self.autostart_check.setEnabled(True)
            self.autostart_note.setText(
                "登录后自动驻留系统托盘 / 菜单栏，按快捷键就能听写。不会自动打开主窗口。")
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
        if state == "listening":
            set_inline_status(self.state_pill, "● 正在聆听", "info")
            self.state_title.setText("正在聆听…")
            self.state_desc.setText("请自然说话。文字会实时出现在输入框里；再次按快捷键或松开长按键即可结束。")
            self.hero_orb.set_mode("listening")
        elif state == "finalizing":
            set_inline_status(self.state_pill, "● 正在收尾", "info")
            self.state_title.setText("正在收尾…")
            self.state_desc.setText("正在排空剩余尾音并完成本地修正，请稍候。焦点离开输入框会立即停止。")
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

    def set_permission_status(self, ok: bool, message: str) -> None:
        if ok:
            self.perm_summary.setText("权限正常：可以读取输入焦点并监听全局快捷键。")
            self.perm_button.hide()
            self.home_perm_hint.hide()
        else:
            self.perm_summary.setText(message or "需要辅助功能权限才能读取输入焦点并监听快捷键。")
            self.perm_button.setText("授权并重新检查")
            self.perm_button.show()
            self.home_perm_hint.setText("需要系统辅助功能权限。请到“设置”页点击“授权并重新检查”。")
            self.home_perm_hint.show()

    def set_asr_status(self, status: str, message: str) -> None:
        self._asr_state = status
        self.asr_message_label.setText(message)
        if status == "missing":
            set_inline_status(self.asr_badge, "未安装", "warn")
            self.asr_progress.hide()
            self.asr_action.setText("下载识别模型 · " + human_bytes(ASR_MODEL.total_bytes))
            self.asr_action.setEnabled(True)
            self.asr_action.show()
            set_inline_status(self.home_asr_pill, "未安装", "warn")
            self.home_asr_banner_text.setText("离线识别模型尚未安装。下载一次后即可离线听写。")
            self.home_asr_action.setText("安装模型")
            self.home_asr_action.setEnabled(True)
            self.home_asr_action.show()
            self.home_asr_banner.show()
        elif status == "installing":
            set_inline_status(self.asr_badge, "下载中", "info")
            self.asr_progress.setRange(0, 1000)
            self.asr_progress.setValue(0)
            self.asr_progress.show()
            self.asr_action.setText("正在下载识别模型…")
            self.asr_action.setEnabled(False)
            self.asr_action.show()
            set_inline_status(self.home_asr_pill, "下载中", "info")
            self.home_asr_banner_text.setText("正在下载离线识别模型。完成后会自动载入。")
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
        set_inline_status(self.asr_badge, f"下载中 {pct:.0f}%", "info")
        self.asr_action.setText(f"正在下载识别模型… {pct:.0f}%")
        self.home_asr_banner_text.setText(
            f"正在下载离线识别模型… {human_bytes(done)} / {human_bytes(total)}")

    def set_llm_status(self, status: str, message: str) -> None:
        self._llm_state = status
        self.llm_message_label.setText(message)
        if status == "missing":
            set_inline_status(self.llm_badge, "未安装", "warn")
            self.llm_progress.hide()
            self.llm_action.setText("安装本地修正组件")
            self.llm_action.setEnabled(True)
            self.llm_action.show()
            set_inline_status(self.home_llm_pill, "未安装", "warn")
        elif status == "installing":
            set_inline_status(self.llm_badge, "下载中", "info")
            self.llm_progress.setRange(0, 1000)
            self.llm_progress.setValue(0)
            self.llm_progress.show()
            self.llm_action.setText("正在下载本地修正组件…")
            self.llm_action.setEnabled(False)
            self.llm_action.show()
            set_inline_status(self.home_llm_pill, "下载中", "info")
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
        elif status == "external":
            set_inline_status(self.llm_badge, "服务地址", "good")
            self.llm_progress.hide()
            self.llm_action.hide()
            set_inline_status(self.home_llm_pill, "服务地址", "good")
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
        set_inline_status(self.llm_badge, f"下载中 {pct:.0f}%", "info")
        self.llm_action.setText(f"正在下载本地修正组件… {pct:.0f}%")
        self.llm_message_label.setText(
            f"正在下载本地修正模型与运行时… {human_bytes(done)} / {human_bytes(total)}")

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
    def _apply_config_to_ui(self, cfg: AppConfig) -> None:
        self.base_config = cfg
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
        for combo, value in ((self.asr_source_combo, cfg.asr_source), (self.llm_source_combo, cfg.llm_source)):
            index = combo.findData(value)
            combo.blockSignals(True)
            combo.setCurrentIndex(index if index >= 0 else 0)
            combo.blockSignals(False)
        self.asr_model_path_edit.setText(cfg.asr_model_path)
        self.asr_service_url_edit.setText(cfg.asr_service_url)
        self.asr_service_model_edit.setText(cfg.asr_service_model)
        self.asr_download_url_edit.setText(cfg.asr_download_url or default_asr_download_url())
        self.llm_model_path_edit.setText(cfg.llm_model_path)
        self.llm_service_url_edit.setText(cfg.external_llm_url)
        self.llm_service_model_edit.setText(cfg.llm_service_model)
        self.llm_download_url_edit.setText(cfg.llm_download_url or default_llm_download_url())
        for edit in (self.asr_download_url_edit, self.llm_download_url_edit, self.asr_model_path_edit,
                     self.llm_model_path_edit, self.asr_service_url_edit, self.llm_service_url_edit):
            edit.setCursorPosition(0)
        self._update_model_source_enabled()
        self.autostart_check.setChecked(bool(cfg.autostart) and self._autostart_supported)
        self.background_check.setChecked(bool(cfg.continue_in_background))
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

        def service_url(text: str, label: str, required: bool) -> str:
            value = text.strip().rstrip("/")
            if not value:
                if required:
                    raise ValueError(f"使用服务地址时，{label}不能为空")
                return ""
            if not value.startswith(("http://", "https://")) or any(ch.isspace() for ch in value):
                raise ValueError(f"{label}需要以 http:// 或 https:// 开头，且不能包含空格")
            return value

        asr_source = self.asr_source_combo.currentData() or "local"
        llm_source = self.llm_source_combo.currentData() or "local"
        asr_path = self.asr_model_path_edit.text().strip()
        llm_path = self.llm_model_path_edit.text().strip()
        if asr_source == "local" and asr_path and not Path(asr_path).expanduser().is_dir():
            raise ValueError(f"识别模型目录不存在：{asr_path}")
        if llm_source == "local" and llm_path and not Path(llm_path).expanduser().is_file():
            raise ValueError(f"修正模型文件不存在：{llm_path}")
        asr_service = service_url(self.asr_service_url_edit.text(), "识别服务地址", asr_source == "service")
        llm_service = service_url(self.llm_service_url_edit.text(), "修正服务地址", llm_source == "service")
        asr_download = self.asr_download_url_edit.text().strip() or default_asr_download_url()
        llm_download = self.llm_download_url_edit.text().strip() or default_llm_download_url()
        try:
            validate_download_url(asr_download)
            validate_download_url(llm_download)
        except ValueError as exc:
            raise ValueError("下载地址：" + str(exc)) from exc
        microphone = self.mic_combo.currentData()
        if microphone is not None:
            try:
                microphone = int(microphone)
            except (TypeError, ValueError):
                microphone = None
        return replace(
            self.base_config,
            toggle_shortcut="+".join(toggle_tokens),
            hold_key=hold,
            hold_enabled=bool(self.hold_enabled_check.isChecked()),
            microphone=microphone,
            correction_enabled=bool(self.correction_check.isChecked()),
            external_llm_url=llm_service,
            asr_source=asr_source,
            asr_model_path=asr_path,
            asr_service_url=asr_service,
            asr_service_model=self.asr_service_model_edit.text().strip() or "whisper-1",
            asr_download_url=asr_download,
            llm_source=llm_source,
            llm_model_path=llm_path,
            llm_service_model=self.llm_service_model_edit.text().strip() or "yuliu-local",
            llm_download_url=llm_download,
            autostart=bool(self.autostart_check.isChecked()) and self._autostart_supported,
            continue_in_background=bool(self.background_check.isChecked()),
        )

    def _save_config_from(self, feedback: QLabel, pending: str) -> None:
        try:
            cfg = self._collect_config()
        except ValueError as exc:
            self.shortcut_error.setText(str(exc))
            self.shortcut_error.show()
            self.model_error.setText(str(exc))
            self.model_error.show()
            return
        self.shortcut_error.hide()
        self.model_error.hide()
        self.settings_feedback.setText(pending)
        feedback.setText(pending)
        self.settings_saved.emit(cfg)

    def _on_save_clicked(self) -> None:
        self._save_config_from(self.settings_feedback, "正在保存…")

    def mark_settings_saved(self, cfg: AppConfig) -> None:
        self._apply_config_to_ui(cfg)
        self.model_error.hide()
        self.settings_feedback.setText("已保存")
        self.model_feedback.setText("已保存")
        QTimer.singleShot(2500, lambda: (self.settings_feedback.setText(""), self.model_feedback.setText("")))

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
        services = []
        if cfg.asr_source == "service":
            services.append("识别")
        if cfg.llm_source == "service" and cfg.correction_enabled:
            services.append("修正")
        self.home_network_label.setText(
            ("使用服务地址（" + "、".join(services) + "）") if services else "默认本地 · 无云端请求")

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
        self.model_error.hide()
        self.settings_feedback.setText("已填入默认值，点击“保存设置”后生效")
        self._clear_shortcut_error()


def make_icon_pixmap_safe(size: int):
    from .visuals import make_icon_pixmap
    return make_icon_pixmap(size)
