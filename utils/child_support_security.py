# File: utils/child_support_security.py
# Purpose: Fail-closed procedural and scope gate for independent child-support
#          claims (divorced parents, minor child, statutory representative,
#          divorce-agreement arrears without an existing enforcement instrument).
# Encoding: UTF-8
"""Fail-closed eligibility evaluator for ``child_support`` (抚养费纠纷).

One pure evaluator (zero Qt imports, ``today`` injectable) drives the claim
page's immediate guidance, ``isComplete()``, and the presenter's export gate
so the three can never disagree.
"""

import datetime
from dataclasses import dataclass

from models.calculations import (
    CalculationError,
    MAX_MONETARY_OPERAND,
    parse_decimal,
    quantize_money,
)
from models.validation import DateStatus, parse_full_date

ENFORCEMENT_DIVORCE_AGREEMENT = "divorce_registry_agreement"
ENFORCEMENT_COURT_DOCUMENT = "court_judgment_or_mediation"
ENFORCEMENT_NOTARIZED_DOCUMENT = "notarized_enforceable"
ENFORCEMENT_UNCERTAIN = "uncertain"

ENFORCEMENT_BASIS_TYPES = (
    ENFORCEMENT_DIVORCE_AGREEMENT,
    ENFORCEMENT_COURT_DOCUMENT,
    ENFORCEMENT_NOTARIZED_DOCUMENT,
    ENFORCEMENT_UNCERTAIN,
)

ENFORCEMENT_BASIS_LABELS = {
    ENFORCEMENT_DIVORCE_AGREEMENT: "仅持有民政局离婚证及备案离婚协议（无法院裁判/调解或公证执行文书）",
    ENFORCEMENT_COURT_DOCUMENT: "已有法院民事判决书或民事调解书",
    ENFORCEMENT_NOTARIZED_DOCUMENT: "已有赋予强制执行效力的公证债权文书",
    ENFORCEMENT_UNCERTAIN: "不确定是否已有上述生效执行文书",
}


@dataclass(frozen=True)
class ChildSupportEligibility:
    """Outcome of the fail-closed scope & eligibility evaluation."""

    eligible: bool
    reason: str = ""
    warning: str = ""

    def __bool__(self):
        return self.eligible


def _validate_positive_amount(raw_text, label):
    """Return ``(decimal_or_none, error_message)`` for a positive 2-dp money value."""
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


def _validate_payment_rows(payment_rows, today):
    """Validate optional partial-payment rows without silently discarding bad input."""
    for index, row in enumerate(payment_rows or (), 1):
        if not isinstance(row, dict):
            return f"第 {index} 条实付记录格式无效。"
        date_text = str(row.get("date", "") or "").strip()
        amount_text = str(row.get("amount", "") or "").strip()
        method_text = str(row.get("method", "") or "").strip()
        note_text = str(row.get("note", "") or "").strip()
        if not any((date_text, amount_text, method_text, note_text)):
            continue
        parsed_date = parse_full_date(date_text)
        if parsed_date.status == DateStatus.EMPTY:
            return f"请填写第 {index} 条实付记录的付款日期。"
        if parsed_date.status != DateStatus.VALID or parsed_date.value is None:
            return f"第 {index} 条实付记录的付款日期格式无效（建议 YYYY-MM-DD）。"
        if parsed_date.value > today:
            return f"第 {index} 条实付记录的付款日期晚于今天，请核对。"
        _, amount_error = _validate_positive_amount(amount_text, f"第 {index} 条实付记录金额")
        if amount_error:
            return amount_error
    return ""


def evaluate_child_support_eligibility(
    *,
    divorce_registered=None,
    divorce_reg_date="",
    enforcement_basis=None,
    plaintiff_count=1,
    plaintiff_is_company=False,
    plaintiff_birth_date="",
    rep_name="",
    rep_relation="",
    rep_qualification="",
    rep_confirmed=False,
    agreed_payment_rule="",
    arrears_period="",
    payment_rows=(),
    confirmed_balance="",
    court_name="",
    require_court=False,
    today=None,
):
    """Evaluate gates G1–G5 fail-closed for the independent child-support claim."""
    if today is None:
        today = datetime.date.today()

    # G1: Divorce registration precondition (婚姻家庭编司法解释（一）第69条).
    if divorce_registered is not True:
        return ChildSupportEligibility(
            False,
            "仅在双方已办理离婚登记后，离婚协议中的抚养费约定方发生效力"
            "（参见《婚姻家庭编司法解释（一）》第六十九条）。"
            "请确认双方已办理离婚登记；未办理或未确认时，本工具不生成抚养费起诉状。",
        )
    reg_parsed = parse_full_date(divorce_reg_date)
    if reg_parsed.status == DateStatus.EMPTY:
        return ChildSupportEligibility(False, "请填写离婚登记日期。")
    if reg_parsed.status != DateStatus.VALID or reg_parsed.value is None:
        return ChildSupportEligibility(False, "离婚登记日期格式无法识别，请按 YYYY-MM-DD 填写。")
    if reg_parsed.value > today:
        return ChildSupportEligibility(False, "离婚登记日期晚于今天，请核对后重新填写。")

    # G2: Enforceable-instrument diversion.
    if enforcement_basis in (ENFORCEMENT_COURT_DOCUMENT, ENFORCEMENT_NOTARIZED_DOCUMENT):
        return ChildSupportEligibility(
            False,
            "您已持有可供执行的生效法律文书（法院判决书／调解书或赋予强制执行效力的公证债权文书），"
            "一般应核对向人民法院申请强制执行，而非重复提起协议欠付诉讼。本工具停止生成本路径起诉状。",
        )
    if enforcement_basis != ENFORCEMENT_DIVORCE_AGREEMENT:
        return ChildSupportEligibility(
            False,
            "请先确认并选择文书来源；如不确定是否已有法院判决书、调解书或公证执行文书，"
            "请先核对相关材料后再继续。无法确认时，本工具停止生成起诉状。",
        )

    # G3: Single minor natural-person plaintiff.
    if plaintiff_count != 1 or plaintiff_is_company:
        return ChildSupportEligibility(
            False,
            "首版「抚养费纠纷」仅支持单名未满 18 周岁未成年自然人作为原告；"
            "多名原告或单位主体不在当前模板范围内，请核对当事人页面或另行准备文书。",
        )
    birth_parsed = parse_full_date(plaintiff_birth_date)
    if birth_parsed.status == DateStatus.EMPTY:
        return ChildSupportEligibility(
            False,
            "请在“当事人”页面填写未成年原告的出生日期，以核实其未满 18 周岁。",
        )
    if birth_parsed.status != DateStatus.VALID or birth_parsed.value is None:
        return ChildSupportEligibility(
            False,
            "未成年原告的出生日期格式无效，请在“当事人”页面按 YYYY-MM-DD 修正。",
        )
    birthday = birth_parsed.value
    if birthday > today:
        return ChildSupportEligibility(False, "未成年原告的出生日期晚于今天，请核对后修正。")
    age = today.year - birthday.year - ((today.month, today.day) < (birthday.month, birthday.day))
    if age >= 18:
        return ChildSupportEligibility(
            False,
            "原告已年满 18 周岁，不属于首版「抚养费纠纷」支持的未成年子女范围；"
            "请另行准备文书或咨询法律专业人士。",
        )

    # G4: Confirmed statutory representative bound to minor plaintiff (民诉法第60条).
    if not str(rep_name or "").strip():
        return ChildSupportEligibility(False, "请填写法定代理人姓名。")
    if not str(rep_relation or "").strip():
        return ChildSupportEligibility(False, "请填写法定代理人与未成年原告的关系（如母亲／父亲）。")
    if not str(rep_qualification or "").strip():
        return ChildSupportEligibility(
            False,
            "请填写法定代理资格依据（如离婚协议约定由其直接抚养／法定监护人）。",
        )
    if rep_confirmed is not True:
        return ChildSupportEligibility(
            False,
            "未成年原告依法应由法定代理人代为诉讼（《民事诉讼法》第六十条）；"
            "请勾选确认上述法定代理人具备代理资格后再继续。",
        )

    # G5: Divorce-agreement terms, arrears period, payment ledger, and positive balance.
    if not str(agreed_payment_rule or "").strip():
        return ChildSupportEligibility(False, "请填写离婚协议约定的抚养费标准及支付方式。")
    if not str(arrears_period or "").strip():
        return ChildSupportEligibility(False, "请填写已到期欠付抚养费的起止期间。")
    payment_error = _validate_payment_rows(payment_rows, today)
    if payment_error:
        return ChildSupportEligibility(False, payment_error)
    _, balance_error = _validate_positive_amount(confirmed_balance, "确认已到期未付抚养费余额")
    if balance_error:
        return ChildSupportEligibility(False, balance_error)

    if require_court and not str(court_name or "").strip():
        return ChildSupportEligibility(False, "请填写建议管辖法院。")

    return ChildSupportEligibility(
        True,
        warning=(
            "提醒：本工具生成的抚养费纠纷起诉状为离婚后依据离婚协议追索已到期未付抚养费的可编辑初稿；"
            "请人工核对离婚协议原文、已付记录、剩余欠付金额、法定代理材料及受诉法院管辖。"
        ),
    )
