# File: views/pages/case_selection.py
# Purpose: Case-type selection page (grouped card selector + labour notice).
# Encoding: UTF-8
"""Case-category card selector backing the ``case_type`` wizard field, organized
into three semantic groups with deliverable badges and the persistent labour
arbitration notice."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from views.pages.base import _TitledPage
from views.theme import (
    CASE_CARD,
    CASE_CARD_BADGE,
    CASE_CARD_DESC,
    CASE_CARD_META,
    CASE_CARD_TITLE,
    CASE_GROUP_HEADER,
    PAGE_LEAD,
    REMINDER_LABEL,
    SPACING_MD,
    SPACING_SM,
)
from views.widgets import content_column


class _CaseCard(QPushButton):
    """Fit the wrapped child labels instead of the button's empty text hint."""

    def __init__(self):
        super().__init__()
        policy = self.sizePolicy()
        policy.setVerticalPolicy(QSizePolicy.Policy.Preferred)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)

    def heightForWidth(self, width):
        layout = self.layout()
        if layout is None:
            return super().heightForWidth(width)
        return max(self.sizeHint().height(), layout.heightForWidth(width))


class CaseSelectionPage(_TitledPage):
    # One-line suitability notes shown under each choice.
    CASE_DESCRIPTIONS = {
        "loan": "适用于个人之间或自然人向他人出借资金的借款纠纷。",
        "contract": "适用于动产买卖双方就货款、交付、验收与质量等发生的合同纠纷。",
        "property": "适用于业主与物业公司之间的物业费、服务合同纠纷。",
        "labor": "追索工资、加班费、补偿金或赔偿金（注意仲裁前置）。",
        "divorce": "适用于离婚、子女抚养与财产分割等婚姻家庭纠纷。",
        "rental": "适用于出租人追租腾退，或承租人退押金、退预付租金及解约交房。",
        "child_support": "适用于离婚后1–5名未成年或高中在校成年子女追索、调增抚养费。",
        "labor_service": "适用于个人提供劳务追索欠付劳务报酬（不含用人单位劳动关系）。",
    }

    # Single-character badges rendered in each selection card.
    CASE_MONOGRAMS = {
        "loan": "借",
        "contract": "买",
        "property": "物",
        "labor": "劳",
        "divorce": "离",
        "rental": "租",
        "child_support": "抚",
        "labor_service": "务",
    }

    # Concise deliverable / scope tag rendered in the card header row.
    CASE_META_TAGS = {
        "loan": "3份民事文书",
        "contract": "出卖人 / 买受人",
        "rental": "出租人 / 承租人",
        "property": "3份民事文书",
        "labor": "仲裁2份 · 起诉3份",
        "labor_service": "个人劳务 · 3份文书",
        "divorce": "3份民事文书",
        "child_support": "1–5名子女 · 3份文书",
    }

    _CASE_GROUPS = (
        (
            "债权与合同纠纷",
            (
                ("loan", "民间借贷纠纷"),
                ("contract", "买卖合同纠纷"),
                ("rental", "租赁合同纠纷"),
                ("property", "物业服务合同纠纷"),
            ),
        ),
        (
            "劳动与劳务纠纷",
            (
                ("labor", "劳动报酬/工资追索"),
                ("labor_service", "劳务合同纠纷"),
            ),
        ),
        (
            "婚姻与家庭纠纷",
            (
                ("divorce", "离婚纠纷"),
                ("child_support", "抚养费纠纷"),
            ),
        ),
    )

    def __init__(self):
        super().__init__()
        self.set_page_title("选择案件类型")

        layout = QVBoxLayout()
        layout.setSpacing(10)

        lead = QLabel("请选择本次立案的案由，系统将据此匹配文书模板、门禁校核与证据建议。")
        lead.setObjectName(PAGE_LEAD)
        lead.setWordWrap(True)
        layout.addWidget(lead)

        # Hidden backing store for the wizard field: keeps original combo order
        # intact for index-based tests and registerField binding.
        self.case_combo = QComboBox(self)
        self.case_combo.setAccessibleName("案由选择")
        self.case_combo.setAccessibleDescription("选择案件类型")
        self.case_combo.addItem("民间借贷纠纷", "loan")
        self.case_combo.addItem("买卖合同纠纷", "contract")
        self.case_combo.addItem("物业服务合同纠纷", "property")
        self.case_combo.addItem("劳动报酬/工资追索", "labor")
        self.case_combo.addItem("离婚纠纷", "divorce")
        self.case_combo.addItem("租赁合同纠纷", "rental")
        self.case_combo.addItem("抚养费纠纷", "child_support")
        self.case_combo.addItem("劳务合同纠纷", "labor_service")
        self.case_combo.setVisible(False)

        # --- Grouped card-style selector inside a frameless scroll area ---
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)

        scroll_body = QWidget()
        groups_layout = QVBoxLayout(scroll_body)
        groups_layout.setContentsMargins(0, 2, 0, 4)
        groups_layout.setSpacing(SPACING_MD)

        self._case_cards = []
        for group_title, cases in self._CASE_GROUPS:
            group_label = QLabel(group_title)
            group_label.setObjectName(CASE_GROUP_HEADER)
            groups_layout.addWidget(group_label)

            cards_grid = QGridLayout()
            cards_grid.setHorizontalSpacing(SPACING_MD)
            cards_grid.setVerticalSpacing(SPACING_MD)
            cards_grid.setColumnStretch(0, 1)
            cards_grid.setColumnStretch(1, 1)

            for index, (key, label) in enumerate(cases):
                card = self._build_case_card(key, label)
                cards_grid.addWidget(card, index // 2, index % 2)
                self._case_cards.append((key, card))

            groups_layout.addLayout(cards_grid)

        groups_layout.addStretch(1)
        scroll.setWidget(scroll_body)
        layout.addWidget(scroll, 1)

        # Persistent labour-arbitration notice, shown only while "labor" is selected.
        self.labor_notice = QLabel("")
        self.labor_notice.setObjectName(REMINDER_LABEL)
        self.labor_notice.setWordWrap(True)
        self.labor_notice.setVisible(False)
        layout.addWidget(self.labor_notice)

        self.setLayout(content_column(layout))

        from utils.labor_security import LaborProcedureGuard
        self.labor_guard = LaborProcedureGuard()
        self.case_combo.currentTextChanged.connect(self._on_case_type_changed)
        self.case_combo.currentIndexChanged.connect(self._sync_card_selection)
        self._refresh_case_context()
        self._sync_card_selection(self.case_combo.currentIndex())

        self.registerField("case_type", self.case_combo, "currentData")

    def _build_case_card(self, key, label):
        card = _CaseCard()
        card.setObjectName(CASE_CARD)
        # The selected case is a real accessible checked state, not only a
        # colour/dynamic QSS property. The hidden wizard field stays authoritative.
        card.setCheckable(True)
        card.setProperty("caseCardSelected", "false")
        card.setCursor(Qt.CursorShape.PointingHandCursor)
        card.setAccessibleName(f"案由卡片：{label}")
        card.setAccessibleDescription(
            f"{self.CASE_DESCRIPTIONS[key]} {self.CASE_META_TAGS[key]}"
        )
        card.clicked.connect(lambda _checked=False, k=key: self._select_case_by_key(k))

        card_layout = QHBoxLayout(card)
        card_layout.setContentsMargins(12, 10, 12, 10)
        card_layout.setSpacing(12)

        badge = QLabel(self.CASE_MONOGRAMS.get(key, ""))
        badge.setObjectName(CASE_CARD_BADGE)
        badge.setFixedSize(36, 36)
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        badge.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        card_layout.addWidget(badge)

        text_layout = QVBoxLayout()
        text_layout.setSpacing(3)

        top_row = QHBoxLayout()
        top_row.setContentsMargins(0, 0, 0, 0)
        top_row.setSpacing(SPACING_SM)

        title = QLabel(label)
        title.setObjectName(CASE_CARD_TITLE)
        title.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        top_row.addWidget(title)
        top_row.addStretch(1)

        meta_text = self.CASE_META_TAGS.get(key, "")
        if meta_text:
            meta_label = QLabel(meta_text)
            meta_label.setObjectName(CASE_CARD_META)
            meta_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            top_row.addWidget(meta_label)

        desc = QLabel(self.CASE_DESCRIPTIONS.get(key, ""))
        desc.setObjectName(CASE_CARD_DESC)
        desc.setWordWrap(True)
        desc.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

        text_layout.addLayout(top_row)
        text_layout.addWidget(desc)
        card_layout.addLayout(text_layout, 1)
        return card

    def _select_case_by_key(self, key):
        """Update the hidden combo when a card is clicked."""
        idx = self.case_combo.findData(key)
        if idx >= 0:
            self.case_combo.setCurrentIndex(idx)
            # Clicking the already selected checkable button must not unselect
            # the active route, even when currentIndexChanged did not fire.
            self._sync_card_selection(idx)

    def _sync_card_selection(self, _index):
        """Highlight the card matching the combo's current selection."""
        current_key = self.case_combo.currentData()
        for key, card in self._case_cards:
            is_selected = key == current_key
            if card.isChecked() != is_selected:
                card.setChecked(is_selected)
            selected = "true" if is_selected else "false"
            if card.property("caseCardSelected") != selected:
                card.setProperty("caseCardSelected", selected)
                # Qt does not automatically restyle descendant QLabels when a
                # parent's dynamic QSS property changes, so repolish both the
                # button card and its child badge/title/description/meta labels.
                for widget in (card, *card.findChildren(QLabel)):
                    style = widget.style()
                    if style is not None:
                        style.unpolish(widget)
                        style.polish(widget)
                    widget.update()

    def _on_case_type_changed(self, _text):
        self._refresh_case_context()

    def _refresh_case_context(self):
        case_data = self.case_combo.currentData()
        if case_data == "labor":
            self.labor_notice.setText(self.labor_guard.get_warning_text())
            self.labor_notice.setVisible(True)
        else:
            self.labor_notice.setText("")
            self.labor_notice.setVisible(False)
