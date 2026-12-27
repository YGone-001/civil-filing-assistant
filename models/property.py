# File: models/property.py
# Purpose: Property-management service fee dispute case model.
# Encoding: UTF-8
"""Property-service fee dispute model (:class:`PropertyCaseModel`)."""

from dataclasses import dataclass
from decimal import Decimal
import re

from models.base import CaseTemplate
from models.calculations import (
    DECIMAL_INPUT_TOKEN,
    PropertyFeeEstimate,
    calculate_property_fee,
    inclusive_month_count,
    is_whole_month_span,
)
from models.validation import DateStatus, parse_full_date


@dataclass(frozen=True)
class PropertyClaimReview:
    """One result for page guidance, draft resumption and the final export gate."""

    estimate: PropertyFeeEstimate
    field: str = ""
    issue: str = ""
    mismatch: bool = False


def review_property_claim(*, property_addr, house_area, fee_rate, period_start, period_end,
                          total_principal, court_name):
    estimate = calculate_property_fee(house_area, fee_rate, period_start, period_end)
    if estimate.total is None:
        if estimate.reason == "PERIOD_MISSING":
            field = "period_start" if not (period_start or "").strip() else "period_end"
            return PropertyClaimReview(estimate, field, "请填写欠费起始日期和截止日期。")
        if estimate.reason == "PERIOD_START_INVALID":
            return PropertyClaimReview(estimate, "period_start", "欠费起始日期无效，请核对年月日。")
        if estimate.reason == "PERIOD_END_INVALID":
            return PropertyClaimReview(estimate, "period_end", "欠费截止日期无效，请核对年月日。")
        if estimate.reason == "PERIOD_REVERSED":
            return PropertyClaimReview(estimate, "period_end", "欠费截止日期不能早于起始日期。")

    for key, label, raw in (("house_area", "房屋面积", house_area), ("fee_rate", "计费标准", fee_rate)):
        if not re.fullmatch(DECIMAL_INPUT_TOKEN, (raw or "").strip()):
            return PropertyClaimReview(estimate, key, f"请填写有效的{label}，最多保留两位小数。")
    if estimate.total is None:
        return PropertyClaimReview(estimate, "house_area", "请核对房屋面积和计费标准。")

    if not (property_addr or "").strip():
        return PropertyClaimReview(estimate, "property_addr", "请填写物业地址或房号。")
    manual = (total_principal or "").strip()
    if manual and not re.fullmatch(DECIMAL_INPUT_TOKEN, manual):
        return PropertyClaimReview(estimate, "total_principal", "自填总金额格式有误，请修正后再比对。")
    if not (court_name or "").strip():
        return PropertyClaimReview(estimate, "court_name", "请填写建议管辖法院。")

    total = Decimal(manual) if manual else None
    mismatch = bool(total and abs(total - estimate.total) > total * Decimal("0.01"))
    return PropertyClaimReview(estimate, mismatch=mismatch)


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

    def review_claim(self):
        return review_property_claim(
            property_addr=self.property_addr, house_area=self.house_area, fee_rate=self.fee_rate,
            period_start=self.period_start, period_end=self.period_end,
            total_principal=self.manual_principal, court_name=self.court_name,
        )

    @property
    def total_principal(self):
        """The last printed amount, or the amount supplied by the user."""
        return self._total_principal

    @total_principal.setter
    def total_principal(self, value):
        # An explicit entry can equal a previous estimate down to the cent.
        # Remember its origin rather than guessing from string equality.
        self._total_principal = "" if value is None else str(value)
        self._principal_is_estimate = False

    @property
    def manual_principal(self):
        return "" if self._principal_is_estimate else self.total_principal.strip()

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
        estimate = calculate_property_fee(
            self.house_area, self.fee_rate, self.period_start, self.period_end
        )
        self.months = estimate.months
        self.is_partial_billing = estimate.is_partial
        user_total = self.manual_principal
        if user_total:
            # Never silently overwrite a user-entered total.
            return user_total
        self._total_principal = str(estimate.total) if estimate.total is not None else ""
        self._principal_is_estimate = True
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
            source = "" if self.manual_principal else "上述金额按整月计费估算，"
            fact_str += f"（{source}欠费期间存在不足整月或分段计费的情形，具体金额以双方核对及缴费记录为准。）"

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
