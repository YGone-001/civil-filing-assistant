# File: views/pages/welcome.py
# Purpose: Wizard welcome page (landing, quick case entry, deliverables, privacy notes, demo entry).
# Encoding: UTF-8
"""The wizard's landing page: single-column layout with primary/draft CTAs,
quick case-category chips, output document cards, privacy notes and demo entry."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from views.icons import icon as theme_icon
from views.pages.base import _TitledPage
from views.theme import (
    COLOR_WHITE,
    DEMO_BADGE,
    DOC_CARD,
    DOC_CARD_DESC,
    DOC_CARD_ICON,
    DOC_CARD_TITLE,
    HERO_CARD,
    HERO_LEAD,
    HINT_LABEL,
    PRIMARY_BUTTON,
    QUICK_CASE_CHIP,
    SECONDARY_BUTTON,
    SECTION_LABEL,
    SPACING_MD,
    SPACING_SM,
    TRUST_STRIP,
)
from views.widgets import content_column


class WelcomePage(_TitledPage):
    """Landing page with quick-start actions, deliverable strip, and privacy notes."""

    start_requested = Signal()
    open_draft_requested = Signal()
    quick_case_selected = Signal(str)

    _QUICK_CASES = (
        ("loan", "借", "民间借贷"),
        ("contract", "买", "买卖合同"),
        ("rental", "租", "租赁合同"),
        ("property", "物", "物业服务"),
        ("labor", "劳", "劳动报酬"),
        ("labor_service", "务", "劳务合同"),
        ("divorce", "离", "离婚纠纷"),
        ("child_support", "抚", "抚养费纠纷"),
    )

    def __init__(self):
        super().__init__()
        self.set_page_title("欢迎使用民事立案文书助手")

        root = QVBoxLayout()
        root.setSpacing(SPACING_MD)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)

        body = QWidget()
        body.setObjectName(HERO_CARD)
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 6, 0, 6)
        layout.setSpacing(14)

        lead = QLabel(
            "引导填写案情，生成对应阶段的可编辑 Word 初稿：民事立案文书，或劳动争议仲裁申请书。"
        )
        lead.setObjectName(HERO_LEAD)
        lead.setWordWrap(True)
        layout.addWidget(lead)

        cta_row = QHBoxLayout()
        cta_row.setSpacing(SPACING_MD)
        self.start_btn = QPushButton("开始填写案件")
        self.start_btn.setObjectName(PRIMARY_BUTTON)
        self.start_btn.setIcon(theme_icon("arrow-right", color=COLOR_WHITE))
        self.start_btn.setAccessibleName("开始填写案件")
        self.start_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.start_btn.clicked.connect(self.start_requested.emit)

        self.open_draft_hero_btn = QPushButton("打开已有草稿 (.cfdraft)")
        self.open_draft_hero_btn.setObjectName(SECONDARY_BUTTON)
        self.open_draft_hero_btn.setIcon(theme_icon("open"))
        self.open_draft_hero_btn.setAccessibleName("打开已有草稿")
        self.open_draft_hero_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.open_draft_hero_btn.clicked.connect(self.open_draft_requested.emit)

        cta_row.addWidget(self.start_btn)
        cta_row.addWidget(self.open_draft_hero_btn)
        cta_row.addStretch(1)
        layout.addLayout(cta_row)

        self.flow_hint = QLabel(
            "5 步完成：1. 选择案由 → 2. 填写当事人 → 3. 案情与请求 → 4. 证据清单 → 5. 核对与导出 Word"
        )
        self.flow_hint.setObjectName(HINT_LABEL)
        self.flow_hint.setWordWrap(True)
        layout.addWidget(self.flow_hint)

        quick_heading = QLabel("常见案由直达")
        quick_heading.setObjectName(SECTION_LABEL)
        layout.addWidget(quick_heading)

        quick_grid = QGridLayout()
        quick_grid.setHorizontalSpacing(SPACING_SM + 4)
        quick_grid.setVerticalSpacing(SPACING_SM + 4)
        self._quick_case_buttons = []
        for idx, (key, badge, label) in enumerate(self._QUICK_CASES):
            btn = QPushButton(f"{badge}  {label}")
            btn.setObjectName(QUICK_CASE_CHIP)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setAccessibleName(f"快速进入{label}")
            btn.clicked.connect(lambda _=False, k=key: self.quick_case_selected.emit(k))
            quick_grid.addWidget(btn, idx // 4, idx % 4)
            self._quick_case_buttons.append((key, btn))
        for col in range(4):
            quick_grid.setColumnStretch(col, 1)
        layout.addLayout(quick_grid)

        self.capability_label = QLabel(
            "支持八类常见案由：民间借贷 · 买卖合同 · 物业服务 · 劳动报酬 · 离婚析产 · 租赁合同 · 抚养费纠纷 · 劳务合同纠纷"
        )
        self.capability_label.setObjectName(HINT_LABEL)
        self.capability_label.setWordWrap(True)
        layout.addWidget(self.capability_label)

        docs_heading = QLabel("配套生成文书")
        docs_heading.setObjectName(SECTION_LABEL)
        layout.addWidget(docs_heading)

        docs_grid = QGridLayout()
        docs_grid.setHorizontalSpacing(SPACING_MD)
        docs_grid.setVerticalSpacing(SPACING_MD)
        docs_grid.setColumnStretch(0, 1)
        docs_grid.setColumnStretch(1, 1)
        for idx, (icon, name, desc) in enumerate((
            ("诉", "民事起诉状 / 劳动仲裁申请书", "主文书（含当事人、请求与事实理由）"),
            ("证", "证据清单", "按案由推荐证据与证明目的表"),
            ("送", "送达地址确认书", "民事立案随附法院送达确认"),
            ("保", "诉讼中财产保全申请书（可选）", "支持随民事起诉状按需同步生成"),
        )):
            chip = QWidget()
            chip.setObjectName(DOC_CARD)
            chip_layout = QHBoxLayout(chip)
            chip_layout.setContentsMargins(10, 8, 10, 8)
            chip_layout.setSpacing(10)
            icon_label = QLabel(icon)
            icon_label.setObjectName(DOC_CARD_ICON)
            icon_label.setFixedSize(30, 30)
            icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            chip_layout.addWidget(icon_label)
            text_layout = QVBoxLayout()
            text_layout.setSpacing(2)
            title_label = QLabel(name)
            title_label.setObjectName(DOC_CARD_TITLE)
            text_layout.addWidget(title_label)
            desc_label = QLabel(desc)
            desc_label.setObjectName(DOC_CARD_DESC)
            desc_label.setWordWrap(True)
            text_layout.addWidget(desc_label)
            chip_layout.addLayout(text_layout, 1)
            docs_grid.addWidget(chip, idx // 2, idx % 2)
        layout.addLayout(docs_grid)

        privacy_note = QLabel(
            "本机加密处理：草稿（.cfdraft）与常用档案（当事人、代理人、法院）仅使用当前 Windows 账户密钥本地加密保存，不联网、不同步云端，支持随时删除。"
        )
        privacy_note.setObjectName(TRUST_STRIP)
        privacy_note.setWordWrap(True)
        layout.addWidget(privacy_note)

        demo_row = QHBoxLayout()
        demo_row.setSpacing(SPACING_MD)
        self.demo_badge = QLabel("演示模式")
        self.demo_badge.setObjectName(DEMO_BADGE)
        self.demo_badge.setVisible(False)
        self.fill_btn = QPushButton("一键填写测试数据")
        self.fill_btn.setObjectName(PRIMARY_BUTTON)
        self.fill_btn.setVisible(False)
        demo_row.addWidget(self.demo_badge)
        demo_row.addWidget(self.fill_btn)
        demo_row.addStretch(1)
        layout.addLayout(demo_row)
        layout.addStretch(1)

        scroll.setWidget(body)
        root.addWidget(scroll)
        self.setLayout(content_column(root))

    def set_demo_mode(self, enabled):
        """Show or hide the demo-mode badge and test-data button."""
        self.fill_btn.setVisible(enabled)
        self.demo_badge.setVisible(enabled)
