# File: models/case_model.py
# Purpose: Data models for the lawsuit
# Encoding: UTF-8
"""Case models for the six supported categories.

Numeric parsing, money formatting and the reusable calculations live in
:mod:`models.calculations`; full-date parsing and the structured validation
contract live in :mod:`models.validation`. The historical module-level names
(``CalculationError``, ``_to_decimal``, ``_format_money``, ``parse_month_range``)
are re-exported here so existing callers keep working unchanged.
"""

import datetime
import re
from decimal import Decimal, InvalidOperation

from models.calculations import (  # noqa: F401  (compatibility re-exports)
    CalculationError,
    MAX_MONETARY_OPERAND,
    calculate_property_fee,
    format_money as _format_money,
    inclusive_month_count,
    is_whole_month_span,
    parse_decimal as _to_decimal,
    parse_month_range,  # noqa: F401  (compatibility re-export)
    quantize_money,
    validate_month_range_text,
)
from models.validation import DateStatus, parse_full_date


#: Per-party source of the service address shown in the address confirmation
#: form. ``unconfirmed`` is the safe default and never implies the other party
#: confirmed it.
SERVICE_ADDRESS_SOURCES = ("party_confirmed", "third_party_lead", "unconfirmed")
SERVICE_ADDRESS_SOURCE_LABELS = {
    "party_confirmed": "当事人确认",
    "third_party_lead": "他人提供线索",
    "unconfirmed": "未确认",
}


OPTIONAL_PARTY_FIELDS = {
    "id_type": ("证件类型", 50, False),
    "workplace": ("工作单位", 200, False),
    "position": ("职务", 100, False),
    "habitual_residence": ("经常居住地", 500, False),
    "registered_address": ("登记注册地", 500, True),
    "organization_type": ("单位类型", 100, True),
}
AGENT_AUTHORITY_LIMIT = 200


class PartyInfo:
    def __init__(self, name="", id_number="", address="", phone="", is_company=False,
                 legal_representative="", credit_code="", gender="", birth_date="",
                 ethnicity="", occupation="", service_address_source="unconfirmed",
                 *, id_type="", workplace="", position="", habitual_residence="",
                 registered_address="", organization_type=""):
        self.name = name
        self.id_number = id_number
        self.address = address
        self.phone = phone
        self.is_company = is_company
        self.legal_representative = legal_representative
        self.credit_code = credit_code
        # Natural-person detail fields. ``ethnicity`` holds the resolved value
        # (the "其他" free-text choice is resolved upstream by the presenter);
        # the raw combo selection lives only in the UI and the draft payload.
        self.gender = gender
        self.birth_date = birth_date
        self.ethnicity = ethnicity
        self.occupation = occupation
        self.service_address_source = service_address_source
        self.id_type = id_type
        self.workplace = workplace
        self.position = position
        self.habitual_residence = habitual_residence
        self.registered_address = registered_address
        self.organization_type = organization_type

#: Agent role vocabulary shared by the party page combo and the draft schema
#: validation, so the two can never drift apart.
AGENT_TYPES = ("律师", "法律工作者", "近亲属", "工作人员", "公民代理")

#: Rental-contract status vocabulary shared by the claim page, the model and
#: the draft schema; ``None`` means the user has not classified it yet.
RENTAL_LEASE_STATUSES = ("active", "terminated", "request_termination")
RENTAL_LEASE_LABELS = {
    "active": "继续履行",
    "terminated": "已解除",
    "request_termination": "请求解除",
}

#: Rental payment-status vocabulary shared by the claim page, model and draft
#: schema. ``None`` means the user has not classified the payment state.
RENTAL_PAYMENT_STATUSES = ("unpaid", "partial", "unknown")
RENTAL_PAYMENT_LABELS = {
    "unpaid": "未支付任何租金",
    "partial": "已部分支付，尚欠上述金额",
    "unknown": "支付情况未确认",
}

RENTAL_OBLIGATION_TEXT_LIMITS = {
    "capacity": 100,
    "duty": 200,
    "scope": 500,
    "rent_share": 40,
}


def rental_obligation_issue(rows, fallback):
    """Return the first incomplete or invalid entry in a structured breakdown."""
    if not any(any(row.values()) for row in rows):
        if len(rows) > 1 and not fallback.strip():
            return "存在多名被告时，请分别说明每名被告的签约身份和付款义务。", None, None
        return "", None, None
    for index, row in enumerate(rows):
        for key, label in (("capacity", "签约身份"), ("duty", "义务类型")):
            if not row[key]:
                return f"请填写被告{index + 1}的{label}。", index, key
        amount = row["rent_share"]
        if amount:
            try:
                value = _to_decimal(amount)
                if 0 <= value <= MAX_MONETARY_OPERAND and value == quantize_money(value):
                    continue
            except (CalculationError, InvalidOperation):
                pass
            return (
                f"被告{index + 1}的欠租核对金额须为非负金额，最多 12 位整数和两位小数。",
                index, "rent_share",
            )
    return "", None, None


def rental_obligation_total_hint(rows, arrears_amount):
    shares = [row["rent_share"] for row in rows]
    if not any(shares):
        return ""
    if not all(shares):
        return "各被告的欠租核对金额未填齐，暂无法核对合计。"
    if rental_obligation_issue(rows, "")[0]:
        return ""
    try:
        expected = _to_decimal(arrears_amount)
    except CalculationError:
        return ""
    if expected is None:
        return ""
    total = sum(_to_decimal(amount) for amount in shares)
    result = "与欠租总额一致" if total == expected else "与欠租总额不一致，请人工核对"
    return f"各被告的欠租核对金额合计 {_format_money(total)} 元，{result}。"

class AgentInfo:
    """Case-level optional litigation agent standing on the plaintiff's side."""

    def __init__(self, name="", type="", org="", phone="", authority=""):
        self.name = name
        self.type = type
        self.org = org
        self.phone = phone
        self.authority = authority


STATUTORY_REP_TEXT_LIMITS = {
    "name": 100,
    "gender": 10,
    "birth_date": 20,
    "ethnicity": 30,
    "relation": 50,
    "qualification_basis": 200,
    "id_type": 50,
    "id_number": 100,
    "phone": 50,
    "address": 500,
    "service_address_source": 40,
}
STATUTORY_REP_KEYS = tuple(STATUTORY_REP_TEXT_LIMITS) + ("plaintiff_indices", "confirmed")


class StatutoryRepresentativeInfo:
    """Statutory representative bound to one or more minor plaintiffs (Civil Procedure Law Art. 60)."""

    def __init__(
        self,
        plaintiff_index=None,
        name="",
        gender="",
        birth_date="",
        ethnicity="",
        relation="",
        qualification_basis="",
        id_type="",
        id_number="",
        phone="",
        address="",
        service_address_source="unconfirmed",
        confirmed=False,
        *,
        plaintiff_indices=None,
    ):
        if plaintiff_indices is not None:
            normalized = tuple(dict.fromkeys(int(i) for i in plaintiff_indices))
        elif plaintiff_index is not None:
            normalized = (int(plaintiff_index),)
        else:
            normalized = (0,)
        self.plaintiff_indices = normalized or (0,)
        self.name = name
        self.gender = gender
        self.birth_date = birth_date
        self.ethnicity = ethnicity
        self.relation = relation
        self.qualification_basis = qualification_basis
        self.id_type = id_type
        self.id_number = id_number
        self.phone = phone
        self.address = address
        self.service_address_source = service_address_source
        self.confirmed = confirmed

    @property
    def plaintiff_index(self):
        return self.plaintiff_indices[0] if self.plaintiff_indices else 0

class PartyManager:
    def __init__(self):
        self.plaintiffs = [] # List of PartyInfo
        self.defendants = [] # List of PartyInfo
        self.third_parties = [] # List of PartyInfo

    def add_party(self, party_type, data):
        """
        party_type: 0 for plaintiff, 1 for defendant, 2 for third party
        data: PartyInfo instance
        """
        if party_type == 0:
            self.plaintiffs.append(data)
        elif party_type == 2:
            self.third_parties.append(data)
        else:
            self.defendants.append(data)

class EvidenceItem:
    def __init__(self, name="", target="", note=""):
        self.name = name
        self.target = target
        self.note = note

class CaseTemplate:
    """Base class for all case types."""
    #: The final claim shared by every current case model. User-supplied
    #: claims are inserted before it so it stays last, as court templates
    #: conventionally place the litigation-cost request at the end.
    LITIGATION_COST_CLAIM = "本案诉讼费由被告承担。"
    LITIGATION_COST_CLAIMS = (LITIGATION_COST_CLAIM, "本案诉讼费由被告方承担。")

    def __init__(self):
        self.case_type_name = "未命名案由"
        self.party_manager = PartyManager()
        self.agent = None # Optional[AgentInfo]
        self.statutory_representatives = [] # List[StatutoryRepresentativeInfo]
        self.court_name = ""
        self.evidences = [] # List of EvidenceItem
        # User-supplied additions. They never replace the generated content;
        # the document writers append them with an explicit label.
        self.extra_claims = []
        self.extra_facts = ""

    def render_claims(self):
        """Return a list of string claims."""
        return []

    def render_facts(self):
        """Return a formatted string of facts and reasons."""
        return ""

    def _normalized_extra_claims(self):
        raw_claims = self.extra_claims
        if isinstance(raw_claims, str):
            raw_claims = raw_claims.splitlines()
        normalized = []
        for raw in raw_claims or []:
            text = str(raw or "").strip().rstrip("；;。")
            if text:
                normalized.append(f"{text}；")
        return normalized

    def all_claims(self):
        """Return generated claims with user-supplied additions.

        Additions are inserted before the final litigation-cost claim; an
        empty addition list leaves the generated claims untouched.
        """
        claims = list(self.render_claims())
        extras = self._normalized_extra_claims()
        if not extras:
            return claims
        if claims and claims[-1] in self.LITIGATION_COST_CLAIMS:
            return claims[:-1] + extras + [claims[-1]]
        return claims + extras

    def all_facts(self):
        """Return generated facts plus the optional user-supplied note."""
        facts = (self.render_facts() or "").strip()
        extra = (self.extra_facts or "").strip()
        if not extra:
            return facts
        if not facts:
            return f"补充说明：{extra}"
        return f"{facts}\n\n补充说明：{extra}"

def loan_repayment_issue(
    has_repayment, repayment_records=None, remaining_principal="", principal_amount=""
):
    """Explain when the loan template cannot represent the repayment state.

    The template never allocates a repayment between principal and interest.
    When repayments exist, the user must supply the outstanding principal and
    at least one dated repayment record; a fully repaid loan cannot produce a
    complaint.
    """
    if has_repayment is False:
        return ""
    if has_repayment is not True:
        return "请先核对并确认是否发生过还款，再生成文书。"

    records = [
        record for record in (repayment_records or [])
        if any(str(record.get(key, "") or "").strip()
               for key in ("date", "amount", "method", "note"))
    ]
    if not records:
        return "已选择“已还款”，请至少填写一条还款记录（日期和金额）。"

    for index, record in enumerate(records, 1):
        date_text = str(record.get("date", "") or "").strip()
        if not date_text:
            return f"第 {index} 条还款记录缺少还款日期。"
        parsed_date = parse_full_date(date_text)
        if parsed_date.status != DateStatus.VALID:
            return f"第 {index} 条还款记录的日期格式无法识别，请使用 YYYY-MM-DD。"
        if parsed_date.value > datetime.date.today():
            return f"第 {index} 条还款记录的日期不能晚于今天。"
        amount_text = str(record.get("amount", "") or "").strip()
        if not amount_text:
            return f"第 {index} 条还款记录缺少还款金额。"
        try:
            amount = _to_decimal(amount_text, "还款金额")
        except CalculationError:
            return f"第 {index} 条还款记录的金额不是有效数字。"
        if amount is None or amount <= 0:
            return f"第 {index} 条还款记录的金额必须大于 0。"

    remaining_text = str(remaining_principal or "").strip()
    if not remaining_text:
        return "已选择“已还款”，请填写剩余未还本金。"
    try:
        remaining = _to_decimal(remaining_text, "剩余未还本金")
    except CalculationError:
        return "剩余未还本金不是有效数字。"
    if remaining is None or remaining <= 0:
        return "剩余未还本金必须大于 0；如已还清，请另行准备结清材料，本工具不生成起诉状。"

    principal_text = str(principal_amount or "").strip()
    if principal_text:
        try:
            principal = _to_decimal(principal_text, "借款本金")
        except CalculationError:
            principal = None
        if principal is not None and remaining > principal:
            return "剩余未还本金不能大于原借款本金，请核对还款金额和余额。"
    return ""


class LoanCaseModel(CaseTemplate):
    def __init__(self):
        super().__init__()
        self.case_type_name = "民间借贷纠纷"

        # Structured fact fields
        self.loan_date = ""
        self.loan_reason = ""
        self.principal_amount = ""
        self.payment_method = ""
        self.interest_rate = ""
        self.interest_start_date = ""
        self.has_iou = None
        self.has_repayment = None
        self.remaining_principal = ""
        self.repayment_records = []
        self.demand_date = ""
        self.demand_method = ""

    def _interest_cutoff_date(self):
        """Cutoff used when temporarily estimating interest until filing."""
        return datetime.date.today()

    def _repayment_issue(self):
        return loan_repayment_issue(
            self.has_repayment,
            self.repayment_records,
            self.remaining_principal,
            self.principal_amount,
        )

    def _outstanding_principal(self):
        return self.remaining_principal if self.has_repayment is True else self.principal_amount

    def _repayment_records_sentence(self):
        """Render user-supplied repayments without allocating them."""
        parts = []
        for index, record in enumerate(self.repayment_records, 1):
            date_text = str(record.get("date", "") or "").strip()
            amount_text = str(record.get("amount", "") or "").strip()
            method = str(record.get("method", "") or "").strip()
            note = str(record.get("note", "") or "").strip()
            try:
                amount = _format_money(_to_decimal(amount_text, "还款金额"))
            except (CalculationError, InvalidOperation):
                amount = amount_text
            sentence = f"{index}. {date_text}，"
            if method:
                sentence += f"通过{method}"
            sentence += f"偿还 {amount} 元"
            if note:
                sentence += f"（{note}）"
            parts.append(sentence + "。")
        return "".join(parts)

    def render_claims(self):
        issue = self._repayment_issue()
        if issue:
            raise ValueError(issue)
        claims = []
        outstanding = self._outstanding_principal()
        principal_label = "剩余借款本金" if self.has_repayment is True else "借款本金"
        claims.append(f"判令被告向原告偿还{principal_label}人民币 {outstanding} 元；")
        if self.interest_rate and self.interest_start_date:
            if self.has_repayment is True:
                # The repayment allocation is user-confirmed, not calculated:
                # never present an automatically reduced interest figure.
                claims.append(
                    f"判令被告向原告支付利息（以剩余未还本金 {outstanding} 元为基数，"
                    f"自 {self.interest_start_date} 起至实际清偿之日止，按年利率 {self.interest_rate}% 计算；"
                    f"因存在还款记录，具体计息基数、期间和金额以双方结算及证据为准，请人工核对）；"
                )
            else:
                try:
                    start = self._parse_date(self.interest_start_date)
                    if start is None:
                        raise CalculationError("利息起算日格式无法识别")
                    cutoff = self._interest_cutoff_date()
                    days = (cutoff - start).days
                    if days <= 0:
                        raise CalculationError("利息起算日晚于或等于暂计截止日")
                    principal = _to_decimal(self.principal_amount, "借款本金")
                    rate = _to_decimal(self.interest_rate, "年利率")
                    if principal is None or rate is None:
                        raise CalculationError("借款本金或年利率为空")
                    if principal < 0 or rate < 0:
                        raise CalculationError("借款本金或年利率为负数")
                    interest = principal * (rate / Decimal("100")) * (Decimal(days) / Decimal("365"))
                    interest_str = _format_money(interest)
                    claims.append(
                        f"判令被告向原告支付利息（以 {self.principal_amount} 元为基数，"
                        f"自 {self.interest_start_date} 起至实际清偿之日止，按年利率 {self.interest_rate}% 计算，"
                        f"暂计至 {cutoff.isoformat()} 为 {interest_str} 元；上述金额为按前述方式测算的参考值，"
                        f"实际金额以清偿日结算为准，利率适用性请人工核对）；"
                    )
                except (CalculationError, InvalidOperation, ValueError):
                    # Keep the claim neutral and editable instead of asserting a
                    # legal ceiling or inventing an amount.
                    claims.append(
                        f"判令被告向原告支付利息（以 {self.principal_amount} 元为基数，"
                        f"自 {self.interest_start_date} 起至实际清偿之日止，按年利率 {self.interest_rate}% 计算，"
                        f"具体金额以实际清偿日结算为准，利率适用性请人工核对）；"
                    )
        claims.append("本案诉讼费由被告承担。")
        return claims

    def render_facts(self):
        issue = self._repayment_issue()
        if issue:
            raise ValueError(issue)
        # The opening is drawn only from supplied facts; no party relationship
        # (such as "friends") is asserted.
        fact_str = (
            f"{self.loan_date}，被告因{self.loan_reason}向原告借款，"
            f"原告通过{self.payment_method}向被告支付借款本金 {self.principal_amount} 元。"
        )

        # The IOU statement is emitted only when the user explicitly confirmed
        # the state; an unconfirmed (``None``) status asserts neither outcome.
        if self.has_iou is True:
            fact_str += "被告出具了借条。"
        elif self.has_iou is False:
            fact_str += "被告未出具借条。"

        if self.interest_rate:
            fact_str += f"双方约定借款年利率为 {self.interest_rate}%。"

        if self.has_repayment is True:
            fact_str += (
                f"被告已偿还部分借款，尚欠剩余本金 {self.remaining_principal} 元。"
                f"还款情况如下：{self._repayment_records_sentence()}"
            )
            if self.demand_date and self.demand_method:
                fact_str += (
                    f"原告于{self.demand_date}通过{self.demand_method}向被告催讨，"
                    f"被告未偿还上述剩余借款。"
                )
            else:
                fact_str += "被告未偿还上述剩余借款。"
        elif self.demand_date and self.demand_method:
            fact_str += f"原告于{self.demand_date}通过{self.demand_method}向被告催讨，被告未偿还借款。"
        else:
            fact_str += "被告未偿还借款。"

        fact_str += "为维护原告合法权益，特诉至贵院，请依法支持原告的诉讼请求。"
        return fact_str

    @staticmethod
    def _parse_date(text):
        """Delegate to the shared full-date validation (never raises)."""
        result = parse_full_date(text)
        return result.value if result.status == DateStatus.VALID else None

class ContractCaseModel(CaseTemplate):
    def __init__(self):
        super().__init__()
        self.case_type_name = "买卖合同纠纷"

        self.contract_date = ""
        self.contract_name = ""
        self.product_name = ""
        self.total_amount = ""
        self.delivery_date = ""
        # Tri-state: None = not confirmed, True = delivered, False = not delivered.
        self.is_delivered = None
        self.is_signed = None
        self.unpaid_amount = ""
        self.penalty_amount = ""
        self.penalty_start_date = ""
        # Explicit user-entered cutoff for the penalty calculation. Kept on the
        # model so the calculation basis cannot drift between UI and document.
        self.penalty_cutoff_date = ""
        # Provenance of penalty_amount: set only while it is the untouched
        # result of an auxiliary calculator run ("daily_5_per_10k" or
        # "lpr_multiple") with unchanged inputs; a manually typed amount
        # carries no calculation basis and no cutoff may be claimed for it.
        self.penalty_calc_method = ""
        self.penalty_calc_cutoff = ""
        self.penalty_calc_standard = ""
        # Legacy placeholder kept for compatibility; never populated or read.
        self.liquidated_damages_formula = ""

    def render_claims(self):
        claims = []
        claims.append(f"判令被告向原告支付货款本金人民币 {self.unpaid_amount} 元；")
        if self.penalty_amount:
            if (self.penalty_calc_method and self.penalty_calc_cutoff
                    and self.penalty_start_date and self.penalty_calc_standard):
                # The description must match the calculator that actually
                # produced the amount: the daily 万五 convention is the tool's
                # own auxiliary standard, while the LPR standard comes from
                # user-entered parameters.
                if self.penalty_calc_method == "daily_5_per_10k":
                    basis_note = "该折算口径为本工具的辅助约定，具体适用请结合合同约定与法律规定人工核对"
                else:
                    basis_note = "上述计算标准由当事人填写，具体适用请结合合同约定与法律规定人工核对"
                claims.append(
                    f"判令被告向原告支付逾期付款违约金（以 {self.unpaid_amount} 元为基数，"
                    f"自 {self.penalty_start_date} 起按 {self.penalty_calc_standard} 计算至实际清偿之日止，"
                    f"暂计至 {self.penalty_calc_cutoff} 为 {self.penalty_amount} 元；{basis_note}）；"
                )
            else:
                # No verified calculation basis: no cutoff date may be asserted.
                claims.append(f"判令被告向原告支付违约金（或逾期付款利息）人民币 {self.penalty_amount} 元；")
        claims.append("本案诉讼费由被告承担。")
        return claims

    def delivery_receipt_conflict(self):
        """True when the explicit delivery/receipt states contradict each other."""
        return self.is_delivered is False and self.is_signed is True

    def render_facts(self):
        fact_str = (
            f"原告与被告于{self.contract_date}签订了《{self.contract_name}》，"
            f"约定被告向原告采购{self.product_name}，总金额为 {self.total_amount} 元。"
        )

        # Delivery is tri-state: assert only what the user explicitly confirmed.
        if self.is_delivered is True:
            fact_str += f"原告已于{self.delivery_date}完成交货。"
        elif self.is_delivered is False:
            fact_str += "原告尚未完成交货。"
        else:
            fact_str += "关于货物是否已经交付，现有材料尚未确认，需人工核对后补充。"

        # Receipt is tri-state as well. A contradiction between the two states is
        # flagged for review instead of silently producing a self-contradictory
        # narrative.
        if self.delivery_receipt_conflict():
            fact_str += "（提示：交货状态与签收状态相互矛盾，请人工核对并修正后再行提交。）"
        elif self.is_signed is True:
            fact_str += "被告已签收。"
        elif self.is_signed is False:
            # Failure to sign is stated without asserting a reason for it.
            fact_str += "被告尚未签收。"
        # None → the receipt assertion is omitted entirely.

        # The complaint must not assert a payment demand (single or repeated)
        # that the user never supplied: the sales-contract inputs establish the
        # contract, delivery, signing status and the outstanding balance only.
        # The unpaid amount is therefore stated on its own, without inventing a
        # demand action.
        amount = (self.unpaid_amount or "").strip()
        if amount:
            fact_str += f"被告至今尚欠货款 {amount} 元未付。"
        else:
            fact_str += "被告尚欠原告货款，具体金额以双方核对及相关证据为准。"
        fact_str += "为维护原告合法权益，特诉至贵院。"
        return fact_str

class RentalCaseModel(CaseTemplate):
    def __init__(self):
        super().__init__()
        self.case_type_name = "租赁合同纠纷"

        self.rental_role = "lessor"
        self.property_address = ""
        self.contract_date = ""
        self.lease_start = ""
        self.lease_end = ""
        self.monthly_rent = ""
        self.payment_cycle = ""
        self.arrears_start = ""
        self.arrears_end = ""
        self.arrears_amount = ""
        self.late_fee = ""
        self.demand_record = ""
        self.payment_status = None
        self.defendant_obligations = ""
        self.defendant_obligation_rows = []
        # ``None`` means the user has not classified the contract status.
        self.lease_status = None
        self.termination_date = ""
        self.property_returned = None
        # Lessee-specific fields (A2)
        self.lessee_claims = ()
        self.deposit_paid = None
        self.deposit_amount = ""
        self.deposit_pay_date = ""
        self.deposit_refund_status = None
        self.deposit_deduction_note = ""
        self.deposit_refund_amount = ""
        self.prepaid_period = ""
        self.prepaid_refund_amount = ""
        self.premises_delivered = None
        self.delivery_date = ""
        self.undelivered_reason = ""
        self.lessee_termination_basis = None
        self.lessee_termination_reason = ""

    @staticmethod
    def _lessee_money_text(raw, field_name):
        text = (raw or "").strip()
        if not text:
            return ""
        try:
            value = _to_decimal(text, field_name)
        except CalculationError:
            return text
        if value is None:
            return text
        return _format_money(value)

    def _multiple_defendants(self):
        """True when more than one named defendant is present in the model."""
        return len(self.party_manager.defendants) > 1

    def _return_claim_allowed(self):
        return (
            self.lease_status in ("terminated", "request_termination")
            and self.property_returned is False
        )

    def _payment_status_sentence(self, subject):
        """Describe the user-confirmed payment state without a blanket default.

        ``None`` and ``unknown`` deliberately fall back to a neutral
        reconciliation sentence.  This is the PF-01 contract: a partial payment
        recorded by the user must never be followed by "至今未支付".
        """
        if self.payment_status == "unpaid":
            return f"{subject}至今未支付。"
        if self.payment_status == "partial":
            return f"{subject}已支付部分租金，尚欠上述金额。"
        return "上述欠租金额及支付情况以双方对账和证据为准。"

    def _defendant_obligation_text(self):
        text = (self.defendant_obligations or "").strip()
        if text and text[-1] not in "。！？.!?":
            text += "。"
        structured = []
        for party, row in zip(self.party_manager.defendants, self.defendant_obligation_rows):
            if not row["capacity"] or not row["duty"]:
                continue
            segments = [f"签约身份：{row['capacity']}", f"义务类型：{row['duty']}"]
            if row["scope"]:
                segments.append(f"义务范围：{row['scope']}")
            if row["rent_share"]:
                segments.append(f"主张承担的欠租份额：{row['rent_share']}元")
            structured.append(f"{party.name}（{'，'.join(segments)}）。")
        if text and structured:
            structured.append(f"补充说明：{text}")
        return "".join(structured) or text

    def render_claims(self):
        if self.rental_role == "lessee":
            return self._render_lessee_claims()
        claims = []
        multiple = self._multiple_defendants()
        if self.lease_status == "request_termination":
            counterpart = "各被告" if multiple else "被告"
            claims.append(
                f"判令解除原告与{counterpart}之间关于{self.property_address}的房屋租赁合同；"
            )

        period = ""
        if self.arrears_start and self.arrears_end:
            period = f"（欠租期间自 {self.arrears_start} 起至 {self.arrears_end} 止）"
        elif self.arrears_start:
            period = f"（自 {self.arrears_start} 起）"
        if multiple:
            claims.append(
                f"判令各被告按照其在租赁合同项下的义务向原告支付欠付租金人民币 "
                f"{self.arrears_amount} 元{period}；"
            )
        else:
            claims.append(
                f"判令被告向原告支付欠付租金人民币 {self.arrears_amount} 元{period}；"
            )

        if self.late_fee:
            if multiple:
                claims.append(
                    f"判令负有付款义务的被告支付违约金（滞纳金）人民币 {self.late_fee} 元；"
                )
            else:
                claims.append(
                    f"判令被告支付违约金（滞纳金）人民币 {self.late_fee} 元；"
                )

        if self._return_claim_allowed():
            if multiple:
                claims.append(
                    f"判令负有返还义务的被告腾退并返还位于{self.property_address}的房屋；"
                )
            else:
                claims.append(
                    f"判令被告腾退并返还位于{self.property_address}的房屋；"
                )

        claims.append(
            "本案诉讼费由被告方承担。" if multiple else "本案诉讼费由被告承担。"
        )
        return claims

    def _render_lessee_claims(self):
        from utils.rental_security import (
            LESSEE_CLAIM_DELIVERY,
            LESSEE_CLAIM_DEPOSIT,
            LESSEE_CLAIM_PREPAID,
            LESSEE_CLAIM_TERMINATION,
            LESSEE_TERM_MUTUAL,
            parse_lessee_claims,
        )

        claims = []
        multiple = self._multiple_defendants()
        counterpart = "各被告" if multiple else "被告"
        payer = "负有返还义务的被告" if multiple else "被告"
        deliverer = "负有交付义务的被告" if multiple else "被告"
        selected = parse_lessee_claims(self.lessee_claims)

        if LESSEE_CLAIM_TERMINATION in selected:
            if self.lessee_termination_basis == LESSEE_TERM_MUTUAL:
                claims.append(
                    f"确认原告与{counterpart}之间关于{self.property_address}的房屋租赁合同已解除；"
                )
            else:
                claims.append(
                    f"判令解除原告与{counterpart}之间关于{self.property_address}的房屋租赁合同；"
                )

        if LESSEE_CLAIM_DELIVERY in selected:
            claims.append(
                f"判令{deliverer}向原告交付位于{self.property_address}的约定房屋；"
            )

        if LESSEE_CLAIM_DEPOSIT in selected:
            dep_str = self._lessee_money_text(self.deposit_refund_amount, "押金退还金额")
            claims.append(
                f"判令{payer}向原告退还租赁押金人民币 {dep_str} 元；"
            )

        if LESSEE_CLAIM_PREPAID in selected:
            pre_str = self._lessee_money_text(self.prepaid_refund_amount, "预付租金退还金额")
            period = (self.prepaid_period or "").strip()
            period_part = f"（{period}）" if period else ""
            claims.append(
                f"判令{payer}向原告退还预付未到期剩余租金人民币 {pre_str} 元{period_part}；"
            )

        claims.append(
            "本案诉讼费由被告方承担。" if multiple else "本案诉讼费由被告承担。"
        )
        return claims

    def _render_lessee_facts(self):
        from utils.rental_security import (
            DEPOSIT_REFUND_PARTIAL,
            DEPOSIT_REFUND_UNPAID,
            LESSEE_CLAIM_DEPOSIT,
            LESSEE_CLAIM_PREPAID,
            LESSEE_TERM_ACTIVE,
            LESSEE_TERM_BREACH_REQUEST,
            LESSEE_TERM_EXPIRED,
            LESSEE_TERM_MUTUAL,
            parse_lessee_claims,
        )

        multiple = self._multiple_defendants()
        subject = "被告方" if multiple else "被告"
        selected = parse_lessee_claims(self.lessee_claims)

        if multiple:
            fact_str = (
                f"原告（承租人）与各被告于{self.contract_date}签订《房屋租赁合同》，"
                f"约定原告承租位于{self.property_address}的房屋，"
                f"租赁期限自{self.lease_start}至{self.lease_end}，"
                f"月租金{self.monthly_rent}元，租金支付方式为{self.payment_cycle}。"
            )
            obligation = self._defendant_obligation_text()
            if obligation:
                fact_str += f"各被告的签约身份及责任承担如下：{obligation}"
            else:
                fact_str += "各被告的具体签约身份及责任承担以租赁合同和证据为准。"
        else:
            fact_str = (
                f"原告（承租人）与被告（出租人）于{self.contract_date}签订《房屋租赁合同》，"
                f"约定原告承租位于{self.property_address}的房屋，"
                f"租赁期限自{self.lease_start}至{self.lease_end}，"
                f"月租金{self.monthly_rent}元，租金支付方式为{self.payment_cycle}。"
            )

        if self.deposit_paid is True:
            dep_total = self._lessee_money_text(self.deposit_amount, "原支付押金金额")
            pay_date = (self.deposit_pay_date or "").strip()
            date_part = f"于{pay_date}" if pay_date else ""
            fact_str += f"合同签订后，原告已{date_part}向{subject}支付租赁押金人民币{dep_total}元。"

        if self.premises_delivered is False:
            reason = (self.undelivered_reason or "").strip().rstrip("。；;")
            reason_part = f"（相关情况：{reason}）" if reason else ""
            fact_str += f"此后，{subject}未按约向原告交付案涉房屋{reason_part}。"
        elif self.premises_delivered is True:
            d_date = (self.delivery_date or "").strip()
            date_part = f"于{d_date}" if d_date else ""
            fact_str += f"案涉房屋已{date_part}交付原告使用。"

        term_reason = (self.lessee_termination_reason or "").strip().rstrip("。；;")
        term_date = (self.termination_date or "").strip()
        if self.lessee_termination_basis == LESSEE_TERM_EXPIRED:
            fact_str += "现租赁期限已届满，双方不再续租。"
        elif self.lessee_termination_basis == LESSEE_TERM_MUTUAL:
            date_part = f"于{term_date}" if term_date else ""
            reason_part = f"（解除原因：{term_reason}）" if term_reason else ""
            fact_str += f"双方租赁合同已{date_part}协商或书面通知解除{reason_part}。"
        elif self.lessee_termination_basis == LESSEE_TERM_BREACH_REQUEST:
            reason_part = f"因{term_reason}，" if term_reason else "因出租人违约，"
            fact_str += f"履行期间，{reason_part}原告依法请求解除双方租赁合同。"
        elif self.lessee_termination_basis == LESSEE_TERM_ACTIVE:
            fact_str += "目前双方租赁合同仍在存续期间。"

        if self.property_returned is True:
            fact_str += f"原告已将案涉房屋交还{subject}。"
        elif self.property_returned is False and self.premises_delivered is True:
            fact_str += "案涉房屋目前尚未办理交还。"

        if LESSEE_CLAIM_DEPOSIT in selected:
            dep_bal = self._lessee_money_text(self.deposit_refund_amount, "押金退还余额")
            if self.deposit_refund_status == DEPOSIT_REFUND_UNPAID:
                fact_str += f"{subject}至今未向原告退还上述押金，尚欠应退押金人民币{dep_bal}元。"
            elif self.deposit_refund_status == DEPOSIT_REFUND_PARTIAL:
                note = (self.deposit_deduction_note or "").strip().rstrip("。；;")
                note_part = f"（已退／扣减情况：{note}）" if note else ""
                fact_str += (
                    f"{subject}已退还部分押金或存在费用扣减{note_part}，"
                    f"扣除后尚欠原告应退押金余额人民币{dep_bal}元（具体以双方对账结算及凭证为准）。"
                )
            else:
                fact_str += (
                    f"关于押金退还及扣减明细以双方对账和证据为准，"
                    f"原告确认主张退还押金人民币{dep_bal}元。"
                )

        if LESSEE_CLAIM_PREPAID in selected:
            pre_bal = self._lessee_money_text(self.prepaid_refund_amount, "预付租金退还金额")
            period = (self.prepaid_period or "").strip()
            period_part = f"对应“{period}”的" if period else ""
            fact_str += (
                f"此外，因合同终止／未能按约履行，{period_part}预付未到期剩余租金人民币{pre_bal}元应由{subject}予以退还"
                "（具体以实际履行天数及双方结算凭证为准）。"
            )

        demand = (self.demand_record or "").strip()
        if demand:
            if demand[-1] not in "。！？.!?":
                demand += "。"
            fact_str += f"原告曾就退还押金／预付租金或履行事宜与{subject}沟通催告，情况如下：{demand}"

        fact_str += "综上，为维护原告合法权益，特诉至贵院，请依法支持原告的诉讼请求。"
        return fact_str

    def render_facts(self):
        if self.rental_role == "lessee":
            return self._render_lessee_facts()
        multiple = self._multiple_defendants()
        if multiple:
            fact_str = (
                f"原告主张与各被告于{self.contract_date}签订《房屋租赁合同》，"
                f"约定原告将位于{self.property_address}的房屋出租，"
                f"租赁期限自{self.lease_start}至{self.lease_end}，"
                f"月租金{self.monthly_rent}元，租金支付方式为{self.payment_cycle}。"
            )
            obligation = self._defendant_obligation_text()
            if obligation:
                fact_str += f"各被告的签约身份及付款义务如下：{obligation}"
            else:
                fact_str += "各被告的具体签约身份及付款义务以租赁合同和证据为准。"
        else:
            fact_str = (
                f"原告与被告于{self.contract_date}签订《房屋租赁合同》，"
                f"约定原告将位于{self.property_address}的房屋出租给被告，"
                f"租赁期限自{self.lease_start}至{self.lease_end}，"
                f"月租金{self.monthly_rent}元，租金支付方式为{self.payment_cycle}。"
            )

        payer = "负有付款义务的被告" if multiple else "被告"
        if self.arrears_start:
            period = f"自{self.arrears_start}起"
            if self.arrears_end:
                period += f"至{self.arrears_end}"
            fact_str += f"{payer}{period}未按约支付租金，尚欠租金{self.arrears_amount}元。"
        else:
            fact_str += f"{payer}尚欠原告租金{self.arrears_amount}元。"

        subject = "被告方" if multiple else "被告"
        demand = (self.demand_record or "").strip()
        if demand:
            if demand[-1] not in "。！？.!?":
                demand += "。"
            fact_str += f"原告曾向{subject}催缴，催缴情况如下：{demand}"
        fact_str += self._payment_status_sentence(subject)

        if self.lease_status == "request_termination":
            fact_str += f"原告因{subject}欠付租金，请求解除双方租赁合同。"
        elif self.lease_status == "terminated":
            if self.termination_date:
                fact_str += f"双方租赁合同已于{self.termination_date}解除。"
            else:
                fact_str += "双方租赁合同已经解除，解除日期尚需人工核对。"
        elif self.lease_status == "active":
            fact_str += "双方租赁合同仍在履行中。"

        if self.lease_status in ("terminated", "request_termination"):
            returner = "负有返还义务的被告" if multiple else "被告"
            if self.property_returned is True:
                fact_str += f"{returner}已腾退并返还房屋。"
            elif self.property_returned is False:
                fact_str += f"{returner}尚未腾退返还房屋。"

        fact_str += "为维护原告合法权益，特诉至贵院。"
        return fact_str


class PropertyCaseModel(CaseTemplate):
    def __init__(self):
        super().__init__()
        self.case_type_name = "物业服务合同纠纷"

        self.property_addr = ""
        self.house_area = ""
        self.fee_rate = ""
        self.period_start = ""
        self.period_end = ""
        self.late_fee_logic = ""
        self.demand_record = ""
        self.total_principal = ""
        self.months = 0
        self.is_partial_billing = False

    def _calc_months_detail(self):
        """Return ``(months, is_partial)`` for the billing period.

        ``is_partial`` is ``True`` when the period does not start on the first
        day and end on the last day of a month, i.e. the whole-calendar-month
        assumption may not hold. Reversed or unparseable periods return
        ``(0, False)``. Dates are parsed by the shared full-date validation in
        :mod:`models.validation`; the month arithmetic comes from the shared
        helpers in :mod:`models.calculations`.
        """
        start_result = parse_full_date(self.period_start)
        end_result = parse_full_date(self.period_end)
        if start_result.status != DateStatus.VALID or end_result.status != DateStatus.VALID:
            return 0, False
        start, end = start_result.value, end_result.value
        if end < start:
            return 0, False
        return inclusive_month_count(start, end), not is_whole_month_span(start, end)

    def _calc_months(self):
        return self._calc_months_detail()[0]

    def _calc_total(self):
        """Delegate to the single authoritative property-fee calculation."""
        return calculate_property_fee(
            self.house_area, self.fee_rate, self.period_start, self.period_end
        ).total

    def _resolved_principal(self):
        """Return the principal string to print without discarding user input."""
        months, partial = self._calc_months_detail()
        self.months = months
        self.is_partial_billing = partial
        computed = self._calc_total() if months else None
        user_total = (self.total_principal or "").strip()
        if user_total:
            # Never silently overwrite a user-entered total.
            return user_total
        if computed is not None:
            self.total_principal = f"{computed}"
            return self.total_principal
        return self.total_principal

    def render_claims(self):
        total_str = self._resolved_principal()

        claims = []
        claims.append(f"判令被告向原告支付自 {self.period_start} 起至 {self.period_end} 止的物业费共计 {total_str} 元；")
        if self.late_fee_logic:
            claims.append(f"判令被告支付违约金（滞纳金）：{self.late_fee_logic}；")
        claims.append("本案诉讼费由被告承担。")
        return claims

    def render_facts(self):
        total_str = self._resolved_principal()

        plaintiff_name = self.party_manager.plaintiffs[0].name if self.party_manager.plaintiffs else ""
        defendant_name = self.party_manager.defendants[0].name if self.party_manager.defendants else ""

        # The current inputs do not establish the existence, signature or
        # content of a property-service contract, nor the defendant's ownership
        # of the unit. These are therefore framed as the plaintiff's claim, and
        # the contract details are explicitly flagged as requiring manual
        # confirmation rather than being asserted as accomplished facts.
        fact_str = (
            f"{plaintiff_name}主张其为涉案小区提供物业服务。原告主张被告{defendant_name}与"
            f"{self.property_addr}（登记建筑面积{self.house_area}平方米）的物业费负担存在相关权利义务关系，"
            f"被告的具体身份（业主、使用人或其他）及相应责任依据需结合物业服务合同、产权资料及其他证据人工核对。"
            f"原告主张，依据物业服务合同，被告应按{self.fee_rate}元/平方米/月的标准缴纳物业管理费"
            f"（合同主体、签订时间、服务期限及具体约定以双方提供的书面合同为准，需人工核对）。"
            f"自{self.period_start}起至{self.period_end}止，原告主张被告欠付物业管理费共计{total_str}元"
            f"（欠费事实、欠费月份及金额以双方核对及缴费记录为准）。"
        )

        if self.is_partial_billing:
            fact_str += "（上述金额按整月计费估算，欠费期间存在不足整月或分段计费的情形，具体金额以双方核对及缴费记录为准。）"

        demand = (self.demand_record or "").strip()
        if demand:
            if demand[-1] not in "。！？.!?":
                demand += "。"
            fact_str += f"原告曾向被告催缴，催缴情况如下：{demand}但被告至今未缴纳。"
        # When no demand record is supplied, no demand frequency ("多次"),
        # bad-faith ("无故") or legal-conclusion ("已构成违约") assertion is
        # fabricated; the demand statement is simply omitted.

        fact_str += "综上，为维护原告合法权益，特提起诉讼，请依法支持原告的诉讼请求。"
        return fact_str

class DivorceCaseModel(CaseTemplate):
    def __init__(self):
        super().__init__()
        self.case_type_name = "离婚析产/抚养费纠纷"

        self.marriage_date = ""
        self.child_name = ""
        self.child_birthday = ""
        self.custody_preference = ""
        self.support_monthly = ""
        self.divorce_reason = ""
        self.separation_start_date = ""
        self.asset_description = ""

    def _custody_phrase(self):
        """Return the custodian wording without a leading "由" or trailing "抚养"."""
        phrase = (self.custody_preference or "").strip().rstrip("。；;，,")
        if phrase.startswith("由"):
            phrase = phrase[1:]
        for suffix in ("直接抚养", "抚养"):
            if phrase.endswith(suffix):
                phrase = phrase[: -len(suffix)]
                break
        return phrase.strip()

    def _custodian(self):
        """Return "原告" / "被告" when the custodian is unambiguous, else ``""``."""
        phrase = self._custody_phrase()
        for role in ("原告", "被告"):
            if phrase == role:
                return role
        return ""

    def render_claims(self):
        claims = []

        # The core divorce request must always be present in an actual
        # divorce complaint.
        claims.append("判令原告与被告离婚；")

        child = self.child_name.strip()
        support = self.support_monthly.strip()
        has_custody = bool(child and self._custody_phrase())

        # When the defendant raises the child, the support amount is what the
        # plaintiff offers to pay; it must never be claimed against the
        # defendant who would be raising the child.
        if has_custody and self._custodian() == "被告" and support:
            claims.append(
                f"判令婚生子女{child}由被告抚养，原告按月支付抚养费人民币{support}元，"
                f"至子女年满18周岁止；"
            )
        else:
            if has_custody:
                claims.append(f"判令婚生子女{child}由{self._custody_phrase()}抚养；")

            # A child-support claim requires an identified child: an amount
            # entered without a child identity is not a supportable claim and
            # must not be turned into one.
            if support and child:
                claims.append(f"判令被告按月支付抚养费人民币{support}元，至子女年满18周岁止；")

        if self.asset_description.strip():
            claims.append(f"判令依法分割夫妻共同财产：{self.asset_description}；")

        claims.append("本案诉讼费由被告承担。")
        return claims

    def render_facts(self):
        fact_str = f"原告与被告于{self.marriage_date}登记结婚。"

        if self.child_name.strip():
            birthday = f"于{self.child_birthday}" if self.child_birthday.strip() else ""
            fact_str += f"婚后{birthday}生育子女，取名{self.child_name}。"

        if self.separation_start_date.strip():
            fact_str += f"双方自{self.separation_start_date}起分居至今。"

        if self.divorce_reason.strip():
            fact_str += f"原告主张的离婚原因：{self.divorce_reason.strip().rstrip('。')}。"

        # When no divorce reason is supplied, no marital-dissension fact (such
        # as "生活琐事产生矛盾") is invented; the reason is simply omitted and
        # the appellant's legal conclusion is stated separately below.

        fact_str += "原告认为，双方感情确已破裂，已无和好可能。"

        child = self.child_name.strip()
        support = self.support_monthly.strip()
        if child and self._custody_phrase():
            custody = self._custody_phrase()
            fact_str += f"关于子女抚养：原告认为由{custody}抚养更有利于子女健康成长。"
            if support:
                if self._custodian() == "被告":
                    fact_str += f"原告愿按月支付抚养费{support}元。"
                else:
                    fact_str += f"被告应按月支付抚养费{support}元。"
        elif child and support:
            fact_str += f"关于子女抚养：被告应按月支付抚养费{support}元。"
        # A support amount without an identified child produces no child-support
        # assertion (the wizard blocks that incomplete combination).

        # Property-division facts depend on the property input, not on support.
        if self.asset_description.strip():
            fact_str += f"关于夫妻共同财产：双方共有财产包括{self.asset_description}，请求依法分割。"

        if self.child_name.strip():
            fact_str += "综上，为维护原告及子女合法权益，特提起诉讼。"
        else:
            fact_str += "综上，为维护原告合法权益，特提起诉讼。"
        return fact_str

class LaborCaseModel(CaseTemplate):
    def __init__(self):
        super().__init__()
        self.case_type_name = "劳动争议"

        self.emp_join_date = ""
        self.emp_term_date = ""
        self.job_title = ""
        self.monthly_salary = ""
        self.unpaid_months = ""
        self.overtime_pay = ""
        # Tri-state: None = 未确认, True = 未签订书面劳动合同, False = 已签订.
        self.is_no_contract = None
        self.social_sec_info = ""
        self.total_unpaid_amount = ""
        self.overtime_hours = ""
        # Procedural classification (vocabulary and eligibility rules live in
        # utils.labor_security; the export gate runs the same evaluator). All
        # classification fields start unconfirmed and are never inferred.
        self.labor_procedure = None
        self.labor_refusal_ground = None
        self.labor_role = None
        self.labor_delay_exception = None
        self.arb_commission = ""
        self.arb_case_no = ""
        self.arb_receipt_date = ""
        self.arb_application_date = ""
        self.arb_acceptance_date = ""

    def resolve_unpaid_month_count(self):
        """Return ``(months, is_partial)`` for the unpaid-salary period.

        Raises :class:`CalculationError` for empty, malformed or reversed input
        instead of returning a misleading zero.
        """
        return parse_month_range(self.unpaid_months)

    def _unpaid_period_result(self):
        """Structured validation of the unpaid-period input (shared contract).

        Consumed by :meth:`_ensure_unpaid_total` so the model's neutral
        fallback branches on the same validation contract the rest of the
        application uses.
        """
        return validate_month_range_text(self.unpaid_months, field="l_unpaid_months")

    def _calc_unpaid_amount(self):
        """Return the unpaid total as a Decimal, or raise ``CalculationError``."""
        salary = _to_decimal(self.monthly_salary, "月工资标准")
        if salary is None:
            raise CalculationError("未填写月工资标准")
        if salary < 0:
            raise CalculationError("月工资标准为负数")
        months, is_partial = self.resolve_unpaid_month_count()
        total = quantize_money(salary * Decimal(months))
        return total, months, is_partial
    def _ensure_unpaid_total(self):
        """Populate ``total_unpaid_amount`` when the inputs are fully specified."""
        if not self._unpaid_period_result().is_valid:
            return None
        try:
            total, months, is_partial = self._calc_unpaid_amount()
        except CalculationError:
            return None
        self.total_unpaid_amount = f"{total}"
        return months, is_partial

    def _render_claims_with(self, applicant, respondent, verb, include_cost):
        """Build the wage claims with the given party labels and verb.

        Arbitration applications use ``申请人`` / ``被申请人`` and ``裁决`` and
        omit the litigation-cost claim (labour arbitration is fee-free under
        Article 53 of the Labour Dispute Mediation and Arbitration Law).
        """
        claims = []
        summary = self._ensure_unpaid_total()
        if summary is not None:
            months, is_partial = summary
            suffix = "（该区间含不完整或推断月份，具体金额请人工核对）" if is_partial else ""
            claims.append(
                f"{verb}{respondent}向{applicant}支付欠付工资共计人民币 "
                f"{self.total_unpaid_amount} 元{suffix}；"
            )
        else:
            # Do not guess an entitlement amount; keep an explicit placeholder.
            claims.append(
                f"{verb}{respondent}向{applicant}支付欠付工资"
                "（具体欠薪月份及金额请依据工资条、银行流水等证据人工确认后填写）；"
            )

        if self.overtime_pay:
            claims.append(
                f"{verb}{respondent}向{applicant}支付加班费人民币 {self.overtime_pay} 元；"
            )

        if self.is_no_contract is True:
            claims.append(
                f"{verb}{respondent}向{applicant}支付未签订书面劳动合同的二倍工资差额；"
            )

        if include_cost:
            claims.append("本案诉讼费由被告承担。")
        return claims

    def render_claims(self):
        return self._render_claims_with("原告", "被告", "判令", True)

    def render_arbitration_claims(self):
        """Return the same substantive requests phrased for arbitration."""
        return self._render_claims_with("申请人", "被申请人", "裁决", False)

    def all_arbitration_claims(self):
        """Generated arbitration requests plus user-supplied additions."""
        return list(self.render_arbitration_claims()) + self._normalized_extra_claims()

    def all_arbitration_facts(self):
        """Generated arbitration facts plus the optional user-supplied note."""
        facts = (self.render_arbitration_facts() or "").strip()
        extra = (self.extra_facts or "").strip()
        if not extra:
            return facts
        if not facts:
            return f"补充说明：{extra}"
        return f"{facts}\n\n补充说明：{extra}"

    def is_arbitration_application(self):
        """True when the selected stage needs an arbitration application."""
        from utils.labor_security import PROCEDURE_NOT_APPLIED

        return self.labor_procedure == PROCEDURE_NOT_APPLIED

    def _arbitration_sentence(self):
        """State the prior arbitration exactly as the user classified it.

        Each supported procedural state produces one sentence asserting only
        the facts the user entered — the actual document type and dates — and
        never the old combined “仲裁裁决书（或不予受理通知书）” wording.
        Anything not classified as eligible by the shared evaluator produces
        no arbitration sentence at all (the export gate blocks earlier with
        the evaluator's own explanation).
        """
        from utils.labor_security import (
            PROCEDURE_ACCEPTANCE_OVERDUE,
            PROCEDURE_AWARD_OVERDUE,
            PROCEDURE_FINAL_AWARD,
            PROCEDURE_NON_FINAL_AWARD,
            PROCEDURE_NOT_ACCEPTED,
            evaluate_labor_eligibility,
        )

        eligibility = evaluate_labor_eligibility(
            self.labor_procedure,
            refusal_ground=self.labor_refusal_ground,
            role=self.labor_role,
            delay_exception=self.labor_delay_exception,
            commission=self.arb_commission,
            application_date=self.arb_application_date,
            acceptance_date=self.arb_acceptance_date,
            receipt_date=self.arb_receipt_date,
        )
        if not eligibility.eligible:
            return ""

        commission = (self.arb_commission or "").strip()
        case_no = (self.arb_case_no or "").strip()
        suffix = f"（案号：{case_no}）" if case_no else ""
        receipt = (self.arb_receipt_date or "").strip()

        if self.labor_procedure == PROCEDURE_NOT_ACCEPTED:
            return (
                f"原告曾就上述争议向{commission}申请劳动仲裁{suffix}，"
                f"并于{receipt}收到该委员会作出的不予受理书面决定（通知书）。"
                "原告不服，现依法向人民法院提起诉讼。"
            )
        if self.labor_procedure == PROCEDURE_ACCEPTANCE_OVERDUE:
            application = (self.arb_application_date or "").strip()
            return (
                f"原告于{application}就上述争议向{commission}申请劳动仲裁{suffix}，"
                "该委员会至今未作出是否受理的决定。"
                "依据《中华人民共和国劳动争议调解仲裁法》第二十九条，"
                "原告就该劳动争议事项向人民法院提起诉讼。"
            )
        if self.labor_procedure == PROCEDURE_AWARD_OVERDUE:
            acceptance = (self.arb_acceptance_date or "").strip()
            return (
                f"原告曾就上述争议向{commission}申请劳动仲裁{suffix}，"
                f"该委员会于{acceptance}受理。受理后至今，该委员会未作出仲裁裁决。"
                "依据《中华人民共和国劳动争议调解仲裁法》第四十三条第二款，"
                "原告就该劳动争议事项向人民法院提起诉讼。"
            )
        if self.labor_procedure == PROCEDURE_NON_FINAL_AWARD:
            return (
                f"原告曾就上述争议向{commission}申请劳动仲裁{suffix}，"
                f"并于{receipt}收到该委员会作出的非终局仲裁裁决书。"
                "原告对该裁决不服，现依法向人民法院提起诉讼。"
            )
        if self.labor_procedure == PROCEDURE_FINAL_AWARD:
            return (
                f"原告曾就上述争议向{commission}申请劳动仲裁{suffix}，"
                f"并于{receipt}收到该委员会作出的终局裁决。"
                "原告对该裁决不服，现依法向人民法院提起诉讼。"
            )
        # Unreachable while the evaluator and the state set agree.
        return ""

    def _render_facts_core(self, applicant, respondent):
        """Substantive employment facts shared by both document types."""
        summary = self._ensure_unpaid_total()
        if summary is not None:
            amount_text = f"共计欠付{applicant}工资{self.total_unpaid_amount}元"
        else:
            amount_text = "存在欠付工资情形，具体金额以工资条、银行流水等证据为准"

        fact_str = (
            f"{applicant}于{self.emp_join_date}入职{respondent}处，岗位为{self.job_title}，"
            f"双方约定月工资标准为{self.monthly_salary}元。"
            f"{respondent}未按时足额支付{applicant}{self.unpaid_months}期间的工资。"
        )
        term = (self.emp_term_date or "").strip()
        if term:
            fact_str += f"截至{term}，{respondent}{amount_text}。"
        else:
            fact_str += f"{respondent}{amount_text}。"

        if self.overtime_pay and self.overtime_hours:
            fact_str += (
                f"此外，{applicant}在职期间存在{self.overtime_hours}小时的加班，"
                f"{respondent}亦未支付加班费{self.overtime_pay}元。"
            )

        if self.is_no_contract is True:
            fact_str += (
                f"{applicant}入职后，{respondent}未与{applicant}订立书面劳动合同。"
                f"{applicant}依据《中华人民共和国劳动合同法》第八十二条的规定，"
                f"主张{respondent}支付未订立书面劳动合同的二倍工资差额。"
            )
        return fact_str

    def render_facts(self):
        fact_str = self._render_facts_core("原告", "被告")
        fact_str += self._arbitration_sentence()
        fact_str += "为维护原告合法权益，特诉至贵院，请依法支持原告的诉讼请求。"
        return fact_str

    def render_arbitration_facts(self):
        """Facts phrased for an arbitration application (no prior arbitration)."""
        return (
            self._render_facts_core("申请人", "被申请人")
            + "为维护申请人合法权益，特向贵会申请仲裁，请依法支持申请人的仲裁请求。"
        )


class ChildSupportCaseModel(CaseTemplate):
    """Post-divorce child-support arrears or standard-increase claim."""

    def __init__(self):
        super().__init__()
        self.case_type_name = "抚养费纠纷"

        self.claim_mode = "arrears"
        self.plaintiff_capacity = "minor"
        self.divorce_registered = None
        self.divorce_reg_date = ""
        self.agreement_date = ""
        self.enforcement_basis = None
        self.prior_instrument = None
        self.prior_case_no = ""
        self.adult_hs_enrolled = None
        self.adult_independent = None
        self.agreed_payment_rule = ""
        self.arrears_period = ""
        self.support_payments = []
        self.confirmed_balance = ""
        self.prior_monthly_amount = ""
        self.proposed_monthly_amount = ""
        self.increase_effective_date = ""
        self.increase_grounds = ()
        self.increase_reason_detail = ""
        self.demand_record = ""

    def _formatted_money(self, raw_text, field_name):
        raw = (raw_text or "").strip()
        if not raw:
            return ""
        try:
            value = _to_decimal(raw, field_name)
        except CalculationError:
            return raw
        if value is None:
            return raw
        return _format_money(value)

    def _decimal_or_none(self, raw_text, field_name):
        raw = (raw_text or "").strip()
        if not raw:
            return None
        try:
            return _to_decimal(raw, field_name)
        except CalculationError:
            return None

    def _formatted_balance(self):
        return self._formatted_money(self.confirmed_balance, "确认已到期未付抚养费余额")

    def _is_adult_high_school(self):
        return self.plaintiff_capacity == "adult_high_school"

    def _is_multi_minor(self):
        return (
            not self._is_adult_high_school()
            and len(self.party_manager.plaintiffs) > 1
        )

    def _support_endpoint_phrase(self):
        if self._is_adult_high_school():
            return "至原告高中阶段学历教育毕业或能够独立生活时止"
        if self._is_multi_minor():
            return "至各未成年原告年满18周岁止"
        return "至原告年满18周岁止"

    def render_claims(self):
        defendant_ref = "被告" if len(self.party_manager.defendants) <= 1 else "被告方"
        plaintiff_ref = "各原告" if self._is_multi_minor() else "原告"
        if self.claim_mode == "increase_standard":
            eff = (self.increase_effective_date or "").strip() or "本案起诉之日"
            eff_clause = eff if eff.startswith("自") else f"自{eff}"
            if not eff_clause.endswith("起"):
                eff_clause += "起"
            proposed_str = self._formatted_money(
                self.proposed_monthly_amount, "拟主张新月抚养费标准"
            )
            prior_val = self._decimal_or_none(
                self.prior_monthly_amount, "原定月抚养费标准"
            )
            endpoint = self._support_endpoint_phrase()
            if prior_val is not None and prior_val > 0:
                prior_str = _format_money(prior_val)
                primary_claim = (
                    f"判令{defendant_ref}{eff_clause}每月支付{plaintiff_ref}抚养费由原人民币{prior_str}元"
                    f"增加至人民币{proposed_str}元，{endpoint}；"
                )
            else:
                primary_claim = (
                    f"判令{defendant_ref}{eff_clause}每月向{plaintiff_ref}支付抚养费人民币{proposed_str}元，"
                    f"{endpoint}；"
                )
        else:
            period = (self.arrears_period or "").strip()
            amount = self._formatted_balance()
            primary_claim = f"判令{defendant_ref}向{plaintiff_ref}支付{period}期间已到期未付的抚养费人民币{amount}元；"

        claims = [
            primary_claim,
            "本案诉讼费由被告承担。"
            if len(self.party_manager.defendants) <= 1
            else "本案诉讼费由被告方承担。",
        ]
        return claims

    def _render_plaintiff_identity_facts(self, plaintiff_name, plaintiff_birth, reg_date, agr_part):
        birth_part = f"（于{plaintiff_birth}出生）" if plaintiff_birth else ""
        if self._is_adult_high_school():
            return (
                f"原告{plaintiff_name}{birth_part}系原告父母婚姻关系存续期间所生子女，"
                "虽已年满18周岁，但现仍尚在校接受高中及其以下学历教育（附在读／学籍证明），"
                "非因主观原因不能独立生活（参见《最高人民法院关于适用〈中华人民共和国民法典〉婚姻家庭编的解释（一）》第四十一条）。"
            )
        if self._is_multi_minor():
            items = []
            for party in self.party_manager.plaintiffs:
                b = (party.birth_date or "").strip()
                bp = f"（于{b}出生）" if b else ""
                items.append(f"原告{party.name}{bp}")
            base = (
                f"{'、'.join(items)}系原告父母婚姻关系存续期间所生的"
                f"{len(self.party_manager.plaintiffs)}名未成年子女。"
            )
        else:
            base = f"原告{plaintiff_name}{birth_part}系原告父母婚姻关系存续期间所生未成年子女。"
        if self.claim_mode != "increase_standard":
            base += f"原告父母已于{reg_date}办理离婚登记{agr_part}。"
        return base

    def render_facts(self):
        from utils.child_support_security import (
            INCREASE_GROUND_CUSTODIAN_COST,
            INCREASE_GROUND_LABELS,
            PRIOR_INSTRUMENT_AGREEMENT,
            PRIOR_INSTRUMENT_COURT,
            parse_increase_grounds,
        )

        plaintiff_name = (
            self.party_manager.plaintiffs[0].name
            if self.party_manager.plaintiffs
            else ""
        )
        plaintiff_birth = (
            (self.party_manager.plaintiffs[0].birth_date or "").strip()
            if self.party_manager.plaintiffs
            else ""
        )
        defendant_ref = "被告" if len(self.party_manager.defendants) <= 1 else "各被告"
        is_adult_hs = self._is_adult_high_school()
        is_multi_minor = self._is_multi_minor()

        rep_desc = ""
        if not is_adult_hs and self.statutory_representatives:
            rep = self.statutory_representatives[0]
            rep_name = (getattr(rep, "name", "") or "").strip()
            rep_rel = (getattr(rep, "relation", "") or "").strip()
            rep_basis = (getattr(rep, "qualification_basis", "") or "").strip()
            if rep_name:
                if is_multi_minor:
                    rel_part = f"（系各未成年原告之{rep_rel}）" if rep_rel else ""
                    basis_part = f"（代理资格依据：{rep_basis}）" if rep_basis else ""
                    rep_desc = f"各未成年原告现由共同法定代理人{rep_name}{rel_part}代为共同提起诉讼{basis_part}。"
                else:
                    rel_part = f"（系原告之{rep_rel}）" if rep_rel else ""
                    basis_part = f"（代理资格依据：{rep_basis}）" if rep_basis else ""
                    rep_desc = f"原告现由法定代理人{rep_name}{rel_part}代为提起诉讼{basis_part}。"

        reg_date = (self.divorce_reg_date or "").strip()
        agr_date = (self.agreement_date or "").strip()
        agr_part = f"并签署（{agr_date}）《离婚协议书》" if agr_date else "并签署《离婚协议书》"

        fact_str = self._render_plaintiff_identity_facts(
            plaintiff_name, plaintiff_birth, reg_date, agr_part
        )
        if rep_desc:
            fact_str += rep_desc

        if self.claim_mode == "increase_standard":
            prior_val = self._decimal_or_none(self.prior_monthly_amount, "原定月抚养费标准")
            prior_str = _format_money(prior_val) if prior_val is not None else ""
            proposed_str = self._formatted_money(self.proposed_monthly_amount, "拟主张新月抚养费标准")
            case_no = (self.prior_case_no or "").strip()
            case_part = f"（案号：{case_no}）" if case_no else ""

            if self.prior_instrument == PRIOR_INSTRUMENT_COURT:
                if prior_val is not None and prior_val > 0:
                    fact_str += (
                        f"原告父母曾于{reg_date}经人民法院{case_part}生效民事判决书／民事调解书解除婚姻关系，"
                        f"原确定{defendant_ref}每月支付原告抚养费人民币{prior_str}元。"
                    )
                else:
                    fact_str += (
                        f"原告父母曾于{reg_date}经人民法院{case_part}生效民事判决书／民事调解书解除婚姻关系"
                        "（原未明确月抚养费具体数额）。"
                    )
            elif self.prior_instrument == PRIOR_INSTRUMENT_AGREEMENT:
                if is_adult_hs:
                    fact_str += f"原告父母已于{reg_date}办理离婚登记{agr_part}，"
                else:
                    fact_str += f"原告父母已于{reg_date}办理离婚登记{agr_part}，"
                if prior_val is not None and prior_val > 0:
                    fact_str += f"约定{defendant_ref}每月支付原告抚养费人民币{prior_str}元。"
                else:
                    fact_str += "原离婚协议约定暂不支付或互不负担抚养费。"
            else:
                fact_str += (
                    f"原告父母已于{reg_date}解除婚姻关系{agr_part}，但原协议／裁判未明确约定抚养费给付标准。"
                )

            grounds = parse_increase_grounds(self.increase_grounds)
            ground_names = [
                INCREASE_GROUND_LABELS[code].split("（", 1)[0]
                for code in grounds
                if code in INCREASE_GROUND_LABELS
            ]
            detail = (self.increase_reason_detail or "").strip()
            if detail and detail[-1] not in "。！？.!?":
                detail += "。"
            if ground_names:
                fact_str += "离婚后情况发生变化，符合“" + "；".join(ground_names) + "”之情形。"
            if detail:
                fact_str += f"具体情况如下：{detail}"

            citations = [
                "《中华人民共和国民法典》第一千零八十五条第二款",
                "《最高人民法院关于适用〈中华人民共和国民法典〉婚姻家庭编的解释（一）》第五十五条、第五十八条",
            ]
            if (
                INCREASE_GROUND_CUSTODIAN_COST in grounds
                or (prior_val is not None and prior_val == 0)
                or self.prior_instrument == "no_prior_standard_after_divorce"
            ):
                citations.append(
                    "《最高人民法院关于适用〈中华人民共和国民法典〉婚姻家庭编的解释（二）》第十六条"
                )
            eff = (self.increase_effective_date or "").strip() or "本案起诉之日"
            eff_clause = eff if eff.startswith("自") else f"自{eff}"
            if not eff_clause.endswith("起"):
                eff_clause += "起"
            fact_str += (
                f"依据{'、'.join(citations)}规定，原告特依法另行提起诉讼，请求将抚养费标准{eff_clause}调整（确定）为"
                f"每月人民币{proposed_str}元，{self._support_endpoint_phrase()}"
                "（具体数额以法院结合子女实际需要、父母双方负担能力及当地实际生活水平综合酌定为准）。"
            )
            demand = (self.demand_record or "").strip()
            if demand:
                if demand[-1] not in "。！？.!?":
                    demand += "。"
                actor = "原告本人" if is_adult_hs else "原告法定代理人"
                fact_str += f"{actor}曾就调整抚养费事宜与{defendant_ref}协商沟通，情况如下：{demand}但未获协商解决。"
            beneficiary = "原告" if is_adult_hs else "未成年子女"
            fact_str += f"综上，为维护{beneficiary}合法权益，特诉至贵院，请依法支持原告的诉讼请求。"
            return fact_str

        # Default mode: arrears claim under registered divorce agreement.
        if is_adult_hs:
            fact_str += f"原告父母已于{reg_date}办理离婚登记{agr_part}。"

        rule = (self.agreed_payment_rule or "").strip().rstrip("。；;")
        if rule:
            fact_str += f"离婚协议约定：{rule}。"

        period = (self.arrears_period or "").strip()
        fact_str += f"离婚后，{defendant_ref}未按离婚协议约定足额给付{period}期间的抚养费。"

        paid_items = []
        paid_total = Decimal("0")
        paid_total_valid = True
        for row in self.support_payments or ():
            if not isinstance(row, dict):
                continue
            d = str(row.get("date", "") or "").strip()
            a = str(row.get("amount", "") or "").strip()
            m = str(row.get("method", "") or "").strip()
            n = str(row.get("note", "") or "").strip()
            if not any((d, a, m, n)):
                continue
            via = f"通过{m}" if m else ""
            note = f"（{n}）" if n else ""
            paid_items.append(f"{d}{via}支付{a}元{note}")
            try:
                val = _to_decimal(a, "实付抚养费")
                if val is not None:
                    paid_total += val
                else:
                    paid_total_valid = False
            except CalculationError:
                paid_total_valid = False

        amount = self._formatted_balance()
        if paid_items:
            sum_note = (
                f"（以上共已付{_format_money(paid_total)}元）"
                if paid_total_valid
                else ""
            )
            fact_str += (
                f"{defendant_ref}已实际支付抚养费明细如下："
                + "；".join(paid_items)
                + f"{sum_note}。扣除已付部分后，原告方确认尚欠已到期未付抚养费人民币{amount}元"
                "（具体数额以双方对账及实际履行凭证为准）。"
            )
        else:
            fact_str += (
                f"经原告方核对，上述期间尚欠已到期未付抚养费人民币{amount}元"
                "（具体数额以双方对账及实际履行凭证为准）。"
            )

        demand = (self.demand_record or "").strip()
        if demand:
            if demand[-1] not in "。！？.!?":
                demand += "。"
            actor = "原告本人" if is_adult_hs else "原告法定代理人"
            fact_str += f"{actor}曾向{defendant_ref}催要，情况如下：{demand}但仍未足额支付。"

        beneficiary = "原告" if is_adult_hs else "未成年子女"
        fact_str += f"综上，为维护{beneficiary}合法权益，依据相关法律及司法解释规定提起诉讼，请依法支持原告的诉讼请求。"
        return fact_str
