# File: models/contract.py
# Purpose: Sales-contract dispute case model.
# Encoding: UTF-8
"""Sales-contract dispute model (:class:`ContractCaseModel`)."""

from models.base import CaseTemplate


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
