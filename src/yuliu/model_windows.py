"""Two standalone card-based model manager windows for ASR and local correction."""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QComboBox, QDialog, QFrame, QHBoxLayout, QLabel, QPlainTextEdit,
    QPushButton, QScrollArea, QVBoxLayout, QWidget,
)

from .config import DEFAULT_CLEANUP_PROMPT
from .model_cards import (
    CLEANUP_MODES, DEFAULT_LANGUAGE, MAX_CLEANUP_PROMPT_CHARS, MAX_DESCRIPTION_CHARS,
    default_card, valid_translation_target,
)
from .theme import set_inline_status
from .visuals import make_icon


def _label(text: str = "", role: str = "", *, wrap: bool = False) -> QLabel:
    label = QLabel(text)
    label.setTextFormat(Qt.TextFormat.PlainText)
    if role:
        label.setObjectName(role)
    if wrap:
        label.setWordWrap(True)
    return label


def _vbox(margins=(0, 0, 0, 0), spacing: int = 0) -> QVBoxLayout:
    box = QVBoxLayout()
    box.setContentsMargins(*margins)
    box.setSpacing(spacing)
    return box


def _hbox(margins=(0, 0, 0, 0), spacing: int = 0) -> QHBoxLayout:
    box = QHBoxLayout()
    box.setContentsMargins(*margins)
    box.setSpacing(spacing)
    return box


def _kind_name(kind: str) -> str:
    return "识别" if kind == "asr" else "本地纠错"


def _is_builtin(kind: str, card: dict) -> bool:
    allowed = ("default", "sensevoice") if kind == "asr" else ("default",)
    return card.get("built_in") is True and card.get("id") in allowed


class CardEditorDialog(QDialog):
    """Edit a built-in model’s notes and, for local correction, its template."""

    def __init__(self, parent, kind: str, *, card: dict | None = None,
                 options: list[dict] | None = None):
        super().__init__(parent)
        self.kind = kind
        self.original = dict(card) if card and _is_builtin(kind, card) else default_card(kind)
        self._result: dict | None = None
        self.setObjectName("root")
        self.setModal(True)
        self.setWindowTitle("配置" + _kind_name(kind) + "卡片")
        self.resize(650, 570 if kind == "llm" else 400)

        outer = _vbox((26, 22, 26, 22), 14)
        self.setLayout(outer)
        outer.addWidget(_label("配置卡片", "pageTitle"))
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        host = QWidget()
        self.body = _vbox((0, 0, 8, 0), 10)
        host.setLayout(self.body)
        self.scroll.setWidget(host)
        outer.addWidget(self.scroll, 1)
        self.body.addWidget(_label(self.original["name"], "cardTitle", wrap=True))
        self.body.addWidget(_label(self.original["source"], "muted", wrap=True))
        self._build_card_settings(self.original)
        self.body.addStretch(1)

        self.error_label = _label("", "tiny", wrap=True)
        self.error_label.setStyleSheet("color: #FF8D8D;")
        self.error_label.hide()
        outer.addWidget(self.error_label)

        buttons = _hbox(spacing=10)
        buttons.addStretch(1)
        cancel = QPushButton("取消")
        cancel.setObjectName("secondaryButton")
        cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)
        self.confirm_button = QPushButton("保存卡片")
        self.confirm_button.setObjectName("primaryButton")
        self.confirm_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.confirm_button.clicked.connect(self._on_confirm)
        buttons.addWidget(self.confirm_button)
        outer.addLayout(buttons)

    def _build_card_settings(self, card: dict) -> None:
        self.body.addWidget(_label(f"模型描述（选填，最多 {MAX_DESCRIPTION_CHARS} 字符）", "fieldLabel"))
        self.description_edit = QPlainTextEdit()
        self.description_edit.setAccessibleName("模型描述")
        self.description_edit.setPlaceholderText("可记录支持的语言、用途和其他限制。描述不会发送给模型。")
        self.description_edit.setPlainText(card.get("description", ""))
        self.description_edit.setFixedHeight(85)
        self.body.addWidget(self.description_edit)
        if self.kind == "asr":
            self.body.addWidget(_label("识别卡只把语音转为文字。请在修正卡上设置整理或翻译。", "tiny", wrap=True))
            return

        mode_row = _hbox(spacing=10)
        mode_row.addWidget(_label("整理模板", "fieldLabel"))
        self.mode_combo = QComboBox()
        self.mode_combo.setAccessibleName("整理模板")
        for key, title in CLEANUP_MODES.items():
            self.mode_combo.addItem(title, key)
        self.mode_combo.setCurrentIndex(max(0, self.mode_combo.findData(card.get("cleanup_mode", "raw"))))
        mode_row.addWidget(self.mode_combo, 1)
        self.target_label = _label("目标语言", "fieldLabel")
        mode_row.addWidget(self.target_label)
        self.target_combo = QComboBox()
        self.target_combo.setAccessibleName("翻译目标语言")
        self.target_combo.setEditable(True)
        self.target_combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.target_combo.addItems([DEFAULT_LANGUAGE, "英语", "日语", "韩语", "法语", "德语", "西班牙语",
                                    "葡萄牙语", "意大利语", "俄语", "阿拉伯语"])
        self.target_combo.setEditText(card.get("translation_target", DEFAULT_LANGUAGE))
        mode_row.addWidget(self.target_combo, 1)
        self.body.addLayout(mode_row)
        self.mode_hint = _label("", "muted", wrap=True)
        self.body.addWidget(self.mode_hint)
        self.prompt_edit = QPlainTextEdit()
        self.prompt_edit.setAccessibleName("自定义整理提示词")
        self.prompt_edit.setPlaceholderText("例如：删除重复的语气词，保留人名和数字。")
        self.prompt_edit.setPlainText(card.get("cleanup_prompt", ""))
        self.prompt_edit.setFixedHeight(112)
        self.body.addWidget(self.prompt_edit)
        self.restore_prompt = QPushButton("恢复默认提示词")
        self.restore_prompt.setObjectName("secondaryButton")
        self.restore_prompt.clicked.connect(lambda: self.mode_combo.setCurrentIndex(self.mode_combo.findData("concise")))
        self.body.addWidget(self.restore_prompt, 0, Qt.AlignmentFlag.AlignLeft)
        self.body.addWidget(_label("在设置中启用本地 AI 修正后生效。文字整理和翻译均在本机完成。", "tiny", wrap=True))
        self.mode_combo.currentIndexChanged.connect(self._mode_changed)
        self._mode_changed()

    def _mode_changed(self) -> None:
        mode = self.mode_combo.currentData()
        self.mode_hint.setText({
            "raw": "仅基础纠错，不额外整理。如只需识别原文，请在设置中关闭本地 AI 修正。",
            "concise": DEFAULT_CLEANUP_PROMPT,
            "translate": "按稳定短句分段翻译。选择目标语言，或直接输入其他语言，如 zh-CN。",
            "custom": f"按稳定短句分段按提示词整理。支持多语言、多行，最多 {MAX_CLEANUP_PROMPT_CHARS} 字符。",
        }[mode])
        self.target_label.setVisible(mode == "translate")
        self.target_combo.setVisible(mode == "translate")
        self.prompt_edit.setVisible(mode == "custom")
        self.restore_prompt.setVisible(mode == "custom")
        if self.isVisible():
            QTimer.singleShot(0, self._reveal_settings)

    def _reveal_settings(self) -> None:
        target = self.restore_prompt if self.prompt_edit.isVisible() else self.mode_hint
        self.scroll.ensureWidgetVisible(target, 0, 24)

    def _collect_settings(self) -> dict:
        description = self.description_edit.toPlainText()
        if len(description) > MAX_DESCRIPTION_CHARS or "\x00" in description:
            raise ValueError(f"描述最多 {MAX_DESCRIPTION_CHARS} 字符，不能含空字符。")
        settings = {"description": description.strip()}
        if self.kind == "llm":
            mode = self.mode_combo.currentData()
            target = self.target_combo.currentText().strip()
            if not valid_translation_target(target):
                if mode == "translate":
                    raise ValueError("请输入 1–40 字的语言名称，以字母开头，仅可含各语言字母、空格或短横线。")
                target = (self.original or {}).get("translation_target", DEFAULT_LANGUAGE)
            prompt = self.prompt_edit.toPlainText()
            if len(prompt) > MAX_CLEANUP_PROMPT_CHARS or "\x00" in prompt:
                if mode == "custom":
                    raise ValueError(f"提示词最多 {MAX_CLEANUP_PROMPT_CHARS} 字符，不能含空字符。")
                prompt = (self.original or {}).get("cleanup_prompt", "")
            if mode == "custom" and not prompt.strip():
                raise ValueError("请输入自定义提示词，或选择其他模板。")
            settings.update(cleanup_mode=mode, translation_target=target, cleanup_prompt=prompt)
        return settings

    def _show_error(self, message: str) -> None:
        self.error_label.setText(message)
        self.error_label.show()

    def _collect_card(self) -> dict:
        return {**self.original, **self._collect_settings()}

    def _on_confirm(self) -> None:
        try:
            card = self._collect_card()
        except ValueError as exc:
            self._show_error(str(exc))
            return
        self._result = card
        self.accept()

    def card_result(self) -> dict | None:
        return dict(self._result) if self._result is not None else None


class ModelCardsWindow(QWidget):
    """One standalone window: ASR cards in one, correction cards in the other."""

    def __init__(self, kind: str, app, parent=None):
        super().__init__(parent)
        self.kind = kind
        self.app = app
        self.setWindowFlags(Qt.WindowType.Window)
        self.setWindowModality(Qt.WindowModality.NonModal)
        self.setObjectName("root")
        self.setWindowTitle("语流 · " + ("语音识别模型" if kind == "asr" else "本地纠错模型"))
        self.setWindowIcon(make_icon())
        self.resize(760, 660 if kind == "asr" else 510)
        self.setMinimumSize(580, 400)

        outer = _vbox((28, 24, 28, 20), 12)
        self.setLayout(outer)
        top = _hbox(spacing=12)
        title_col = _vbox(spacing=2)
        title_col.addWidget(_label("语音识别模型" if kind == "asr" else "本地纠错模型", "pageTitle"))
        title_col.addWidget(_label(
            "默认双开：X-ASR 实时识别，SenseVoiceSmall 在听写结束时复核。双开占用更多内存，"
            "启用本地 AI 修正后，Qwen 才会对照两份结果。" if kind == "asr" else
            "在本机校对识别结果。点击“配置”选择整理模板或翻译目标。", "pageSub", wrap=True))
        top.addLayout(title_col, 1)
        if kind == "asr":
            self.dual_button = QPushButton("同时启用")
            self.dual_button.setObjectName("primaryButton")
            self.dual_button.clicked.connect(lambda: self._use_mode("dual"))
            top.addWidget(self.dual_button)
        outer.addLayout(top)

        self.status_label = _label("", "muted", wrap=True)
        outer.addWidget(self.status_label)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        host = QWidget()
        host.setObjectName("pageBody")
        self.cards_layout = _vbox((0, 0, 0, 0), 12)
        host.setLayout(self.cards_layout)
        scroll.setWidget(host)
        outer.addWidget(scroll, 1)

    def showEvent(self, event) -> None:  # noqa: N802 - Qt API
        self.refresh()
        super().showEvent(event)

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt API
        # Reuse the window next time; hidden windows do not affect hotkeys.
        self.hide()
        event.ignore()

    def _edit_card(self, card: dict) -> None:
        dialog = CardEditorDialog(self, self.kind, card=card)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            updated = dialog.card_result()
            if updated:
                self.app.update_model_card(self.kind, updated)
                self.refresh()

    def _use_mode(self, mode: str) -> None:
        self.app.use_model_card("asr", mode)
        self.refresh()

    def _clear_cards(self) -> None:
        while self.cards_layout.count():
            item = self.cards_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.deleteLater()

    def refresh(self) -> None:
        try:
            cards = self.app.model_window_cards(self.kind)
            active = self.app.active_model_card_id(self.kind)
        except Exception as exc:
            self.status_label.setText("读取卡片失败：" + str(exc)[:160])
            return
        self._clear_cards()
        if self.kind == "asr":
            self.dual_button.setEnabled(active != "dual")
            self.dual_button.setText("已同时启用" if active == "dual" else "同时启用")
        for card in cards:
            if _is_builtin(self.kind, card):
                self.cards_layout.addWidget(self._card_widget(card, active))
        self.cards_layout.addStretch(1)
        try:
            state, message = self.app.model_window_status(self.kind)
        except Exception:
            state, message = "", ""
        self.status_label.setText("当前状态：" + (message or state or "尚未检查"))

    def _card_widget(self, card: dict, active: str) -> QFrame:
        frame = QFrame()
        frame.setObjectName("card")
        box = _vbox((18, 15, 18, 14), 7)
        frame.setLayout(box)
        top = _hbox(spacing=10)
        top.addWidget(_label(card.get("name") or "未命名卡片", "cardTitle"), 1)
        badge = QLabel()
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        role = "内置模型"
        if self.kind == "asr":
            if active == "dual":
                role = "双开 · 实时识别" if card["id"] == "default" else "双开 · 收尾复核"
            elif active == card["id"]:
                role = "使用中"
        selected = active in (card["id"], "dual")
        set_inline_status(badge, role, "good" if selected else "neutral")
        top.addWidget(badge)
        box.addLayout(top)

        box.addWidget(_label(card["source"], "muted", wrap=True))
        if card.get("description"):
            box.addWidget(_label("模型描述：" + card["description"], "muted", wrap=True))
        if self.kind == "llm":
            mode = card.get("cleanup_mode", "raw")
            title = CLEANUP_MODES.get(mode, CLEANUP_MODES["raw"])
            if mode == "translate":
                title += " → " + card["translation_target"]
            box.addWidget(_label("整理模板：" + title, "fieldLabel", wrap=True))

        row = _hbox(spacing=8)
        edit = QPushButton("配置")
        edit.setObjectName("secondaryButton")
        edit.setCursor(Qt.CursorShape.PointingHandCursor)
        edit.clicked.connect(lambda _=False, c=card: self._edit_card(c))
        row.addWidget(edit)
        if self.kind == "asr":
            use = QPushButton("单独启用")
            use.setAccessibleName("单独启用 " + card["name"])
            use.setObjectName("secondaryButton")
            use.setEnabled(active != card["id"])
            use.clicked.connect(lambda _=False, mode=card["id"]: self._use_mode(mode))
            row.addWidget(use)
        row.addStretch(1)
        box.addLayout(row)
        return frame
