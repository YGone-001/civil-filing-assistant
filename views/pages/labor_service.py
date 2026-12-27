# File: views/pages/labor_service.py
# Purpose: Personal labor-service dispute claim page (v18 / A7).
# Encoding: UTF-8
"""Claim page for personal labor-service compensation disputes (``labor_service``)."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QRadioButton,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from models.constants import (
    LABOR_SERVICE_INTEREST_AGREED,
    LABOR_SERVICE_INTEREST_LABELS,
    LABOR_SERVICE_INTEREST_MODES,
    LABOR_SERVICE_PAYMENT_KEYS,
    MAX_LABOR_SERVICE_PAYMENTS,
    LABOR_SERVICE_PAYMENT_TEXT_LIMITS,
)
from models.labor_service import labor_service_payment_issue, summarize_labor_service_payments
from models.labor_service_eligibility import evaluate_labor_service_eligibility
from views.theme import (
    DANGER_BUTTON,
    ERROR_LABEL,
    INFO_LABEL,
    REMINDER_LABEL,
    SECONDARY_BUTTON,
    SPACING_MD,
    WARNING_LABEL,
)
from views.pages.base import _TitledPage
from views.widgets import configure_lossless_table, collection_has_capacity, checked_collection_records
from views.pages.common import (
    _TwoColumnForm,
    _decimal_validator,
    _section,
    _set_page_form_accessibility,
    _set_status,
    _wrap_in_scroll,
)


def _compact_combo():
    combo = QComboBox()
    combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    combo.setMinimumContentsLength(12)
    return combo


def _build_tri_state_radios(group_widget, texts):
    """Build ``(button_group, yes_btn, no_btn, unknown_btn, row_widget)``."""
    row = QWidget()
    layout = QHBoxLayout(row)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(SPACING_MD)
    group = QButtonGroup(group_widget)
    yes_btn = QRadioButton(texts[0])
    no_btn = QRadioButton(texts[1])
    unknown_btn = QRadioButton(texts[2])
    unknown_btn.setChecked(True)
    for btn in (yes_btn, no_btn, unknown_btn):
        group.addButton(btn)
        layout.addWidget(btn)
    layout.addStretch(1)
    return group, yes_btn, no_btn, unknown_btn, row


def _read_tri_state(yes_btn, no_btn):
    if yes_btn.isChecked():
        return True
    if no_btn.isChecked():
        return False
    return None


class LaborServiceClaimPage(_TitledPage):
    """Claim input page for personal labor-service disputes (non-labor-relation)."""

    def __init__(self):
        super().__init__()
        self.set_page_title("劳务合同纠纷 — 案情与诉讼请求")

        root = QVBoxLayout()

        # --- 一、前置适用边界确认 ---------------------------------------------
        boundary = _section(root, "一、前置适用边界确认（必选）")

        scope_note = QLabel(
            "本案由仅适用于自然人（个人）提供劳务者追索已到期未付劳务报酬或已结算欠款。"
            "若属于公司用工劳动关系，请改选“劳动报酬/工资追索”；"
            "提供劳务期间人身损害赔偿或建设工程包工包料造价争议不在本模板支持范围内。"
        )
        scope_note.setObjectName(INFO_LABEL)
        scope_note.setWordWrap(True)
        boundary.addRow(scope_note)

        (
            self.not_labor_group,
            self.not_labor_yes,
            self.not_labor_no,
            self.not_labor_unknown,
            not_labor_row,
        ) = _build_tri_state_radios(
            self,
            ("是，属个人提供劳务", "否，属用人单位劳动关系", "未确认"),
        )
        boundary.addFullRow("是否非用人单位劳动关系*:", not_labor_row)

        (
            self.no_injury_group,
            self.no_injury_yes,
            self.no_injury_no,
            self.no_injury_unknown,
            no_injury_row,
        ) = _build_tri_state_radios(
            self,
            ("不含人身损害赔偿", "含受伤人身损害赔偿", "未确认"),
        )
        boundary.addFullRow("是否不含人身损害赔偿*:", no_injury_row)

        (
            self.no_construction_group,
            self.no_construction_yes,
            self.no_construction_no,
            self.no_construction_unknown,
            no_construction_row,
        ) = _build_tri_state_radios(
            self,
            ("不涉工程包工造价", "涉工程施工/造价鉴定", "未确认"),
        )
        boundary.addFullRow("是否不涉建设工程造价*:", no_construction_row)

        self.eligibility_label = QLabel("")
        self.eligibility_label.setObjectName(WARNING_LABEL)
        self.eligibility_label.setWordWrap(True)
        self.eligibility_label.setVisible(False)
        boundary.addRow(self.eligibility_label)

        # --- 二、劳务基本事实与欠款总额 -----------------------------------------
        facts = _section(root, "二、劳务履行与结算事实")

        self.work_content = QLineEdit()
        self.work_content.setPlaceholderText("如: 室内木工清工 / 仓库货物装卸 / 家庭保洁")

        self.work_location = QLineEdit()
        self.work_location.setPlaceholderText("选填，如: XX市XX区XX工地/门店")

        self.work_period = QLineEdit()
        self.work_period.setPlaceholderText("如: 2025年3月1日至2025年5月20日")

        self.pay_standard = QLineEdit()
        self.pay_standard.setPlaceholderText("如: 每日350元，按工期结算 / 包清工总价18000元")

        self.agreed_total = QLineEdit()
        _decimal_validator(self.agreed_total)
        self.agreed_total.setPlaceholderText("选填，应得总报酬（元），仅作人工核对参考")

        self.unpaid_amount = QLineEdit()
        _decimal_validator(self.unpaid_amount)
        self.unpaid_amount.setPlaceholderText("必填，人工核对确认后的尚欠未付劳务费总额（元）")

        (
            self.settlement_group,
            self.settlement_yes,
            self.settlement_no,
            self.settlement_unknown,
            settlement_row,
        ) = _build_tri_state_radios(
            self,
            ("有书面结算单/欠条", "无书面结算（有派工/谈薪记录）", "未确认"),
        )

        self._settlement_date_label = QLabel("结算/欠条日期:")
        self.settlement_date = QLineEdit()
        self.settlement_date.setPlaceholderText("格式 YYYY-MM-DD，有书面结算单/欠条时填写")

        self.demand_record = QTextEdit()
        self.demand_record.setMaximumHeight(64)
        self.demand_record.setPlaceholderText("选填，如: 2025年6月以来多次微信及电话催讨未果")

        facts.addRow("提供劳务内容*:", self.work_content)
        facts.addRow("劳务地点（选填）:", self.work_location)
        facts.addRow("提供劳务期间*:", self.work_period)
        facts.addRow("计酬标准*:", self.pay_standard)
        facts.addRow("应得报酬总额（元）:", self.agreed_total)
        facts.addRow("尚欠未付金额（元）*:", self.unpaid_amount)
        facts.addFullRow("结算/欠条情况*:", settlement_row)
        facts.addFullRow(self._settlement_date_label, self.settlement_date)
        facts.addFullRow("催讨经过（选填）:", self.demand_record)

        # --- 三、部分已付劳务费明细（可选，不自动扣减尚欠金额） ---------------------
        payments = _section(root, "三、已付劳务费核对")

        (
            self.partial_group,
            self.partial_yes,
            self.partial_no,
            self.partial_unknown,
            partial_row,
        ) = _build_tri_state_radios(
            self,
            ("曾收到部分付款", "从未收到付款", "未确认"),
        )
        payments.addFullRow("是否曾收到部分付款*:", partial_row)

        self.payment_panel = QWidget()
        pay_layout = QVBoxLayout(self.payment_panel)
        pay_layout.setContentsMargins(0, 0, 0, 0)

        self.payment_table = QTableWidget(0, 4)
        configure_lossless_table(self.payment_table, [LABOR_SERVICE_PAYMENT_TEXT_LIMITS[key] for key in LABOR_SERVICE_PAYMENT_KEYS])
        self.payment_table.setHorizontalHeaderLabels(
            ["付款日期", "已付金额(元)", "支付方式", "备注"]
        )
        self.payment_table.verticalHeader().setDefaultSectionSize(32)
        self.payment_table.setMinimumHeight(120)
        self.payment_table.setAlternatingRowColors(True)
        self.payment_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.payment_table.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.ResizeMode.ResizeToContents
        )
        self.payment_table.horizontalHeader().setSectionResizeMode(
            1, QHeaderView.ResizeMode.ResizeToContents
        )
        self.payment_table.horizontalHeader().setSectionResizeMode(
            2, QHeaderView.ResizeMode.Stretch
        )
        self.payment_table.horizontalHeader().setSectionResizeMode(
            3, QHeaderView.ResizeMode.Stretch
        )
        self.payment_table.setAccessibleName("已付劳务费明细表")
        pay_layout.addWidget(self.payment_table)

        pay_btns = QHBoxLayout()
        self.add_payment_btn = QPushButton("添加已付记录")
        self.add_payment_btn.setObjectName(SECONDARY_BUTTON)
        self.add_payment_btn.clicked.connect(lambda: self.add_payment_row())
        self.remove_payment_btn = QPushButton("删除选中记录")
        self.remove_payment_btn.setObjectName(DANGER_BUTTON)
        self.remove_payment_btn.clicked.connect(lambda: self.remove_selected_payment_rows())
        pay_btns.addWidget(self.add_payment_btn)
        pay_btns.addWidget(self.remove_payment_btn)
        pay_btns.addStretch(1)
        pay_layout.addLayout(pay_btns)

        self.payment_summary_label = QLabel("")
        self.payment_summary_label.setObjectName(REMINDER_LABEL)
        self.payment_summary_label.setWordWrap(True)
        self.payment_summary_label.setVisible(False)
        pay_layout.addWidget(self.payment_summary_label)

        self.payment_hint = QLabel("")
        self.payment_hint.setObjectName(WARNING_LABEL)
        self.payment_hint.setWordWrap(True)
        self.payment_hint.setVisible(False)
        pay_layout.addWidget(self.payment_hint)

        payments.addRow(self.payment_panel)
        self.payment_panel.setVisible(False)

        # --- 四、逾期付款利息主张（可选） -----------------------------------------
        interest_box = _section(root, "四、逾期付款利息（可选）")

        self.ls_interest_mode_combo = _compact_combo()
        for mode in LABOR_SERVICE_INTEREST_MODES:
            self.ls_interest_mode_combo.addItem(LABOR_SERVICE_INTEREST_LABELS[mode], mode)
        self.ls_interest_mode_combo.setAccessibleName("逾期利息主张方式")
        interest_box.addFullRow("逾期利息方式:", self.ls_interest_mode_combo)

        self._interest_start_label = QLabel("利息起算日期:")
        self.interest_start_date = QLineEdit()
        self.interest_start_date.setPlaceholderText("格式 YYYY-MM-DD")

        self._interest_rate_label = QLabel("约定年利率(%):")
        self.interest_rate = QLineEdit()
        _decimal_validator(self.interest_rate)
        self.interest_rate.setPlaceholderText("如: 3.45")

        self.interest_agreed_widget = QWidget()
        agreed_grid = _TwoColumnForm(self.interest_agreed_widget)
        agreed_grid.addRow(self._interest_start_label, self.interest_start_date)
        agreed_grid.addRow(self._interest_rate_label, self.interest_rate)
        self.interest_agreed_widget.setVisible(False)
        interest_box.addRow(self.interest_agreed_widget)

        # --- 五、补充内容与受诉法院 ---------------------------------------------
        extra_box = _section(root, "五、补充内容与受诉法院（可选补充，受诉法院必填）")

        self.extra_claims = QTextEdit()
        self.extra_claims.setMaximumHeight(68)
        self.extra_claims.setPlaceholderText("选填，每行一项补充诉讼请求")

        self.extra_facts = QTextEdit()
        self.extra_facts.setMaximumHeight(68)
        self.extra_facts.setPlaceholderText("选填，补充事实与理由")

        self.court_name = QLineEdit()
        self.court_name.setPlaceholderText("被告住所地或劳务履行地基层人民法院")

        extra_box.addFullRow("补充诉讼请求:", self.extra_claims)
        extra_box.addFullRow("补充事实与理由:", self.extra_facts)
        extra_box.addFullRow("受诉人民法院*:", self.court_name)

        self.examples_btn = QPushButton("范例参考")
        self.examples_btn.setObjectName(SECONDARY_BUTTON)
        self.examples_btn.setAccessibleName("查看劳务合同纠纷事实理由范例")
        self.examples_btn.clicked.connect(self._open_examples)
        btn_row = QHBoxLayout()
        btn_row.addWidget(self.examples_btn)
        btn_row.addStretch(1)
        extra_box.addRow(btn_row)

        self.cond_hint = QLabel("")
        self.cond_hint.setObjectName(ERROR_LABEL)
        self.cond_hint.setWordWrap(True)
        self.cond_hint.setVisible(False)
        root.addWidget(self.cond_hint)

        self.setLayout(_wrap_in_scroll(root, section_navigation=True))
        _set_page_form_accessibility(self)

        # Register wizard fields matching TEXT_FIELDS["labor_service"].
        self.registerField("ls_work_content*", self.work_content)
        self.registerField("ls_work_location", self.work_location)
        self.registerField("ls_work_period*", self.work_period)
        self.registerField("ls_pay_standard*", self.pay_standard)
        self.registerField("ls_agreed_total", self.agreed_total)
        self.registerField("ls_unpaid_amount*", self.unpaid_amount)
        self.registerField("ls_settlement_date", self.settlement_date)
        self.registerField("ls_demand_record", self.demand_record, "plainText")
        self.registerField("ls_interest_start_date", self.interest_start_date)
        self.registerField("ls_interest_rate", self.interest_rate)
        self.registerField("ls_extra_claims", self.extra_claims, "plainText")
        self.registerField("ls_extra_facts", self.extra_facts, "plainText")
        self.registerField("ls_court_name*", self.court_name)

        # Wire change notifications
        for group in (
            self.not_labor_group,
            self.no_injury_group,
            self.no_construction_group,
            self.settlement_group,
            self.partial_group,
        ):
            group.buttonToggled.connect(lambda *_: self._refresh_conditional())
        self.ls_interest_mode_combo.currentIndexChanged.connect(
            lambda *_: self._refresh_conditional()
        )
        for line_edit in (
            self.work_content,
            self.work_period,
            self.pay_standard,
            self.agreed_total,
            self.unpaid_amount,
            self.settlement_date,
            self.interest_start_date,
            self.interest_rate,
            self.court_name,
        ):
            line_edit.textChanged.connect(lambda *_: self._refresh_conditional())
        self.payment_table.itemChanged.connect(lambda *_: self._refresh_conditional())

        self._refresh_conditional()

    def _open_examples(self):
        from views.facts_examples_dialog import FactsExamplesDialog

        dlg = FactsExamplesDialog("labor_service", self)
        dlg.exec()
        dlg.deleteLater()

    # ------------------------------------------------------------------ #
    # Getters & table accessors (shared by draft_io and model_builder)
    # ------------------------------------------------------------------ #

    def get_is_not_labor_relation(self):
        return _read_tri_state(self.not_labor_yes, self.not_labor_no)

    def get_no_personal_injury(self):
        return _read_tri_state(self.no_injury_yes, self.no_injury_no)

    def get_no_construction_project(self):
        return _read_tri_state(self.no_construction_yes, self.no_construction_no)

    def get_has_settlement_doc(self):
        return _read_tri_state(self.settlement_yes, self.settlement_no)

    def get_has_partial_payment(self):
        return _read_tri_state(self.partial_yes, self.partial_no)

    def get_ls_interest_mode(self):
        data = self.ls_interest_mode_combo.currentData()
        return data if data in LABOR_SERVICE_INTEREST_MODES else LABOR_SERVICE_INTEREST_MODES[0]

    def add_payment_row(self, date="", amount="", method="", note=""):
        if not collection_has_capacity(self, self.payment_table.rowCount(), MAX_LABOR_SERVICE_PAYMENTS, "已付记录"):
            return
        row = self.payment_table.rowCount()
        self.payment_table.insertRow(row)
        self.payment_table.blockSignals(True)
        try:
            for col, val in enumerate((date, amount, method, note)):
                self.payment_table.setItem(row, col, QTableWidgetItem(str(val or "")))
        finally:
            self.payment_table.blockSignals(False)
        self._refresh_conditional()

    def remove_selected_payment_rows(self):
        rows = sorted(
            {index.row() for index in self.payment_table.selectedIndexes()},
            reverse=True,
        )
        for row in rows:
            self.payment_table.removeRow(row)
        self._refresh_conditional()

    def get_payment_rows(self):
        rows = []
        for row in range(self.payment_table.rowCount()):
            values = [
                (
                    self.payment_table.item(row, col).text().strip()
                    if self.payment_table.item(row, col) is not None
                    else ""
                )
                for col in range(4)
            ]
            record = dict(zip(LABOR_SERVICE_PAYMENT_KEYS, values))
            if any(record.values()):
                rows.append(record)
        return rows

    def set_payment_rows(self, records):
        records = checked_collection_records(records, MAX_LABOR_SERVICE_PAYMENTS,
                                             LABOR_SERVICE_PAYMENT_TEXT_LIMITS, "已付记录")
        self.payment_table.blockSignals(True)
        try:
            self.payment_table.setRowCount(0)
            for record in records or []:
                row = self.payment_table.rowCount()
                self.payment_table.insertRow(row)
                for col, key in enumerate(LABOR_SERVICE_PAYMENT_KEYS):
                    self.payment_table.setItem(
                        row,
                        col,
                        QTableWidgetItem(str(record.get(key, "") or "")),
                    )
        finally:
            self.payment_table.blockSignals(False)
        self._refresh_conditional()

    def has_user_payment_rows(self):
        return bool(self.get_payment_rows())

    # ------------------------------------------------------------------ #
    # Shared eligibility sync & completeness gates
    # ------------------------------------------------------------------ #

    def _plaintiff_is_company(self):
        wizard = self.wizard()
        if wizard is None:
            return False
        return any(
            card["is_company"].isChecked()
            for card in wizard.party_page.plaintiff_widgets
        )

    def evaluate_current(self, *, require_required_fields=False, require_court=False):
        return evaluate_labor_service_eligibility(
            plaintiff_is_company=self._plaintiff_is_company(),
            is_not_labor_relation=self.get_is_not_labor_relation(),
            no_personal_injury=self.get_no_personal_injury(),
            no_construction_project=self.get_no_construction_project(),
            has_settlement_doc=self.get_has_settlement_doc(),
            has_partial_payment=self.get_has_partial_payment(),
            ls_interest_mode=self.get_ls_interest_mode(),
            work_content=self.work_content.text(),
            work_period=self.work_period.text(),
            pay_standard=self.pay_standard.text(),
            agreed_total=self.agreed_total.text(),
            unpaid_amount=self.unpaid_amount.text(),
            payment_records=self.get_payment_rows(),
            interest_start_date=self.interest_start_date.text(),
            interest_rate=self.interest_rate.text(),
            court_name=self.court_name.text(),
            require_required_fields=require_required_fields,
            require_court=require_court,
        )

    def _refresh_conditional(self):
        has_settlement = self.get_has_settlement_doc() is True
        self._settlement_date_label.setVisible(has_settlement)
        self.settlement_date.setVisible(has_settlement)

        partial = self.get_has_partial_payment() is True
        self.payment_panel.setVisible(partial)
        if partial:
            records, paid_total, err = summarize_labor_service_payments(
                self.get_payment_rows()
            )
            if not err and paid_total is not None and records:
                _set_status(
                    self.payment_summary_label,
                    f"已填 {len(records)} 条付款明细合计 {paid_total} 元（仅供核对，系统不自动改写尚欠金额）。",
                )
            else:
                _set_status(self.payment_summary_label, "")
            issue = labor_service_payment_issue(
                True,
                payment_records=self.get_payment_rows(),
                unpaid_amount=self.unpaid_amount.text(),
                agreed_total=self.agreed_total.text(),
            )
            _set_status(self.payment_hint, issue if self.unpaid_amount.text().strip() else "")
        else:
            _set_status(self.payment_summary_label, "")
            _set_status(self.payment_hint, "")

        is_agreed_interest = self.get_ls_interest_mode() == LABOR_SERVICE_INTEREST_AGREED
        self.interest_agreed_widget.setVisible(is_agreed_interest)

        elig = self.evaluate_current(
            require_required_fields=False, require_court=False
        )
        if not elig.eligible:
            _set_status(self.eligibility_label, elig.reason)
        elif elig.warnings:
            _set_status(self.eligibility_label, "\n".join(elig.warnings))
        else:
            _set_status(self.eligibility_label, "")

        _set_status(self.cond_hint, "")
        self.completeChanged.emit()

    def initializePage(self):
        super().initializePage()
        self._refresh_conditional()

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
            "not_labor": self.not_labor_group.checkedButton() or self.not_labor_unknown,
            "no_injury": self.no_injury_group.checkedButton() or self.no_injury_unknown,
            "no_construction": self.no_construction_group.checkedButton() or self.no_construction_unknown,
            "settlement": self.settlement_group.checkedButton() or self.settlement_unknown,
            "partial_payment": self.partial_group.checkedButton() or self.partial_unknown,
            "payment_table": self.payment_table,
            "unpaid_amount": self.unpaid_amount,
            "agreed_total": self.agreed_total,
            "ls_interest_mode": self.ls_interest_mode_combo,
            "interest_start_date": self.interest_start_date,
            "interest_rate": self.interest_rate,
            "work_content": self.work_content,
            "work_period": self.work_period,
            "pay_standard": self.pay_standard,
            "court_name": self.court_name,
        }
        return focus_map.get(focus_key)

    def validatePage(self):
        self._refresh_conditional()
        elig = self.evaluate_current(
            require_required_fields=False,
            require_court=False,
        )
        if not elig.eligible:
            _set_status(self.cond_hint, elig.reason)
            target = self._widget_for_focus_key(elig.focus_key)
            if target is not None:
                target.setFocus()
            return False
        return True
