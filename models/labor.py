# File: models/labor.py
# Purpose: Labour wage-recovery dispute case model.
# Encoding: UTF-8
"""Labour-dispute case model (:class:`LaborCaseModel`)."""

from decimal import Decimal

from models.base import CaseTemplate
from models.calculations import (
    CalculationError,
    format_money as _format_money,
    parse_decimal as _to_decimal,
    parse_month_range,
    quantize_money,
    validate_month_range_text,
)
from models.constants import (
    LABOR_SEVERANCE_BASIS_DOC_TEXT,
    LABOR_TERM_ILLEGAL_2N,
    LABOR_TERM_SEVERANCE_N,
    PROCEDURE_ACCEPTANCE_OVERDUE,
    PROCEDURE_AWARD_OVERDUE,
    PROCEDURE_FINAL_AWARD,
    PROCEDURE_NON_FINAL_AWARD,
    PROCEDURE_NOT_ACCEPTED,
    PROCEDURE_NOT_APPLIED,
)
from models.labor_eligibility import evaluate_labor_eligibility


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
        # A3 structured employee-side extensions (manual amount confirmation;
        # zero auto-computed N/2N/double-wage/annual-leave legal conclusions).
        self.double_wage_period = ""
        self.double_wage_amount = ""
        self.labor_termination_claim = None
        self.labor_termination_basis = None
        self.termination_reason = ""
        self.avg_monthly_salary = ""
        self.service_years = ""
        self.severance_amount = ""
        self.has_unpaid_annual_leave = None
        self.annual_leave_days = ""
        self.annual_leave_amount = ""
        # Procedural classification (vocabulary and eligibility rules live in
        # models.constants / models.labor_eligibility; the export gate runs
        # the same evaluator). All classification fields start unconfirmed and
        # are never inferred.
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

    def unpaid_estimate(self):
        """Return the same optional estimate for review and document generation."""
        if not self._unpaid_period_result().is_valid:
            return None
        try:
            return self._calc_unpaid_amount()
        except CalculationError:
            return None

    def _ensure_unpaid_total(self):
        """Populate ``total_unpaid_amount`` when the inputs are fully specified."""
        estimate = self.unpaid_estimate()
        if estimate is None:
            return None
        total, months, is_partial = estimate
        self.total_unpaid_amount = f"{total}"
        return months, is_partial

    def _formatted_money(self, raw_text, label):
        text = (raw_text or "").strip()
        if not text:
            return ""
        try:
            value = _to_decimal(text, label)
        except CalculationError:
            return text
        if value is None:
            return text
        return _format_money(value)

    def _has_non_wage_claim(self):
        return (
            bool((self.overtime_pay or "").strip())
            or self.is_no_contract is True
            or self.labor_termination_claim in (LABOR_TERM_SEVERANCE_N, LABOR_TERM_ILLEGAL_2N)
            or self.has_unpaid_annual_leave is True
        )

    def _render_claims_with(self, applicant, respondent, verb, include_cost):
        """Build the substantive claims with the given party labels and verb.

        Arbitration applications use ``申请人`` / ``被申请人`` and ``裁决`` and
        omit the litigation-cost claim (labour arbitration is fee-free under
        Article 53 of the Labour Dispute Mediation and Arbitration Law).
        """
        claims = []
        if (self.unpaid_months or "").strip() or not self._has_non_wage_claim():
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
            dw_amt = self._formatted_money(self.double_wage_amount, "二倍工资差额")
            if dw_amt:
                dw_period = (self.double_wage_period or "").strip()
                period_part = f"（对应期间：{dw_period}）" if dw_period else ""
                claims.append(
                    f"{verb}{respondent}向{applicant}支付未签订书面劳动合同的二倍工资差额人民币 "
                    f"{dw_amt} 元{period_part}；"
                )
            else:
                claims.append(
                    f"{verb}{respondent}向{applicant}支付未签订书面劳动合同的二倍工资差额；"
                )

        if self.labor_termination_claim == LABOR_TERM_SEVERANCE_N:
            sev_amt = self._formatted_money(self.severance_amount, "经济补偿金")
            claims.append(
                f"{verb}{respondent}向{applicant}支付解除（终止）劳动合同经济补偿金人民币 {sev_amt} 元；"
            )
        elif self.labor_termination_claim == LABOR_TERM_ILLEGAL_2N:
            sev_amt = self._formatted_money(self.severance_amount, "违法解除劳动合同赔偿金")
            claims.append(
                f"{verb}{respondent}向{applicant}支付违法解除（终止）劳动合同赔偿金人民币 {sev_amt} 元；"
            )

        if self.has_unpaid_annual_leave is True:
            al_amt = self._formatted_money(self.annual_leave_amount, "未休年休假工资")
            al_days = (self.annual_leave_days or "").strip()
            days_part = f"（主张未休 {al_days} 天）" if al_days else ""
            claims.append(
                f"{verb}{respondent}向{applicant}支付未休带薪年休假工资报酬人民币 "
                f"{al_amt} 元{days_part}；"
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
        fact_str = (
            f"{applicant}于{self.emp_join_date}入职{respondent}处，岗位为{self.job_title}，"
            f"双方约定月工资标准为{self.monthly_salary}元。"
        )
        term = (self.emp_term_date or "").strip()
        if (self.unpaid_months or "").strip() or not self._has_non_wage_claim():
            summary = self._ensure_unpaid_total()
            if summary is not None:
                amount_text = f"共计欠付{applicant}工资{self.total_unpaid_amount}元"
            else:
                amount_text = "存在欠付工资情形，具体金额以工资条、银行流水等证据为准"
            fact_str += f"{respondent}未按时足额支付{applicant}{self.unpaid_months}期间的工资。"
            if term:
                fact_str += f"截至{term}，{respondent}{amount_text}。"
            else:
                fact_str += f"{respondent}{amount_text}。"
        elif term and self.labor_termination_claim not in (
            LABOR_TERM_SEVERANCE_N,
            LABOR_TERM_ILLEGAL_2N,
        ):
            fact_str += f"双方劳动关系于{term}解除或终止。"

        if self.overtime_pay and self.overtime_hours:
            fact_str += (
                f"此外，{applicant}在职期间存在{self.overtime_hours}小时的加班，"
                f"{respondent}亦未支付加班费{self.overtime_pay}元。"
            )

        if self.is_no_contract is True:
            dw_period = (self.double_wage_period or "").strip()
            dw_amt = self._formatted_money(self.double_wage_amount, "二倍工资差额")
            base_nc = (
                f"{applicant}入职后，{respondent}未与{applicant}订立书面劳动合同。"
                f"{applicant}依据《中华人民共和国劳动合同法》第八十二条的规定，"
                f"主张{respondent}支付未订立书面劳动合同的二倍工资差额"
            )
            if dw_period or dw_amt:
                details = []
                if dw_period:
                    details.append(f"涉及期间为{dw_period}")
                if dw_amt:
                    details.append(f"主张人民币{dw_amt}元")
                fact_str += f"{base_nc}（{'，'.join(details)}，具体以实发工资基数及仲裁时效核定为准）。"
            else:
                fact_str += f"{base_nc}。"

        if self.labor_termination_claim in (LABOR_TERM_SEVERANCE_N, LABOR_TERM_ILLEGAL_2N):
            reason = (self.termination_reason or "").strip().rstrip("。；;")
            reason_part = f"具体经过为：{reason}。" if reason else ""
            years = (self.service_years or "").strip()
            avg_sal = self._formatted_money(self.avg_monthly_salary, "前12个月平均工资")
            sev_amt = self._formatted_money(self.severance_amount, "补偿或赔偿金额")
            term_date_part = f"于{term}" if term else ""
            calc_part = ""
            if avg_sal or years:
                bits = []
                if avg_sal:
                    bits.append(f"离职前12个月平均工资{avg_sal}元")
                if years:
                    bits.append(f"折算工作年限（N）{years}个月基数")
                calc_part = "（" + "，".join(bits) + "）"
            if self.labor_termination_claim == LABOR_TERM_SEVERANCE_N:
                basis_phrase = LABOR_SEVERANCE_BASIS_DOC_TEXT.get(
                    self.labor_termination_basis,
                    "《中华人民共和国劳动合同法》第四十六条规定的应当支付经济补偿的情形",
                )
                fact_str += (
                    f"双方劳动关系{term_date_part}解除或终止，{applicant}主张属于{basis_phrase}。"
                    f"{reason_part}{applicant}依据《中华人民共和国劳动合同法》第四十六条、第四十七条规定"
                    f"{calc_part}，主张解除（终止）劳动合同经济补偿金人民币{sev_amt}元"
                    "（具体基数、当地社平工资封顶及适用金额以仲裁机构或人民法院核定为准）。"
                )
            else:
                fact_str += (
                    f"{term_date_part}，{respondent}解除或终止与{applicant}的劳动关系。"
                    f"{reason_part}{applicant}认为{respondent}的上述解除或终止行为缺乏合法依据，"
                    f"依据《中华人民共和国劳动合同法》第四十七条、第八十七条规定{calc_part}，"
                    f"主张违法解除（终止）劳动合同赔偿金人民币{sev_amt}元"
                    "（是否构成违法解除及具体赔付基数、封顶标准以仲裁机构或人民法院核定为准）。"
                )

        if self.has_unpaid_annual_leave is True:
            al_days = (self.annual_leave_days or "").strip()
            al_amt = self._formatted_money(self.annual_leave_amount, "未休年休假工资")
            days_text = f"尚有{al_days}天" if al_days else "存在"
            fact_str += (
                f"在职期间，{applicant}{days_text}应休未休带薪年休假，{respondent}未安排休假亦未按规定支付报酬。"
                f"依据《职工带薪年休假条例》第五条及《企业职工带薪年休假实施办法》第十条、第十一条规定，"
                f"{applicant}主张未休带薪年休假工资报酬人民币{al_amt}元"
                "（具体应休天数、日工资计算基数及仲裁时效以仲裁机构或人民法院核定为准）。"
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
