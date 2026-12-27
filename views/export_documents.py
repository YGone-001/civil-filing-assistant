"""Keyboard-accessible document cards for the export workbench."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QGroupBox, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from views.theme import (
    DOC_CARD, DOC_CARD_DESC, DOC_CARD_ICON, DOC_CARD_TITLE,
    HINT_LABEL, INFO_LABEL, SPACING_SM,
)


class _ClickableDocCard(QWidget):
    """Document summary card that can be activated with mouse or keyboard."""

    clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._interactive = False
        self._pressed_inside = False

    def set_interactive(self, enabled, tooltip="", accessible_name=""):
        """Toggle pointer cursor, focusability and activation for preview-linked cards."""
        self._interactive = bool(enabled)
        self.setCursor(
            Qt.CursorShape.PointingHandCursor
            if self._interactive
            else Qt.CursorShape.ArrowCursor
        )
        self.setToolTip(tooltip if self._interactive else "")
        self.setAccessibleName(accessible_name if self._interactive else "")
        self.setAccessibleDescription(tooltip if self._interactive else "")
        self.setFocusPolicy(
            Qt.FocusPolicy.StrongFocus
            if self._interactive
            else Qt.FocusPolicy.NoFocus
        )
        if not self._interactive:
            self._pressed_inside = False

    def mousePressEvent(self, event):
        self._pressed_inside = (
            self._interactive
            and event.button() == Qt.MouseButton.LeftButton
            and self.rect().contains(event.position().toPoint())
        )
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        activate = (
            self._pressed_inside
            and self._interactive
            and event.button() == Qt.MouseButton.LeftButton
            and self.rect().contains(event.position().toPoint())
        )
        self._pressed_inside = False
        if activate:
            self.clicked.emit()
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event):
        if self._interactive and event.key() in (
            Qt.Key.Key_Return,
            Qt.Key.Key_Enter,
            Qt.Key.Key_Space,
        ):
            self.clicked.emit()
            event.accept()
            return
        super().keyPressEvent(event)


class DocumentCards(QGroupBox):
    requested = Signal(str)

    def __init__(self):
        super().__init__("将生成的文书")
        doc_outer = QVBoxLayout()
        doc_outer.setSpacing(SPACING_SM + 2)
        self._doc_cards = []
        for icon, title, desc in (
            ("诉", "民事起诉状", "当事人、请求与理由"),
            ("证", "证据清单", "证据与证明目的"),
            ("送", "送达地址确认书", "法院送达地址确认"),
        ):
            card = self._build_doc_card(icon, title, desc)
            icon_label = card.findChild(QLabel, DOC_CARD_ICON)
            title_label = card.findChild(QLabel, DOC_CARD_TITLE)
            desc_label = card.findChild(QLabel, DOC_CARD_DESC)
            doc_outer.addWidget(card)
            self._doc_cards.append((card, icon_label, title_label, desc_label))

        # Optional 4th card (shown only when property preservation is enabled).
        self._preservation_card = self._build_doc_card(
            "保", "财产保全申请书", "诉讼中保全申请（可选）"
        )
        self._preservation_card.setVisible(False)
        self._preservation_card.set_interactive(
            True, "点击或按 Enter 在右侧切换预览", "预览财产保全申请书"
        )
        self._preservation_card.clicked.connect(lambda: self.requested.emit("preservation"))
        doc_outer.addWidget(self._preservation_card)

        for key, (card, _, title_label, _) in zip(("main", "evidence", "address"), self._doc_cards):
            card.set_interactive(
                True, "点击或按 Enter 在右侧切换预览", "预览" + title_label.text()
            )
            card.clicked.connect(lambda tab=key: self.requested.emit(tab))

        self.evidence_hint = QLabel()
        self.evidence_hint.setObjectName(INFO_LABEL)
        self.evidence_hint.setWordWrap(True)
        self.evidence_hint.setVisible(False)
        doc_outer.addWidget(self.evidence_hint)

        doc_note = QLabel("选择文书可预览。以上均为辅助生成的可编辑初稿，请人工核对。")
        doc_note.setObjectName(HINT_LABEL)
        doc_note.setWordWrap(True)
        doc_outer.addWidget(doc_note)
        self.setLayout(doc_outer)
        self.by_tab = dict(zip(
            ("main", "evidence", "address"), (entry[0] for entry in self._doc_cards), strict=True,
        ))
        self.by_tab["preservation"] = self._preservation_card

    @staticmethod
    def _build_doc_card(icon, title, desc):
        card = _ClickableDocCard()
        card.setObjectName(DOC_CARD)
        card_layout = QHBoxLayout(card)
        card_layout.setContentsMargins(8, 6, 8, 6)
        card_layout.setSpacing(8)

        icon_label = QLabel(icon)
        icon_label.setObjectName(DOC_CARD_ICON)
        icon_label.setFixedSize(28, 28)
        icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        card_layout.addWidget(icon_label)

        text_layout = QVBoxLayout()
        text_layout.setSpacing(1)
        title_label = QLabel(title)
        title_label.setObjectName(DOC_CARD_TITLE)
        text_layout.addWidget(title_label)
        desc_label = QLabel(desc)
        desc_label.setObjectName(DOC_CARD_DESC)
        desc_label.setWordWrap(True)
        text_layout.addWidget(desc_label)
        card_layout.addLayout(text_layout, 1)
        return card

    def configure(self, arbitration, preservation):
        card, icon, title, desc = self._doc_cards[0]
        icon.setText("仲" if arbitration else "诉")
        title.setText("劳动仲裁申请书" if arbitration else "民事起诉状")
        desc.setText("申请人、仲裁请求与理由" if arbitration else "当事人、请求与理由")
        card.setAccessibleName("预览" + title.text())
        self.by_tab["address"].setVisible(not arbitration)
        self._preservation_card.setVisible(preservation)
