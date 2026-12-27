# File: utils/loan_security.py
# Purpose: Fail-closed eligibility evaluator for private-lending cases
#          (single-advance compatibility + A5 Step 1 multi-disbursement ledger).
# Encoding: UTF-8
"""Fail-closed eligibility and guidance evaluator for ``loan`` (民间借贷纠纷).

One pure evaluator (zero Qt imports) drives ``LoanClaimPage`` guidance,
``isComplete()``, and ``MainPresenter.attempt_finish()`` so UI, completeness,
and export gates never diverge.
"""

import datetime
from dataclasses import dataclass

from models.calculations import CalculationError, MAX_MONETARY_OPERAND, parse_decimal, quantize_money
from models.constants import (  # noqa: F401  (re-exported for callers/tests)
    DISBURSEMENT_KEYS,
    DISBURSEMENT_TEXT_LIMITS,
    GUARANTEE_PERIOD_AGREED,
    GUARANTEE_PERIOD_LABELS,
    GUARANTEE_PERIOD_MODES,
    GUARANTEE_PERIOD_UNAGREED,
    GUARANTEE_TYPES,
    GUARANTEE_TYPE_GENERAL,
    GUARANTEE_TYPE_JOINT,
    GUARANTEE_TYPE_LABELS,
    LOAN_DISBURSEMENT_LABELS,
    LOAN_DISBURSEMENT_MODES,
    LOAN_DISBURSEMENT_MULTIPLE,
    LOAN_DISBURSEMENT_SINGLE,
    LOAN_GUARANTOR_KEYS,
    LOAN_GUARANTOR_MODES,
    LOAN_GUARANTOR_MODE_LABELS,
    LOAN_GUARANTOR_NONE,
    LOAN_GUARANTOR_PRESENT,
    LOAN_GUARANTOR_TEXT_LIMITS,
    MAX_DISBURSEMENT_ROWS,
)
from models.loan import (  # noqa: F401  (re-exported for callers/tests)
    loan_disbursement_issue,
    loan_guarantor_issue,
    loan_guarantor_warnings,
    loan_repayment_issue,
    summarize_loan_disbursements,
)


@dataclass(frozen=True)
class LoanEligibility:
    """Outcome of the fail-closed private-lending eligibility check."""

    eligible: bool
    reason: str = ""
    warning: str = ""
    focus_key: str = ""

    def __bool__(self):
        return self.eligible


def _validate_principal_text(principal_amount):
    text = str(principal_amount or "").strip()
    if not text:
        return None
    try:
        val = parse_decimal(text, "借款本金")
    except CalculationError as exc:
        return LoanEligibility(False, str(exc), focus_key="principal")
    if (
        val is None
        or val <= 0
        or val > MAX_MONETARY_OPERAND
        or val != quantize_money(val)
    ):
        return LoanEligibility(
            False,
            "借款本金须为大于 0 的有效金额（最多 12 位整数和两位小数）。",
            focus_key="principal",
        )
    return None


def evaluate_loan_eligibility(
    *,
    disbursement_mode=LOAN_DISBURSEMENT_SINGLE,
    loan_date="",
    loan_reason="",
    principal_amount="",
    payment_method="",
    disbursement_records=None,
    guarantor_mode=LOAN_GUARANTOR_NONE,
    guarantor_rows=None,
    defendant_names=None,
    interest_rate="",
    interest_start_date="",
    has_repayment=None,
    repayment_records=None,
    remaining_principal="",
    demand_date="",
    demand_method="",
    court_name="",
    require_required_fields=True,
    require_court=False,
    today=None,
):
    """Evaluate private-loan eligibility fail-closed."""
    if today is None:
        today = datetime.date.today()

    if disbursement_mode not in (None, *LOAN_DISBURSEMENT_MODES):
        return LoanEligibility(
            False,
            "出借方式取值无效，请重新选择单笔出借或多笔分次出借。",
            focus_key="disbursement_mode",
        )

    is_multi = disbursement_mode == LOAN_DISBURSEMENT_MULTIPLE

    disb_issue = loan_disbursement_issue(
        disbursement_mode,
        disbursement_records,
        principal_amount,
        today=today,
    )
    if disb_issue:
        if disbursement_mode is None:
            return LoanEligibility(False, disb_issue, focus_key="disbursement_mode")
        focus = "principal" if "不一致" in disb_issue or "借款本金" in disb_issue else "disbursement_table"
        return LoanEligibility(False, disb_issue, focus_key=focus)

    err = _validate_principal_text(principal_amount)
    if err is not None:
        return err

    rep_issue = loan_repayment_issue(
        has_repayment,
        repayment_records,
        remaining_principal,
        principal_amount,
        today=today,
    )
    if rep_issue:
        if has_repayment is True:
            focus = "remaining_principal" if "剩余未还本金" in rep_issue else "repayment_table"
        else:
            focus = "has_repayment"
        return LoanEligibility(False, rep_issue, focus_key=focus)

    guar_issue = loan_guarantor_issue(
        guarantor_mode,
        guarantor_rows,
        defendant_names,
        today=today,
    )
    if guar_issue:
        return LoanEligibility(False, guar_issue, focus_key="guarantor_panel")

    if bool((demand_date or "").strip()) != bool((demand_method or "").strip()):
        return LoanEligibility(
            False,
            "催款时间与催款方式需同时填写，或同时留空（未催款的可以不填）。",
            focus_key="demand_date",
        )

    if require_required_fields:
        if is_multi:
            required_pairs = (
                (loan_reason, "借款理由", "loan_reason"),
                (principal_amount, "借款本金(元)", "principal"),
            )
        else:
            required_pairs = (
                (loan_date, "借款发生日期", "loan_date"),
                (loan_reason, "借款理由", "loan_reason"),
                (payment_method, "交付方式", "payment_method"),
                (principal_amount, "借款本金(元)", "principal"),
            )
        for text, label, fkey in required_pairs:
            if not str(text or "").strip():
                return LoanEligibility(False, f"请填写{label}。", focus_key=fkey)

    if require_court and not str(court_name or "").strip():
        return LoanEligibility(
            False,
            "请填写建议管辖法院（民事起诉状需要载明受诉法院）。",
            focus_key="court_name",
        )

    warnings = []
    if is_multi:
        if str(interest_rate or "").strip():
            warnings.append(
                "提示：多笔分次出借涉及各笔款项实际交付日期不同，本工具不自动逐笔暂计利息总额；"
                "起诉状将采用中性计息表述并提示结合各笔交付日期人工核对结算。"
            )
        if has_repayment is True:
            warnings.append(
                "提示：本案同时存在多笔出借与还款记录，系统不自动在各笔本金与利息之间进行冲抵分配"
                "（《民法典》第560–561条），请人工核对结算明细。"
            )
    warnings.extend(loan_guarantor_warnings(guarantor_mode, guarantor_rows))

    return LoanEligibility(True, warning="\n".join(warnings))
