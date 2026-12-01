# File: views/pages/rental.py
# Purpose: Rental-contract claim page (arrears, termination, return of premises).
# Encoding: UTF-8
"""Rental-contract page: lease basics, arrears and demand history, the
contract-status classification and the conditional termination date."""

from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

from models.case_model import (
    RENTAL_LEASE_LABELS,
    RENTAL_LEASE_STATUSES,
    RENTAL_OBLIGATION_TEXT_LIMITS,
    RENTAL_PAYMENT_LABELS,
    RENTAL_PAYMENT_STATUSES,
    rental_obligation_issue,
    rental_obligation_total_hint,
)
from models.validation import DateStatus, parse_full_date
from views.pages.base import _TitledPage
from views.pages.common import (
    _decimal_validator,
    _section,
    _set_label_field_accessibility,
    _set_page_form_accessibility,
    _set_status,
    _wrap_in_scroll,
    add_collapsible_reference_panel,
    add_facts_examples_button,
    add_supplement_section,
)
from views.theme import INFO_LABEL, WARNING_LABEL
from views.widgets import DateLineEdit


RENTAL_SPECIAL_CLAIMS_REFERENCE = (
    "以下内容仅用于您在页面自行核对，不会保存入草稿，也不会写入任何生成的文书：\n"
    "1. 代垫水电、燃气、物业等费用：在“其他诉讼请求”中手填时，请写明具体费种、账期起止以及是否已用押金抵扣，防止与租金包干项或押金重复计算；同时备齐合同费用负担条款、抄表／账单及垫付凭证。\n"
    "2. 占有使用费：依据《民法典》第七百三十四条，租赁期限届满承租人继续使用且出租人未提出异议的，原合同继续有效但转为不定期租赁（此时应核对主张租金而非占有使用费）。合同无效、已解除或到期（已提异议）后主张占有使用费的，起算日须严格接在解除或到期次日之后，切勿与上方欠租期间重叠；多被告含实际占有人／次承租人时，应分别明确责任主体与实际占用期间。\n"
    "3. 房屋修复费：依据《民法典》第七百一十条，承租人按约定或租赁物性质使用导致正常损耗的，不承担赔偿责任；主张非正常损毁赔偿时（参见《民法典》第七百一十一条、第七百一十四条），请区分支出性质并备齐入住／退租交接对比记录、维修清单、实际付款票据及押金抵扣说明。\n\n"
    "依据查阅于 2026 年 12 月 2 日。参见《民法典》第五百零九条、第五百六十六条、第五百七十七条、第七百一十条、第七百一十一条、第七百一十四条、第七百三十四条，"
    "以及《最高人民法院关于审理城镇房屋租赁合同纠纷案件具体应用法律若干问题的解释》第四条、第十三条。仅供整理手填内容时核对，不构成确定法律结论。"
)


def _tri_state_group(owner, yes_text, no_text):
    group = QButtonGroup(owner)
    yes = QRadioButton(yes_text)
    no = QRadioButton(no_text)
    unknown = QRadioButton("未确认")
    group.addButton(yes, 1)
    group.addButton(no, 0)
    group.addButton(unknown, 2)
    unknown.setChecked(True)
    layout = QHBoxLayout()
    for button in (yes, no, unknown):
        layout.addWidget(button)
    return group, yes, no, unknown, layout


class RentalClaimPage(_TitledPage):
    def __init__(self):
        super().__init__()
        self.set_page_title("填写案情与请求（租赁合同）")

        root = QVBoxLayout()

        # --- 一、租赁基本事实 ------------------------------------------------
        basics = _section(root, "一、租赁基本事实")

        self.property_address = QLineEdit()
        self.property_address.setPlaceholderText("如: 上海市示例区示例路1号1栋101室")

        self.contract_date = DateLineEdit(restrict_future=True)
        self.contract_date.setPlaceholderText("格式 YYYY-MM-DD，如 2023-01-01")

        self.lease_start = DateLineEdit(restrict_future=True)
        self.lease_start.setPlaceholderText("格式 YYYY-MM-DD")

        self.lease_end = DateLineEdit(restrict_future=True)
        self.lease_end.setPlaceholderText("格式 YYYY-MM-DD")

        self.monthly_rent = QLineEdit()
        _decimal_validator(self.monthly_rent)
        self.monthly_rent.setPlaceholderText("单位：元/月，如 3000")

        self.payment_cycle = QLineEdit()
        self.payment_cycle.setPlaceholderText("如: 按月支付 / 按季支付")

        basics.addRow("房屋地址:", self.property_address)
        basics.addRow("合同签订日期:", self.contract_date)
        basics.addRow("租赁起始日期:", self.lease_start)
        basics.addRow("租赁到期日期:", self.lease_end)
        basics.addRow("月租金(元/月):", self.monthly_rent)
        basics.addRow("租金支付方式:", self.payment_cycle)

        # --- 二、欠租与催缴 --------------------------------------------------
        arrears = _section(root, "二、欠租与催缴")

        self.arrears_start = DateLineEdit(restrict_future=True)
        self.arrears_start.setPlaceholderText("格式 YYYY-MM-DD")

        self.arrears_end = DateLineEdit(restrict_future=True)
        self.arrears_end.setPlaceholderText("格式 YYYY-MM-DD")

        self.arrears_amount = QLineEdit()
        _decimal_validator(self.arrears_amount)
        self.arrears_amount.setPlaceholderText("单位：元，如 9000")

        self.late_fee = QLineEdit()
        _decimal_validator(self.late_fee)
        self.late_fee.setPlaceholderText("单位：元（留空表示不主张）")

        self.payment_status_combo = QComboBox()
        self.payment_status_combo.setAccessibleName("租金支付情况")
        self.payment_status_combo.setAccessibleDescription(
            "选择未支付任何租金、已部分支付或支付情况未确认"
        )
        self.payment_status_combo.addItem("— 请选择支付情况 —", None)
        for value in RENTAL_PAYMENT_STATUSES:
            self.payment_status_combo.addItem(RENTAL_PAYMENT_LABELS[value], value)

        self.payment_status_hint = QLabel(
            "如已部分付款，请选择“已部分支付”，并在催缴情况中说明付款时间和金额；"
            "欠租金额请填写扣除已付款后的余额。"
        )
        self.payment_status_hint.setObjectName(INFO_LABEL)
        self.payment_status_hint.setWordWrap(True)

        self.demand_record = QPlainTextEdit()
        self.demand_record.setMaximumHeight(80)
        self.demand_record.setPlaceholderText(
            "如: 2024年6月通过微信、短信催缴，承租人仍未支付。"
        )

        arrears.addRow("欠租起始日期:", self.arrears_start)
        arrears.addRow("欠租截止日期:", self.arrears_end)
        arrears.addRow("欠租金额(元):", self.arrears_amount)
        arrears.addRow("租金支付情况:", self.payment_status_combo)
        arrears.addRow("", self.payment_status_hint)
        arrears.addRow("违约金/滞纳金(元):", self.late_fee)
        arrears.addRow("催缴情况:", self.demand_record)
        add_facts_examples_button(self, arrears)

        # --- 三、合同状态与房屋返还 ------------------------------------------
        status = _section(root, "三、合同状态与房屋返还")

        self.lease_status_combo = QComboBox()
        self.lease_status_combo.setAccessibleName("租赁合同状态")
        self.lease_status_combo.setAccessibleDescription(
            "选择租赁合同当前是继续履行、已经解除，还是请求法院解除"
        )
        self.lease_status_combo.addItem("— 请选择合同状态 —", None)
        for value in RENTAL_LEASE_STATUSES:
            self.lease_status_combo.addItem(RENTAL_LEASE_LABELS[value], value)

        self.status_description = QLabel("")
        self.status_description.setObjectName(INFO_LABEL)
        self.status_description.setWordWrap(True)

        self.termination_date = DateLineEdit(restrict_future=True)
        self.termination_date.setPlaceholderText("格式 YYYY-MM-DD")
        self._termination_label = QLabel("解除日期:")

        (
            self.returned_group,
            self.returned_yes,
            self.returned_no,
            self.returned_unknown,
            returned_layout,
        ) = _tri_state_group(self, "已腾退", "未腾退")
        self._returned_label = QLabel("房屋是否已返还:")
        returned_row = QWidget()
        returned_row_layout = QHBoxLayout(returned_row)
        returned_row_layout.setContentsMargins(0, 0, 0, 0)
        returned_row_layout.addWidget(self._returned_label)
        returned_row_layout.addLayout(returned_layout)
        returned_row_layout.addStretch(1)

        status.addRow("合同状态:", self.lease_status_combo)
        status.addRow("", self.status_description)
        status.addRow(self._termination_label, self.termination_date)
        status.addRow(returned_row)

        self.cond_hint = QLabel("")
        self.cond_hint.setObjectName(WARNING_LABEL)
        self.cond_hint.setWordWrap(True)
        self.cond_hint.setVisible(False)
        status.addRow("", self.cond_hint)

        # --- 四、多被告身份与付款义务 ----------------------------------------
        multiple = _section(root, "四、多被告身份与付款义务（仅多名被告时填写）")

        self.defendant_obligations = QPlainTextEdit()
        self.defendant_obligations.setMaximumHeight(90)
        self.defendant_obligations.setPlaceholderText(
            "请分别说明每名被告的签约身份和付款义务，例如："
            "被告1为承租人，承担租金支付义务；被告2为共同承租人或保证人，承担……"
        )
        multiple.addRow("多被告说明:", self.defendant_obligations)

        multiple_hint = QLabel(
            "可逐人填写，或使用上方的多被告说明。仅在欠租按不重叠的份额分配时填写核对金额。"
            "共同义务或金额未确认时，请在义务范围中说明。"
        )
        multiple_hint.setObjectName(INFO_LABEL)
        multiple_hint.setWordWrap(True)
        multiple.addRow("", multiple_hint)

        self._obligation_rows = {}
        self._obligation_container = QWidget()
        self._obligation_layout = QVBoxLayout(self._obligation_container)
        self._obligation_layout.setContentsMargins(0, 0, 0, 0)
        self._obligation_container.hide()
        multiple.addRow(self._obligation_container)
        self._obligation_total = QLabel()
        self._obligation_total.setObjectName(INFO_LABEL)
        self._obligation_total.setWordWrap(True)
        multiple.addRow(self._obligation_total)

        add_supplement_section(self, root, "r", enable_lawyer_fee_quick_fill=True)
        (
            self.special_claims_ref_panel,
            self.special_claims_ref_toggle,
            self.special_claims_ref_body,
        ) = add_collapsible_reference_panel(
            root,
            group_title="租赁专项费用核对提示（仅页面阅读，不写入文书）",
            expand_label="展开租赁专项费用核对提示",
            collapse_label="收起租赁专项费用核对提示",
            accessible_name="展开或收起租赁专项费用核对提示",
            body_text=RENTAL_SPECIAL_CLAIMS_REFERENCE,
        )

        # --- 五、建议管辖法院 ------------------------------------------------
        court = _section(root, "五、建议管辖法院")

        self.court_name = QLineEdit()
        self.court_name.setPlaceholderText("如: 上海市徐汇区人民法院")

        court.addRow("建议管辖法院:", self.court_name)

        self.setLayout(_wrap_in_scroll(root))
        _set_page_form_accessibility(self)

        self.registerField("r_property_address*", self.property_address)
        self.registerField("r_contract_date*", self.contract_date)
        self.registerField("r_lease_start*", self.lease_start)
        self.registerField("r_lease_end*", self.lease_end)
        self.registerField("r_monthly_rent*", self.monthly_rent)
        self.registerField("r_payment_cycle*", self.payment_cycle)
        self.registerField("r_arrears_start*", self.arrears_start)
        self.registerField("r_arrears_end*", self.arrears_end)
        self.registerField("r_arrears_amount*", self.arrears_amount)
        self.registerField("r_late_fee", self.late_fee)
        self.registerField("r_demand_record", self.demand_record, "plainText")
        self.registerField(
            "r_defendant_obligations", self.defendant_obligations, "plainText"
        )
        self.registerField("r_termination_date", self.termination_date)
        self.registerField("r_court_name*", self.court_name)

        self.lease_status_combo.currentIndexChanged.connect(self._refresh_conditional)
        self.payment_status_combo.currentIndexChanged.connect(self._refresh_conditional)
        self.defendant_obligations.textChanged.connect(
            lambda *_: self._refresh_conditional()
        )
        self.arrears_amount.textChanged.connect(lambda *_: self._refresh_conditional())
        for widget in (
            self.contract_date, self.lease_start, self.lease_end,
            self.arrears_start, self.arrears_end, self.termination_date,
        ):
            widget.textChanged.connect(lambda *_: self._refresh_conditional())
        self._refresh_conditional()

    def _update_status_rows(self):
        status = self.get_lease_status()
        descriptions = {
            "active": "合同继续履行：起诉主要针对欠租；如还要求解除合同或腾退房屋，请选择相应状态。",
            "terminated": "合同已解除：请填写解除日期；如房屋尚未返还，可选择“未腾退”，文书将请求返还房屋。",
            "request_termination": "请求解除：文书将增加解除合同的诉讼请求；如房屋未返还，可请求腾退。",
        }
        self.status_description.setText(
            descriptions.get(status, "请选择合同状态，以便生成相应的诉讼请求和事实表述。")
        )
        show_termination = status == "terminated"
        self._termination_label.setVisible(show_termination)
        self.termination_date.setVisible(show_termination)

    @staticmethod
    def _date_issue(field, label):
        text = field.text().strip()
        if not text:
            return ""
        validation = parse_full_date(text)
        if validation.status in (
            DateStatus.INVALID_FORMAT,
            DateStatus.INVALID_CALENDAR_DATE,
            DateStatus.OUT_OF_SUPPORTED_RANGE,
        ):
            return f"{label}格式无法识别，请按 YYYY-MM-DD 填写或使用日历选择。"
        return ""

    def _conditional_issue(self):
        """Return ``(message, focus_widget)`` for the first blocking issue.

        The required-status check lives in :meth:`isComplete` so that the
        wizard's Next button is disabled for an unclassified contract, while a
        programmatic ``wizard.next()`` keeps the same behavior as the other
        claim pages (their required-text checks are also button-level).
        """
        if self.get_payment_status() is None:
            return "请选择租金支付情况。", self.payment_status_combo

        status = self.get_lease_status()
        if status == "terminated" and not self.termination_date.text().strip():
            return "选择“已解除”时，请填写解除日期。", self.termination_date

        date_fields = [
            (self.contract_date, "合同签订日期"),
            (self.lease_start, "租赁起始日期"),
            (self.lease_end, "租赁到期日期"),
            (self.arrears_start, "欠租起始日期"),
            (self.arrears_end, "欠租截止日期"),
        ]
        if status == "terminated":
            date_fields.append((self.termination_date, "解除日期"))
        for field, label in date_fields:
            issue = self._date_issue(field, label)
            if issue:
                return issue, field

        lease_start = parse_full_date(self.lease_start.text())
        lease_end = parse_full_date(self.lease_end.text())
        if (
            lease_start.status == DateStatus.VALID
            and lease_end.status == DateStatus.VALID
            and lease_end.value < lease_start.value
        ):
            return "租赁到期日期早于起始日期，请核对。", self.lease_end

        arrears_start = parse_full_date(self.arrears_start.text())
        arrears_end = parse_full_date(self.arrears_end.text())
        if (
            arrears_start.status == DateStatus.VALID
            and arrears_end.status == DateStatus.VALID
            and arrears_end.value < arrears_start.value
        ):
            return "欠租截止日期早于起始日期，请核对。", self.arrears_end

        message, index, key = rental_obligation_issue(
            self.get_obligation_rows(), self.defendant_obligations.toPlainText()
        )
        if message:
            if index is None:
                return message, self.defendant_obligations
            card = self._named_defendant_cards()[index]
            return message, self._obligation_rows[card["group"]][1][key][1]

        return "", None

    def _refresh_conditional(self):
        self._update_status_rows()
        message, _widget = self._conditional_issue()
        _set_status(self.cond_hint, message)
        _set_status(
            self._obligation_total,
            rental_obligation_total_hint(self.get_obligation_rows(), self.arrears_amount.text()),
        )
        self.completeChanged.emit()

    def isComplete(self):
        if not super().isComplete():
            return False
        if self.get_lease_status() is None:
            return False
        return not self._conditional_issue()[0]

    def validatePage(self):
        message, widget = self._conditional_issue()
        _set_status(self.cond_hint, message)
        if message:
            widget.setFocus()
            return False
        return True

    # ------------------------------------------------------------------ #
    # State accessors (draft adapter and model builder)
    # ------------------------------------------------------------------ #

    def get_lease_status(self):
        return self.lease_status_combo.currentData()

    def get_payment_status(self):
        return self.payment_status_combo.currentData()

    def _defendant_cards(self):
        wizard = self.wizard()
        return wizard.party_page.defendant_widgets if wizard is not None else []

    def _named_defendant_cards(self):
        return [card for card in self._defendant_cards() if card["name"].text().strip()]

    def sync_obligation_rows(self):
        """Keep input bound to its defendant card when earlier cards are removed."""
        cards = self._defendant_cards()
        current = {card["group"] for card in cards}
        for removed in self._obligation_rows.keys() - current:
            group, _ = self._obligation_rows.pop(removed)
            self._obligation_layout.removeWidget(group)
            group.deleteLater()
        show = len(self._named_defendant_cards()) > 1
        named_number = 0
        for card in cards:
            if card["group"] not in self._obligation_rows:
                self._obligation_rows[card["group"]] = self._add_obligation_row()
            group, edits = self._obligation_rows[card["group"]]
            name = card["name"].text().strip()
            group.setVisible(bool(name and show))
            if name:
                named_number += 1
                group.setTitle(f"被告{named_number} · {name}")
                for label, edit in edits.values():
                    _set_label_field_accessibility(label, edit, f"被告{named_number}")
        self._obligation_container.setVisible(show)
        self._refresh_conditional()

    def _add_obligation_row(self):
        group = QGroupBox()
        form = QFormLayout(group)
        edits = {}
        for key, caption in (
            ("capacity", "签约身份"), ("duty", "义务类型"),
            ("scope", "义务范围"), ("rent_share", "欠租核对金额（元）"),
        ):
            label = QLabel(caption)
            edit = QLineEdit()
            edit.setMaxLength(RENTAL_OBLIGATION_TEXT_LIMITS[key])
            edit.textChanged.connect(lambda _: self._refresh_conditional())
            form.addRow(label, edit)
            edits[key] = (label, edit)
        self._obligation_layout.addWidget(group)
        return group, edits

    def get_obligation_rows(self, *, for_draft=False):
        cards = self._defendant_cards() if for_draft else self._named_defendant_cards()
        if not for_draft and len(cards) < 2:
            return []
        rows = []
        for card in cards:
            state = self._obligation_rows.get(card["group"])
            rows.append({
                key: state[1][key][1].text().strip() if state else ""
                for key in RENTAL_OBLIGATION_TEXT_LIMITS
            })
        return rows

    def restore_obligation_rows(self, rows):
        self.sync_obligation_rows()
        for card, row in zip(self._defendant_cards(), rows):
            _, edits = self._obligation_rows[card["group"]]
            for key, text in row.items():
                edits[key][1].setText(text)

    def get_property_returned(self):
        checked = self.returned_group.checkedId()
        if checked == 1:
            return True
        if checked == 0:
            return False
        return None
