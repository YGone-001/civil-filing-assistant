# File: utils/contract_security.py
# Purpose: Fail-closed procedural & scope eligibility evaluator for sales-contract
#          cases (seller payment recovery + movable-goods buyer perspective).
# Encoding: UTF-8
"""Fail-closed role and scope evaluator for ``contract`` (买卖合同纠纷).

One pure evaluator (zero Qt imports) drives ``ContractClaimPage`` guidance,
``isComplete()``, and ``MainPresenter.attempt_finish()`` so UI, completeness,
and export gates never diverge.
"""

import datetime
from dataclasses import dataclass

from models.calculations import (
    CalculationError,
    MAX_MONETARY_OPERAND,
    parse_decimal,
    quantize_money,
)
from models.constants import (  # noqa: F401  (re-exported for callers/tests)
    BUYER_BREACH_LABELS,
    BUYER_BREACH_NON_DELIVERY,
    BUYER_BREACH_OTHER,
    BUYER_BREACH_PARTIAL_OR_DELAY,
    BUYER_BREACH_QUALITY_DEFECT,
    BUYER_BREACH_TYPES,
    BUYER_CLAIMS,
    BUYER_CLAIM_DELIVERY,
    BUYER_CLAIM_LABELS,
    BUYER_CLAIM_PENALTY,
    BUYER_CLAIM_PRICE_REDUCTION,
    BUYER_CLAIM_REFUND,
    BUYER_CLAIM_RETURN_GOODS,
    BUYER_CLAIM_TERMINATION,
    BUYER_DELIVERY_DEFECTIVE,
    BUYER_DELIVERY_LABELS,
    BUYER_DELIVERY_NONE,
    BUYER_DELIVERY_PARTIAL,
    BUYER_DELIVERY_STATUSES,
    BUYER_TERMINATION_BASES,
    BUYER_TERMINATION_LABELS,
    BUYER_TERM_AGREED,
    BUYER_TERM_NOTIFIED,
    BUYER_TERM_STATUTORY_FUNDAMENTAL,
    CONTRACT_GOODS_LABELS,
    CONTRACT_GOODS_MOVABLE,
    CONTRACT_GOODS_REAL_ESTATE,
    CONTRACT_GOODS_TYPES,
    CONTRACT_ROLES,
    CONTRACT_ROLE_BUYER,
    CONTRACT_ROLE_LABELS,
    CONTRACT_ROLE_SELLER,
    parse_buyer_claims,
)
from models.validation import DateStatus, parse_full_date


@dataclass(frozen=True)
class ContractEligibility:
    """Outcome of the fail-closed sales-contract role & claim eligibility check."""

    eligible: bool
    reason: str = ""
    warning: str = ""
    focus_key: str = ""

    def __bool__(self):
        return self.eligible


def _parse_optional_date(raw_text, label, focus_key, today):
    text = (raw_text or "").strip()
    if not text:
        return None, None
    parsed = parse_full_date(text)
    if parsed.status in (
        DateStatus.INVALID_FORMAT,
        DateStatus.INVALID_CALENDAR_DATE,
        DateStatus.OUT_OF_SUPPORTED_RANGE,
    ):
        return (
            None,
            ContractEligibility(
                False,
                f"{label}格式无法识别，请按 YYYY-MM-DD 填写或使用日历选择。",
                focus_key=focus_key,
            ),
        )
    if parsed.value is not None and parsed.value > today:
        return (
            None,
            ContractEligibility(
                False,
                f"{label}（{text}）晚于今天，请核对后重新填写。",
                focus_key=focus_key,
            ),
        )
    return parsed.value, None


def _parse_positive_money(raw_text, label, focus_key):
    text = (raw_text or "").strip()
    if not text:
        return None, ContractEligibility(False, f"请填写{label}。", focus_key=focus_key)
    try:
        val = parse_decimal(text, label)
    except CalculationError as exc:
        return None, ContractEligibility(False, str(exc), focus_key=focus_key)
    if val is None or val <= 0 or val > MAX_MONETARY_OPERAND or val != quantize_money(val):
        return None, ContractEligibility(
            False,
            f"{label}须为大于 0 的有效金额（最多 12 位整数和两位小数）。",
            focus_key=focus_key,
        )
    return quantize_money(val), None


def evaluate_contract_eligibility(
    *,
    contract_role=None,
    contract_date="",
    contract_name="",
    product_name="",
    total_amount="",
    # Seller-specific inputs
    delivery_date="",
    is_delivered=None,
    is_signed=None,
    unpaid_amount="",
    # Buyer-specific inputs
    buyer_subject_type=None,
    buyer_delivery_status=None,
    buyer_breach_type=None,
    buyer_quality_notified=None,
    buyer_termination_basis=None,
    buyer_claims=(),
    buyer_paid_amount="",
    buyer_pay_date="",
    buyer_breach_detail="",
    buyer_objection_date="",
    buyer_termination_date="",
    buyer_refund_amount="",
    buyer_price_reduction_amount="",
    buyer_penalty_amount="",
    court_name="",
    require_required_fields=True,
    require_court=False,
    today=None,
):
    """Evaluate sales-contract eligibility (CG0-CG4) fail-closed."""
    if today is None:
        today = datetime.date.today()

    # CG0: Explicit plaintiff role must be chosen.
    if contract_role not in CONTRACT_ROLES:
        return ContractEligibility(
            False,
            "请先选择原告身份：出卖人（卖方）或买受人（买方）。未确认身份前不生成文书。",
            focus_key="contract_role",
        )

    # CG1: Seller pathway (compatible with all legacy seller behaviour).
    if contract_role == CONTRACT_ROLE_SELLER:
        if is_delivered is False and is_signed is True:
            return ContractEligibility(
                False,
                "“未交货”与“已签收”不能同时成立，请核对交货状态或签收状态。",
                focus_key="is_delivered",
            )
        if is_delivered is True and not (delivery_date or "").strip():
            return ContractEligibility(
                False,
                "已选择“已交货”，请填写交货日期，或改选“未确认”/“未交货”。",
                focus_key="delivery_date",
            )
        if require_required_fields:
            for text, label, fkey in (
                (contract_date, "合同签订日期", "contract_date"),
                (contract_name, "合同名称", "contract_name"),
                (product_name, "产品名称及数量", "product_name"),
                (total_amount, "合同总金额(元)", "total_amount"),
                (unpaid_amount, "尚欠货款本金(元)", "unpaid_amount"),
            ):
                if not (text or "").strip():
                    return ContractEligibility(False, f"请填写{label}。", focus_key=fkey)
        if require_court and not (court_name or "").strip():
            return ContractEligibility(
                False,
                "请填写建议管辖法院（民事起诉状需要载明受诉法院）。",
                focus_key="court_name",
            )
        return ContractEligibility(True)

    # CG2: Buyer pathway — strict movable-goods boundary (no housing/real estate).
    if buyer_subject_type == CONTRACT_GOODS_REAL_ESTATE:
        return ContractEligibility(
            False,
            "当前买受人模板仅支持动产货物买卖纠纷；房屋／不动产买卖涉及不动产专属管辖、"
            "网签备案、按揭贷款及限购政策等专门规则，不在本模板支持范围内。"
            "请另行准备起诉状或咨询法律专业人士。",
            focus_key="buyer_subject_type",
        )
    if buyer_subject_type != CONTRACT_GOODS_MOVABLE:
        return ContractEligibility(
            False,
            "请先确认买卖标的物类型：当前买受人模板仅适用于“动产货物买卖”（不支持房屋／不动产买卖）。",
            focus_key="buyer_subject_type",
        )

    # CG3: Buyer delivery status, breach category, claims & mutual exclusions.
    if buyer_delivery_status not in BUYER_DELIVERY_STATUSES:
        return ContractEligibility(
            False,
            "请选择出卖人当前的交货状态（尚未交货、仅部分交货或收货后存在质量瑕疵）。",
            focus_key="buyer_delivery_status",
        )
    if buyer_breach_type not in BUYER_BREACH_TYPES:
        return ContractEligibility(
            False,
            "请选择出卖人违约的主要类型。",
            focus_key="buyer_breach_type",
        )

    claims = parse_buyer_claims(buyer_claims)
    if not claims:
        return ContractEligibility(
            False,
            "请至少勾选一项买受人诉讼请求（请求交货、解除合同、退还货款、退货、减价或违约金）。",
            focus_key="buyer_claims",
        )

    if BUYER_CLAIM_DELIVERY in claims and (
        BUYER_CLAIM_TERMINATION in claims or BUYER_CLAIM_RETURN_GOODS in claims
    ):
        return ContractEligibility(
            False,
            "“请求继续履行并交付货物”与“解除合同／退货”属于相互排斥的救济路径，请核对后选择其一。",
            focus_key="buyer_claims",
        )

    if BUYER_CLAIM_PRICE_REDUCTION in claims and (
        BUYER_CLAIM_TERMINATION in claims or BUYER_CLAIM_RETURN_GOODS in claims
    ):
        return ContractEligibility(
            False,
            "“质量瑕疵减少价款（保留货物）”与“解除合同／退货”相互排斥，请核对后分开选择。",
            focus_key="buyer_claims",
        )

    if BUYER_CLAIM_DELIVERY in claims and buyer_delivery_status not in (
        BUYER_DELIVERY_NONE,
        BUYER_DELIVERY_PARTIAL,
    ):
        return ContractEligibility(
            False,
            "已确认“已收到货物且存在质量问题”时，请改选退货、减价或解除合同请求，而不是要求初次交付。",
            focus_key="buyer_delivery_status",
        )

    if (
        BUYER_CLAIM_RETURN_GOODS in claims or BUYER_CLAIM_PRICE_REDUCTION in claims
    ) and buyer_delivery_status not in (
        BUYER_DELIVERY_DEFECTIVE,
        BUYER_DELIVERY_PARTIAL,
    ):
        return ContractEligibility(
            False,
            "仅在出卖人已交付部分或存在质量瑕疵的货物时，方可主张退货或减少价款。",
            focus_key="buyer_delivery_status",
        )

    # CG4: Optional dates, quality objection confirmation, termination basis, amounts.
    _, err = _parse_optional_date(buyer_pay_date, "付款日期", "buyer_pay_date", today)
    if err is not None:
        return err
    _, err = _parse_optional_date(
        buyer_objection_date, "提出质量异议日期", "buyer_objection_date", today
    )
    if err is not None:
        return err
    _, err = _parse_optional_date(
        buyer_termination_date, "解除通知发出/送达日期", "buyer_termination_date", today
    )
    if err is not None:
        return err

    warnings = [
        "提示：当前模板严格限定于动产货物买卖纠纷（《民法典》合同编买卖合同章）；"
        "违约金调整、实际损失及解除/减价数额均以人民法院结合证据审理核定为准。"
    ]

    needs_quality_check = (
        buyer_breach_type == BUYER_BREACH_QUALITY_DEFECT
        or buyer_delivery_status == BUYER_DELIVERY_DEFECTIVE
    )
    if needs_quality_check:
        if buyer_quality_notified is None:
            return ContractEligibility(
                False,
                "涉及货物质量或规格争议时，请确认是否已在约定或合理检验期间内向出卖人提出书面／明确异议（《民法典》第621条）。",
                focus_key="buyer_quality_notified",
            )
        if buyer_quality_notified is False:
            warnings.append(
                "注意：您确认尚未在检验期内向出卖人提出质量异议。依《民法典》第六百二十一条，"
                "买受人怠于通知的，可能影响质量瑕疵主张，请结合合同质保条款及检验记录慎重核对并补充说明原因。"
            )

    if BUYER_CLAIM_TERMINATION in claims:
        if buyer_termination_basis not in BUYER_TERMINATION_BASES:
            return ContractEligibility(
                False,
                "勾选“解除／确认解除合同”时，请选择对应的法定或约定解除依据。",
                focus_key="buyer_termination_basis",
            )
        if buyer_termination_basis == BUYER_TERM_NOTIFIED and not (
            buyer_termination_date or ""
        ).strip():
            return ContractEligibility(
                False,
                "选择“买方已发出书面解除通知”时，请填写解除通知发出或送达日期。",
                focus_key="buyer_termination_date",
            )

    if not (buyer_breach_detail or "").strip():
        return ContractEligibility(
            False,
            "请具体说明出卖人的违约事实经过（如约定交货期限、未交/延迟情形或具体质量问题表现）。",
            focus_key="buyer_breach_detail",
        )

    paid_val = None
    if (buyer_paid_amount or "").strip():
        paid_val, err = _parse_positive_money(
            buyer_paid_amount, "原告已付货款金额(元)", "buyer_paid_amount"
        )
        if err is not None:
            return err

    if BUYER_CLAIM_REFUND in claims or BUYER_CLAIM_PRICE_REDUCTION in claims:
        if paid_val is None:
            return ContractEligibility(
                False,
                "主张退还货款或质量减价退款时，请填写原告实际已支付货款总额(元)。",
                focus_key="buyer_paid_amount",
            )

    if BUYER_CLAIM_REFUND in claims:
        refund_val, err = _parse_positive_money(
            buyer_refund_amount, "主张退还货款本金(元)", "buyer_refund_amount"
        )
        if err is not None:
            return err
        if paid_val is not None and refund_val > paid_val:
            return ContractEligibility(
                False,
                "主张退还的货款本金不能大于原告已付货款总额，请核对后修正。",
                focus_key="buyer_refund_amount",
            )

    if BUYER_CLAIM_PRICE_REDUCTION in claims:
        red_val, err = _parse_positive_money(
            buyer_price_reduction_amount,
            "质量减价／退还差价金额(元)",
            "buyer_price_reduction_amount",
        )
        if err is not None:
            return err
        if paid_val is not None and red_val > paid_val:
            return ContractEligibility(
                False,
                "主张的质量减价／退还差价不能大于原告已付货款总额，请核对后修正。",
                focus_key="buyer_price_reduction_amount",
            )

    if BUYER_CLAIM_PENALTY in claims:
        _, err = _parse_positive_money(
            buyer_penalty_amount, "违约金／赔偿损失金额(元)", "buyer_penalty_amount"
        )
        if err is not None:
            return err

    if require_required_fields:
        for text, label, fkey in (
            (contract_date, "合同签订日期", "contract_date"),
            (contract_name, "合同名称", "contract_name"),
            (product_name, "产品名称及数量", "product_name"),
            (total_amount, "合同总金额(元)", "total_amount"),
        ):
            if not (text or "").strip():
                return ContractEligibility(False, f"请填写{label}。", focus_key=fkey)

    if require_court and not (court_name or "").strip():
        return ContractEligibility(
            False,
            "请填写建议管辖法院（动产买卖合同一般由被告住所地或合同履行地人民法院管辖）。",
            focus_key="court_name",
        )

    return ContractEligibility(True, warning="\n".join(warnings))
