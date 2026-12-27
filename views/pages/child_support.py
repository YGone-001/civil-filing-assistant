# File: views/pages/child_support.py
# Purpose: Independent child-support claim page (arrears & standard increase,
#          minor via statutory rep or adult high-school student in own name).
# Encoding: UTF-8
"""Independent child-support claim page (抚养费纠纷).

Scoped strictly to:
1. Post-divorce-registration arrears owed under a registered divorce agreement; OR
2. Requesting an increase (or initial post-divorce order where prior agreement
   stipulated zero/no support) of child-support standard.

Supports a single minor child represented by one confirmed statutory
representative, OR an adult child (18+) with full litigation capacity still
enrolled in high school or below (suing in own name without a statutory rep).
One shared evaluator (:mod:`utils.child_support_security`) drives on-page
guidance, ``isComplete()``, and the presenter export gate.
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

from drafts.schema import MAX_REPAYMENT_ROWS, REPAYMENT_TEXT_LIMITS
from models.field_registry import TEXT_LIMIT
from models.calculations import CalculationError, format_money, parse_decimal, quantize_money
from models.case_model import (
    SERVICE_ADDRESS_SOURCE_LABELS,
    SERVICE_ADDRESS_SOURCES,
    STATUTORY_REP_TEXT_LIMITS,
)
from utils.child_support_security import (
    CAPACITY_ADULT_HIGH_SCHOOL,
    CAPACITY_MINOR,
    CLAIM_MODE_ARREARS,
    CLAIM_MODE_INCREASE,
    CLAIM_MODE_LABELS,
    CLAIM_MODES,
    ENFORCEMENT_BASIS_LABELS,
    ENFORCEMENT_BASIS_TYPES,
    INCREASE_GROUND_LABELS,
    INCREASE_GROUNDS,
    PLAINTIFF_CAPACITIES,
    PLAINTIFF_CAPACITY_LABELS,
    PRIOR_INSTRUMENT_AGREEMENT,
    PRIOR_INSTRUMENT_COURT,
    PRIOR_INSTRUMENT_LABELS,
    PRIOR_INSTRUMENT_TYPES,
    evaluate_child_support_eligibility,
    parse_increase_grounds,
)
from views import dialogs
from views.pages.base import _TitledPage
from views.pages.common import (
    _PHONE_INPUT_PATTERN,
    _decimal_validator,
    _section,
    _set_label_field_accessibility,
    _set_page_form_accessibility,
    _set_status,
    _wrap_in_scroll,
    required_label,
    set_label_text,
    set_required,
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
from views.widgets import (DateLineEdit, configure_lossless_input, configure_lossless_table,
                           collection_has_capacity, checked_collection_records)


class ChildSupportClaimPage(_TitledPage):
    def __init__(self):
        super().__init__()
        self.set_page_title("填写案情与请求（抚养费纠纷）")

        root = QVBoxLayout()

        self.scope_notice = QLabel(
            "【适用范围提示】当前「抚养费纠纷」适用于父母离婚后，"
            "追索离婚协议约定已到期未付抚养费，或因实际需要变化请求增加（确定）抚养费标准。"
            "未满 18 周岁未成年子女由经确认的法定代理人代为起诉（支持 1–5 名同一法定代理人直接抚养的未成年子女合并起诉）；"
            "已满 18 周岁、具备完全行为能力且尚在校接受高中及其以下学历教育的成年子女，须由本人单独起诉。"
            "已有法院判决／调解／公证执行文书而仅追索既定欠款时，应核对申请强制执行；"
            "但依原判决／调解／协议请求增加未来抚养费标准的，可依法另行起诉。"
        )
        self.scope_notice.setObjectName(REMINDER_LABEL)
        self.scope_notice.setWordWrap(True)
        root.addWidget(self.scope_notice)

        # --- 一、诉求模式、原告资格与离婚材料核对 -----------------------------
        gate_sec = _section(root, "一、诉求模式、原告资格与离婚材料核对")

        self.claim_mode_combo = QComboBox()
        self.claim_mode_combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.claim_mode_combo.setMinimumContentsLength(12)
        self.claim_mode_combo.setAccessibleName("抚养费诉求类型")
        self.claim_mode_combo.setAccessibleDescription(
            "区分追索历史已到期未付抚养费，或请求增加／确定抚养费标准"
        )
        self.claim_mode_combo.addItem("— 请选择诉求类型 —", None)
        for value in CLAIM_MODES:
            self.claim_mode_combo.addItem(CLAIM_MODE_LABELS[value], value)

        self.capacity_combo = QComboBox()
        self.capacity_combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.capacity_combo.setMinimumContentsLength(12)
        self.capacity_combo.setAccessibleName("原告年龄与学历状态")
        self.capacity_combo.setAccessibleDescription(
            "区分未满18周岁未成年人、18周岁以上高中及以下在校成年子女或其他成年情形"
        )
        self.capacity_combo.addItem("— 请选择原告年龄与学历状态 —", None)
        for value in PLAINTIFF_CAPACITIES:
            self.capacity_combo.addItem(PLAINTIFF_CAPACITY_LABELS[value], value)

        self.adult_hs_group = QButtonGroup(self)
        self.adult_hs_yes = QRadioButton("是（高中/中职等在校）")
        self.adult_hs_no = QRadioButton("否（大学/大专或已离校）")
        self.adult_hs_unknown = QRadioButton("未确认")
        hs_layout = QHBoxLayout()
        hs_layout.setContentsMargins(0, 0, 0, 0)
        for button, ident in (
            (self.adult_hs_yes, 1),
            (self.adult_hs_no, 0),
            (self.adult_hs_unknown, 2),
        ):
            self.adult_hs_group.addButton(button, ident)
            hs_layout.addWidget(button)
        hs_layout.addStretch(1)
        self.adult_hs_unknown.setChecked(True)
        self._hs_enrolled_label = required_label("高中及以下在校*:")
        self._hs_enrolled_row = QWidget()
        self._hs_enrolled_row.setLayout(hs_layout)

        self.adult_indep_group = QButtonGroup(self)
        self.adult_indep_yes = QRadioButton("已能够独立生活")
        self.adult_indep_no = QRadioButton("尚未能独立生活")
        self.adult_indep_unknown = QRadioButton("未确认")
        indep_layout = QHBoxLayout()
        indep_layout.setContentsMargins(0, 0, 0, 0)
        for button, ident in (
            (self.adult_indep_yes, 1),
            (self.adult_indep_no, 0),
            (self.adult_indep_unknown, 2),
        ):
            self.adult_indep_group.addButton(button, ident)
            indep_layout.addWidget(button)
        indep_layout.addStretch(1)
        self.adult_indep_unknown.setChecked(True)
        self._adult_indep_label = required_label("是否已独立生活*:")
        self._adult_indep_row = QWidget()
        self._adult_indep_row.setLayout(indep_layout)

        self.divorce_reg_group = QButtonGroup(self)
        self.divorce_reg_yes = QRadioButton("是")
        self.divorce_reg_no = QRadioButton("否")
        self.divorce_reg_unknown = QRadioButton("未确认")
        reg_layout = QHBoxLayout()
        reg_layout.setContentsMargins(0, 0, 0, 0)
        for button, ident in (
            (self.divorce_reg_yes, 1),
            (self.divorce_reg_no, 0),
            (self.divorce_reg_unknown, 2),
        ):
            self.divorce_reg_group.addButton(button, ident)
            reg_layout.addWidget(button)
        self.divorce_reg_unknown.setChecked(True)
        self._divorce_reg_label = required_label("是否已办理离婚登记*:")

        self.divorce_reg_date = DateLineEdit(restrict_future=True)
        self.divorce_reg_date.setPlaceholderText("格式 YYYY-MM-DD，如 2023-10-15")
        self._divorce_date_label = required_label("离婚登记日期*:")

        self.agreement_date = DateLineEdit(restrict_future=True)
        self.agreement_date.setPlaceholderText("格式 YYYY-MM-DD（选填）")

        self.enforcement_basis_combo = QComboBox()
        self.enforcement_basis_combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.enforcement_basis_combo.setMinimumContentsLength(12)
        self.enforcement_basis_combo.setAccessibleName("文书来源与执行依据")
        self.enforcement_basis_combo.setAccessibleDescription(
            "区分仅持有民政局离婚证及离婚协议，或已有法院调解/判决/公证执行文书"
        )
        self.enforcement_basis_combo.addItem("— 请选择文书来源 —", None)
        for value in ENFORCEMENT_BASIS_TYPES:
            self.enforcement_basis_combo.addItem(ENFORCEMENT_BASIS_LABELS[value], value)
        self._enforcement_label = required_label("文书来源核对*:")

        self.prior_instrument_combo = QComboBox()
        self.prior_instrument_combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.prior_instrument_combo.setMinimumContentsLength(12)
        self.prior_instrument_combo.setAccessibleName("原抚养费标准依据")
        self.prior_instrument_combo.setAccessibleDescription(
            "选择原离婚协议、法院民事判决书／调解书或原未明确约定标准"
        )
        self.prior_instrument_combo.addItem("— 请选择原依据文书类型 —", None)
        for value in PRIOR_INSTRUMENT_TYPES:
            self.prior_instrument_combo.addItem(PRIOR_INSTRUMENT_LABELS[value], value)
        self._prior_instrument_label = required_label("原标准依据文书*:")

        self.prior_case_no = QLineEdit()
        configure_lossless_input(self.prior_case_no, TEXT_LIMIT)
        self.prior_case_no.setPlaceholderText("如：(2022)京0105民初1234号（选填）")
        self._prior_case_no_label = QLabel("原裁判/调解案号:")

        self.eligibility_hint = QLabel("")
        self.eligibility_hint.setObjectName(WARNING_LABEL)
        self.eligibility_hint.setWordWrap(True)
        self.eligibility_hint.setVisible(False)

        self.procedure_warning = QLabel("")
        self.procedure_warning.setObjectName(REMINDER_LABEL)
        self.procedure_warning.setWordWrap(True)
        self.procedure_warning.setVisible(False)

        gate_sec.addFullRow("抚养费诉求类型*:", self.claim_mode_combo)
        gate_sec.addFullRow("原告年龄与学历状态*:", self.capacity_combo)
        gate_sec.addFullRow(self._hs_enrolled_label, self._hs_enrolled_row)
        gate_sec.addFullRow(self._adult_indep_label, self._adult_indep_row)
        gate_sec.addRow(self._divorce_reg_label, reg_layout)
        gate_sec.addRow(self._divorce_date_label, self.divorce_reg_date)
        gate_sec.addRow("离婚协议签署日期:", self.agreement_date)
        gate_sec.addRow(self._prior_case_no_label, self.prior_case_no)
        gate_sec.addFullRow(self._enforcement_label, self.enforcement_basis_combo)
        gate_sec.addFullRow(self._prior_instrument_label, self.prior_instrument_combo)
        gate_sec.addRow("", self.eligibility_hint)
        gate_sec.addRow("", self.procedure_warning)

        # --- 二、法定代理人信息（仅未满 18 周岁未成年原告填写） ---------------
        rep_sec = _section(root, "二、法定代理人信息（代未成年原告提起诉讼）")
        self.rep_box = rep_sec.grid.parentWidget()

        self.rep_name = QLineEdit()
        configure_lossless_input(self.rep_name, STATUTORY_REP_TEXT_LIMITS["name"])
        self.rep_name.setPlaceholderText("如：李某甲（法定代理人姓名）")

        self.rep_relation = QLineEdit()
        configure_lossless_input(self.rep_relation, STATUTORY_REP_TEXT_LIMITS["relation"])
        self.rep_relation.setPlaceholderText("如：母亲 / 父亲 / 其他监护人")

        self.rep_qualification = QLineEdit()
        configure_lossless_input(self.rep_qualification, STATUTORY_REP_TEXT_LIMITS["qualification_basis"])
        self.rep_qualification.setPlaceholderText("如：离婚协议约定子女由其直接抚养")

        self.rep_gender = QComboBox()
        self.rep_gender.addItems(["", "男", "女"])

        self.rep_birth_date = DateLineEdit(restrict_future=True)
        self.rep_birth_date.setPlaceholderText("格式 YYYY-MM-DD（选填）")

        self.rep_ethnicity = QLineEdit()
        configure_lossless_input(self.rep_ethnicity, STATUTORY_REP_TEXT_LIMITS["ethnicity"])
        self.rep_ethnicity.setPlaceholderText("如：汉（选填）")

        self.rep_id_type = QLineEdit()
        configure_lossless_input(self.rep_id_type, STATUTORY_REP_TEXT_LIMITS["id_type"])
        self.rep_id_type.setPlaceholderText("默认居民身份证（选填）")

        self.rep_id_number = QLineEdit()
        configure_lossless_input(self.rep_id_number, STATUTORY_REP_TEXT_LIMITS["id_number"])
        self.rep_id_number.setPlaceholderText("法定代理人证件号码")

        self.rep_phone = QLineEdit()
        configure_lossless_input(self.rep_phone, STATUTORY_REP_TEXT_LIMITS["phone"])
        self.rep_phone.setValidator(QRegularExpressionValidator(QRegularExpression(_PHONE_INPUT_PATTERN)))
        self.rep_phone.setPlaceholderText("法定代理人联系电话")

        self.rep_address = QLineEdit()
        configure_lossless_input(self.rep_address, STATUTORY_REP_TEXT_LIMITS["address"])
        self.rep_address.setPlaceholderText("法定代理人送达地址/住址")

        self.rep_service_address_source = QComboBox()
        for value in SERVICE_ADDRESS_SOURCES:
            self.rep_service_address_source.addItem(SERVICE_ADDRESS_SOURCE_LABELS[value], value)
        unconfirmed_idx = self.rep_service_address_source.findData("unconfirmed")
        if unconfirmed_idx >= 0:
            self.rep_service_address_source.setCurrentIndex(unconfirmed_idx)

        self._represented_ids = set()
        self.rep_confirmed = QCheckBox(
            "本人确认上述人员具备代本案全部未成年原告提起诉讼的法定代理资格"
        )

        rep_sec.addRow("法定代理人姓名*:", self.rep_name)
        rep_sec.addRow("与未成年原告关系*:", self.rep_relation)
        rep_sec.addRow("代理资格依据*:", self.rep_qualification)
        rep_sec.addRow("法定代理人性别:", self.rep_gender)
        rep_sec.addRow("法定代理人出生日期:", self.rep_birth_date)
        rep_sec.addRow("法定代理人民族:", self.rep_ethnicity)
        rep_sec.addRow("证件类型:", self.rep_id_type)
        rep_sec.addRow("证件号码:", self.rep_id_number)
        rep_sec.addRow("联系电话:", self.rep_phone)
        rep_sec.addRow("送达地址:", self.rep_address)
        rep_sec.addRow("送达地址来源:", self.rep_service_address_source)
        rep_sec.addRow("", self.rep_confirmed)

        # --- 三A、离婚协议约定与欠付明细（arrears 模式显示） ------------------
        arrears_sec = _section(root, "三、离婚协议约定与欠付明细")
        self.arrears_box = arrears_sec.grid.parentWidget()

        self.agreed_payment_rule = QPlainTextEdit()
        self.agreed_payment_rule.setMaximumHeight(80)
        self.agreed_payment_rule.setPlaceholderText(
            "如：离婚协议约定被告每月20日前支付抚养费人民币2000元，至子女年满18周岁止。"
        )

        self.arrears_period = QLineEdit()
        self.arrears_period.setPlaceholderText("如：2024年1月至2025年10月")

        self.payment_table = QTableWidget(0, 4)
        configure_lossless_table(self.payment_table, list(REPAYMENT_TEXT_LIMITS.values()))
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

        arrears_sec.addFullRow("协议约定给付标准*:", self.agreed_payment_rule)
        arrears_sec.addFullRow("已到期欠付期间*:", self.arrears_period)
        arrears_sec.addFullRow("已付抚养费明细(选填):", payment_panel)
        arrears_sec.addRow("", self.payments_sum_label)
        arrears_sec.addFullRow("确认未付抚养费余额(元)*:", self.confirmed_balance)

        # --- 三B、抚养费标准调整／确定事由（increase_standard 模式显示） --------
        increase_sec = _section(root, "三、抚养费标准调整／确定事由与主张金额")
        self.increase_box = increase_sec.grid.parentWidget()

        self.prior_monthly_amount = QLineEdit()
        _decimal_validator(self.prior_monthly_amount)
        self.prior_monthly_amount.setPlaceholderText("如：1500（原协议约定暂不负担可填 0）")

        self.proposed_monthly_amount = QLineEdit()
        _decimal_validator(self.proposed_monthly_amount)
        self.proposed_monthly_amount.setPlaceholderText("请填写拟主张调整／确定的月抚养费金额，单位：元")

        self.increase_effective_date = QLineEdit()
        configure_lossless_input(self.increase_effective_date, TEXT_LIMIT)
        self.increase_effective_date.setPlaceholderText("默认自本案起诉之日起；可填如 2026年1月1日（选填）")

        compact_ground_labels = {
            INCREASE_GROUNDS[0]: "原定数额不足以维持当地实际生活水平（解释一第58条）",
            INCREASE_GROUNDS[1]: "子女患病、上学实际需要超过原定数额（解释一第58条）",
            INCREASE_GROUNDS[2]: "直接抚养方经济降级或必要费用显著增加（解释二第16条）",
            INCREASE_GROUNDS[3]: "有其他应当增加或支付抚养费的正当理由（解释一第58条）",
        }
        self._increase_ground_checks = {}
        grounds_holder = QWidget()
        grounds_layout = QVBoxLayout(grounds_holder)
        grounds_layout.setContentsMargins(0, 0, 0, 0)
        grounds_layout.setSpacing(4)
        self._syncing_grounds = False
        for code in INCREASE_GROUNDS:
            cb = QCheckBox(compact_ground_labels.get(code, INCREASE_GROUND_LABELS[code]))
            cb.setToolTip(INCREASE_GROUND_LABELS[code])
            cb.toggled.connect(self._on_ground_checkbox_toggled)
            grounds_layout.addWidget(cb)
            self._increase_ground_checks[code] = cb

        self.increase_grounds_edit = QLineEdit(self)
        self.increase_grounds_edit.setAccessibleName("抚养费标准调整事由")
        self.increase_grounds_edit.setVisible(False)
        self.increase_grounds_edit.textChanged.connect(self._on_grounds_text_changed)

        self.increase_reason_detail = QPlainTextEdit()
        self.increase_reason_detail.setMaximumHeight(96)
        self.increase_reason_detail.setPlaceholderText(
            "请具体说明子女生活／教育／医疗开支变化、直接抚养方经济情况变化或当地生活水平变化等事实。"
        )

        self.increase_reference_note = QLabel(
            "参考口径（不自动算金额）：法院通常根据子女实际需要、父母双方负担能力和当地实际生活水平确定抚养费"
            "（《婚姻家庭编司法解释（一）》第四十九条、第五十八条及《解释（二）》第十六条），请结合自身证据合理填报。"
        )
        self.increase_reference_note.setObjectName(INFO_LABEL)
        self.increase_reference_note.setWordWrap(True)

        self._prior_monthly_label = required_label("原定月抚养费标准(元):")
        increase_sec.addRow(self._prior_monthly_label, self.prior_monthly_amount)
        increase_sec.addRow("拟主张新月标准(元)*:", self.proposed_monthly_amount)
        increase_sec.addFullRow("调整起算时间(选填):", self.increase_effective_date)
        increase_sec.addFullRow("法定调整事由*:", grounds_holder)
        increase_sec.addFullRow("具体事实与理由*:", self.increase_reason_detail)
        increase_sec.addRow("", self.increase_reference_note)

        # --- 四、催讨／协商沟通与建议管辖法院 ---------------------------------
        court_sec = _section(root, "四、催讨／协商情况与建议管辖法院")

        self.demand_record = QPlainTextEdit()
        self.demand_record.setMaximumHeight(80)
        self.demand_record.setPlaceholderText("如：2025年3月多次微信及短信催要／协商，对方仍未解决（选填）。")

        self.court_name = QLineEdit()
        self.court_name.setPlaceholderText("如: 北京市朝阳区人民法院")

        court_sec.addFullRow("催讨／协商情况(选填):", self.demand_record)
        add_facts_examples_button(self, court_sec)
        court_sec.addFullRow("建议管辖法院*:", self.court_name)

        add_supplement_section(self, root, "cs")

        self.setLayout(_wrap_in_scroll(root, section_navigation=True))
        _set_page_form_accessibility(self)

        # Register text fields (without "*" — G0-G5 evaluator governs completeness).
        self.registerField("cs_divorce_reg_date", self.divorce_reg_date)
        self.registerField("cs_agreement_date", self.agreement_date)
        self.registerField("cs_prior_case_no", self.prior_case_no)
        self.registerField("cs_agreed_payment_rule", self.agreed_payment_rule, "plainText")
        self.registerField("cs_arrears_period", self.arrears_period)
        self.registerField("cs_confirmed_balance", self.confirmed_balance)
        self.registerField("cs_prior_monthly_amount", self.prior_monthly_amount)
        self.registerField("cs_proposed_monthly_amount", self.proposed_monthly_amount)
        self.registerField("cs_increase_effective_date", self.increase_effective_date)
        self.registerField("cs_increase_grounds", self.increase_grounds_edit)
        self.registerField("cs_increase_reason_detail", self.increase_reason_detail, "plainText")
        self.registerField("cs_demand_record", self.demand_record, "plainText")
        self.registerField("cs_court_name", self.court_name)

        # Live refresh wiring.
        self.claim_mode_combo.currentIndexChanged.connect(lambda *_: self._refresh_conditional())
        self.capacity_combo.currentIndexChanged.connect(lambda *_: self._refresh_conditional())
        self.adult_hs_group.idToggled.connect(lambda *_: self._refresh_conditional())
        self.adult_indep_group.idToggled.connect(lambda *_: self._refresh_conditional())
        self.divorce_reg_group.idToggled.connect(lambda *_: self._refresh_conditional())
        self.enforcement_basis_combo.currentIndexChanged.connect(lambda *_: self._refresh_conditional())
        self.prior_instrument_combo.currentIndexChanged.connect(lambda *_: self._refresh_conditional())
        self.rep_confirmed.toggled.connect(self._on_rep_confirmation)
        self.payment_table.itemChanged.connect(lambda *_: self._on_payments_changed())
        for widget in (
            self.divorce_reg_date,
            self.agreement_date,
            self.prior_case_no,
            self.rep_name,
            self.rep_relation,
            self.rep_qualification,
            self.arrears_period,
            self.confirmed_balance,
            self.prior_monthly_amount,
            self.proposed_monthly_amount,
            self.increase_effective_date,
            self.increase_grounds_edit,
            self.court_name,
        ):
            widget.textChanged.connect(self._refresh_conditional)
        self.agreed_payment_rule.textChanged.connect(lambda *_: self._refresh_conditional())
        self.increase_reason_detail.textChanged.connect(lambda *_: self._refresh_conditional())
        self._refresh_conditional()

    def initializePage(self):
        """Subscribe idempotently to party-page edits (minor/adult plaintiff birth date)."""
        wizard = self.wizard()
        if wizard is not None and not getattr(self, "_party_form_wired", False):
            self._party_form_wired = True
            wizard.party_page.completeChanged.connect(self._refresh_conditional)
        self._refresh_conditional()

    # ------------------------------------------------------------------ #
    # State accessors & payment ledger
    # ------------------------------------------------------------------ #

    def get_claim_mode(self):
        return self.claim_mode_combo.currentData()

    def set_claim_mode(self, value):
        idx = self.claim_mode_combo.findData(value)
        self.claim_mode_combo.setCurrentIndex(idx if idx >= 0 else 0)

    def get_plaintiff_capacity(self):
        return self.capacity_combo.currentData()

    def set_plaintiff_capacity(self, value):
        idx = self.capacity_combo.findData(value)
        self.capacity_combo.setCurrentIndex(idx if idx >= 0 else 0)

    def get_adult_hs_enrolled(self):
        return {0: False, 1: True}.get(self.adult_hs_group.checkedId())

    def get_adult_independent(self):
        return {0: False, 1: True}.get(self.adult_indep_group.checkedId())

    def get_divorce_registered(self):
        return {0: False, 1: True}.get(self.divorce_reg_group.checkedId())

    def get_enforcement_basis(self):
        return self.enforcement_basis_combo.currentData()

    def get_prior_instrument(self):
        return self.prior_instrument_combo.currentData()

    def get_increase_grounds(self):
        return parse_increase_grounds(self.increase_grounds_edit.text())

    def set_increase_grounds(self, grounds):
        codes = parse_increase_grounds(grounds)
        self.increase_grounds_edit.setText(",".join(codes))

    def _on_ground_checkbox_toggled(self, *_args):
        if self._syncing_grounds:
            return
        self._syncing_grounds = True
        try:
            selected = [
                code
                for code in INCREASE_GROUNDS
                if self._increase_ground_checks[code].isChecked()
            ]
            self.increase_grounds_edit.setText(",".join(selected))
        finally:
            self._syncing_grounds = False
        self._refresh_conditional()

    def _on_grounds_text_changed(self, text):
        if self._syncing_grounds:
            return
        self._syncing_grounds = True
        try:
            codes = set(parse_increase_grounds(text))
            for code, cb in self._increase_ground_checks.items():
                cb.setChecked(code in codes)
        finally:
            self._syncing_grounds = False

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
        if not for_draft and self.get_plaintiff_capacity() != CAPACITY_MINOR:
            return []
        if for_draft and not self.has_statutory_rep_input():
            return []
        if not for_draft and not self.rep_name.text().strip():
            return []
        plaintiffs = self._plaintiff_ids()
        return [
            {
                "plaintiff_indices": [
                    i for i, party_id in enumerate(plaintiffs) if party_id in self._represented_ids
                ],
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

    def _plaintiff_ids(self):
        wizard = self.wizard()
        return [c["party_id"] for c in wizard.party_page.plaintiff_widgets] if wizard else []

    def _on_rep_confirmation(self, confirmed):
        if confirmed:
            self._represented_ids = set(self._plaintiff_ids())
        self._refresh_conditional()

    def invalidate_representative_confirmation(self):
        """A previous declaration covered only the previously listed children."""
        self._represented_ids.intersection_update(self._plaintiff_ids())
        self.rep_confirmed.setChecked(False)

    def set_statutory_rep_data(self, records):
        records = checked_collection_records(records, 1, STATUTORY_REP_TEXT_LIMITS, "法定代理人记录")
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
        plaintiffs = self._plaintiff_ids()
        indices = record.get("plaintiff_indices", range(len(plaintiffs)) if record else ())
        self._represented_ids = {plaintiffs[i] for i in indices if 0 <= i < len(plaintiffs)}
        self.rep_confirmed.setChecked(bool(
            record.get("confirmed") and plaintiffs and self._represented_ids == set(plaintiffs)
        ))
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
        if not collection_has_capacity(self, self.payment_table.rowCount(), MAX_REPAYMENT_ROWS, "实付记录"):
            return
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
        records = checked_collection_records(records, MAX_REPAYMENT_ROWS, REPAYMENT_TEXT_LIMITS, "实付记录")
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
    # Conditional layout visibility & shared evaluation
    # ------------------------------------------------------------------ #

    def _update_section_visibility(self):
        mode = self.get_claim_mode()
        capacity = self.get_plaintiff_capacity()
        prior_inst = self.get_prior_instrument()

        is_increase = mode == CLAIM_MODE_INCREASE
        is_arrears = not is_increase  # arrears or None shows default arrears section or hides? Wait: show only when mode == arrears? Let's keep arrears visible when mode != increase or mode == arrears; better: show each section cleanly for its selected mode!
        # Keep arrears_box visible only when mode == CLAIM_MODE_ARREARS; increase_box only when mode == CLAIM_MODE_INCREASE.
        self.arrears_box.setVisible(mode == CLAIM_MODE_ARREARS)
        self.increase_box.setVisible(is_increase)

        self._enforcement_label.setVisible(not is_increase)
        self.enforcement_basis_combo.setVisible(not is_increase)
        self._prior_instrument_label.setVisible(is_increase)
        self.prior_instrument_combo.setVisible(is_increase)
        show_case_no = is_increase and prior_inst == PRIOR_INSTRUMENT_COURT
        self._prior_case_no_label.setVisible(show_case_no)
        self.prior_case_no.setVisible(show_case_no)

        if is_increase:
            set_label_text(self._divorce_reg_label, "是否已离婚(登记或裁判):", required=True)
            set_label_text(self._divorce_date_label, "离婚登记/裁判生效日期:", required=True)
        else:
            set_label_text(self._divorce_reg_label, "是否已办理离婚登记:", required=True)
            set_label_text(self._divorce_date_label, "离婚登记日期:", required=True)
        # The wording (and therefore the accessible name) changes with the mode.
        _set_label_field_accessibility(self._divorce_date_label, self.divorce_reg_date)

        show_adult_hs = capacity == CAPACITY_ADULT_HIGH_SCHOOL
        self._hs_enrolled_label.setVisible(show_adult_hs)
        self._hs_enrolled_row.setVisible(show_adult_hs)
        self._adult_indep_label.setVisible(show_adult_hs)
        self._adult_indep_row.setVisible(show_adult_hs)

        # 原定标准仅在依据为离婚协议或法院裁判时必须有金额；
        # “原未明确约定标准”可以留空（由拟主张金额确定新标准）。
        set_required(
            self._prior_monthly_label,
            is_increase
            and prior_inst in (PRIOR_INSTRUMENT_AGREEMENT, PRIOR_INSTRUMENT_COURT),
            self.prior_monthly_amount,
        )

        self.rep_box.setVisible(capacity == CAPACITY_MINOR)

    def evaluate_current(self, *, require_court=False):
        wizard = self.wizard()
        plaintiff_count = 1
        plaintiff_is_company = False
        plaintiff_birth_date = ""
        plaintiff_birth_dates = None
        if wizard is not None and hasattr(wizard, "party_page"):
            widgets = wizard.party_page.plaintiff_widgets
            plaintiff_count = len(widgets)
            if widgets:
                plaintiff_is_company = any(w["is_company"].isChecked() for w in widgets)
                plaintiff_birth_date = widgets[0]["birth"].text().strip()
                plaintiff_birth_dates = [w["birth"].text().strip() for w in widgets]
        capacity = self.get_plaintiff_capacity()
        return evaluate_child_support_eligibility(
            claim_mode=self.get_claim_mode(),
            plaintiff_capacity=capacity,
            divorce_registered=self.get_divorce_registered(),
            divorce_reg_date=self.divorce_reg_date.text(),
            enforcement_basis=self.get_enforcement_basis(),
            prior_instrument=self.get_prior_instrument(),
            plaintiff_count=plaintiff_count,
            plaintiff_is_company=plaintiff_is_company,
            plaintiff_birth_date=plaintiff_birth_date,
            plaintiff_birth_dates=plaintiff_birth_dates,
            adult_hs_enrolled=self.get_adult_hs_enrolled(),
            adult_independent=self.get_adult_independent(),
            rep_name=self.rep_name.text() if capacity == CAPACITY_MINOR else "",
            rep_relation=self.rep_relation.text() if capacity == CAPACITY_MINOR else "",
            rep_qualification=self.rep_qualification.text() if capacity == CAPACITY_MINOR else "",
            rep_confirmed=bool(capacity == CAPACITY_MINOR and self.rep_confirmed.isChecked()),
            agreed_payment_rule=self.agreed_payment_rule.toPlainText(),
            arrears_period=self.arrears_period.text(),
            payment_rows=self.get_payment_rows(),
            confirmed_balance=self.confirmed_balance.text(),
            prior_monthly_amount=self.prior_monthly_amount.text(),
            proposed_monthly_amount=self.proposed_monthly_amount.text(),
            increase_grounds=self.get_increase_grounds(),
            increase_reason_detail=self.increase_reason_detail.toPlainText(),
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
        self._update_section_visibility()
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
            elif self.get_claim_mode() not in CLAIM_MODES:
                self.claim_mode_combo.setFocus()
            elif self.get_plaintiff_capacity() not in PLAINTIFF_CAPACITIES:
                self.capacity_combo.setFocus()
            else:
                self.divorce_reg_date.setFocus()
            return False
        return True
