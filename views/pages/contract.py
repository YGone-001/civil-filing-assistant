# File: views/pages/contract.py
# Purpose: Sales-contract claim page (seller payment recovery + movable-goods buyer).
# Encoding: UTF-8
"""Sales-contract claim page: seller tri-states/calculators and buyer movable-goods claims."""

from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)
from models.calculations import (
    CalculationError,
    calculate_daily_penalty,
    calculate_lpr_penalty,
    format_money,
    parse_decimal,
)
from models.validation import DateStatus, ValidationResult, ValidationStatus, parse_full_date
from utils.contract_security import (
    BUYER_BREACH_LABELS,
    BUYER_BREACH_QUALITY_DEFECT,
    BUYER_BREACH_TYPES,
    BUYER_CLAIMS,
    BUYER_CLAIM_LABELS,
    BUYER_CLAIM_PENALTY,
    BUYER_CLAIM_PRICE_REDUCTION,
    BUYER_CLAIM_REFUND,
    BUYER_CLAIM_TERMINATION,
    BUYER_DELIVERY_DEFECTIVE,
    BUYER_DELIVERY_LABELS,
    BUYER_DELIVERY_STATUSES,
    BUYER_TERMINATION_BASES,
    BUYER_TERMINATION_LABELS,
    BUYER_TERM_NOTIFIED,
    CONTRACT_GOODS_LABELS,
    CONTRACT_GOODS_TYPES,
    CONTRACT_ROLES,
    CONTRACT_ROLE_BUYER,
    CONTRACT_ROLE_LABELS,
    CONTRACT_ROLE_SELLER,
    evaluate_contract_eligibility,
    parse_buyer_claims,
)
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
from views.theme import (
    INFO_LABEL,
    REMINDER_LABEL,
    SECONDARY_BUTTON,
    SECTION_BOX,
    SPACING_MD,
    SPACING_SM,
    WARNING_LABEL,
)
from views.widgets import DateLineEdit

BUYER_SPECIAL_CLAIMS_REFERENCE = (
    "以下内容仅用于您在页面自行核对，不会保存入草稿，也不会写入任何生成的文书：\n"
    "1. 动产货物边界：本模板仅适用于设备、商品、材料、车辆等动产货物买卖纠纷；"
    "商品房、二手房等房屋／不动产买卖请另行准备起诉状或咨询专业人士。\n"
    "2. 质量异议检验期间（《民法典》第620–621条）：收货后应在约定检验期或合理期间内提出明确质量异议并保留书面、聊天或检测记录，避免因逾期通知丧失瑕疵救济权。\n"
    "3. 退货运费、检测费与“退一赔三”：鉴定检测费、退货运费等损失可在核实凭证后列入“违约金／赔偿损失”或使用“补充内容”；"
    "消费欺诈“退一赔三”／食品安全“十倍赔偿”等惩罚性赔偿因举证门槛高，本模板不自动生成计算，请人工评估后决定。"
)


def _compact_combo(combo):
    combo.setSizeAdjustPolicy(
        QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
    )
    combo.setMinimumContentsLength(12)
    return combo


class ContractClaimPage(_TitledPage):
    def __init__(self):
        super().__init__()
        self.set_page_title("填写案情与请求（买卖合同）")

        root = QVBoxLayout()

        # --- 一、原告身份与合同基本事实 --------------------------------------
        basics = _section(root, "一、原告身份与合同基本事实")

        self.contract_role_combo = _compact_combo(QComboBox())
        self.contract_role_combo.setAccessibleName("原告身份")
        self.contract_role_combo.setAccessibleDescription(
            "选择本案原告是出卖人（卖方）还是买受人（买方，仅限动产货物）"
        )
        self.contract_role_combo.addItem("— 请选择原告身份（诉讼地位）—", None)
        for role in CONTRACT_ROLES:
            self.contract_role_combo.addItem(CONTRACT_ROLE_LABELS[role], role)

        self.contract_date = DateLineEdit(restrict_future=True)
        self.contract_date.setPlaceholderText("格式 YYYY-MM-DD，如 2023-01-01")

        self.contract_name = QLineEdit()
        self.contract_name.setPlaceholderText("如: 产品购销合同")

        self.product_name = QLineEdit()
        self.product_name.setPlaceholderText("如: 10台联想电脑")

        self.total_amount = QLineEdit()
        self.total_amount.setPlaceholderText("单位：元，如 50000")
        _decimal_validator(self.total_amount)

        basics.addFullRow("原告身份（诉讼地位）*:", self.contract_role_combo)
        basics.addRow("合同签订日期*:", self.contract_date)
        basics.addRow("合同名称*:", self.contract_name)
        basics.addRow("产品名称及数量*:", self.product_name)
        basics.addRow("合同总金额(元)*:", self.total_amount)

        # Shared status / gate hints shown for both seller and buyer roles.
        self.cond_hint = QLabel("")
        self.cond_hint.setObjectName(WARNING_LABEL)
        self.cond_hint.setWordWrap(True)
        self.cond_hint.setVisible(False)
        root.addWidget(self.cond_hint)

        self.role_warning_hint = QLabel("")
        self.role_warning_hint.setObjectName(REMINDER_LABEL)
        self.role_warning_hint.setWordWrap(True)
        self.role_warning_hint.setVisible(False)
        root.addWidget(self.role_warning_hint)

        # --- 二A、履行与签收情况（出卖人模式显示） ----------------------------
        performance = _section(root, "二、履行与签收情况（出卖人填写）")
        self.seller_performance_box = performance.grid.parentWidget()

        self.delivery_date = DateLineEdit(restrict_future=True)
        self.delivery_date.setPlaceholderText("格式 YYYY-MM-DD，如 2023-02-01（已交货时必填）")

        # Delivery status is tri-state: an explicit "未确认" option is selected by
        # default so an untouched control means UNKNOWN, never "delivered".
        self.is_delivered_group = QButtonGroup(self)
        self.del_yes = QRadioButton("已交货")
        self.del_no = QRadioButton("未交货")
        self.del_unknown = QRadioButton("未确认")
        self.is_delivered_group.addButton(self.del_yes, 1)
        self.is_delivered_group.addButton(self.del_no, 0)
        self.is_delivered_group.addButton(self.del_unknown, 2)
        self.del_unknown.setChecked(True)
        del_layout = QHBoxLayout()
        del_layout.addWidget(self.del_yes)
        del_layout.addWidget(self.del_no)
        del_layout.addWidget(self.del_unknown)

        # Receipt status is tri-state as well. The negative option is a neutral
        # "未签收": a missing signature is not proof of an intentional refusal.
        self.is_signed_group = QButtonGroup(self)
        self.sign_yes = QRadioButton("已签收")
        self.sign_no = QRadioButton("未签收")
        self.sign_unknown = QRadioButton("未确认")
        self.is_signed_group.addButton(self.sign_yes, 1)
        self.is_signed_group.addButton(self.sign_no, 0)
        self.is_signed_group.addButton(self.sign_unknown, 2)
        self.sign_unknown.setChecked(True)
        sign_layout = QHBoxLayout()
        sign_layout.addWidget(self.sign_yes)
        sign_layout.addWidget(self.sign_no)
        sign_layout.addWidget(self.sign_unknown)

        self._delivery_date_label = required_label("交货日期:")
        performance.addRow(self._delivery_date_label, self.delivery_date)
        performance.addRow("交货状态:", del_layout)
        performance.addRow("签收状态:", sign_layout)

        # --- 三A、尚欠货款与违约金/逾期利息（出卖人模式显示） ----------------
        amounts = _section(root, "三、尚欠货款与违约金/逾期利息（出卖人填写）")
        self.seller_amounts_box = amounts.grid.parentWidget()

        self.unpaid_amount = QLineEdit()
        self.unpaid_amount.setPlaceholderText("单位：元，如 30000")
        _decimal_validator(self.unpaid_amount)

        self.penalty_amount = QLineEdit()
        self.penalty_amount.setPlaceholderText("单位：元，如 5000（留空表示无）")
        _decimal_validator(self.penalty_amount)

        self.penalty_warning = QLabel("")
        self.penalty_warning.setObjectName(REMINDER_LABEL)
        self.penalty_warning.setWordWrap(True)
        self.penalty_warning.setVisible(False)
        self.penalty_amount.textChanged.connect(self.update_penalty_warning)

        self.overdue_start = DateLineEdit(restrict_future=True)
        self.overdue_start.setPlaceholderText("格式 YYYY-MM-DD，如 2023-03-01")

        self.overdue_end = DateLineEdit(restrict_future=True)
        self.overdue_end.setPlaceholderText("格式 YYYY-MM-DD（留空默认今天）")

        self.lpr_value = QLineEdit("3.45")
        self.lpr_value.setPlaceholderText("LPR(%)，示例值需自行核实")
        _decimal_validator(self.lpr_value)

        self.lpr_multiple = QLineEdit("4")
        self.lpr_multiple.setPlaceholderText("倍数，如 4")
        _decimal_validator(self.lpr_multiple)

        self.calc_daily_btn = QPushButton("按日万五折算（辅助）")
        self.calc_daily_btn.setObjectName(SECONDARY_BUTTON)
        self.calc_daily_btn.setAccessibleName("按日万五折算违约金")
        self.calc_daily_btn.clicked.connect(self.calc_penalty_daily_5_per_10k)

        self.calc_lpr_btn = QPushButton("按 LPR×倍数折算（辅助）")
        self.calc_lpr_btn.setObjectName(SECONDARY_BUTTON)
        self.calc_lpr_btn.setAccessibleName("按LPR倍数折算违约金")
        self.calc_lpr_btn.clicked.connect(self.calc_penalty_by_lpr_multiple)

        calc_btn_layout = QHBoxLayout()
        calc_btn_layout.addWidget(self.calc_daily_btn)
        calc_btn_layout.addWidget(self.calc_lpr_btn)
        calc_btn_layout.addStretch()
        calc_btn_widget = QWidget()
        calc_btn_widget.setLayout(calc_btn_layout)

        # Auxiliary explanation: the buttons only fill in the penalty box from the
        # supplied principal/date/LPR figures; the result stays user-editable and
        # is never a final legal conclusion.
        self.calc_help = QLabel(
            "辅助计算仅依据上方填写的本金、逾期起止日与 LPR 估算，结果自动填入"
            "“违约金/逾期利息”框，可手动修改；最终是否支持及其数额由法院认定。"
            "LPR 与倍数是内置示例参数。请在使用前核实适用日期和官方利率。"
        )
        self.calc_help.setObjectName(INFO_LABEL)
        self.calc_help.setWordWrap(True)

        amounts.addRow("尚欠货款本金(元)*:", self.unpaid_amount)
        amounts.addRow("违约金/逾期利息(元):", self.penalty_amount)
        amounts.addRow("", self.penalty_warning)
        amounts.addRow("违约金计算起算:", self.overdue_start)
        amounts.addRow("违约金计算截止:", self.overdue_end)
        amounts.addRow("LPR(%)：", self.lpr_value)
        amounts.addRow("LPR倍数：", self.lpr_multiple)
        amounts.addRow("", calc_btn_widget)
        amounts.addRow(self.calc_help)
        add_facts_examples_button(self, amounts)

        # --- 二B、标的物范围与违约事实（买受人模式显示） -----------------------
        buyer_facts = _section(root, "二、标的物范围与违约事实（买受人填写）")
        self.buyer_facts_box = buyer_facts.grid.parentWidget()

        self.buyer_subject_combo = _compact_combo(QComboBox())
        self.buyer_subject_combo.setAccessibleName("买卖标的物类型")
        self.buyer_subject_combo.addItem("— 请选择标的物类型（动产／不动产）—", None)
        for goods in CONTRACT_GOODS_TYPES:
            self.buyer_subject_combo.addItem(CONTRACT_GOODS_LABELS[goods], goods)

        self.buyer_paid_amount = QLineEdit()
        _decimal_validator(self.buyer_paid_amount)
        self.buyer_paid_amount.setPlaceholderText("单位：元（如已付款请填写实付总额）")

        self.buyer_pay_date = DateLineEdit(restrict_future=True)
        self.buyer_pay_date.setPlaceholderText("格式 YYYY-MM-DD（选填）")

        self.buyer_delivery_combo = _compact_combo(QComboBox())
        self.buyer_delivery_combo.setAccessibleName("买方收货状态")
        self.buyer_delivery_combo.addItem("— 请选择收货状态 —", None)
        for status in BUYER_DELIVERY_STATUSES:
            self.buyer_delivery_combo.addItem(BUYER_DELIVERY_LABELS[status], status)

        self.buyer_breach_combo = _compact_combo(QComboBox())
        self.buyer_breach_combo.setAccessibleName("卖方违约类型")
        self.buyer_breach_combo.addItem("— 请选择卖方违约类型 —", None)
        for breach in BUYER_BREACH_TYPES:
            self.buyer_breach_combo.addItem(BUYER_BREACH_LABELS[breach], breach)

        self.buyer_breach_detail = QPlainTextEdit()
        self.buyer_breach_detail.setMaximumHeight(84)
        self.buyer_breach_detail.setPlaceholderText(
            "简要说明合同约定交货日期及卖方违约事实（如：约定2025-03-01交货，至今未发；或收货后发现型号不符、无法正常开机）"
        )

        self.quality_notified_group = QButtonGroup(self)
        self.quality_notified_yes = QRadioButton("已在检验期/合理期内提出异议")
        self.quality_notified_no = QRadioButton("未在期限内提出异议")
        self.quality_notified_unknown = QRadioButton("未确认")
        self.quality_notified_group.addButton(self.quality_notified_yes, 1)
        self.quality_notified_group.addButton(self.quality_notified_no, 0)
        self.quality_notified_group.addButton(self.quality_notified_unknown, 2)
        self.quality_notified_unknown.setChecked(True)
        q_layout = QHBoxLayout()
        q_layout.setContentsMargins(0, 0, 0, 0)
        q_layout.addWidget(self.quality_notified_yes)
        q_layout.addWidget(self.quality_notified_no)
        q_layout.addWidget(self.quality_notified_unknown)
        q_layout.addStretch(1)
        self._quality_notified_row = QWidget()
        self._quality_notified_row.setLayout(q_layout)
        self._quality_notified_label = required_label("是否及时提出质量异议*:")

        self.buyer_objection_date = DateLineEdit(restrict_future=True)
        self.buyer_objection_date.setPlaceholderText("格式 YYYY-MM-DD（提出异议时选填）")
        self._buyer_objection_label = QLabel("提出质量异议日期(选填):")

        self.buyer_demand_record = QPlainTextEdit()
        self.buyer_demand_record.setMaximumHeight(72)
        self.buyer_demand_record.setPlaceholderText("如：2025年4月多次通过微信和书面函件催告交货／退货退款（选填）")

        buyer_facts.addFullRow("标的物类型（范围核对）*:", self.buyer_subject_combo)
        self._buyer_paid_label = required_label("已付货款总额(元):")
        buyer_facts.addRow(self._buyer_paid_label, self.buyer_paid_amount)
        buyer_facts.addRow("付款日期(选填):", self.buyer_pay_date)
        buyer_facts.addFullRow("目前交货状态*:", self.buyer_delivery_combo)
        buyer_facts.addFullRow("卖方违约类型*:", self.buyer_breach_combo)
        buyer_facts.addFullRow("违约事实具体说明*:", self.buyer_breach_detail)
        buyer_facts.addFullRow(self._quality_notified_label, self._quality_notified_row)
        buyer_facts.addRow(self._buyer_objection_label, self.buyer_objection_date)
        buyer_facts.addFullRow("催告/沟通情况(选填):", self.buyer_demand_record)

        # --- 三B、买受人诉讼请求与金额核对（买受人模式显示） -------------------
        buyer_claims = _section(root, "三、买受人诉讼请求与金额核对（买受人填写）")
        self.buyer_claims_box = buyer_claims.grid.parentWidget()

        self.buyer_claims_edit = QLineEdit(self)
        self.buyer_claims_edit.setAccessibleName("买受人诉求选项")
        self.buyer_claims_edit.setVisible(False)
        self._syncing_buyer_claims = False
        self._buyer_claim_checks = {}
        checks_container = QWidget()
        checks_layout = QVBoxLayout(checks_container)
        checks_layout.setContentsMargins(0, 0, 0, 0)
        checks_layout.setSpacing(4)
        for code in BUYER_CLAIMS:
            cb = QCheckBox(BUYER_CLAIM_LABELS[code])
            cb.toggled.connect(self._on_buyer_claim_toggled)
            checks_layout.addWidget(cb)
            self._buyer_claim_checks[code] = cb
        self.buyer_claims_edit.textChanged.connect(self._on_buyer_claims_text_changed)

        self.buyer_term_basis_combo = _compact_combo(QComboBox())
        self.buyer_term_basis_combo.setAccessibleName("合同解除依据")
        self.buyer_term_basis_combo.addItem("— 请选择解除依据 —", None)
        for basis in BUYER_TERMINATION_BASES:
            self.buyer_term_basis_combo.addItem(BUYER_TERMINATION_LABELS[basis], basis)
        self._buyer_term_basis_label = required_label("解除合同依据*:")

        self.buyer_termination_date = DateLineEdit(restrict_future=True)
        self.buyer_termination_date.setPlaceholderText("格式 YYYY-MM-DD（已发解除通知时必填）")
        self._buyer_term_date_label = required_label("解除通知发出/送达日期*:")

        self.buyer_refund_amount = QLineEdit()
        _decimal_validator(self.buyer_refund_amount)
        self.buyer_refund_amount.setPlaceholderText("不能超过原告已付货款总额")
        self._buyer_refund_label = required_label("主张退还货款本金(元)*:")

        self.buyer_price_reduction_amount = QLineEdit()
        _decimal_validator(self.buyer_price_reduction_amount)
        self.buyer_price_reduction_amount.setPlaceholderText("保留货物前提下主张减少或退还的差价")
        self._buyer_price_red_label = required_label("质量减价／退还差价(元)*:")

        self.buyer_penalty_amount = QLineEdit()
        _decimal_validator(self.buyer_penalty_amount)
        self.buyer_penalty_amount.setPlaceholderText("人工核实凭证后填写违约金或赔偿损失总额")
        self._buyer_penalty_label = required_label("违约金／赔偿损失(元)*:")

        buyer_claims.addFullRow("诉讼请求勾选（可多选）*:", checks_container)
        buyer_claims.addFullRow(self._buyer_term_basis_label, self.buyer_term_basis_combo)
        buyer_claims.addRow(self._buyer_term_date_label, self.buyer_termination_date)
        buyer_claims.addRow(self._buyer_refund_label, self.buyer_refund_amount)
        buyer_claims.addRow(self._buyer_price_red_label, self.buyer_price_reduction_amount)
        buyer_claims.addRow(self._buyer_penalty_label, self.buyer_penalty_amount)

        self.buyer_reference_box = QGroupBox("买受人维权核对提示（仅页面阅读，不写入文书）")
        self.buyer_reference_box.setObjectName(SECTION_BOX)
        ref_layout = QVBoxLayout(self.buyer_reference_box)
        ref_layout.setContentsMargins(SPACING_MD, SPACING_SM, SPACING_MD, SPACING_MD)
        ref_layout.setSpacing(SPACING_SM)
        ref_hdr = QHBoxLayout()
        self.buyer_reference_toggle = QPushButton("展开动产买方举证与检验期说明")
        self.buyer_reference_toggle.setObjectName(SECONDARY_BUTTON)
        self.buyer_reference_toggle.setCheckable(True)
        self.buyer_reference_toggle.toggled.connect(self._on_buyer_ref_toggled)
        ref_hdr.addWidget(self.buyer_reference_toggle)
        ref_hdr.addStretch(1)
        ref_layout.addLayout(ref_hdr)
        self.buyer_reference_body = QLabel(BUYER_SPECIAL_CLAIMS_REFERENCE)
        self.buyer_reference_body.setObjectName(INFO_LABEL)
        self.buyer_reference_body.setWordWrap(True)
        self.buyer_reference_body.setVisible(False)
        ref_layout.addWidget(self.buyer_reference_body)
        root.addWidget(self.buyer_reference_box)

        add_supplement_section(self, root, "c", enable_lawyer_fee_quick_fill=True)

        # --- 四、建议管辖法院 ------------------------------------------------
        court = _section(root, "四、建议管辖法院")

        self.court_name = QLineEdit()
        self.court_name.setPlaceholderText("如: 广州市天河区人民法院")
        court.addRow("建议管辖法院*:", self.court_name)

        self.setLayout(_wrap_in_scroll(root, section_navigation=True))
        _set_page_form_accessibility(self)

        self.registerField("c_contract_date*", self.contract_date)
        self.registerField("c_contract_name*", self.contract_name)
        self.registerField("c_product_name*", self.product_name)
        self.registerField("c_total_amount*", self.total_amount)
        # Seller/buyer conditional inputs validated by the shared evaluator.
        self.registerField("c_delivery_date", self.delivery_date)
        self.registerField("c_unpaid_amount", self.unpaid_amount)
        self.registerField("c_penalty_amount", self.penalty_amount)
        self.registerField("c_court_name*", self.court_name)
        self.registerField("c_overdue_start", self.overdue_start)
        self.registerField("c_overdue_end", self.overdue_end)
        self.registerField("c_lpr_value", self.lpr_value)
        self.registerField("c_lpr_multiple", self.lpr_multiple)
        # Buyer A4 fields.
        self.registerField("c_buyer_claims", self.buyer_claims_edit)
        self.registerField("c_buyer_paid_amount", self.buyer_paid_amount)
        self.registerField("c_buyer_pay_date", self.buyer_pay_date)
        self.registerField("c_buyer_breach_detail", self.buyer_breach_detail, "plainText")
        self.registerField("c_buyer_objection_date", self.buyer_objection_date)
        self.registerField("c_buyer_termination_date", self.buyer_termination_date)
        self.registerField("c_buyer_refund_amount", self.buyer_refund_amount)
        self.registerField("c_buyer_price_reduction_amount", self.buyer_price_reduction_amount)
        self.registerField("c_buyer_penalty_amount", self.buyer_penalty_amount)
        self.registerField("c_buyer_demand_record", self.buyer_demand_record, "plainText")

        # Keep visibility, hints & Next-button state in sync.
        self.contract_role_combo.currentIndexChanged.connect(self._refresh_conditional)
        self.buyer_subject_combo.currentIndexChanged.connect(self._refresh_conditional)
        self.buyer_delivery_combo.currentIndexChanged.connect(self._refresh_conditional)
        self.buyer_breach_combo.currentIndexChanged.connect(self._refresh_conditional)
        self.buyer_term_basis_combo.currentIndexChanged.connect(self._refresh_conditional)
        self.is_delivered_group.buttonToggled.connect(lambda *_: self._refresh_conditional())
        self.is_signed_group.buttonToggled.connect(lambda *_: self._refresh_conditional())
        self.quality_notified_group.buttonToggled.connect(lambda *_: self._refresh_conditional())
        self.buyer_breach_detail.textChanged.connect(lambda *_: self._refresh_conditional())
        for widget in (
            self.contract_date,
            self.contract_name,
            self.product_name,
            self.total_amount,
            self.delivery_date,
            self.unpaid_amount,
            self.buyer_paid_amount,
            self.buyer_pay_date,
            self.buyer_objection_date,
            self.buyer_termination_date,
            self.buyer_refund_amount,
            self.buyer_price_reduction_amount,
            self.buyer_penalty_amount,
            self.court_name,
        ):
            widget.textChanged.connect(lambda *_: self._refresh_conditional())

        # Auxiliary-calculation provenance: the generated claim may only state
        # a cutoff date while the penalty amount is the untouched result of a
        # calculator run with unchanged inputs. Any later manual edit (of the
        # amount or of a calculation input) clears the recorded basis.
        self._penalty_calc_basis = None
        self._applying_penalty_calc = False
        for widget in (self.unpaid_amount, self.overdue_start, self.overdue_end,
                       self.lpr_value, self.lpr_multiple):
            widget.textChanged.connect(self._invalidate_penalty_basis)
        self.penalty_amount.textChanged.connect(self._on_penalty_amount_edited)
        self._refresh_conditional()

    def _on_buyer_ref_toggled(self, checked):
        expanded = bool(checked)
        self.buyer_reference_body.setVisible(expanded)
        self.buyer_reference_toggle.setText(
            "收起动产买方举证与检验期说明" if expanded else "展开动产买方举证与检验期说明"
        )

    def _on_buyer_claim_toggled(self, *_):
        if self._syncing_buyer_claims:
            return
        self._syncing_buyer_claims = True
        try:
            selected = [
                code for code in BUYER_CLAIMS
                if self._buyer_claim_checks[code].isChecked()
            ]
            self.buyer_claims_edit.setText(",".join(selected))
        finally:
            self._syncing_buyer_claims = False
        self._refresh_conditional()

    def _on_buyer_claims_text_changed(self, text):
        if self._syncing_buyer_claims:
            return
        self._syncing_buyer_claims = True
        try:
            codes = set(parse_buyer_claims(text))
            for code, cb in self._buyer_claim_checks.items():
                cb.setChecked(code in codes)
        finally:
            self._syncing_buyer_claims = False
        self._refresh_conditional()

    def _update_role_rows(self):
        role = self.get_contract_role()
        is_buyer = role == CONTRACT_ROLE_BUYER
        self.seller_performance_box.setVisible(not is_buyer)
        self.seller_amounts_box.setVisible(not is_buyer)
        self.buyer_facts_box.setVisible(is_buyer)
        self.buyer_claims_box.setVisible(is_buyer)
        self.buyer_reference_box.setVisible(is_buyer)
        if not is_buyer and self.buyer_reference_toggle.isChecked():
            self.buyer_reference_toggle.setChecked(False)

        # Seller: the delivery date is only mandatory once delivery is confirmed.
        set_required(
            self._delivery_date_label,
            not is_buyer and self.get_flags()["is_delivered"] is True,
            self.delivery_date,
        )

        show_quality = is_buyer and (
            self.get_buyer_breach_type() == BUYER_BREACH_QUALITY_DEFECT
            or self.get_buyer_delivery_status() == BUYER_DELIVERY_DEFECTIVE
        )
        self._quality_notified_label.setVisible(show_quality)
        self._quality_notified_row.setVisible(show_quality)
        self._buyer_objection_label.setVisible(show_quality)
        self.buyer_objection_date.setVisible(show_quality)

        claims = self.get_buyer_claims()
        show_term = is_buyer and BUYER_CLAIM_TERMINATION in claims
        self._buyer_term_basis_label.setVisible(show_term)
        self.buyer_term_basis_combo.setVisible(show_term)
        show_term_date = show_term and self.get_buyer_termination_basis() == BUYER_TERM_NOTIFIED
        self._buyer_term_date_label.setVisible(show_term_date)
        self.buyer_termination_date.setVisible(show_term_date)

        show_refund = is_buyer and BUYER_CLAIM_REFUND in claims
        self._buyer_refund_label.setVisible(show_refund)
        self.buyer_refund_amount.setVisible(show_refund)

        show_price_red = is_buyer and BUYER_CLAIM_PRICE_REDUCTION in claims
        self._buyer_price_red_label.setVisible(show_price_red)
        self.buyer_price_reduction_amount.setVisible(show_price_red)

        show_penalty = is_buyer and BUYER_CLAIM_PENALTY in claims
        self._buyer_penalty_label.setVisible(show_penalty)
        self.buyer_penalty_amount.setVisible(show_penalty)

        # Buyer: the paid total is only mandatory for refund / price-reduction
        # claims; other claim combinations can legitimately leave it blank.
        set_required(
            self._buyer_paid_label,
            is_buyer
            and (
                BUYER_CLAIM_REFUND in claims
                or BUYER_CLAIM_PRICE_REDUCTION in claims
            ),
            self.buyer_paid_amount,
        )

    def evaluate_current(self, *, require_required_fields=False, require_court=False):
        flags = self.get_flags()
        return evaluate_contract_eligibility(
            contract_role=self.get_contract_role(),
            contract_date=self.contract_date.text(),
            contract_name=self.contract_name.text(),
            product_name=self.product_name.text(),
            total_amount=self.total_amount.text(),
            delivery_date=self.delivery_date.text(),
            is_delivered=flags["is_delivered"],
            is_signed=flags["is_signed"],
            unpaid_amount=self.unpaid_amount.text(),
            buyer_subject_type=self.get_buyer_subject_type(),
            buyer_delivery_status=self.get_buyer_delivery_status(),
            buyer_breach_type=self.get_buyer_breach_type(),
            buyer_quality_notified=self.get_buyer_quality_notified(),
            buyer_termination_basis=self.get_buyer_termination_basis(),
            buyer_claims=self.get_buyer_claims(),
            buyer_paid_amount=self.buyer_paid_amount.text(),
            buyer_pay_date=self.buyer_pay_date.text(),
            buyer_breach_detail=self.buyer_breach_detail.toPlainText(),
            buyer_objection_date=self.buyer_objection_date.text(),
            buyer_termination_date=self.buyer_termination_date.text(),
            buyer_refund_amount=self.buyer_refund_amount.text(),
            buyer_price_reduction_amount=self.buyer_price_reduction_amount.text(),
            buyer_penalty_amount=self.buyer_penalty_amount.text(),
            court_name=self.court_name.text(),
            require_required_fields=require_required_fields,
            require_court=require_court,
        )

    def _conditional_issue(self):
        """Return a message when a scenario-specific requirement is unmet."""
        eligibility = self.evaluate_current(
            require_required_fields=False,
            require_court=False,
        )
        return "" if eligibility.eligible else eligibility.reason

    def _refresh_conditional(self):
        self._update_role_rows()
        eligibility = self.evaluate_current(
            require_required_fields=False,
            require_court=False,
        )
        if not eligibility.eligible:
            _set_status(self.cond_hint, eligibility.reason)
            _set_status(self.role_warning_hint, "")
        else:
            _set_status(self.cond_hint, "")
            _set_status(self.role_warning_hint, eligibility.warning)
        self.completeChanged.emit()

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
            "contract_role": self.contract_role_combo,
            "delivery_date": self.delivery_date,
            "unpaid_amount": self.unpaid_amount,
            "buyer_subject_type": self.buyer_subject_combo,
            "buyer_delivery_status": self.buyer_delivery_combo,
            "buyer_breach_type": self.buyer_breach_combo,
            "buyer_breach_detail": self.buyer_breach_detail,
            "buyer_termination_basis": self.buyer_term_basis_combo,
            "buyer_termination_date": self.buyer_termination_date,
            "buyer_paid_amount": self.buyer_paid_amount,
            "buyer_pay_date": self.buyer_pay_date,
            "buyer_objection_date": self.buyer_objection_date,
            "buyer_refund_amount": self.buyer_refund_amount,
            "buyer_price_reduction_amount": self.buyer_price_reduction_amount,
            "buyer_penalty_amount": self.buyer_penalty_amount,
            "court_name": self.court_name,
            "is_delivered": self.is_delivered_group.checkedButton() or self.del_unknown,
            "contract_date": self.contract_date,
            "contract_name": self.contract_name,
            "product_name": self.product_name,
            "total_amount": self.total_amount,
            "buyer_quality_notified": self.quality_notified_group.checkedButton() or self.quality_notified_unknown,
            "buyer_claims": next(iter(self._buyer_claim_checks.values()), None),
        }
        return focus_map.get(focus_key)

    def validatePage(self):
        eligibility = self.evaluate_current(
            require_required_fields=True,
            require_court=True,
        )
        if not eligibility.eligible:
            _set_status(self.cond_hint, eligibility.reason)
            target = self._widget_for_focus_key(eligibility.focus_key)
            if target is not None:
                target.setFocus()
            return False
        return True

    @staticmethod
    def _tri_state(group, yes_id=1, no_id=0):
        """Map a radio group to ``True`` / ``False`` / ``None`` (unconfirmed)."""
        checked = group.checkedId()
        if checked == yes_id:
            return True
        if checked == no_id:
            return False
        return None

    def get_flags(self):
        """Return tri-state delivery/receipt flags.

        ``None`` means the fact has not been confirmed by the user; it must never
        be coerced into ``False`` or ``True`` downstream.
        """
        return {
            "is_delivered": self._tri_state(self.is_delivered_group),
            "is_signed": self._tri_state(self.is_signed_group),
        }

    def get_contract_role(self):
        return self.contract_role_combo.currentData()

    def set_contract_role(self, role):
        idx = self.contract_role_combo.findData(role)
        self.contract_role_combo.setCurrentIndex(idx if idx >= 0 else 0)

    def get_buyer_subject_type(self):
        return self.buyer_subject_combo.currentData()

    def get_buyer_delivery_status(self):
        return self.buyer_delivery_combo.currentData()

    def get_buyer_breach_type(self):
        return self.buyer_breach_combo.currentData()

    def get_buyer_quality_notified(self):
        return self._tri_state(self.quality_notified_group)

    def get_buyer_termination_basis(self):
        return self.buyer_term_basis_combo.currentData()

    def get_buyer_claims(self):
        return parse_buyer_claims(self.buyer_claims_edit.text())

    def set_buyer_claims(self, claims):
        codes = parse_buyer_claims(claims)
        self._syncing_buyer_claims = True
        try:
            for code, cb in self._buyer_claim_checks.items():
                cb.setChecked(code in codes)
            self.buyer_claims_edit.setText(",".join(codes))
        finally:
            self._syncing_buyer_claims = False
        self._refresh_conditional()

    def update_penalty_warning(self):
        text = self.penalty_amount.text().strip()
        if not text:
            _set_status(self.penalty_warning, "")
            return
        # Shared finite-Decimal validation: NaN/Infinity/negative never read as
        # a valid monetary value; the text stays visible and editable.
        try:
            value = parse_decimal(text, "违约金/逾期利息")
        except CalculationError:
            _set_status(self.penalty_warning, "违约金/逾期利息应为数字，请核对。")
            return
        if value < 0:
            _set_status(self.penalty_warning, "违约金/逾期利息不应为负数，请核对。")
            return
        # No fixed ratio is asserted as a legal ceiling; whether a penalty is
        # excessive is decided by the court in light of the contract and actual
        # loss, so only a neutral manual-review reminder is shown.
        _set_status(
            self.penalty_warning,
            "提示：违约金（或逾期付款利息）是否过高、可否调整，由法院结合合同约定与实际损失判断，"
            "本工具不作绝对判断，请在提交前人工核对。",
        )

    def _resolve_overdue_cutoff(self):
        """Resolve the penalty calculators' date interval explicitly.

        Returns ``(start, cutoff, error_result)``. Dates go through the shared
        full-date validation, so malformed input is distinguished from blank
        input: an unparseable explicit cutoff is reported as an error instead
        of silently falling back to today's date, while a blank cutoff keeps
        the existing calculation-day contract. Never raises.
        """
        import datetime

        start_result = parse_full_date(self.overdue_start.text())
        if start_result.status != DateStatus.VALID:
            status = (
                ValidationStatus.REQUIRED_MISSING
                if start_result.status == DateStatus.EMPTY
                else ValidationStatus.INVALID_FORMAT
            )
            return None, None, ValidationResult(
                "c_overdue_start", status, "OVERDUE_START_INVALID",
                "请填写正确的逾期起算日（格式 YYYY-MM-DD）。",
            )
        start = start_result.value

        end_result = parse_full_date(self.overdue_end.text())
        if end_result.status == DateStatus.EMPTY:
            cutoff = datetime.date.today()
        elif end_result.status == DateStatus.VALID:
            cutoff = end_result.value
        else:
            return None, None, ValidationResult(
                "c_overdue_end", ValidationStatus.INVALID_FORMAT, "OVERDUE_END_INVALID",
                "违约金计算截止日格式无法识别（格式 YYYY-MM-DD），请修正后再计算。",
            )
        if cutoff < start:
            return None, None, ValidationResult(
                "c_overdue_end", ValidationStatus.INVALID_RANGE, "OVERDUE_REVERSED",
                "违约金计算截止日早于起算日，请核对后重新填写。",
            )
        return start, cutoff, None

    def _invalidate_penalty_basis(self, *_):
        """A manual edit of a calculation input invalidates the recorded basis."""
        if self._applying_penalty_calc:
            return
        self._penalty_calc_basis = None

    def _on_penalty_amount_edited(self, *_):
        self.update_penalty_warning()
        if not self._applying_penalty_calc:
            self._penalty_calc_basis = None

    def _apply_calculated_penalty(self, text, method, cutoff):
        """Fill the penalty box from an auxiliary calculator and record its basis."""
        self._applying_penalty_calc = True
        try:
            self.penalty_amount.setText(text)
        finally:
            self._applying_penalty_calc = False
        self._penalty_calc_basis = {"method": method, "cutoff": cutoff.isoformat()}
        self.update_penalty_warning()

    def get_penalty_calc_basis(self):
        """Return the recorded auxiliary-calculation basis, or ``None``.

        The basis exists only while the penalty amount is the untouched result
        of a calculator run with unchanged inputs; it carries the calculation
        method and the cutoff date that computation actually used, so the
        exported claim can describe it truthfully.
        """
        if not self._penalty_calc_basis:
            return None
        return dict(self._penalty_calc_basis)

    def calc_penalty_daily_5_per_10k(self):
        """Thin adapter: read inputs, call the pure calculator, show or record."""
        from views import dialogs
        try:
            start, cutoff, error = self._resolve_overdue_cutoff()
            if error is not None:
                dialogs.warning(self, "提示", error.message)
                return
            result = calculate_daily_penalty(self.unpaid_amount.text(), start, cutoff)
        except CalculationError as exc:
            dialogs.warning(self, "提示", str(exc))
            return
        except Exception:
            dialogs.warning(self, "提示", "请先填写有效的“尚欠货款本金(元)”与日期(YYYY-MM-DD)。")
            return
        self._apply_calculated_penalty(format_money(result.amount), result.method, result.cutoff)

    def calc_penalty_by_lpr_multiple(self):
        """Thin adapter: read inputs, call the pure calculator, show or record."""
        from views import dialogs
        try:
            start, cutoff, error = self._resolve_overdue_cutoff()
            if error is not None:
                dialogs.warning(self, "提示", error.message)
                return
            result = calculate_lpr_penalty(
                self.unpaid_amount.text(),
                self.lpr_value.text(),
                self.lpr_multiple.text(),
                start,
                cutoff,
            )
        except CalculationError as exc:
            dialogs.warning(self, "提示", str(exc))
            return
        except Exception:
            dialogs.warning(self, "提示", "请先填写有效的本金、LPR、倍数与日期(YYYY-MM-DD)。")
            return
        self._apply_calculated_penalty(format_money(result.amount), result.method, result.cutoff)
