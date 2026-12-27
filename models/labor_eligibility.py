# File: models/labor_eligibility.py
# Purpose: Pure labour-dispute procedural classification and eligibility evaluator.
# Encoding: UTF-8
"""Pure labour-dispute eligibility rules shared by UI hints, export gates, and models."""

import datetime
import re
from dataclasses import dataclass
from decimal import Decimal

from models.calculations import (
    CalculationError,
    DECIMAL_INPUT_TOKEN,
    MAX_MONETARY_OPERAND,
    format_money,
    parse_decimal,
    quantize_money,
)
from models.validation import parse_full_date
from models.constants import (
    ACCEPTANCE_DECISION_DAYS,
    ARBITRATION_NOTICE_BASIS,
    AWARD_DECISION_DAYS,
    AWARD_FILING_WINDOW_DAYS,
    GROUND_NOT_LABOR_DISPUTE,
    GROUND_NO_JURISDICTION,
    GROUND_PARTY_UNQUALIFIED,
    LABOR_PROCEDURES,
    LABOR_REFUSAL_GROUNDS,
    LABOR_ROLES,
    LABOR_SEVERANCE_BASES,
    LABOR_TERMINATION_CLAIMS,
    LABOR_TERM_ILLEGAL_2N,
    LABOR_TERM_NONE,
    LABOR_TERM_SEVERANCE_N,
    PROCEDURE_ACCEPTANCE_OVERDUE,
    PROCEDURE_APPLICATION_PENDING,
    PROCEDURE_AWARD_OVERDUE,
    PROCEDURE_FINAL_AWARD,
    PROCEDURE_MEDIATION_EFFECTIVE,
    PROCEDURE_NON_FINAL_AWARD,
    PROCEDURE_NOT_ACCEPTED,
    PROCEDURE_NOT_APPLIED,
    PROCEDURE_OTHER_OR_UNCERTAIN,
    ROLE_EMPLOYER,
)

_EMPLOYEE_TIME_LIMIT_REFERENCE = (
    "仲裁时效核对。劳动关系存续期间因拖欠劳动报酬发生争议，适用仲裁时效的特别规定；"
    "劳动关系终止后，需核对终止之日起一年的申请期间，以及是否有时效中断或中止。"
    "注意：该特别时效仅适用于拖欠劳动报酬，未签订书面劳动合同二倍工资差额、经济补偿等"
    "其他请求仍须分别核对一年普通仲裁时效。请核对劳动关系起止日期、主张权利记录和仲裁材料。"
)

_EMPLOYEE_AWARD_REFERENCES = {
    PROCEDURE_NON_FINAL_AWARD: (
        "非终局裁决。双方就同一裁决向同一法院起诉的，法院并案审理，双方互为原告和被告。"
        "仅就部分裁决事项起诉时，应区分已诉事项和未诉事项。属于法院受案范围的未诉事项，"
        "按裁审衔接规则由法院在判决主文确认。请对照裁决书、送达凭证和双方的诉讼请求。"
    ),
    PROCEDURE_FINAL_AWARD: (
        "终局裁决。劳动者不服裁决向基层人民法院起诉，与用人单位依据法定事由向中级人民法院申请撤销裁决，"
        "各有程序要求。劳动者起诉的同时用人单位申请撤销裁决的，中级人民法院不予受理或裁定驳回申请；"
        "若劳动者撤诉或被驳回起诉，用人单位可自收到裁定书之日起三十日内申请撤销裁决。"
        "如同一份裁决书同时包含终局裁决事项与非终局裁决事项，请结合裁决书全文核对各自程序或咨询专业人士。"
        "请区分裁决类型、双方收到裁决书的日期，以及是否已经起诉或收到撤销申请材料。"
    ),
}


def get_employee_procedure_reference(procedure):
    """Page-only reading material. The caller uses the shared eligibility result."""
    paragraphs = [_EMPLOYEE_TIME_LIMIT_REFERENCE]
    award_reference = _EMPLOYEE_AWARD_REFERENCES.get(procedure)
    if award_reference:
        paragraphs.append(award_reference)
    paragraphs.append(
        "依据查阅于 2026 年 12 月 1 日。参见《劳动争议调解仲裁法》第二十七条、第四十七至五十条，"
        "劳动争议司法解释（一）第四条、第二十一条，以及劳动人事争议裁审衔接意见（一）第十五项。"
        "请以收到的文书、实际日期及适用规则核对期限。"
    )
    return "\n\n".join(paragraphs)


class LaborProcedureGuard:
    """Static procedural notices shared by the wizard pages."""

    def get_warning_text(self):
        """Full procedural notice shown on the case-selection page."""
        return (
            "【法律程序风险提示】\n\n"
            "1. 先裁后审：劳动争议一般须先向劳动人事争议仲裁委员会申请仲裁，对仲裁裁决不服的，"
            "方可在收到裁决书之日起 15 日内向人民法院起诉；未经仲裁直接起诉的，法院通常不予受理。\n\n"
            "2. 例外情形：劳动者仅以用人单位出具的工资欠条为证据直接起诉，且诉讼请求不涉及劳动关系"
            "其他争议的，法院可按普通民事纠纷受理（参见最高人民法院劳动争议司法解释（一）第十五条）；"
            "本工具不为此情形生成劳动争议起诉状。\n\n"
            "3. 本工具按您如实选择的仲裁程序状态分流：尚未申请仲裁时生成劳动者一方的"
            "劳动仲裁申请书；仅对符合法定起诉条件的情形生成起诉状，对程序尚不具备或"
            "法律上不宜起诉的情形会明确说明原因。"
        )

    def get_persistent_notice(self):
        """Concise arbitration-precondition notice with an explicit basis time.

        Intended for the labour claim page's always-visible reminder; the full
        :meth:`get_warning_text` remains on the case-selection page.
        """
        return (
            "【仲裁前置程序提示】劳动争议一般须先向劳动人事争议仲裁委员会申请仲裁，"
            "对仲裁裁决不服方可向法院起诉；未经仲裁直接起诉的，法院通常不予受理。\n"
            + ARBITRATION_NOTICE_BASIS
        )


# --------------------------------------------------------------------------- #
# Dates
# --------------------------------------------------------------------------- #

_DATE_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def parse_date_text(text):
    """Parse a strict ``YYYY-MM-DD`` string into a :class:`datetime.date`.

    Returns ``None`` for blank, malformed or impossible dates; the caller
    decides whether that means "incomplete" or "invalid".
    """
    if text is None:
        return None
    stripped = text.strip()
    if not _DATE_PATTERN.match(stripped):
        return None
    try:
        return datetime.date.fromisoformat(stripped)
    except ValueError:
        return None


def _elapsed_days(text, today):
    """Return whole days between *text* (inclusive-until-today) and *today*."""
    parsed = parse_date_text(text)
    if parsed is None:
        return None
    return (today - parsed).days


# --------------------------------------------------------------------------- #
# Eligibility (single source of truth for page hint, export gate, document)
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class LaborEligibility:
    """Outcome of the procedural classification for complaint generation.

    ``eligible`` gates both wizard continuation and document export. ``reason``
    is the Chinese explanation shown when blocked (page hint and export gate).
    ``warning`` is the non-authoritative reminder shown when allowed.
    """

    eligible: bool
    reason: str = ""
    warning: str = ""
    field: str = ""

    def __bool__(self):
        return self.eligible


#: The 第12条 exception circumstances that justify arbitration delay; while any
#: applies, the direct-suit shortcut of 第29条/第43条第2款 is not reliable.
_DELAY_EXCEPTION_TEXT = (
    "移送管辖、送达延误、等待另案诉讼结果或评残结论、等待开庭、"
    "启动鉴定程序或委托其他部门调查取证"
)


def _delay_exception_reason():
    return (
        f"您确认案件的迟延与{_DELAY_EXCEPTION_TEXT}有关。在这些情形下，"
        "仲裁程序并未真正停滞，以逾期为由直接起诉可能不被法院受理"
        "（劳动争议司法解释（一）第12条）。建议等待相应程序结束，"
        "或咨询法律专业人士后再决定。本次不生成起诉状。"
    )


def build_termination_formula_hint(
    termination_claim, avg_monthly_salary="", service_years=""
):
    """Return read-only statutory formula & cap guidance for N or 2N claims.

    Never auto-fills any form field and never accounts for local social-average
    3x wage caps or pre-2008 transition rules; displays only an optional rough
    arithmetic reference when valid positive numbers are supplied.
    """
    if termination_claim not in (LABOR_TERM_SEVERANCE_N, LABOR_TERM_ILLEGAL_2N):
        return ""
    if termination_claim == LABOR_TERM_ILLEGAL_2N:
        base_text = (
            "【参考口径（不自动填入）】违法解除赔偿金为经济补偿标准的二倍（2N，不存在所谓“2N+1”，"
            "且主张赔偿金时不得再同时主张经济补偿金N；依据《劳动合同法》第47、87条及实施条例第25条）。"
            "计发规则：工作满1年按1个月、6个月以上不满1年按1年、不满6个月按半个月计付；"
            "月平均工资高于当地上年度职工月平均工资三倍的，按三倍封顶且支付年限最高不超过12年。"
            "用人单位解除行为是否构成违法解除以仲裁机构或人民法院最终认定为准。"
        )
        multiplier = Decimal("2")
        label = "2N 算术参考值"
    else:
        base_text = (
            "【参考口径（不自动填入）】经济补偿金（N）按劳动者在本单位工作年限每满1年支付1个月工资"
            "（6个月以上不满1年按1年算，不满6个月按半个月算；依据《劳动合同法》第46、47条）。"
            "计算基数一般为解除／终止前12个月应发平均工资；高于当地上年度职工月平均工资三倍的，"
            "按三倍封顶且支付年限最高不超过12年。"
        )
        multiplier = Decimal("1")
        label = "N 算术参考值"

    base, err_b = _validate_positive_money(avg_monthly_salary, "前12个月平均工资")
    years, err_y = _validate_positive_bounded(service_years, "工作折算年限", Decimal("100"))
    if not err_b and not err_y and base is not None and years is not None:
        raw = base * years * multiplier
        if raw <= MAX_MONETARY_OPERAND:
            est = format_money(quantize_money(raw))
            base_text += (
                f"\n当前输入参考：{format_money(base)} × {years} × {multiplier} = {est} 元"
                "（未计当地社平工资三倍封顶及2008年前后分段口径，仅供人工核对，请核实后自行填写确认金额）。"
            )
    return base_text


def build_annual_leave_formula_hint(monthly_salary="", annual_leave_days=""):
    """Return read-only statutory formula guidance for unpaid annual leave."""
    base_text = (
        "【参考口径（不自动填入）】《职工带薪年休假条例》第5条及《企业职工带薪年休假实施办法》第10、11条规定："
        "对职工应休未休的年休假天数，单位应当按照该职工日工资收入的300%支付年休假工资报酬"
        "（其中已正常发放100%期间工资的，差额部分为200%；日工资收入 = 月工资 ÷ 21.75天，不含加班工资）。"
        "请注意核对一年普通仲裁时效，并由人工核实后自行填写确认金额。"
    )
    salary, err_s = _validate_positive_money(monthly_salary, "月工资标准")
    days, err_d = _validate_positive_bounded(annual_leave_days, "未休年休假天数", Decimal("365"))
    if not err_s and not err_d and salary is not None and days is not None:
        daily = salary / Decimal("21.75")
        raw = daily * days * Decimal("2")
        if raw <= MAX_MONETARY_OPERAND:
            est = format_money(quantize_money(raw))
            base_text += (
                f"\n当前输入 200% 差额算术参考值：({format_money(salary)} ÷ 21.75) × {days} × 2 ≈ {est} 元"
                "（如月工资含加班费或存在部分已休折算请人工核减，请自行确认填写主张金额）。"
            )
    return base_text


def _validate_positive_money(raw_text, label):
    text = "" if raw_text is None else str(raw_text).strip()
    if not text:
        return None, f"请填写{label}。"
    try:
        value = parse_decimal(text, label)
    except CalculationError:
        return None, f"{label}格式不正确，请输入大于 0 的数字（最多 12 位整数和 2 位小数）。"
    if value is None or value <= 0:
        return None, f"{label}必须大于 0。"
    if value > MAX_MONETARY_OPERAND or value != quantize_money(value):
        return None, f"{label}超出支持范围（最多 12 位整数和 2 位小数）。"
    return value, ""


def _validate_positive_bounded(raw_text, label, upper_bound):
    text = "" if raw_text is None else str(raw_text).strip()
    if not text:
        return None, f"请填写{label}。"
    try:
        value = parse_decimal(text, label)
    except CalculationError:
        return None, f"{label}格式不正确，请输入大于 0 的数字（最多两位小数）。"
    if value is None or value <= 0:
        return None, f"{label}必须大于 0。"
    if value > upper_bound or value != quantize_money(value):
        return None, f"{label}须大于 0 且不超过 {upper_bound}（最多两位小数）。"
    return value, ""


def _employment_issue(join_text, end_text, job_title, salary, overtime, today):
    """Validate the facts printed by both employee templates at final review."""
    joined = parse_full_date(join_text).value
    if joined is None or joined > today:
        return LaborEligibility(False, "请填写有效的入职日期，不能晚于今天。", field="emp_join_date")
    if (end_text or "").strip():
        ended = parse_full_date(end_text).value
        if ended is None or ended > today:
            return LaborEligibility(False, "请核对离职/截止日期，仍在职可留空。", field="emp_term_date")
        if ended < joined:
            return LaborEligibility(False, "离职/截止日期早于入职日期，请核对后修正。", field="emp_term_date")
    if not (job_title or "").strip():
        return LaborEligibility(False, "请填写岗位名称，不能只输入空格。", field="job_title")
    for field, label, raw in (
        ("monthly_salary", "月工资标准", salary), ("overtime_pay", "加班费", overtime),
    ):
        text = (raw or "").strip()
        if field == "overtime_pay" and not text:
            continue
        _, issue = _validate_positive_money(text, label)
        if not issue and not re.fullmatch(DECIMAL_INPUT_TOKEN, text):
            issue = f"{label}请用普通数字填写，最多保留两位小数。"
        if issue:
            if field == "overtime_pay":
                issue += "不主张加班费时请留空。"
            return LaborEligibility(False, issue, field=field)
    return None


def evaluate_labor_eligibility(
    procedure,
    *,
    refusal_ground=None,
    role=None,
    delay_exception=None,
    plaintiff_is_company=False,
    commission="",
    application_date="",
    acceptance_date="",
    receipt_date="",
    today=None,
    termination_claim=None,
    termination_basis=None,
    termination_reason="",
    emp_join_date="",
    emp_term_date="",
    job_title="",
    monthly_salary="",
    avg_monthly_salary="",
    service_years="",
    severance_amount="",
    is_no_contract=None,
    double_wage_period="",
    double_wage_amount="",
    has_unpaid_annual_leave=None,
    annual_leave_days="",
    annual_leave_amount="",
    unpaid_months="",
    overtime_pay="",
    require_substantive_claim=False,
):
    """Classify *procedure* and return the fail-closed :class:`LaborEligibility`.

    Every required fact must come from user input; nothing is inferred. The
    evaluation is pure (``today`` injectable) so the wizard page, the export
    gate and tests share one implementation. ``plaintiff_is_company`` reports
    whether any plaintiff card is marked as a company, so the employee-only
    wage template cannot be produced for a company-form plaintiff.
    """
    if today is None:
        today = datetime.date.today()

    if procedure not in LABOR_PROCEDURES:
        return LaborEligibility(
            False,
            "请先选择当前的劳动仲裁程序状态，再继续填写。",
        )

    base = _evaluate_procedure_stage(
        procedure,
        refusal_ground=refusal_ground,
        role=role,
        delay_exception=delay_exception,
        plaintiff_is_company=plaintiff_is_company,
        commission=commission,
        application_date=application_date,
        acceptance_date=acceptance_date,
        receipt_date=receipt_date,
        today=today,
    )
    if not base.eligible:
        return base

    result = _evaluate_substantive_extensions(
        base,
        today=today,
        termination_claim=termination_claim,
        termination_basis=termination_basis,
        termination_reason=termination_reason,
        emp_join_date=emp_join_date,
        emp_term_date=emp_term_date,
        avg_monthly_salary=avg_monthly_salary,
        service_years=service_years,
        severance_amount=severance_amount,
        is_no_contract=is_no_contract,
        double_wage_period=double_wage_period,
        double_wage_amount=double_wage_amount,
        has_unpaid_annual_leave=has_unpaid_annual_leave,
        annual_leave_days=annual_leave_days,
        annual_leave_amount=annual_leave_amount,
        unpaid_months=unpaid_months,
        overtime_pay=overtime_pay,
        require_substantive_claim=require_substantive_claim,
    )
    if result.eligible and require_substantive_claim:
        issue = _employment_issue(
            emp_join_date, emp_term_date, job_title, monthly_salary, overtime_pay, today
        )
        if issue is not None:
            return issue
    return result


def _evaluate_procedure_stage(
    procedure,
    *,
    refusal_ground,
    role,
    delay_exception,
    plaintiff_is_company,
    commission,
    application_date,
    acceptance_date,
    receipt_date,
    today,
):
    if procedure == PROCEDURE_NOT_APPLIED:
        return _evaluate_arbitration_application(role, plaintiff_is_company, commission)

    if procedure == PROCEDURE_APPLICATION_PENDING:
        return LaborEligibility(
            False,
            "您选择了“已申请仲裁，程序进行中”。仲裁程序尚未结束前，一般不能就同一争议向法院起诉"
            "（《劳动争议调解仲裁法》第五条）。如仲裁机构已超过法定期限仍未作出是否受理的决定"
            "或仍未作出裁决，请改选对应的逾期状态。",
        )

    if procedure == PROCEDURE_MEDIATION_EFFECTIVE:
        return LaborEligibility(
            False,
            "已生效的仲裁调解书对双方具有约束力，不能再就同一争议向法院起诉"
            "（《劳动争议调解仲裁法》第四十二条）；一方不履行的，另一方可以依法向人民法院申请执行"
            "（第五十一条）。如对调解书确有异议，建议咨询法律专业人士。"
            "本工具不能为此情形生成起诉状。",
        )

    if procedure == PROCEDURE_OTHER_OR_UNCERTAIN:
        return LaborEligibility(
            False,
            "所选情形无法确认具体的仲裁程序结果，本工具不能据此生成起诉状。"
            "建议携带仲裁文书等材料咨询法律专业人士，或改选最符合实际情况的程序状态。",
        )

    # Employee-plaintiff contract: every state that can otherwise reach the
    # labour complaint must first establish who is suing. The current document
    # model is an employee wage-recovery template; a legal right to sue does
    # not imply this template fits the plaintiff's side.
    if procedure in _ROLE_REQUIRED_STATES:
        role_block = _require_employee_role(role, procedure)
        if role_block is not None:
            return role_block
        company_block = _require_employee_plaintiff_form(plaintiff_is_company)
        if company_block is not None:
            return company_block

    if procedure == PROCEDURE_NOT_ACCEPTED:
        return _evaluate_not_accepted(
            refusal_ground, commission, receipt_date, today
        )

    if procedure == PROCEDURE_ACCEPTANCE_OVERDUE:
        return _evaluate_acceptance_overdue(
            delay_exception, commission, application_date, today
        )

    if procedure == PROCEDURE_AWARD_OVERDUE:
        return _evaluate_award_overdue(
            delay_exception, commission, acceptance_date, today
        )

    if procedure == PROCEDURE_NON_FINAL_AWARD:
        return _evaluate_award_received(commission, receipt_date, today)

    if procedure == PROCEDURE_FINAL_AWARD:
        return _evaluate_final_award(commission, receipt_date, today)

    # Unreachable while LABOR_PROCEDURES is exhaustive; kept fail-closed.
    return LaborEligibility(False, "程序状态无法识别，请重新选择。")


def _evaluate_substantive_extensions(
    base,
    *,
    today,
    termination_claim,
    termination_basis,
    termination_reason,
    emp_join_date,
    emp_term_date,
    avg_monthly_salary,
    service_years,
    severance_amount,
    is_no_contract,
    double_wage_period,
    double_wage_amount,
    has_unpaid_annual_leave,
    annual_leave_days,
    annual_leave_amount,
    unpaid_months,
    overtime_pay,
    require_substantive_claim,
):
    if termination_claim is not None and termination_claim not in LABOR_TERMINATION_CLAIMS:
        return LaborEligibility(False, "经济补偿／赔偿金主张选项无法识别，请重新选择。")

    claims_termination = termination_claim in (LABOR_TERM_SEVERANCE_N, LABOR_TERM_ILLEGAL_2N)
    if claims_termination:
        term_parsed = parse_date_text(emp_term_date)
        if term_parsed is None:
            return LaborEligibility(
                False,
                "主张经济补偿金（N）或违法解除赔偿金（2N）时，请先填写有效的“离职/截止日期”（格式 YYYY-MM-DD）。",
            )
        if term_parsed > today:
            return LaborEligibility(
                False,
                "离职/截止日期晚于今天，尚未解除或终止的劳动关系不能主张经济补偿或违法解除赔偿金。",
            )
        join_parsed = parse_date_text(emp_join_date)
        if join_parsed is not None and term_parsed < join_parsed:
            return LaborEligibility(False, "离职/截止日期早于入职日期，请核对后修正。")
        if termination_claim == LABOR_TERM_SEVERANCE_N and termination_basis not in LABOR_SEVERANCE_BASES:
            return LaborEligibility(
                False,
                "主张经济补偿金（N）时，请选择《劳动合同法》第四十六条对应的法定解除／终止情形。",
            )
        if not (termination_reason or "").strip():
            return LaborEligibility(
                False,
                "请简要说明解除／终止劳动合同的具体经过与依据事实。",
            )
        _, err = _validate_positive_money(avg_monthly_salary, "离职前12个月平均工资(元)")
        if err:
            return LaborEligibility(False, err)
        _, err = _validate_positive_bounded(service_years, "工作折算年限(N值)", Decimal("100"))
        if err:
            return LaborEligibility(False, err)
        _, err = _validate_positive_money(severance_amount, "人工确认主张补偿／赔偿总额(元)")
        if err:
            return LaborEligibility(False, err)

    has_double_wage_amount = bool((double_wage_amount or "").strip())
    if is_no_contract is True and has_double_wage_amount:
        _, err = _validate_positive_money(double_wage_amount, "二倍工资差额主张金额(元)")
        if err:
            return LaborEligibility(False, err)

    if has_unpaid_annual_leave is True:
        _, err = _validate_positive_bounded(annual_leave_days, "未休年休假天数", Decimal("365"))
        if err:
            return LaborEligibility(False, err)
        _, err = _validate_positive_money(annual_leave_amount, "人工确认主张未休年休假工资(元)")
        if err:
            return LaborEligibility(False, err)

    if require_substantive_claim:
        has_any_claim = (
            bool((unpaid_months or "").strip())
            or bool((overtime_pay or "").strip())
            or is_no_contract is True
            or claims_termination
            or has_unpaid_annual_leave is True
        )
        if not has_any_claim:
            return LaborEligibility(
                False,
                "请至少填写或勾选一项实质劳动争议请求（欠薪月份/区间、加班费、未签书面劳动合同二倍工资差额、经济补偿金／违法解除赔偿金或未休年休假工资）。",
            )

    has_a3_extension = (
        claims_termination
        or has_unpaid_annual_leave is True
        or (is_no_contract is True and has_double_wage_amount)
    )
    if not has_a3_extension:
        return base

    extra_warning = (
        "关于经济补偿（N）／违法解除赔偿金（2N）基数、当地社平工资三倍封顶线、二倍工资差额及未休年休假工资的"
        "一年普通仲裁时效与认定结果，均以仲裁机构或人民法院核定为准。"
    )
    merged_warning = f"{base.warning}\n{extra_warning}" if base.warning else extra_warning
    return LaborEligibility(True, warning=merged_warning)


#: States that can otherwise reach the employee wage-recovery complaint and
#: therefore require the plaintiff role (and the plaintiff's natural-person
#: form) to be confirmed before anything else is evaluated.
_ROLE_REQUIRED_STATES = frozenset({
    PROCEDURE_ACCEPTANCE_OVERDUE,
    PROCEDURE_NOT_ACCEPTED,
    PROCEDURE_AWARD_OVERDUE,
    PROCEDURE_NON_FINAL_AWARD,
    PROCEDURE_FINAL_AWARD,
})


def _evaluate_arbitration_application(role, plaintiff_is_company, commission):
    """Gate the employee-side arbitration application template.

    The template is a worker-side wage-recovery application (Article 2 scope);
    the applicant's role is never inferred, and an employer applicant or a
    company-form applicant must not receive this template.
    """
    if role not in LABOR_ROLES:
        return LaborEligibility(
            False,
            "请先确认您在本案中的身份（劳动者／员工一方，或用人单位／雇主一方）："
            "本工具当前只生成劳动者一方的劳动仲裁申请书初稿，不会根据当事人卡片推断身份。",
        )
    if role == ROLE_EMPLOYER:
        return LaborEligibility(
            False,
            "您确认申请人一方为用人单位（雇主）。本工具只生成劳动者（员工一方）追索工资等"
            "请求的劳动仲裁申请书；用人单位作为申请人的情形，请另行准备文书或咨询法律专业人士。"
            "本阶段不生成仲裁申请书。",
        )
    if plaintiff_is_company:
        return LaborEligibility(
            False,
            "申请人一方被标记为单位／公司，而本工具的仲裁申请书模板面向劳动者（员工一方）。"
            "请核对申请人身份后修改，或就单位一方的主张咨询法律专业人士并另行准备文书。"
            "本阶段不生成仲裁申请书。",
        )
    blocker = _require_commission(commission)
    if blocker is not None:
        return blocker
    return LaborEligibility(
        True,
        warning=(
            "提醒：本工具生成的是劳动者一方的劳动仲裁申请书初稿，仲裁请求、事实与证据"
            "需人工核对后提交；劳动争议仲裁不收费（《劳动争议调解仲裁法》第五十三条）。"
        ),
    )


def _require_employee_role(role, procedure):
    """Gate the employee-only wage template on the confirmed plaintiff role.

    ``None`` blocks (never defaults to employee). An employer plaintiff is
    blocked as unsupported by the current template — phrased as a product
    boundary, not as a legal prohibition, except for final awards where
    Article 49 makes the cancellation application the employer's actual route.
    """
    if role not in LABOR_ROLES:
        return LaborEligibility(
            False,
            "请先确认您在本案中的身份（劳动者／员工一方，或用人单位／雇主一方）："
            "两者的程序后果不同，且本工具的劳动争议起诉状模板面向劳动者编写。",
        )
    if role == ROLE_EMPLOYER:
        if procedure == PROCEDURE_FINAL_AWARD:
            return LaborEligibility(
                False,
                "终局裁决对用人单位实行一裁终局：用人单位不得就同一争议向人民法院起诉，"
                "只能自收到裁决书之日起三十日内向劳动争议仲裁委员会所在地的中级人民法院"
                "申请撤销裁决（《劳动争议调解仲裁法》第四十七条、第四十九条）。"
                "本工具不生成撤销裁决申请书，建议咨询法律专业人士。本次不生成起诉状。",
            )
        return LaborEligibility(
            False,
            "您确认原告一方为用人单位（雇主）。本工具当前的劳动争议起诉状模板面向劳动者"
            "（员工一方）追索工资等请求编写；用人单位作为原告的情形，当前版本不支持生成起诉状。"
            "这并不否定用人单位依法可享有的起诉权利（例如对非终局裁决不服，用人单位同样可以"
            "自收到裁决书之日起十五日内向人民法院提起诉讼，《劳动争议调解仲裁法》第五十条）；"
            "建议另行准备相应法律文书或咨询法律专业人士。本次不生成起诉状。",
        )
    return None


def _require_employee_plaintiff_form(plaintiff_is_company):
    """Block the contradiction of a company-form plaintiff in the wage template."""
    if plaintiff_is_company:
        return LaborEligibility(
            False,
            "原告一方被标记为单位／公司，而当前劳动争议起诉状模板面向劳动者（员工一方）"
            "追索工资等请求，两者不一致。请核对原告身份后修改，或就单位一方的主张"
            "咨询法律专业人士并另行准备相应文书。本次不生成起诉状。",
        )
    return None


def _require_commission(commission):
    if not (commission or "").strip():
        return LaborEligibility(False, "请填写仲裁机构名称（见仲裁文书或受理通知）。")
    return None


def _require_date(value, label):
    parsed = parse_date_text(value)
    if parsed is None:
        return LaborEligibility(False, f"请填写有效的{label}（格式 YYYY-MM-DD）。")
    return None


def _require_past_date(value, label, today):
    """Validate a *received*-document date: well-formed and not in the future.

    A future date contradicts the selected state itself (the document cannot
    already have been received), so it must never become an asserted fact in a
    generated document. ``value == today`` is accepted; strictly-later dates
    are blocked.
    """
    blocker = _require_date(value, label)
    if blocker is not None:
        return blocker
    parsed = parse_date_text(value)
    if parsed > today:
        return LaborEligibility(
            False,
            f"{label}（{value.strip()}）晚于今天：尚未收到的文书不能作为已收到的"
            "既成事实填写，请核对日期，或改选正确的程序状态。",
        )
    return None


def _non_final_award_warning(receipt_date, today):
    """Non-authoritative reminder for the Article 50 non-final filing window."""
    elapsed = _elapsed_days(receipt_date, today)
    if elapsed is not None and elapsed > AWARD_FILING_WINDOW_DAYS:
        return (
            "提醒：按您填写的日期计算，距收到裁决书已超过十五日（节假日可能依法顺延）。"
            "期满不起诉的，裁决书发生法律效力（《劳动争议调解仲裁法》第五十条）；"
            "是否仍在期限内以法院认定为准，建议先向法院或法律专业人士确认后尽快办理。"
        )
    return (
        "提醒：对裁决不服的，可自收到裁决书之日起十五日内向人民法院提起诉讼；"
        "期满不起诉的，裁决书发生法律效力（《劳动争议调解仲裁法》第五十条）。"
        "期限计算以法院认定为准，建议尽快办理。"
    )


def _final_award_employee_warning(receipt_date, today):
    """Non-authoritative reminder for the Article 47/48 final-award window.

    Deliberately separate from the non-final warning: a final award becomes
    effective under its own statutory rule (Article 47: 裁决书自作出之日起发生
    法律效力), not upon expiry of the filing period, so Article 50 language
    must never appear here.
    """
    elapsed = _elapsed_days(receipt_date, today)
    if elapsed is not None and elapsed > AWARD_FILING_WINDOW_DAYS:
        return (
            "提醒：按您填写的日期计算，距收到裁决书已超过十五日（节假日可能依法顺延）。"
            "终局裁决自作出之日起发生法律效力（《劳动争议调解仲裁法》第四十七条）；"
            "劳动者不服的，可以自收到裁决书之日起十五日内向人民法院提起诉讼（第四十八条）。"
            "是否仍在期限内以法院认定为准，建议先向法院或法律专业人士确认后尽快办理。"
        )
    return (
        "提醒：该裁决为终局裁决，自作出之日起发生法律效力（《劳动争议调解仲裁法》第四十七条）；"
        "劳动者不服的，可以自收到裁决书之日起十五日内向人民法院提起诉讼（第四十八条）。"
        "期限计算以法院认定为准，建议尽快办理。"
    )


def _evaluate_not_accepted(refusal_ground, commission, receipt_date, today):
    if refusal_ground not in LABOR_REFUSAL_GROUNDS:
        return LaborEligibility(
            False,
            "请选择不予受理决定载明的理由；不同理由对应的法院处理方式不同。"
            "如决定未载明理由，请选择“其他理由／决定未载明理由”。",
        )
    if refusal_ground == GROUND_NO_JURISDICTION:
        return LaborEligibility(
            False,
            "仲裁机构以无管辖权为由不予受理的，人民法院一般会告知您向有管辖权的劳动争议仲裁机构"
            "申请仲裁；经审查该机构确有管辖权而其仍不受理的，才可就该事项起诉"
            "（劳动争议司法解释（一）第5条）。请先向有管辖权的仲裁机构重新申请仲裁；"
            "如该机构仍出具不予受理决定，再改选本状态并填写其理由。本次不生成起诉状。",
        )
    blocker = _require_commission(commission)
    if blocker is not None:
        return blocker
    blocker = _require_past_date(receipt_date, "收到不予受理通知书的日期", today)
    if blocker is not None:
        return blocker

    if refusal_ground == GROUND_NOT_LABOR_DISPUTE:
        warning = (
            "提醒：以事项不属于劳动争议为由不予受理的，法院认为属于劳动争议案件的应予受理；"
            "认为不属于劳动争议但属于人民法院主管的其他案件的，亦应依法受理"
            "（劳动争议司法解释（一）第6条）。是否受理由法院审查决定。"
        )
    elif refusal_ground == GROUND_PARTY_UNQUALIFIED:
        warning = (
            "提醒：法院将审查是否确属主体不适格；如确属，起诉可能不予受理或被驳回起诉"
            "（劳动争议司法解释（一）第7条），建议先咨询法律专业人士。"
        )
    else:
        warning = (
            "提醒：不予受理理由未载明或属于其他情形的，就该事项向法院起诉的权利来自"
            "《劳动争议调解仲裁法》第二十九条；是否受理由法院审查决定。"
        )
    return LaborEligibility(True, warning=warning)


def _evaluate_acceptance_overdue(delay_exception, commission, application_date, today):
    if delay_exception is None:
        return LaborEligibility(
            False,
            "请确认仲裁机构的迟延是否因"
            f"{_DELAY_EXCEPTION_TEXT}等情形造成（《劳动争议调解仲裁法》第二十九条、"
            "劳动争议司法解释（一）第12条）。",
        )
    if delay_exception is True:
        return LaborEligibility(False, _delay_exception_reason())
    blocker = _require_commission(commission)
    if blocker is not None:
        return blocker
    blocker = _require_date(application_date, "申请仲裁的日期")
    if blocker is not None:
        return blocker
    elapsed = _elapsed_days(application_date, today)
    if elapsed is not None and elapsed < 0:
        return LaborEligibility(
            False, "申请仲裁的日期晚于今天，请核对后重新填写。"
        )
    if elapsed is not None and elapsed <= ACCEPTANCE_DECISION_DAYS:
        return LaborEligibility(
            False,
            f"按您填写的申请日期（{application_date.strip()}）计算，仲裁机构作出是否受理决定的"
            "五日法定期限（《劳动争议调解仲裁法》第二十九条）尚未届满，一般应继续等待仲裁机构的通知。",
        )
    return LaborEligibility(
        True,
        warning=(
            "提醒：起诉时建议向法院提交仲裁申请回执或其他已提交申请的凭证；"
            "是否受理由法院审查决定（劳动争议司法解释（一）第12条）。"
        ),
    )


def _evaluate_award_overdue(delay_exception, commission, acceptance_date, today):
    if delay_exception is None:
        return LaborEligibility(
            False,
            "请确认仲裁机构的迟延是否因"
            f"{_DELAY_EXCEPTION_TEXT}等情形造成（《劳动争议调解仲裁法》第四十三条、"
            "劳动争议司法解释（一）第12条）。",
        )
    if delay_exception is True:
        return LaborEligibility(False, _delay_exception_reason())
    blocker = _require_commission(commission)
    if blocker is not None:
        return blocker
    blocker = _require_date(acceptance_date, "仲裁受理日期（见受理通知书）")
    if blocker is not None:
        return blocker
    elapsed = _elapsed_days(acceptance_date, today)
    if elapsed is not None and elapsed < 0:
        return LaborEligibility(
            False, "仲裁受理日期晚于今天，请核对后重新填写。"
        )
    if elapsed is not None and elapsed <= AWARD_DECISION_DAYS:
        return LaborEligibility(
            False,
            f"按您填写的受理日期（{acceptance_date.strip()}）计算，法定裁决期限"
            "（受理之日起四十五日，案情复杂经批准可延长十五日，"
            "《劳动争议调解仲裁法》第四十三条）尚未届满，一般应继续等待仲裁裁决。",
        )
    return LaborEligibility(
        True,
        warning=(
            "提醒：以逾期未作出仲裁裁决为由起诉的，应当向法院提交受理通知书或其他"
            "已接受仲裁申请的凭证（劳动争议司法解释（一）第12条）。"
        ),
    )


def _evaluate_award_received(commission, receipt_date, today):
    blocker = _require_commission(commission)
    if blocker is not None:
        return blocker
    blocker = _require_past_date(receipt_date, "收到裁决书的日期", today)
    if blocker is not None:
        return blocker
    return LaborEligibility(True, warning=_non_final_award_warning(receipt_date, today))


def _evaluate_final_award(commission, receipt_date, today):
    blocker = _require_commission(commission)
    if blocker is not None:
        return blocker
    blocker = _require_past_date(receipt_date, "收到裁决书的日期", today)
    if blocker is not None:
        return blocker
    return LaborEligibility(True, warning=_final_award_employee_warning(receipt_date, today))
