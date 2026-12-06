# File: views/pages/welcome.py
# Purpose: Wizard welcome page (landing, privacy notes, demo entry).
# Encoding: UTF-8
"""The wizard's landing page: one-line lead, three-document strip,
privacy notes and the demo-mode test-data entry point."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget
from views.theme import (
    DEMO_BADGE,
    DOC_CARD,
    DOC_CARD_DESC,
    DOC_CARD_ICON,
    DOC_CARD_TITLE,
    INFO_LABEL,
    PAGE_LEAD,
    PRIMARY_BUTTON,
)
from views.widgets import content_column
from views.pages.base import _TitledPage

class WelcomePage(_TitledPage):
    def __init__(self):
        super().__init__()
        self.set_page_title("欢迎使用民事立案文书助手")

        layout = QVBoxLayout()
        layout.setSpacing(12)

        # A single concise lead line describing what the tool does in one breath.
        lead = QLabel("引导填写案情，生成对应阶段的可编辑 Word 初稿：民事立案文书，或劳动争议仲裁申请书。")
        lead.setObjectName(PAGE_LEAD)
        lead.setWordWrap(True)
        layout.addWidget(lead)

        # Three-document preview strip (reuses the export-page card styling).
        docs_row = QHBoxLayout()
        docs_row.setSpacing(8)
        for icon, name, desc in (
            ("诉", "民事起诉状", "当事人、请求与事实理由"),
            ("证", "证据清单", "证据与证明目的"),
            ("送", "送达地址确认书", "法院送达地址确认"),
        ):
            chip = QWidget()
            chip.setObjectName(DOC_CARD)
            chip_layout = QHBoxLayout(chip)
            chip_layout.setContentsMargins(10, 10, 10, 10)
            chip_layout.setSpacing(8)
            icon_label = QLabel(icon)
            icon_label.setObjectName(DOC_CARD_ICON)
            icon_label.setFixedSize(32, 32)
            icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            chip_layout.addWidget(icon_label)
            text_layout = QVBoxLayout()
            text_layout.setSpacing(2)
            title_label = QLabel(name)
            title_label.setObjectName(DOC_CARD_TITLE)
            text_layout.addWidget(title_label)
            desc_label = QLabel(desc)
            desc_label.setObjectName(DOC_CARD_DESC)
            text_layout.addWidget(desc_label)
            chip_layout.addLayout(text_layout)
            chip_layout.addStretch()
            docs_row.addWidget(chip)
        layout.addLayout(docs_row)

        # The seven supported case types, so first-time users know what the
        # wizard can produce before they commit to any entry work.
        self.capability_label = QLabel(
            "支持八类常见案由：民间借贷 · 买卖合同 · 物业服务 · 劳动报酬 · 离婚析产 · 租赁合同 · 抚养费纠纷 · 劳务合同纠纷"
        )
        self.capability_label.setObjectName(PAGE_LEAD)
        self.capability_label.setWordWrap(True)
        layout.addWidget(self.capability_label)

        privacy_note = QLabel(
            "案件信息在本机处理。草稿（.cfdraft）与可选的常用信息档案（常用当事人、委托代理人、常用法院）"
            "均仅使用当前 Windows 用户密钥加密保存于本机，不联网、不同步云端，也支持一键删除全部常用档案。"
        )
        privacy_note.setObjectName(INFO_LABEL)
        privacy_note.setWordWrap(True)
        layout.addWidget(privacy_note)

        next_hint = QLabel("点击“下一步”开始填写。")
        next_hint.setWordWrap(True)
        layout.addWidget(next_hint)

        # Demo-mode badge, hidden in production.
        self.demo_badge = QLabel("演示模式")
        self.demo_badge.setObjectName(DEMO_BADGE)
        self.demo_badge.setVisible(False)
        layout.addWidget(self.demo_badge)

        layout.addStretch()

        # Test-data entry point, only shown in demo mode (see set_demo_mode).
        self.fill_btn = QPushButton("一键填写测试数据")
        self.fill_btn.setObjectName(PRIMARY_BUTTON)
        self.fill_btn.setVisible(False)
        layout.addWidget(self.fill_btn)

        self.setLayout(content_column(layout))

    def set_demo_mode(self, enabled):
        """Show or hide the demo-mode badge and test-data button."""
        self.fill_btn.setVisible(enabled)
        self.demo_badge.setVisible(enabled)
