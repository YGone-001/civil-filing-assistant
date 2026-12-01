# File: views/pages/loan.py
# Purpose: Private-lending claim page (rate validation, IOU and repayment tri-state).
# Encoding: UTF-8
"""Private-lending claim page: interest-rate validation through the shared
Decimal contract, IOU and repayment confirmations, and optional demand pairing."""

from PySide6.QtWidgets import (
    QButtonGroup,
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
from models.calculations import validate_rate_text
from models.case_model import loan_repayment_issue
from models.validation import ValidationStatus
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

class LoanClaimPage(_TitledPage):
    def __init__(self):
        super().__init__()
        self.set_page_title("填写案情与请求（民间借贷）")

        root = QVBoxLayout()

        # --- 一、借款基本事实 -------------------------------------------------
        basics = _section(root, "一、借款基本事实")

        self.loan_date = DateLineEdit(restrict_future=True)
        self.loan_date.setPlaceholderText("格式 YYYY-MM-DD，如 2023-01-01")

        self.loan_reason = QLineEdit()
        self.loan_reason.setPlaceholderText("如: 资金周转 / 装修房屋")

        self.payment_method = QLineEdit()
        self.payment_method.setPlaceholderText("如: 银行转账、微信、支付宝、现金")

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

        basics.addRow("借款发生日期:", self.loan_date)
        basics.addRow("借款理由:", self.loan_reason)
        basics.addRow("交付方式:", self.payment_method)
        basics.addRow("是否有借条:", iou_layout)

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

        # Register fields
        self.registerField("loan_date*", self.loan_date)
        self.registerField("loan_reason*", self.loan_reason)
        self.registerField("principal*", self.principal)
        self.registerField("remaining_principal", self.remaining_principal)
        self.registerField("payment_method*", self.payment_method)
        self.registerField("rate", self.rate)
        self.registerField("start_date", self.start_date)
        # Demand information is optional (a plaintiff may never have demanded
        # repayment), so these are registered without the mandatory "*" marker.
        # A partial record is handled by isComplete() below.
        self.registerField("demand_date", self.demand_date)
        self.registerField("demand_method", self.demand_method)
        self.registerField("court_name*", self.court_name)

        # Keep the Next-button state in sync with the conditional requirement.
        self.demand_date.textChanged.connect(lambda *_: self._refresh_conditional())
        self.demand_method.textChanged.connect(lambda *_: self._refresh_conditional())
        self.repayment_group.idToggled.connect(self._refresh_repayment)
        self.repayment_table.itemChanged.connect(self._refresh_repayment)
        self.remaining_principal.textChanged.connect(self._refresh_repayment)
        self.principal.textChanged.connect(self._refresh_repayment)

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

    def _repayment_issue(self):
        return loan_repayment_issue(
            self.get_has_repayment(),
            self.get_repayment_rows(),
            self.remaining_principal.text(),
            self.principal.text(),
        )

    def _refresh_repayment(self, *_args):
        self.repayment_panel.setVisible(self.get_has_repayment() is True)
        _set_status(self.repayment_hint, self._repayment_issue())
        self.completeChanged.emit()

    def _conditional_issue(self):
        """Demand information must be either fully supplied or fully omitted."""
        date = self.demand_date.text().strip()
        method = self.demand_method.text().strip()
        if bool(date) != bool(method):
            return "催款时间与催款方式需同时填写，或同时留空（未催款的可以不填）。"
        return ""

    def _refresh_conditional(self):
        _set_status(self.cond_hint, self._conditional_issue())
        self.completeChanged.emit()

    def isComplete(self):
        if not super().isComplete():
            return False
        return not self._conditional_issue() and not self._repayment_issue()

    def validatePage(self):
        issue = self._repayment_issue()
        if issue:
            _set_status(self.repayment_hint, issue)
            if self.get_has_repayment() is True and not self.remaining_principal.text().strip():
                self.remaining_principal.setFocus()
            elif self.get_has_repayment() is True:
                self.repayment_table.setFocus()
            else:
                (self.repayment_group.checkedButton() or self.repayment_unknown).setFocus()
            return False
        issue = self._conditional_issue()
        if issue:
            _set_status(self.cond_hint, issue)
            self.demand_date.setFocus()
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
