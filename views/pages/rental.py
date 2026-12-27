# File: views/pages/rental.py
# Purpose: Rental-contract claim page supporting both lessor arrears/eviction
#          and lessee deposit/prepaid-rent refund & delivery/termination paths.
# Encoding: UTF-8
"""Rental-contract page: plaintiff role selection, lease basics, lessor arrears
or lessee deposit/prepaid-rent refund claims, contract status and termination."""

from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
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
    rental_obligation_total_hint,
)
from utils.rental_security import (
    DEPOSIT_REFUND_LABELS,
    DEPOSIT_REFUND_PARTIAL,
    DEPOSIT_REFUND_STATUSES,
    LESSEE_CLAIM_DELIVERY,
    LESSEE_CLAIM_DEPOSIT,
    LESSEE_CLAIM_LABELS,
    LESSEE_CLAIM_PREPAID,
    LESSEE_CLAIM_TERMINATION,
    LESSEE_CLAIMS,
    LESSEE_TERM_BREACH_REQUEST,
    LESSEE_TERM_MUTUAL,
    LESSEE_TERMINATION_BASES,
    LESSEE_TERMINATION_LABELS,
    RENTAL_ROLE_LABELS,
    RENTAL_ROLE_LESSEE,
    RENTAL_ROLE_LESSOR,
    RENTAL_ROLES,
    evaluate_rental_eligibility,
    parse_lessee_claims,
)
from views.pages.base import _TitledPage
from views.pages.common import (
    _decimal_validator,
    _section,
    _set_label_field_accessibility,
    _set_page_form_accessibility,
    _set_status,
    _wrap_in_scroll,
    required_label,
    set_required,
    add_collapsible_reference_panel,
    add_facts_examples_button,
    add_supplement_section,
)
from views.theme import INFO_LABEL, REMINDER_LABEL, WARNING_LABEL
from models.field_registry import TEXT_LIMIT
from views.widgets import DateLineEdit, configure_lossless_input, checked_collection_records


RENTAL_SPECIAL_CLAIMS_REFERENCE = (
    "以下内容仅用于您在页面自行核对，不会保存入草稿，也不会写入任何生成的文书：\n"
    "1. 代垫水电、燃气、物业等费用：在“其他诉讼请求”中手填时，请写明具体费种、账期起止以及是否已用押金抵扣，防止与租金包干项或押金重复计算；同时备齐合同费用负担条款、抄表／账单及垫付凭证。\n"
    "2. 占有使用费：依据《民法典》第七百三十四条，租赁期限届满承租人继续使用且出租人未提出异议的，原合同继续有效但转为不定期租赁（此时应核对主张租金而非占有使用费）。合同无效、已解除或到期（已提异议）后主张占有使用费的，起算日须严格接在解除或到期次日之后，切勿与上方欠租期间重叠；多被告含实际占有人／次承租人时，应分别明确责任主体与实际占用期间。\n"
    "3. 房屋修复费：依据《民法典》第七百一十条，承租人按约定或租赁物性质使用导致正常损耗的，不承担赔偿责任；主张非正常损毁赔偿时（参见《民法典》第七百一十一条、第七百一十四条），请区分支出性质并备齐入住／退租交接对比记录、维修清单、实际付款票据及押金抵扣说明。\n\n"
    "依据查阅于 2026 年 12 月 2 日。参见《民法典》第五百零九条、第五百六十六条、第五百七十七条、第七百一十条、第七百一十一条、第七百一十四条、第七百三十四条，"
    "以及《最高人民法院关于审理城镇房屋租赁合同纠纷案件具体应用法律若干问题的解释》第四条、第十三条。仅供整理手填内容时核对，不构成确定法律结论。"
)

LESSEE_SPECIAL_CLAIMS_REFERENCE = (
    "以下内容仅用于您在页面自行核对，不会保存入草稿，也不会写入任何生成的文书：\n"
    "1. 证据备查：主张退还押金与预付租金时，请备齐租赁合同、押金及租金转账支付凭证、交房/退房交接单及拍照、水电燃气物业结清凭证、微信／书面退租催告记录。\n"
    "2. 扣减与抵销核对：如出租人主张从押金中扣减水电费或物品损坏费用，系统不会自动替您计算扣减，请在上方如实说明已退/扣减情况并自行核对确认最终余额；自然使用损耗一般不承担赔偿责任（《民法典》第七百一十条）。\n"
    "3. 专属管辖与高风险范围提示：房屋租赁纠纷一般由房屋所在地人民法院管辖；合同含有效仲裁条款时应先核对仲裁机构。装修残值鉴定、经营损失、转租纠葛等请保留自由手填并酌情咨询专业人士。\n\n"
    "依据查阅于 2026 年 12 月 4 日。参见《民法典》第五百六十三条、第五百六十五条、第五百六十六条、第七百零三条、第七百零八条、第七百一十条、第七百三十四条。"
)


def _compact_combo(combo):
    combo.setSizeAdjustPolicy(
        QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
    )
    combo.setMinimumContentsLength(12)
    return combo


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
    layout.setContentsMargins(0, 0, 0, 0)
    for button in (yes, no, unknown):
        layout.addWidget(button)
    layout.addStretch(1)
    return group, yes, no, unknown, layout


class RentalClaimPage(_TitledPage):
    def __init__(self):
        super().__init__()
        self.set_page_title("填写案情与请求（租赁合同）")

        root = QVBoxLayout()

        # --- 一、原告身份与租赁基本事实 --------------------------------------
        basics = _section(root, "一、原告身份与租赁基本事实")

        self.rental_role_combo = _compact_combo(QComboBox())
        self.rental_role_combo.setAccessibleName("原告身份")
        self.rental_role_combo.setAccessibleDescription(
            "选择本案原告是出租人（房东）还是承租人（租客）"
        )
        self.rental_role_combo.addItem("— 请选择原告身份（诉讼地位）—", None)
        for value in RENTAL_ROLES:
            self.rental_role_combo.addItem(RENTAL_ROLE_LABELS[value], value)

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

        basics.addFullRow("原告身份（诉讼地位）*:", self.rental_role_combo)
        # Both role pathways enforce these six lease basics (the shared
        # evaluator's require_required_fields block covers lessor and lessee).
        self._address_label = required_label("房屋地址*:")
        self._contract_date_label = required_label("合同签订日期*:")
        self._lease_start_label = required_label("租赁起始日期*:")
        self._lease_end_label = required_label("租赁到期日期*:")
        self._monthly_rent_label = required_label("月租金(元/月)*:")
        self._payment_cycle_label = required_label("租金支付方式*:")
        basics.addRow(self._address_label, self.property_address)
        basics.addRow(self._contract_date_label, self.contract_date)
        basics.addRow(self._lease_start_label, self.lease_start)
        basics.addRow(self._lease_end_label, self.lease_end)
        basics.addRow(self._monthly_rent_label, self.monthly_rent)
        basics.addRow(self._payment_cycle_label, self.payment_cycle)

        # --- 二A、欠租与违约金（出租人模式显示） -------------------------------
        arrears = _section(root, "二、欠租与违约金明细（出租人填写）")
        self.arrears_box = arrears.grid.parentWidget()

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

        self.payment_status_combo = _compact_combo(QComboBox())
        self.payment_status_combo.setAccessibleName("租金支付情况")
        self.payment_status_combo.setAccessibleDescription(
            "选择未支付任何租金、已部分支付或支付情况未确认"
        )
        self.payment_status_combo.addItem("— 请选择支付情况 —", None)
        for value in RENTAL_PAYMENT_STATUSES:
            self.payment_status_combo.addItem(RENTAL_PAYMENT_LABELS[value], value)

        self.payment_status_hint = QLabel(
            "如已部分付款，请选择“已部分支付”，并在催告情况中说明付款时间和金额；"
            "欠租金额请填写扣除已付款后的余额。"
        )
        self.payment_status_hint.setObjectName(INFO_LABEL)
        self.payment_status_hint.setWordWrap(True)

        arrears.addRow("欠租起始日期*:", self.arrears_start)
        arrears.addRow("欠租截止日期*:", self.arrears_end)
        arrears.addRow("欠租金额(元)*:", self.arrears_amount)
        arrears.addRow("违约金/滞纳金(元):", self.late_fee)
        arrears.addFullRow("租金支付情况*:", self.payment_status_combo)
        arrears.addRow("", self.payment_status_hint)

        # --- 二B、承租人核心诉求与交房状态（承租人模式显示） -------------------
        lessee_claims_sec = _section(root, "二、承租人诉求与交房状态核对")
        self.lessee_claims_box = lessee_claims_sec.grid.parentWidget()

        compact_claim_labels = {
            LESSEE_CLAIM_DEPOSIT: "退还租赁押金（保证金）",
            LESSEE_CLAIM_PREPAID: "退还预付未到期剩余租金",
            LESSEE_CLAIM_TERMINATION: "请求解除／确认解除房屋租赁合同",
            LESSEE_CLAIM_DELIVERY: "请求交付约定房屋（仅限未交房且继续履行）",
        }
        self._lessee_claim_checks = {}
        claims_holder = QWidget()
        claims_layout = QVBoxLayout(claims_holder)
        claims_layout.setContentsMargins(0, 0, 0, 0)
        claims_layout.setSpacing(4)
        self._syncing_lessee_claims = False
        for code in LESSEE_CLAIMS:
            cb = QCheckBox(compact_claim_labels[code])
            cb.setToolTip(LESSEE_CLAIM_LABELS[code])
            cb.toggled.connect(self._on_lessee_claim_toggled)
            claims_layout.addWidget(cb)
            self._lessee_claim_checks[code] = cb

        self.lessee_claims_edit = QLineEdit(self)
        self.lessee_claims_edit.setAccessibleName("承租人诉求选项")
        self.lessee_claims_edit.setVisible(False)
        self.lessee_claims_edit.textChanged.connect(self._on_lessee_claims_text_changed)

        (
            self.premises_delivered_group,
            self.premises_delivered_yes,
            self.premises_delivered_no,
            self.premises_delivered_unknown,
            delivered_layout,
        ) = _tri_state_group(self, "已交付", "尚未交付")
        delivered_row = QWidget()
        delivered_row.setLayout(delivered_layout)

        self.delivery_date = DateLineEdit(restrict_future=True)
        self.delivery_date.setPlaceholderText("格式 YYYY-MM-DD（选填）")
        self._delivery_date_label = QLabel("实际交房日期:")

        self.undelivered_reason = QPlainTextEdit()
        self.undelivered_reason.setMaximumHeight(68)
        self.undelivered_reason.setPlaceholderText("如：约定2025年3月交房，被告一直拒交钥匙（选填）")
        self._undelivered_reason_label = QLabel("未交付情况说明:")

        lessee_claims_sec.addFullRow("承租人诉讼请求*:", claims_holder)
        lessee_claims_sec.addFullRow("房屋是否已交付:", delivered_row)
        lessee_claims_sec.addFullRow(self._delivery_date_label, self.delivery_date)
        lessee_claims_sec.addFullRow(self._undelivered_reason_label, self.undelivered_reason)

        # --- 三B、押金与预付租金退还明细（承租人模式显示） ---------------------
        lessee_deposit_sec = _section(root, "三、租赁押金与预付租金退还明细")
        self.lessee_deposit_box = lessee_deposit_sec.grid.parentWidget()

        (
            self.deposit_paid_group,
            self.deposit_paid_yes,
            self.deposit_paid_no,
            self.deposit_paid_unknown,
            dep_paid_layout,
        ) = _tri_state_group(self, "已支付", "未支付")
        self._deposit_paid_label = QLabel("是否已支付押金:")
        self._deposit_paid_row = QWidget()
        self._deposit_paid_row.setLayout(dep_paid_layout)

        self.deposit_amount = QLineEdit()
        _decimal_validator(self.deposit_amount)
        self.deposit_amount.setPlaceholderText("原支付押金金额(元)")
        self._deposit_amount_label = QLabel("原支付押金(元):")

        self.deposit_pay_date = DateLineEdit(restrict_future=True)
        self.deposit_pay_date.setPlaceholderText("格式 YYYY-MM-DD（选填）")
        self._deposit_pay_date_label = QLabel("押金支付日期:")

        self.deposit_refund_status_combo = _compact_combo(QComboBox())
        self.deposit_refund_status_combo.setAccessibleName("押金退还情况")
        self.deposit_refund_status_combo.addItem("— 请选择押金退还情况 —", None)
        for value in DEPOSIT_REFUND_STATUSES:
            self.deposit_refund_status_combo.addItem(DEPOSIT_REFUND_LABELS[value], value)
        self._deposit_refund_status_label = QLabel("押金退还状态:")

        self.deposit_deduction_note = QPlainTextEdit()
        self.deposit_deduction_note.setMaximumHeight(64)
        self.deposit_deduction_note.setPlaceholderText(
            "如有部分退还或水电物业费用扣减，请在此写明已退金额或扣减依据；系统不自动扣减。"
        )
        self._deposit_deduction_label = QLabel("已退／扣减说明:")

        self.deposit_refund_amount = QLineEdit()
        _decimal_validator(self.deposit_refund_amount)
        self.deposit_refund_amount.setPlaceholderText("请填写人工确认的应退押金余额，单位：元")
        self._deposit_refund_amount_label = QLabel("主张退还押金(元):")

        self.prepaid_period = QLineEdit()
        configure_lossless_input(self.prepaid_period, TEXT_LIMIT)
        self.prepaid_period.setPlaceholderText("如：2025年6月1日至2025年11月30日未居住期间")
        self._prepaid_period_label = required_label("未到期预付期间*:")

        self.prepaid_refund_amount = QLineEdit()
        _decimal_validator(self.prepaid_refund_amount)
        self.prepaid_refund_amount.setPlaceholderText("请填写人工确认应退剩余预付租金，单位：元")
        self._prepaid_refund_amount_label = required_label("退还预付租金(元)*:")

        lessee_deposit_sec.addFullRow(self._deposit_paid_label, self._deposit_paid_row)
        lessee_deposit_sec.addRow(self._deposit_amount_label, self.deposit_amount)
        lessee_deposit_sec.addRow(self._deposit_pay_date_label, self.deposit_pay_date)
        lessee_deposit_sec.addFullRow(self._deposit_refund_status_label, self.deposit_refund_status_combo)
        lessee_deposit_sec.addFullRow(self._deposit_deduction_label, self.deposit_deduction_note)
        lessee_deposit_sec.addFullRow(self._deposit_refund_amount_label, self.deposit_refund_amount)
        lessee_deposit_sec.addFullRow(self._prepaid_period_label, self.prepaid_period)
        lessee_deposit_sec.addFullRow(self._prepaid_refund_amount_label, self.prepaid_refund_amount)

        # --- 四、合同状态与房屋交还（共用区按角色切换字段） -------------------
        status = _section(root, "四、合同状态与房屋交还")
        self.status_box = status.grid.parentWidget()

        self.lease_status_combo = _compact_combo(QComboBox())
        self.lease_status_combo.setAccessibleName("租赁合同状态")
        self.lease_status_combo.setAccessibleDescription(
            "选择租赁合同当前是继续履行、已经解除，还是请求法院解除"
        )
        self.lease_status_combo.addItem("— 请选择合同状态 —", None)
        for value in RENTAL_LEASE_STATUSES:
            self.lease_status_combo.addItem(RENTAL_LEASE_LABELS[value], value)
        self._lease_status_label = required_label("合同状态*:")

        self.status_description = QLabel("")
        self.status_description.setObjectName(INFO_LABEL)
        self.status_description.setWordWrap(True)

        self.lessee_term_basis_combo = _compact_combo(QComboBox())
        self.lessee_term_basis_combo.setAccessibleName("承租人合同终止或解除状态")
        self.lessee_term_basis_combo.addItem("— 请选择合同终止／解除状态 —", None)
        for value in LESSEE_TERMINATION_BASES:
            self.lessee_term_basis_combo.addItem(LESSEE_TERMINATION_LABELS[value], value)
        self._lessee_term_label = required_label("合同终止状态*:")

        self.lessee_term_description = QLabel("")
        self.lessee_term_description.setObjectName(INFO_LABEL)
        self.lessee_term_description.setWordWrap(True)

        self.termination_date = DateLineEdit(restrict_future=True)
        self.termination_date.setPlaceholderText("格式 YYYY-MM-DD")
        self._termination_label = required_label("解除日期*:")

        self.lessee_termination_reason = QPlainTextEdit()
        self.lessee_termination_reason.setMaximumHeight(68)
        self.lessee_termination_reason.setPlaceholderText(
            "请写明解除事由（如出租人违约未交房／房屋严重渗漏违章无法居住／已书面通知退租等）"
        )
        self._lessee_term_reason_label = required_label("解除事由与依据:")

        (
            self.returned_group,
            self.returned_yes,
            self.returned_no,
            self.returned_unknown,
            returned_layout,
        ) = _tri_state_group(self, "已交还/腾退", "未交还/未腾退")
        self._returned_label = QLabel("房屋是否已交还:")
        self._returned_row = QWidget()
        self._returned_row.setLayout(returned_layout)

        status.addFullRow(self._lease_status_label, self.lease_status_combo)
        status.addRow("", self.status_description)
        status.addFullRow(self._lessee_term_label, self.lessee_term_basis_combo)
        status.addRow("", self.lessee_term_description)
        status.addFullRow(self._termination_label, self.termination_date)
        status.addFullRow(self._lessee_term_reason_label, self.lessee_termination_reason)
        status.addFullRow(self._returned_label, self._returned_row)

        self.cond_hint = QLabel("")
        self.cond_hint.setObjectName(WARNING_LABEL)
        self.cond_hint.setWordWrap(True)
        self.cond_hint.setVisible(False)
        status.addRow("", self.cond_hint)

        self.lessee_guidance_hint = QLabel("")
        self.lessee_guidance_hint.setObjectName(REMINDER_LABEL)
        self.lessee_guidance_hint.setWordWrap(True)
        self.lessee_guidance_hint.setVisible(False)
        status.addRow("", self.lessee_guidance_hint)

        # --- 五、多被告身份与责任义务（仅多名被告时填写） --------------------
        multiple = _section(root, "五、多被告身份与责任义务（仅多名被告时填写）")

        self.defendant_obligations = QPlainTextEdit()
        self.defendant_obligations.setMaximumHeight(90)
        self.defendant_obligations.setPlaceholderText(
            "请分别说明每名被告的签约身份和责任义务，例如："
            "被告1为签约出租人／承租人；被告2为共有权人／共同承租人／收款人，承担……"
        )
        multiple.addFullRow("多被告说明:", self.defendant_obligations)

        multiple_hint = QLabel(
            "可逐人填写，或使用上方的多被告说明。仅在金额按不重叠份额分担时填写核对金额。"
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
            group_title="租赁专项费用与承租人核对提示（仅页面阅读，不写入文书）",
            expand_label="展开租赁专项费用与承租人核对提示",
            collapse_label="收起租赁专项费用与承租人核对提示",
            accessible_name="展开或收起租赁专项费用核对提示",
            body_text=RENTAL_SPECIAL_CLAIMS_REFERENCE,
        )

        # --- 六、催告协商与建议管辖法院 --------------------------------------
        court = _section(root, "六、催告沟通与建议管辖法院")

        self.demand_record = QPlainTextEdit()
        self.demand_record.setMaximumHeight(80)
        self.demand_record.setPlaceholderText(
            "如: 2024年6月通过微信、短信催缴租金或催退押金，对方仍未履行。"
        )

        self.court_name = QLineEdit()
        self.court_name.setPlaceholderText("如: 上海市徐汇区人民法院")

        court.addFullRow("催告／协商情况:", self.demand_record)
        add_facts_examples_button(self, court)
        court.addFullRow("建议管辖法院*:", self.court_name)

        self.setLayout(_wrap_in_scroll(root, section_navigation=True))
        _set_page_form_accessibility(self)

        # Shared required fields keep "*" so QWizardPage checks non-empty basics;
        # role-specific fields (lessor arrears vs lessee deposit/prepaid) omit "*"
        # and are checked fail-closed by evaluate_rental_eligibility().
        self.registerField("r_property_address*", self.property_address)
        self.registerField("r_contract_date*", self.contract_date)
        self.registerField("r_lease_start*", self.lease_start)
        self.registerField("r_lease_end*", self.lease_end)
        self.registerField("r_monthly_rent*", self.monthly_rent)
        self.registerField("r_payment_cycle*", self.payment_cycle)
        self.registerField("r_arrears_start", self.arrears_start)
        self.registerField("r_arrears_end", self.arrears_end)
        self.registerField("r_arrears_amount", self.arrears_amount)
        self.registerField("r_late_fee", self.late_fee)
        self.registerField("r_demand_record", self.demand_record, "plainText")
        self.registerField(
            "r_defendant_obligations", self.defendant_obligations, "plainText"
        )
        self.registerField("r_termination_date", self.termination_date)
        self.registerField("r_lessee_claims", self.lessee_claims_edit)
        self.registerField("r_deposit_amount", self.deposit_amount)
        self.registerField("r_deposit_pay_date", self.deposit_pay_date)
        self.registerField(
            "r_deposit_deduction_note", self.deposit_deduction_note, "plainText"
        )
        self.registerField("r_deposit_refund_amount", self.deposit_refund_amount)
        self.registerField("r_prepaid_period", self.prepaid_period)
        self.registerField("r_prepaid_refund_amount", self.prepaid_refund_amount)
        self.registerField("r_delivery_date", self.delivery_date)
        self.registerField(
            "r_undelivered_reason", self.undelivered_reason, "plainText"
        )
        self.registerField(
            "r_lessee_termination_reason", self.lessee_termination_reason, "plainText"
        )
        self.registerField("r_court_name*", self.court_name)

        # Signal wiring.
        self.rental_role_combo.currentIndexChanged.connect(lambda *_: self._refresh_conditional())
        self.lease_status_combo.currentIndexChanged.connect(lambda *_: self._refresh_conditional())
        self.payment_status_combo.currentIndexChanged.connect(lambda *_: self._refresh_conditional())
        self.deposit_refund_status_combo.currentIndexChanged.connect(lambda *_: self._refresh_conditional())
        self.lessee_term_basis_combo.currentIndexChanged.connect(lambda *_: self._refresh_conditional())
        self.premises_delivered_group.idToggled.connect(lambda *_: self._refresh_conditional())
        self.deposit_paid_group.idToggled.connect(lambda *_: self._refresh_conditional())
        self.returned_group.idToggled.connect(lambda *_: self._refresh_conditional())
        for widget in (
            self.contract_date,
            self.lease_start,
            self.lease_end,
            self.arrears_start,
            self.arrears_end,
            self.arrears_amount,
            self.termination_date,
            self.lessee_claims_edit,
            self.deposit_amount,
            self.deposit_pay_date,
            self.deposit_refund_amount,
            self.prepaid_period,
            self.prepaid_refund_amount,
            self.delivery_date,
            self.court_name,
        ):
            widget.textChanged.connect(self._refresh_conditional)
        for text_area in (
            self.defendant_obligations,
            self.deposit_deduction_note,
            self.undelivered_reason,
            self.lessee_termination_reason,
        ):
            text_area.textChanged.connect(lambda *_: self._refresh_conditional())
        self._refresh_conditional()

    # ------------------------------------------------------------------ #
    # Role & visibility helpers
    # ------------------------------------------------------------------ #

    def _on_lessee_claim_toggled(self, *_args):
        if self._syncing_lessee_claims:
            return
        self._syncing_lessee_claims = True
        try:
            selected = [
                code for code in LESSEE_CLAIMS
                if self._lessee_claim_checks[code].isChecked()
            ]
            self.lessee_claims_edit.setText(",".join(selected))
        finally:
            self._syncing_lessee_claims = False
        self._refresh_conditional()

    def _on_lessee_claims_text_changed(self, text):
        if self._syncing_lessee_claims:
            return
        self._syncing_lessee_claims = True
        try:
            codes = set(parse_lessee_claims(text))
            for code, cb in self._lessee_claim_checks.items():
                cb.setChecked(code in codes)
        finally:
            self._syncing_lessee_claims = False

    def _update_status_rows(self):
        role = self.get_rental_role()
        is_lessee = role == RENTAL_ROLE_LESSEE

        self.arrears_box.setVisible(role != RENTAL_ROLE_LESSEE)
        self.lessee_claims_box.setVisible(is_lessee)

        claims = self.get_lessee_claims()
        show_deposit_box = is_lessee and (
            LESSEE_CLAIM_DELIVERY not in claims
            or LESSEE_CLAIM_DEPOSIT in claims
            or LESSEE_CLAIM_PREPAID in claims
        )
        self.lessee_deposit_box.setVisible(show_deposit_box)

        show_dep_fields = (not claims) or (LESSEE_CLAIM_DEPOSIT in claims)
        for widget in (
            self._deposit_paid_label,
            self._deposit_paid_row,
            self._deposit_amount_label,
            self.deposit_amount,
            self._deposit_pay_date_label,
            self.deposit_pay_date,
            self._deposit_refund_status_label,
            self.deposit_refund_status_combo,
            self._deposit_deduction_label,
            self.deposit_deduction_note,
            self._deposit_refund_amount_label,
            self.deposit_refund_amount,
        ):
            widget.setVisible(show_dep_fields)

        show_prepaid = LESSEE_CLAIM_PREPAID in claims
        for widget in (
            self._prepaid_period_label,
            self.prepaid_period,
            self._prepaid_refund_amount_label,
            self.prepaid_refund_amount,
        ):
            widget.setVisible(show_prepaid)

        delivered = self.get_premises_delivered()
        self._delivery_date_label.setVisible(is_lessee and delivered is True)
        self.delivery_date.setVisible(is_lessee and delivered is True)
        self._undelivered_reason_label.setVisible(is_lessee and delivered is False)
        self.undelivered_reason.setVisible(is_lessee and delivered is False)

        # Shared status section switches cleanly between lessor and lessee controls.
        self._lease_status_label.setVisible(not is_lessee)
        self.lease_status_combo.setVisible(not is_lessee)
        self.status_description.setVisible(not is_lessee)
        self._lessee_term_label.setVisible(is_lessee)
        self.lessee_term_basis_combo.setVisible(is_lessee)
        self.lessee_term_description.setVisible(is_lessee)

        status = self.get_lease_status()
        descriptions = {
            "active": "合同继续履行：起诉主要针对欠租；如还要求解除合同或腾退房屋，请选择相应状态。",
            "terminated": "合同已解除：请填写解除日期；如房屋尚未返还，可选择“未腾退”，文书将请求返还房屋。",
            "request_termination": "请求解除：文书将增加解除合同的诉讼请求；如房屋未返还，可请求腾退。",
        }
        self.status_description.setText(
            descriptions.get(status, "请选择合同状态，以便生成相应的诉讼请求和事实表述。")
        )

        lessee_basis = self.get_lessee_termination_basis()
        lessee_desc = {
            "expired_and_returned": "租期已届满且不再续租：符合已交房情形下可主张退还押金。",
            "mutual_or_notified": "双方已协商或书面通知解除：请填写解除/退租日期及说明。",
            "request_termination_breach": "因出租人违约请求本案解除：请具体说明违约事由。",
            "active_continuing": "合同存续履行中：仅限确认出租人未交付时请求交房，不能直接主张退押金。",
        }
        self.lessee_term_description.setText(
            lessee_desc.get(lessee_basis, "请选择当前租赁合同终止或解除状态。")
        )

        show_term_date = (not is_lessee and status == "terminated") or (
            is_lessee and lessee_basis == LESSEE_TERM_MUTUAL
        )
        self._termination_label.setVisible(show_term_date)
        self.termination_date.setVisible(show_term_date)

        show_term_reason = is_lessee and lessee_basis in (
            LESSEE_TERM_MUTUAL,
            LESSEE_TERM_BREACH_REQUEST,
        )
        self._lessee_term_reason_label.setVisible(show_term_reason)
        self.lessee_termination_reason.setVisible(show_term_reason)

        show_returned = (not is_lessee) or (delivered is not False)
        self._returned_label.setVisible(show_returned)
        self._returned_row.setVisible(show_returned)

        # Lessee-only requirements. These depend on which lessee claims are
        # selected (and, for the deduction note, which refund status applies),
        # so a static star would be wrong in another claim combination.
        deposit_claim = LESSEE_CLAIM_DEPOSIT in claims
        prepaid_claim = LESSEE_CLAIM_PREPAID in claims
        termination_claim = LESSEE_CLAIM_TERMINATION in claims
        set_required(self._returned_label, is_lessee and (deposit_claim or prepaid_claim))
        set_required(self._deposit_paid_label, is_lessee and deposit_claim)
        set_required(self._deposit_amount_label, is_lessee and deposit_claim, self.deposit_amount)
        set_required(self._deposit_refund_status_label, is_lessee and deposit_claim)
        set_required(
            self._deposit_refund_amount_label,
            is_lessee and deposit_claim,
            self.deposit_refund_amount,
        )
        set_required(
            self._deposit_deduction_label,
            is_lessee
            and deposit_claim
            and self.get_deposit_refund_status() == DEPOSIT_REFUND_PARTIAL,
            self.deposit_deduction_note,
        )
        set_required(
            self._lessee_term_reason_label,
            is_lessee and termination_claim and show_term_reason,
            self.lessee_termination_reason,
        )

        self.special_claims_ref_body.setText(
            LESSEE_SPECIAL_CLAIMS_REFERENCE
            if is_lessee
            else RENTAL_SPECIAL_CLAIMS_REFERENCE
        )

    def _widget_for_focus_key(self, focus_key):
        if focus_key and focus_key.startswith("obligation:"):
            parts = focus_key.split(":")
            if len(parts) == 3:
                idx = int(parts[1])
                key = parts[2]
                cards = self._named_defendant_cards()
                if 0 <= idx < len(cards):
                    return self._obligation_rows[cards[idx]["party_id"]][1][key][1]
        mapping = {
            "rental_role": self.rental_role_combo,
            "property_address": self.property_address,
            "contract_date": self.contract_date,
            "lease_start": self.lease_start,
            "lease_end": self.lease_end,
            "monthly_rent": self.monthly_rent,
            "payment_cycle": self.payment_cycle,
            "arrears_start": self.arrears_start,
            "arrears_end": self.arrears_end,
            "arrears_amount": self.arrears_amount,
            "payment_status": self.payment_status_combo,
            "lease_status": self.lease_status_combo,
            "termination_date": self.termination_date,
            "defendant_obligations": self.defendant_obligations,
            "lessee_claims": next(iter(self._lessee_claim_checks.values())),
            "premises_delivered": self.premises_delivered_yes,
            "delivery_date": self.delivery_date,
            "deposit_paid": self.deposit_paid_yes,
            "deposit_amount": self.deposit_amount,
            "deposit_pay_date": self.deposit_pay_date,
            "deposit_refund_status": self.deposit_refund_status_combo,
            "deposit_deduction_note": self.deposit_deduction_note,
            "deposit_refund_amount": self.deposit_refund_amount,
            "prepaid_period": self.prepaid_period,
            "prepaid_refund_amount": self.prepaid_refund_amount,
            "premises_returned": self.returned_yes,
            "lessee_termination_basis": self.lessee_term_basis_combo,
            "lessee_termination_reason": self.lessee_termination_reason,
            "court_name": self.court_name,
        }
        return mapping.get(focus_key)

    def evaluate_current(self, *, require_court=False):
        return evaluate_rental_eligibility(
            rental_role=self.get_rental_role(),
            property_address=self.property_address.text(),
            contract_date=self.contract_date.text(),
            lease_start=self.lease_start.text(),
            lease_end=self.lease_end.text(),
            monthly_rent=self.monthly_rent.text(),
            payment_cycle=self.payment_cycle.text(),
            arrears_start=self.arrears_start.text(),
            arrears_end=self.arrears_end.text(),
            arrears_amount=self.arrears_amount.text(),
            payment_status=self.get_payment_status(),
            lease_status=self.get_lease_status(),
            termination_date=self.termination_date.text(),
            property_returned=self.get_property_returned(),
            lessee_claims=self.get_lessee_claims(),
            deposit_paid=self.get_deposit_paid(),
            deposit_amount=self.deposit_amount.text(),
            deposit_pay_date=self.deposit_pay_date.text(),
            deposit_refund_status=self.get_deposit_refund_status(),
            deposit_deduction_note=self.deposit_deduction_note.toPlainText(),
            deposit_refund_amount=self.deposit_refund_amount.text(),
            prepaid_period=self.prepaid_period.text(),
            prepaid_refund_amount=self.prepaid_refund_amount.text(),
            premises_delivered=self.get_premises_delivered(),
            delivery_date=self.delivery_date.text(),
            undelivered_reason=self.undelivered_reason.toPlainText(),
            premises_returned=self.get_property_returned(),
            lessee_termination_basis=self.get_lessee_termination_basis(),
            lessee_termination_reason=self.lessee_termination_reason.toPlainText(),
            defendant_obligation_rows=self.get_obligation_rows(),
            defendant_obligations=self.defendant_obligations.toPlainText(),
            court_name=self.court_name.text(),
            require_required_fields=True,
            require_court=require_court,
        )

    def _conditional_issue(self):
        eligibility = self.evaluate_current(require_court=False)
        if not eligibility.eligible:
            return eligibility.reason, self._widget_for_focus_key(eligibility.focus_key)
        return "", None

    def _refresh_conditional(self):
        self._update_status_rows()
        eligibility = self.evaluate_current(require_court=False)
        if not eligibility.eligible:
            _set_status(self.cond_hint, eligibility.reason)
            self.lessee_guidance_hint.setVisible(False)
        else:
            _set_status(self.cond_hint, "")
            self.lessee_guidance_hint.setText(eligibility.warning)
            self.lessee_guidance_hint.setVisible(bool(eligibility.warning))
        if self.get_rental_role() == RENTAL_ROLE_LESSEE:
            self._obligation_total.setVisible(False)
        else:
            _set_status(
                self._obligation_total,
                rental_obligation_total_hint(self.get_obligation_rows(), self.arrears_amount.text()),
            )
        self.completeChanged.emit()

    def isComplete(self):
        if not super().isComplete():
            return False
        return self.evaluate_current(require_court=False).eligible

    def validatePage(self):
        message, widget = self._conditional_issue()
        _set_status(self.cond_hint, message)
        if message:
            if widget is not None:
                widget.setFocus()
            return False
        return True

    # ------------------------------------------------------------------ #
    # State accessors (draft adapter and model builder)
    # ------------------------------------------------------------------ #

    def get_rental_role(self):
        return self.rental_role_combo.currentData()

    def set_rental_role(self, value):
        idx = self.rental_role_combo.findData(value)
        self.rental_role_combo.setCurrentIndex(idx if idx >= 0 else 0)

    def get_lease_status(self):
        return self.lease_status_combo.currentData()

    def get_payment_status(self):
        return self.payment_status_combo.currentData()

    def get_lessee_claims(self):
        return parse_lessee_claims(self.lessee_claims_edit.text())

    def set_lessee_claims(self, claims):
        codes = parse_lessee_claims(claims)
        self.lessee_claims_edit.setText(",".join(codes))

    def get_deposit_paid(self):
        return {0: False, 1: True}.get(self.deposit_paid_group.checkedId())

    def get_deposit_refund_status(self):
        return self.deposit_refund_status_combo.currentData()

    def get_premises_delivered(self):
        return {0: False, 1: True}.get(self.premises_delivered_group.checkedId())

    def get_lessee_termination_basis(self):
        return self.lessee_term_basis_combo.currentData()

    def _defendant_cards(self):
        wizard = self.wizard()
        return wizard.party_page.defendant_widgets if wizard is not None else []

    def _named_defendant_cards(self):
        return [card for card in self._defendant_cards() if card["name"].text().strip()]

    def sync_obligation_rows(self):
        """Keep input bound to its defendant card when earlier cards are removed."""
        cards = self._defendant_cards()
        current = {card["party_id"] for card in cards}
        for removed in self._obligation_rows.keys() - current:
            group, _ = self._obligation_rows.pop(removed)
            self._obligation_layout.removeWidget(group)
            group.deleteLater()
        show = len(self._named_defendant_cards()) > 1
        named_number = 0
        for card in cards:
            if card["party_id"] not in self._obligation_rows:
                self._obligation_rows[card["party_id"]] = self._add_obligation_row()
            group, edits = self._obligation_rows[card["party_id"]]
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
            ("scope", "义务范围"), ("rent_share", "责任核对金额（元）"),
        ):
            label = QLabel(caption)
            edit = QLineEdit()
            configure_lossless_input(edit, RENTAL_OBLIGATION_TEXT_LIMITS[key])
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
            state = self._obligation_rows.get(card["party_id"])
            rows.append({
                key: state[1][key][1].text().strip() if state else ""
                for key in RENTAL_OBLIGATION_TEXT_LIMITS
            })
        return rows

    def restore_obligation_rows(self, rows):
        from drafts.errors import DraftValidationError

        cards = self._defendant_cards()
        rows = checked_collection_records(rows, len(cards), RENTAL_OBLIGATION_TEXT_LIMITS, "责任分配记录")
        if rows and len(rows) != len(cards):
            raise DraftValidationError("责任分配记录须与被告一一对应，原有数据未更改。")
        if any(set(row) - set(RENTAL_OBLIGATION_TEXT_LIMITS) for row in rows):
            raise DraftValidationError("责任分配记录的字段不正确，原有数据未更改。")
        self.sync_obligation_rows()
        for card, row in zip(self._defendant_cards(), rows):
            _, edits = self._obligation_rows[card["party_id"]]
            for key, text in row.items():
                edits[key][1].setText(text)

    def get_property_returned(self):
        checked = self.returned_group.checkedId()
        if checked == 1:
            return True
        if checked == 0:
            return False
        return None
