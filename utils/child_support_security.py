# File: utils/child_support_security.py
# Purpose: Fail-closed procedural and scope gate for independent child-support
#          claims (divorced parents, arrears or standard increase, minor via
#          statutory rep or adult high-school-or-below student in own name).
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

CLAIM_MODE_ARREARS = "arrears"
MAX_MINOR_PLAINTIFFS = 5
CLAIM_MODE_INCREASE = "increase_standard"
CLAIM_MODES = (
    CLAIM_MODE_ARREARS,
    CLAIM_MODE_INCREASE,
)
CLAIM_MODE_LABELS = {
    CLAIM_MODE_ARREARS: "追索离婚后已到期未付抚养费（维持原约定标准）",
    CLAIM_MODE_INCREASE: "请求增加（或原约定不负担后首次确定）离婚后抚养费标准",
}

CAPACITY_MINOR = "minor"
CAPACITY_ADULT_HIGH_SCHOOL = "adult_high_school"
CAPACITY_ADULT_OTHER = "adult_other"
PLAINTIFF_CAPACITIES = (
    CAPACITY_MINOR,
    CAPACITY_ADULT_HIGH_SCHOOL,
    CAPACITY_ADULT_OTHER,
)
#: Stored in draft schema (excludes blocked-only choice CAPACITY_ADULT_OTHER? No:
#: storing it allows draft restore to retain user's selection and warning).
PLAINTIFF_CAPACITY_LABELS = {
    CAPACITY_MINOR: "未满 18 周岁未成年子女（由法定代理人代为起诉）",
    CAPACITY_ADULT_HIGH_SCHOOL: "已满 18 周岁、具备完全行为能力且尚在校接受高中及其以下学历教育（本人起诉）",
    CAPACITY_ADULT_OTHER: "已满 18 周岁且不在高中以下阶段或已独立生活（大学／已工作等）",
}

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

PRIOR_INSTRUMENT_AGREEMENT = "divorce_registry_agreement"
PRIOR_INSTRUMENT_COURT = "court_judgment_or_mediation"
PRIOR_INSTRUMENT_NO_STANDARD = "no_prior_standard_after_divorce"
PRIOR_INSTRUMENT_UNCERTAIN = "uncertain"

PRIOR_INSTRUMENT_TYPES = (
    PRIOR_INSTRUMENT_AGREEMENT,
    PRIOR_INSTRUMENT_COURT,
    PRIOR_INSTRUMENT_NO_STANDARD,
    PRIOR_INSTRUMENT_UNCERTAIN,
)

PRIOR_INSTRUMENT_LABELS = {
    PRIOR_INSTRUMENT_AGREEMENT: "民政局备案离婚协议书（含约定月标准或曾约定互不负担／暂不支付）",
    PRIOR_INSTRUMENT_COURT: "人民法院生效离婚判决书或民事调解书",
    PRIOR_INSTRUMENT_NO_STANDARD: "离婚后原协议／裁判未明确约定抚养费标准",
    PRIOR_INSTRUMENT_UNCERTAIN: "不确定原抚养费依据文书类型",
}

INCREASE_GROUND_LIVING = "insufficient_living"
INCREASE_GROUND_ILLNESS_SCHOOL = "illness_or_school"
INCREASE_GROUND_CUSTODIAN_COST = "custodian_or_cost_change"
INCREASE_GROUND_OTHER = "other_just_cause"

INCREASE_GROUNDS = (
    INCREASE_GROUND_LIVING,
    INCREASE_GROUND_ILLNESS_SCHOOL,
    INCREASE_GROUND_CUSTODIAN_COST,
    INCREASE_GROUND_OTHER,
)

INCREASE_GROUND_LABELS = {
    INCREASE_GROUND_LIVING: "原定抚养费数额不足以维持当地实际生活水平（《解释（一）》第58条第1项）",
    INCREASE_GROUND_ILLNESS_SCHOOL: "因子女患病、上学，实际需要已超过原定数额（《解释（一）》第58条第2项）",
    INCREASE_GROUND_CUSTODIAN_COST: "直接抚养方经济状况显著降低，或子女生活、教育、医疗等必要合理费用显著增加（《解释（二）》第16条）",
    INCREASE_GROUND_OTHER: "有其他应当增加或支付抚养费的正当理由（《解释（一）》第58条第3项）",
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


def _validate_non_negative_amount(raw_text, label, *, required=True):
    """Return ``(decimal_or_none, error_message)`` for a >= 0 2-dp money value."""
    text = "" if raw_text is None else str(raw_text).strip()
    if not text:
        if required:
            return None, f"请填写{label}（如原协议约定暂不负担可填 0）。"
        return None, ""
    try:
        value = parse_decimal(text, label)
    except CalculationError:
        return None, f"{label}格式不正确，请输入非负数字（最多 12 位整数和 2 位小数）。"
    if value is None or value < 0:
        return None, f"{label}不能为负数。"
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


def parse_increase_grounds(value):
    """Normalize *value* (comma-separated string or iterable) into valid ground codes."""
    if value is None:
        return ()
    if isinstance(value, str):
        raw_items = [item.strip() for item in value.split(",") if item.strip()]
    else:
        raw_items = [str(item or "").strip() for item in value if str(item or "").strip()]
    seen = set()
    normalized = []
    for item in raw_items:
        if item in INCREASE_GROUNDS and item not in seen:
            seen.add(item)
            normalized.append(item)
    return tuple(normalized)


def evaluate_child_support_eligibility(
    *,
    claim_mode=CLAIM_MODE_ARREARS,
    plaintiff_capacity=CAPACITY_MINOR,
    divorce_registered=None,
    divorce_reg_date="",
    enforcement_basis=None,
    prior_instrument=None,
    plaintiff_count=1,
    plaintiff_is_company=False,
    plaintiff_birth_date="",
    plaintiff_birth_dates=None,
    adult_hs_enrolled=None,
    adult_independent=None,
    rep_name="",
    rep_relation="",
    rep_qualification="",
    rep_confirmed=False,
    agreed_payment_rule="",
    arrears_period="",
    payment_rows=(),
    confirmed_balance="",
    prior_monthly_amount="",
    proposed_monthly_amount="",
    increase_grounds=(),
    increase_reason_detail="",
    court_name="",
    require_court=False,
    today=None,
):
    """Evaluate gates G0–G5 fail-closed for the independent child-support claim."""
    if today is None:
        today = datetime.date.today()

    # G0: Explicit claim mode & plaintiff capacity classification.
    if claim_mode not in CLAIM_MODES:
        return ChildSupportEligibility(
            False,
            "请先选择诉求类型：追索已到期未付抚养费，或请求增加（确定）抚养费标准。",
        )
    if plaintiff_capacity not in PLAINTIFF_CAPACITIES:
        return ChildSupportEligibility(
            False,
            "请先确认原告年龄与学历状态（未满 18 周岁未成年人，或 18 周岁以上高中及以下在校成年子女）。",
        )
    if plaintiff_capacity == CAPACITY_ADULT_OTHER:
        return ChildSupportEligibility(
            False,
            "依据现行司法解释（《婚姻家庭编司法解释（一）》第四十一条），"
            "成年子女一般仅在“尚在校接受高中及其以下学历教育，或者丧失、部分丧失劳动能力等"
            "非因主观原因而无法维持正常生活”时方可请求抚养费；普通大学本科／大专阶段一般不在范围内。"
            "若子女已成年并能够独立生活，追索此前欠付抚养费依《婚姻家庭编司法解释（二）》第十七条第二款"
            "应由直接抚养子女的一方主张。请核对后另行准备文书或咨询专业人士。",
        )

    # G1: Divorce dissolution precondition (婚姻家庭编司法解释（一）第69条 / 第55条).
    if divorce_registered is not True:
        if claim_mode == CLAIM_MODE_ARREARS:
            msg = (
                "仅在双方已办理离婚登记后，离婚协议中的抚养费约定方发生效力"
                "（参见《婚姻家庭编司法解释（一）》第六十九条）。"
                "请确认双方已办理离婚登记；未办理或未确认时，本工具不生成抚养费起诉状。"
            )
        else:
            msg = (
                "请求增加或确定离婚后抚养费标准，须先行确认父母已办理离婚登记或已有法院生效离婚裁判"
                "（婚内追索抚养费不在本工具支持范围内）。请确认后再继续。"
            )
        return ChildSupportEligibility(False, msg)

    reg_parsed = parse_full_date(divorce_reg_date)
    if reg_parsed.status == DateStatus.EMPTY:
        date_label = "离婚登记日期" if claim_mode == CLAIM_MODE_ARREARS else "离婚登记或离婚裁判生效日期"
        return ChildSupportEligibility(False, f"请填写{date_label}。")
    if reg_parsed.status != DateStatus.VALID or reg_parsed.value is None:
        return ChildSupportEligibility(False, "离婚日期格式无法识别，请按 YYYY-MM-DD 填写。")
    if reg_parsed.value > today:
        return ChildSupportEligibility(False, "离婚日期晚于今天，请核对后重新填写。")

    # G2: Mode-specific prior instrument & enforcement gate.
    if claim_mode == CLAIM_MODE_ARREARS:
        if enforcement_basis in (ENFORCEMENT_COURT_DOCUMENT, ENFORCEMENT_NOTARIZED_DOCUMENT):
            return ChildSupportEligibility(
                False,
                "您已持有可供执行的生效法律文书（法院判决书／调解书或赋予强制执行效力的公证债权文书），"
                "追索已确定标准的到期欠款一般应核对向人民法院申请强制执行，而非重复提起欠付诉讼。"
                "如拟主张增加原定抚养费标准，请切换上方的诉求类型；否则本工具停止生成起诉状。",
            )
        if enforcement_basis != ENFORCEMENT_DIVORCE_AGREEMENT:
            return ChildSupportEligibility(
                False,
                "请先确认并选择文书来源；如不确定是否已有法院判决书、调解书或公证执行文书，"
                "请先核对相关材料后再继续。无法确认时，本工具停止生成起诉状。",
            )
    else:
        if prior_instrument not in (
            PRIOR_INSTRUMENT_AGREEMENT,
            PRIOR_INSTRUMENT_COURT,
            PRIOR_INSTRUMENT_NO_STANDARD,
        ):
            return ChildSupportEligibility(
                False,
                "请先明确原抚养费标准来源（离婚协议、法院判决／调解书或原未明确约定）；"
                "无法确认时请先核对已有离婚材料。",
            )

    # G3: Natural-person plaintiff(s) & capacity / education / independence checks.
    if plaintiff_is_company:
        return ChildSupportEligibility(
            False,
            "当前「抚养费纠纷」仅支持自然人子女作为原告；单位主体不在当前模板范围内，请核对当事人页面或另行准备文书。",
        )

    if plaintiff_capacity == CAPACITY_MINOR:
        if plaintiff_count < 1 or plaintiff_count > MAX_MINOR_PLAINTIFFS:
            return ChildSupportEligibility(
                False,
                f"当前「抚养费纠纷」最多支持 {MAX_MINOR_PLAINTIFFS} 名由同一法定代理人直接抚养的未成年子女合并起诉；"
                "请核对当事人页面的原告数量或分案起诉。",
            )
        if plaintiff_birth_dates is not None:
            birth_list = [str(d or "").strip() for d in plaintiff_birth_dates]
        elif plaintiff_count == 1:
            birth_list = [str(plaintiff_birth_date or "").strip()]
        else:
            birth_list = []

        if len(birth_list) != plaintiff_count:
            return ChildSupportEligibility(
                False,
                "请确保每名未成年原告均已在“当事人”页面填写出生日期。",
            )

        for idx, raw_birth in enumerate(birth_list, 1):
            who = "原告" if plaintiff_count == 1 else f"第 {idx} 名原告"
            birth_parsed = parse_full_date(raw_birth)
            if birth_parsed.status == DateStatus.EMPTY:
                return ChildSupportEligibility(
                    False,
                    f"请在“当事人”页面填写{who}的出生日期，以核实其年龄与诉讼行为能力。",
                )
            if birth_parsed.status != DateStatus.VALID or birth_parsed.value is None:
                return ChildSupportEligibility(
                    False,
                    f"{who}的出生日期格式无效，请在“当事人”页面按 YYYY-MM-DD 修正。",
                )
            birthday = birth_parsed.value
            if birthday > today:
                return ChildSupportEligibility(False, f"{who}的出生日期晚于今天，请核对后修正。")
            age = today.year - birthday.year - ((today.month, today.day) < (birthday.month, birthday.day))
            if age >= 18:
                if plaintiff_count == 1:
                    return ChildSupportEligibility(
                        False,
                        "原告按出生日期已年满 18 周岁，不再属于未满 18 周岁未成年人；"
                        "如系尚在校接受高中及其以下学历教育的成年子女，请在上方切换原告状态为“本人起诉”。",
                    )
                return ChildSupportEligibility(
                    False,
                    f"第 {idx} 名原告按出生日期已年满 18 周岁。多名子女合并起诉仅支持全部未满 18 周岁且由同一法定代理人代诉的未成年子女；"
                    "已满 18 周岁的高中在校生须由本人另行单独起诉（《民事诉讼法》第六十条）。",
                )

        # G4 (minor): Confirmed statutory representative bound to minor plaintiff(s) (民诉法第60条).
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
    else:
        # C3-B: Adult high-school-or-below student suing in own name without statutory rep.
        if plaintiff_count != 1:
            return ChildSupportEligibility(
                False,
                "已满 18 周岁、尚在校接受高中及其以下学历教育的原告须由本人单独起诉（《民事诉讼法》第六十条），"
                "不支持与其他成年子女或未成年弟妹合并在同案起诉，请调整当事人页面原告人数或分案提交。",
            )
        birth_parsed = parse_full_date(plaintiff_birth_date)
        if birth_parsed.status == DateStatus.EMPTY:
            return ChildSupportEligibility(
                False,
                "请在“当事人”页面填写原告的出生日期，以核实其年龄与诉讼行为能力。",
            )
        if birth_parsed.status != DateStatus.VALID or birth_parsed.value is None:
            return ChildSupportEligibility(
                False,
                "原告的出生日期格式无效，请在“当事人”页面按 YYYY-MM-DD 修正。",
            )
        birthday = birth_parsed.value
        if birthday > today:
            return ChildSupportEligibility(False, "原告的出生日期晚于今天，请核对后修正。")
        age = today.year - birthday.year - ((today.month, today.day) < (birthday.month, birthday.day))
        if age < 18:
            return ChildSupportEligibility(
                False,
                "原告未满 18 周岁，请将上方原告状态切回“未满 18 周岁未成年子女”，并填写法定代理人信息。",
            )
        if adult_hs_enrolled is False:
            return ChildSupportEligibility(
                False,
                "仅尚在校接受高中及其以下学历教育的成年子女符合《婚姻家庭编司法解释（一）》第四十一条情形；"
                "普通大学本科、大专或已离校成年子女不在本路径支持范围内（若协议明确约定另当别论，请另行准备文书）。",
            )
        if adult_hs_enrolled is not True:
            return ChildSupportEligibility(
                False,
                "请确认原告是否仍尚在校接受高中及其以下学历教育（如普通高中、中职等）。",
            )
        if adult_independent is True:
            return ChildSupportEligibility(
                False,
                "依《婚姻家庭编司法解释（二）》第十七条第二款规定，子女已成年并能够独立生活的，"
                "追索此前欠付抚养费一般应由直接抚养子女的一方作为原告主张，本路径停止生成起诉状。",
            )
        if adult_independent is not False:
            return ChildSupportEligibility(
                False,
                "请确认原告是否已能够独立生活；仅尚未能独立生活时方可按本路径提起请求。",
            )
        if rep_confirmed:
            return ChildSupportEligibility(
                False,
                "年满 18 周岁且具备完全民事行为能力的原告应由本人亲自起诉（《民事诉讼法》第六十条），"
                "不能由父母以“法定代理人”身份代为起诉或代签；如需父母协助出庭，请在“当事人”页面作为委托诉讼代理人填写。",
            )

    # G5: Mode-specific claim terms, amounts, and statutory grounds.
    if claim_mode == CLAIM_MODE_ARREARS:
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
        warning_msg = (
            "提醒：本工具生成的抚养费纠纷起诉状为离婚后依据离婚协议追索已到期未付抚养费的可编辑初稿；"
            "请人工核对离婚协议原文、已付记录、剩余欠付金额、原告资格及受诉法院管辖。"
        )
    else:
        prior_required = prior_instrument in (
            PRIOR_INSTRUMENT_AGREEMENT,
            PRIOR_INSTRUMENT_COURT,
        )
        prior_val, prior_error = _validate_non_negative_amount(
            prior_monthly_amount,
            "原定月抚养费标准（元）",
            required=prior_required,
        )
        if prior_error:
            return ChildSupportEligibility(False, prior_error)
        proposed_val, proposed_error = _validate_positive_amount(
            proposed_monthly_amount,
            "拟主张新月抚养费标准（元）",
        )
        if proposed_error:
            return ChildSupportEligibility(False, proposed_error)
        if prior_val is not None and prior_val > 0 and proposed_val <= prior_val:
            return ChildSupportEligibility(
                False,
                "拟主张的新月抚养费标准须高于原定标准；如系维持原标准追索已到期欠款，请切换为“追索已到期未付抚养费”。",
            )
        valid_grounds = parse_increase_grounds(increase_grounds)
        if not valid_grounds:
            return ChildSupportEligibility(
                False,
                "请至少勾选一项请求增加或给付抚养费的法定事由（《解释（一）》第58条／《解释（二）》第16条）。",
            )
        if not str(increase_reason_detail or "").strip():
            return ChildSupportEligibility(
                False,
                "请具体说明需要增加或给付抚养费的事实理由（如教育、医疗费用支出变化及生活需要情况）。",
            )
        warning_msg = (
            "提醒：本工具生成的抚养费标准调整／给付起诉状仅供整理立案材料参考；"
            "具体月抚养费数额由法院结合子女实际需要、父母双方负担能力及当地实际生活水平综合酌定。"
        )

    if require_court and not str(court_name or "").strip():
        return ChildSupportEligibility(False, "请填写建议管辖法院。")

    return ChildSupportEligibility(True, warning=warning_msg)
