# File: models/child_support.py
# Purpose: Post-divorce child-support arrears / standard-increase case model.
# Encoding: UTF-8
"""Child-support dispute model (:class:`ChildSupportCaseModel`)."""

from decimal import Decimal

from models.base import CaseTemplate
from models.calculations import (
    CalculationError,
    format_money as _format_money,
    parse_decimal as _to_decimal,
)
from models.constants import (
    INCREASE_GROUND_CUSTODIAN_COST,
    INCREASE_GROUND_LABELS,
    PRIOR_INSTRUMENT_AGREEMENT,
    PRIOR_INSTRUMENT_COURT,
    parse_increase_grounds,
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
