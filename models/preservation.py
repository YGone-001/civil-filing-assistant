# File: models/preservation.py
# Purpose: Litigation-stage property preservation domain model and fail-closed
#          eligibility evaluator (pure Python, no Qt, no python-docx).
# Encoding: UTF-8
"""Litigation property preservation application model and PR0–PR5 gate evaluator."""

from dataclasses import dataclass
from decimal import Decimal
from typing import Optional

from models.calculations import (
    CalculationError,
    MAX_MONETARY_OPERAND,
    parse_decimal,
    quantize_money,
)
from models.child_support import ChildSupportCaseModel
from models.constants import (
    BUYER_CLAIM_PENALTY,
    BUYER_CLAIM_PRICE_REDUCTION,
    BUYER_CLAIM_REFUND,
    CLAIM_MODE_INCREASE,
    CONTRACT_ROLE_BUYER,
    GUARANTEE_TYPE_GENERAL,
    LESSEE_CLAIM_DEPOSIT,
    LESSEE_CLAIM_PREPAID,
    LOAN_GUARANTOR_PRESENT,
    MAX_PRESERVATION_CLUES,
    PRESERVATION_CLUES_MODES,
    PRESERVATION_CLUES_NETWORK,
    PRESERVATION_CLUES_SPECIFIC,
    PRESERVATION_CLUE_KEYS,
    PRESERVATION_CLUE_TYPES,
    PRESERVATION_GUARANTEE_CASH,
    PRESERVATION_GUARANTEE_EXEMPTION,
    PRESERVATION_GUARANTEE_INSURANCE,
    PRESERVATION_GUARANTEE_MODES,
    PRESERVATION_GUARANTEE_OWN_PROPERTY,
    PRESERVATION_GUARANTEE_THIRD_PARTY,
    PROCEDURE_NOT_APPLIED,
    RENTAL_ROLE_LESSEE,
    parse_buyer_claims,
    parse_lessee_claims,
)
from models.contract import ContractCaseModel
from models.court_fee import build_court_fee_hint
from models.divorce import DivorceCaseModel
from models.labor import LaborCaseModel
from models.loan import LoanCaseModel
from models.rental import RentalCaseModel


def default_preservation_dict() -> dict:
    """Return a clean, disabled default preservation configuration dict."""
    return {
        "enabled": False,
        "amount": "",
        "exceed_explanation": "",
        "guarantee_mode": None,
        "guarantee_provider": "",
        "guarantee_detail": "",
        "clues_mode": None,
        "clues": [],
        "network_inquiry_reason": "",
        "target_defendant_indices": [],
        "urgency_facts": "",
        "error_liability_acknowledged": False,
    }


def _clean_clue_row(raw_row) -> dict:
    if not isinstance(raw_row, dict):
        return {key: "" for key in PRESERVATION_CLUE_KEYS}
    return {key: str(raw_row.get(key, "") or "") for key in PRESERVATION_CLUE_KEYS}


def _clean_indices(raw_indices) -> list:
    if not isinstance(raw_indices, (list, tuple)):
        return []
    seen = set()
    cleaned = []
    for item in raw_indices:
        if isinstance(item, bool) or not isinstance(item, int):
            continue
        if item < 0 or item in seen:
            continue
        seen.add(item)
        cleaned.append(item)
    return cleaned


class PreservationApplication:
    """Optional litigation-stage property preservation request attached to a case model."""

    def __init__(
        self,
        *,
        enabled=False,
        amount="",
        exceed_explanation="",
        guarantee_mode=None,
        guarantee_provider="",
        guarantee_detail="",
        clues_mode=None,
        clues=None,
        network_inquiry_reason="",
        target_defendant_indices=None,
        urgency_facts="",
        error_liability_acknowledged=False,
    ):
        self.enabled = bool(enabled)
        self.amount = str(amount or "")
        self.exceed_explanation = str(exceed_explanation or "")
        self.guarantee_mode = guarantee_mode if guarantee_mode in PRESERVATION_GUARANTEE_MODES else None
        self.guarantee_provider = str(guarantee_provider or "")
        self.guarantee_detail = str(guarantee_detail or "")
        self.clues_mode = clues_mode if clues_mode in PRESERVATION_CLUES_MODES else None
        self.clues = [_clean_clue_row(row) for row in (clues or [])]
        self.network_inquiry_reason = str(network_inquiry_reason or "")
        self.target_defendant_indices = _clean_indices(target_defendant_indices)
        self.urgency_facts = str(urgency_facts or "")
        self.error_liability_acknowledged = bool(error_liability_acknowledged)

    @classmethod
    def from_dict(cls, data) -> "PreservationApplication":
        """Build a :class:`PreservationApplication` from a plain mapping or ``None``."""
        if isinstance(data, cls):
            return cls(**data.to_dict())
        if not isinstance(data, dict):
            return cls()
        defaults = default_preservation_dict()
        merged = {key: data.get(key, defaults[key]) for key in defaults}
        return cls(**merged)

    def to_dict(self) -> dict:
        """Return a JSON-safe dictionary copy matching ``PRESERVATION_KEYS``."""
        return {
            "enabled": bool(self.enabled),
            "amount": str(self.amount or ""),
            "exceed_explanation": str(self.exceed_explanation or ""),
            "guarantee_mode": self.guarantee_mode,
            "guarantee_provider": str(self.guarantee_provider or ""),
            "guarantee_detail": str(self.guarantee_detail or ""),
            "clues_mode": self.clues_mode,
            "clues": [_clean_clue_row(row) for row in (self.clues or [])],
            "network_inquiry_reason": str(self.network_inquiry_reason or ""),
            "target_defendant_indices": list(self.target_defendant_indices or []),
            "urgency_facts": str(self.urgency_facts or ""),
            "error_liability_acknowledged": bool(self.error_liability_acknowledged),
        }

    def is_default_empty(self) -> bool:
        """Return ``True`` when the configuration carries zero user changes."""
        return self.to_dict() == default_preservation_dict()


@dataclass(frozen=True)
class PreservationEligibility:
    """Outcome of the fail-closed litigation property preservation gate."""

    eligible: bool
    reason: str = ""
    warnings: tuple = ()
    known_monetary_base: Optional[Decimal] = None


def _positive_decimal_or_none(raw_text) -> Optional[Decimal]:
    try:
        val = parse_decimal(raw_text, "金额")
    except CalculationError:
        return None
    if val is None or not val.is_finite() or val <= 0 or val > MAX_MONETARY_OPERAND:
        return None
    return val


def extract_known_monetary_base(model) -> tuple[Optional[Decimal], bool, str]:
    """Return ``(known_base, has_monetary_claim, blocked_stage_reason)`` without mutating *model*."""
    if isinstance(model, LaborCaseModel):
        if model.labor_procedure == PROCEDURE_NOT_APPLIED:
            return (
                None,
                False,
                "当前处于“尚未申请劳动仲裁”阶段，将导出《劳动仲裁申请书》；"
                "《财产保全申请书（诉讼中）》须随民事起诉状一并向受诉法院提交，劳动仲裁前阶段暂不支持生成。",
            )
        base_parts = []
        salary = _positive_decimal_or_none(model.monthly_salary)
        if salary is not None:
            try:
                months, _is_partial = model.resolve_unpaid_month_count()
                if months and months > 0:
                    unpaid = quantize_money(salary * Decimal(months))
                    if unpaid > 0:
                        base_parts.append(unpaid)
            except CalculationError:
                pass
        for field_val in (
            model.overtime_pay,
            model.double_wage_amount,
            model.severance_amount,
            model.annual_leave_amount,
        ):
            parsed = _positive_decimal_or_none(field_val)
            if parsed is not None:
                base_parts.append(parsed)
        known = sum(base_parts, Decimal("0.00")) if base_parts else None
        if known is not None and known <= 0:
            known = None
        return known, (known is not None) or bool(model.extra_claims), ""

    if isinstance(model, ChildSupportCaseModel):
        if model.claim_mode == CLAIM_MODE_INCREASE and not model.extra_claims:
            return None, False, ""
        base = build_court_fee_hint(model).base_amount
        return base, (base is not None) or bool(model.extra_claims), ""

    if isinstance(model, ContractCaseModel) and model.contract_role == CONTRACT_ROLE_BUYER:
        selected = parse_buyer_claims(model.buyer_claims)
        has_money_choice = bool(
            {BUYER_CLAIM_REFUND, BUYER_CLAIM_PRICE_REDUCTION, BUYER_CLAIM_PENALTY} & set(selected)
        )
        if not has_money_choice and not model.extra_claims:
            return None, False, ""
        base = build_court_fee_hint(model).base_amount
        return base, True, ""

    if isinstance(model, RentalCaseModel) and model.rental_role == RENTAL_ROLE_LESSEE:
        selected = parse_lessee_claims(model.lessee_claims)
        has_money_choice = bool({LESSEE_CLAIM_DEPOSIT, LESSEE_CLAIM_PREPAID} & set(selected))
        if not has_money_choice and not model.extra_claims:
            return None, False, ""
        base = build_court_fee_hint(model).base_amount
        return base, True, ""

    if isinstance(model, DivorceCaseModel):
        has_money = bool(
            (model.asset_description or "").strip()
            or (model.support_monthly or "").strip()
            or model.extra_claims
        )
        return None, has_money, ""

    base = build_court_fee_hint(model).base_amount
    return base, (base is not None) or bool(model.extra_claims), ""


def resolve_target_defendants(model, target_indices) -> tuple[list, Optional[str]]:
    """Validate and resolve target defendant indices against ``model.party_manager.defendants``."""
    party_manager = getattr(model, "party_manager", None)
    defendants = list(getattr(party_manager, "defendants", ()) or ())
    if not defendants:
        return [], "请先在“当事人信息”步骤填写至少一名被告（被申请人）。"

    raw_list = list(target_indices or [])
    seen = set()
    resolved = []
    for idx in raw_list:
        if isinstance(idx, bool) or not isinstance(idx, int):
            return [], "被保全人选择记录格式无效，请重新勾选被保全被告。"
        if idx < 0 or idx >= len(defendants):
            return [], "所选被保全人超出当前被告列表范围，请重新核对勾选。"
        if idx not in seen:
            seen.add(idx)
            resolved.append(idx)

    if not resolved:
        if len(defendants) == 1:
            return [0], None
        return [], "本案存在多名被告，请至少勾选 1 名被保全人（被申请人）。"
    return resolved, None


def _statutory_exemption_allowed(model) -> bool:
    if isinstance(model, ChildSupportCaseModel) and model.claim_mode != CLAIM_MODE_INCREASE:
        return True
    if isinstance(model, LaborCaseModel) and model.labor_procedure != PROCEDURE_NOT_APPLIED:
        return True
    return False


def evaluate_preservation_eligibility(model, preservation=None) -> PreservationEligibility:
    """Fail-closed gate (PR0–PR5) for litigation-stage property preservation."""
    if isinstance(preservation, dict):
        config = PreservationApplication.from_dict(preservation)
    elif preservation is None:
        raw_attr = getattr(model, "preservation", None)
        config = (
            raw_attr
            if isinstance(raw_attr, PreservationApplication)
            else PreservationApplication.from_dict(raw_attr)
        )
    else:
        config = preservation

    if config is None or not config.enabled:
        return PreservationEligibility(eligible=True)

    # PR0: Procedural stage, monetary claim & court name
    known_base, has_monetary_claim, stage_err = extract_known_monetary_base(model)
    if stage_err:
        return PreservationEligibility(
            eligible=False,
            reason=stage_err,
            known_monetary_base=known_base,
        )
    if not has_monetary_claim:
        return PreservationEligibility(
            eligible=False,
            reason="《财产保全申请书（诉讼中）》仅适用于含明确金钱给付诉请的民事起诉案件；"
            "当前案由仅含非金钱诉求，暂不支持生成。",
            known_monetary_base=known_base,
        )
    if not (getattr(model, "court_name", "") or "").strip():
        return PreservationEligibility(
            eligible=False,
            reason="请先在案情页填写受诉人民法院名称，诉讼中财产保全申请书须向同一受诉法院提交。",
            known_monetary_base=known_base,
        )

    # PR1: Amount & Art. 105 scope guard
    raw_amount = (config.amount or "").strip()
    if not raw_amount:
        return PreservationEligibility(
            eligible=False,
            reason="请填写请求财产保全的具体金额（须大于 0）。",
            known_monetary_base=known_base,
        )
    try:
        parsed_amount = parse_decimal(raw_amount, "请求保全金额")
    except CalculationError:
        return PreservationEligibility(
            eligible=False,
            reason="请求保全金额格式无效，请输入有效的正数金额。",
            known_monetary_base=known_base,
        )
    if parsed_amount is None or not parsed_amount.is_finite() or parsed_amount <= 0:
        return PreservationEligibility(
            eligible=False,
            reason="请求保全金额必须大于 0。",
            known_monetary_base=known_base,
        )
    if parsed_amount > MAX_MONETARY_OPERAND:
        return PreservationEligibility(
            eligible=False,
            reason="请求保全金额超出工具支持范围，请核对输入位数。",
            known_monetary_base=known_base,
        )
    if known_base is not None and parsed_amount > known_base:
        if not (config.exceed_explanation or "").strip():
            return PreservationEligibility(
                eligible=False,
                reason="请求保全数额不得超出诉讼请求范围（《民事诉讼法》第105条）；"
                "当前填写保全金额高于已确认固定请求基数，请填写超出部分构成说明"
                "（如截至起诉日暂计利息或违约金）或调减至请求范围内。",
                known_monetary_base=known_base,
            )

    # PR2: Explicit guarantee mode & Art. 9 guard
    mode = config.guarantee_mode
    if mode not in PRESERVATION_GUARANTEE_MODES:
        return PreservationEligibility(
            eligible=False,
            reason="请显式选择财产保全担保方式（不得留空或由系统默认替代）。",
            known_monetary_base=known_base,
        )
    if mode == PRESERVATION_GUARANTEE_INSURANCE and not (config.guarantee_provider or "").strip():
        return PreservationEligibility(
            eligible=False,
            reason="已选择“诉讼财产保全责任保险保单保函”，请填写出具保函的保险机构名称。",
            known_monetary_base=known_base,
        )
    if mode in (
        PRESERVATION_GUARANTEE_CASH,
        PRESERVATION_GUARANTEE_OWN_PROPERTY,
        PRESERVATION_GUARANTEE_THIRD_PARTY,
    ) and not (config.guarantee_detail or "").strip():
        return PreservationEligibility(
            eligible=False,
            reason="请填写与所选担保方式对应的担保物详情、担保人信息或保证金数额说明。",
            known_monetary_base=known_base,
        )
    if mode == PRESERVATION_GUARANTEE_EXEMPTION and not _statutory_exemption_allowed(model):
        return PreservationEligibility(
            eligible=False,
            reason="一般商事、借贷、租赁、买卖及劳务合同纠纷通常须依法提供保全担保（《保全规定》第5、9条），"
            "仅追索抚养费或劳动争议起诉等法定情形可选申请免予担保；请改选保险保函、现金或财产担保。",
            known_monetary_base=known_base,
        )

    # PR3: Dual-path property clues (specific clues vs. Art. 11 network inquiry)
    clues_mode = config.clues_mode
    if clues_mode not in PRESERVATION_CLUES_MODES:
        return PreservationEligibility(
            eligible=False,
            reason="请选择财产线索提供路径（具体财产线索，或说明客观原因申请网络执行查控）。",
            known_monetary_base=known_base,
        )
    if clues_mode == PRESERVATION_CLUES_SPECIFIC:
        clues = list(config.clues or [])
        if not clues:
            return PreservationEligibility(
                eligible=False,
                reason="已选择“提供具体财产线索”，请至少添加 1 条具体财产线索（严禁空泛查封全部财产）。",
                known_monetary_base=known_base,
            )
        if len(clues) > MAX_PRESERVATION_CLUES:
            return PreservationEligibility(
                eligible=False,
                reason=f"具体财产线索最多支持 {MAX_PRESERVATION_CLUES} 条。",
                known_monetary_base=known_base,
            )
        for idx, row in enumerate(clues, 1):
            c_type = row.get("clue_type", "") if isinstance(row, dict) else ""
            ident = str(row.get("identifier", "") or "").strip() if isinstance(row, dict) else ""
            if c_type not in PRESERVATION_CLUE_TYPES or not ident:
                return PreservationEligibility(
                    eligible=False,
                    reason=f"第 {idx} 条财产线索缺少财产类别或明确识别信息（如开户行/账号、不动产坐落、车牌号）。",
                    known_monetary_base=known_base,
                )
    elif clues_mode == PRESERVATION_CLUES_NETWORK:
        if not (config.network_inquiry_reason or "").strip():
            return PreservationEligibility(
                eligible=False,
                reason="已选择申请网络执行查控（《保全规定》第11条），请填写客观无法掌握具体财产线索的原因说明。",
                known_monetary_base=known_base,
            )

    # PR4: Target defendant resolution & general guarantor warning
    resolved_indices, target_err = resolve_target_defendants(model, config.target_defendant_indices)
    if target_err:
        return PreservationEligibility(
            eligible=False,
            reason=target_err,
            known_monetary_base=known_base,
        )

    warnings = []
    if isinstance(model, LoanCaseModel) and model.guarantor_mode == LOAN_GUARANTOR_PRESENT:
        guarantor_rows = list(getattr(model, "guarantor_rows", ()) or ())
        for idx in resolved_indices:
            if 0 <= idx < len(guarantor_rows):
                row = guarantor_rows[idx]
                if bool(row.get("is_guarantor")) and row.get("guarantee_type") == GUARANTEE_TYPE_GENERAL:
                    defendants = list(model.party_manager.defendants)
                    name = (getattr(defendants[idx], "name", "") or f"被告{idx + 1}").strip()
                    warnings.append(
                        f"风险提示：您勾选的被保全人“{name}”已标记为一般保证人，"
                        "依《民法典》第687条一般保证人在主合同纠纷未经审判或仲裁并就债务人财产依法强制执行仍不能履行债务前享有先诉抗辩权，"
                        "申请对其名下财产采取保全措施前请审慎核对。"
                    )

    # PR5: Urgency facts & Art. 108 error liability acknowledgment
    if not (config.urgency_facts or "").strip():
        return PreservationEligibility(
            eligible=False,
            reason="请填写保全必要性事实与理由（如被申请人可能转移、隐匿财产或可能导致判决难以执行的情形）。",
            known_monetary_base=known_base,
        )
    if config.error_liability_acknowledged is not True:
        return PreservationEligibility(
            eligible=False,
            reason="请勾选确认已阅读《民事诉讼法》第108条关于“申请财产保全有错误的应当赔偿损失”的法律风险提示。",
            known_monetary_base=known_base,
        )

    return PreservationEligibility(
        eligible=True,
        reason="",
        warnings=tuple(warnings),
        known_monetary_base=known_base,
    )


__all__ = [
    "PreservationApplication",
    "PreservationEligibility",
    "default_preservation_dict",
    "evaluate_preservation_eligibility",
    "extract_known_monetary_base",
    "resolve_target_defendants",
]
