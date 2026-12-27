"""Read-only court fee reference and temporary trial amount."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QGroupBox, QHBoxLayout, QLabel, QLineEdit, QVBoxLayout, QWidget

from models.calculations import CalculationError, format_money
from models.court_fee import (
    COURT_FEE_DISCLAIMER,
    CourtFeeHint,
    build_court_fee_hint,
    estimate_property_case_fee,
)
from views.theme import HINT_LABEL, INFO_LABEL, REFERENCE_LABEL


class CourtFeePanel(QGroupBox):
    def __init__(self):
        super().__init__("诉讼费参考（只读，不写入文书）")
        fee_layout = QVBoxLayout()
        fee_layout.setSpacing(6)

        self.court_fee_label = QLabel("")
        # The group box already frames this reference block, so the label itself
        # stays borderless: one filled notice per column is enough, and the fee
        # figures read better as plain text than as a second coloured panel.
        self.court_fee_label.setObjectName(REFERENCE_LABEL)
        self.court_fee_label.setWordWrap(True)
        self.court_fee_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        fee_layout.addWidget(self.court_fee_label)

        self.court_fee_trial_row = QWidget()
        trial_outer = QVBoxLayout(self.court_fee_trial_row)
        trial_outer.setContentsMargins(0, 2, 0, 0)
        trial_outer.setSpacing(4)

        trial_input_row = QHBoxLayout()
        trial_input_row.setContentsMargins(0, 0, 0, 0)
        trial_input_row.setSpacing(8)
        trial_prompt = QLabel("自定义标的额试算（元）：")
        self.court_fee_custom_input = QLineEdit()
        self.court_fee_custom_input.setMaxLength(20)
        self.court_fee_custom_input.setMinimumWidth(80)
        self.court_fee_custom_input.setPlaceholderText("含暂计利息总标的，不保存")
        self.court_fee_custom_input.setAccessibleName("自定义标的额试算")
        self.court_fee_custom_input.setAccessibleDescription(
            "输入任意金额仅作财产案件受理费只读试算，不会写入草稿或 Word 文书"
        )
        self.court_fee_custom_input.textChanged.connect(self._update_custom_court_fee)
        trial_input_row.addWidget(trial_prompt)
        trial_input_row.addWidget(self.court_fee_custom_input, 1)
        trial_outer.addLayout(trial_input_row)

        self.court_fee_custom_result = QLabel("")
        self.court_fee_custom_result.setObjectName(INFO_LABEL)
        self.court_fee_custom_result.setWordWrap(True)
        self.court_fee_custom_result.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        self.court_fee_custom_result.setVisible(False)
        trial_outer.addWidget(self.court_fee_custom_result)
        fee_layout.addWidget(self.court_fee_trial_row)

        self.court_fee_disclaimer = QLabel(COURT_FEE_DISCLAIMER)
        self.court_fee_disclaimer.setObjectName(HINT_LABEL)
        self.court_fee_disclaimer.setWordWrap(True)
        fee_layout.addWidget(self.court_fee_disclaimer)

        self.setLayout(fee_layout)

    def clear(self):
        self.court_fee_label.clear()
        self.court_fee_custom_input.clear()
        self.court_fee_custom_result.clear()
        self.court_fee_custom_result.setVisible(False)

    def refresh(self, model):
        """Recompute from the current visit without persisting the trial amount."""
        self.clear()
        try:
            hint = build_court_fee_hint(model) if model is not None else None
        except Exception:
            hint = None

        if hint is None:
            hint = CourtFeeHint(
                mode="property_uncomputed",
                summary_text="暂未获取完整案情标的额，可在下方输入金额进行财产案件受理费只读试算。",
                allow_custom_trial=True,
            )

        self.court_fee_label.setText(hint.summary_text)
        self.court_fee_disclaimer.setText(hint.disclaimer)
        self.court_fee_trial_row.setVisible(hint.allow_custom_trial)

    def _update_custom_court_fee(self, text):
        cleaned = (text or "").strip()
        if not cleaned:
            self.court_fee_custom_result.clear()
            self.court_fee_custom_result.setVisible(False)
            return
        try:
            estimate = estimate_property_case_fee(cleaned)
        except CalculationError:
            self.court_fee_custom_result.setText(
                "请输入大于 0 的有效金额数字（仅作试算，不保存）。"
            )
            self.court_fee_custom_result.setVisible(True)
            return
        self.court_fee_custom_result.setText(
            f"试算参考（第 13 条第 1 项）：普通程序 {format_money(estimate.ordinary_fee)} 元"
            f" ｜ 简易程序减半 {format_money(estimate.simplified_fee)} 元"
            f"（{estimate.bracket_label}）"
        )
        self.court_fee_custom_result.setVisible(True)
