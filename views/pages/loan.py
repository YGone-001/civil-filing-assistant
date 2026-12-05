# File: views/pages/loan.py
# Purpose: Private-lending claim page (single/multi disbursement, rate validation,
#          IOU and repayment tri-state).
# Encoding: UTF-8
"""Private-lending claim page: disbursement mode & ledger, interest-rate
validation through the shared Decimal contract, IOU and repayment
confirmations, and optional demand pairing."""

from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QFormLayout,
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
from models.calculations import format_money as _format_money, validate_rate_text
from models.validation import ValidationStatus
from utils.loan_security import (
    DISBURSEMENT_KEYS,
    LOAN_DISBURSEMENT_LABELS,
    LOAN_DISBURSEMENT_MODES,
    LOAN_DISBURSEMENT_MULTIPLE,
    LOAN_DISBURSEMENT_SINGLE,
    evaluate_loan_eligibility,
    loan_disbursement_issue,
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
    add_facts_examples_button,
    add_supplement_section,
)
from views.widgets import DateLineEdit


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

        root = QVBoxLayout()

        # --- 一、借款基本事实 -------------------------------------------------
        basics = _section(root, "一、借款基本事实")

        self.disbursement_mode_combo = _compact_combo()
        for mode in LOAN_DISBURSEMENT_MODES:
            self.disbursement_mode_combo.addItem(LOAN_DISBURSEMENT_LABELS[mode], mode)
        self.disbursement_mode_combo.setAccessibleName("出借方式")

        self._loan_date_label = QLabel("借款发生日期:")
        self.loan_date = DateLineEdit(restrict_future=True)
        self.loan_date.setPlaceholderText("格式 YYYY-MM-DD，如 2023-01-01")

        self.loan_reason = QLineEdit()
        self.loan_reason.setPlaceholderText("如: 资金周转 / 装修房屋")

        self._payment_method_label = QLabel("交付方式:")
        self.payment_method = QLineEdit()
        self.payment_method.setPlaceholderText("如: 银行转账、微信、支付宝、现金")

        # Multi-advance disbursement ledger: keeps single-advance defaults untouched
        # and reveals structured rows when user explicitly selects multi-advance.
        self._disbursement_label = QLabel("出借明细:")
        self.disbursement_panel = QWidget()
        disb_layout = QVBoxLayout(self.disbursement_panel)
        disb_layout.setContentsMargins(0, 0, 0, 0)

        self.disbursement_table = QTableWidget(0, 4)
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

        basics.addRow("出借方式:", self.disbursement_mode_combo)
        basics.addRow(self._loan_date_label, self.loan_date)
        basics.addRow("借款理由:", self.loan_reason)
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

        amounts.addRow("借款本金(元):", self.principal)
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
        amounts.addRow("还款情况:", repayment_layout)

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
        repayment_form.addRow("剩余未还本金(元):", self.remaining_principal)
        repayment_panel_layout.addLayout(repayment_form)

        self.repayment_table = QTableWidget(0, 4)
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

        self.repayment_panel.setVisible(False)
        amounts.addRow("还款明细:", self.repayment_panel)

        # --- 三、催款情况（选填） -------------------------------------------
        demand = _section(root, "三、催款情况（选填）")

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

        # --- 四、建议管辖法院 ------------------------------------------------
        court = _section(root, "四、建议管辖法院")

        self.court_name = QLineEdit()
        self.court_name.setPlaceholderText("如: 广州市天河区人民法院")
        court.addRow("建议管辖法院:", self.court_name)

        self.setLayout(_wrap_in_scroll(root))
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

    # ------------------------------------------------------------------ #
    # Disbursement mode & multi-advance ledger helpers
    # ------------------------------------------------------------------ #

    def get_disbursement_mode(self):
        """Return ``'single'`` or ``'multiple'``."""
        return self.disbursement_mode_combo.currentData() or LOAN_DISBURSEMENT_SINGLE

    def set_disbursement_mode(self, mode):
        index = self.disbursement_mode_combo.findData(mode)
        self.disbursement_mode_combo.setCurrentIndex(index if index >= 0 else 0)

    def add_disbursement_row(self, date="", amount="", method="", voucher=""):
        """Append one disbursement record; used by the page and tests."""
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
    # Shared eligibility evaluation & hints
    # ------------------------------------------------------------------ #

    def evaluate_current(self, *, require_required_fields=False, require_court=False):
        return evaluate_loan_eligibility(
            disbursement_mode=self.get_disbursement_mode(),
            loan_date=self.loan_date.text(),
            loan_reason=self.loan_reason.text(),
            principal_amount=self.principal.text(),
            payment_method=self.payment_method.text(),
            disbursement_records=self.get_disbursement_rows(),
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

    def _repayment_issue(self):
        return loan_repayment_issue(
            self.get_has_repayment(),
            self.get_repayment_rows(),
            self.remaining_principal.text(),
            self.principal.text(),
        )

    def _sync_all_hints(self):
        self._update_disbursement_panel_ui()
        self.repayment_panel.setVisible(self.get_has_repayment() is True)

        disb_issue = self._disbursement_issue()
        rep_issue = self._repayment_issue()
        cond_issue = self._conditional_issue()
        elig = self.evaluate_current(require_required_fields=False, require_court=False)

        if self.get_disbursement_mode() == LOAN_DISBURSEMENT_MULTIPLE:
            _set_status(self.disbursement_hint, disb_issue or elig.warning)
        else:
            _set_status(self.disbursement_hint, "")
        _set_status(self.repayment_hint, rep_issue)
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

    def validatePage(self):
        self._sync_all_hints()
        cond_elig = self.evaluate_current(
            require_required_fields=False,
            require_court=False,
        )
        if not cond_elig.eligible:
            focus_map = {
                "disbursement_mode": self.disbursement_mode_combo,
                "disbursement_table": self.disbursement_table,
                "principal": self.principal,
                "remaining_principal": self.remaining_principal,
                "repayment_table": self.repayment_table,
                "has_repayment": self.repayment_group.checkedButton() or self.repayment_unknown,
                "demand_date": self.demand_date,
            }
            if cond_elig.focus_key in ("disbursement_table", "disbursement_mode", "principal"):
                _set_status(self.disbursement_hint, cond_elig.reason)
            elif cond_elig.focus_key in ("remaining_principal", "repayment_table", "has_repayment"):
                _set_status(self.repayment_hint, cond_elig.reason)
            else:
                _set_status(self.cond_hint, cond_elig.reason)
            target = focus_map.get(cond_elig.focus_key)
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
