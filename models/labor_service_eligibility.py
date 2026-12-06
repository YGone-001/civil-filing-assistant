# File: models/labor_service_eligibility.py
# Purpose: Fail-closed eligibility evaluator for personal labor-service disputes.
# Encoding: UTF-8
"""Fail-closed eligibility and guidance evaluator for ``labor_service`` (劳务合同纠纷).

Zero Qt imports. One evaluator drives UI warnings, ``validatePage()``, and
``MainPresenter`` export gating so UI and export never diverge.
"""

from dataclasses import dataclass

from models.calculations import CalculationError, MAX_MONETARY_OPERAND, parse_decimal, quantize_money
from models.constants import (
    LABOR_SERVICE_INTEREST_AGREED,
    LABOR_SERVICE_INTEREST_MODES,
)
from models.labor_service import labor_service_payment_issue, summarize_labor_service_payments


@dataclass(frozen=True)
class LaborServiceEligibility:
    """Outcome of the fail-closed personal labor-service eligibility check."""

    eligible: bool
    reason: str = ""
    warnings: tuple = ()
    focus_key: str = ""

    def __bool__(self):
        return self.eligible


def _validate_positive_amount(raw_text, label, focus_key):
    text = str(raw_text or "").strip()
    if not text:
        return None
    try:
        val = parse_decimal(text, label)
    except CalculationError as exc:
        return LaborServiceEligibility(False, str(exc), focus_key=focus_key)
    if (
        val is None
        or val <= 0
        or val > MAX_MONETARY_OPERAND
        or val != quantize_money(val)
    ):
        return LaborServiceEligibility(
            False,
            f"{label}须为大于 0 的有效金额（最多 12 位整数和两位小数）。",
            focus_key=focus_key,
        )
    return None


def evaluate_labor_service_eligibility(
    *,
    plaintiff_is_company=False,
    is_not_labor_relation=None,
    no_personal_injury=None,
    no_construction_project=None,
    has_settlement_doc=None,
    has_partial_payment=None,
    ls_interest_mode="none",
    work_content="",
    work_period="",
    pay_standard="",
    agreed_total="",
    unpaid_amount="",
    payment_records=None,
    interest_start_date="",
    interest_rate="",
    court_name="",
    require_required_fields=True,
    require_court=True,
) -> LaborServiceEligibility:
    """Evaluate LS0–LS6 fail-closed gates for ``labor_service``."""
    warnings = []

    # LS0: plaintiff must be a natural-person worker
    if plaintiff_is_company:
        return LaborServiceEligibility(
            False,
            "当前“劳务合同纠纷”模板严格面向自然人（个人）提供劳务者追索劳务报酬；"
            "企业之间的外包、技术服务或承揽结算不在本模板支持范围内。",
        )

    # LS1: explicit exclusion of standard labor-employment relationship
    if is_not_labor_relation is False:
        return LaborServiceEligibility(
            False,
            "您确认双方属于受用人单位管理／建立劳动关系的用工情形（《劳动争议调解仲裁法》一般须先经劳动仲裁前置）。"
            "请返回第一步改选“劳动报酬/工资追索”，以免直接向法院起诉被裁定不予受理。",
            focus_key="not_labor",
        )
    if is_not_labor_relation is None:
        return LaborServiceEligibility(
            False,
            "请先确认本案是否属于“个人之间或个人提供劳务（非用人单位劳动关系）”。",
            focus_key="not_labor",
        )

    # LS2: explicit exclusion of personal injury compensation
    if no_personal_injury is False:
        return LaborServiceEligibility(
            False,
            "涉及提供劳务者受害人身损害赔偿（医疗费、误工费、伤残赔偿金等）的情形不在本模板支持范围内，"
            "建议另行起草文书或咨询专业律师。",
            focus_key="no_injury",
        )
    if no_personal_injury is None:
        return LaborServiceEligibility(
            False,
            "请先确认本案是否“不含提供劳务期间人身损害赔偿诉求”。",
            focus_key="no_injury",
        )

    # LS3: explicit exclusion of construction / renovation project cost disputes
    if no_construction_project is False:
        return LaborServiceEligibility(
            False,
            "涉及建设工程施工、装饰装修包工包料造价审计或工程质量反诉的争议不在本模板支持范围内，"
            "建议咨询专业律师另行起草。",
            focus_key="no_construction",
        )
    if no_construction_project is None:
        return LaborServiceEligibility(
            False,
            "请先确认本案是否“不涉及建设工程／包工包料施工造价与质量鉴定争议”。",
            focus_key="no_construction",
        )

    # LS4: core required inputs & positive unpaid amount
    if require_required_fields:
        for text_val, label, key in (
            (work_content, "提供劳务内容", "work_content"),
            (work_period, "提供劳务期间", "work_period"),
            (pay_standard, "计酬方式与约定标准", "pay_standard"),
        ):
            if not str(text_val or "").strip():
                return LaborServiceEligibility(False, f"请填写{label}。", focus_key=key)

        if not str(unpaid_amount or "").strip():
            return LaborServiceEligibility(
                False, "请填写人工确认后的尚欠未付劳务费总额。", focus_key="unpaid_amount"
            )

    err = _validate_positive_amount(unpaid_amount, "尚欠未付劳务费", "unpaid_amount")
    if err is not None:
        return err

    if str(agreed_total or "").strip():
        err_agreed = _validate_positive_amount(agreed_total, "应得劳务报酬总额", "agreed_total")
        if err_agreed is not None:
            return err_agreed

    # LS5: settlement document state & partial payment ledger check
    if has_settlement_doc is None:
        return LaborServiceEligibility(
            False,
            "请确认双方是否曾出具书面结算单、欠条或微信对账确认。",
            focus_key="settlement",
        )

    if has_partial_payment is None:
        return LaborServiceEligibility(
            False,
            "请确认此前是否收到过被告支付的部分劳务费。",
            focus_key="partial_payment",
        )

    if has_partial_payment is True:
        issue = labor_service_payment_issue(
            has_partial_payment,
            payment_records=payment_records,
            unpaid_amount=unpaid_amount,
            agreed_total=agreed_total,
        )
        if issue:
            return LaborServiceEligibility(False, issue, focus_key="payment_table")
        _recs, paid_total, _msg = summarize_labor_service_payments(payment_records)
        if paid_total is not None and str(agreed_total or "").strip():
            try:
                agreed_val = parse_decimal(agreed_total, "约定总报酬")
                unpaid_val = parse_decimal(unpaid_amount, "尚欠未付劳务费")
            except CalculationError:
                agreed_val = None
                unpaid_val = None
            if (
                agreed_val is not None
                and unpaid_val is not None
                and paid_total + unpaid_val != quantize_money(agreed_val)
            ):
                warnings.append(
                    f"提示：应得总额（{agreed_val} 元）与“已付明细合计（{paid_total} 元）+ 尚欠金额（{unpaid_val} 元）”不完全相等，"
                    "系统不自动改写您的尚欠金额，请人工核对是否存在扣款或零头调整。"
                )

    # LS6: optional overdue interest parameters
    if ls_interest_mode not in LABOR_SERVICE_INTEREST_MODES:
        return LaborServiceEligibility(
            False,
            "请选择明确的逾期付款利息主张方式。",
            focus_key="ls_interest_mode",
        )
    if ls_interest_mode == LABOR_SERVICE_INTEREST_AGREED:
        if not str(interest_start_date or "").strip():
            return LaborServiceEligibility(
                False,
                "已选择“按约定逾期利率”，请填写逾期利息起算日期。",
                focus_key="interest_start_date",
            )
        if not str(interest_rate or "").strip():
            return LaborServiceEligibility(
                False,
                "已选择“按约定逾期利率”，请填写约定的年利率（%）。",
                focus_key="interest_rate",
            )
        err_rate = _validate_positive_amount(interest_rate, "约定逾期年利率", "interest_rate")
        if err_rate is not None:
            return err_rate

    if require_court and not str(court_name or "").strip():
        return LaborServiceEligibility(
            False, "请填写受诉人民法院名称。", focus_key="court_name"
        )

    return LaborServiceEligibility(True, warnings=tuple(warnings))
