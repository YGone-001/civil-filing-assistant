# File: models/contract.py
# Purpose: Sales-contract dispute case model (seller + movable-goods buyer).
# Encoding: UTF-8
"""Sales-contract dispute model (:class:`ContractCaseModel`)."""

from models.base import CaseTemplate
from models.calculations import (
    CalculationError,
    format_money as _format_money,
    parse_decimal as _to_decimal,
)
from models.constants import (
    BUYER_BREACH_NON_DELIVERY,
    BUYER_BREACH_OTHER,
    BUYER_BREACH_PARTIAL_OR_DELAY,
    BUYER_BREACH_QUALITY_DEFECT,
    BUYER_CLAIM_DELIVERY,
    BUYER_CLAIM_PENALTY,
    BUYER_CLAIM_PRICE_REDUCTION,
    BUYER_CLAIM_REFUND,
    BUYER_CLAIM_RETURN_GOODS,
    BUYER_CLAIM_TERMINATION,
    BUYER_DELIVERY_DEFECTIVE,
    BUYER_DELIVERY_NONE,
    BUYER_DELIVERY_PARTIAL,
    BUYER_TERM_AGREED,
    BUYER_TERM_NOTIFIED,
    BUYER_TERM_STATUTORY_FUNDAMENTAL,
    CONTRACT_ROLE_BUYER,
    parse_buyer_claims,
)


class ContractCaseModel(CaseTemplate):
    def __init__(self):
        super().__init__()
        self.case_type_name = "买卖合同纠纷"

        self.contract_role = "seller"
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
        # A4 movable-goods buyer perspective fields & classifications.
        self.buyer_subject_type = None
        self.buyer_delivery_status = None
        self.buyer_breach_type = None
        self.buyer_quality_notified = None
        self.buyer_termination_basis = None
        self.buyer_claims = ()
        self.buyer_paid_amount = ""
        self.buyer_pay_date = ""
        self.buyer_breach_detail = ""
        self.buyer_objection_date = ""
        self.buyer_termination_date = ""
        self.buyer_refund_amount = ""
        self.buyer_price_reduction_amount = ""
        self.buyer_penalty_amount = ""
        self.buyer_demand_record = ""

    @staticmethod
    def _money_text(raw, label):
        text = (raw or "").strip()
        if not text:
            return ""
        try:
            value = _to_decimal(text, label)
        except CalculationError:
            return text
        if value is None:
            return text
        return _format_money(value)

    def _multiple_defendants(self):
        return len(self.party_manager.defendants) > 1

    def render_claims(self):
        if self.contract_role == CONTRACT_ROLE_BUYER:
            return self._render_buyer_claims()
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

    def _render_buyer_claims(self):
        claims = []
        multiple = self._multiple_defendants()
        counterpart = "各被告" if multiple else "被告"
        payer = "被告方" if multiple else "被告"
        selected = parse_buyer_claims(self.buyer_claims)

        if BUYER_CLAIM_TERMINATION in selected:
            if self.buyer_termination_basis == BUYER_TERM_NOTIFIED:
                claims.append(
                    f"确认原告与{counterpart}于{self.contract_date}签订的《{self.contract_name}》已解除；"
                )
            else:
                claims.append(
                    f"判令解除原告与{counterpart}于{self.contract_date}签订的《{self.contract_name}》；"
                )

        if BUYER_CLAIM_DELIVERY in selected:
            claims.append(
                f"判令{payer}向原告交付《{self.contract_name}》项下约定的{self.product_name}；"
            )

        if BUYER_CLAIM_RETURN_GOODS in selected:
            claims.append(
                f"判令{payer}配合办理退货手续并收回上述瑕疵／不符合约定的{self.product_name}"
                "（退货交付方式及费用承担以法院核定为准）；"
            )

        if BUYER_CLAIM_REFUND in selected:
            refund_str = self._money_text(self.buyer_refund_amount, "退还货款本金")
            claims.append(
                f"判令{payer}向原告退还已付货款本金人民币 {refund_str} 元；"
            )

        if BUYER_CLAIM_PRICE_REDUCTION in selected:
            red_str = self._money_text(self.buyer_price_reduction_amount, "质量减价金额")
            claims.append(
                f"判令{payer}就瑕疵货物减少价款并向原告退还差价人民币 {red_str} 元；"
            )

        if BUYER_CLAIM_PENALTY in selected:
            pen_str = self._money_text(self.buyer_penalty_amount, "违约金／赔偿损失")
            claims.append(
                f"判令{payer}向原告支付违约金（或赔偿损失）人民币 {pen_str} 元；"
            )

        claims.append(
            "本案诉讼费由被告方承担。" if multiple else "本案诉讼费由被告承担。"
        )
        return claims

    def delivery_receipt_conflict(self):
        """True when explicit seller delivery/receipt states contradict each other."""
        if self.contract_role == CONTRACT_ROLE_BUYER:
            return False
        return self.is_delivered is False and self.is_signed is True

    def _render_buyer_facts(self):
        multiple = self._multiple_defendants()
        counterpart = "各被告" if multiple else "被告"
        selected = parse_buyer_claims(self.buyer_claims)

        total_str = self._money_text(self.total_amount, "合同总金额")
        fact_str = (
            f"原告（买受人）与{counterpart}（出卖人）于{self.contract_date}签订《{self.contract_name}》，"
            f"约定原告向{counterpart}采购{self.product_name}（动产货物），"
            f"合同总金额为人民币{total_str}元。"
        )

        paid_str = self._money_text(self.buyer_paid_amount, "已付货款")
        if paid_str:
            pay_date = (self.buyer_pay_date or "").strip()
            pay_date_part = f"于{pay_date}" if pay_date else ""
            fact_str += f"合同签订后，原告已{pay_date_part}向{counterpart}支付货款人民币{paid_str}元。"

        if self.buyer_delivery_status == BUYER_DELIVERY_NONE:
            fact_str += f"然而，{counterpart}至今未向原告交付合同约定的{self.product_name}。"
        elif self.buyer_delivery_status == BUYER_DELIVERY_PARTIAL:
            fact_str += f"履行期间，{counterpart}仅向原告交付部分货物，其余货物经催告仍未按约交付。"
        elif self.buyer_delivery_status == BUYER_DELIVERY_DEFECTIVE:
            fact_str += f"{counterpart}虽已交付货物，但所交{self.product_name}存在质量问题或规格型号不符合约定。"

        breach_intro = {
            BUYER_BREACH_NON_DELIVERY: "出卖人存在未按约定时间或方式交货的情形。",
            BUYER_BREACH_PARTIAL_OR_DELAY: "出卖人仅部分交货或存在逾期交货情形。",
            BUYER_BREACH_QUALITY_DEFECT: "所交货物存在质量缺陷、规格不符或其他品质瑕疵。",
            BUYER_BREACH_OTHER: "出卖人在合同履行中存在违约情形。",
        }.get(self.buyer_breach_type, "")
        detail = (self.buyer_breach_detail or "").strip().rstrip("。；;")
        if breach_intro and detail:
            fact_str += f"{breach_intro}具体事实如下：{detail}。"
        elif detail:
            fact_str += f"具体违约经过如下：{detail}。"

        if self.buyer_quality_notified is True:
            obj_date = (self.buyer_objection_date or "").strip()
            obj_part = f"于{obj_date}" if obj_date else ""
            fact_str += (
                f"原告收货后已{obj_part}向{counterpart}提出质量异议并保留相应沟通或检测凭证"
                "（具体异议是否在检验期间内有效成立，以合同约定及法院审查为准）。"
            )
        elif self.buyer_quality_notified is False:
            fact_str += "关于货物质量异议的通知时间及法律后果，请结合合同约定与实际检验经过由法院审查认定。"

        if BUYER_CLAIM_TERMINATION in selected:
            term_date = (self.buyer_termination_date or "").strip()
            if self.buyer_termination_basis == BUYER_TERM_NOTIFIED:
                date_part = f"于{term_date}" if term_date else ""
                fact_str += (
                    f"因{counterpart}违约，原告已{date_part}向{counterpart}发出书面解除通知，"
                    "依据《中华人民共和国民法典》第五百六十五条规定请求确认《{contract}》已解除。".format(
                        contract=self.contract_name
                    )
                )
            elif self.buyer_termination_basis == BUYER_TERM_AGREED:
                fact_str += (
                    f"原告主张已触发双方约定的合同解除条件，依据《中华人民共和国民法典》第五百六十二条规定，"
                    f"请求解除上述《{self.contract_name}》。"
                )
            elif self.buyer_termination_basis == BUYER_TERM_STATUTORY_FUNDAMENTAL:
                fact_str += (
                    f"原告主张{counterpart}的上述违约行为已致使合同目的不能实现（或经催告后仍不履行主要债务），"
                    f"依据《中华人民共和国民法典》第五百六十三条规定请求判令解除《{self.contract_name}》。"
                )

        if BUYER_CLAIM_RETURN_GOODS in selected:
            fact_str += f"原告主张将已收到的瑕疵／不符{self.product_name}退还{counterpart}。"
        if BUYER_CLAIM_REFUND in selected:
            refund_str = self._money_text(self.buyer_refund_amount, "退还货款本金")
            fact_str += f"同时，原告主张{counterpart}退还已付货款人民币{refund_str}元。"
        if BUYER_CLAIM_PRICE_REDUCTION in selected:
            red_str = self._money_text(self.buyer_price_reduction_amount, "质量减价金额")
            fact_str += (
                f"依据《中华人民共和国民法典》第五百八十二条、第六百一十七条规定，"
                f"原告主张就瑕疵货物减少价款人民币{red_str}元"
                "（具体减价标准及退还差价以双方核对及法院审理认定为准）。"
            )
        if BUYER_CLAIM_PENALTY in selected:
            pen_str = self._money_text(self.buyer_penalty_amount, "违约金／赔偿损失")
            fact_str += (
                f"此外，原告主张{counterpart}承担违约金（或赔偿损失）人民币{pen_str}元"
                "（具体数额是否调整及实际损失以法院结合证据认定为准）。"
            )

        demand = (self.buyer_demand_record or "").strip()
        if demand:
            if demand[-1] not in "。！？.!?":
                demand += "。"
            fact_str += f"原告曾就履行或退款、解约事宜与{counterpart}催告沟通，情况如下：{demand}"

        fact_str += "综上，为维护原告合法权益，特诉至贵院，请依法支持原告的诉讼请求。"
        return fact_str

    def render_facts(self):
        if self.contract_role == CONTRACT_ROLE_BUYER:
            return self._render_buyer_facts()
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
