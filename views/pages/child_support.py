# File: views/pages/child_support.py
# Purpose: Independent child-support arrears claim page (registered divorce
#          agreement, minor plaintiff, statutory representative, fail-closed gates).
# Encoding: UTF-8
"""Independent child-support claim page (抚养费纠纷).

Scoped strictly to post-divorce-registration arrears owed for a single minor
child under a registered divorce agreement, represented by one confirmed
statutory representative. One shared evaluator (:mod:`utils.child_support_security`)
drives the on-page guidance, ``isComplete()``, and the presenter export gate.
"""

from decimal import Decimal
from PySide6.QtCore import QRegularExpression
from PySide6.QtGui import QRegularExpressionValidator
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from drafts.schema import MAX_REPAYMENT_ROWS
from models.calculations import CalculationError, format_money, parse_decimal, quantize_money
from models.case_model import (
    SERVICE_ADDRESS_SOURCE_LABELS,
    SERVICE_ADDRESS_SOURCES,
    STATUTORY_REP_TEXT_LIMITS,
)
from utils.child_support_security import (
    ENFORCEMENT_BASIS_LABELS,
    ENFORCEMENT_BASIS_TYPES,
    evaluate_child_support_eligibility,
)
from views import dialogs
from views.pages.base import _TitledPage
from views.pages.common import (
    _PHONE_INPUT_PATTERN,
    _decimal_validator,
    _section,
    _set_page_form_accessibility,
    _set_status,
    _wrap_in_scroll,
    add_facts_examples_button,
    add_supplement_section,
)
from views.theme import (
    DANGER_BUTTON,
    INFO_LABEL,
    REMINDER_LABEL,
    SECONDARY_BUTTON,
    WARNING_LABEL,
)
from views.widgets import DateLineEdit


class ChildSupportClaimPage(_TitledPage):
    def __init__(self):
        super().__init__()
        self.set_page_title("填写案情与请求（抚养费纠纷）")

        root = QVBoxLayout()

        self.scope_notice = QLabel(
            "【适用范围提示】当前「抚养费纠纷」适用于父母已办理离婚登记后，"
            "单名未满 18 周岁未成年子女通过一名经确认的法定代理人，依据离婚协议追索已到期未付抚养费。"
            "已有法院民事判决书、调解书或赋予强制执行效力的公证债权文书时，应核对申请强制执行；"
            "首次确定标准、变更标准、婚内请求或成年子女情形暂不在本路径支持范围内。"
        )
        self.scope_notice.setObjectName(REMINDER_LABEL)
        self.scope_notice.setWordWrap(True)
        root.addWidget(self.scope_notice)

        # --- 一、离婚登记与执行依据核对 -------------------------------------
        gate_sec = _section(root, "一、离婚登记与执行依据核对")

        self.divorce_reg_group = QButtonGroup(self)
        self.divorce_reg_yes = QRadioButton("已办理离婚登记")
        self.divorce_reg_no = QRadioButton("未办理离婚登记")
        self.divorce_reg_unknown = QRadioButton("未确认")
        reg_layout = QHBoxLayout()
        for button, ident in (
            (self.divorce_reg_yes, 1),
            (self.divorce_reg_no, 0),
            (self.divorce_reg_unknown, 2),
        ):
            self.divorce_reg_group.addButton(button, ident)
            reg_layout.addWidget(button)
        self.divorce_reg_unknown.setChecked(True)

        self.divorce_reg_date = DateLineEdit(restrict_future=True)
        self.divorce_reg_date.setPlaceholderText("格式 YYYY-MM-DD，如 2023-10-15")

        self.agreement_date = DateLineEdit(restrict_future=True)
        self.agreement_date.setPlaceholderText("格式 YYYY-MM-DD（选填，如与登记日相同可不填或同填）")

        self.enforcement_basis_combo = QComboBox()
        self.enforcement_basis_combo.setAccessibleName("文书来源与执行依据")
        self.enforcement_basis_combo.setAccessibleDescription(
            "区分仅持有民政局离婚证及离婚协议，或已有法院调解/判决/公证执行文书"
        )
        self.enforcement_basis_combo.addItem("— 请选择文书来源 —", None)
        for value in ENFORCEMENT_BASIS_TYPES:
            self.enforcement_basis_combo.addItem(ENFORCEMENT_BASIS_LABELS[value], value)

        self.eligibility_hint = QLabel("")
        self.eligibility_hint.setObjectName(WARNING_LABEL)
        self.eligibility_hint.setWordWrap(True)
        self.eligibility_hint.setVisible(False)

        self.procedure_warning = QLabel("")
        self.procedure_warning.setObjectName(REMINDER_LABEL)
        self.procedure_warning.setWordWrap(True)
        self.procedure_warning.setVisible(False)

        gate_sec.addRow("是否已办理离婚登记:", reg_layout)
        gate_sec.addRow("离婚登记日期:", self.divorce_reg_date)
        gate_sec.addRow("离婚协议签署日期:", self.agreement_date)
        gate_sec.addRow("文书来源核对:", self.enforcement_basis_combo)
        gate_sec.addRow("", self.eligibility_hint)
        gate_sec.addRow("", self.procedure_warning)

        # --- 二、法定代理人信息（绑定未成年原告） ---------------------------
        rep_sec = _section(root, "二、法定代理人信息（代未成年原告提起诉讼）")

        self.rep_name = QLineEdit()
        self.rep_name.setMaxLength(STATUTORY_REP_TEXT_LIMITS["name"])
        self.rep_name.setPlaceholderText("如：李某甲（法定代理人姓名）")

        self.rep_relation = QLineEdit()
        self.rep_relation.setMaxLength(STATUTORY_REP_TEXT_LIMITS["relation"])
        self.rep_relation.setPlaceholderText("如：母亲 / 父亲 / 其他监护人")

        self.rep_qualification = QLineEdit()
        self.rep_qualification.setMaxLength(STATUTORY_REP_TEXT_LIMITS["qualification_basis"])
        self.rep_qualification.setPlaceholderText("如：离婚协议约定子女由其直接抚养")

        self.rep_gender = QComboBox()
        self.rep_gender.addItems(["", "男", "女"])

        self.rep_birth_date = DateLineEdit(restrict_future=True)
        self.rep_birth_date.setPlaceholderText("格式 YYYY-MM-DD（选填）")

        self.rep_ethnicity = QLineEdit()
        self.rep_ethnicity.setMaxLength(STATUTORY_REP_TEXT_LIMITS["ethnicity"])
        self.rep_ethnicity.setPlaceholderText("如：汉（选填）")

        self.rep_id_type = QLineEdit()
        self.rep_id_type.setMaxLength(STATUTORY_REP_TEXT_LIMITS["id_type"])
        self.rep_id_type.setPlaceholderText("默认居民身份证（选填）")

        self.rep_id_number = QLineEdit()
        self.rep_id_number.setMaxLength(STATUTORY_REP_TEXT_LIMITS["id_number"])
        self.rep_id_number.setPlaceholderText("法定代理人证件号码")

        self.rep_phone = QLineEdit()
        self.rep_phone.setMaxLength(STATUTORY_REP_TEXT_LIMITS["phone"])
        self.rep_phone.setValidator(QRegularExpressionValidator(QRegularExpression(_PHONE_INPUT_PATTERN)))
        self.rep_phone.setPlaceholderText("法定代理人联系电话")

        self.rep_address = QLineEdit()
        self.rep_address.setMaxLength(STATUTORY_REP_TEXT_LIMITS["address"])
        self.rep_address.setPlaceholderText("法定代理人送达地址/住址")

        self.rep_service_address_source = QComboBox()
        for value in SERVICE_ADDRESS_SOURCES:
            self.rep_service_address_source.addItem(SERVICE_ADDRESS_SOURCE_LABELS[value], value)
        unconfirmed_idx = self.rep_service_address_source.findData("unconfirmed")
        if unconfirmed_idx >= 0:
            self.rep_service_address_source.setCurrentIndex(unconfirmed_idx)

        self.rep_confirmed = QCheckBox(
            "本人确认上述人员具备代未成年原告提起本案诉讼的法定代理资格"
        )

        rep_sec.addRow("法定代理人姓名:", self.rep_name)
        rep_sec.addRow("与未成年原告关系:", self.rep_relation)
        rep_sec.addRow("代理资格依据:", self.rep_qualification)
        rep_sec.addRow("法定代理人性别:", self.rep_gender)
        rep_sec.addRow("法定代理人出生日期:", self.rep_birth_date)
        rep_sec.addRow("法定代理人民族:", self.rep_ethnicity)
        rep_sec.addRow("证件类型:", self.rep_id_type)
        rep_sec.addRow("证件号码:", self.rep_id_number)
        rep_sec.addRow("联系电话:", self.rep_phone)
        rep_sec.addRow("送达地址:", self.rep_address)
        rep_sec.addRow("送达地址来源:", self.rep_service_address_source)
        rep_sec.addRow("", self.rep_confirmed)

        # --- 三、离婚协议约定与欠付明细 -------------------------------------
        arrears_sec = _section(root, "三、离婚协议约定与欠付明细")

        self.agreed_payment_rule = QPlainTextEdit()
        self.agreed_payment_rule.setMaximumHeight(80)
        self.agreed_payment_rule.setPlaceholderText(
            "如：离婚协议约定被告每月20日前支付抚养费人民币2000元，至子女年满18周岁止。"
        )

        self.arrears_period = QLineEdit()
        self.arrears_period.setPlaceholderText("如：2024年1月至2025年10月")

        self.payment_table = QTableWidget(0, 4)
        self.payment_table.setHorizontalHeaderLabels(
            ["付款日期", "实付金额(元)", "支付方式", "备注"]
        )
        self.payment_table.verticalHeader().setDefaultSectionSize(32)
        self.payment_table.setAlternatingRowColors(True)
        self.payment_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.payment_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.payment_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.payment_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.payment_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.payment_table.setAccessibleName("抚养费实付记录表格")
        self.payment_table.setAccessibleDescription("逐笔登记已支付的抚养费日期、金额、支付方式与备注")

        payment_btns = QHBoxLayout()
        self.add_payment_btn = QPushButton("添加实付记录")
        self.add_payment_btn.setObjectName(SECONDARY_BUTTON)
        self.add_payment_btn.clicked.connect(lambda: self._on_add_payment_row())
        self.remove_payment_btn = QPushButton("删除选中记录")
        self.remove_payment_btn.setObjectName(DANGER_BUTTON)
        self.remove_payment_btn.clicked.connect(lambda: self.remove_selected_payment_rows())
        payment_btns.addWidget(self.add_payment_btn)
        payment_btns.addWidget(self.remove_payment_btn)
        payment_btns.addStretch(1)

        payment_panel = QWidget()
        payment_panel_layout = QVBoxLayout(payment_panel)
        payment_panel_layout.setContentsMargins(0, 0, 0, 0)
        payment_panel_layout.addWidget(self.payment_table)
        payment_panel_layout.addLayout(payment_btns)

        self.payments_sum_label = QLabel(
            "未填写实付明细；如曾有部分支付，可逐笔登记供人工核对。"
        )
        self.payments_sum_label.setObjectName(INFO_LABEL)
        self.payments_sum_label.setWordWrap(True)

        self.confirmed_balance = QLineEdit()
        _decimal_validator(self.confirmed_balance)
        self.confirmed_balance.setPlaceholderText("请填写经核对确认的已到期未付抚养费余额，单位：元")

        self.demand_record = QPlainTextEdit()
        self.demand_record.setMaximumHeight(80)
        self.demand_record.setPlaceholderText("如：2025年3月多次微信及短信催要，被告仍未支付（选填）。")

        arrears_sec.addRow("协议约定给付标准:", self.agreed_payment_rule)
        arrears_sec.addRow("已到期欠付期间:", self.arrears_period)
        arrears_sec.addRow("已付抚养费明细(选填):", payment_panel)
        arrears_sec.addRow("", self.payments_sum_label)
        arrears_sec.addRow("确认未付抚养费余额(元):", self.confirmed_balance)
        arrears_sec.addRow("催讨情况(选填):", self.demand_record)
        add_facts_examples_button(self, arrears_sec)

        add_supplement_section(self, root, "cs")

        # --- 四、建议管辖法院 -----------------------------------------------
        court_sec = _section(root, "四、建议管辖法院")
        self.court_name = QLineEdit()
        self.court_name.setPlaceholderText("如: 北京市朝阳区人民法院")
        court_sec.addRow("建议管辖法院:", self.court_name)

        self.setLayout(_wrap_in_scroll(root))
        _set_page_form_accessibility(self)

        # Register text fields (without "*" — G1-G5 evaluator governs completeness).
        self.registerField("cs_divorce_reg_date", self.divorce_reg_date)
        self.registerField("cs_agreement_date", self.agreement_date)
        self.registerField("cs_agreed_payment_rule", self.agreed_payment_rule, "plainText")
        self.registerField("cs_arrears_period", self.arrears_period)
        self.registerField("cs_confirmed_balance", self.confirmed_balance)
        self.registerField("cs_demand_record", self.demand_record, "plainText")
        self.registerField("cs_court_name", self.court_name)

        # Live refresh wiring.
        self.divorce_reg_group.idToggled.connect(lambda *_: self._refresh_conditional())
        self.enforcement_basis_combo.currentIndexChanged.connect(lambda *_: self._refresh_conditional())
        self.rep_confirmed.toggled.connect(lambda *_: self._refresh_conditional())
        self.payment_table.itemChanged.connect(lambda *_: self._on_payments_changed())
        for widget in (
            self.divorce_reg_date,
            self.agreement_date,
            self.rep_name,
            self.rep_relation,
            self.rep_qualification,
            self.arrears_period,
            self.confirmed_balance,
            self.court_name,
        ):
            widget.textChanged.connect(lambda *_: self._refresh_conditional())
        self.agreed_payment_rule.textChanged.connect(lambda *_: self._refresh_conditional())
        self._refresh_conditional()

    def initializePage(self):
        """Subscribe idempotently to party-page edits (minor plaintiff age/form)."""
        wizard = self.wizard()
        if wizard is not None and not getattr(self, "_party_form_wired", False):
            self._party_form_wired = True
            wizard.party_page.completeChanged.connect(self._refresh_conditional)
        self._refresh_conditional()

    # ------------------------------------------------------------------ #
    # State accessors & payment ledger
    # ------------------------------------------------------------------ #

    def get_divorce_registered(self):
        return {0: False, 1: True}.get(self.divorce_reg_group.checkedId())

    def get_enforcement_basis(self):
        return self.enforcement_basis_combo.currentData()

    def has_statutory_rep_input(self):
        if self.rep_confirmed.isChecked():
            return True
        if self.rep_gender.currentText().strip():
            return True
        if self.rep_service_address_source.currentData() != "unconfirmed":
            return True
        for edit in (
            self.rep_name,
            self.rep_relation,
            self.rep_qualification,
            self.rep_birth_date,
            self.rep_ethnicity,
            self.rep_id_type,
            self.rep_id_number,
            self.rep_phone,
            self.rep_address,
        ):
            if edit.text().strip():
                return True
        return False

    def get_statutory_rep_data(self, *, for_draft=False):
        if for_draft and not self.has_statutory_rep_input():
            return []
        if not for_draft and not self.rep_name.text().strip():
            return []
        return [
            {
                "plaintiff_index": 0,
                "name": self.rep_name.text().strip(),
                "gender": self.rep_gender.currentText().strip(),
                "birth_date": self.rep_birth_date.text().strip(),
                "ethnicity": self.rep_ethnicity.text().strip(),
                "relation": self.rep_relation.text().strip(),
                "qualification_basis": self.rep_qualification.text().strip(),
                "id_type": self.rep_id_type.text().strip(),
                "id_number": self.rep_id_number.text().strip(),
                "phone": self.rep_phone.text().strip(),
                "address": self.rep_address.text().strip(),
                "service_address_source": self.rep_service_address_source.currentData() or "unconfirmed",
                "confirmed": bool(self.rep_confirmed.isChecked()),
            }
        ]

    def set_statutory_rep_data(self, records):
        record = records[0] if records else {}
        self.rep_name.setText(str(record.get("name", "") or ""))
        self.rep_gender.setCurrentText(str(record.get("gender", "") or ""))
        self.rep_birth_date.setText(str(record.get("birth_date", "") or ""))
        self.rep_ethnicity.setText(str(record.get("ethnicity", "") or ""))
        self.rep_relation.setText(str(record.get("relation", "") or ""))
        self.rep_qualification.setText(str(record.get("qualification_basis", "") or ""))
        self.rep_id_type.setText(str(record.get("id_type", "") or ""))
        self.rep_id_number.setText(str(record.get("id_number", "") or ""))
        self.rep_phone.setText(str(record.get("phone", "") or ""))
        self.rep_address.setText(str(record.get("address", "") or ""))
        src = record.get("service_address_source", "unconfirmed")
        idx = self.rep_service_address_source.findData(src)
        self.rep_service_address_source.setCurrentIndex(idx if idx >= 0 else 0)
        self.rep_confirmed.setChecked(bool(record.get("confirmed", False)))
        self._refresh_conditional()

    def _on_add_payment_row(self):
        if self.payment_table.rowCount() >= MAX_REPAYMENT_ROWS:
            dialogs.warning(
                self,
                "实付记录已达上限",
                f"实付记录最多保存 {MAX_REPAYMENT_ROWS} 条，当前已达上限。",
            )
            return
        self.add_payment_row()

    def add_payment_row(self, date="", amount="", method="", note=""):
        row = self.payment_table.rowCount()
        self.payment_table.insertRow(row)
        for column, value in enumerate((date, amount, method, note)):
            self.payment_table.setItem(row, column, QTableWidgetItem(str(value)))
        self._on_payments_changed()

    def remove_selected_payment_rows(self):
        rows = sorted(
            {index.row() for index in self.payment_table.selectedIndexes()},
            reverse=True,
        )
        for row in rows:
            self.payment_table.removeRow(row)
        self._on_payments_changed()

    def _payment_row_values(self, row):
        values = []
        for column in range(4):
            item = self.payment_table.item(row, column)
            values.append(item.text().strip() if item is not None else "")
        return {
            "date": values[0],
            "amount": values[1],
            "method": values[2],
            "note": values[3],
        }

    def get_payment_rows(self):
        rows = []
        for row in range(self.payment_table.rowCount()):
            record = self._payment_row_values(row)
            if any(record.values()):
                rows.append(record)
        return rows

    def set_payment_rows(self, records):
        self.payment_table.blockSignals(True)
        try:
            self.payment_table.setRowCount(0)
            for record in records or ():
                row = self.payment_table.rowCount()
                self.payment_table.insertRow(row)
                for column, key in enumerate(("date", "amount", "method", "note")):
                    self.payment_table.setItem(
                        row, column, QTableWidgetItem(str(record.get(key, "") or ""))
                    )
        finally:
            self.payment_table.blockSignals(False)
        self._on_payments_changed()

    def _refresh_payment_sum_label(self):
        rows = self.get_payment_rows()
        if not rows:
            self.payments_sum_label.setText(
                "未填写实付明细；如曾有部分支付，可逐笔登记供人工核对。"
            )
            return
        total = Decimal("0")
        valid_count = 0
        for row in rows:
            try:
                val = parse_decimal(row["amount"], "实付金额")
                if val is not None and val > 0:
                    total += quantize_money(val)
                    valid_count += 1
            except CalculationError:
                pass
        if valid_count:
            self.payments_sum_label.setText(
                f"已付明细参考合计：{format_money(total)} 元（仅供人工核对，不会自动覆盖下方确认余额）。"
            )
        else:
            self.payments_sum_label.setText(
                "已登记实付明细行，请填写有效的正数金额以便人工核对。"
            )

    def _on_payments_changed(self):
        self._refresh_payment_sum_label()
        self._refresh_conditional()

    # ------------------------------------------------------------------ #
    # Shared evaluation & Qt wizard completeness
    # ------------------------------------------------------------------ #

    def evaluate_current(self, *, require_court=False):
        wizard = self.wizard()
        plaintiff_count = 1
        plaintiff_is_company = False
        plaintiff_birth_date = ""
        if wizard is not None and hasattr(wizard, "party_page"):
            widgets = wizard.party_page.plaintiff_widgets
            plaintiff_count = len(widgets)
            if widgets:
                plaintiff_is_company = any(w["is_company"].isChecked() for w in widgets)
                plaintiff_birth_date = widgets[0]["birth"].text().strip()
        return evaluate_child_support_eligibility(
            divorce_registered=self.get_divorce_registered(),
            divorce_reg_date=self.divorce_reg_date.text(),
            enforcement_basis=self.get_enforcement_basis(),
            plaintiff_count=plaintiff_count,
            plaintiff_is_company=plaintiff_is_company,
            plaintiff_birth_date=plaintiff_birth_date,
            rep_name=self.rep_name.text(),
            rep_relation=self.rep_relation.text(),
            rep_qualification=self.rep_qualification.text(),
            rep_confirmed=self.rep_confirmed.isChecked(),
            agreed_payment_rule=self.agreed_payment_rule.toPlainText(),
            arrears_period=self.arrears_period.text(),
            payment_rows=self.get_payment_rows(),
            confirmed_balance=self.confirmed_balance.text(),
            court_name=self.court_name.text(),
            require_court=require_court,
        )

    def _destination_issue(self):
        if not self.court_name.text().strip():
            return "请填写建议管辖法院（民事起诉状需要载明受诉法院）。"
        return ""

    def _conditional_issue(self):
        eligibility = self.evaluate_current(require_court=False)
        if not eligibility.eligible:
            return eligibility.reason
        return self._destination_issue()

    def _refresh_conditional(self):
        eligibility = self.evaluate_current(require_court=False)
        issue = eligibility.reason if not eligibility.eligible else self._destination_issue()
        if issue:
            _set_status(self.eligibility_hint, issue)
            self.procedure_warning.setVisible(False)
        else:
            _set_status(self.eligibility_hint, "")
            self.procedure_warning.setText(eligibility.warning)
            self.procedure_warning.setVisible(bool(eligibility.warning))
        self.completeChanged.emit()

    def isComplete(self):
        if not super().isComplete():
            return False
        return self.evaluate_current(require_court=False).eligible and not self._destination_issue()

    def validatePage(self):
        issue = self._conditional_issue()
        if issue:
            _set_status(self.eligibility_hint, issue)
            if self.evaluate_current(require_court=False).eligible:
                self.court_name.setFocus()
            else:
                self.divorce_reg_date.setFocus()
            return False
        return True
