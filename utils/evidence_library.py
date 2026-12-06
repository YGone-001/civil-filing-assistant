import re

LAWYER_FEE_QUICK_CLAIM_PATTERN = re.compile(
    r"^判令.+支付原告律师费人民币\d{1,12}(?:\.\d{1,2})?元（依据：.+）[；;。]?$"
)
LAWYER_FEE_LINKED_EVIDENCE = (
    "委托代理合同、律师费发票及付款凭证",
    "证明原告因本案实际委托律师并支出律师费的事实及金额。",
)
_LAWYER_FEE_LINKED_CASE_TYPES = frozenset({"loan", "contract", "property", "rental"})


def is_lawyer_fee_quick_claim(line):
    """Return True when *line* matches a quick-filled lawyer-fee claim entry."""
    return bool(LAWYER_FEE_QUICK_CLAIM_PATTERN.match(str(line or "").strip()))


class EvidenceLibrary:
    @staticmethod
    def get_default_evidence(
        case_type,
        *,
        include_child_support=False,
        loan_multi_disbursement=False,
        loan_has_guarantor=False,
        rental_role="lessor",
        contract_role="seller",
        child_support_mode="arrears",
        child_support_adult_hs=False,
        labor_termination_claim=None,
        labor_no_contract=False,
        labor_annual_leave=False,
    ):
        if case_type == "loan":
            items = [
                ("借条/借款协议", "证明双方存在借贷合意、借款金额及还款约定。"),
                ("银行转账凭证/现金收据", "证明原告已实际出借款项。"),
                ("催款聊天记录/通话录音/催告函", "证明原告已催告，被告仍未履行。"),
            ]
            if loan_multi_disbursement:
                items.append(
                    (
                        "多笔出借汇总明细及对应银行/微信/支付宝逐笔转账凭证",
                        "证明各笔款项实际交付时间、金额、交付方式及累计本金数额。",
                    )
                )
            if loan_has_guarantor:
                items.append(
                    (
                        "保证合同／借条担保条款及向保证人催告凭证",
                        "证明保证人提供担保的意思表示、保证方式、担保范围及保证期间内主张权利的事实。",
                    )
                )
            return items
        if case_type == "contract":
            if contract_role == "buyer":
                return [
                    ("买卖合同/采购单/订单", "证明合同关系成立及交付、质量、价款等主要约定。"),
                    ("货款支付凭证（银行转账/微信/支付宝/收据）", "证明买方已按约支付货款的时间与金额。"),
                    ("交货/物流/到货验收及质检照片、检测报告（如有）", "证明卖方未交货、延迟交货或货物存在质量瑕疵、规格不符的事实。"),
                    ("质量异议通知/催告函及解除合同通知（聊天记录/函件/快递单）", "证明买方曾在合理检验期间内提出异议、催告履行或依法发出解除通知。"),
                ]
            return [
                ("买卖合同/采购单/订单", "证明合同关系成立及主要权利义务内容。"),
                ("送货单/物流签收单/入库单", "证明原告履行交付义务及被告签收情况。"),
                ("发票/对账单/对账确认单/催款函", "证明价款结算依据、欠款金额及催告事实。"),
                ("验收单/质量异议沟通记录（如有）", "证明货物验收情况及质量异议沟通处理经过。"),
            ]
        if case_type == "property":
            return [
                ("物业服务合同/服务标准公示材料", "证明物业服务关系及收费标准依据。"),
                ("欠费明细表/计费依据材料", "证明欠费期间、计费标准及计算过程。"),
                ("催缴通知书及送达证据", "证明已履行催告义务及送达事实。"),
            ]
        if case_type == "rental":
            if rental_role == "lessee":
                return [
                    ("房屋租赁合同/续租协议", "证明租赁关系、租期、月租金及押金、交付和退还约定。"),
                    ("押金及租金支付凭证（银行转账/收据/微信记录）", "证明承租人已实际支付押金及各期租金的时间与金额。"),
                    ("交房/退房交接确认材料（交接单/照片/水电结清凭证）", "证明房屋交付状况、已腾退交还及水电物业结清情况（或未交房事实）。"),
                    ("退租协商/解除通知及催退证据（聊天记录/函件/快递单）", "证明合同解除或终止时间及已向出租人催告退还押金／预付租金。"),
                ]
            return [
                ("房屋租赁合同/续租协议", "证明租赁关系、租金标准、租期及双方权利义务。"),
                ("房屋权属证明/出租授权材料", "证明原告有权出租房屋并主张租金。"),
                ("租金支付记录/欠租明细", "证明欠租期间、金额及已付款情况。"),
                ("催缴通知及送达证据", "证明原告曾催告及被告仍未支付。"),
                ("解除通知/交接单/腾退证据", "证明合同解除、房屋返还及占用状态。"),
            ]
        if case_type == "labor":
            from models.constants import LABOR_TERM_ILLEGAL_2N, LABOR_TERM_SEVERANCE_N

            items = [
                ("劳动合同/入职通知书", "证明劳动关系的存在。"),
                ("工资条/银行流水/个税记录", "证明工资标准及欠薪数额。"),
                ("考勤记录/加班审批单", "证明工作时长及加班事实。"),
                ("解除劳动关系通知书/离职证明", "明确劳动关系终止时间。"),
            ]
            if labor_no_contract:
                items.append(
                    ("未签订书面劳动合同沟通记录／用工入职台账", "证明入职时间及用人单位未依法订立书面劳动合同的事实。")
                )
            if labor_termination_claim == LABOR_TERM_SEVERANCE_N:
                items.append(
                    ("被迫解除／协商解除协议或终止通知、近12个月工资明细", "证明符合经济补偿法定情形、工作年限及月平均工资计算基数。")
                )
            elif labor_termination_claim == LABOR_TERM_ILLEGAL_2N:
                items.append(
                    ("辞退通知／撤群停岗沟通记录、近12个月工资明细", "证明用人单位单方解除或终止劳动关系经过及赔偿金计算基数。")
                )
            if labor_annual_leave:
                items.append(
                    ("年休假休假记录／请假审批及工龄社保记录", "证明累计工作年限、应休及未休带薪年休假天数。")
                )
            return items
        if case_type == "divorce":
            items = [
                ("结婚证/户口本", "证明双方存在法律上的夫妻关系。"),
                ("出生医学证明", "证明父母子女关系及子女年龄。"),
                ("财产凭证（产证/存折）", "证明婚后共有财产的范围与价值。"),
                ("收入证明/银行流水", "证明双方经济能力，作为抚养费判定依据。"),
            ]
            if include_child_support:
                items.append(
                    (
                        "子女抚养实际支出票据（教育、医疗、生活等，如有）",
                        "证明子女日常抚养、教育、医疗等实际支出情况，供抚养费数额参考。",
                    )
                )
            return items
        if case_type == "child_support":
            if child_support_mode == "increase_standard":
                items = [
                    ("离婚证／离婚协议书或法院生效离婚判决书／民事调解书", "证明原告父母已离婚及原定抚养费给付标准。"),
                    ("出生医学证明/户口本", "证明原告年龄及与双方父母之间的亲子关系。"),
                ]
                if child_support_adult_hs:
                    items.append(
                        ("高中及以下阶段学校在读证明/学生证/学籍证明", "证明原告年满18周岁但仍尚在校接受高中及其以下学历教育。")
                    )
                else:
                    items.append(("法定代理人身份证件", "证明法定代理人的身份及代为起诉资格。"))
                items.extend([
                    ("教育、医疗及日常必要开支上涨凭证（发票/缴费单/病历等）", "证明子女实际生活、教育、医疗需要已明显超出原定标准。"),
                    ("父母双方经济负担能力或变化证明材料（收入/失业证明等，如有）", "供法院综合核定父母双方负担能力及调整标准。"),
                    ("协商沟通记录（聊天记录、短信等，如有）", "证明曾就增加抚养费沟通协商未果。"),
                ])
                return items

            items = [
                ("离婚证及婚姻登记材料", "证明原告父母已依法办理离婚登记，离婚协议已生效。"),
                ("离婚协议书", "证明双方关于子女直接抚养权归属及抚养费给付标准、期限的约定。"),
                ("出生医学证明/户口本", "证明原告年龄及与父母之间的亲子／监护关系。"),
            ]
            if child_support_adult_hs:
                items.append(
                    ("高中及以下阶段学校在读证明/学生证/学籍证明", "证明原告年满18周岁但仍尚在校接受高中及其以下学历教育。")
                )
            else:
                items.append(("法定代理人身份证件", "证明法定代理人的身份及代为起诉资格。"))
            items.extend([
                ("抚养费已付转账记录及欠付明细（如有）", "证明被告已付金额及尚欠到期未付抚养费数额。"),
                ("催讨记录（聊天记录、短信、催告函等，如有）", "证明曾向被告催要欠付抚养费及对方未履行情况。"),
            ])
            return items
        if case_type == "labor_service":
            return [
                ("原告身份证复印件", "证明原告自然人身份信息与诉讼主体资格。"),
                ("劳务协议／派工记录／微信谈薪截图", "证明原被告之间存在个人劳务合意、劳务内容及计酬标准。"),
                ("考勤表／记工单／工作现场沟通或工作成果记录", "证明原告已按约定期间和内容实际提供劳务。"),
                ("劳务费结算单、欠条或微信对账确认记录", "证明双方已结算确认尚欠劳务报酬数额。"),
                ("银行／微信／支付宝部分已付收款流水（如有）", "证明此前部分付款时间、金额及经核对后的尚欠余额。"),
                ("微信／短信／通话录音等催讨记录（如有）", "证明原告曾多次催讨欠付劳务报酬及被告拖欠事实。"),
                ("被告身份信息／工商登记信息（如有）", "证明被告诉讼主体信息及接受劳务事实。"),
            ]
        return [
            ("合同/协议/事实依据材料", "证明双方权利义务基础关系。"),
            ("履行凭证/对账材料", "证明履行情况、欠款（或损失）金额。"),
            ("催告材料", "证明催告事实及对方仍未履行。"),
        ]

    @staticmethod
    def get_linked_evidence_candidates(case_type, extra_claims_text):
        """Return linked evidence candidates matched by confirmed quick claims.

        Only pilot categories (``loan`` / ``contract`` / ``property`` / ``rental``)
        and explicit quick-fill lawyer-fee statements trigger candidates; bare
        keywords or negative statements must not trigger suggestions.
        """
        if case_type not in _LAWYER_FEE_LINKED_CASE_TYPES:
            return []
        lines = str(extra_claims_text or "").splitlines()
        if any(is_lawyer_fee_quick_claim(line) for line in lines):
            return [LAWYER_FEE_LINKED_EVIDENCE]
        return []
