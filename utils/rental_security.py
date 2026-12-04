# File: utils/rental_security.py
# Purpose: Fail-closed procedural & role eligibility evaluator for rental cases
#          (supporting both lessor arrears/eviction and lessee deposit/prepaid refund).
# Encoding: UTF-8
"""Fail-closed role and scope evaluator for ``rental`` (租赁合同纠纷).

One pure evaluator (zero Qt imports) drives ``RentalClaimPage`` guidance,
``isComplete()``, and ``MainPresenter.attempt_finish()`` so UI, completeness,
and export gates never diverge.
"""

from dataclasses import dataclass

from models.calculations import CalculationError, MAX_MONETARY_OPERAND, parse_decimal, quantize_money
from models.case_model import (
    RENTAL_LEASE_STATUSES,
    RENTAL_PAYMENT_STATUSES,
    rental_obligation_issue,
)
from models.validation import DateStatus, parse_full_date

RENTAL_ROLE_LESSOR = "lessor"
RENTAL_ROLE_LESSEE = "lessee"
RENTAL_ROLES = (
    RENTAL_ROLE_LESSOR,
    RENTAL_ROLE_LESSEE,
)
RENTAL_ROLE_LABELS = {
    RENTAL_ROLE_LESSOR: "出租人（房东起诉租客欠租／解除／腾退）",
    RENTAL_ROLE_LESSEE: "承租人（租客起诉房东退押金／退预付租金／解除／交房）",
}

LESSEE_CLAIM_DEPOSIT = "deposit_refund"
LESSEE_CLAIM_PREPAID = "prepaid_refund"
LESSEE_CLAIM_TERMINATION = "termination"
LESSEE_CLAIM_DELIVERY = "delivery"
LESSEE_CLAIMS = (
    LESSEE_CLAIM_DEPOSIT,
    LESSEE_CLAIM_PREPAID,
    LESSEE_CLAIM_TERMINATION,
    LESSEE_CLAIM_DELIVERY,
)
LESSEE_CLAIM_LABELS = {
    LESSEE_CLAIM_DEPOSIT: "退还租赁押金（保证金）",
    LESSEE_CLAIM_PREPAID: "退还预付未到期剩余租金",
    LESSEE_CLAIM_TERMINATION: "请求解除／确认解除房屋租赁合同",
    LESSEE_CLAIM_DELIVERY: "请求出租人交付约定房屋（仅限房屋尚未交付且继续履行）",
}

DEPOSIT_REFUND_UNPAID = "unpaid"
DEPOSIT_REFUND_PARTIAL = "partial"
DEPOSIT_REFUND_UNKNOWN = "unknown"
DEPOSIT_REFUND_STATUSES = (
    DEPOSIT_REFUND_UNPAID,
    DEPOSIT_REFUND_PARTIAL,
    DEPOSIT_REFUND_UNKNOWN,
)
DEPOSIT_REFUND_LABELS = {
    DEPOSIT_REFUND_UNPAID: "全额尚未退还",
    DEPOSIT_REFUND_PARTIAL: "已部分退还／存在扣减，尚欠确认余额",
    DEPOSIT_REFUND_UNKNOWN: "退还／扣减明细待对账核实",
}

LESSEE_TERM_EXPIRED = "expired_and_returned"
LESSEE_TERM_MUTUAL = "mutual_or_notified"
LESSEE_TERM_BREACH_REQUEST = "request_termination_breach"
LESSEE_TERM_ACTIVE = "active_continuing"
LESSEE_TERMINATION_BASES = (
    LESSEE_TERM_EXPIRED,
    LESSEE_TERM_MUTUAL,
    LESSEE_TERM_BREACH_REQUEST,
    LESSEE_TERM_ACTIVE,
)
LESSEE_TERMINATION_LABELS = {
    LESSEE_TERM_EXPIRED: "租期届满／双方不再续租",
    LESSEE_TERM_MUTUAL: "双方已协商一致解除或已发出有效书面解除通知",
    LESSEE_TERM_BREACH_REQUEST: "因出租人违约（未交房／严重质量瑕疵／擅自收回等）请求本案解除",
    LESSEE_TERM_ACTIVE: "合同仍在存续期间（仅限催交未交付房屋或核对阶段）",
}


def parse_lessee_claims(raw):
    """Normalize a collection or comma-separated string into ordered claim codes."""
    if not raw:
        return ()
    if isinstance(raw, str):
        items = [part.strip() for part in raw.split(",")]
    else:
        items = [str(part).strip() for part in raw]
    seen = set()
    normalized = []
    for item in items:
        if item in LESSEE_CLAIMS and item not in seen:
            seen.add(item)
            normalized.append(item)
    return tuple(normalized)


@dataclass(frozen=True)
class RentalEligibility:
    """Outcome of the fail-closed rental role & claim eligibility check."""

    eligible: bool
    reason: str = ""
    warning: str = ""
    focus_key: str = ""


def _parse_optional_date(raw_text, label, focus_key):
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
            RentalEligibility(
                False,
                f"{label}格式无法识别，请按 YYYY-MM-DD 填写或使用日历选择。",
                focus_key=focus_key,
            ),
        )
    return parsed.value, None


def _parse_positive_money(raw_text, label, focus_key, *, required_msg=""):
    text = (raw_text or "").strip()
    if not text:
        return None, RentalEligibility(
            False,
            required_msg or f"请填写{label}。",
            focus_key=focus_key,
        )
    try:
        val = parse_decimal(text, label)
    except CalculationError as exc:
        return None, RentalEligibility(False, str(exc), focus_key=focus_key)
    if val is None or val <= 0 or val > MAX_MONETARY_OPERAND:
        return None, RentalEligibility(
            False,
            f"{label}须为大于 0 的有效金额（最多 12 位整数和两位小数）。",
            focus_key=focus_key,
        )
    return quantize_money(val), None


def evaluate_rental_eligibility(
    *,
    rental_role=None,
    property_address="",
    contract_date="",
    lease_start="",
    lease_end="",
    monthly_rent="",
    payment_cycle="",
    # Lessor-specific inputs
    arrears_start="",
    arrears_end="",
    arrears_amount="",
    payment_status=None,
    lease_status=None,
    termination_date="",
    property_returned=None,
    # Lessee-specific inputs
    lessee_claims=(),
    deposit_paid=None,
    deposit_amount="",
    deposit_pay_date="",
    deposit_refund_status=None,
    deposit_deduction_note="",
    deposit_refund_amount="",
    prepaid_period="",
    prepaid_refund_amount="",
    premises_delivered=None,
    delivery_date="",
    undelivered_reason="",
    premises_returned=None,
    lessee_termination_basis=None,
    lessee_termination_reason="",
    # Shared multi-defendant & destination
    defendant_obligation_rows=(),
    defendant_obligations="",
    court_name="",
    require_required_fields=True,
    require_court=False,
):
    """Evaluate rental contract eligibility (RG0-RG5) fail-closed."""
    # RG0: Plaintiff role must be explicitly chosen.
    if rental_role not in RENTAL_ROLES:
        return RentalEligibility(
            False,
            "请先选择原告身份：出租人（房东）或承租人（租客）。未确认身份前不生成文书。",
            focus_key="rental_role",
        )

    # Validate shared dates & basic lease contract facts.
    c_date, err = _parse_optional_date(contract_date, "合同签订日期", "contract_date")
    if err:
        return err
    l_start, err = _parse_optional_date(lease_start, "租赁起始日期", "lease_start")
    if err:
        return err
    l_end, err = _parse_optional_date(lease_end, "租赁到期日期", "lease_end")
    if err:
        return err
    if l_start is not None and l_end is not None and l_end < l_start:
        return RentalEligibility(
            False,
            "租赁到期日期早于起始日期，请核对。",
            focus_key="lease_end",
        )

    # RG1: Existing lessor pathway (kept compatible with existing checks).
    if rental_role == RENTAL_ROLE_LESSOR:
        a_start, err = _parse_optional_date(arrears_start, "欠租起始日期", "arrears_start")
        if err:
            return err
        a_end, err = _parse_optional_date(arrears_end, "欠租截止日期", "arrears_end")
        if err:
            return err
        if a_start is not None and a_end is not None and a_end < a_start:
            return RentalEligibility(
                False,
                "欠租截止日期早于起始日期，请核对。",
                focus_key="arrears_end",
            )

        if payment_status not in RENTAL_PAYMENT_STATUSES:
            return RentalEligibility(False, "请选择租金支付情况。", focus_key="payment_status")

        if lease_status not in RENTAL_LEASE_STATUSES:
            return RentalEligibility(False, "请选择合同状态。", focus_key="lease_status")

        if lease_status == "terminated":
            if not (termination_date or "").strip():
                return RentalEligibility(
                    False,
                    "选择“已解除”时，请填写解除日期。",
                    focus_key="termination_date",
                )
            _, err = _parse_optional_date(termination_date, "解除日期", "termination_date")
            if err:
                return err

        if require_required_fields:
            for text, label, fkey in (
                (property_address, "房屋地址", "property_address"),
                (contract_date, "合同签订日期", "contract_date"),
                (lease_start, "租赁起始日期", "lease_start"),
                (lease_end, "租赁到期日期", "lease_end"),
                (monthly_rent, "月租金(元/月)", "monthly_rent"),
                (payment_cycle, "租金支付方式", "payment_cycle"),
                (arrears_start, "欠租起始日期", "arrears_start"),
                (arrears_end, "欠租截止日期", "arrears_end"),
                (arrears_amount, "欠租金额(元)", "arrears_amount"),
            ):
                if not (text or "").strip():
                    return RentalEligibility(False, f"请填写{label}。", focus_key=fkey)

        msg, idx, key = rental_obligation_issue(
            defendant_obligation_rows, defendant_obligations
        )
        if msg:
            fkey = f"obligation:{idx}:{key}" if idx is not None else "defendant_obligations"
            return RentalEligibility(False, msg, focus_key=fkey)

        if require_court and not (court_name or "").strip():
            return RentalEligibility(
                False,
                "请填写建议管辖法院（民事起诉状需要载明受诉法院）。",
                focus_key="court_name",
            )
        return RentalEligibility(True)

    # RG2-RG5: Lessee pathway.
    claims = parse_lessee_claims(lessee_claims)
    if not claims:
        return RentalEligibility(
            False,
            "请至少勾选一项承租人诉求（退还押金、退还预付租金、解除合同或交付房屋）。",
            focus_key="lessee_claims",
        )

    _, err = _parse_optional_date(deposit_pay_date, "押金支付日期", "deposit_pay_date")
    if err:
        return err
    _, err = _parse_optional_date(delivery_date, "实际交付日期", "delivery_date")
    if err:
        return err
    _, err = _parse_optional_date(termination_date, "解除/退租日期", "termination_date")
    if err:
        return err

    if premises_delivered is True and LESSEE_CLAIM_DELIVERY in claims:
        return RentalEligibility(
            False,
            "您已确认出租人已交付房屋，不能同时主张“请求出租人交付约定房屋”。",
            focus_key="lessee_claims",
        )

    if LESSEE_CLAIM_DELIVERY in claims and any(
        c in claims for c in (LESSEE_CLAIM_DEPOSIT, LESSEE_CLAIM_PREPAID, LESSEE_CLAIM_TERMINATION)
    ):
        return RentalEligibility(
            False,
            "“请求交付房屋继续履行”与“解除合同／退房退还押金及预付租金”属于相互排斥的救济路径，请核对后分开选择。",
            focus_key="lessee_claims",
        )

    if LESSEE_CLAIM_DELIVERY in claims:
        if premises_delivered is not False:
            return RentalEligibility(
                False,
                "仅在确认出租人尚未交付房屋时，方可主张“请求出租人交付约定房屋”。",
                focus_key="premises_delivered",
            )
        if lessee_termination_basis != LESSEE_TERM_ACTIVE:
            return RentalEligibility(
                False,
                "请求交付房屋继续履行时，合同状态应选择“合同仍在存续期间”。",
                focus_key="lessee_termination_basis",
            )

    if lessee_termination_basis not in LESSEE_TERMINATION_BASES:
        return RentalEligibility(
            False,
            "请先确认当前租赁合同终止／解除状态，以便核对退押金、退预付租金或解约条件。",
            focus_key="lessee_termination_basis",
        )

    if lessee_termination_basis == LESSEE_TERM_MUTUAL and not (termination_date or "").strip():
        return RentalEligibility(
            False,
            "选择“已协商解除或已发出书面解除通知”时，请填写解除／退租日期。",
            focus_key="termination_date",
        )

    if LESSEE_CLAIM_TERMINATION in claims:
        if lessee_termination_basis not in (LESSEE_TERM_MUTUAL, LESSEE_TERM_BREACH_REQUEST):
            return RentalEligibility(
                False,
                "勾选“请求解除／确认解除合同”时，合同状态须为“已协商/通知解除”或“因出租人违约请求本案解除”。",
                focus_key="lessee_termination_basis",
            )
        if not (lessee_termination_reason or "").strip():
            return RentalEligibility(
                False,
                "请具体说明解除合同或出租人违约的事由与依据。",
                focus_key="lessee_termination_reason",
            )

    if LESSEE_CLAIM_DEPOSIT in claims:
        if deposit_paid is not True:
            return RentalEligibility(
                False,
                "主张退还押金时，须先确认承租人已实际支付租赁押金；未支付或未确认时本工具不生成退押金请求。",
                focus_key="deposit_paid",
            )
        dep_total, err = _parse_positive_money(deposit_amount, "原支付押金金额(元)", "deposit_amount")
        if err:
            return err
        if deposit_refund_status not in DEPOSIT_REFUND_STATUSES:
            return RentalEligibility(
                False,
                "请选择押金退还与扣减情况。",
                focus_key="deposit_refund_status",
            )
        if deposit_refund_status == DEPOSIT_REFUND_PARTIAL and not (deposit_deduction_note or "").strip():
            return RentalEligibility(
                False,
                "选择“已部分退还／存在扣减”时，请说明已退还金额或扣减项目依据。",
                focus_key="deposit_deduction_note",
            )
        dep_balance, err = _parse_positive_money(
            deposit_refund_amount,
            "确认主张退还押金余额(元)",
            "deposit_refund_amount",
        )
        if err:
            return err
        if dep_balance > dep_total:
            return RentalEligibility(
                False,
                "主张退还押金余额不能大于原支付押金总额，请核对后修正。",
                focus_key="deposit_refund_amount",
            )
        if lessee_termination_basis == LESSEE_TERM_ACTIVE:
            return RentalEligibility(
                False,
                "租期仍在正常存续且未请求解除合同时，通常尚不具备退还租赁押金的条件；请先核对合同状态。",
                focus_key="lessee_termination_basis",
            )
        if premises_returned is not True and premises_delivered is not False:
            return RentalEligibility(
                False,
                "主张退还押金须确认房屋已交还出租人（或确认出租人从未交付房屋）；房屋仍在占用且未确认交还时，请先核对交还事实。",
                focus_key="premises_returned",
            )

    if LESSEE_CLAIM_PREPAID in claims:
        if lessee_termination_basis == LESSEE_TERM_ACTIVE:
            return RentalEligibility(
                False,
                "退还预付未到期租金一般以合同已终止、已解除或本案请求解除为前提，请先核对合同状态。",
                focus_key="lessee_termination_basis",
            )
        if premises_returned is not True and premises_delivered is not False:
            return RentalEligibility(
                False,
                "主张退还预付剩余租金须确认房屋已交还（或出租人从未交付房屋）。",
                focus_key="premises_returned",
            )
        if not (prepaid_period or "").strip():
            return RentalEligibility(
                False,
                "请填写预付未到期剩余租金对应的期间或构成说明。",
                focus_key="prepaid_period",
            )
        _, err = _parse_positive_money(
            prepaid_refund_amount,
            "确认主张退还预付租金金额(元)",
            "prepaid_refund_amount",
        )
        if err:
            return err

    msg, idx, key = rental_obligation_issue(
        defendant_obligation_rows, defendant_obligations
    )
    if msg:
        fkey = f"obligation:{idx}:{key}" if idx is not None else "defendant_obligations"
        return RentalEligibility(False, msg, focus_key=fkey)

    if require_required_fields:
        for text, label, fkey in (
            (property_address, "房屋地址", "property_address"),
            (contract_date, "合同签订日期", "contract_date"),
            (lease_start, "租赁起始日期", "lease_start"),
            (lease_end, "租赁到期日期", "lease_end"),
            (monthly_rent, "月租金(元/月)", "monthly_rent"),
            (payment_cycle, "租金支付方式", "payment_cycle"),
        ):
            if not (text or "").strip():
                return RentalEligibility(False, f"请填写{label}。", focus_key=fkey)

    if require_court and not (court_name or "").strip():
        return RentalEligibility(
            False,
            "请填写建议管辖法院（房屋租赁合同纠纷一般由不动产所在地人民法院管辖）。",
            focus_key="court_name",
        )

    return RentalEligibility(
        True,
        warning=(
            "提示：房屋租赁合同纠纷一般由租赁房屋所在地人民法院管辖（《民事诉讼法》第三十四条），"
            "若租赁合同约定有有效仲裁条款应优先核对仲裁管辖；押金扣减与预付租金折算以双方结算及履行凭证为准。"
        ),
    )
