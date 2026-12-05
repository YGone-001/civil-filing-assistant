# File: models/loan.py
# Purpose: Private-loan dispute case model and repayment validation helper.
# Encoding: UTF-8
"""Loan dispute model (:class:`LoanCaseModel`) and :func:`loan_repayment_issue`."""

import datetime
from decimal import Decimal, InvalidOperation

from models.base import CaseTemplate
from models.calculations import (
    CalculationError,
    MAX_MONETARY_OPERAND,
    format_money as _format_money,
    parse_decimal as _to_decimal,
    quantize_money,
)
from models.constants import (
    DISBURSEMENT_KEYS,
    LOAN_DISBURSEMENT_MODES,
    LOAN_DISBURSEMENT_MULTIPLE,
    LOAN_DISBURSEMENT_SINGLE,
    MAX_DISBURSEMENT_ROWS,
)
from models.validation import DateStatus, parse_full_date


def summarize_loan_disbursements(disbursement_records=None, *, today=None):
    """Validate and sum non-empty private-loan disbursement ledger entries.

    Returns ``(records, total_decimal_or_None, error_msg, earliest_iso, latest_iso)``.
    """
    if today is None:
        today = datetime.date.today()

    records = [
        record for record in (disbursement_records or [])
        if any(str(record.get(key, "") or "").strip() for key in DISBURSEMENT_KEYS)
    ]
    if not records:
        return ([], None, "", "", "")
    if len(records) > MAX_DISBURSEMENT_ROWS:
        return (
            records,
            None,
            f"出借明细最多支持填写 {MAX_DISBURSEMENT_ROWS} 条。",
            "",
            "",
        )

    total = Decimal("0.00")
    parsed_dates = []
    for index, record in enumerate(records, 1):
        date_text = str(record.get("date", "") or "").strip()
        if not date_text:
            return (records, None, f"第 {index} 笔出借记录缺少出借日期。", "", "")
        parsed_date = parse_full_date(date_text)
        if parsed_date.status != DateStatus.VALID:
            return (
                records,
                None,
                f"第 {index} 笔出借记录的日期格式无法识别，请使用 YYYY-MM-DD。",
                "",
                "",
            )
        if parsed_date.value > today:
            return (records, None, f"第 {index} 笔出借记录的日期不能晚于今天。", "", "")
        parsed_dates.append(parsed_date.value)

        amount_text = str(record.get("amount", "") or "").strip()
        if not amount_text:
            return (records, None, f"第 {index} 笔出借记录缺少出借金额。", "", "")
        try:
            amount = _to_decimal(amount_text, "出借金额")
        except CalculationError:
            return (records, None, f"第 {index} 笔出借记录的金额不是有效数字。", "", "")
        if (
            amount is None
            or amount <= 0
            or amount > MAX_MONETARY_OPERAND
            or amount != quantize_money(amount)
        ):
            return (
                records,
                None,
                f"第 {index} 笔出借记录的金额须为大于 0 的有效金额（最多两位小数）。",
                "",
                "",
            )
        total += quantize_money(amount)

        method_text = str(record.get("method", "") or "").strip()
        if not method_text:
            return (
                records,
                None,
                f"第 {index} 笔出借记录缺少交付方式（如银行转账、微信、支付宝等）。",
                "",
                "",
            )

    return (
        records,
        quantize_money(total),
        "",
        min(parsed_dates).isoformat(),
        max(parsed_dates).isoformat(),
    )


def loan_disbursement_issue(
    disbursement_mode,
    disbursement_records=None,
    principal_amount="",
    *,
    today=None,
):
    """Explain when the private-loan disbursement ledger is incomplete or mismatched."""
    if disbursement_mode in (None, LOAN_DISBURSEMENT_SINGLE):
        return ""
    if disbursement_mode not in LOAN_DISBURSEMENT_MODES:
        return "出借方式取值无效，请重新选择单笔出借或多笔分次出借。"

    records, total, error_msg, _, _ = summarize_loan_disbursements(
        disbursement_records, today=today
    )
    if error_msg:
        return error_msg
    if len(records) < 2 or total is None:
        return "已选择“多笔分次出借”，请至少填写 2 笔出借记录（如仅有一笔出借，请切回“单笔出借”）。"

    principal_text = str(principal_amount or "").strip()
    if principal_text:
        try:
            principal_val = _to_decimal(principal_text, "借款本金")
        except CalculationError:
            return "借款本金不是有效数字。"
        if (
            principal_val is None
            or principal_val <= 0
            or principal_val > MAX_MONETARY_OPERAND
            or principal_val != quantize_money(principal_val)
        ):
            return "借款本金须为大于 0 的有效金额（最多两位小数）。"
        if quantize_money(principal_val) != total:
            return (
                f"确认的借款本金总额（{_format_money(principal_val)} 元）"
                f"与多笔出借明细合计（{_format_money(total)} 元）不一致，"
                "请核对明细或点击“按明细合计填入本金”确认后再继续。"
            )
    return ""


def loan_repayment_issue(
    has_repayment,
    repayment_records=None,
    remaining_principal="",
    principal_amount="",
    *,
    today=None,
):
    """Explain when the loan template cannot represent the repayment state.

    The template never allocates a repayment between principal and interest.
    When repayments exist, the user must supply the outstanding principal and
    at least one dated repayment record; a fully repaid loan cannot produce a
    complaint.
    """
    if today is None:
        today = datetime.date.today()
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
        if parsed_date.value > today:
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
        self.disbursement_mode = LOAN_DISBURSEMENT_SINGLE
        self.disbursement_records = []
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

    def _disbursement_issue(self):
        return loan_disbursement_issue(
            self.disbursement_mode,
            self.disbursement_records,
            self.principal_amount,
        )

    def _repayment_issue(self):
        return loan_repayment_issue(
            self.has_repayment,
            self.repayment_records,
            self.remaining_principal,
            self.principal_amount,
        )

    def _outstanding_principal(self):
        return self.remaining_principal if self.has_repayment is True else self.principal_amount

    def _disbursement_records_sentence(self):
        """Render user-supplied disbursement rows verbatim without offset."""
        records, _, _, _, _ = summarize_loan_disbursements(self.disbursement_records)
        parts = []
        for index, record in enumerate(records, 1):
            date_text = str(record.get("date", "") or "").strip()
            amount_text = str(record.get("amount", "") or "").strip()
            method = str(record.get("method", "") or "").strip()
            voucher = str(record.get("voucher", "") or "").strip()
            try:
                amount = _format_money(_to_decimal(amount_text, "出借金额"))
            except (CalculationError, InvalidOperation):
                amount = amount_text
            sentence = f"{index}. {date_text}，通过{method}向被告支付 {amount} 元"
            if voucher:
                sentence += f"（凭证：{voucher}）"
            parts.append(sentence + "。")
        return "".join(parts)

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
        d_issue = self._disbursement_issue()
        if d_issue:
            raise ValueError(d_issue)
        issue = self._repayment_issue()
        if issue:
            raise ValueError(issue)
        claims = []
        outstanding = self._outstanding_principal()
        principal_label = "剩余借款本金" if self.has_repayment is True else "借款本金"
        claims.append(f"判令被告向原告偿还{principal_label}人民币 {outstanding} 元；")
        if self.interest_rate and self.disbursement_mode == LOAN_DISBURSEMENT_MULTIPLE:
            # Multi-advance loans have different disbursement start dates, so never
            # synthesize a single lump-sum temporary interest figure.
            if self.has_repayment is True:
                if self.interest_start_date:
                    claims.append(
                        f"判令被告向原告支付利息（以剩余未还本金 {outstanding} 元为基数，"
                        f"参考起算日 {self.interest_start_date} 起至实际清偿之日止，"
                        f"按年利率 {self.interest_rate}% 计算；"
                        "因存在多笔分次出借及还款记录，具体计息基数、各笔起算日、冲抵顺序及金额"
                        "以双方结算及证据为准，请人工核对）；"
                    )
                else:
                    claims.append(
                        f"判令被告向原告支付利息（以剩余未还本金 {outstanding} 元为参考基数，"
                        f"按年利率 {self.interest_rate}% 结合各笔款项实际交付及还款情况计至实际清偿之日止；"
                        "因存在多笔分次出借及还款记录，具体计息基数、期间、冲抵顺序及金额"
                        "以双方结算及证据为准，请人工核对）；"
                    )
            else:
                if self.interest_start_date:
                    claims.append(
                        f"判令被告向原告支付利息（以各笔实际出借本金合计 {outstanding} 元为参考基数，"
                        f"参考起算日 {self.interest_start_date}，按年利率 {self.interest_rate}% 计至实际清偿之日止；"
                        "因属多笔分次出借，各笔款项应结合实际交付日期分别核定计息期间，"
                        "具体金额以实际清偿日结算为准，利率适用性请人工核对）；"
                    )
                else:
                    claims.append(
                        f"判令被告向原告支付利息（按各笔出借本金及实际交付日期分别起算至实际清偿之日止，"
                        f"按年利率 {self.interest_rate}% 计算；"
                        "因属多笔分次出借，本工具不自动暂计利息总额，"
                        "具体金额以各笔交付凭证及清偿日结算为准，利率适用性请人工核对）；"
                    )
        elif self.interest_rate and self.interest_start_date:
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
        d_issue = self._disbursement_issue()
        if d_issue:
            raise ValueError(d_issue)
        issue = self._repayment_issue()
        if issue:
            raise ValueError(issue)
        # The opening is drawn only from supplied facts; no party relationship
        # (such as "friends") is asserted.
        if self.disbursement_mode == LOAN_DISBURSEMENT_MULTIPLE:
            records, _, _, earliest, latest = summarize_loan_disbursements(
                self.disbursement_records
            )
            if earliest and latest and earliest != latest:
                date_span = f"{earliest}至{latest}期间"
            else:
                date_span = earliest or self.loan_date
            fact_str = (
                f"{date_span}，被告因{self.loan_reason}先后分 {len(records)} 笔向原告借款，"
                f"原告累计向被告支付借款本金 {self.principal_amount} 元。"
                f"具体出借明细如下：{self._disbursement_records_sentence()}"
            )
        else:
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
            if self.disbursement_mode == LOAN_DISBURSEMENT_MULTIPLE:
                fact_str += "上述各笔出借与还款的本息结算及冲抵顺序以双方结算及法院核定为准。"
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
