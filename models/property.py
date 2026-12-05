# File: models/property.py
# Purpose: Property-management service fee dispute case model.
# Encoding: UTF-8
"""Property-service fee dispute model (:class:`PropertyCaseModel`)."""

from models.base import CaseTemplate
from models.calculations import (
    calculate_property_fee,
    inclusive_month_count,
    is_whole_month_span,
)
from models.validation import DateStatus, parse_full_date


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
