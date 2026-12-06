# File: models/labor_service.py
# Purpose: Personal labor-service dispute case model and partial-payment validator.
# Encoding: UTF-8
"""Personal labor-service dispute model (:class:`LaborServiceCaseModel`)."""

import datetime
from decimal import Decimal

from models.base import CaseTemplate
from models.calculations import (
    CalculationError,
    MAX_MONETARY_OPERAND,
    format_money as _format_money,
    parse_decimal as _to_decimal,
    quantize_money,
)
from models.constants import (
    LABOR_SERVICE_INTEREST_AGREED,
    LABOR_SERVICE_INTEREST_LPR,
    LABOR_SERVICE_INTEREST_NONE,
    LABOR_SERVICE_PAYMENT_KEYS,
    MAX_LABOR_SERVICE_PAYMENTS,
)
from models.validation import DateStatus, parse_full_date


def summarize_labor_service_payments(payment_records=None, *, today=None):
    """Validate and sum non-empty labor-service partial payment records.

    Returns ``(records, total_decimal_or_None, error_msg)``. Never auto-deducts
    from or overwrites the user-confirmed unpaid amount.
    """
    if today is None:
        today = datetime.date.today()

    records = [
        record
        for record in (payment_records or [])
        if any(str(record.get(key, "") or "").strip() for key in LABOR_SERVICE_PAYMENT_KEYS)
    ]
    if not records:
        return ([], None, "")
    if len(records) > MAX_LABOR_SERVICE_PAYMENTS:
        return (
            records,
            None,
            f"已付劳务费明细最多支持填写 {MAX_LABOR_SERVICE_PAYMENTS} 条。",
        )

    total = Decimal("0.00")
    for index, record in enumerate(records, 1):
        date_text = str(record.get("date", "") or "").strip()
        if not date_text:
            return (records, None, f"第 {index} 条已付记录缺少付款日期。")
        parsed_date = parse_full_date(date_text)
        if parsed_date.status != DateStatus.VALID:
            return (
                records,
                None,
                f"第 {index} 条已付记录的日期格式无法识别，请使用 YYYY-MM-DD。",
            )
        if parsed_date.value > today:
            return (records, None, f"第 {index} 条已付记录的日期不能晚于今天。")

        amount_text = str(record.get("amount", "") or "").strip()
        if not amount_text:
            return (records, None, f"第 {index} 条已付记录缺少付款金额。")
        try:
            amount = _to_decimal(amount_text, "已付劳务费金额")
        except CalculationError:
            return (records, None, f"第 {index} 条已付记录的金额不是有效数字。")
        if (
            amount is None
            or amount <= 0
            or amount > MAX_MONETARY_OPERAND
            or amount != quantize_money(amount)
        ):
            return (
                records,
                None,
                f"第 {index} 条已付记录的金额须为大于 0 的有效金额（最多 12 位整数和两位小数）。",
            )
        total += quantize_money(amount)

    return (records, quantize_money(total), "")


def labor_service_payment_issue(
    has_partial_payment,
    payment_records=None,
    unpaid_amount="",
    agreed_total="",
    *,
    today=None,
):
    """Explain when partial-payment inputs are incomplete or self-contradictory."""
    if has_partial_payment is False:
        return ""
    if has_partial_payment is not True:
        return "请先确认是否曾收到部分劳务报酬付款，再生成起诉状。"

    records, _total, error_msg = summarize_labor_service_payments(
        payment_records, today=today
    )
    if error_msg:
        return error_msg
    if not records:
        return "已选择“曾收到部分付款”，请至少填写一条已付记录（日期和金额）。"

    unpaid_text = str(unpaid_amount or "").strip()
    if not unpaid_text:
        return "请填写人工确认后的尚欠未付劳务费总额。"
    try:
        unpaid = _to_decimal(unpaid_text, "尚欠未付劳务费")
    except CalculationError:
        return "尚欠未付劳务费不是有效数字。"
    if (
        unpaid is None
        or unpaid <= 0
        or unpaid > MAX_MONETARY_OPERAND
        or unpaid != quantize_money(unpaid)
    ):
        return "尚欠未付劳务费须为大于 0 的有效金额（最多 12 位整数和两位小数）。"

    agreed_text = str(agreed_total or "").strip()
    if agreed_text:
        try:
            agreed = _to_decimal(agreed_text, "约定总报酬")
        except CalculationError:
            agreed = None
        if agreed is not None and agreed > 0 and unpaid > agreed:
            return "尚欠未付劳务费不能大于填写的应得劳务报酬总额，请人工核对。"
    return ""


class LaborServiceCaseModel(CaseTemplate):
    """Personal labor-service compensation dispute model (non-labor-relation)."""

    def __init__(self):
        super().__init__()
        self.case_type_name = "劳务合同纠纷"

        # Structured personal labor-service fields
        self.work_content = ""
        self.work_location = ""
        self.work_period = ""
        self.pay_standard = ""
        self.agreed_total = ""
        self.unpaid_amount = ""
        self.settlement_date = ""
        self.demand_record = ""
        self.interest_start_date = ""
        self.interest_rate = ""

        # Explicit boundary & factual confirmations (fail-closed)
        self.is_not_labor_relation = None
        self.no_personal_injury = None
        self.no_construction_project = None
        self.has_settlement_doc = None
        self.has_partial_payment = None
        self.ls_interest_mode = LABOR_SERVICE_INTEREST_NONE

        self.payment_records = []

    def _money_or_raw(self, raw_text, label):
        text = str(raw_text or "").strip()
        if not text:
            return ""
        try:
            val = _to_decimal(text, label)
        except CalculationError:
            return text
        if val is None:
            return text
        return _format_money(val)

    def render_claims(self):
        claims = []
        unpaid_str = self._money_or_raw(self.unpaid_amount, "尚欠劳务报酬")
        if unpaid_str:
            claims.append(
                f"判令被告向原告支付尚欠劳务报酬人民币 {unpaid_str} 元；"
            )

        if self.ls_interest_mode == LABOR_SERVICE_INTEREST_LPR and unpaid_str:
            claims.append(
                f"判令被告向原告支付以尚欠劳务报酬 {unpaid_str} 元为基数、"
                "自起诉之日起至实际清偿之日止按同期全国银行间同业拆借中心公布的一年期贷款市场报价利率（LPR）计算的逾期付款利息；"
            )
        elif self.ls_interest_mode == LABOR_SERVICE_INTEREST_AGREED and unpaid_str:
            rate_text = str(self.interest_rate or "").strip()
            start_text = str(self.interest_start_date or "").strip()
            if start_text and rate_text:
                claims.append(
                    f"判令被告向原告支付以尚欠劳务报酬 {unpaid_str} 元为基数、"
                    f"自 {start_text} 起至实际清偿之日止按双方约定的年利率 {rate_text}%"
                    "（不超过法律规定上限部分）计算的逾期付款利息；"
                )

        claims.append(self.LITIGATION_COST_CLAIM)
        return claims

    def render_facts(self):
        lines = []
        content = str(self.work_content or "").strip()
        location = str(self.work_location or "").strip()
        period = str(self.work_period or "").strip()
        standard = str(self.pay_standard or "").strip().rstrip("。；;，,").strip()
        agreed_str = self._money_or_raw(self.agreed_total, "约定总报酬")
        unpaid_str = self._money_or_raw(self.unpaid_amount, "尚欠劳务报酬")
        settlement_date = str(self.settlement_date or "").strip()
        demand = str(self.demand_record or "").strip().rstrip("。；;，,").strip()

        intro_parts = ["原告系个人提供劳务者，与被告之间形成个人劳务合同关系（非用人单位劳动关系）。"]
        if period and content:
            loc_phrase = f"在 {location} " if location else ""
            intro_parts.append(
                f"自 {period} 期间，原告应被告要求{loc_phrase}提供“{content}”劳务"
                + (f"，双方约定计酬标准为：{standard}。" if standard else "。")
            )
        elif content:
            intro_parts.append(
                f"原告为被告提供“{content}”劳务"
                + (f"，约定计酬标准为：{standard}。" if standard else "。")
            )
        if agreed_str:
            intro_parts.append(f"经核对，本次劳务应得报酬总额为人民币 {agreed_str} 元。")
        lines.append("".join(intro_parts))

        if self.has_settlement_doc is True:
            if settlement_date:
                lines.append(
                    f"劳务完成后，双方于 {settlement_date} 对劳务费用进行了结算并由被告出具书面欠条／结算确认凭证。"
                )
            else:
                lines.append("劳务完成后，双方就应付劳务费用进行了对账结算并留有欠条或书面确认凭证。")
        elif self.has_settlement_doc is False:
            lines.append(
                "原告已依约完成全部劳务任务，双方虽未另行出具书面欠条，但已有派工记录、工作量及谈薪凭证可证。"
            )

        if self.has_partial_payment is True:
            records, total, err = summarize_labor_service_payments(self.payment_records)
            if records:
                detail_items = []
                for row in records:
                    item = f"{str(row.get('date', '')).strip()} 支付 {str(row.get('amount', '')).strip()} 元"
                    method = str(row.get("method", "") or "").strip()
                    note = str(row.get("note", "") or "").strip().rstrip("。；;，,").strip()
                    if method:
                        item += f"（{method}）"
                    if note:
                        item += f"[{note}]"
                    detail_items.append(item)
                summary_line = "此前被告已部分支付劳务费用：" + "；".join(detail_items)
                if not err and total is not None:
                    summary_line += f"（已付明细合计 {_format_money(total)} 元）。"
                else:
                    summary_line += "。"
                lines.append(summary_line)
        elif self.has_partial_payment is False:
            lines.append("截至目前，被告尚未向原告支付任何劳务报酬。")

        if demand:
            tail = (
                f"经原告催告，被告至今仍未支付尚欠劳务报酬人民币 {unpaid_str} 元。"
                if unpaid_str
                else ""
            )
            lines.append(f"催讨经过：{demand}。{tail}")
        elif unpaid_str:
            lines.append(f"截至目前，被告仍欠付原告劳务报酬人民币 {unpaid_str} 元未予支付。")

        lines.append(
            "根据《中华人民共和国民法典》第五百零九条、第五百七十七条、第五百七十九条等规定，"
            "被告应当按照约定向原告足额支付劳务报酬并承担相应违约责任。特向贵院提起诉讼，望判如所请。"
        )
        return "\n\n".join(part for part in lines if part)
