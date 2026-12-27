# File: models/court_fee.py
# Purpose: Read-only court fee reference calculations under the Measures on Payment
#          of Litigation Costs (Arts. 13, 15, 16). Pure domain helpers, no Qt.
# Encoding: UTF-8
"""Read-only court fee estimation helpers (never persisted to drafts or DOCX).

All estimates follow the State Council Measures on Payment of Litigation Costs
(《诉讼费用交纳办法》, Arts. 13, 15, 16) for user reference only. Final fee
assessment, simplified-procedure halving, consolidation of claims, or judicial
fee relief remain strictly within the receiving court's authority.
"""

from dataclasses import dataclass
from decimal import Decimal
from typing import Optional

from models.calculations import (
    CalculationError,
    MAX_MONETARY_OPERAND,
    format_money,
    parse_decimal,
    quantize_money,
)
from models.child_support import ChildSupportCaseModel
from models.constants import (
    BUYER_CLAIM_DELIVERY,
    BUYER_CLAIM_PENALTY,
    BUYER_CLAIM_PRICE_REDUCTION,
    BUYER_CLAIM_REFUND,
    BUYER_CLAIM_RETURN_GOODS,
    BUYER_CLAIM_TERMINATION,
    CLAIM_MODE_INCREASE,
    CONTRACT_ROLE_BUYER,
    LABOR_SERVICE_INTEREST_NONE,
    LESSEE_CLAIM_DELIVERY,
    LESSEE_CLAIM_DEPOSIT,
    LESSEE_CLAIM_PREPAID,
    LESSEE_CLAIM_TERMINATION,
    PROCEDURE_NOT_APPLIED,
    RENTAL_ROLE_LESSEE,
    parse_buyer_claims,
    parse_lessee_claims,
)
from models.contract import ContractCaseModel
from models.divorce import DivorceCaseModel
from models.labor import LaborCaseModel
from models.labor_service import LaborServiceCaseModel
from models.loan import LoanCaseModel
from models.property import PropertyCaseModel
from models.rental import RentalCaseModel

COURT_FEE_DISCLAIMER = (
    "仅供参考，不写入文书或草稿；是否适用简易/小额程序减半、合并计费或司法救助缓减免，"
    "均以受诉法院最终核定为准。"
)
PRESERVATION_FEE_DISCLAIMER = (
    "仅供参考，不写入起诉状或财产保全申请书；具体保全申请费由受诉法院依据"
    "《诉讼费用交纳办法》第14条第2项核定（每件最高不超过5,000元）。"
)

#: Art. 13(1) progressive property-case fee table:
#: ``(upper_bound_or_None, rate, base_fee_below_10k_or_None, label)``.
PROPERTY_FEE_BRACKETS = (
    (Decimal("10000"), Decimal("0"), Decimal("50.00"), "1万元以下（每件50元）"),
    (Decimal("100000"), Decimal("0.025"), None, "1万至10万元部分（2.5%）"),
    (Decimal("200000"), Decimal("0.02"), None, "10万至20万元部分（2%）"),
    (Decimal("500000"), Decimal("0.015"), None, "20万至50万元部分（1.5%）"),
    (Decimal("1000000"), Decimal("0.01"), None, "50万至100万元部分（1%）"),
    (Decimal("2000000"), Decimal("0.009"), None, "100万至200万元部分（0.9%）"),
    (Decimal("5000000"), Decimal("0.008"), None, "200万至500万元部分（0.8%）"),
    (Decimal("10000000"), Decimal("0.007"), None, "500万至1000万元部分（0.7%）"),
    (Decimal("20000000"), Decimal("0.006"), None, "1000万至2000万元部分（0.6%）"),
    (None, Decimal("0.005"), None, "超过2000万元部分（0.5%）"),
)

__all__ = [
    "COURT_FEE_DISCLAIMER",
    "CourtFeeEstimate",
    "CourtFeeHint",
    "PRESERVATION_FEE_DISCLAIMER",
    "PROPERTY_FEE_BRACKETS",
    "PreservationFeeEstimate",
    "build_court_fee_hint",
    "estimate_preservation_fee",
    "estimate_property_case_fee",
]


@dataclass(frozen=True)
class CourtFeeEstimate:
    """Progressive property-case acceptance fee estimate for one monetary amount."""

    amount: Decimal
    ordinary_fee: Decimal
    simplified_fee: Decimal
    bracket_label: str


@dataclass(frozen=True)
class PreservationFeeEstimate:
    """Read-only property preservation application fee estimate under Art. 14(2)."""

    amount: Decimal
    fee: Decimal
    capped: bool
    bracket_label: str


@dataclass(frozen=True)
class CourtFeeHint:
    """Read-only fee reference summary tailored to the current case model."""

    mode: str
    summary_text: str
    disclaimer: str = COURT_FEE_DISCLAIMER
    base_amount: Optional[Decimal] = None
    ordinary_fee: Optional[Decimal] = None
    simplified_fee: Optional[Decimal] = None
    excluded_notes: tuple = ()
    allow_custom_trial: bool = True


def _coerce_positive_amount(raw_amount) -> Decimal:
    """Validate *raw_amount* as a strictly positive finite Decimal within UI bounds."""
    if isinstance(raw_amount, bool):
        raise CalculationError("标的额不能为布尔值。")
    if isinstance(raw_amount, Decimal):
        value = raw_amount
    elif isinstance(raw_amount, int):
        value = Decimal(raw_amount)
    else:
        value = parse_decimal(raw_amount, "标的额")
    if value is None or not value.is_finite():
        raise CalculationError("请输入有效标的额。")
    if value <= 0:
        raise CalculationError("标的额必须大于 0。")
    if value > MAX_MONETARY_OPERAND:
        raise CalculationError("标的额超出可测算范围。")
    return value


def estimate_property_case_fee(raw_amount) -> CourtFeeEstimate:
    """Compute progressive property-case court fees under Art. 13(1) and Art. 16."""
    amount = _coerce_positive_amount(raw_amount)
    total = Decimal("0.00")
    previous_bound = Decimal("0")
    matched_label = PROPERTY_FEE_BRACKETS[0][3]

    for upper_bound, rate, flat_fee, label in PROPERTY_FEE_BRACKETS:
        if flat_fee is not None:
            total = flat_fee
            matched_label = label
            assert upper_bound is not None
            if amount <= upper_bound:
                break
            previous_bound = upper_bound
            continue

        if upper_bound is None or amount <= upper_bound:
            slice_amount = amount - previous_bound
            total += slice_amount * rate
            matched_label = label
            break

        total += (upper_bound - previous_bound) * rate
        previous_bound = upper_bound

    ordinary_fee = quantize_money(total)
    simplified_fee = quantize_money(ordinary_fee / Decimal("2"))
    return CourtFeeEstimate(
        amount=amount,
        ordinary_fee=ordinary_fee,
        simplified_fee=simplified_fee,
        bracket_label=matched_label,
    )


def estimate_preservation_fee(raw_amount) -> PreservationFeeEstimate:
    """Compute progressive property preservation fee under Art. 14(2), capped at 5,000 CNY."""
    amount = _coerce_positive_amount(raw_amount)
    if amount <= Decimal("1000"):
        return PreservationFeeEstimate(
            amount=amount,
            fee=Decimal("30.00"),
            capped=False,
            bracket_label="1000元以下（每件30元）",
        )
    if amount <= Decimal("100000"):
        fee = quantize_money(Decimal("30.00") + (amount - Decimal("1000")) * Decimal("0.01"))
        return PreservationFeeEstimate(
            amount=amount,
            fee=fee,
            capped=False,
            bracket_label="1000元至10万元部分（1%）",
        )
    raw_fee = quantize_money(Decimal("1020.00") + (amount - Decimal("100000")) * Decimal("0.005"))
    if raw_fee >= Decimal("5000.00"):
        return PreservationFeeEstimate(
            amount=amount,
            fee=Decimal("5000.00"),
            capped=True,
            bracket_label="超过10万元部分（0.5%，上限5000元封顶）",
        )
    return PreservationFeeEstimate(
        amount=amount,
        fee=raw_fee,
        capped=False,
        bracket_label="超过10万元部分（0.5%）",
    )


def _positive_or_none(raw_text) -> Optional[Decimal]:
    """Best-effort parse for an optional numeric field; invalid/non-positive -> None."""
    try:
        value = parse_decimal(raw_text, "金额")
    except CalculationError:
        return None
    if value is None or value <= 0 or value > MAX_MONETARY_OPERAND:
        return None
    return value


def _sum_positive(values) -> Optional[Decimal]:
    total = Decimal("0.00")
    found = False
    for raw in values:
        parsed = _positive_or_none(raw)
        if parsed is not None:
            total += parsed
            found = True
    return total if found else None


def _format_excluded_suffix(notes: tuple) -> str:
    if not notes:
        return ""
    return "\n未自动计入项：" + "；".join(notes) + "。"


def _loan_base_and_notes(model: LoanCaseModel):
    raw_base = (
        model.remaining_principal
        if model.has_repayment is True
        else model.principal_amount
    )
    base = _positive_or_none(raw_base)
    notes = []
    if (model.interest_rate or "").strip():
        notes.append("约定利率／截至实际清偿日止的动态利息（立案时可按暂计至起诉日利息合并试算）")
    if model.extra_claims:
        notes.append("“补充诉讼请求”中手工填写金额")
    return base, tuple(notes)


def _contract_base_and_notes(model: ContractCaseModel):
    notes = []
    if model.contract_role == CONTRACT_ROLE_BUYER:
        selected = parse_buyer_claims(model.buyer_claims)
        amounts = []
        if BUYER_CLAIM_REFUND in selected:
            amounts.append(model.buyer_refund_amount)
        if BUYER_CLAIM_PRICE_REDUCTION in selected:
            amounts.append(model.buyer_price_reduction_amount)
        if BUYER_CLAIM_PENALTY in selected:
            amounts.append(model.buyer_penalty_amount)
        non_monetary = [
            name
            for code, name in (
                (BUYER_CLAIM_DELIVERY, "请求交付货物"),
                (BUYER_CLAIM_TERMINATION, "请求／确认解除合同"),
                (BUYER_CLAIM_RETURN_GOODS, "返还瑕疵货物"),
            )
            if code in selected
        ]
        if non_monetary:
            notes.append("、".join(non_monetary) + "等非金钱诉求")
        base = _sum_positive(amounts)
    else:
        base = _sum_positive((model.unpaid_amount, model.penalty_amount))
        if (model.penalty_amount or "").strip() == "" and (
            (model.penalty_start_date or "").strip() or (model.penalty_cutoff_date or "").strip()
        ):
            notes.append("尚未填定具体数额的逾期违约金")
    if model.extra_claims:
        notes.append("“补充诉讼请求”中手工填写金额")
    return base, tuple(notes)


def _rental_base_and_notes(model: RentalCaseModel):
    notes = []
    if model.rental_role == RENTAL_ROLE_LESSEE:
        selected = parse_lessee_claims(model.lessee_claims)
        amounts = []
        if LESSEE_CLAIM_DEPOSIT in selected:
            amounts.append(model.deposit_refund_amount)
        if LESSEE_CLAIM_PREPAID in selected:
            amounts.append(model.prepaid_refund_amount)
        non_monetary = [
            name
            for code, name in (
                (LESSEE_CLAIM_TERMINATION, "请求／确认解除租赁合同"),
                (LESSEE_CLAIM_DELIVERY, "请求交付房屋"),
            )
            if code in selected
        ]
        if non_monetary:
            notes.append("、".join(non_monetary) + "等非金钱诉求")
        base = _sum_positive(amounts)
    else:
        base = _sum_positive((model.arrears_amount, model.late_fee))
        if model.lease_status in ("terminated", "request_termination") or (
            model.property_returned is False
        ):
            notes.append("解除合同／腾退交房或截至实际腾退日止的动态占有使用费")
    if model.extra_claims:
        notes.append("“补充诉讼请求”中手工填写金额")
    return base, tuple(notes)


def _property_base_and_notes(model: PropertyCaseModel):
    # Read without mutating model.total_principal (pure read-only hint).
    base = _positive_or_none(model.manual_principal)
    if not model.manual_principal:
        months, _partial = model._calc_months_detail()
        if months:
            try:
                computed = model._calc_total()
            except Exception:
                computed = None
            if computed is not None and computed > 0:
                base = computed
    notes = []
    if (model.late_fee_logic or "").strip():
        notes.append("违约金／滞纳金动态主张条款")
    if model.extra_claims:
        notes.append("“补充诉讼请求”中手工填写金额")
    return base, tuple(notes)


def _build_progressive_hint(base: Optional[Decimal], notes: tuple, *, extra_note: str = "") -> CourtFeeHint:
    all_notes = tuple(notes)
    if base is None or base <= 0:
        summary = (
            "暂未检测到可直接测算的固定金钱标的额（或标的额为 0）；"
            "如起诉状含明确金钱诉请，可在下方输入总标的额进行只读试算。"
            + _format_excluded_suffix(all_notes)
        )
        if extra_note:
            summary = f"{summary}\n{extra_note}"
        return CourtFeeHint(
            mode="property_uncomputed",
            summary_text=summary,
            base_amount=None,
            ordinary_fee=None,
            simplified_fee=None,
            excluded_notes=all_notes,
            allow_custom_trial=True,
        )

    # Several individually valid amounts, or a property fee product, may
    # exceed the trial calculator's input limit. Preserve the exact base
    # for the separate preservation check without claiming a fee estimate.
    if base > MAX_MONETARY_OPERAND:
        summary = (
            f"固定金额合计 {format_money(base)} 元，超出受理费试算范围，请人工核对。"
            + _format_excluded_suffix(all_notes)
        )
        if extra_note:
            summary = f"{summary}\n{extra_note}"
        return CourtFeeHint(
            mode="property_uncomputed", summary_text=summary, base_amount=base,
            excluded_notes=all_notes, allow_custom_trial=True,
        )

    estimate = estimate_property_case_fee(base)
    summary = (
        f"参考计费基数（已确认固定金额）：{format_money(estimate.amount)} 元\n"
        f"普通程序参考受理费：{format_money(estimate.ordinary_fee)} 元"
        f" ｜ 简易程序减半参考：{format_money(estimate.simplified_fee)} 元"
        f"（所属档位：{estimate.bracket_label}）"
        + _format_excluded_suffix(all_notes)
    )
    if extra_note:
        summary = f"{summary}\n{extra_note}"
    return CourtFeeHint(
        mode="property_progressive",
        summary_text=summary,
        base_amount=estimate.amount,
        ordinary_fee=estimate.ordinary_fee,
        simplified_fee=estimate.simplified_fee,
        excluded_notes=all_notes,
        allow_custom_trial=True,
    )


def build_court_fee_hint(model) -> CourtFeeHint:
    """Return a strictly read-only court fee hint tailored to *model*."""
    if isinstance(model, LaborCaseModel):
        if model.labor_procedure == PROCEDURE_NOT_APPLIED:
            return CourtFeeHint(
                mode="free_arbitration",
                summary_text=(
                    "当前处于“尚未申请劳动仲裁”阶段，将导出《劳动仲裁申请书》："
                    "依据《劳动争议调解仲裁法》第 53 条，劳动争议仲裁不收费（0.00 元），"
                    "不按拖欠工资或赔偿金额比例收取案件受理费。"
                ),
                base_amount=None,
                ordinary_fee=Decimal("0.00"),
                simplified_fee=Decimal("0.00"),
                excluded_notes=(),
                allow_custom_trial=False,
            )
        return CourtFeeHint(
            mode="fixed_labor",
            summary_text=(
                "依据《诉讼费用交纳办法》第 13 条第 4 项，劳动争议起诉案件按件定额交纳，"
                "不按欠薪或 N/2N 总额适用财产比例：\n"
                "普通程序参考受理费：10.00 元/件 ｜ 简易程序减半参考：5.00 元/件。"
            ),
            base_amount=None,
            ordinary_fee=Decimal("10.00"),
            simplified_fee=Decimal("5.00"),
            excluded_notes=(),
            allow_custom_trial=False,
        )

    if isinstance(model, DivorceCaseModel):
        notes = []
        if (model.asset_description or "").strip():
            notes.append("文本描述的夫妻共同财产价值（需以法院核定财产估值为准）")
        if (model.support_monthly or "").strip():
            notes.append("子女抚养费定期给付请求")
        if model.extra_claims:
            notes.append("“补充诉讼请求”内容")
        return CourtFeeHint(
            mode="divorce_rule",
            summary_text=(
                "依据《诉讼费用交纳办法》第 13 条第 2 项第 1 目，离婚案件每件交纳 50 元至 300 元"
                "（适用简易程序减半）；涉及财产分割，财产总额不超过 20 万元的不另行交纳，"
                "超过 20 万元的部分按 0.5% 交纳（各地定额标准及财产估值以受诉法院核定为准）。"
                + _format_excluded_suffix(tuple(notes))
            ),
            base_amount=None,
            ordinary_fee=None,
            simplified_fee=None,
            excluded_notes=tuple(notes),
            allow_custom_trial=True,
        )

    if isinstance(model, ChildSupportCaseModel):
        if model.claim_mode == CLAIM_MODE_INCREASE:
            notes = ("拟调整或首次确定的未来月抚养费标准（定期给付无一次性固定总标的，不按年限强算总额）",)
            return CourtFeeHint(
                mode="periodic_rule",
                summary_text=(
                    "当前为“请求增加／首次确定未来抚养费标准”模式，不按剩余年限乘以月标准估价；"
                    "定期给付标准调整案件通常按非财产案件或法院核定特定标准收费（简易程序减半）。\n"
                    "提示：追索抚养费经济确有困难的，可依法向受诉法院申请司法救助缓交、减交或免交诉讼费。"
                ),
                base_amount=None,
                ordinary_fee=None,
                simplified_fee=None,
                excluded_notes=notes,
                allow_custom_trial=True,
            )
        base = _positive_or_none(model.confirmed_balance)
        notes = ("“补充诉讼请求”中手工填写金额",) if model.extra_claims else ()
        return _build_progressive_hint(
            base,
            notes,
            extra_note="提示：追索抚养费经济确有困难的，可依法向受诉法院申请司法救助缓交、减交或免交诉讼费。",
        )

    if isinstance(model, LoanCaseModel):
        base, notes = _loan_base_and_notes(model)
        return _build_progressive_hint(base, notes)

    if isinstance(model, ContractCaseModel):
        base, notes = _contract_base_and_notes(model)
        return _build_progressive_hint(base, notes)

    if isinstance(model, RentalCaseModel):
        base, notes = _rental_base_and_notes(model)
        return _build_progressive_hint(base, notes)

    if isinstance(model, PropertyCaseModel):
        base, notes = _property_base_and_notes(model)
        return _build_progressive_hint(base, notes)

    if isinstance(model, LaborServiceCaseModel):
        base = _positive_or_none(model.unpaid_amount)
        notes = []
        if model.ls_interest_mode != LABOR_SERVICE_INTEREST_NONE:
            notes.append("逾期付款利息（动态截至实际清偿日止部分，立案时可按暂计至起诉日合并试算）")
        if model.extra_claims:
            notes.append("“补充诉讼请求”中手工填写金额")
        return _build_progressive_hint(base, tuple(notes))

    return _build_progressive_hint(None, ())
