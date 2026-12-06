# File: models/constants.py
# Purpose: Pure domain vocabularies, labels, limits, and token normalizers shared
#          across models, drafts, views, presenters, and security evaluators.
# Encoding: UTF-8
"""Shared domain constants and pure token normalizers (stdlib only)."""

#: Per-party source of the service address shown in the address confirmation
#: form. ``unconfirmed`` is the safe default and never implies the other party
#: confirmed it.
SERVICE_ADDRESS_SOURCES = ("party_confirmed", "third_party_lead", "unconfirmed")
SERVICE_ADDRESS_SOURCE_LABELS = {
    "party_confirmed": "当事人确认",
    "third_party_lead": "他人提供线索",
    "unconfirmed": "未确认",
}

OPTIONAL_PARTY_FIELDS = {
    "id_type": ("证件类型", 50, False),
    "workplace": ("工作单位", 200, False),
    "position": ("职务", 100, False),
    "habitual_residence": ("经常居住地", 500, False),
    "registered_address": ("登记注册地", 500, True),
    "organization_type": ("单位类型", 100, True),
}
AGENT_AUTHORITY_LIMIT = 200

#: Agent role vocabulary shared by the party page combo and the draft schema
#: validation, so the two can never drift apart.
AGENT_TYPES = ("律师", "法律工作者", "近亲属", "工作人员", "公民代理")

STATUTORY_REP_TEXT_LIMITS = {
    "name": 100,
    "gender": 10,
    "birth_date": 20,
    "ethnicity": 30,
    "relation": 50,
    "qualification_basis": 200,
    "id_type": 50,
    "id_number": 100,
    "phone": 50,
    "address": 500,
    "service_address_source": 40,
}
STATUTORY_REP_KEYS = tuple(STATUTORY_REP_TEXT_LIMITS) + ("plaintiff_indices", "confirmed")

# --------------------------------------------------------------------------- #
# Rental contract vocabularies
# --------------------------------------------------------------------------- #

#: Rental-contract status vocabulary shared by the claim page, the model and
#: the draft schema; ``None`` means the user has not classified it yet.
RENTAL_LEASE_STATUSES = ("active", "terminated", "request_termination")
RENTAL_LEASE_LABELS = {
    "active": "继续履行",
    "terminated": "已解除",
    "request_termination": "请求解除",
}

#: Rental payment-status vocabulary shared by the claim page, model and draft
#: schema. ``None`` means the user has not classified the payment state.
RENTAL_PAYMENT_STATUSES = ("unpaid", "partial", "unknown")
RENTAL_PAYMENT_LABELS = {
    "unpaid": "未支付任何租金",
    "partial": "已部分支付，尚欠上述金额",
    "unknown": "支付情况未确认",
}

RENTAL_OBLIGATION_TEXT_LIMITS = {
    "capacity": 100,
    "duty": 200,
    "scope": 500,
    "rent_share": 40,
}

RENTAL_ROLE_LESSOR = "lessor"
RENTAL_ROLE_LESSEE = "lessee"
RENTAL_ROLES = (
    RENTAL_ROLE_LESSOR,
    RENTAL_ROLE_LESSEE,
)
RENTAL_ROLE_LABELS = {
    RENTAL_ROLE_LESSOR: "出租人（房东起诉租客欠租／解除／腾退）",
    RENTAL_ROLE_LESSEE: "承租人（租客起诉房东退押金／退预付租金／解除／交房）",
}

LESSEE_CLAIM_DEPOSIT = "deposit_refund"
LESSEE_CLAIM_PREPAID = "prepaid_refund"
LESSEE_CLAIM_TERMINATION = "termination"
LESSEE_CLAIM_DELIVERY = "delivery"
LESSEE_CLAIMS = (
    LESSEE_CLAIM_DEPOSIT,
    LESSEE_CLAIM_PREPAID,
    LESSEE_CLAIM_TERMINATION,
    LESSEE_CLAIM_DELIVERY,
)
LESSEE_CLAIM_LABELS = {
    LESSEE_CLAIM_DEPOSIT: "退还租赁押金（保证金）",
    LESSEE_CLAIM_PREPAID: "退还预付未到期剩余租金",
    LESSEE_CLAIM_TERMINATION: "请求解除／确认解除房屋租赁合同",
    LESSEE_CLAIM_DELIVERY: "请求出租人交付约定房屋（仅限房屋尚未交付且继续履行）",
}

DEPOSIT_REFUND_UNPAID = "unpaid"
DEPOSIT_REFUND_PARTIAL = "partial"
DEPOSIT_REFUND_UNKNOWN = "unknown"
DEPOSIT_REFUND_STATUSES = (
    DEPOSIT_REFUND_UNPAID,
    DEPOSIT_REFUND_PARTIAL,
    DEPOSIT_REFUND_UNKNOWN,
)
DEPOSIT_REFUND_LABELS = {
    DEPOSIT_REFUND_UNPAID: "全额尚未退还",
    DEPOSIT_REFUND_PARTIAL: "已部分退还／存在扣减，尚欠确认余额",
    DEPOSIT_REFUND_UNKNOWN: "退还／扣减明细待对账核实",
}

LESSEE_TERM_EXPIRED = "expired_and_returned"
LESSEE_TERM_MUTUAL = "mutual_or_notified"
LESSEE_TERM_BREACH_REQUEST = "request_termination_breach"
LESSEE_TERM_ACTIVE = "active_continuing"
LESSEE_TERMINATION_BASES = (
    LESSEE_TERM_EXPIRED,
    LESSEE_TERM_MUTUAL,
    LESSEE_TERM_BREACH_REQUEST,
    LESSEE_TERM_ACTIVE,
)
LESSEE_TERMINATION_LABELS = {
    LESSEE_TERM_EXPIRED: "租期届满／双方不再续租",
    LESSEE_TERM_MUTUAL: "双方已协商一致解除或已发出有效书面解除通知",
    LESSEE_TERM_BREACH_REQUEST: "因出租人违约（未交房／严重质量瑕疵／擅自收回等）请求本案解除",
    LESSEE_TERM_ACTIVE: "合同仍在存续期间（仅限催交未交付房屋或核对阶段）",
}


def parse_lessee_claims(raw):
    """Normalize a collection or comma-separated string into ordered claim codes."""
    if not raw:
        return ()
    if isinstance(raw, str):
        items = [part.strip() for part in raw.split(",")]
    else:
        items = [str(part).strip() for part in raw]
    seen = set()
    normalized = []
    for item in items:
        if item in LESSEE_CLAIMS and item not in seen:
            seen.add(item)
            normalized.append(item)
    return tuple(normalized)


# --------------------------------------------------------------------------- #
# Child-support vocabularies
# --------------------------------------------------------------------------- #

CLAIM_MODE_ARREARS = "arrears"
MAX_MINOR_PLAINTIFFS = 5
CLAIM_MODE_INCREASE = "increase_standard"
CLAIM_MODES = (
    CLAIM_MODE_ARREARS,
    CLAIM_MODE_INCREASE,
)
CLAIM_MODE_LABELS = {
    CLAIM_MODE_ARREARS: "追索离婚后已到期未付抚养费（维持原约定标准）",
    CLAIM_MODE_INCREASE: "请求增加（或原约定不负担后首次确定）离婚后抚养费标准",
}

CAPACITY_MINOR = "minor"
CAPACITY_ADULT_HIGH_SCHOOL = "adult_high_school"
CAPACITY_ADULT_OTHER = "adult_other"
PLAINTIFF_CAPACITIES = (
    CAPACITY_MINOR,
    CAPACITY_ADULT_HIGH_SCHOOL,
    CAPACITY_ADULT_OTHER,
)
PLAINTIFF_CAPACITY_LABELS = {
    CAPACITY_MINOR: "未满 18 周岁未成年子女（由法定代理人代为起诉）",
    CAPACITY_ADULT_HIGH_SCHOOL: "已满 18 周岁、具备完全行为能力且尚在校接受高中及其以下学历教育（本人起诉）",
    CAPACITY_ADULT_OTHER: "已满 18 周岁且不在高中以下阶段或已独立生活（大学／已工作等）",
}

ENFORCEMENT_DIVORCE_AGREEMENT = "divorce_registry_agreement"
ENFORCEMENT_COURT_DOCUMENT = "court_judgment_or_mediation"
ENFORCEMENT_NOTARIZED_DOCUMENT = "notarized_enforceable"
ENFORCEMENT_UNCERTAIN = "uncertain"

ENFORCEMENT_BASIS_TYPES = (
    ENFORCEMENT_DIVORCE_AGREEMENT,
    ENFORCEMENT_COURT_DOCUMENT,
    ENFORCEMENT_NOTARIZED_DOCUMENT,
    ENFORCEMENT_UNCERTAIN,
)

ENFORCEMENT_BASIS_LABELS = {
    ENFORCEMENT_DIVORCE_AGREEMENT: "仅持有民政局离婚证及备案离婚协议（无法院裁判/调解或公证执行文书）",
    ENFORCEMENT_COURT_DOCUMENT: "已有法院民事判决书或民事调解书",
    ENFORCEMENT_NOTARIZED_DOCUMENT: "已有赋予强制执行效力的公证债权文书",
    ENFORCEMENT_UNCERTAIN: "不确定是否已有上述生效执行文书",
}

PRIOR_INSTRUMENT_AGREEMENT = "divorce_registry_agreement"
PRIOR_INSTRUMENT_COURT = "court_judgment_or_mediation"
PRIOR_INSTRUMENT_NO_STANDARD = "no_prior_standard_after_divorce"
PRIOR_INSTRUMENT_UNCERTAIN = "uncertain"

PRIOR_INSTRUMENT_TYPES = (
    PRIOR_INSTRUMENT_AGREEMENT,
    PRIOR_INSTRUMENT_COURT,
    PRIOR_INSTRUMENT_NO_STANDARD,
    PRIOR_INSTRUMENT_UNCERTAIN,
)

PRIOR_INSTRUMENT_LABELS = {
    PRIOR_INSTRUMENT_AGREEMENT: "民政局备案离婚协议书（含约定月标准或曾约定互不负担／暂不支付）",
    PRIOR_INSTRUMENT_COURT: "人民法院生效离婚判决书或民事调解书",
    PRIOR_INSTRUMENT_NO_STANDARD: "离婚后原协议／裁判未明确约定抚养费标准",
    PRIOR_INSTRUMENT_UNCERTAIN: "不确定原抚养费依据文书类型",
}

INCREASE_GROUND_LIVING = "insufficient_living"
INCREASE_GROUND_ILLNESS_SCHOOL = "illness_or_school"
INCREASE_GROUND_CUSTODIAN_COST = "custodian_or_cost_change"
INCREASE_GROUND_OTHER = "other_just_cause"

INCREASE_GROUNDS = (
    INCREASE_GROUND_LIVING,
    INCREASE_GROUND_ILLNESS_SCHOOL,
    INCREASE_GROUND_CUSTODIAN_COST,
    INCREASE_GROUND_OTHER,
)

INCREASE_GROUND_LABELS = {
    INCREASE_GROUND_LIVING: "原定抚养费数额不足以维持当地实际生活水平（《解释（一）》第58条第1项）",
    INCREASE_GROUND_ILLNESS_SCHOOL: "因子女患病、上学，实际需要已超过原定数额（《解释（一）》第58条第2项）",
    INCREASE_GROUND_CUSTODIAN_COST: "直接抚养方经济状况显著降低，或子女生活、教育、医疗等必要合理费用显著增加（《解释（二）》第16条）",
    INCREASE_GROUND_OTHER: "有其他应当增加或支付抚养费的正当理由（《解释（一）》第58条第3项）",
}


def parse_increase_grounds(value):
    """Normalize *value* (comma-separated string or iterable) into valid ground codes."""
    if value is None:
        return ()
    if isinstance(value, str):
        raw_items = [item.strip() for item in value.split(",") if item.strip()]
    else:
        raw_items = [str(item or "").strip() for item in value if str(item or "").strip()]
    seen = set()
    normalized = []
    for item in raw_items:
        if item in INCREASE_GROUNDS and item not in seen:
            seen.add(item)
            normalized.append(item)
    return tuple(normalized)


# --------------------------------------------------------------------------- #
# Labour-dispute vocabularies
# --------------------------------------------------------------------------- #

PROCEDURE_NOT_APPLIED = "not_applied"
PROCEDURE_APPLICATION_PENDING = "application_pending"
PROCEDURE_ACCEPTANCE_OVERDUE = "acceptance_overdue"
PROCEDURE_NOT_ACCEPTED = "not_accepted"
PROCEDURE_AWARD_OVERDUE = "award_overdue"
PROCEDURE_NON_FINAL_AWARD = "non_final_award"
PROCEDURE_FINAL_AWARD = "final_award"
PROCEDURE_MEDIATION_EFFECTIVE = "mediation_effective"
PROCEDURE_OTHER_OR_UNCERTAIN = "other_or_uncertain"

#: Finite procedural states, in the order the UI offers them. ``None`` (no
#: selection yet) is the page's initial state and means "未确认".
LABOR_PROCEDURES = (
    PROCEDURE_NOT_APPLIED,
    PROCEDURE_APPLICATION_PENDING,
    PROCEDURE_ACCEPTANCE_OVERDUE,
    PROCEDURE_NOT_ACCEPTED,
    PROCEDURE_AWARD_OVERDUE,
    PROCEDURE_NON_FINAL_AWARD,
    PROCEDURE_FINAL_AWARD,
    PROCEDURE_MEDIATION_EFFECTIVE,
    PROCEDURE_OTHER_OR_UNCERTAIN,
)

#: Short labels for the procedure selector.
PROCEDURE_LABELS = {
    PROCEDURE_NOT_APPLIED: "尚未申请劳动仲裁",
    PROCEDURE_APPLICATION_PENDING: "已申请仲裁，程序进行中",
    PROCEDURE_ACCEPTANCE_OVERDUE: "申请后逾期未作出是否受理的决定",
    PROCEDURE_NOT_ACCEPTED: "已收到不予受理的书面决定",
    PROCEDURE_AWARD_OVERDUE: "受理后逾期未作出仲裁裁决",
    PROCEDURE_NON_FINAL_AWARD: "已收到非终局仲裁裁决书",
    PROCEDURE_FINAL_AWARD: "已收到终局仲裁裁决书",
    PROCEDURE_MEDIATION_EFFECTIVE: "仲裁调解书已生效",
    PROCEDURE_OTHER_OR_UNCERTAIN: "其他情况／无法确认",
}

#: One-line description shown under the procedure selector.
PROCEDURE_DESCRIPTIONS = {
    PROCEDURE_NOT_APPLIED: "仲裁前置程序尚未启动；本工具可生成劳动者一方的劳动仲裁申请书初稿。",
    PROCEDURE_APPLICATION_PENDING: "仲裁机构已受理但尚未结案；一般应等待仲裁程序。",
    PROCEDURE_ACCEPTANCE_OVERDUE: "申请后超过法定期限仍未作出受理或不予受理决定。",
    PROCEDURE_NOT_ACCEPTED: "已收到书面不予受理决定；按载明的理由分流处理。",
    PROCEDURE_AWARD_OVERDUE: "受理后超过法定期限（含准许延长）仍未收到裁决。",
    PROCEDURE_NON_FINAL_AWARD: "劳动者或用人单位均可在法定期限内起诉。",
    PROCEDURE_FINAL_AWARD: "劳动者可起诉；用人单位只能申请撤销裁决。",
    PROCEDURE_MEDIATION_EFFECTIVE: "生效调解书不能就同一争议再行起诉。",
    PROCEDURE_OTHER_OR_UNCERTAIN: "情况不明确；生成前需人工法律审查。",
}

#: Grounds a written non-acceptance decision may state (解释一 第5/6/7条).
GROUND_NOT_LABOR_DISPUTE = "not_labor_dispute"
GROUND_NO_JURISDICTION = "no_jurisdiction"
GROUND_PARTY_UNQUALIFIED = "party_unqualified"
GROUND_OTHER_OR_UNSTATED = "other_or_unstated"

LABOR_REFUSAL_GROUNDS = (
    GROUND_NOT_LABOR_DISPUTE,
    GROUND_NO_JURISDICTION,
    GROUND_PARTY_UNQUALIFIED,
    GROUND_OTHER_OR_UNSTATED,
)

REFUSAL_GROUND_LABELS = {
    GROUND_NOT_LABOR_DISPUTE: "以事项不属于劳动争议为由",
    GROUND_NO_JURISDICTION: "以无管辖权为由",
    GROUND_PARTY_UNQUALIFIED: "以主体不适格为由",
    GROUND_OTHER_OR_UNSTATED: "其他理由／决定未载明理由",
}

#: Party role inside a final-award scenario (第48/49条 diverge by role).
ROLE_EMPLOYEE = "employee"
ROLE_EMPLOYER = "employer"

LABOR_ROLES = (ROLE_EMPLOYEE, ROLE_EMPLOYER)

ROLE_LABELS = {ROLE_EMPLOYEE: "劳动者（员工一方）", ROLE_EMPLOYER: "用人单位（雇主一方）"}

#: Last review time of the procedural wording against the cited provisions.
ARBITRATION_NOTICE_BASIS = (
    "依据：《劳动争议调解仲裁法》关于“先裁后审”的规定；"
    "整理时间：2026-11，请以最新法律及当地仲裁/法院实践为准。"
)

#: Statutory day thresholds, counted from user-supplied dates (calendar days).
#: 第29条: 仲裁委收到仲裁申请之日起五日内决定是否受理。
ACCEPTANCE_DECISION_DAYS = 5
#: 第43条: 受理之日起四十五日结案，经批准延长的不得超过十五日。
AWARD_DECISION_DAYS = 45 + 15
#: 第48/50条: 收到裁决书之日起十五日内起诉。
AWARD_FILING_WINDOW_DAYS = 15

# --------------------------------------------------------------------------- #
# Labour-dispute A3 extensions (double wages, mutually exclusive N / 2N, leave)
# --------------------------------------------------------------------------- #

#: Mutually exclusive termination monetary relief selector. Paying 2N precludes N,
#: and statutory 2N does not add an extra "+1" month's notice pay ("no 2N+1").
LABOR_TERM_NONE = "none"
LABOR_TERM_SEVERANCE_N = "severance_n"
LABOR_TERM_ILLEGAL_2N = "illegal_2n"

LABOR_TERMINATION_CLAIMS = (
    LABOR_TERM_NONE,
    LABOR_TERM_SEVERANCE_N,
    LABOR_TERM_ILLEGAL_2N,
)

LABOR_TERMINATION_CLAIM_LABELS = {
    LABOR_TERM_NONE: "不主张经济补偿金或违法解除赔偿金",
    LABOR_TERM_SEVERANCE_N: "主张解除／终止劳动合同经济补偿金（N，第46、47条）",
    LABOR_TERM_ILLEGAL_2N: "主张违法解除／终止劳动合同赔偿金（2N，第87条；与N互斥）",
}

#: Statutory Article 46 severance grounds (selected when claiming N).
SEVERANCE_BASIS_FORCED_RESIGN = "art38_forced_resignation"
SEVERANCE_BASIS_MUTUAL_EMPLOYER = "art36_employer_mutual"
SEVERANCE_BASIS_NO_FAULT = "art40_no_fault_dismissal"
SEVERANCE_BASIS_LAYOFF = "art41_economic_layoff"
SEVERANCE_BASIS_EXPIRY = "art44_contract_expiry"
SEVERANCE_BASIS_OTHER = "art46_other_statutory"

LABOR_SEVERANCE_BASES = (
    SEVERANCE_BASIS_FORCED_RESIGN,
    SEVERANCE_BASIS_MUTUAL_EMPLOYER,
    SEVERANCE_BASIS_NO_FAULT,
    SEVERANCE_BASIS_LAYOFF,
    SEVERANCE_BASIS_EXPIRY,
    SEVERANCE_BASIS_OTHER,
)

LABOR_SEVERANCE_BASIS_LABELS = {
    SEVERANCE_BASIS_FORCED_RESIGN: "用人单位存在未足额支付劳动报酬、未缴社保等过错，劳动者依法解除（第38条、第46条第1项）",
    SEVERANCE_BASIS_MUTUAL_EMPLOYER: "用人单位提出解除，双方协商一致解除劳动合同（第36条、第46条第2项）",
    SEVERANCE_BASIS_NO_FAULT: "用人单位依第40条（患病医疗期满、不胜任工作或客观情况重大变化）解除（第40条、第46条第3项）",
    SEVERANCE_BASIS_LAYOFF: "用人单位依第41条裁减人员（第41条、第46条第4项）",
    SEVERANCE_BASIS_EXPIRY: "固定期限劳动合同期满终止（单位未维持/提高条件续订）或单位破产注销等（第44条、第46条第5/6项）",
    SEVERANCE_BASIS_OTHER: "其他法律、行政法规规定应当支付经济补偿的情形（第46条第7项）",
}

#: Neutral formal phrasing emitted into the generated complaint / arbitration facts.
LABOR_SEVERANCE_BASIS_DOC_TEXT = {
    SEVERANCE_BASIS_FORCED_RESIGN: "《中华人民共和国劳动合同法》第三十八条、第四十六条第一项规定的劳动者依法解除劳动合同情形",
    SEVERANCE_BASIS_MUTUAL_EMPLOYER: "《中华人民共和国劳动合同法》第三十六条、第四十六条第二项规定的用人单位提出并与劳动者协商一致解除劳动合同情形",
    SEVERANCE_BASIS_NO_FAULT: "《中华人民共和国劳动合同法》第四十条、第四十六条第三项规定的解除劳动合同情形",
    SEVERANCE_BASIS_LAYOFF: "《中华人民共和国劳动合同法》第四十一条、第四十六条第四项规定的经济性裁员情形",
    SEVERANCE_BASIS_EXPIRY: "《中华人民共和国劳动合同法》第四十四条、第四十六条第五项或第六项规定的终止劳动合同情形",
    SEVERANCE_BASIS_OTHER: "《中华人民共和国劳动合同法》第四十六条第七项规定的其他应当支付经济补偿情形",
}

DOUBLE_WAGE_FORMULA_HINT = (
    "【参考说明（不代算结论）】《劳动合同法》第82条、第14条第3款规定，用人单位自用工之日起"
    "超过1个月不满1年未订立书面劳动合同的，应当向劳动者每月支付二倍工资（差额为1倍月工资，"
    "最多支付11个月，通常自用工满1个月次日起算至补签前一日或满1年前一日止）。"
    "请注意核对一年普通仲裁时效及是否符合补签／续签例外，如主张具体金额请自行核算后填写；"
    "若暂时留空具体期间和金额，文书将保留人工核对占位表述。"
)

# --------------------------------------------------------------------------- #
# Sales-contract A4 vocabularies (seller + movable-goods buyer perspective)
# --------------------------------------------------------------------------- #

CONTRACT_ROLE_SELLER = "seller"
CONTRACT_ROLE_BUYER = "buyer"
CONTRACT_ROLES = (
    CONTRACT_ROLE_SELLER,
    CONTRACT_ROLE_BUYER,
)
CONTRACT_ROLE_LABELS = {
    CONTRACT_ROLE_SELLER: "出卖人（卖方追讨货款与违约金／逾期利息）",
    CONTRACT_ROLE_BUYER: "买受人（买方诉请交货／解除／退货退款／质量减价／违约金，仅限动产货物）",
}

CONTRACT_GOODS_MOVABLE = "movable_goods"
CONTRACT_GOODS_REAL_ESTATE = "real_estate"
CONTRACT_GOODS_TYPES = (
    CONTRACT_GOODS_MOVABLE,
    CONTRACT_GOODS_REAL_ESTATE,
)
CONTRACT_GOODS_LABELS = {
    CONTRACT_GOODS_MOVABLE: "动产货物买卖（设备、原材料、商品、车辆等动产）",
    CONTRACT_GOODS_REAL_ESTATE: "房屋／不动产买卖（商品房、二手房等，本模板不支持）",
}

BUYER_DELIVERY_NONE = "undelivered"
BUYER_DELIVERY_PARTIAL = "partial_delivered"
BUYER_DELIVERY_DEFECTIVE = "delivered_defective"
BUYER_DELIVERY_STATUSES = (
    BUYER_DELIVERY_NONE,
    BUYER_DELIVERY_PARTIAL,
    BUYER_DELIVERY_DEFECTIVE,
)
BUYER_DELIVERY_LABELS = {
    BUYER_DELIVERY_NONE: "出卖人尚未交货",
    BUYER_DELIVERY_PARTIAL: "出卖人仅交付部分货物",
    BUYER_DELIVERY_DEFECTIVE: "已收到货物，但存在质量问题或规格不符",
}

BUYER_BREACH_NON_DELIVERY = "non_delivery"
BUYER_BREACH_PARTIAL_OR_DELAY = "partial_or_delayed"
BUYER_BREACH_QUALITY_DEFECT = "quality_defect"
BUYER_BREACH_OTHER = "other_breach"
BUYER_BREACH_TYPES = (
    BUYER_BREACH_NON_DELIVERY,
    BUYER_BREACH_PARTIAL_OR_DELAY,
    BUYER_BREACH_QUALITY_DEFECT,
    BUYER_BREACH_OTHER,
)
BUYER_BREACH_LABELS = {
    BUYER_BREACH_NON_DELIVERY: "出卖人逾期未交货或拒不交货",
    BUYER_BREACH_PARTIAL_OR_DELAY: "出卖人仅交付部分货物或严重逾期交货",
    BUYER_BREACH_QUALITY_DEFECT: "所交货物存在质量问题、型号/规格不符或以次充好",
    BUYER_BREACH_OTHER: "出卖人存在其他违约行为",
}

BUYER_CLAIM_DELIVERY = "delivery"
BUYER_CLAIM_TERMINATION = "termination"
BUYER_CLAIM_REFUND = "refund"
BUYER_CLAIM_RETURN_GOODS = "return_goods"
BUYER_CLAIM_PRICE_REDUCTION = "price_reduction"
BUYER_CLAIM_PENALTY = "penalty"
BUYER_CLAIMS = (
    BUYER_CLAIM_DELIVERY,
    BUYER_CLAIM_TERMINATION,
    BUYER_CLAIM_REFUND,
    BUYER_CLAIM_RETURN_GOODS,
    BUYER_CLAIM_PRICE_REDUCTION,
    BUYER_CLAIM_PENALTY,
)
BUYER_CLAIM_LABELS = {
    BUYER_CLAIM_DELIVERY: "请求出卖人继续履行并交付约定货物",
    BUYER_CLAIM_TERMINATION: "请求解除／确认解除买卖合同",
    BUYER_CLAIM_REFUND: "退还已付货款（本金部分）",
    BUYER_CLAIM_RETURN_GOODS: "退货（退还已收到的瑕疵／不符货物）",
    BUYER_CLAIM_PRICE_REDUCTION: "质量瑕疵减少价款／退还差价（保留货物）",
    BUYER_CLAIM_PENALTY: "支付违约金／赔偿损失（由买方人工核对填写）",
}

BUYER_TERM_STATUTORY_FUNDAMENTAL = "statutory_fundamental"
BUYER_TERM_AGREED = "agreed_clause"
BUYER_TERM_NOTIFIED = "already_notified"
BUYER_TERMINATION_BASES = (
    BUYER_TERM_STATUTORY_FUNDAMENTAL,
    BUYER_TERM_AGREED,
    BUYER_TERM_NOTIFIED,
)
BUYER_TERMINATION_LABELS = {
    BUYER_TERM_STATUTORY_FUNDAMENTAL: "因出卖人根本违约（迟延履行催告后仍不履行／质量瑕疵致合同目的不能实现），请求判令解除（《民法典》第563条）",
    BUYER_TERM_AGREED: "符合合同约定的解除条件，请求判令解除（《民法典》第562条）",
    BUYER_TERM_NOTIFIED: "买方已依法发出书面解除通知并送达，请求确认合同已解除（《民法典》第565条）",
}


def parse_buyer_claims(raw):
    """Normalize a collection or comma-separated string into ordered buyer claim codes."""
    if not raw:
        return ()
    if isinstance(raw, str):
        items = [part.strip() for part in raw.split(",")]
    else:
        items = [str(part).strip() for part in raw]
    seen = set()
    normalized = []
    for item in items:
        if item in BUYER_CLAIMS and item not in seen:
            seen.add(item)
            normalized.append(item)
    return tuple(normalized)


# --------------------------------------------------------------------------- #
# Private-loan A5 extensions (multi-advance disbursement ledger)
# --------------------------------------------------------------------------- #

LOAN_DISBURSEMENT_SINGLE = "single"
LOAN_DISBURSEMENT_MULTIPLE = "multiple"
LOAN_DISBURSEMENT_MODES = (
    LOAN_DISBURSEMENT_SINGLE,
    LOAN_DISBURSEMENT_MULTIPLE,
)
LOAN_DISBURSEMENT_LABELS = {
    LOAN_DISBURSEMENT_SINGLE: "单笔出借（默认）",
    LOAN_DISBURSEMENT_MULTIPLE: "多笔分次出借（按笔汇总本金）",
}

MAX_DISBURSEMENT_ROWS = 50
DISBURSEMENT_TEXT_LIMITS = {
    "date": 20,
    "amount": 40,
    "method": 100,
    "voucher": 200,
}
DISBURSEMENT_KEYS = tuple(DISBURSEMENT_TEXT_LIMITS)

# Private-loan A5 Step 2 extensions (structured guarantor support)
LOAN_GUARANTOR_NONE = "none"
LOAN_GUARANTOR_PRESENT = "present"
LOAN_GUARANTOR_MODES = (
    LOAN_GUARANTOR_NONE,
    LOAN_GUARANTOR_PRESENT,
)
LOAN_GUARANTOR_MODE_LABELS = {
    LOAN_GUARANTOR_NONE: "无保证人（默认）",
    LOAN_GUARANTOR_PRESENT: "有保证人（在下方标记被告中的保证人并确认保证方式与期间）",
}

GUARANTEE_TYPE_GENERAL = "general"
GUARANTEE_TYPE_JOINT = "joint"
GUARANTEE_TYPES = (
    GUARANTEE_TYPE_GENERAL,
    GUARANTEE_TYPE_JOINT,
)
GUARANTEE_TYPE_LABELS = {
    GUARANTEE_TYPE_GENERAL: "一般保证（《民法典》第687条，享有先诉抗辩权）",
    GUARANTEE_TYPE_JOINT: "连带责任保证（《民法典》第688条）",
}

GUARANTEE_PERIOD_AGREED = "agreed"
GUARANTEE_PERIOD_UNAGREED = "unagreed"
GUARANTEE_PERIOD_MODES = (
    GUARANTEE_PERIOD_AGREED,
    GUARANTEE_PERIOD_UNAGREED,
)
GUARANTEE_PERIOD_LABELS = {
    GUARANTEE_PERIOD_AGREED: "已约定保证期间（请填写具体期间）",
    GUARANTEE_PERIOD_UNAGREED: "未约定或约定不明（法定 6 个月提示，见《民法典》第692条）",
}

LOAN_GUARANTOR_TEXT_LIMITS = {
    "guarantee_date": 20,
    "guarantee_period_text": 200,
    "guarantee_scope": 300,
}
LOAN_GUARANTOR_KEYS = (
    "is_guarantor",
    "guarantee_type",
    "guarantee_period_mode",
    "guarantee_period_text",
    "guarantee_date",
    "guarantee_scope",
)

# --------------------------------------------------------------------------- #
# Personal labor-service dispute vocabularies (v18 / A7)
# --------------------------------------------------------------------------- #

LABOR_SERVICE_INTEREST_NONE = "none"
LABOR_SERVICE_INTEREST_AGREED = "agreed_rate"
LABOR_SERVICE_INTEREST_LPR = "lpr_from_filing"
LABOR_SERVICE_INTEREST_MODES = (
    LABOR_SERVICE_INTEREST_NONE,
    LABOR_SERVICE_INTEREST_AGREED,
    LABOR_SERVICE_INTEREST_LPR,
)
LABOR_SERVICE_INTEREST_LABELS = {
    LABOR_SERVICE_INTEREST_NONE: "暂不主张逾期利息（默认，仅追索欠付劳务报酬）",
    LABOR_SERVICE_INTEREST_LPR: "主张自起诉之日起至实际清偿之日止按同期 LPR 计算",
    LABOR_SERVICE_INTEREST_AGREED: "主张按双方书面约定的逾期年利率及起算日计算",
}

MAX_LABOR_SERVICE_PAYMENTS = 50
LABOR_SERVICE_PAYMENT_TEXT_LIMITS = {
    "date": 20,
    "amount": 40,
    "method": 100,
    "note": 500,
}
LABOR_SERVICE_PAYMENT_KEYS = tuple(LABOR_SERVICE_PAYMENT_TEXT_LIMITS)

# --------------------------------------------------------------------------- #
# Litigation property preservation application vocabularies (v19)
# --------------------------------------------------------------------------- #

PRESERVATION_GUARANTEE_INSURANCE = "insurance_bond"
PRESERVATION_GUARANTEE_CASH = "cash_deposit"
PRESERVATION_GUARANTEE_OWN_PROPERTY = "own_property"
PRESERVATION_GUARANTEE_THIRD_PARTY = "third_party_guarantee"
PRESERVATION_GUARANTEE_EXEMPTION = "statutory_exemption"

PRESERVATION_GUARANTEE_MODES = (
    PRESERVATION_GUARANTEE_INSURANCE,
    PRESERVATION_GUARANTEE_CASH,
    PRESERVATION_GUARANTEE_OWN_PROPERTY,
    PRESERVATION_GUARANTEE_THIRD_PARTY,
    PRESERVATION_GUARANTEE_EXEMPTION,
)

PRESERVATION_GUARANTEE_LABELS = {
    PRESERVATION_GUARANTEE_INSURANCE: "诉讼财产保全责任保险保单保函（推荐，须填保险机构名称）",
    PRESERVATION_GUARANTEE_CASH: "现金担保／银行保证金（须说明拟缴保证金数额及方式）",
    PRESERVATION_GUARANTEE_OWN_PROPERTY: "申请人自有财产担保（须写明拟抵押／查封财产详情）",
    PRESERVATION_GUARANTEE_THIRD_PARTY: "第三人信用／财产担保（须写明担保方及担保物／担保函情况）",
    PRESERVATION_GUARANTEE_EXEMPTION: "依法申请免予提供担保（仅限追索抚养费、劳动争议起诉等《保全规定》第9条情形）",
}

PRESERVATION_CLUES_SPECIFIC = "specific_clues"
PRESERVATION_CLUES_NETWORK = "network_inquiry"

PRESERVATION_CLUES_MODES = (
    PRESERVATION_CLUES_SPECIFIC,
    PRESERVATION_CLUES_NETWORK,
)

PRESERVATION_CLUE_TYPES = (
    "bank_account",
    "online_payment",
    "real_estate",
    "vehicle",
    "equity_receivable",
    "other_property",
)

PRESERVATION_CLUE_TYPE_LABELS = {
    "bank_account": "银行账户",
    "online_payment": "网络支付账户（微信/支付宝等）",
    "real_estate": "不动产（房产/土地）",
    "vehicle": "机动车辆",
    "equity_receivable": "股权/应收账款",
    "other_property": "其他具体财产",
}

PRESERVATION_CLUE_KEYS = ("clue_type", "identifier", "detail")
PRESERVATION_CLUE_TEXT_LIMITS = {
    "clue_type": 40,
    "identifier": 200,
    "detail": 500,
}
MAX_PRESERVATION_CLUES = 10

PRESERVATION_KEYS = (
    "enabled",
    "amount",
    "exceed_explanation",
    "guarantee_mode",
    "guarantee_provider",
    "guarantee_detail",
    "clues_mode",
    "clues",
    "network_inquiry_reason",
    "target_defendant_indices",
    "urgency_facts",
    "error_liability_acknowledged",
)

PRESERVATION_TEXT_LIMITS = {
    "amount": 40,
    "exceed_explanation": 500,
    "guarantee_provider": 200,
    "guarantee_detail": 1000,
    "network_inquiry_reason": 1000,
    "urgency_facts": 2000,
}
