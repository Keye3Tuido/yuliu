"""Two standalone card-based model manager windows for ASR and local correction."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox, QDialog, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLabel,
    QLineEdit, QPushButton, QScrollArea, QSizePolicy, QStackedWidget, QVBoxLayout,
    QWidget,
)

from .model_cards import (
    default_download_url, default_service_model, default_service_url, new_card_id,
    normalize_card,
)
from .model_sources import validate_download_url
from .models import ASR_MODEL, LLM_MODEL
from .theme import set_inline_status
from .visuals import make_icon


def _label(text: str = "", role: str = "", *, wrap: bool = False) -> QLabel:
    label = QLabel(text)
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


def _origin_text(origin: str) -> str:
    return {"local": "本地模型", "download": "URL 下载模型", "service": "服务地址"}.get(origin, origin)


class CardEditorDialog(QDialog):
    """Edit one model/service card. New cards default to URL download mode."""

    def __init__(self, parent, kind: str, *, card: dict | None = None,
                 options: list[dict] | None = None):
        super().__init__(parent)
        self.kind = kind
        self.original = dict(card) if card else None
        self._result: dict | None = None
        self.setObjectName("root")
        self.setModal(True)
        self.setWindowTitle(("配置" if card else "添加") + _kind_name(kind) + "卡片")
        self.resize(640, 500)
        self._options = list(options or [])

        outer = _vbox((26, 22, 26, 22), 14)
        self.setLayout(outer)
        outer.addWidget(_label(("配置" if card else "添加") + "卡片", "pageTitle"))
        outer.addWidget(_label(
            "从 URL 下载新模型，选择已经下载的本地模型，或填写 OpenAI 兼容服务地址。"
            " 每个地址输入框都预填默认值；留空时也使用默认值。", "muted", wrap=True))

        form = QGridLayout()
        form.setHorizontalSpacing(14)
        form.setVerticalSpacing(9)
        form.setColumnStretch(1, 1)
        outer.addLayout(form)

        form.addWidget(_label("卡片名称", "fieldLabel"), 0, 0)
        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("留空自动命名")
        form.addWidget(self.name_edit, 0, 1)

        form.addWidget(_label("卡片类型", "fieldLabel"), 1, 0)
        self.origin_combo = QComboBox()
        self.origin_combo.addItem("从 URL 下载模型", "download")
        self.origin_combo.addItem("选择已下载的模型", "local")
        self.origin_combo.addItem("服务地址", "service")
        form.addWidget(self.origin_combo, 1, 1)

        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_download_page())
        self.stack.addWidget(self._build_local_page())
        self.stack.addWidget(self._build_service_page())
        outer.addWidget(self.stack)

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
        self.confirm_button = QPushButton("保存并下载" if not card else "保存卡片")
        self.confirm_button.setObjectName("primaryButton")
        self.confirm_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.confirm_button.clicked.connect(self._on_confirm)
        buttons.addWidget(self.confirm_button)
        outer.addLayout(buttons)
        outer.addStretch(1)

        self._fill(card)
        self.origin_combo.currentIndexChanged.connect(self._origin_changed)
        self._origin_changed()

    def _build_download_page(self) -> QWidget:
        page = QWidget()
        box = _vbox((0, 0, 0, 0), 8)
        page.setLayout(box)
        box.addWidget(_label("模型下载 URL", "fieldLabel"))
        row = _hbox(spacing=8)
        self.download_edit = QLineEdit()
        self.download_edit.setClearButtonEnabled(True)
        row.addWidget(self.download_edit, 1)
        reset = QPushButton("恢复默认")
        reset.setObjectName("secondaryButton")
        reset.setCursor(Qt.CursorShape.PointingHandCursor)
        reset.clicked.connect(lambda: self.download_edit.setText(default_download_url(self.kind)))
        row.addWidget(reset)
        box.addLayout(row)
        hint = (
            "可以是 .zip/.tar.bz2/.tar.gz 模型包直链，或包含 tokens.txt、encoder*.onnx、decoder*.onnx、joiner*.onnx 的模型目录基址（末尾带 /）。"
            if self.kind == "asr" else
            "可以是 .gguf 模型直链。默认地址会使用固定 SHA-256；自定义地址下载完成后可选中本地模型。"
        )
        box.addWidget(_label(hint + " 留空使用默认地址。", "tiny", wrap=True))
        box.addWidget(_label(
            "保存后会立即设为当前卡片并开始下载；默认地址的模型已安装时直接载入，不会重复下载。", "tiny", wrap=True))
        box.addStretch(1)
        return page

    def _build_local_page(self) -> QWidget:
        page = QWidget()
        box = _vbox((0, 0, 0, 0), 8)
        page.setLayout(box)
        box.addWidget(_label("选择已经下载的模型", "fieldLabel"))
        self.local_combo = QComboBox()
        if self._options:
            for option in self._options:
                self.local_combo.addItem(option.get("label", option.get("value", "")), option.get("value", ""))
        else:
            self.local_combo.addItem("默认本地模型", "")
        box.addWidget(self.local_combo)
        row = _hbox(spacing=8)
        self.path_edit = QLineEdit()
        self.path_edit.setPlaceholderText("留空使用默认本地模型")
        row.addWidget(self.path_edit, 1)
        browse = QPushButton("浏览…")
        browse.setObjectName("secondaryButton")
        browse.setCursor(Qt.CursorShape.PointingHandCursor)
        browse.clicked.connect(self._browse_local)
        row.addWidget(browse)
        box.addLayout(row)
        box.addWidget(_label(
            "目录/文件也可以直接粘贴到框里；留空使用默认模型。"
            + ("识别模型目录需含 tokens.txt、encoder*.onnx、decoder*.onnx、joiner*.onnx。"
               if self.kind == "asr" else "修正模型需是 GGUF 文件。"), "tiny", wrap=True))
        self.local_combo.currentIndexChanged.connect(self._local_combo_changed)
        box.addStretch(1)
        return page

    def _build_service_page(self) -> QWidget:
        page = QWidget()
        box = _vbox((0, 0, 0, 0), 8)
        page.setLayout(box)
        box.addWidget(_label("服务地址", "fieldLabel"))
        row = _hbox(spacing=8)
        self.service_url_edit = QLineEdit()
        self.service_url_edit.setClearButtonEnabled(True)
        row.addWidget(self.service_url_edit, 1)
        reset = QPushButton("恢复默认")
        reset.setObjectName("secondaryButton")
        reset.setCursor(Qt.CursorShape.PointingHandCursor)
        reset.clicked.connect(lambda: self.service_url_edit.setText(default_service_url(self.kind)))
        row.addWidget(reset)
        box.addLayout(row)
        box.addWidget(_label("服务模型名", "fieldLabel"))
        self.service_model_edit = QLineEdit()
        box.addWidget(self.service_model_edit)
        endpoint = "/v1/audio/transcriptions" if self.kind == "asr" else "/v1/chat/completions"
        env_name = "YULIU_ASR_API_KEY" if self.kind == "asr" else "YULIU_LLM_API_KEY"
        box.addWidget(_label(
            f"需要 OpenAI 兼容的 {endpoint}。API key 从环境变量 {env_name} 读取，不保存在卡片里。"
            f" 留空时使用默认服务地址 {default_service_url(self.kind)} 与默认模型名 {default_service_model(self.kind)}；"
            "服务必须真实可连接才可使用。", "tiny", wrap=True))
        box.addStretch(1)
        return page

    def _fill(self, card: dict | None) -> None:
        if card is None:
            self.name_edit.setText("")
            self.origin_combo.setCurrentIndex(0)
            self.download_edit.setText(default_download_url(self.kind))
            self.path_edit.setText("")
            self.service_url_edit.setText(default_service_url(self.kind))
            self.service_model_edit.setText(default_service_model(self.kind))
            return
        self.name_edit.setText(str(card.get("name", "")))
        origin = str(card.get("origin", "local"))
        index = self.origin_combo.findData(origin)
        self.origin_combo.setCurrentIndex(index if index >= 0 else 0)
        # Every typed address has its own default; do not leak a service URL into
        # the download field (or vice versa) when switching the card type later.
        self.download_edit.setText(str(card.get("url", "")) if origin == "download" else "")
        if not self.download_edit.text():
            self.download_edit.setText(default_download_url(self.kind))
        path = str(card.get("path", ""))
        self.path_edit.setText(path)
        lindex = self.local_combo.findData(path)
        if lindex < 0 and path:
            self.local_combo.addItem(path, path)
            lindex = self.local_combo.count() - 1
        if lindex >= 0:
            self.local_combo.blockSignals(True)
            self.local_combo.setCurrentIndex(lindex)
            self.local_combo.blockSignals(False)
        if origin == "service":
            self.service_url_edit.setText(str(card.get("url", "")) or default_service_url(self.kind))
            self.service_model_edit.setText(str(card.get("service_model", "")) or default_service_model(self.kind))
        else:
            self.service_url_edit.setText(default_service_url(self.kind))
            self.service_model_edit.setText(default_service_model(self.kind))

    def _origin_changed(self, *_args) -> None:
        origin = self.origin_combo.currentData()
        self.stack.setCurrentIndex({"download": 0, "local": 1, "service": 2}.get(origin, 0))
        self.confirm_button.setText("保存并下载" if origin == "download" and self.original is None else "保存卡片")

    def _local_combo_changed(self, *_args) -> None:
        self.path_edit.setText(str(self.local_combo.currentData() or ""))

    def _browse_local(self) -> None:
        start = self.path_edit.text().strip() or str(Path.home())
        if self.kind == "asr":
            path = QFileDialog.getExistingDirectory(self, "选择识别模型目录", start)
        else:
            path, _filter = QFileDialog.getOpenFileName(
                self, "选择本地纠错模型", start, "GGUF 模型 (*.gguf);;所有文件 (*)")
        if path:
            self.path_edit.setText(path)
            index = self.local_combo.findData(path)
            if index < 0:
                self.local_combo.addItem(path, path)
                index = self.local_combo.count() - 1
            self.local_combo.blockSignals(True)
            self.local_combo.setCurrentIndex(index)
            self.local_combo.blockSignals(False)

    def _show_error(self, message: str) -> None:
        self.error_label.setText(message)
        self.error_label.show()

    def _collect_card(self) -> dict:
        origin = self.origin_combo.currentData() or "download"
        name = self.name_edit.text().strip()
        if not name:
            name = (self.original or {}).get("name") or ("自定义" + _kind_name(self.kind) + ("模型" if origin != "service" else "服务"))
        if origin == "download":
            url = self.download_edit.text().strip() or default_download_url(self.kind)
            try:
                validate_download_url(url)
            except ValueError as exc:
                raise ValueError("下载地址：" + str(exc)) from exc
            raw = {"id": (self.original or {}).get("id") or new_card_id(), "name": name,
                   "origin": "download", "url": url, "path": ""}
            if self.original and self.original.get("origin") == "download" and self.original.get("url") == url:
                raw["path"] = self.original.get("path", "")
        elif origin == "local":
            path = self.path_edit.text().strip()
            if path:
                p = Path(path).expanduser()
                if self.kind == "asr" and not p.is_dir():
                    raise ValueError(f"识别模型目录不存在：{path}")
                if self.kind == "llm" and not p.is_file():
                    raise ValueError(f"修正模型文件不存在：{path}")
            raw = {"id": (self.original or {}).get("id") or new_card_id(), "name": name,
                   "origin": "local", "path": path, "url": "", "service_model": ""}
        else:
            url = self.service_url_edit.text().strip().rstrip("/") or default_service_url(self.kind)
            if not (url.startswith("http://") or url.startswith("https://")) or any(ch.isspace() for ch in url):
                raise ValueError("服务地址需要以 http:// 或 https:// 开头，且不能包含空格")
            model = self.service_model_edit.text().strip() or default_service_model(self.kind)
            raw = {"id": (self.original or {}).get("id") or new_card_id(), "name": name,
                   "origin": "service", "url": url, "service_model": model}
        card = normalize_card(self.kind, raw)
        if card is None:
            raise ValueError("无法读取卡片内容")
        return card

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
        self.resize(840, 720)
        self.setMinimumSize(680, 520)

        outer = _vbox((28, 24, 28, 20), 12)
        self.setLayout(outer)
        top = _hbox(spacing=12)
        title_col = _vbox(spacing=2)
        title_col.addWidget(_label("语音识别模型" if kind == "asr" else "本地纠错模型", "pageTitle"))
        title_col.addWidget(_label(
            "识别模型决定听到什么：本地流式模型或 OpenAI 兼容识别服务。"
            if kind == "asr" else
            "本地纠错模型决定哪些字要改：本地 GGUF 模型或 OpenAI 兼容修正服务。", "pageSub", wrap=True))
        top.addLayout(title_col, 1)
        outer.addLayout(top)

        actions = _hbox(spacing=10)
        add = QPushButton("＋ 添加卡片")
        add.setObjectName("primaryButton")
        add.setCursor(Qt.CursorShape.PointingHandCursor)
        add.clicked.connect(self._add_card)
        actions.addWidget(add)
        reset = QPushButton("使用默认本地模型")
        reset.setObjectName("secondaryButton")
        reset.setCursor(Qt.CursorShape.PointingHandCursor)
        reset.clicked.connect(self._use_default)
        actions.addWidget(reset)
        actions.addStretch(1)
        outer.addLayout(actions)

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

        self.feedback = _label(
            "提示：卡片设置只改模型，不修改快捷键。所有 URL 都有默认值；自定义 URL 仅校验 HTTP 成功与 Content-Length。",
            "tiny", wrap=True)
        outer.addWidget(self.feedback)

    def showEvent(self, event) -> None:  # noqa: N802 - Qt API
        self.refresh()
        super().showEvent(event)

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt API
        # Reuse the window next time; hidden windows do not affect hotkeys.
        self.hide()
        event.ignore()

    def _add_card(self) -> None:
        dialog = CardEditorDialog(self, self.kind, options=self.app.downloaded_model_options(self.kind))
        if dialog.exec() == QDialog.DialogCode.Accepted:
            card = dialog.card_result()
            if card:
                self.app.add_model_card(self.kind, card)
                self.refresh()

    def _edit_card(self, card: dict) -> None:
        dialog = CardEditorDialog(self, self.kind, card=card,
                                  options=self.app.downloaded_model_options(self.kind))
        if dialog.exec() == QDialog.DialogCode.Accepted:
            updated = dialog.card_result()
            if updated:
                self.app.update_model_card(self.kind, updated)
                self.refresh()

    def _use(self, card: dict) -> None:
        self.app.use_model_card(self.kind, card["id"])
        self.refresh()

    def _delete(self, card: dict) -> None:
        self.app.delete_model_card(self.kind, card["id"])
        self.refresh()

    def _use_default(self) -> None:
        self.app.use_model_card(self.kind, "default")
        self.refresh()

    def _clear_cards(self) -> None:
        while self.cards_layout.count():
            item = self.cards_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

    def refresh(self) -> None:
        try:
            cards = self.app.model_window_cards(self.kind)
            active = self.app.active_model_card_id(self.kind)
        except Exception as exc:
            self.status_label.setText("读取卡片失败：" + str(exc)[:160])
            return
        self._clear_cards()
        for card in cards:
            self.cards_layout.addWidget(self._card_widget(card, card.get("id") == active))
        self.cards_layout.addStretch(1)
        try:
            state, message = self.app.model_window_status(self.kind)
        except Exception:
            state, message = "", ""
        self.status_label.setText("当前状态：" + (message or state or "尚未检查"))

    def _card_widget(self, card: dict, active: bool) -> QFrame:
        frame = QFrame()
        frame.setObjectName("card")
        box = _vbox((18, 15, 18, 14), 7)
        frame.setLayout(box)
        top = _hbox(spacing=10)
        top.addWidget(_label(card.get("name") or "未命名卡片", "cardTitle"), 1)
        badge = QLabel()
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        if active:
            set_inline_status(badge, "使用中", "good")
        else:
            set_inline_status(badge, _origin_text(card.get("origin", "local")), "neutral")
        top.addWidget(badge)
        box.addLayout(top)

        origin = card.get("origin", "local")
        if origin == "service":
            box.addWidget(_label("服务地址：" + card.get("url", ""), "muted", wrap=True))
            box.addWidget(_label("服务模型名：" + card.get("service_model", ""), "muted", wrap=True))
        elif origin == "download":
            box.addWidget(_label("下载 URL：" + card.get("url", ""), "muted", wrap=True))
            downloaded = card.get("path", "") or self.app.model_download_target(self.kind, card.get("url", ""))
            if downloaded:
                box.addWidget(_label("已下载：" + downloaded, "tiny", wrap=True))
            else:
                box.addWidget(_label("尚未下载；设为当前后会按此 URL 下载。", "tiny", wrap=True))
        else:
            path = card.get("path", "")
            box.addWidget(_label("模型地址：" + (path or "留空 · 使用默认本地模型"), "muted", wrap=True))

        row = _hbox(spacing=8)
        if not active:
            use = QPushButton("设为当前")
            use.setObjectName("primaryButton")
            use.setCursor(Qt.CursorShape.PointingHandCursor)
            use.clicked.connect(lambda _=False, c=card: self._use(c))
            row.addWidget(use)
        if not card.get("built_in"):
            edit = QPushButton("配置")
            edit.setObjectName("secondaryButton")
            edit.setCursor(Qt.CursorShape.PointingHandCursor)
            edit.clicked.connect(lambda _=False, c=card: self._edit_card(c))
            row.addWidget(edit)
            delete = QPushButton("删除")
            delete.setObjectName("ghostButton")
            delete.setCursor(Qt.CursorShape.PointingHandCursor)
            delete.clicked.connect(lambda _=False, c=card: self._delete(c))
            row.addWidget(delete)
        row.addStretch(1)
        box.addLayout(row)
        return frame
