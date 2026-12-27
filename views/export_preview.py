"""Inline and enlarged previews share the same document routing and eligibility."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QApplication, QDialog, QHBoxLayout, QLabel, QPushButton,
    QTextBrowser, QVBoxLayout, QWidget,
)

from views import dialogs
from views.theme import (
    HINT_LABEL, INFO_LABEL, PREVIEW_BROWSER, PREVIEW_PANE,
    PREVIEW_TAB_BTN, SECONDARY_BUTTON, SPACING_SM,
)
from views.widgets import _repolish


class _PreviewDialog(QDialog):
    """A scrollable, read-only document-style preview of the complaint.

    The dialog renders an approximate page view, but it still states that the
    preview does not represent the final Word layout (fonts, tables, headers,
    page breaks). When ``html`` is omitted the plain ``text`` is shown, which
    keeps the dialog usable in tests and as a fallback.
    """

    def __init__(self, title, text, parent=None, html=None):
        super().__init__(parent)
        self.setWindowTitle(title)

        layout = QVBoxLayout(self)

        disclaimer = QLabel(
            "以下为文书式预览，字体和分页仅为近似效果，不代表最终 Word 排版"
            "（表格、页眉页脚、分页等以导出文件为准）。"
        )
        disclaimer.setObjectName(INFO_LABEL)
        disclaimer.setWordWrap(True)
        layout.addWidget(disclaimer)

        self.viewer = QTextBrowser()
        self.viewer.setReadOnly(True)
        self.viewer.setOpenExternalLinks(False)
        self.viewer.setAccessibleName("文书预览内容")
        self.viewer.setAccessibleDescription("按当前填写内容生成的文书近似预览")
        if html:
            self.viewer.setHtml(html)
        else:
            self.viewer.setPlainText(text)
        layout.addWidget(self.viewer)

        close_btn = QPushButton("关闭")
        close_btn.setObjectName(SECONDARY_BUTTON)
        close_btn.clicked.connect(self.accept)
        layout.addWidget(close_btn, alignment=Qt.AlignmentFlag.AlignRight)

        # Cap the dialog to the available screen area so long previews stay
        # fully visible (including the close button) on small or high-DPI
        # displays instead of opening taller than the screen.
        screen = self.screen() or QApplication.primaryScreen()
        available = screen.availableGeometry() if screen is not None else None
        if available is not None and available.isValid():
            self.resize(
                min(760, int(available.width() * 0.8)),
                min(680, int(available.height() * 0.8)),
            )
        else:
            self.resize(720, 560)


class ExportPreviewPane(QWidget):
    tabRequested = Signal(str)
    enlargeRequested = Signal()

    def __init__(self, documents):
        super().__init__()
        self.documents = documents
        self.active_tab = "main"
        self.last_text = self.last_html = ""
        self._arbitration = False
        self.setObjectName(PREVIEW_PANE)
        self.setMinimumWidth(380)
        preview_layout = QVBoxLayout(self)
        preview_layout.setContentsMargins(12, 10, 12, 12)
        preview_layout.setSpacing(SPACING_SM + 2)

        toolbar = QHBoxLayout()
        toolbar.setSpacing(6)

        self._preview_tabs = {}
        for key, caption, title in (
            ("main", "起诉状", "民事起诉状"),
            ("evidence", "证据清单", "证据清单"),
            ("address", "送达地址", "送达地址确认书"),
            ("preservation", "财产保全", "财产保全申请书"),
        ):
            tab = QPushButton(caption)
            tab.setObjectName(PREVIEW_TAB_BTN)
            tab.setCheckable(True)
            tab.setAutoExclusive(True)
            tab.setAccessibleName(title)
            tab.setProperty("tabActive", "true" if key == "main" else "false")
            tab.setCursor(Qt.CursorShape.PointingHandCursor)
            tab.clicked.connect(lambda _checked=False, name=key: self.tabRequested.emit(name))
            toolbar.addWidget(tab)
            self._preview_tabs[key] = tab
        self.preview_main_tab = self._preview_tabs["main"]
        self.preview_pres_tab = self._preview_tabs["preservation"]
        self.preview_pres_tab.hide()
        self.preview_main_tab.setChecked(True)
        toolbar.addStretch(1)
        preview_layout.addLayout(toolbar)

        detail_row = QHBoxLayout()
        self.intro_label = QLabel()
        self.intro_label.setObjectName(HINT_LABEL)
        self.intro_label.setWordWrap(True)
        detail_row.addWidget(self.intro_label, 1)

        self.preview_btn = QPushButton("预览起诉状")
        self.preview_btn.setObjectName(SECONDARY_BUTTON)
        self.preview_btn.setAccessibleName("预览起诉状")
        self.preview_btn.setToolTip("在独立窗口中放大查看完整文书预览")
        self.preview_btn.clicked.connect(self.enlargeRequested)
        detail_row.addWidget(self.preview_btn)
        preview_layout.addLayout(detail_row)

        self.inline_preview = QTextBrowser()
        self.inline_preview.setObjectName(PREVIEW_BROWSER)
        self.inline_preview.setReadOnly(True)
        self.inline_preview.setOpenExternalLinks(False)
        self.inline_preview.setAccessibleName("实时文书预览")
        self.inline_preview.setAccessibleDescription("按当前填写内容生成的文书近似预览")
        preview_layout.addWidget(self.inline_preview, 1)

    def clear(self):
        self.inline_preview.clear()
        self.last_text = self.last_html = ""

    def configure(self, arbitration, preservation_enabled):
        self._arbitration = arbitration
        show_preservation = preservation_enabled and not arbitration
        self.documents.configure(arbitration, show_preservation)
        self.preview_main_tab.setText("仲裁申请书" if arbitration else "起诉状")
        self.preview_main_tab.setAccessibleName("劳动仲裁申请书" if arbitration else "民事起诉状")
        self._preview_tabs["address"].setVisible(not arbitration)
        self.preview_pres_tab.setVisible(show_preservation)
        if self._preview_tabs[self.active_tab].isHidden():
            self.active_tab = "main"
        self._sync_preview_tab_styles()

    def select(self, tab):
        if tab not in self._preview_tabs or (self._arbitration and tab in ("address", "preservation")):
            return False
        self.active_tab = tab
        self._sync_preview_tab_styles()
        return True

    def _sync_preview_tab_styles(self):
        active = self.active_tab
        for key, btn in self._preview_tabs.items():
            card = self.documents.by_tab[key]
            prop = "true" if key == active else "false"
            for widget in (btn, card):
                if widget.property("tabActive") != prop:
                    widget.setProperty("tabActive", prop)
                    _repolish(widget)
            if key == active:
                btn.setChecked(True)

        arbitration = self._arbitration
        title = self._preview_tabs[active].accessibleName()
        if active == "main":
            self.preview_btn.setText("预览仲裁申请书" if arbitration else "预览起诉状")
            self.preview_btn.setAccessibleName("预览劳动仲裁申请书" if arbitration else "预览起诉状")
        else:
            self.preview_btn.setText("预览" + title)
            self.preview_btn.setAccessibleName("预览" + title)
        self.intro_label.setText({
            "main": "核对当事人、仲裁请求与理由" if arbitration else "核对当事人、诉讼请求与理由",
            "evidence": "仅列入本人已确认的非空证据，顺序与证据页一致；证明目的需本人核对",
            "address": "逐一核对地址、联系方式和地址来源",
            "preservation": "核对被申请人、保全金额和财产线索",
        }[active])

    def _preview_renderers(self, tab):
        """Use the same document route for inline and enlarged previews."""
        from utils import document_preview as preview

        if tab == "evidence":
            return "证据清单", preview.build_evidence_text, preview.build_evidence_html
        if tab == "address":
            return "送达地址确认书", preview.build_address_text, preview.build_address_html
        if tab == "preservation":
            return "财产保全申请书", preview.build_preservation_text, preview.build_preservation_html
        if self._arbitration:
            return "劳动仲裁申请书", preview.build_arbitration_text, preview.build_arbitration_html
        return "民事起诉状", preview.build_complaint_text, preview.build_complaint_html

    def _preview_issue(self, tab, model, eligibility):
        if self._arbitration and tab in ("address", "preservation"):
            return "当前阶段仅生成劳动仲裁申请书和证据清单。"
        if tab == "preservation":
            if not model.preservation.enabled:
                return "请先勾选并配置财产保全申请书。"
            if eligibility is None:
                return "暂时无法核对保全信息，请返回检查填写内容后重试。"
            if not eligibility.eligible:
                return eligibility.reason
        return ""

    def render(self, model, eligibility, *, enlarge_tab=None):
        """Render from one snapshot and discard any previous enlarged document."""
        self.last_text = self.last_html = ""
        tab = enlarge_tab or self.active_tab
        if model is None:
            self.inline_preview.setPlainText("暂无法读取案情，请返回核对案情和当事人信息后重试。")
            if enlarge_tab:
                dialogs.warning(self, "预览不可用", "暂时无法生成预览，请核对当前案由和填写内容。")
            return

        try:
            title, render_text, render_html = self._preview_renderers(tab)
            issue = self._preview_issue(tab, model, eligibility)
            if not issue:
                html = render_html(model)
                if enlarge_tab:
                    text = render_text(model)
        except Exception:
            issue = "暂时无法生成预览，请核对当前案由和填写内容。"
            title = "文书"

        if issue:
            if tab == self.active_tab:
                self.inline_preview.setPlainText(f"{title}预览暂不可用\n\n{issue}")
            if enlarge_tab:
                dialogs.warning(self, "预览不可用", issue)
            return

        if tab == self.active_tab:
            scroll = self.inline_preview.verticalScrollBar()
            offset = scroll.value() if enlarge_tab else 0
            self.inline_preview.setHtml(html)
            scroll.setValue(offset)
        if enlarge_tab:
            self.last_text, self.last_html = text, html
            dialog = _PreviewDialog(f"{title}预览", text, self, html=html)
            try:
                dialog.exec()
            finally:
                dialog.deleteLater()
