"""Technical input-domain checks for active document fields, not legal eligibility.

Raw draft text is never modified. Numeric syntax mirrors the existing editor;
calendar dates use the shared parser, while free-text periods are left intact.
"""
from dataclasses import dataclass, fields, is_dataclass
from decimal import Decimal, DecimalException
import re

from models.calculations import DECIMAL_INPUT_TOKEN, MAX_MONETARY_OPERAND, quantize_money
from models.constants import (
    BUYER_BREACH_QUALITY_DEFECT, BUYER_CLAIM_PENALTY, BUYER_CLAIM_PRICE_REDUCTION,
    BUYER_CLAIM_REFUND, BUYER_CLAIM_TERMINATION, BUYER_DELIVERY_DEFECTIVE,
    BUYER_TERM_NOTIFIED, CAPACITY_MINOR, CLAIM_MODE_ARREARS, CLAIM_MODE_INCREASE,
    CONTRACT_ROLE_BUYER, LABOR_SERVICE_INTEREST_AGREED, LABOR_TERM_ILLEGAL_2N,
    LABOR_TERM_SEVERANCE_N, LESSEE_CLAIM_DEPOSIT, LESSEE_CLAIM_PREPAID,
    LESSEE_TERM_MUTUAL, LESSEE_TERM_BREACH_REQUEST, LOAN_DISBURSEMENT_MULTIPLE, LOAN_GUARANTOR_PRESENT,
    GUARANTEE_PERIOD_AGREED, PRIOR_INSTRUMENT_COURT,
    PROCEDURE_ACCEPTANCE_OVERDUE, PROCEDURE_AWARD_OVERDUE, PROCEDURE_FINAL_AWARD,
    PROCEDURE_NON_FINAL_AWARD, PROCEDURE_NOT_ACCEPTED, PROCEDURE_NOT_APPLIED,
    PRESERVATION_CLUES_NETWORK, PRESERVATION_CLUES_SPECIFIC, PRESERVATION_GUARANTEE_INSURANCE,
    PRESERVATION_GUARANTEE_THIRD_PARTY, RENTAL_ROLE_LESSEE,
    DISBURSEMENT_TEXT_LIMITS, LOAN_GUARANTOR_TEXT_LIMITS, MAX_DISBURSEMENT_ROWS,
    LABOR_SERVICE_PAYMENT_TEXT_LIMITS, MAX_LABOR_SERVICE_PAYMENTS,
    RENTAL_OBLIGATION_TEXT_LIMITS, STATUTORY_REP_TEXT_LIMITS,
    PRESERVATION_TEXT_LIMITS, PRESERVATION_CLUE_TEXT_LIMITS, MAX_PRESERVATION_CLUES,
)
from models.document_ir import (
    build_address_document, build_arbitration_document, build_complaint_document,
    build_evidence_document, build_preservation_document,
)
from models.field_registry import TEXT_FIELDS
from models.validation import DateStatus, parse_full_date
from models.text_contract import (
    AGENT_TEXT_LIMITS as _AGENT_TEXT_LIMITS, EVIDENCE_TEXT_LIMITS,
    MAX_EVIDENCE_ROWS, MAX_PARTIES_PER_SIDE, MAX_REPAYMENT_ROWS,
    PARTY_TEXT_LIMITS, REPAYMENT_TEXT_LIMITS, text_contract_error,
)


@dataclass(frozen=True)
class InputIssue:
    target: str
    focus_key: str
    label: str
    message: str


_DECIMAL = re.compile(DECIMAL_INPUT_TOKEN)
# XML 1.0 Char: allow tab, LF, CR, CJK/supplementary characters and literal
# metacharacters; the DOCX writer escapes metacharacters itself.
_XML_FORBIDDEN = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")


def validate_xml_text(value, label):
    if isinstance(value, str) and _XML_FORBIDDEN.search(value):
        return f"{label}含有 Word 文书无法保存的控制字符或无效 Unicode 字符，请核对并修正。"
    return None


def validate_numeric_text(value, label):
    """Return a safe message for out-of-contract non-empty numeric input."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if isinstance(value, str):
        valid = _DECIMAL.fullmatch(value.strip()) is not None
    elif isinstance(value, (int, float, Decimal)) and not isinstance(value, bool):
        try:
            number = Decimal(str(value))
            valid = (number.is_finite() and 0 <= number <= MAX_MONETARY_OPERAND
                     and number == quantize_money(number))
        except (DecimalException, ValueError, OverflowError):
            valid = False
    else:
        valid = False
    if not valid:
        return f"{label}格式不正确，请填写非负数字（最多12位整数和2位小数）。"
    return None


def validate_full_date_text(value, label):
    try:
        result = parse_full_date(value)
        valid = result.status in (DateStatus.EMPTY, DateStatus.VALID)
    except (ValueError, TypeError, OverflowError):
        valid = False
    if not valid:
        return f"{label}不是有效完整日期，请核对日历日期并按 YYYY-MM-DD 等完整日期格式填写。"
    return None


# Names follow the actual case-page widget and model registry, so the review
# action can return to the field instead of guessing from error message text.
_LABELS = {
    "loan_date": "借款发生日期", "loan_reason": "借款理由", "principal": "借款本金",
    "rate": "约定年利率", "start_date": "利息起算日期", "remaining_principal": "剩余未还本金",
    "payment_method": "交付方式", "demand_date": "催款时间", "demand_method": "催款方式",
    "contract_date": "合同签订日期", "contract_name": "合同名称", "product_name": "产品名称及数量",
    "total_amount": "合同总金额", "delivery_date": "交付日期", "unpaid_amount": "尚欠未付金额",
    "penalty_amount": "违约金或逾期利息", "overdue_start": "逾期起算日期", "overdue_end": "逾期截止日期",
    "buyer_paid_amount": "已付金额", "buyer_pay_date": "付款日期", "buyer_breach_detail": "违约事实",
    "buyer_objection_date": "质量异议日期", "buyer_termination_date": "解除通知日期",
    "buyer_refund_amount": "退还货款金额", "buyer_price_reduction_amount": "质量减价金额",
    "buyer_penalty_amount": "违约金或赔偿金额", "buyer_demand_record": "沟通催告情况",
    "property_addr": "物业地址", "house_area": "房屋面积", "fee_rate": "物业费单价",
    "period_start": "计费起始日期", "period_end": "计费截止日期", "total_input": "人工确认总金额",
    "late_fee_logic": "违约金约定", "demand_record": "催告沟通情况",
    "emp_join_date": "入职日期", "emp_term_date": "离职或截止日期", "job_title": "岗位名称",
    "monthly_salary": "月工资标准", "unpaid_months": "欠薪期间", "overtime_hours": "加班时数",
    "overtime_pay": "加班费", "social_sec_info": "社保信息", "arb_commission": "仲裁机构",
    "arb_case_no": "仲裁案号", "arb_receipt_date": "收到裁决或通知日期",
    "arb_application_date": "申请仲裁日期", "arb_acceptance_date": "仲裁受理日期",
    "double_wage_period": "双倍工资期间", "double_wage_amount": "双倍工资差额",
    "termination_reason": "解除终止原因", "avg_monthly_salary": "平均月工资", "service_years": "工作年限",
    "severance_amount": "补偿赔偿金额", "annual_leave_days": "未休年假天数", "annual_leave_amount": "年休假工资金额",
    "marriage_date": "结婚登记日期", "child_name": "子女姓名", "child_birthday": "子女出生日期",
    "custody_preference": "抚养权诉求", "support_monthly": "月抚养费金额", "divorce_reason": "离婚原因",
    "separation_start_date": "分居起始日期", "asset_description": "财产分割内容",
    "property_address": "租赁房屋地址", "lease_start": "租赁起始日期", "lease_end": "租赁截止日期",
    "monthly_rent": "月租金", "payment_cycle": "租金支付方式", "arrears_start": "欠租起始日期",
    "arrears_end": "欠租截止日期", "arrears_amount": "欠租金额", "late_fee": "违约金金额",
    "defendant_obligations": "被告责任说明", "termination_date": "解除日期", "deposit_amount": "押金金额",
    "deposit_pay_date": "押金支付日期", "deposit_deduction_note": "押金扣除说明",
    "deposit_refund_amount": "押金退还金额", "prepaid_period": "预付租金期间", "prepaid_refund_amount": "预付租金退还金额",
    "undelivered_reason": "未交房说明", "lessee_termination_reason": "解除原因",
    "divorce_reg_date": "离婚登记或裁判生效日期", "agreement_date": "离婚协议签署日期",
    "prior_case_no": "原案案号", "agreed_payment_rule": "原抚养费约定", "arrears_period": "欠付期间",
    "confirmed_balance": "确认欠付余额", "prior_monthly_amount": "原月抚养费", "proposed_monthly_amount": "拟主张月抚养费",
    "increase_effective_date": "拟调整起始时间", "increase_reason_detail": "调整或确定抚养费理由",
    "work_content": "提供劳务内容", "work_location": "劳务地点", "work_period": "劳务期间", "pay_standard": "计酬标准",
    "agreed_total": "应得报酬总额", "settlement_date": "结算或欠条日期", "interest_start_date": "利息起算日期",
    "interest_rate": "约定年利率", "court_name": "受诉法院", "extra_claims": "其他诉讼请求", "extra_facts": "补充事实与理由",
}

_DATES = {
    "loan": {"loan_date", "start_date"},
    "contract": {"contract_date", "delivery_date", "overdue_start", "overdue_end", "buyer_pay_date",
                 "buyer_objection_date", "buyer_termination_date"},
    "property": {"period_start", "period_end"},
    "labor": {"emp_join_date", "emp_term_date", "arb_receipt_date", "arb_application_date", "arb_acceptance_date"},
    "divorce": {"marriage_date", "child_birthday", "separation_start_date"},
    "rental": {"contract_date", "lease_start", "lease_end", "arrears_start", "arrears_end", "termination_date",
               "deposit_pay_date", "delivery_date"},
    "child_support": {"divorce_reg_date", "agreement_date"},
    "labor_service": {"settlement_date", "interest_start_date"},
}


def _choice(model, choices, attr, raw_key=None):
    return (choices or {}).get(raw_key or attr, getattr(model, attr, None))


def _active_specs(case_type, model, choices):
    """Mirror explicit existing branch visibility, not legal eligibility rules."""
    inactive = set()
    if case_type == "loan":
        if _choice(model, choices, "disbursement_mode", "loan_disbursement_mode") == LOAN_DISBURSEMENT_MULTIPLE:
            inactive.update(("loan_date", "payment_method"))
        if _choice(model, choices, "has_repayment") is not True:
            inactive.add("remaining_principal")
    elif case_type == "contract":
        buyer = _choice(model, choices, "contract_role") == CONTRACT_ROLE_BUYER
        if buyer:
            inactive.update(("delivery_date", "unpaid_amount", "penalty_amount", "overdue_start", "overdue_end"))
            claims = getattr(model, "buyer_claims", ()) or ()
            quality = (_choice(model, choices, "buyer_breach_type") == BUYER_BREACH_QUALITY_DEFECT
                       or _choice(model, choices, "buyer_delivery_status") == BUYER_DELIVERY_DEFECTIVE)
            if not quality:
                inactive.add("buyer_objection_date")
            if BUYER_CLAIM_TERMINATION not in claims or _choice(model, choices, "buyer_termination_basis") != BUYER_TERM_NOTIFIED:
                inactive.add("buyer_termination_date")
            for code, name in ((BUYER_CLAIM_REFUND, "buyer_refund_amount"),
                               (BUYER_CLAIM_PRICE_REDUCTION, "buyer_price_reduction_amount"),
                               (BUYER_CLAIM_PENALTY, "buyer_penalty_amount")):
                if code not in claims:
                    inactive.add(name)
        else:
            inactive.update(spec.widget for spec in TEXT_FIELDS[case_type] if spec.widget.startswith("buyer_"))
    elif case_type == "labor":
        state = _choice(model, choices, "labor_procedure")
        if state not in (PROCEDURE_NOT_ACCEPTED, PROCEDURE_NON_FINAL_AWARD, PROCEDURE_FINAL_AWARD):
            inactive.add("arb_receipt_date")
        if state != PROCEDURE_ACCEPTANCE_OVERDUE:
            inactive.add("arb_application_date")
        if state != PROCEDURE_AWARD_OVERDUE:
            inactive.add("arb_acceptance_date")
        if state == PROCEDURE_NOT_APPLIED:
            inactive.update(("court_name", "arb_case_no"))
        if _choice(model, choices, "is_no_contract") is not True:
            inactive.update(("double_wage_period", "double_wage_amount"))
        if _choice(model, choices, "labor_termination_claim") not in (LABOR_TERM_SEVERANCE_N, LABOR_TERM_ILLEGAL_2N):
            inactive.update(("termination_reason", "avg_monthly_salary", "service_years", "severance_amount"))
        if _choice(model, choices, "has_unpaid_annual_leave") is not True:
            inactive.update(("annual_leave_days", "annual_leave_amount"))
    elif case_type == "rental":
        lessee = _choice(model, choices, "rental_role") == RENTAL_ROLE_LESSEE
        if lessee:
            inactive.update(("arrears_start", "arrears_end", "arrears_amount", "late_fee"))
            claims = getattr(model, "lessee_claims", ()) or ()
            if LESSEE_CLAIM_DEPOSIT not in claims:
                inactive.update(("deposit_amount", "deposit_pay_date", "deposit_deduction_note", "deposit_refund_amount"))
            if LESSEE_CLAIM_PREPAID not in claims:
                inactive.update(("prepaid_period", "prepaid_refund_amount"))
            if _choice(model, choices, "premises_delivered", "lessee_premises_delivered") is not True:
                inactive.add("delivery_date")
            if _choice(model, choices, "premises_delivered", "lessee_premises_delivered") is not False:
                inactive.add("undelivered_reason")
            basis = _choice(model, choices, "lessee_termination_basis")
            if basis != LESSEE_TERM_MUTUAL:
                inactive.add("termination_date")
            if basis not in (LESSEE_TERM_MUTUAL, LESSEE_TERM_BREACH_REQUEST):
                inactive.add("lessee_termination_reason")
        else:
            inactive.update(("deposit_amount", "deposit_pay_date", "deposit_deduction_note", "deposit_refund_amount",
                             "prepaid_period", "prepaid_refund_amount", "delivery_date", "undelivered_reason", "lessee_termination_reason"))
            if _choice(model, choices, "lease_status") != "terminated":
                inactive.add("termination_date")
    elif case_type == "child_support":
        mode = _choice(model, choices, "claim_mode", "cs_claim_mode")
        if mode != CLAIM_MODE_ARREARS:
            inactive.update(("agreed_payment_rule", "arrears_period", "confirmed_balance"))
        if mode != CLAIM_MODE_INCREASE:
            inactive.update(("prior_monthly_amount", "proposed_monthly_amount", "increase_effective_date", "increase_reason_detail"))
        if mode != CLAIM_MODE_INCREASE or _choice(model, choices, "prior_instrument", "cs_prior_instrument") != PRIOR_INSTRUMENT_COURT:
            inactive.add("prior_case_no")
    elif case_type == "labor_service":
        if _choice(model, choices, "has_settlement_doc") is not True:
            inactive.add("settlement_date")
        if _choice(model, choices, "ls_interest_mode") != LABOR_SERVICE_INTEREST_AGREED:
            inactive.update(("interest_start_date", "interest_rate"))
    return tuple(spec for spec in TEXT_FIELDS.get(case_type, ()) if spec.widget not in inactive)


def _issue(target, focus_key, label, message):
    return InputIssue(target, focus_key, label, message) if message else None



def _raw_text_issue(value, label, limit):
    # Models have historically accepted direct numeric objects. Raw string
    # inputs retain the storage contract; do not apply a raw cap to derived IR.
    if isinstance(value, str):
        reason = text_contract_error(value, limit)
        if reason:
            if len(value) > limit:
                return f"{label}最多允许 {limit} 个字符，请缩短后重试。"
            # Storage uses LF-only normalized multiline strings, but direct
            # model/IR callers may legitimately retain XML-compatible CR.
            # Accept it only if the complete original string is XML-safe; no
            # transformation is made to the original field or rendered text.
            if "\r" in value and validate_xml_text(value, label) is None:
                return None
            return f"{label}{reason}"
    return None


def _row_issue(rows, label, focus, limits, maximum, *, amount_key="amount", date_key="date"):
    rows = rows or ()
    if len(rows) > maximum:
        return _issue("claim", focus, label, f"{label}最多允许 {maximum} 项，请核对记录。")
    for index, row in enumerate(rows, 1):
        if not isinstance(row, dict):
            continue  # existing semantic/structural gate owns malformed row shapes
        for key, limit in limits.items():
            value = row.get(key, "")
            name = f"{label}第{index}项"
            message = validate_xml_text(value, name) or _raw_text_issue(value, name, limit)
            if not message and key == amount_key:
                message = validate_numeric_text(value, f"{name}金额")
            elif not message and key == date_key:
                message = validate_full_date_text(value, f"{name}日期")
            if message:
                target = f"obligation:{index - 1}:{key}" if focus == "obligations" else focus
                return _issue("claim", target, name, message)
    return None


def first_case_input_issue(case_type, model, choices):
    """Check active typed fields and source text without rendering or mutation."""
    if not isinstance(case_type, str) or case_type not in TEXT_FIELDS:
        return _issue("case", "", "案由", "请重新选择受支持的案由。")
    if model is None:
        return _issue("claim", "", "案情", "暂无法核对当前案情，请返回核对后再试。")

    for spec in _active_specs(case_type, model, choices):
        if spec.model_attr is None:
            if spec.widget == "extra_claims":
                value = "\n".join(str(line) for line in getattr(model, "extra_claims", ()) or ())
            elif spec.widget == "extra_facts":
                value = getattr(model, "extra_facts", "")
            else:
                continue  # calculator-only inputs and raw choice transport
        else:
            value = getattr(model, spec.model_attr, "")
        label = _LABELS.get(spec.widget, "案情填写内容")
        message = validate_xml_text(value, label) or _raw_text_issue(value, label, spec.limit)
        if not message and spec.numeric:
            message = validate_numeric_text(value, label)
        elif not message and spec.widget in _DATES.get(case_type, ()):
            message = validate_full_date_text(value, label)
        if message:
            return _issue("claim", spec.widget, label, message)
    row_checks = []
    if case_type == "loan":
        if _choice(model, choices, "disbursement_mode", "loan_disbursement_mode") == LOAN_DISBURSEMENT_MULTIPLE:
            row_checks.append((getattr(model, "disbursement_records", ()), "出借记录", "disbursement_table", DISBURSEMENT_TEXT_LIMITS, MAX_DISBURSEMENT_ROWS))
        if _choice(model, choices, "has_repayment") is True:
            row_checks.append((getattr(model, "repayment_records", ()), "还款记录", "repayment_table", REPAYMENT_TEXT_LIMITS, MAX_REPAYMENT_ROWS))
        if _choice(model, choices, "guarantor_mode", "loan_guarantor_mode") == LOAN_GUARANTOR_PRESENT:
            guarantors = getattr(model, "guarantor_rows", ()) or ()
            if len(guarantors) > MAX_PARTIES_PER_SIDE:
                return _issue("claim", "guarantor_panel", "保证人记录", f"保证人记录最多允许 {MAX_PARTIES_PER_SIDE} 项。")
            for index, row in enumerate(guarantors, 1):
                if not isinstance(row, dict) or not row.get("is_guarantor"):
                    continue
                for key, limit in LOAN_GUARANTOR_TEXT_LIMITS.items():
                    if key == "guarantee_period_text" and row.get("guarantee_period_mode") != GUARANTEE_PERIOD_AGREED:
                        continue
                    value = row.get(key, "")
                    label = f"保证人第{index}项"
                    message = validate_xml_text(value, label) or _raw_text_issue(value, label, limit)
                    if not message and key == "guarantee_date":
                        message = validate_full_date_text(value, f"{label}保证日期")
                    if message:
                        return _issue("claim", "guarantor_panel", label, message)
    elif case_type == "child_support" and _choice(model, choices, "claim_mode", "cs_claim_mode") == CLAIM_MODE_ARREARS:
        row_checks.append((getattr(model, "support_payments", ()), "抚养费实付记录", "payment_table", REPAYMENT_TEXT_LIMITS, MAX_REPAYMENT_ROWS))
    elif case_type == "labor_service" and _choice(model, choices, "has_partial_payment") is True:
        row_checks.append((getattr(model, "payment_records", ()), "已付劳务费记录", "payment_table", LABOR_SERVICE_PAYMENT_TEXT_LIMITS, MAX_LABOR_SERVICE_PAYMENTS))
    elif case_type == "rental" and len(getattr(model.party_manager, "defendants", ())) > 1:
        issue = _row_issue(getattr(model, "defendant_obligation_rows", ()), "被告义务记录", "obligations",
                           RENTAL_OBLIGATION_TEXT_LIMITS, MAX_PARTIES_PER_SIDE, amount_key="rent_share")
        if issue:
            return issue
    for rows, label, focus, limits, maximum in row_checks:
        issue = _row_issue(rows, label, focus, limits, maximum)
        if issue:
            return issue
    return None


_PERSONAL = {
    "name": ("name", "姓名"), "id_number": ("id", "证件号码"), "address": ("addr", "住址"),
    "phone": ("phone", "联系电话"), "birth_date": ("birth", "出生日期"), "gender": ("gender", "性别"),
    "ethnicity": ("ethnicity_other", "民族"), "occupation": ("occupation", "职业"),
    "id_type": ("id_type", "证件类型"), "workplace": ("workplace", "工作单位"),
    "position": ("position", "职务"), "habitual_residence": ("habitual_residence", "经常居住地"),
}
_COMPANY = {"name": ("name", "名称"), "address": ("addr", "住所地"), "phone": ("phone", "联系电话"),
            "credit_code": ("credit_code", "统一社会信用代码"), "legal_representative": ("legal_rep", "法定代表人"),
            "registered_address": ("registered_address", "登记注册地"), "organization_type": ("organization_type", "单位类型")}


def _arbitration(model):
    check = getattr(model, "is_arbitration_application", None)
    return bool(callable(check) and check())


def _source_document_issue(model):

    manager = getattr(model, "party_manager", None)
    arbitration = _arbitration(model)
    groups = ("plaintiffs", "defendants") if arbitration else ("plaintiffs", "defendants", "third_parties")
    roles = ("原告", "被告", "第三人")
    for role, attr in enumerate(groups):
        parties = getattr(manager, attr, ()) or ()
        if len(parties) > MAX_PARTIES_PER_SIDE:
            label = roles[role]
            return _issue("party", f"limit:party-role:{role}", label, f"{label}最多允许 {MAX_PARTIES_PER_SIDE} 人。")
        for index, party in enumerate(parties):
            mapping = _COMPANY if getattr(party, "is_company", False) else _PERSONAL
            for name, (widget, field_label) in mapping.items():
                label = f"{roles[role]}{index + 1} {field_label}"
                value = getattr(party, name, "")
                message = validate_xml_text(value, label) or _raw_text_issue(value, label, PARTY_TEXT_LIMITS[name])
                if not message and name == "birth_date":
                    message = validate_full_date_text(value, label)
                if message:
                    return _issue("party", f"party:{role}:{index}:{widget}", label, message)
    agent = getattr(model, "agent", None)
    if agent is not None and (getattr(agent, "name", "") or "").strip():
        for name, label in (("name", "代理人姓名"), ("type", "代理人类型"), ("org", "代理人单位"),
                            ("phone", "代理人电话"), ("authority", "代理权限")):
            value = getattr(agent, name, "")
            message = validate_xml_text(value, label) or _raw_text_issue(value, label, _AGENT_TEXT_LIMITS[name])
            if message:
                return _issue("party", f"agent:{name}", label, message)
    if not arbitration:
        reps = getattr(model, "statutory_representatives", ()) or ()
        if len(reps) > 1:
            return _issue("claim", "rep_name", "法定代理人记录", "当前模板最多允许 1 项共同法定代理人记录。")
        for rep in reps:
            if not (getattr(rep, "name", "") or "").strip():
                continue
            for name, label in (("name", "姓名"), ("gender", "性别"), ("birth_date", "出生日期"),
                                ("ethnicity", "民族"), ("relation", "关系"), ("qualification_basis", "资格依据"),
                                ("id_type", "证件类型"), ("id_number", "证件号码"), ("phone", "电话"), ("address", "住址")):
                full_label = f"法定代理人{label}"
                value = getattr(rep, name, "")
                message = validate_xml_text(value, full_label) or _raw_text_issue(value, full_label, STATUTORY_REP_TEXT_LIMITS[name])
                if not message and name == "birth_date":
                    message = validate_full_date_text(value, full_label)
                if message:
                    widget = "rep_qualification" if name == "qualification_basis" else "rep_" + name
                    return _issue("claim", widget, full_label, message)
    evidence = getattr(model, "evidences", ()) or ()
    if len(evidence) > MAX_EVIDENCE_ROWS:
        return _issue("evidence", "", "证据清单", f"证据清单最多允许 {MAX_EVIDENCE_ROWS} 项。")
    for index, item in enumerate(evidence):
        for name, label in (("name", "证据名称"), ("target", "证明对象"), ("note", "备注")):
            full_label = f"第{index + 1}项已确认{label}"
            value = getattr(item, name, "")
            message = validate_xml_text(value, full_label)
            if not message and name in EVIDENCE_TEXT_LIMITS:
                message = _raw_text_issue(value, full_label, EVIDENCE_TEXT_LIMITS[name])
            if message:
                return _issue("evidence", f"evidence:{index}:{name}", full_label, message)
    return None


def _ir_strings(value):
    if isinstance(value, str):
        yield value
    elif is_dataclass(value):
        for field in fields(value):
            yield from _ir_strings(getattr(value, field.name))
    elif isinstance(value, (list, tuple)):
        for entry in value:
            yield from _ir_strings(entry)



def _preservation_source_issue(model):
    config = getattr(model, "preservation", None)
    if not getattr(config, "enabled", False):
        return None
    fields_to_check = [("amount", "请求保全金额"), ("exceed_explanation", "保全金额说明"),
                       ("urgency_facts", "保全紧迫性事实"), ("guarantee_detail", "担保详情")]
    if config.guarantee_mode in (PRESERVATION_GUARANTEE_INSURANCE, PRESERVATION_GUARANTEE_THIRD_PARTY):
        fields_to_check.append(("guarantee_provider", "担保方"))
    if config.clues_mode == PRESERVATION_CLUES_NETWORK:
        fields_to_check.append(("network_inquiry_reason", "网络查询原因"))
    for attr, label in fields_to_check:
        value = getattr(config, attr, "")
        message = validate_xml_text(value, label) or _raw_text_issue(value, label, PRESERVATION_TEXT_LIMITS[attr])
        if not message and attr == "amount":
            message = validate_numeric_text(value, label)
        if message:
            return _issue("configure", attr, label, message)
    if config.clues_mode == PRESERVATION_CLUES_SPECIFIC:
        if len(config.clues or ()) > MAX_PRESERVATION_CLUES:
            return _issue("configure", "clues", "财产线索", f"财产线索最多允许 {MAX_PRESERVATION_CLUES} 项。")
        for index, row in enumerate(config.clues or (), 1):
            for attr, name in (("identifier", "线索标识"), ("detail", "线索详情")):
                label = f"第{index}项财产{name}"
                value = row.get(attr, "")
                message = validate_xml_text(value, label) or _raw_text_issue(value, label, PRESERVATION_CLUE_TEXT_LIMITS[attr])
                if message:
                    return _issue("configure", f"clue:{index - 1}:{attr}", label, message)
    return None

def first_document_text_issue(case_type, model, choices, *, preservation=False):
    """Check precise source fields and the actual selected document IR as a backstop."""
    try:
        source = _preservation_source_issue(model) if preservation else _source_document_issue(model)
        if source:
            return source
        if preservation:
            documents = [("configure", "财产保全申请书", build_preservation_document(model))]
        else:
            arbitration = _arbitration(model)
            pleading = build_arbitration_document(model) if arbitration else build_complaint_document(model)
            documents = [("claim", "案情文书", pleading), ("evidence", "证据清单", build_evidence_document(model))]
            if not arbitration:
                documents.append(("party", "送达地址确认书", build_address_document(model)))
    except Exception:
        target = "configure" if preservation else "claim"
        label = "财产保全申请书" if preservation else "案情文书"
        return _issue(target, "", label, f"{label}内容无法安全生成，请返回核对相关填写内容后重试。")
    for target, label, document in documents:
        for text in _ir_strings(document):
            message = validate_xml_text(text, label)
            if message:
                return _issue(target, "", label, message)
    return None
