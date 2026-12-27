# File: views/pages/labor.py
# Purpose: Labour-compensation claim page (procedural classification, facts).
# Encoding: UTF-8
"""Labour-compensation claim page with the procedural-state selector.

The page replaces the former binary/tri-state arbitration posture with a
finite procedural classification (see :mod:`utils.labor_security`). One pure
evaluator drives three consumers that must never disagree:

* this page's immediate hint and Next-button enablement,
* the presenter's fail-closed export gate,
* the arbitration sentence of the generated complaint.

Conditional rows are shown per selected state; hidden rows keep their values,
so changing a selection never destroys user input. Guidance is immediate and
non-destructive: blocked states explain why in Chinese and keep every field
editable (and savable as a draft).
"""

from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QGridLayout,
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
from models.calculations import validate_month_range_text
from views.theme import (
    ERROR_LABEL,
    INFO_LABEL,
    REMINDER_LABEL,
    SECTION_BOX,
    SECONDARY_BUTTON,
    SPACING_MD,
    SPACING_SM,
    WARNING_LABEL,
)
from views.pages.base import _TitledPage
from views.pages.common import (
    _decimal_validator,
    _section,
    _set_page_form_accessibility,
    _set_status,
    _wrap_in_scroll,
    required_label,
    set_label_text,
    set_required,
    add_facts_examples_button,
    add_supplement_section,
)
from views.widgets import DateLineEdit
from utils.labor_security import (
    DOUBLE_WAGE_FORMULA_HINT,
    LABOR_PROCEDURES,
    LABOR_REFUSAL_GROUNDS,
    LABOR_ROLES,
    LABOR_SEVERANCE_BASES,
    LABOR_SEVERANCE_BASIS_LABELS,
    LABOR_TERMINATION_CLAIMS,
    LABOR_TERMINATION_CLAIM_LABELS,
    LABOR_TERM_ILLEGAL_2N,
    LABOR_TERM_SEVERANCE_N,
    PROCEDURE_ACCEPTANCE_OVERDUE,
    PROCEDURE_AWARD_OVERDUE,
    PROCEDURE_DESCRIPTIONS,
    PROCEDURE_FINAL_AWARD,
    PROCEDURE_LABELS,
    PROCEDURE_NON_FINAL_AWARD,
    PROCEDURE_NOT_ACCEPTED,
    PROCEDURE_NOT_APPLIED,
    REFUSAL_GROUND_LABELS,
    ROLE_EMPLOYEE,
    ROLE_LABELS,
    LaborProcedureGuard,
    build_annual_leave_formula_hint,
    build_termination_formula_hint,
    evaluate_labor_eligibility,
    get_employee_procedure_reference,
)


EMPLOYEE_WAGE_EVIDENCE_TIPS = (
    "【劳动争议举证核对清单（仅页面参考，不写入导出文书）】\n"
    "1. 劳动关系材料：劳动合同、入职通知、工牌/工作证、考勤或排班记录、工作沟通记录、社保/个税缴纳记录等。\n"
    "2. 工资期间与标准：核对入职及离职（或截止）日期、约定月工资标准、欠薪月份区间及加班时间记录。\n"
    "3. 工资发放凭证：工资条、银行发薪流水、微信/支付宝转账记录或用人单位出具的结算凭证。\n"
    "4. 已有催讨记录：向用人单位催要工资、补偿或年休假的聊天记录、短信、邮件、通话录音或书面催告材料。\n"
    "5. 二倍工资、补偿／赔偿金与年休假：书面合同缺失沟通或补签记录、解除/终止通知书（或被迫解除通知及邮寄凭证）、近12个月工资清单、年休假考勤或未休假台账等。\n"
    "6. 用人单位掌握的材料：如考勤表、工资台账、员工花名册等由用人单位保管，可在自行整理证据时注明“该材料由用人单位掌握”及具体线索。"
)


def _compact_combo(combo):
    combo.setSizeAdjustPolicy(
        QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
    )
    combo.setMinimumContentsLength(12)
    return combo


def _tri_state_group(owner, yes_text, no_text):
    """Return ``(group, yes, no, unknown, layout)`` with "未确认" preselected."""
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


def _tri_state_value(group):
    checked = group.checkedId()
    if checked == 1:
        return True
    if checked == 0:
        return False
    return None


def _choice_group(owner, values, labels):
    """Return ``(group, layout, widgets)`` for a value radio list, none selected.

    Radios stack in a single column: the labels are legal phrasing and must
    never force horizontal scrolling at the minimum window width.
    """
    group = QButtonGroup(owner)
    widgets = {}
    layout = QGridLayout()
    for index, value in enumerate(values):
        button = QRadioButton(labels[value])
        group.addButton(button, index)
        widgets[value] = button
        layout.addWidget(button, index, 0)
    return group, layout, widgets


def _full_width_row(layout):
    """Wrap *layout* in a marginless container so whole rows hide cleanly."""
    row = QWidget()
    box = QVBoxLayout(row)
    box.setContentsMargins(0, 0, 0, 0)
    box.setSpacing(2)
    box.addLayout(layout)
    return row


def _checked_choice(group, widgets):
    checked = group.checkedId()
    if checked < 0:
        return None
    for value, button in widgets.items():
        if button is group.checkedButton():
            return value
    return None


class LaborClaimPage(_TitledPage):
    def __init__(self):
        super().__init__()
        self.set_page_title("填写案情与请求（劳动报酬／工资追索）")

        root = QVBoxLayout()

        # Persistent arbitration-precondition notice with an explicit basis
        # time, so the page never reads as a universally current conclusion.
        self._guard = LaborProcedureGuard()
        self.arbitration_notice = QLabel(self._guard.get_persistent_notice())
        self.arbitration_notice.setObjectName(REMINDER_LABEL)
        self.arbitration_notice.setWordWrap(True)
        root.addWidget(self.arbitration_notice)

        # --- 一、仲裁程序状态 -------------------------------------------------
        arbitration = _section(root, "一、仲裁程序状态")

        self.procedure_combo = _compact_combo(QComboBox())
        self.procedure_combo.setAccessibleName("劳动仲裁程序状态")
        self.procedure_combo.setAccessibleDescription(
            "选择当前劳动争议所处的仲裁程序阶段；不同阶段可进行的诉讼途径不同"
        )
        self.procedure_combo.addItem("— 请选择程序状态 —", None)
        for state in LABOR_PROCEDURES:
            self.procedure_combo.addItem(PROCEDURE_LABELS[state], state)
        self.procedure_description = QLabel("")
        self.procedure_description.setObjectName(REMINDER_LABEL)
        self.procedure_description.setWordWrap(True)

        arbitration.addRow("程序状态*:", self.procedure_combo)
        arbitration.addRow("", self.procedure_description)

        # Conditional inputs, revealed per state. Every row owns its QLabel so
        # visibility (and, for the shared receipt date, the wording) can follow
        # the selected state without rebuilding the form.
        self.arb_commission = QLineEdit()
        self.arb_commission.setPlaceholderText("如: 北京市朝阳区劳动人事争议仲裁委员会")

        self.arb_case_no = QLineEdit()
        self.arb_case_no.setPlaceholderText("如: 京朝劳人仲字〔2024〕第1号（选填）")

        self._commission_label = required_label("仲裁机构*:")
        self._case_no_label = QLabel("仲裁案号:")

        self.arb_receipt_date = DateLineEdit(restrict_future=True)
        self.arb_receipt_date.setPlaceholderText("格式 YYYY-MM-DD")
        self._receipt_label = required_label("收到裁决书日期*:")

        self.arb_application_date = DateLineEdit(restrict_future=True)
        self.arb_application_date.setPlaceholderText("格式 YYYY-MM-DD")
        self._application_label = required_label("申请仲裁日期*:")

        self.arb_acceptance_date = DateLineEdit(restrict_future=True)
        self.arb_acceptance_date.setPlaceholderText("见受理通知书，格式 YYYY-MM-DD")
        self._acceptance_label = required_label("仲裁受理日期*:")

        (self.refusal_group, refusal_layout, self._refusal_buttons) = _choice_group(
            self, LABOR_REFUSAL_GROUNDS, REFUSAL_GROUND_LABELS
        )
        self._refusal_label = required_label("不予受理理由*:")
        self._refusal_row = _full_width_row(refusal_layout)
        refusal_layout.setColumnStretch(0, 1)
        refusal_layout.setColumnStretch(1, 1)

        (self.delay_group, self.delay_yes, self.delay_no, self.delay_unknown,
         delay_layout) = _tri_state_group(self, "是", "否")
        self._delay_label = required_label("迟延是否因下列情形造成*:")
        self._delay_help = QLabel(
            "移送管辖、送达延误、等待另案诉讼结果或评残结论、等待开庭、"
            "启动鉴定程序或委托其他部门调查取证"
        )
        self._delay_help.setWordWrap(True)
        delay_box = QVBoxLayout()
        delay_box.setContentsMargins(0, 0, 0, 0)
        delay_box.setSpacing(2)
        delay_box.addLayout(delay_layout)
        delay_box.addWidget(self._delay_help)
        self._delay_row = _full_width_row(delay_box)

        (self.role_group, role_layout, self._role_buttons) = _choice_group(
            self, LABOR_ROLES, ROLE_LABELS
        )
        self._role_label = required_label("您在本案中的身份*:")
        self._role_row = _full_width_row(role_layout)

        arbitration.addRow(self._commission_label, self.arb_commission)
        arbitration.addRow(self._case_no_label, self.arb_case_no)
        arbitration.addRow(self._receipt_label, self.arb_receipt_date)
        arbitration.addRow(self._application_label, self.arb_application_date)
        arbitration.addRow(self._acceptance_label, self.arb_acceptance_date)
        arbitration.addRow(self._refusal_label, self._refusal_row)
        arbitration.addRow(self._delay_label, self._delay_row)
        arbitration.addRow(self._role_label, self._role_row)

        self.arbitration_hint = QLabel("")
        self.arbitration_hint.setObjectName(WARNING_LABEL)
        self.arbitration_hint.setWordWrap(True)
        self.arbitration_hint.setVisible(False)

        self.procedure_warning = QLabel("")
        self.procedure_warning.setObjectName(REMINDER_LABEL)
        self.procedure_warning.setWordWrap(True)
        self.procedure_warning.setVisible(False)

        arbitration.addRow("", self.arbitration_hint)
        arbitration.addRow("", self.procedure_warning)

        # Collapsible page-only checklist for confirmed eligible employees.
        self.employee_evidence_tips_panel = QGroupBox("员工侧参考提示（仅页面阅读，不写入文书）")
        self.employee_evidence_tips_panel.setObjectName(SECTION_BOX)
        tips_layout = QVBoxLayout(self.employee_evidence_tips_panel)
        tips_layout.setContentsMargins(SPACING_MD, SPACING_SM, SPACING_MD, SPACING_MD)
        tips_layout.setSpacing(SPACING_SM)

        tips_header = QHBoxLayout()
        self.employee_evidence_tips_toggle = QPushButton("展开欠薪举证核对清单")
        self.employee_evidence_tips_toggle.setObjectName(SECONDARY_BUTTON)
        self.employee_evidence_tips_toggle.setCheckable(True)
        self.employee_evidence_tips_toggle.setChecked(False)
        self.employee_evidence_tips_toggle.setAccessibleName("展开或收起员工欠薪举证核对清单")
        self.employee_evidence_tips_toggle.toggled.connect(self._on_evidence_tips_toggled)
        tips_header.addWidget(self.employee_evidence_tips_toggle)
        tips_header.addStretch(1)
        tips_layout.addLayout(tips_header)

        self.employee_evidence_tips_body = QLabel(EMPLOYEE_WAGE_EVIDENCE_TIPS)
        self.employee_evidence_tips_body.setObjectName(INFO_LABEL)
        self.employee_evidence_tips_body.setWordWrap(True)
        self.employee_evidence_tips_body.setVisible(False)
        tips_layout.addWidget(self.employee_evidence_tips_body)

        procedure_header = QHBoxLayout()
        self.employee_procedure_toggle = QPushButton("展开劳动程序说明")
        self.employee_procedure_toggle.setObjectName(SECONDARY_BUTTON)
        self.employee_procedure_toggle.setCheckable(True)
        self.employee_procedure_toggle.setAccessibleName("展开或收起员工侧劳动程序说明")
        self.employee_procedure_toggle.toggled.connect(self._on_procedure_reference_toggled)
        procedure_header.addWidget(self.employee_procedure_toggle)
        procedure_header.addStretch(1)
        tips_layout.addLayout(procedure_header)
        self.employee_procedure_body = QLabel()
        self.employee_procedure_body.setObjectName(INFO_LABEL)
        self.employee_procedure_body.setWordWrap(True)
        self.employee_procedure_body.hide()
        tips_layout.addWidget(self.employee_procedure_body)

        self.employee_evidence_tips_panel.setVisible(False)
        root.addWidget(self.employee_evidence_tips_panel)

        # --- 二、劳动关系基本事实 -------------------------------------------
        basic = _section(root, "二、劳动关系基本事实")

        self.emp_join_date = DateLineEdit(restrict_future=True)
        self.emp_join_date.setPlaceholderText("格式 YYYY-MM-DD，如 2023-01-15")

        self.job_title = QLineEdit()
        self.job_title.setPlaceholderText("如: 软件工程师")

        self.monthly_salary = QLineEdit()
        _decimal_validator(self.monthly_salary)
        self.monthly_salary.setPlaceholderText("如: 8000")

        self.emp_term_date = DateLineEdit(restrict_future=True)
        self.emp_term_date.setPlaceholderText("格式 YYYY-MM-DD（仍在职可不填）")

        basic.addRow("入职日期*:", self.emp_join_date)
        basic.addRow("岗位*:", self.job_title)
        basic.addRow("月工资标准(元)*:", self.monthly_salary)
        basic.addRow("离职/截止日期:", self.emp_term_date)
        self.employment_hint = QLabel()
        self.employment_hint.setObjectName(ERROR_LABEL)
        self.employment_hint.setWordWrap(True)
        basic.addRow("", self.employment_hint)
        add_facts_examples_button(self, basic)

        # --- 三、欠薪与加班 -------------------------------------------------
        unpaid = _section(root, "三、欠薪与加班")

        self.unpaid_months = QLineEdit()
        self.unpaid_months.setPlaceholderText("如: 2023年12月至2024年2月（无欠薪可留空）")

        self.overtime_hours = QLineEdit()
        _decimal_validator(self.overtime_hours)
        self.overtime_hours.setPlaceholderText("如: 40（选填）")

        self.overtime_pay = QLineEdit()
        _decimal_validator(self.overtime_pay)
        self.overtime_pay.setPlaceholderText("如: 3500（选填）")

        unpaid.addRow("欠薪月份/区间(选填):", self.unpaid_months)
        self.unpaid_period_hint = QLabel()
        self.unpaid_period_hint.setObjectName(REMINDER_LABEL)
        self.unpaid_period_hint.setWordWrap(True)
        unpaid.addRow("", self.unpaid_period_hint)
        self.unpaid_months.textChanged.connect(self._refresh_unpaid_period)
        self._refresh_unpaid_period("")
        unpaid.addRow("加班工时(小时，选填):", self.overtime_hours)
        unpaid.addRow("加班费(元，选填):", self.overtime_pay)

        # --- 四、合同与社保 -------------------------------------------------
        contract = _section(root, "四、合同与社保")

        # Tri-state like every other factual confirmation: an untouched control
        # is "未确认" and never asserts that a written contract was missing.
        (self.is_no_contract_group, self.no_contract_yes, self.no_contract_no,
         self.no_contract_unknown, no_contract_layout) = _tri_state_group(self, "是", "否")

        self.double_wage_period = QLineEdit()
        self.double_wage_period.setPlaceholderText("如: 2023年2月15日至2024年1月14日（选填）")
        self._double_wage_period_label = QLabel("未签合同二倍工资差额期间(选填):")

        self.double_wage_amount = QLineEdit()
        _decimal_validator(self.double_wage_amount)
        self.double_wage_amount.setPlaceholderText("人工核实后填写具体元数，留空则保留待核对占位")
        self._double_wage_amount_label = QLabel("二倍工资差额主张金额(元，选填):")

        self.double_wage_hint = QLabel(DOUBLE_WAGE_FORMULA_HINT)
        self.double_wage_hint.setObjectName(REMINDER_LABEL)
        self.double_wage_hint.setWordWrap(True)

        self.social_sec_info = QLineEdit()
        self.social_sec_info.setPlaceholderText("如: 未按实际工资基数缴纳（选填）")

        contract.addRow("是否未签劳动合同:", no_contract_layout)
        contract.addRow(self._double_wage_period_label, self.double_wage_period)
        contract.addRow(self._double_wage_amount_label, self.double_wage_amount)
        contract.addRow("", self.double_wage_hint)
        contract.addRow("社保缴纳情况:", self.social_sec_info)

        # --- 五、解除／终止补偿赔偿与年休假（选填） -------------------------
        termination_sec = _section(root, "五、解除／终止补偿赔偿与年休假（选填）")

        self.termination_claim_combo = _compact_combo(QComboBox())
        self.termination_claim_combo.setAccessibleName("经济补偿或违法解除赔偿金主张")
        self.termination_claim_combo.addItem("— 未确认／不主张 —", None)
        for code in LABOR_TERMINATION_CLAIMS:
            self.termination_claim_combo.addItem(LABOR_TERMINATION_CLAIM_LABELS[code], code)
        termination_sec.addRow("经济补偿/赔偿金:", self.termination_claim_combo)

        self.termination_basis_combo = _compact_combo(QComboBox())
        self.termination_basis_combo.setAccessibleName("经济补偿法定情形")
        self.termination_basis_combo.addItem("— 请选择法定情形（第46条）—", None)
        for basis in LABOR_SEVERANCE_BASES:
            self.termination_basis_combo.addItem(LABOR_SEVERANCE_BASIS_LABELS[basis], basis)
        self._termination_basis_label = QLabel("法定情形(第46条):")
        termination_sec.addRow(self._termination_basis_label, self.termination_basis_combo)

        self.termination_reason = QPlainTextEdit()
        self.termination_reason.setMaximumHeight(88)
        self.termination_reason.setPlaceholderText(
            "简要说明解除或终止经过与依据（如：用人单位无正当理由口头辞退，或因拖欠工资依法通知解除）"
        )
        self._termination_reason_label = QLabel("解除/终止经过与依据:")
        termination_sec.addRow(self._termination_reason_label, self.termination_reason)

        self.avg_monthly_salary = QLineEdit()
        _decimal_validator(self.avg_monthly_salary)
        self.avg_monthly_salary.setPlaceholderText("如: 8500（离职前12个月应发平均工资）")
        self._avg_salary_label = QLabel("离职前12个月平均工资(元):")
        termination_sec.addRow(self._avg_salary_label, self.avg_monthly_salary)

        self.service_years = QLineEdit()
        _decimal_validator(self.service_years)
        self.service_years.setPlaceholderText("按 N 折算月数填写，如 2.5（满1年算1，6个月以上算1，不满6个月算0.5）")
        self._service_years_label = QLabel("工作折算年限(N值):")
        termination_sec.addRow(self._service_years_label, self.service_years)

        self.termination_formula_hint = QLabel("")
        self.termination_formula_hint.setObjectName(INFO_LABEL)
        self.termination_formula_hint.setWordWrap(True)
        termination_sec.addRow("", self.termination_formula_hint)

        self.severance_amount = QLineEdit()
        _decimal_validator(self.severance_amount)
        self.severance_amount.setPlaceholderText("请对照封顶规定自行核算后填入具体元数（系统不自动填入）")
        self._severance_amount_label = QLabel("人工确认主张补偿/赔偿总额(元):")
        termination_sec.addRow(self._severance_amount_label, self.severance_amount)

        (self.annual_leave_group, self.annual_leave_yes, self.annual_leave_no,
         self.annual_leave_unknown, annual_leave_layout) = _tri_state_group(self, "是", "否")
        termination_sec.addRow("是否主张未休年休假工资:", annual_leave_layout)

        self.annual_leave_days = QLineEdit()
        _decimal_validator(self.annual_leave_days)
        self.annual_leave_days.setPlaceholderText("如: 5（支持小数，不超过365天）")
        self._annual_leave_days_label = QLabel("主张未休年休假天数(天):")
        termination_sec.addRow(self._annual_leave_days_label, self.annual_leave_days)

        self.annual_leave_formula_hint = QLabel("")
        self.annual_leave_formula_hint.setObjectName(INFO_LABEL)
        self.annual_leave_formula_hint.setWordWrap(True)
        termination_sec.addRow("", self.annual_leave_formula_hint)

        self.annual_leave_amount = QLineEdit()
        _decimal_validator(self.annual_leave_amount)
        self.annual_leave_amount.setPlaceholderText("人工核算200%差额后填入具体元数（系统不自动填入）")
        self._annual_leave_amount_label = QLabel("人工确认主张年休假工资(元):")
        termination_sec.addRow(self._annual_leave_amount_label, self.annual_leave_amount)

        add_supplement_section(self, root, "l")

        # --- 六、建议管辖法院 -----------------------------------------------
        court = _section(root, "六、建议管辖法院")

        self.court_name = QLineEdit()
        self.court_name.setPlaceholderText("如: 北京市朝阳区人民法院")

        # Required only once the case can reach a court complaint; the "not yet
        # applied" stage produces an arbitration application addressed to the
        # commission, so the marker follows the selected procedure state.
        self._court_label = required_label("建议管辖法院:")
        court.addRow(self._court_label, self.court_name)

        self.setLayout(_wrap_in_scroll(root, section_navigation=True))
        _set_page_form_accessibility(self)

        self.registerField("l_emp_join_date*", self.emp_join_date)
        self.registerField("l_job_title*", self.job_title)
        self.registerField("l_monthly_salary*", self.monthly_salary)
        self.registerField("l_unpaid_months", self.unpaid_months)
        self.registerField("l_emp_term_date", self.emp_term_date)
        self.registerField("l_overtime_hours", self.overtime_hours)
        self.registerField("l_overtime_pay", self.overtime_pay)
        self.registerField("l_social_sec_info", self.social_sec_info)
        # Required only for the post-arbitration complaint; the arbitration
        # application is addressed to the commission, not a court.
        self.registerField("l_court_name", self.court_name)
        # Conditional procedure inputs; requiredness is enforced per state by
        # the shared evaluator, not by the asterisk mechanism.
        self.registerField("l_arb_commission", self.arb_commission)
        self.registerField("l_arb_case_no", self.arb_case_no)
        self.registerField("l_arb_receipt_date", self.arb_receipt_date)
        self.registerField("l_arb_application_date", self.arb_application_date)
        self.registerField("l_arb_acceptance_date", self.arb_acceptance_date)
        # A3 structured extension fields; conditionally required by the shared
        # evaluator when the corresponding claim is selected.
        self.registerField("l_double_wage_period", self.double_wage_period)
        self.registerField("l_double_wage_amount", self.double_wage_amount)
        self.registerField("l_termination_reason", self.termination_reason, "plainText")
        self.registerField("l_avg_monthly_salary", self.avg_monthly_salary)
        self.registerField("l_service_years", self.service_years)
        self.registerField("l_severance_amount", self.severance_amount)
        self.registerField("l_annual_leave_days", self.annual_leave_days)
        self.registerField("l_annual_leave_amount", self.annual_leave_amount)

        self.procedure_combo.currentIndexChanged.connect(self._refresh_conditional)
        self.termination_claim_combo.currentIndexChanged.connect(self._refresh_conditional)
        self.termination_basis_combo.currentIndexChanged.connect(self._refresh_conditional)
        self.refusal_group.buttonToggled.connect(lambda *_: self._refresh_conditional())
        self.role_group.buttonToggled.connect(lambda *_: self._refresh_conditional())
        self.delay_group.buttonToggled.connect(lambda *_: self._refresh_conditional())
        self.is_no_contract_group.buttonToggled.connect(lambda *_: self._refresh_conditional())
        self.annual_leave_group.buttonToggled.connect(lambda *_: self._refresh_conditional())
        self.termination_reason.textChanged.connect(lambda *_: self._refresh_conditional())
        for widget in (
            self.arb_commission,
            self.arb_case_no,
            self.arb_receipt_date,
            self.arb_application_date,
            self.arb_acceptance_date,
            self.emp_join_date,
            self.emp_term_date,
            self.job_title,
            self.monthly_salary,
            self.unpaid_months,
            self.overtime_pay,
            self.double_wage_period,
            self.double_wage_amount,
            self.avg_monthly_salary,
            self.service_years,
            self.severance_amount,
            self.annual_leave_days,
            self.annual_leave_amount,
            self.court_name,
        ):
            widget.textChanged.connect(lambda *_: self._refresh_conditional())
        self._refresh_conditional()

    # ------------------------------------------------------------------ #
    # Conditional procedure rows
    # ------------------------------------------------------------------ #

    _COMMISSION_STATES = frozenset({
        PROCEDURE_NOT_APPLIED,
        PROCEDURE_ACCEPTANCE_OVERDUE,
        PROCEDURE_NOT_ACCEPTED,
        PROCEDURE_AWARD_OVERDUE,
        PROCEDURE_NON_FINAL_AWARD,
        PROCEDURE_FINAL_AWARD,
    })
    #: A case number only exists once an arbitration application was filed.
    _CASE_NO_STATES = frozenset({
        PROCEDURE_ACCEPTANCE_OVERDUE,
        PROCEDURE_NOT_ACCEPTED,
        PROCEDURE_AWARD_OVERDUE,
        PROCEDURE_NON_FINAL_AWARD,
        PROCEDURE_FINAL_AWARD,
    })
    _RECEIPT_STATES = frozenset({
        PROCEDURE_NOT_ACCEPTED,
        PROCEDURE_NON_FINAL_AWARD,
        PROCEDURE_FINAL_AWARD,
    })
    #: States that can reach an employee-side document and must therefore
    #: confirm the applicant/plaintiff role (mirrors the evaluator contract).
    _ROLE_REQUIRED_STATES = frozenset({
        PROCEDURE_NOT_APPLIED,
        PROCEDURE_ACCEPTANCE_OVERDUE,
        PROCEDURE_NOT_ACCEPTED,
        PROCEDURE_AWARD_OVERDUE,
        PROCEDURE_NON_FINAL_AWARD,
        PROCEDURE_FINAL_AWARD,
    })

    def _update_conditional_rows(self):
        """Reveal the rows the selected state needs; hidden rows keep values."""
        state = self.get_labor_procedure()
        show_commission = state in self._COMMISSION_STATES
        show_case_no = state in self._CASE_NO_STATES
        show_receipt = state in self._RECEIPT_STATES
        self._commission_label.setVisible(show_commission)
        self.arb_commission.setVisible(show_commission)
        set_required(self._court_label, state != PROCEDURE_NOT_APPLIED, self.court_name)
        self._case_no_label.setVisible(show_case_no)
        self.arb_case_no.setVisible(show_case_no)

        self._receipt_label.setVisible(show_receipt)
        self.arb_receipt_date.setVisible(show_receipt)
        if show_receipt:
            label = "收到不予受理通知书日期:" if state == PROCEDURE_NOT_ACCEPTED else "收到裁决书日期:"
            set_label_text(self._receipt_label, label, required=True)
            self.arb_receipt_date.setAccessibleName(label.rstrip(":"))
            self.arb_receipt_date.setAccessibleDescription(
                "填写书面裁决或通知上载明的日期，用于起诉状中如实陈述程序经过"
            )

        show_application = state == PROCEDURE_ACCEPTANCE_OVERDUE
        self._application_label.setVisible(show_application)
        self.arb_application_date.setVisible(show_application)

        show_acceptance = state == PROCEDURE_AWARD_OVERDUE
        self._acceptance_label.setVisible(show_acceptance)
        self.arb_acceptance_date.setVisible(show_acceptance)

        show_refusal = state == PROCEDURE_NOT_ACCEPTED
        self._refusal_label.setVisible(show_refusal)
        self._refusal_row.setVisible(show_refusal)

        show_delay = state in (PROCEDURE_ACCEPTANCE_OVERDUE, PROCEDURE_AWARD_OVERDUE)
        self._delay_label.setVisible(show_delay)
        self._delay_row.setVisible(show_delay)

        show_role = state in self._ROLE_REQUIRED_STATES
        self._role_label.setVisible(show_role)
        self._role_row.setVisible(show_role)

        show_double_wage = self.get_has_no_contract() is True
        self._double_wage_period_label.setVisible(show_double_wage)
        self.double_wage_period.setVisible(show_double_wage)
        self._double_wage_amount_label.setVisible(show_double_wage)
        self.double_wage_amount.setVisible(show_double_wage)
        self.double_wage_hint.setVisible(show_double_wage)

        term_claim = self.get_termination_claim()
        show_term = term_claim in (LABOR_TERM_SEVERANCE_N, LABOR_TERM_ILLEGAL_2N)
        show_term_basis = term_claim == LABOR_TERM_SEVERANCE_N
        self._termination_basis_label.setVisible(show_term_basis)
        self.termination_basis_combo.setVisible(show_term_basis)
        self._termination_reason_label.setVisible(show_term)
        self.termination_reason.setVisible(show_term)
        self._avg_salary_label.setVisible(show_term)
        self.avg_monthly_salary.setVisible(show_term)
        self._service_years_label.setVisible(show_term)
        self.service_years.setVisible(show_term)
        self.termination_formula_hint.setText(
            build_termination_formula_hint(
                term_claim,
                self.avg_monthly_salary.text(),
                self.service_years.text(),
            )
            if show_term
            else ""
        )
        self.termination_formula_hint.setVisible(show_term)
        self._severance_amount_label.setVisible(show_term)
        self.severance_amount.setVisible(show_term)

        show_annual = self.get_has_unpaid_annual_leave() is True
        self._annual_leave_days_label.setVisible(show_annual)
        self.annual_leave_days.setVisible(show_annual)
        self.annual_leave_formula_hint.setText(
            build_annual_leave_formula_hint(
                self.monthly_salary.text(),
                self.annual_leave_days.text(),
            )
            if show_annual
            else ""
        )
        self.annual_leave_formula_hint.setVisible(show_annual)
        self._annual_leave_amount_label.setVisible(show_annual)
        self.annual_leave_amount.setVisible(show_annual)

    # ------------------------------------------------------------------ #
    # Shared evaluation (one source of truth with the export gate)
    # ------------------------------------------------------------------ #

    def evaluate_current(self, *, require_substantive_claim=False):
        """Run the shared eligibility evaluator on the page's current input.

        The plaintiff's company/natural-person form is read from the party
        cards so the employee-only wage template cannot be produced for a
        company-form plaintiff (the role itself is never inferred from the
        cards — the user must select it).
        """
        wizard = self.wizard()
        plaintiff_is_company = False
        if wizard is not None:
            plaintiff_is_company = any(
                card["is_company"].isChecked()
                for card in wizard.party_page.plaintiff_widgets
            )
        return evaluate_labor_eligibility(
            self.get_labor_procedure(),
            refusal_ground=self.get_refusal_ground(),
            role=self.get_labor_role(),
            delay_exception=self.get_delay_exception(),
            plaintiff_is_company=plaintiff_is_company,
            commission=self.arb_commission.text(),
            application_date=self.arb_application_date.text(),
            acceptance_date=self.arb_acceptance_date.text(),
            receipt_date=self.arb_receipt_date.text(),
            termination_claim=self.get_termination_claim(),
            termination_basis=self.get_termination_basis(),
            termination_reason=self.termination_reason.toPlainText(),
            emp_join_date=self.emp_join_date.text(),
            emp_term_date=self.emp_term_date.text(),
            job_title=self.job_title.text(),
            monthly_salary=self.monthly_salary.text(),
            avg_monthly_salary=self.avg_monthly_salary.text(),
            service_years=self.service_years.text(),
            severance_amount=self.severance_amount.text(),
            is_no_contract=self.get_has_no_contract(),
            double_wage_period=self.double_wage_period.text(),
            double_wage_amount=self.double_wage_amount.text(),
            has_unpaid_annual_leave=self.get_has_unpaid_annual_leave(),
            annual_leave_days=self.annual_leave_days.text(),
            annual_leave_amount=self.annual_leave_amount.text(),
            unpaid_months=self.unpaid_months.text(),
            overtime_pay=self.overtime_pay.text(),
            require_substantive_claim=require_substantive_claim,
        )

    def initializePage(self):
        """Subscribe to party-form changes once the page can see the wizard.

        The plaintiff's company/natural-person form lives on the party page and
        changes without touching any widget on this page; without this wiring
        the guidance hint and the Next button would go stale when the user
        marks a plaintiff as a company. The wiring is idempotent.
        """
        wizard = self.wizard()
        if wizard is not None and not getattr(self, "_party_form_wired", False):
            self._party_form_wired = True
            wizard.party_page.completeChanged.connect(self._refresh_conditional)
        self._refresh_conditional()

    def _refresh_unpaid_period(self, text):
        message = ""
        if text.strip():
            result = validate_month_range_text(text)
            message = result.message
            if not result.is_valid:
                message += "。初稿将保留原文，不自动计算欠薪金额，请人工核对。"
        _set_status(self.unpaid_period_hint, message)

    def _destination_issue(self):
        """A court is required only when the complaint is the target document."""
        if self.get_labor_procedure() == PROCEDURE_NOT_APPLIED:
            return ""
        if not self.court_name.text().strip():
            return "请填写建议管辖法院（民事起诉状需要载明受诉法院）。"
        return ""

    def _conditional_issue(self):
        """The blocking explanation for the current selection, or ``""``."""
        eligibility = self.evaluate_current()
        if not eligibility.eligible:
            return eligibility.reason
        return self._destination_issue()

    def _refresh_conditional(self):
        state = self.get_labor_procedure()
        self.procedure_description.setText(
            PROCEDURE_DESCRIPTIONS.get(state, "") if state else "请先选择当前所处的仲裁程序阶段。"
        )
        self._update_conditional_rows()
        eligibility = self.evaluate_current()
        issue = eligibility.reason if not eligibility.eligible else self._destination_issue()
        local_issue = ""
        if not issue and all(w.text() for w in (self.emp_join_date, self.job_title, self.monthly_salary)):
            full_check = self.evaluate_current(require_substantive_claim=True)
            if not full_check.eligible:
                if full_check.field:
                    local_issue = full_check.reason
                else:
                    issue = full_check.reason
        _set_status(self.employment_hint, local_issue)
        if issue:
            _set_status(self.arbitration_hint, issue)
            self.procedure_warning.setVisible(False)
        else:
            _set_status(self.arbitration_hint, "")
            self.procedure_warning.setText(eligibility.warning)
            self.procedure_warning.setVisible(bool(eligibility.warning))
        show_tips = self.get_labor_role() == ROLE_EMPLOYEE and bool(eligibility.eligible)
        self.employee_evidence_tips_panel.setVisible(show_tips)
        if not show_tips and self.employee_evidence_tips_toggle.isChecked():
            self.employee_evidence_tips_toggle.setChecked(False)
        if not show_tips:
            self.employee_procedure_toggle.setChecked(False)
        self.employee_procedure_body.setText(get_employee_procedure_reference(state) if show_tips else "")
        self.completeChanged.emit()

    def _on_evidence_tips_toggled(self, checked):
        expanded = bool(checked)
        self.employee_evidence_tips_body.setVisible(expanded)
        self.employee_evidence_tips_toggle.setText(
            "收起欠薪举证核对清单" if expanded else "展开欠薪举证核对清单"
        )

    def _on_procedure_reference_toggled(self, checked):
        self.employee_procedure_body.setVisible(checked)
        self.employee_procedure_toggle.setText("收起劳动程序说明" if checked else "展开劳动程序说明")

    def isComplete(self):
        if not super().isComplete():
            return False
        return (
            self.evaluate_current(require_substantive_claim=True).eligible
            and not self._destination_issue()
        )

    def validatePage(self):
        eligibility = self.evaluate_current(require_substantive_claim=True)
        issue = eligibility.reason if not eligibility.eligible else self._destination_issue()
        if eligibility.field:
            _set_status(self.employment_hint, eligibility.reason)
            getattr(self, eligibility.field).setFocus()
            return False
        if issue:
            _set_status(self.arbitration_hint, issue)
            if eligibility.eligible:
                self.court_name.setFocus()
            else:
                self.procedure_combo.setFocus()
            return False
        return True

    # ------------------------------------------------------------------ #
    # State accessors (used by the draft adapter and the model builder)
    # ------------------------------------------------------------------ #

    def get_labor_procedure(self):
        """Return the selected procedural state, or ``None`` when unselected."""
        return self.procedure_combo.currentData()

    def get_refusal_ground(self):
        """Return the selected non-acceptance ground, or ``None``."""
        return _checked_choice(self.refusal_group, self._refusal_buttons)

    def get_labor_role(self):
        """Return the selected party role, or ``None``."""
        return _checked_choice(self.role_group, self._role_buttons)

    def get_delay_exception(self):
        """Return ``True`` / ``False`` / ``None`` (unconfirmed) delay cause."""
        return _tri_state_value(self.delay_group)

    def get_has_no_contract(self):
        """Return ``True`` / ``False`` / ``None`` (unconfirmed) no-contract status."""
        return _tri_state_value(self.is_no_contract_group)

    def get_termination_claim(self):
        """Return selected termination relief code, or ``None``."""
        return self.termination_claim_combo.currentData()

    def get_termination_basis(self):
        """Return selected Article 46 severance basis code, or ``None``."""
        return self.termination_basis_combo.currentData()

    def get_has_unpaid_annual_leave(self):
        """Return ``True`` / ``False`` / ``None`` (unconfirmed) annual-leave status."""
        return _tri_state_value(self.annual_leave_group)
