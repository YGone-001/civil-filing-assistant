# File: models/rental.py
# Purpose: Rental-contract dispute case model and defendant-obligation helpers.
# Encoding: UTF-8
"""Rental-contract dispute model (:class:`RentalCaseModel`) and helpers."""

from decimal import InvalidOperation

from models.base import CaseTemplate
from models.calculations import (
    CalculationError,
    MAX_MONETARY_OPERAND,
    format_money as _format_money,
    parse_decimal as _to_decimal,
    quantize_money,
)
from models.constants import (
    DEPOSIT_REFUND_PARTIAL,
    DEPOSIT_REFUND_UNPAID,
    LESSEE_CLAIM_DELIVERY,
    LESSEE_CLAIM_DEPOSIT,
    LESSEE_CLAIM_PREPAID,
    LESSEE_CLAIM_TERMINATION,
    LESSEE_TERM_ACTIVE,
    LESSEE_TERM_BREACH_REQUEST,
    LESSEE_TERM_EXPIRED,
    LESSEE_TERM_MUTUAL,
    parse_lessee_claims,
)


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
