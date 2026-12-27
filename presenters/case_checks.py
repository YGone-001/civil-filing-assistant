"""Map a single, non-Qt case snapshot to the existing eligibility evaluators."""

from dataclasses import dataclass

from models.input_contract import first_case_input_issue, first_document_text_issue

from utils.child_support_security import CAPACITY_MINOR, evaluate_child_support_eligibility
from utils.contract_security import evaluate_contract_eligibility
from utils.labor_security import PROCEDURE_NOT_APPLIED, evaluate_labor_eligibility
from utils.labor_service_security import evaluate_labor_service_eligibility
from utils.loan_security import evaluate_loan_eligibility
from utils.preservation_security import evaluate_preservation_eligibility
from utils.rental_security import evaluate_rental_eligibility


@dataclass(frozen=True)
class ExportNotice:
    title: str
    message: str
    blocking: bool = True
    target: str = "claim"
    focus_key: str = ""


def unsupported_case_notice():
    return ExportNotice('案由无效', '当前案由选择无效，无法生成文书。\n请返回“选择案件类型”页面重新选择后再试；本次未导出任何文件。', target="case")


def incomplete_parties_notice():
    return ExportNotice('当事人信息不完整', '请至少添加一名原告和一名被告，并填写每张当事人卡片的姓名/名称。\n为避免生成与案情不符的文书，本次未导出任何文件。', target="party")


def unavailable_case_notice():
    return ExportNotice("暂无法核对", "暂无法核对当前案情，请返回核对后再试。")

def _company_plaintiff(model):
    return any(p.is_company for p in model.party_manager.plaintiffs)


def _check_contract(model, choices):
    return evaluate_contract_eligibility(
        contract_role=choices["contract_role"],
        contract_date=model.contract_date,
        contract_name=model.contract_name,
        product_name=model.product_name,
        total_amount=model.total_amount,
        delivery_date=model.delivery_date,
        is_delivered=model.is_delivered,
        is_signed=model.is_signed,
        unpaid_amount=model.unpaid_amount,
        buyer_subject_type=model.buyer_subject_type,
        buyer_delivery_status=model.buyer_delivery_status,
        buyer_breach_type=model.buyer_breach_type,
        buyer_quality_notified=model.buyer_quality_notified,
        buyer_termination_basis=model.buyer_termination_basis,
        buyer_claims=model.buyer_claims,
        buyer_paid_amount=model.buyer_paid_amount,
        buyer_pay_date=model.buyer_pay_date,
        buyer_breach_detail=model.buyer_breach_detail,
        buyer_objection_date=model.buyer_objection_date,
        buyer_termination_date=model.buyer_termination_date,
        buyer_refund_amount=model.buyer_refund_amount,
        buyer_price_reduction_amount=model.buyer_price_reduction_amount,
        buyer_penalty_amount=model.buyer_penalty_amount,
        court_name=model.court_name,
        require_required_fields=True,
        require_court=True,
    )


def _check_loan(model, choices):
    return evaluate_loan_eligibility(
        disbursement_mode=choices["loan_disbursement_mode"],
        loan_date=model.loan_date,
        loan_reason=model.loan_reason,
        principal_amount=model.principal_amount,
        payment_method=model.payment_method,
        disbursement_records=model.disbursement_records,
        guarantor_mode=choices["loan_guarantor_mode"],
        guarantor_rows=model.guarantor_rows,
        defendant_names=[p.name for p in model.party_manager.defendants],
        interest_rate=model.interest_rate,
        interest_start_date=model.interest_start_date,
        has_repayment=model.has_repayment,
        repayment_records=model.repayment_records,
        remaining_principal=model.remaining_principal,
        demand_date=model.demand_date,
        demand_method=model.demand_method,
        court_name=model.court_name,
        require_required_fields=True,
        require_court=True,
    )


def _check_rental(model, choices):
    return evaluate_rental_eligibility(
        rental_role=choices["rental_role"],
        property_address=model.property_address,
        contract_date=model.contract_date,
        lease_start=model.lease_start,
        lease_end=model.lease_end,
        monthly_rent=model.monthly_rent,
        payment_cycle=model.payment_cycle,
        arrears_start=model.arrears_start,
        arrears_end=model.arrears_end,
        arrears_amount=model.arrears_amount,
        payment_status=model.payment_status,
        lease_status=model.lease_status,
        termination_date=model.termination_date,
        property_returned=model.property_returned,
        lessee_claims=model.lessee_claims,
        deposit_paid=model.deposit_paid,
        deposit_amount=model.deposit_amount,
        deposit_pay_date=model.deposit_pay_date,
        deposit_refund_status=model.deposit_refund_status,
        deposit_deduction_note=model.deposit_deduction_note,
        deposit_refund_amount=model.deposit_refund_amount,
        prepaid_period=model.prepaid_period,
        prepaid_refund_amount=model.prepaid_refund_amount,
        premises_delivered=model.premises_delivered,
        delivery_date=model.delivery_date,
        undelivered_reason=model.undelivered_reason,
        premises_returned=model.property_returned,
        lessee_termination_basis=model.lessee_termination_basis,
        lessee_termination_reason=model.lessee_termination_reason,
        defendant_obligation_rows=model.defendant_obligation_rows,
        defendant_obligations=model.defendant_obligations,
        court_name=model.court_name,
        require_required_fields=True,
        require_court=True,
    )


def _check_labor_service(model, _choices):
    return evaluate_labor_service_eligibility(
        plaintiff_is_company=_company_plaintiff(model),
        is_not_labor_relation=model.is_not_labor_relation,
        no_personal_injury=model.no_personal_injury,
        no_construction_project=model.no_construction_project,
        has_settlement_doc=model.has_settlement_doc,
        has_partial_payment=model.has_partial_payment,
        ls_interest_mode=model.ls_interest_mode,
        work_content=model.work_content,
        work_period=model.work_period,
        pay_standard=model.pay_standard,
        agreed_total=model.agreed_total,
        unpaid_amount=model.unpaid_amount,
        payment_records=model.payment_records,
        interest_start_date=model.interest_start_date,
        interest_rate=model.interest_rate,
        court_name=model.court_name,
        require_required_fields=True,
        require_court=True,
    )


def _check_labor(model, _choices):
    return evaluate_labor_eligibility(
        model.labor_procedure,
        refusal_ground=model.labor_refusal_ground,
        role=model.labor_role,
        delay_exception=model.labor_delay_exception,
        plaintiff_is_company=_company_plaintiff(model),
        commission=model.arb_commission,
        application_date=model.arb_application_date,
        acceptance_date=model.arb_acceptance_date,
        receipt_date=model.arb_receipt_date,
        termination_claim=model.labor_termination_claim,
        termination_basis=model.labor_termination_basis,
        termination_reason=model.termination_reason,
        emp_join_date=model.emp_join_date,
        emp_term_date=model.emp_term_date,
        job_title=model.job_title,
        monthly_salary=model.monthly_salary,
        avg_monthly_salary=model.avg_monthly_salary,
        service_years=model.service_years,
        severance_amount=model.severance_amount,
        is_no_contract=model.is_no_contract,
        double_wage_period=model.double_wage_period,
        double_wage_amount=model.double_wage_amount,
        has_unpaid_annual_leave=model.has_unpaid_annual_leave,
        annual_leave_days=model.annual_leave_days,
        annual_leave_amount=model.annual_leave_amount,
        unpaid_months=model.unpaid_months,
        overtime_pay=model.overtime_pay,
        require_substantive_claim=True,
    )


def _check_child_support(model, choices):
    capacity = choices["cs_plaintiff_capacity"]
    births = [(p.birth_date or "").strip() for p in model.party_manager.plaintiffs]
    reps = model.statutory_representatives if capacity == CAPACITY_MINOR else ()
    rep = reps[0] if reps else None
    return evaluate_child_support_eligibility(
        claim_mode=choices["cs_claim_mode"],
        plaintiff_capacity=capacity,
        divorce_registered=model.divorce_registered,
        divorce_reg_date=model.divorce_reg_date,
        enforcement_basis=model.enforcement_basis,
        prior_instrument=model.prior_instrument,
        plaintiff_count=len(births),
        plaintiff_is_company=_company_plaintiff(model),
        plaintiff_birth_date=births[0] if births else "",
        plaintiff_birth_dates=births,
        adult_hs_enrolled=model.adult_hs_enrolled,
        adult_independent=model.adult_independent,
        rep_name=rep.name if rep else "",
        rep_relation=rep.relation if rep else "",
        rep_qualification=rep.qualification_basis if rep else "",
        rep_confirmed=bool(rep and rep.confirmed),
        agreed_payment_rule=model.agreed_payment_rule,
        arrears_period=model.arrears_period,
        payment_rows=model.support_payments,
        confirmed_balance=model.confirmed_balance,
        prior_monthly_amount=model.prior_monthly_amount,
        proposed_monthly_amount=model.proposed_monthly_amount,
        increase_grounds=model.increase_grounds,
        increase_reason_detail=model.increase_reason_detail,
        court_name=model.court_name,
        require_court=True,
    )


_CHECKS = {
    "contract": _check_contract,
    "loan": _check_loan,
    "rental": _check_rental,
    "labor_service": _check_labor_service,
    "labor": _check_labor,
    "child_support": _check_child_support,
}


def _semantic_case_notice(case_type, model, choices):
    """Return the first existing case issue, preserving raw choices before model defaults."""
    conflict = getattr(model, "delivery_receipt_conflict", None)
    if callable(conflict) and conflict():
        return ExportNotice(
            "信息相互矛盾", "“未交货”与“已签收”不能同时成立。\n请返回修改交货状态或签收状态后再生成文书；",
            focus_key="is_delivered",
        )
    if case_type == "property":
        review = model.review_claim()
        if review.issue:
            return ExportNotice("尚不能生成起诉状", review.issue, target="property")
        if review.mismatch:
            return ExportNotice(
                "提示",
                "物业费自填总金额与系统按整月计算的结果差异超过 1%，"
                "系统未覆盖您填写的金额，请人工核对（仍将继续生成文书）。",
                blocking=False, target="property",
            )
        return None
    if case_type == "divorce":
        return None
    check = _CHECKS.get(case_type)
    if check is None:
        return ExportNotice("案由无效", "请重新选择受支持的案由。")
    eligibility = check(model, choices)
    if not eligibility.eligible:
        title = "尚不能生成文书" if case_type == "labor" else "尚不能生成起诉状"
        focus_key = getattr(eligibility, "focus_key", "") or getattr(eligibility, "field", "")
        target = "party_plaintiff" if focus_key == "party_plaintiff" else "claim"
        return ExportNotice(title, eligibility.reason, target=target, focus_key=focus_key)
    if (case_type == "labor" and model.labor_procedure != PROCEDURE_NOT_APPLIED
            and not (model.court_name or "").strip()):
        return ExportNotice("尚不能生成起诉状", "请填写建议管辖法院（民事起诉状需要载明受诉法院）。", focus_key="court_name")
    return None



def _technical_notice(issue):
    return ExportNotice("输入内容需核对", issue.message, target=issue.target, focus_key=issue.focus_key)


def case_notice(case_type, model, choices):
    """Keep existing blocking precedence; prevent unsafe technical inputs from export."""
    try:
        notice = _semantic_case_notice(case_type, model, choices)
    except (ArithmeticError, ValueError, TypeError, AttributeError):
        # Some malformed numeric values fail arithmetic before a semantic result
        # exists. Prefer the exact technical field without exposing raw input.
        issue = first_case_input_issue(case_type, model, choices)
        return _technical_notice(issue) if issue else unavailable_case_notice()
    if notice is not None and notice.blocking:
        return notice
    issue = first_case_input_issue(case_type, model, choices)
    if issue is None:
        issue = first_document_text_issue(case_type, model, choices)
    return _technical_notice(issue) if issue else notice

def preservation_notice(model, *, eligibility=None):
    preservation = getattr(model, "preservation", None)
    if not preservation or not preservation.enabled:
        return None
    result = eligibility if eligibility is not None else evaluate_preservation_eligibility(model, preservation)
    if not result.eligible:
        focus_key = getattr(result, "focus_key", "")
        target = "claim" if focus_key == "court_name" else (
            "disable" if getattr(model, "labor_procedure", None) == PROCEDURE_NOT_APPLIED else
            "targets" if result.needs_target_selection else "configure"
        )
        return ExportNotice("尚不能生成财产保全申请书", result.reason, target=target, focus_key=focus_key)
    issue = first_document_text_issue(None, model, {}, preservation=True)
    if issue is not None:
        return _technical_notice(issue)
    if result.warnings:
        return ExportNotice(
            "财产保全风险提示",
            "\n".join(result.warnings) + "\n请人工核对后再行提交（仍将继续生成文书）。",
            blocking=False, target="configure",
        )
    return None
