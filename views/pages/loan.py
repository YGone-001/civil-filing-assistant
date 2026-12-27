# File: views/pages/loan.py
# Purpose: Private-lending claim page (single/multi disbursement, rate validation,
#          IOU and repayment tri-state).
# Encoding: UTF-8
"""Private-lending claim page: disbursement mode & ledger, interest-rate
validation through the shared Decimal contract, IOU and repayment
confirmations, and optional demand pairing."""

from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QRadioButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)
from drafts.schema import MAX_REPAYMENT_ROWS, REPAYMENT_TEXT_LIMITS
from models.constants import MAX_DISBURSEMENT_ROWS, DISBURSEMENT_TEXT_LIMITS
from models.calculations import format_money as _format_money, validate_rate_text
from models.validation import ValidationStatus
from utils.loan_security import (
    DISBURSEMENT_KEYS,
    GUARANTEE_PERIOD_AGREED,
    GUARANTEE_PERIOD_LABELS,
    GUARANTEE_PERIOD_MODES,
    GUARANTEE_TYPES,
    GUARANTEE_TYPE_LABELS,
    LOAN_DISBURSEMENT_LABELS,
    LOAN_DISBURSEMENT_MODES,
    LOAN_DISBURSEMENT_MULTIPLE,
    LOAN_GUARANTOR_MODES,
    LOAN_GUARANTOR_MODE_LABELS,
    LOAN_GUARANTOR_PRESENT,
    LOAN_GUARANTOR_TEXT_LIMITS,
    evaluate_loan_eligibility,
    loan_disbursement_issue,
    loan_guarantor_issue,
    loan_guarantor_warnings,
    loan_repayment_issue,
    summarize_loan_disbursements,
)
from views.theme import DANGER_BUTTON, REMINDER_LABEL, SECONDARY_BUTTON, WARNING_LABEL
from views.pages.base import _TitledPage
from views.pages.common import (
    _decimal_validator,
    _section,
    _set_page_form_accessibility,
    _set_status,
    _wrap_in_scroll,
    required_label,
    set_required,
    add_facts_examples_button,
    add_supplement_section,
)
from views.widgets import (DateLineEdit, configure_lossless_input, configure_lossless_table,
                           collection_has_capacity, checked_collection_records)


def _compact_combo():
    """Return a combo box whose preferred width comes from a short hint."""
    combo = QComboBox()
    combo.setSizeAdjustPolicy(
        QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
    )
    combo.setMinimumContentsLength(12)
    return combo


class LoanClaimPage(_TitledPage):
    def __init__(self):
        super().__init__()
        self.set_page_title("填写案情与请求（民间借贷）")
        self._cached_disbursement_total = ""
        self._guarantor_rows = {}

        root = QVBoxLayout()

        # --- 一、借款基本事实 -------------------------------------------------
        basics = _section(root, "一、借款基本事实")

        self.disbursement_mode_combo = _compact_combo()
        for mode in LOAN_DISBURSEMENT_MODES:
            self.disbursement_mode_combo.addItem(LOAN_DISBURSEMENT_LABELS[mode], mode)
        self.disbursement_mode_combo.addItem("未确认，请选择出借方式", None)
        self.disbursement_mode_combo.setAccessibleName("出借方式")

        self._loan_date_label = required_label("借款发生日期*:")
        self.loan_date = DateLineEdit(restrict_future=True)
        self.loan_date.setPlaceholderText("格式 YYYY-MM-DD，如 2023-01-01")

        self.loan_reason = QLineEdit()
        self.loan_reason.setPlaceholderText("如: 资金周转 / 装修房屋")

        self._payment_method_label = required_label("交付方式*:")
        self.payment_method = QLineEdit()
        self.payment_method.setPlaceholderText("如: 银行转账、微信、支付宝、现金")

        # Multi-advance disbursement ledger: keeps single-advance defaults untouched
        # and reveals structured rows when user explicitly selects multi-advance.
        self._disbursement_label = required_label("出借明细*:")
        self.disbursement_panel = QWidget()
        disb_layout = QVBoxLayout(self.disbursement_panel)
        disb_layout.setContentsMargins(0, 0, 0, 0)

        self.disbursement_table = QTableWidget(0, 4)
        configure_lossless_table(self.disbursement_table, [DISBURSEMENT_TEXT_LIMITS[key] for key in DISBURSEMENT_KEYS])
        self.disbursement_table.setHorizontalHeaderLabels(
            ["出借日期", "出借金额(元)", "交付方式", "对应凭证"]
        )
        self.disbursement_table.verticalHeader().setDefaultSectionSize(32)
        self.disbursement_table.setMinimumHeight(130)
        self.disbursement_table.setAlternatingRowColors(True)
        self.disbursement_table.setSelectionBehavior(
            QTableWidget.SelectionBehavior.SelectRows
        )
        self.disbursement_table.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.ResizeMode.ResizeToContents
        )
        self.disbursement_table.horizontalHeader().setSectionResizeMode(
            1, QHeaderView.ResizeMode.ResizeToContents
        )
        self.disbursement_table.horizontalHeader().setSectionResizeMode(
            2, QHeaderView.ResizeMode.Stretch
        )
        self.disbursement_table.horizontalHeader().setSectionResizeMode(
            3, QHeaderView.ResizeMode.Stretch
        )
        self.disbursement_table.setAccessibleName("出借明细表格")
        self.disbursement_table.setAccessibleDescription(
            "逐笔填写出借日期、金额、交付方式和对应凭证（至少 2 笔）；汇总后由原告确认本金总额"
        )
        disb_layout.addWidget(self.disbursement_table)

        disb_buttons = QHBoxLayout()
        self.add_disbursement_btn = QPushButton("添加出借记录")
        self.add_disbursement_btn.setObjectName(SECONDARY_BUTTON)
        self.add_disbursement_btn.clicked.connect(lambda: self.add_disbursement_row())
        self.remove_disbursement_btn = QPushButton("删除选中出借记录")
        self.remove_disbursement_btn.setObjectName(DANGER_BUTTON)
        self.remove_disbursement_btn.clicked.connect(
            lambda: self.remove_selected_disbursement_rows()
        )
        self.apply_disbursement_total_btn = QPushButton("按明细合计填入本金")
        self.apply_disbursement_total_btn.setObjectName(SECONDARY_BUTTON)
        self.apply_disbursement_total_btn.setEnabled(False)
        self.apply_disbursement_total_btn.clicked.connect(
            lambda: self.apply_disbursement_total_to_principal()
        )
        disb_buttons.addWidget(self.add_disbursement_btn)
        disb_buttons.addWidget(self.remove_disbursement_btn)
        disb_buttons.addWidget(self.apply_disbursement_total_btn)
        disb_buttons.addStretch(1)
        disb_layout.addLayout(disb_buttons)

        self.disbursement_summary_label = QLabel("")
        self.disbursement_summary_label.setObjectName(REMINDER_LABEL)
        self.disbursement_summary_label.setWordWrap(True)
        self.disbursement_summary_label.setVisible(False)
        disb_layout.addWidget(self.disbursement_summary_label)

        self.disbursement_hint = QLabel("")
        self.disbursement_hint.setObjectName(WARNING_LABEL)
        self.disbursement_hint.setWordWrap(True)
        self.disbursement_hint.setVisible(False)
        disb_layout.addWidget(self.disbursement_hint)

        # IOU status is tri-state: the default "未确认" means no IOU fact may be
        # asserted until the user explicitly selects 有借条 or 无借条.
        self.has_iou_group = QButtonGroup(self)
        self.iou_yes = QRadioButton("有借条")
        self.iou_no = QRadioButton("无借条")
        self.iou_unknown = QRadioButton("未确认")
        self.has_iou_group.addButton(self.iou_yes, 1)
        self.has_iou_group.addButton(self.iou_no, 0)
        self.has_iou_group.addButton(self.iou_unknown, 2)
        self.iou_unknown.setChecked(True)
        iou_layout = QHBoxLayout()
        iou_layout.addWidget(self.iou_yes)
        iou_layout.addWidget(self.iou_no)
        iou_layout.addWidget(self.iou_unknown)

        basics.addRow("出借方式*:", self.disbursement_mode_combo)
        self.mode_hint = QLabel()
        self.mode_hint.setObjectName(WARNING_LABEL)
        self.mode_hint.setWordWrap(True)
        self.mode_hint.hide()
        basics.addRow(self._loan_date_label, self.loan_date)
        basics.addRow(self.mode_hint)
        basics.addRow("借款理由*:", self.loan_reason)
        basics.addRow(self._payment_method_label, self.payment_method)
        basics.addRow(self._disbursement_label, self.disbursement_panel)
        basics.addRow("是否有借条:", iou_layout)

        self._disbursement_label.setVisible(False)
        self.disbursement_panel.setVisible(False)

        # --- 二、借款金额与利息 ---------------------------------------------
        amounts = _section(root, "二、借款金额与利息")

        self.principal = QLineEdit()
        self.principal.setPlaceholderText("单位：元，如 50000")
        _decimal_validator(self.principal)

        self.rate = QLineEdit()
        self.rate.setPlaceholderText("单位：%（留空表示无利息约定），如 14.6")
        _decimal_validator(self.rate)

        # Validation warning label
        self.rate_warning = QLabel("")
        self.rate_warning.setObjectName(REMINDER_LABEL)
        self.rate_warning.setWordWrap(True)
        self.rate_warning.setVisible(False)
        self.rate.textChanged.connect(self.validate_rate)

        self.start_date = DateLineEdit(restrict_future=True)
        self.start_date.setPlaceholderText("格式 YYYY-MM-DD，如 2023-05-01")

        amounts.addRow("借款本金(元)*:", self.principal)
        amounts.addRow("约定年利率(%):", self.rate)
        amounts.addRow("", self.rate_warning)
        amounts.addRow("利息起算日:", self.start_date)

        self.repayment_group = QButtonGroup(self)
        self.repayment_yes = QRadioButton("已还款（部分或全部）")
        self.repayment_no = QRadioButton("从未还款")
        self.repayment_unknown = QRadioButton("未确认还款情况")
        repayment_layout = QVBoxLayout()
        for button, identifier in (
            (self.repayment_yes, 1),
            (self.repayment_no, 0),
            (self.repayment_unknown, 2),
        ):
            self.repayment_group.addButton(button, identifier)
            repayment_layout.addWidget(button)
        self.repayment_unknown.setChecked(True)
        amounts.addRow("还款情况*:", repayment_layout)

        self.repayment_hint = QLabel(loan_repayment_issue(self.get_has_repayment()))
        self.repayment_hint.setObjectName(WARNING_LABEL)
        self.repayment_hint.setWordWrap(True)
        amounts.addRow("", self.repayment_hint)

        # The repayment ledger is shown only after the user confirms that a
        # repayment occurred. The tool records the ledger verbatim and asks the
        # user for the outstanding principal; it never allocates a payment
        # between principal and interest on its own.
        self.repayment_panel = QWidget()
        repayment_panel_layout = QVBoxLayout(self.repayment_panel)
        repayment_panel_layout.setContentsMargins(0, 0, 0, 0)

        repayment_form = QFormLayout()
        self.remaining_principal = QLineEdit()
        self.remaining_principal.setPlaceholderText("请填写已还款后的剩余未还本金，单位：元")
        _decimal_validator(self.remaining_principal)
        repayment_form.addRow(required_label("剩余未还本金(元)*:"), self.remaining_principal)
        repayment_panel_layout.addLayout(repayment_form)

        self.repayment_table = QTableWidget(0, 4)
        configure_lossless_table(self.repayment_table, list(REPAYMENT_TEXT_LIMITS.values()))
        self.repayment_table.setHorizontalHeaderLabels(
            ["还款日期", "还款金额(元)", "还款方式", "备注"]
        )
        self.repayment_table.verticalHeader().setDefaultSectionSize(32)
        self.repayment_table.setAlternatingRowColors(True)
        self.repayment_table.setSelectionBehavior(
            QTableWidget.SelectionBehavior.SelectRows
        )
        self.repayment_table.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.ResizeMode.ResizeToContents
        )
        self.repayment_table.horizontalHeader().setSectionResizeMode(
            1, QHeaderView.ResizeMode.ResizeToContents
        )
        self.repayment_table.horizontalHeader().setSectionResizeMode(
            2, QHeaderView.ResizeMode.Stretch
        )
        self.repayment_table.horizontalHeader().setSectionResizeMode(
            3, QHeaderView.ResizeMode.Stretch
        )
        self.repayment_table.setAccessibleName("还款明细表格")
        self.repayment_table.setAccessibleDescription(
            "逐笔填写还款日期、金额、方式和备注；金额不得用于自动冲抵本金"
        )
        repayment_panel_layout.addWidget(self.repayment_table)

        repayment_buttons = QHBoxLayout()
        self.add_repayment_btn = QPushButton("添加还款记录")
        self.add_repayment_btn.setObjectName(SECONDARY_BUTTON)
        self.add_repayment_btn.clicked.connect(lambda: self.add_repayment_row())
        self.remove_repayment_btn = QPushButton("删除选中还款记录")
        self.remove_repayment_btn.setObjectName(DANGER_BUTTON)
        self.remove_repayment_btn.clicked.connect(
            lambda: self.remove_selected_repayment_rows()
        )
        repayment_buttons.addWidget(self.add_repayment_btn)
        repayment_buttons.addWidget(self.remove_repayment_btn)
        repayment_buttons.addStretch(1)
        repayment_panel_layout.addLayout(repayment_buttons)

        self._repayment_label = required_label("还款明细*:")
        amounts.addFullRow(self._repayment_label, self.repayment_panel)
        self._repayment_label.hide()
        self.repayment_panel.hide()

        # --- 三、保证人信息（如有） -----------------------------------------
        guarantor = _section(root, "三、保证人信息（如有）")

        self.guarantor_mode_combo = _compact_combo()
        for mode in LOAN_GUARANTOR_MODES:
            self.guarantor_mode_combo.addItem(LOAN_GUARANTOR_MODE_LABELS[mode], mode)
        self.guarantor_mode_combo.addItem("未确认，请选择是否有保证人", None)
        self.guarantor_mode_combo.setAccessibleName("保证人设置")
        guarantor.addRow("是否有保证人*:", self.guarantor_mode_combo)

        self.guarantor_container = QWidget()
        self._guarantor_layout = QVBoxLayout(self.guarantor_container)
        self._guarantor_layout.setContentsMargins(0, 0, 0, 0)
        self.guarantor_container.setVisible(False)
        guarantor.addRow(self.guarantor_container)

        self.guarantor_hint = QLabel("")
        self.guarantor_hint.setObjectName(WARNING_LABEL)
        self.guarantor_hint.setWordWrap(True)
        self.guarantor_hint.setVisible(False)
        guarantor.addRow("", self.guarantor_hint)

        # --- 四、催款情况（选填） -------------------------------------------
        demand = _section(root, "四、催款情况（选填）")

        self.demand_date = QLineEdit()
        self.demand_date.setPlaceholderText("如: 2023年10月（未催款的可不填）")

        self.demand_method = QLineEdit()
        self.demand_method.setPlaceholderText("如: 微信、电话、上门")

        # On-page explanation for the conditional demand-information requirement.
        self.cond_hint = QLabel("")
        self.cond_hint.setObjectName(WARNING_LABEL)
        self.cond_hint.setWordWrap(True)
        self.cond_hint.setVisible(False)

        demand.addRow("催款时间:", self.demand_date)
        demand.addRow("催款方式:", self.demand_method)
        demand.addRow("", self.cond_hint)
        add_facts_examples_button(self, demand)

        add_supplement_section(self, root, "loan", enable_lawyer_fee_quick_fill=True)

        # --- 五、建议管辖法院 ------------------------------------------------
        court = _section(root, "五、建议管辖法院")

        self.court_name = QLineEdit()
        self.court_name.setPlaceholderText("如: 广州市天河区人民法院")
        court.addRow("建议管辖法院*:", self.court_name)

        self.setLayout(_wrap_in_scroll(root, section_navigation=True))
        _set_page_form_accessibility(self)

        # Register fields: loan_date and payment_method become conditional when
        # multi-advance mode is active so evaluate_loan_eligibility owns them.
        self.registerField("loan_date", self.loan_date)
        self.registerField("loan_reason*", self.loan_reason)
        self.registerField("principal*", self.principal)
        self.registerField("remaining_principal", self.remaining_principal)
        self.registerField("payment_method", self.payment_method)
        self.registerField("rate", self.rate)
        self.registerField("start_date", self.start_date)
        self.registerField("demand_date", self.demand_date)
        self.registerField("demand_method", self.demand_method)
        self.registerField("court_name*", self.court_name)

        # Keep completeness and inline guidance synced across all loan controls.
        self.disbursement_mode_combo.currentIndexChanged.connect(
            self._refresh_disbursement
        )
        self.disbursement_table.itemChanged.connect(self._refresh_disbursement)
        self.loan_date.textChanged.connect(lambda *_: self._refresh_conditional())
        self.payment_method.textChanged.connect(lambda *_: self._refresh_conditional())
        self.demand_date.textChanged.connect(lambda *_: self._refresh_conditional())
        self.demand_method.textChanged.connect(lambda *_: self._refresh_conditional())
        self.rate.textChanged.connect(lambda *_: self._refresh_disbursement())
        self.repayment_group.idToggled.connect(self._refresh_repayment)
        self.repayment_table.itemChanged.connect(self._refresh_repayment)
        self.remaining_principal.textChanged.connect(self._refresh_repayment)
        self.principal.textChanged.connect(self._refresh_disbursement)
        self.guarantor_mode_combo.currentIndexChanged.connect(
            self._on_guarantor_mode_changed
        )

    def initializePage(self):
        super().initializePage()
        self.sync_guarantor_rows()

    # ------------------------------------------------------------------ #
    # Disbursement mode & multi-advance ledger helpers
    # ------------------------------------------------------------------ #

    def get_disbursement_mode(self):
        """Keep an unconfirmed legacy selection distinct from a single advance."""
        return self.disbursement_mode_combo.currentData()

    def set_disbursement_mode(self, mode):
        index = self.disbursement_mode_combo.findData(mode)
        self.disbursement_mode_combo.setCurrentIndex(index if index >= 0 else 0)

    def add_disbursement_row(self, date="", amount="", method="", voucher=""):
        """Append one disbursement record; used by the page and tests."""
        if not collection_has_capacity(self, self.disbursement_table.rowCount(), MAX_DISBURSEMENT_ROWS, "出借记录"):
            return
        row = self.disbursement_table.rowCount()
        self.disbursement_table.insertRow(row)
        for column, value in enumerate((date, amount, method, voucher)):
            self.disbursement_table.setItem(row, column, QTableWidgetItem(str(value)))
        self._refresh_disbursement()

    def remove_selected_disbursement_rows(self):
        """Remove the selected disbursement rows, from bottom to top."""
        rows = sorted(
            {index.row() for index in self.disbursement_table.selectedIndexes()},
            reverse=True,
        )
        for row in rows:
            self.disbursement_table.removeRow(row)
        self._refresh_disbursement()

    def _disbursement_row_values(self, row):
        values = []
        for column in range(4):
            item = self.disbursement_table.item(row, column)
            values.append(item.text().strip() if item is not None else "")
        return dict(zip(DISBURSEMENT_KEYS, values))

    def get_disbursement_rows(self):
        """Return non-empty disbursement records in display order."""
        rows = []
        for row in range(self.disbursement_table.rowCount()):
            record = self._disbursement_row_values(row)
            if any(record.values()):
                rows.append(record)
        return rows

    def set_disbursement_rows(self, records):
        """Replace the disbursement table with restored draft records."""
        records = checked_collection_records(records, MAX_DISBURSEMENT_ROWS, DISBURSEMENT_TEXT_LIMITS, "出借记录")
        self.disbursement_table.blockSignals(True)
        try:
            self.disbursement_table.setRowCount(0)
            for record in records or []:
                row = self.disbursement_table.rowCount()
                self.disbursement_table.insertRow(row)
                for column, key in enumerate(DISBURSEMENT_KEYS):
                    self.disbursement_table.setItem(
                        row,
                        column,
                        QTableWidgetItem(str(record.get(key, "") or "")),
                    )
        finally:
            self.disbursement_table.blockSignals(False)
        self._refresh_disbursement()

    def has_user_disbursement_rows(self):
        return bool(self.get_disbursement_rows())

    def apply_disbursement_total_to_principal(self):
        """Copy the validated disbursement sum into ``principal`` when requested."""
        if self._cached_disbursement_total:
            self.principal.setText(self._cached_disbursement_total)
            self._refresh_disbursement()

    def _update_disbursement_panel_ui(self):
        is_multi = self.get_disbursement_mode() == LOAN_DISBURSEMENT_MULTIPLE
        self._loan_date_label.setVisible(not is_multi)
        self.loan_date.setVisible(not is_multi)
        self._payment_method_label.setVisible(not is_multi)
        self.payment_method.setVisible(not is_multi)
        self._disbursement_label.setVisible(is_multi)
        self.disbursement_panel.setVisible(is_multi)
        if not is_multi:
            self._cached_disbursement_total = ""
            self.apply_disbursement_total_btn.setEnabled(False)
            _set_status(self.disbursement_summary_label, "")
            _set_status(self.disbursement_hint, "")
            return

        records, total, error_msg, earliest, latest = summarize_loan_disbursements(
            self.get_disbursement_rows()
        )
        if total is not None and not error_msg and len(records) >= 2:
            formatted = _format_money(total)
            self._cached_disbursement_total = formatted
            self.apply_disbursement_total_btn.setEnabled(True)
            _set_status(
                self.disbursement_summary_label,
                f"当前已填写 {len(records)} 笔出借记录（{earliest} 至 {latest}），"
                f"明细合计 {formatted} 元；请核对后点击“按明细合计填入本金”或在下方手动确认本金。",
            )
        else:
            self._cached_disbursement_total = ""
            self.apply_disbursement_total_btn.setEnabled(False)
            if records and not error_msg:
                _set_status(
                    self.disbursement_summary_label,
                    f"当前已填写 {len(records)} 笔有效记录，请至少填写 2 笔后再汇总本金。",
                )
            else:
                _set_status(self.disbursement_summary_label, "")

    # ------------------------------------------------------------------ #
    # Repayment helpers
    # ------------------------------------------------------------------ #

    def get_has_repayment(self):
        """Return whether any repayment occurred, or None if unconfirmed."""
        return {0: False, 1: True}.get(self.repayment_group.checkedId())

    def add_repayment_row(self, date="", amount="", method="", note=""):
        """Append one repayment record; used by the page and drafts."""
        if not collection_has_capacity(self, self.repayment_table.rowCount(), MAX_REPAYMENT_ROWS, "还款记录"):
            return
        row = self.repayment_table.rowCount()
        self.repayment_table.insertRow(row)
        for column, value in enumerate((date, amount, method, note)):
            self.repayment_table.setItem(row, column, QTableWidgetItem(str(value)))
        self._refresh_repayment()

    def remove_selected_repayment_rows(self):
        """Remove the selected repayment rows, from bottom to top."""
        rows = sorted(
            {index.row() for index in self.repayment_table.selectedIndexes()},
            reverse=True,
        )
        for row in rows:
            self.repayment_table.removeRow(row)
        self._refresh_repayment()

    def _repayment_row_values(self, row):
        values = []
        for column in range(4):
            item = self.repayment_table.item(row, column)
            values.append(item.text().strip() if item is not None else "")
        return {
            "date": values[0],
            "amount": values[1],
            "method": values[2],
            "note": values[3],
        }

    def get_repayment_rows(self):
        """Return non-empty repayment records in display order."""
        rows = []
        for row in range(self.repayment_table.rowCount()):
            record = self._repayment_row_values(row)
            if any(record.values()):
                rows.append(record)
        return rows

    def set_repayment_rows(self, records):
        """Replace the repayment table with restored draft records."""
        records = checked_collection_records(records, MAX_REPAYMENT_ROWS, REPAYMENT_TEXT_LIMITS, "还款记录")
        self.repayment_table.blockSignals(True)
        try:
            self.repayment_table.setRowCount(0)
            for record in records or []:
                row = self.repayment_table.rowCount()
                self.repayment_table.insertRow(row)
                for column, key in enumerate(("date", "amount", "method", "note")):
                    self.repayment_table.setItem(
                        row, column,
                        QTableWidgetItem(str(record.get(key, "") or "")),
                    )
        finally:
            self.repayment_table.blockSignals(False)
        self._refresh_repayment()

    def has_user_repayment_rows(self):
        return bool(self.get_repayment_rows())

    # ------------------------------------------------------------------ #
    # Structured guarantor controls bound to PartyPage defendant cards
    # ------------------------------------------------------------------ #

    def get_guarantor_mode(self):
        """An unknown guarantee status does not establish absence."""
        return self.guarantor_mode_combo.currentData()

    def set_guarantor_mode(self, mode):
        index = self.guarantor_mode_combo.findData(mode)
        self.guarantor_mode_combo.setCurrentIndex(index if index >= 0 else 0)

    def _defendant_cards(self):
        wizard = self.wizard()
        return wizard.party_page.defendant_widgets if wizard is not None else []

    def _named_defendant_cards(self):
        return [card for card in self._defendant_cards() if card["name"].text().strip()]

    def _add_guarantor_row_ui(self):
        group = QGroupBox()
        outer = QVBoxLayout(group)

        is_guarantor = QCheckBox("标记该被告为保证人")
        outer.addWidget(is_guarantor)

        detail_widget = QWidget()
        form = QFormLayout(detail_widget)
        form.setContentsMargins(0, 0, 0, 0)

        g_type = _compact_combo()
        g_type.addItem("请选择保证方式（必选，不代为推定）", None)
        for key in GUARANTEE_TYPES:
            g_type.addItem(GUARANTEE_TYPE_LABELS[key], key)

        p_mode = _compact_combo()
        p_mode.addItem("请选择保证期间情况（必选）", None)
        for key in GUARANTEE_PERIOD_MODES:
            p_mode.addItem(GUARANTEE_PERIOD_LABELS[key], key)

        p_text_label = required_label("约定保证期间:")
        p_text = QLineEdit()
        configure_lossless_input(p_text, LOAN_GUARANTOR_TEXT_LIMITS["guarantee_period_text"])
        p_text.setPlaceholderText("如: 主债务履行期限届满之日起二年")

        g_date = DateLineEdit(restrict_future=True)
        configure_lossless_input(g_date, LOAN_GUARANTOR_TEXT_LIMITS["guarantee_date"])
        g_date.setPlaceholderText("选填 YYYY-MM-DD，如 2024-01-01")

        g_scope = QLineEdit()
        configure_lossless_input(g_scope, LOAN_GUARANTOR_TEXT_LIMITS["guarantee_scope"])
        g_scope.setPlaceholderText("选填，如: 借款本金、利息及实现债权的费用")

        form.addRow(required_label("保证方式*:"), g_type)
        form.addRow(required_label("保证期间*:"), p_mode)
        form.addRow(p_text_label, p_text)
        form.addRow("保证签约日期:", g_date)
        form.addRow("担保范围:", g_scope)

        detail_widget.setVisible(False)
        p_text_label.setVisible(False)
        p_text.setVisible(False)
        outer.addWidget(detail_widget)

        row_state = {
            "group": group,
            "is_guarantor": is_guarantor,
            "detail_widget": detail_widget,
            "guarantee_type": g_type,
            "guarantee_period_mode": p_mode,
            "period_text_label": p_text_label,
            "guarantee_period_text": p_text,
            "guarantee_date": g_date,
            "guarantee_scope": g_scope,
        }

        def _sync_row_visibility(*_):
            checked = is_guarantor.isChecked()
            detail_widget.setVisible(checked)
            agreed = checked and p_mode.currentData() == GUARANTEE_PERIOD_AGREED
            # Keep the per-defendant accessibleName set by sync_guarantor_rows.
            set_required(p_text_label, agreed)
            p_text_label.setVisible(agreed)
            p_text.setVisible(agreed)
            self._sync_all_hints()

        is_guarantor.toggled.connect(_sync_row_visibility)
        g_type.currentIndexChanged.connect(lambda *_: self._sync_all_hints())
        p_mode.currentIndexChanged.connect(_sync_row_visibility)
        p_text.textChanged.connect(lambda *_: self._sync_all_hints())
        g_date.textChanged.connect(lambda *_: self._sync_all_hints())
        g_scope.textChanged.connect(lambda *_: self._sync_all_hints())

        self._guarantor_layout.addWidget(group)
        return row_state

    def sync_guarantor_rows(self):
        """Keep guarantor controls bound to PartyPage defendant cards."""
        cards = self._defendant_cards()
        current = {card["party_id"] for card in cards}
        for removed in list(self._guarantor_rows.keys() - current):
            state = self._guarantor_rows.pop(removed)
            self._guarantor_layout.removeWidget(state["group"])
            state["group"].deleteLater()

        is_present = self.get_guarantor_mode() == LOAN_GUARANTOR_PRESENT
        named_number = 0
        for card in cards:
            if card["party_id"] not in self._guarantor_rows:
                self._guarantor_rows[card["party_id"]] = self._add_guarantor_row_ui()
            state = self._guarantor_rows[card["party_id"]]
            name = card["name"].text().strip()
            state["group"].setVisible(bool(is_present and name))
            if name:
                named_number += 1
                state["group"].setTitle(f"被告{named_number} · {name}")
                state["is_guarantor"].setAccessibleName(f"被告{named_number} 标记为保证人")
                state["guarantee_type"].setAccessibleName(f"被告{named_number} 保证方式")
                state["guarantee_period_mode"].setAccessibleName(f"被告{named_number} 保证期间")
                state["guarantee_period_text"].setAccessibleName(f"被告{named_number} 约定保证期间")
                state["guarantee_date"].setAccessibleName(f"被告{named_number} 保证签约日期")
                state["guarantee_scope"].setAccessibleName(f"被告{named_number} 担保范围")

        self.guarantor_container.setVisible(
            is_present and bool(self._named_defendant_cards())
        )
        self._sync_all_hints()

    def _on_guarantor_mode_changed(self, *_args):
        self.sync_guarantor_rows()

    def get_guarantor_rows(self, *, for_draft=False):
        cards = self._defendant_cards() if for_draft else self._named_defendant_cards()
        rows = []
        for card in cards:
            state = self._guarantor_rows.get(card["party_id"])
            if state is None:
                rows.append({
                    "is_guarantor": False,
                    "guarantee_type": None,
                    "guarantee_period_mode": None,
                    "guarantee_period_text": "",
                    "guarantee_date": "",
                    "guarantee_scope": "",
                })
            else:
                rows.append({
                    "is_guarantor": state["is_guarantor"].isChecked(),
                    "guarantee_type": state["guarantee_type"].currentData(),
                    "guarantee_period_mode": state["guarantee_period_mode"].currentData(),
                    "guarantee_period_text": state["guarantee_period_text"].text().strip(),
                    "guarantee_date": state["guarantee_date"].text().strip(),
                    "guarantee_scope": state["guarantee_scope"].text().strip(),
                })
        return rows

    def restore_guarantor_rows(self, rows):
        from drafts.errors import DraftValidationError

        cards = self._defendant_cards()
        rows = checked_collection_records(rows, len(cards), LOAN_GUARANTOR_TEXT_LIMITS, "保证人记录")
        if rows and len(rows) != len(cards):
            raise DraftValidationError("保证人记录须与被告一一对应，原有数据未更改。")
        for row in rows:
            if (row.get("guarantee_type") not in (None, *GUARANTEE_TYPES)
                    or row.get("guarantee_period_mode") not in (None, *GUARANTEE_PERIOD_MODES)):
                raise DraftValidationError("保证人记录的选择值不正确，原有数据未更改。")
        self.sync_guarantor_rows()
        for card, row in zip(self._defendant_cards(), rows or ()):
            state = self._guarantor_rows.get(card["party_id"])
            if state is None:
                continue
            widgets = (
                state["is_guarantor"],
                state["guarantee_type"],
                state["guarantee_period_mode"],
                state["guarantee_period_text"],
                state["guarantee_date"],
                state["guarantee_scope"],
            )
            for widget in widgets:
                widget.blockSignals(True)
            try:
                state["is_guarantor"].setChecked(bool(row.get("is_guarantor")))
                type_idx = state["guarantee_type"].findData(row.get("guarantee_type"))
                state["guarantee_type"].setCurrentIndex(type_idx if type_idx >= 0 else 0)
                period_idx = state["guarantee_period_mode"].findData(
                    row.get("guarantee_period_mode")
                )
                state["guarantee_period_mode"].setCurrentIndex(
                    period_idx if period_idx >= 0 else 0
                )
                state["guarantee_period_text"].setText(
                    str(row.get("guarantee_period_text", "") or "")
                )
                state["guarantee_date"].setText(str(row.get("guarantee_date", "") or ""))
                state["guarantee_scope"].setText(str(row.get("guarantee_scope", "") or ""))
                checked = state["is_guarantor"].isChecked()
                state["detail_widget"].setVisible(checked)
                agreed = (
                    checked
                    and state["guarantee_period_mode"].currentData()
                    == GUARANTEE_PERIOD_AGREED
                )
                state["period_text_label"].setVisible(agreed)
                state["guarantee_period_text"].setVisible(agreed)
            finally:
                for widget in widgets:
                    widget.blockSignals(False)
        self.sync_guarantor_rows()

    def has_user_guarantor_input(self):
        return any(
            bool(row.get("is_guarantor"))
            or row.get("guarantee_type") is not None
            or row.get("guarantee_period_mode") is not None
            or any(str(row.get(key, "") or "").strip() for key in LOAN_GUARANTOR_TEXT_LIMITS)
            for row in self.get_guarantor_rows(for_draft=True)
        )

    # ------------------------------------------------------------------ #
    # Shared eligibility evaluation & hints
    # ------------------------------------------------------------------ #

    def evaluate_current(self, *, require_required_fields=False, require_court=False):
        defendant_names = [
            card["name"].text().strip() for card in self._named_defendant_cards()
        ]
        return evaluate_loan_eligibility(
            disbursement_mode=self.get_disbursement_mode(),
            loan_date=self.loan_date.text(),
            loan_reason=self.loan_reason.text(),
            principal_amount=self.principal.text(),
            payment_method=self.payment_method.text(),
            disbursement_records=self.get_disbursement_rows(),
            guarantor_mode=self.get_guarantor_mode(),
            guarantor_rows=self.get_guarantor_rows(),
            defendant_names=defendant_names,
            interest_rate=self.rate.text(),
            interest_start_date=self.start_date.text(),
            has_repayment=self.get_has_repayment(),
            repayment_records=self.get_repayment_rows(),
            remaining_principal=self.remaining_principal.text(),
            demand_date=self.demand_date.text(),
            demand_method=self.demand_method.text(),
            court_name=self.court_name.text(),
            require_required_fields=require_required_fields,
            require_court=require_court,
        )

    def _disbursement_issue(self):
        return loan_disbursement_issue(
            self.get_disbursement_mode(),
            self.get_disbursement_rows(),
            self.principal.text(),
        )

    def _guarantor_issue(self):
        defendant_names = [
            card["name"].text().strip() for card in self._named_defendant_cards()
        ]
        return loan_guarantor_issue(
            self.get_guarantor_mode(),
            self.get_guarantor_rows(),
            defendant_names,
        )

    def _repayment_issue(self):
        return loan_repayment_issue(
            self.get_has_repayment(),
            self.get_repayment_rows(),
            self.remaining_principal.text(),
            self.principal.text(),
        )

    def _sync_all_hints(self):
        self._update_disbursement_panel_ui()
        has_repayment = self.get_has_repayment() is True
        self._repayment_label.setVisible(has_repayment)
        self.repayment_panel.setVisible(has_repayment)

        disb_issue = self._disbursement_issue()
        rep_issue = self._repayment_issue()
        guar_issue = self._guarantor_issue()
        cond_issue = self._conditional_issue()

        if self.get_disbursement_mode() == LOAN_DISBURSEMENT_MULTIPLE:
            multi_warnings = []
            if self.rate.text().strip():
                multi_warnings.append(
                    "提示：多笔分次出借涉及各笔款项实际交付日期不同，本工具不自动逐笔暂计利息总额；"
                    "起诉状将采用中性计息表述并提示结合各笔交付日期人工核对结算。"
                )
            if self.get_has_repayment() is True:
                multi_warnings.append(
                    "提示：本案同时存在多笔出借与还款记录，系统不自动在各笔本金与利息之间进行冲抵分配"
                    "（《民法典》第560–561条），请人工核对结算明细。"
                )
            _set_status(self.disbursement_hint, disb_issue or "\n".join(multi_warnings))
        else:
            _set_status(self.disbursement_hint, "")

        if self.get_guarantor_mode() == LOAN_GUARANTOR_PRESENT:
            guar_warnings = loan_guarantor_warnings(
                self.get_guarantor_mode(), self.get_guarantor_rows()
            )
            _set_status(self.guarantor_hint, guar_issue or "\n".join(guar_warnings))
        else:
            _set_status(self.guarantor_hint, guar_issue)

        _set_status(self.repayment_hint, rep_issue)
        _set_status(self.mode_hint, disb_issue if self.get_disbursement_mode() is None else "")
        _set_status(self.cond_hint, cond_issue)
        self.completeChanged.emit()

    def _refresh_disbursement(self, *_args):
        self._sync_all_hints()

    def _refresh_repayment(self, *_args):
        self._sync_all_hints()

    def _conditional_issue(self):
        """Demand information must be either fully supplied or fully omitted."""
        date = self.demand_date.text().strip()
        method = self.demand_method.text().strip()
        if bool(date) != bool(method):
            return "催款时间与催款方式需同时填写，或同时留空（未催款的可以不填）。"
        return ""

    def _refresh_conditional(self):
        self._sync_all_hints()

    def isComplete(self):
        if not super().isComplete():
            return False
        return self.evaluate_current(
            require_required_fields=True,
            require_court=True,
        ).eligible

    def _widget_for_focus_key(self, focus_key):
        """Resolve existing evaluator metadata without running a page validation."""
        focus_map = {
            "disbursement_mode": self.disbursement_mode_combo,
            "disbursement_table": self.disbursement_table,
            "principal": self.principal,
            "remaining_principal": self.remaining_principal,
            "repayment_table": self.repayment_table,
            "has_repayment": self.repayment_group.checkedButton() or self.repayment_unknown,
            "guarantor_panel": self.guarantor_mode_combo,
            "demand_date": self.demand_date,
            "loan_date": self.loan_date,
            "loan_reason": self.loan_reason,
            "payment_method": self.payment_method,
            "court_name": self.court_name,
        }
        return focus_map.get(focus_key)

    def validatePage(self):
        self._sync_all_hints()
        cond_elig = self.evaluate_current(
            require_required_fields=False,
            require_court=False,
        )
        if not cond_elig.eligible:
            if cond_elig.focus_key == "disbursement_mode":
                _set_status(self.mode_hint, cond_elig.reason)
            elif cond_elig.focus_key in ("disbursement_table", "principal"):
                _set_status(self.disbursement_hint, cond_elig.reason)
            elif cond_elig.focus_key in ("remaining_principal", "repayment_table", "has_repayment"):
                _set_status(self.repayment_hint, cond_elig.reason)
            elif cond_elig.focus_key == "guarantor_panel":
                _set_status(self.guarantor_hint, cond_elig.reason)
            else:
                _set_status(self.cond_hint, cond_elig.reason)
            target = self._widget_for_focus_key(cond_elig.focus_key)
            if target is not None:
                target.setFocus()
            return False
        return True

    def validate_rate(self):
        """Validate the rate through the shared structured validation contract."""
        result = validate_rate_text(self.rate.text())
        if result.status == ValidationStatus.INVALID_FORMAT:
            _set_status(self.rate_warning, result.message)
            return
        if result.status == ValidationStatus.INVALID_RANGE:
            _set_status(self.rate_warning, result.message)
            return
        if result.status == ValidationStatus.EMPTY_ALLOWED:
            _set_status(self.rate_warning, "")
            return
        # VALID: no fixed universal ceiling is asserted here: the applicable limit
        # depends on the latest judicial guidance and the specific case, so
        # the tool only reminds the user to verify it manually.
        _set_status(
            self.rate_warning,
            "温馨提示：借款利率的可支持上限与适用规则会随最新司法口径、时间和地区变化，"
            "本工具不代为判断是否超限，请在提交前人工核对。",
        )

    def get_has_iou(self):
        """Return ``True`` / ``False`` / ``None`` (unconfirmed) IOU status."""
        checked = self.has_iou_group.checkedId()
        if checked == 1:
            return True
        if checked == 0:
            return False
        return None
