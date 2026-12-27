# File: models/document_ir.py
# Purpose: Layout-independent intermediate representation for pleadings shared by
#          Word export and HTML/text preview.
# Encoding: UTF-8
"""Shared document content for previews and Word (pure Python, no Qt or python-docx)."""

from dataclasses import dataclass

from models.calculations import CalculationError, format_money, parse_decimal
from models.constants import (
    PRESERVATION_CLUES_NETWORK,
    PRESERVATION_CLUES_SPECIFIC,
    PRESERVATION_CLUE_TYPE_LABELS,
    PRESERVATION_GUARANTEE_CASH,
    PRESERVATION_GUARANTEE_EXEMPTION,
    PRESERVATION_GUARANTEE_INSURANCE,
    PRESERVATION_GUARANTEE_OWN_PROPERTY,
    PRESERVATION_GUARANTEE_THIRD_PARTY,
    SERVICE_ADDRESS_SOURCE_LABELS,
)
from models.preservation import PreservationApplication, resolve_target_defendants
from models.rental import RentalCaseModel
from models.validation import DateStatus, parse_full_date


@dataclass(frozen=True)
class PartyLine:
    """One formatted party/representative/agent block line without trailing colon."""

    label: str
    content: str


@dataclass(frozen=True)
class PleadingDocument:
    """Layout-independent pleading structure consumed by DOCX and preview renderers."""

    title: str
    parties: tuple
    claim_heading: str
    claims: tuple
    facts_heading: str
    facts_text: str
    fact_paragraphs: tuple
    appendix: str
    recipient: str
    signer_label: str
    signer_name: str = ""
    statutory_rep_name: str = ""
    compact: bool = False


def birth_text(raw):
    """Format a birth date per the complaint convention, never dropping input."""
    validation = parse_full_date(raw)
    if validation.status == DateStatus.EMPTY:
        return ""
    if validation.status == DateStatus.VALID and validation.value is not None:
        value = validation.value
        return f"{value.year}年{value.month}月{value.day}日出生"
    return f"出生日期：{raw}"


def ethnicity_text(raw):
    """Append the 族 suffix once, whatever form the user typed."""
    if not raw or raw.endswith("族"):
        return raw
    return f"{raw}族"


def format_party_line(party):
    """Join the supplied party details, omitting blank labelled segments."""

    def text(attr):
        return (getattr(party, attr, "") or "").strip()

    if getattr(party, "is_company", False):
        segments = [
            ("统一社会信用代码", text("credit_code")),
            ("法定代表人", text("legal_representative")),
            ("单位类型", text("organization_type")),
            ("登记注册地", text("registered_address")),
            ("住所地", text("address")),
            ("联系电话", text("phone")),
        ]
        parts = [text("name")] + [f"{label}：{value}" for label, value in segments if value]
    else:
        parts = [
            part
            for part in (
                text("name"),
                text("gender"),
                birth_text(text("birth_date")),
                ethnicity_text(text("ethnicity")),
                text("occupation"),
            )
            if part
        ]
        segments = [
            ("证件类型", text("id_type")),
            ("证件号码" if text("id_type") else "身份证号", text("id_number")),
            ("工作单位", text("workplace")),
            ("职务", text("position")),
            ("住址", text("address")),
            ("经常居住地", text("habitual_residence")),
            ("联系电话", text("phone")),
        ]
        parts += [f"{label}：{value}" for label, value in segments if value]
    return "，".join(part for part in parts if part) + "。"


def format_agent_text(agent):
    """Return the agent paragraph text (without the leading label)."""
    if agent is None:
        return ""
    name = (getattr(agent, "name", "") or "").strip()
    if not name:
        return ""
    content = name
    agent_type = (getattr(agent, "type", "") or "").strip()
    if agent_type:
        content += f"（{agent_type}）"
    org = (getattr(agent, "org", "") or "").strip()
    if org:
        content += f"，{org}"
    phone = (getattr(agent, "phone", "") or "").strip()
    if phone:
        content += f"，联系电话{phone}"
    authority = (getattr(agent, "authority", "") or "").strip()
    if authority:
        content += f"，代理权限：{authority}"
    return content + "。"


def rep_plaintiff_names(rep, plaintiffs):
    """Resolve the ordered plaintiff names represented by *rep*."""
    indices = getattr(rep, "plaintiff_indices", None)
    if not indices:
        indices = (getattr(rep, "plaintiff_index", 0),)
    names = []
    for idx in indices:
        if 0 <= idx < len(plaintiffs):
            name = (getattr(plaintiffs[idx], "name", "") or "").strip()
            if name:
                names.append(name)
    return names


def format_statutory_rep_text(rep, plaintiff_names=""):
    """Return formatted statutory-representative text (without leading label)."""
    if rep is None:
        return ""
    name = (getattr(rep, "name", "") or "").strip()
    if not name:
        return ""
    parts = [
        part
        for part in (
            name,
            (getattr(rep, "gender", "") or "").strip(),
            birth_text((getattr(rep, "birth_date", "") or "").strip()),
            ethnicity_text((getattr(rep, "ethnicity", "") or "").strip()),
        )
        if part
    ]
    if isinstance(plaintiff_names, str):
        resolved_names = [plaintiff_names.strip()] if plaintiff_names.strip() else []
    else:
        resolved_names = [
            str(item or "").strip()
            for item in (plaintiff_names or ())
            if str(item or "").strip()
        ]
    p_name = "、".join(resolved_names)
    relation = (getattr(rep, "relation", "") or "").strip()
    if relation:
        parts.append(f"系原告{p_name}之{relation}" if p_name else f"系原告之{relation}")
    basis = (getattr(rep, "qualification_basis", "") or "").strip()
    if basis:
        parts.append(f"代理资格依据：{basis}")
    id_type = (getattr(rep, "id_type", "") or "").strip()
    id_number = (getattr(rep, "id_number", "") or "").strip()
    if id_number:
        label = f"{id_type}号" if id_type else "身份证号"
        parts.append(f"{label}：{id_number}")
    addr = (getattr(rep, "address", "") or "").strip()
    if addr:
        parts.append(f"住{addr}")
    phone = (getattr(rep, "phone", "") or "").strip()
    if phone:
        parts.append(f"联系电话{phone}")
    return "，".join(parts) + "。"


def _party_label(role, index, total):
    return role if total == 1 else f"{role}{index}"


def _build_party_lines(
    model,
    *,
    plaintiff_label="原告",
    defendant_label="被告",
    agent_label="诉讼代理人",
    include_statutory_reps=True,
    include_third_parties=True,
    defendants_override=None,
):
    lines = []
    plaintiffs = list(model.party_manager.plaintiffs)
    for index, party in enumerate(plaintiffs, 1):
        lines.append(
            PartyLine(
                _party_label(plaintiff_label, index, len(plaintiffs)),
                format_party_line(party),
            )
        )

    if include_statutory_reps:
        for rep in getattr(model, "statutory_representatives", ()) or ():
            p_names = rep_plaintiff_names(rep, plaintiffs)
            rep_text = format_statutory_rep_text(rep, p_names)
            if rep_text:
                rep_label = "共同法定代理人" if len(p_names) > 1 else "法定代理人"
                lines.append(PartyLine(rep_label, rep_text))

    agent_text = format_agent_text(getattr(model, "agent", None))
    if agent_text:
        lines.append(PartyLine(agent_label, agent_text))

    defendants_list = (
        list(defendants_override)
        if defendants_override is not None
        else list(model.party_manager.defendants)
    )
    recipient_groups = [(defendant_label, defendants_list)]
    if include_third_parties:
        recipient_groups.append(
            ("第三人", getattr(model.party_manager, "third_parties", ()))
        )
    for role, group in recipient_groups:
        group_list = list(group)
        for index, party in enumerate(group_list, 1):
            lines.append(
                PartyLine(
                    _party_label(role, index, len(group_list)),
                    format_party_line(party),
                )
            )
    return tuple(lines)


def _appendix_line(model, copy_label="本状"):
    defendant_count = len(model.party_manager.defendants)
    if defendant_count <= 0:
        return ""
    return f"附：{copy_label}副本{defendant_count}份。"


def _statutory_footer(model):
    reps = getattr(model, "statutory_representatives", ()) or ()
    plaintiffs = model.party_manager.plaintiffs
    first_rep_name = ""
    rep_names_seen = []
    for rep in reps:
        rep_name = (getattr(rep, "name", "") or "").strip()
        if rep_name:
            if not first_rep_name:
                first_rep_name = rep_name
            for name in rep_plaintiff_names(rep, plaintiffs):
                if name not in rep_names_seen:
                    rep_names_seen.append(name)
    if first_rep_name:
        signer = (
            "、".join(rep_names_seen)
            if rep_names_seen
            else (getattr(plaintiffs[0], "name", "") if plaintiffs else "")
        )
        return signer, first_rep_name
    return "", ""


def _fact_paragraphs(facts_text):
    return tuple(part.strip() for part in str(facts_text or "").split("\n\n") if part.strip())


def build_complaint_document(model):
    """Build the layout-independent IR for a civil complaint."""
    facts_text = str(model.all_facts() or "")
    signer_name, statutory_rep_name = _statutory_footer(model)
    return PleadingDocument(
        title="民 事 起 诉 状",
        parties=_build_party_lines(model),
        claim_heading="诉讼请求：",
        claims=tuple(model.all_claims()),
        facts_heading="事实与理由：",
        facts_text=facts_text,
        fact_paragraphs=_fact_paragraphs(facts_text),
        appendix=_appendix_line(model, "本状"),
        recipient=str(getattr(model, "court_name", "") or ""),
        signer_label="具状人",
        signer_name=signer_name,
        statutory_rep_name=statutory_rep_name,
        compact=isinstance(model, RentalCaseModel),
    )


def build_arbitration_document(model):
    """Build the layout-independent IR for a pre-filing labor arbitration application."""
    facts_text = str(model.all_arbitration_facts() or "")
    return PleadingDocument(
        title="劳 动 仲 裁 申 请 书",
        parties=_build_party_lines(
            model,
            plaintiff_label="申请人",
            defendant_label="被申请人",
            agent_label="委托代理人",
            include_statutory_reps=False,
            include_third_parties=False,
        ),
        claim_heading="仲裁请求：",
        claims=tuple(model.all_arbitration_claims()),
        facts_heading="事实与理由：",
        facts_text=facts_text,
        fact_paragraphs=_fact_paragraphs(facts_text),
        appendix=_appendix_line(model, "本申请书"),
        recipient=str(getattr(model, "arb_commission", "") or ""),
        signer_label="申请人",
        signer_name="",
        statutory_rep_name="",
        compact=False,
    )


def _format_preservation_amount(raw_amount) -> str:
    text = str(raw_amount or "").strip()
    if not text:
        return ""
    try:
        parsed = parse_decimal(text, "请求保全金额")
    except CalculationError:
        return text
    if parsed is None:
        return text
    return format_money(parsed)


def _strip_trailing_punct(raw, chars="。；;，,") -> str:
    return str(raw or "").strip().rstrip(chars).strip()


def _guarantee_paragraph(config: PreservationApplication) -> str:
    provider = _strip_trailing_punct(config.guarantee_provider)
    detail = _strip_trailing_punct(config.guarantee_detail)
    mode = config.guarantee_mode
    if mode == PRESERVATION_GUARANTEE_INSURANCE:
        base = f"为保障本次财产保全依法实施，申请人拟通过{provider or '具备资质的保险机构'}投保诉讼财产保全责任保险并提交保单保函作为担保"
        return f"{base}（{detail}）。" if detail else f"{base}。"
    if mode == PRESERVATION_GUARANTEE_CASH:
        return f"为保障本次财产保全依法实施，申请人愿依贵院通知提供现金／银行保证金担保：{detail}。"
    if mode == PRESERVATION_GUARANTEE_OWN_PROPERTY:
        return f"为保障本次财产保全依法实施，申请人愿以其自有财产提供担保：{detail}。"
    if mode == PRESERVATION_GUARANTEE_THIRD_PARTY:
        who = f"由{provider}提供" if provider else "由第三人提供"
        return f"为保障本次财产保全依法实施，申请人{who}财产或信用担保：{detail}。"
    if mode == PRESERVATION_GUARANTEE_EXEMPTION:
        extra = f"（说明：{detail}）" if detail else ""
        return (
            f"申请人依据《最高人民法院关于人民法院办理财产保全案件若干问题的规定》第九条规定，申请免予提供担保{extra}。"
            "是否准予免除担保，以贵院审查裁定为准；如贵院要求补充担保，申请人将按期提供。"
        )
    return ""


def _clues_paragraph(config: PreservationApplication) -> str:
    if config.clues_mode == PRESERVATION_CLUES_SPECIFIC:
        lines = ["财产线索清单："]
        for idx, row in enumerate(config.clues or (), 1):
            c_type = str(row.get("clue_type", "") or "").strip()
            label = PRESERVATION_CLUE_TYPE_LABELS.get(c_type, c_type or "具体财产")
            ident = _strip_trailing_punct(row.get("identifier", ""))
            detail = _strip_trailing_punct(row.get("detail", ""))
            entry = f"（{idx}）{label}：{ident}"
            if detail:
                entry += f"（备注：{detail}）"
            lines.append(entry)
        return "\n\n".join(lines)
    if config.clues_mode == PRESERVATION_CLUES_NETWORK:
        reason = _strip_trailing_punct(config.network_inquiry_reason)
        return (
            "依据《最高人民法院关于人民法院办理财产保全案件若干问题的规定》第十一条规定，"
            f"因{reason}，申请人客观上暂无法掌握被申请人名下明确具体的财产线索，"
            "特申请贵院通过网络执行查控系统查询被申请人名下财产并采取相应保全措施。"
            "是否准许及具体查询范围以贵院审查决定为准。"
        )
    return ""


def build_preservation_document(model):
    """Build the layout-independent IR for a litigation property preservation application."""
    raw_config = getattr(model, "preservation", None)
    config = (
        raw_config
        if isinstance(raw_config, PreservationApplication)
        else PreservationApplication.from_dict(raw_config)
    )
    all_defendants = list(model.party_manager.defendants)
    indices, err = resolve_target_defendants(model, config.target_defendant_indices)
    if err:
        raise ValueError(err)
    target_defendants = [all_defendants[i] for i in indices]
    target_names = "、".join(
        (getattr(d, "name", "") or "").strip()
        for d in target_defendants
        if (getattr(d, "name", "") or "").strip()
    )
    target_phrase = f"被申请人{target_names}" if target_names else "被申请人"
    amount_str = _format_preservation_amount(config.amount)
    amount_phrase = f"价值人民币 {amount_str} 元的财产" if amount_str else "相应价值的财产"

    if config.clues_mode == PRESERVATION_CLUES_SPECIFIC:
        claim = f"请求人民法院依法查封、扣押、冻结{target_phrase}名下{amount_phrase}（详见下文财产线索清单）。"
    elif config.clues_mode == PRESERVATION_CLUES_NETWORK:
        claim = (
            f"请求人民法院依法查封、扣押、冻结{target_phrase}名下{amount_phrase}，"
            "并同步申请通过网络执行查控系统查询被申请人名下财产。"
        )
    else:
        claim = f"请求人民法院依法查封、扣押、冻结{target_phrase}名下{amount_phrase}。"

    case_name = str(getattr(model, "case_type_name", "") or "民事纠纷").strip()
    intro = (
        f"申请人诉{target_phrase}{case_name}一案，已依法向贵院提起民事诉讼，"
        f"现依据《中华人民共和国民事诉讼法》第一百零三条、第一百零五条及有关司法解释，在诉讼中申请对{target_phrase}名下"
        + (f"价值人民币 {amount_str} 元范围内的" if amount_str else "相应范围内的")
        + "财产采取保全措施。"
    )
    exceed = _strip_trailing_punct(config.exceed_explanation)
    if exceed:
        intro += f"关于申请保全金额构成说明：{exceed}。"

    fact_parts = [intro]
    urgency = _strip_trailing_punct(config.urgency_facts)
    if urgency:
        fact_parts.append(f"保全必要性与事实理由：{urgency}。")
    guarantee_para = _guarantee_paragraph(config)
    if guarantee_para:
        fact_parts.append(guarantee_para)
    clues_para = _clues_paragraph(config)
    if clues_para:
        fact_parts.append(clues_para)
    fact_parts.append(
        "申请人已充分知悉《中华人民共和国民事诉讼法》第一百零八条关于申请财产保全有错误应当赔偿被申请人损失的法律规定，"
        "特此向贵院提出诉讼中财产保全申请，请依法审查裁定。"
    )
    facts_text = "\n\n".join(fact_parts)
    signer_name, statutory_rep_name = _statutory_footer(model)
    return PleadingDocument(
        title="财 产 保 全 申 请 书",
        parties=_build_party_lines(
            model,
            plaintiff_label="申请人",
            defendant_label="被申请人",
            agent_label="委托诉讼代理人",
            include_statutory_reps=True,
            include_third_parties=False,
            defendants_override=target_defendants,
        ),
        claim_heading="请求事项：",
        claims=(claim,),
        facts_heading="事实与理由：",
        facts_text=facts_text,
        fact_paragraphs=_fact_paragraphs(facts_text),
        appendix="附：本申请书副本1份及担保、财产线索相关材料（具体份数及保全申请费以受诉法院核定为准）。",
        recipient=str(getattr(model, "court_name", "") or ""),
        signer_label="申请人",
        signer_name=signer_name,
        statutory_rep_name=statutory_rep_name,
        compact=False,
    )


@dataclass(frozen=True)
class EvidenceDocument:
    title: str
    headers: tuple[str, ...]
    rows: tuple[tuple[str, ...], ...]
    empty_note: str


def build_evidence_document(model):
    """Use only the confirmed rows already collected by the model builder."""
    rows = tuple(
        (str(index), str(item.name or ""), str(item.target or ""), str(getattr(item, "note", "") or ""))
        for index, item in enumerate(getattr(model, "evidences", ()) or (), 1)
    )
    return EvidenceDocument(
        title="证 据 清 单",
        headers=("序号", "证据名称", "证明对象/目的", "备注"),
        rows=rows,
        empty_note="" if rows else "本清单暂无证据条目。可核对后在下表补充。",
    )


@dataclass(frozen=True)
class AddressBlock:
    rows: tuple[tuple[str, str], ...]
    confirmation: str
    date_label: str = "日期："


@dataclass(frozen=True)
class AddressDocument:
    title: str
    introduction: str
    blocks: tuple[AddressBlock, ...]


def build_address_document(model):
    """Resolve service contacts and the source of each address once for both renderers."""
    introduction = (
        "为便于人民法院依法送达诉讼文书，当事人现确认以下送达地址信息真实、准确。"
        "下列表格逐一列示向导中已填写的当事人；每一名当事人应分别确认自己的送达地址，"
        "不能以其中一名当事人的地址代表其他当事人。送达地址来源栏区分当事人确认、"
        "他人提供线索和未确认；他人提供线索不等于当事人确认。"
    )
    entries = []
    rep_by_plaintiff = {}
    for rep in getattr(model, "statutory_representatives", ()) or ():
        if not (getattr(rep, "name", "") or "").strip():
            continue
        indices = getattr(rep, "plaintiff_indices", None) or (getattr(rep, "plaintiff_index", 0),)
        for p_idx in indices:
            rep_by_plaintiff[p_idx] = rep
    for role, members in (
        ("原告", model.party_manager.plaintiffs),
        ("被告", model.party_manager.defendants),
        ("第三人", getattr(model.party_manager, "third_parties", ())),
    ):
        for idx, party in enumerate(members, 1):
            label = role if len(members) == 1 else f"{role}{idx}"
            rep = rep_by_plaintiff.get(idx - 1) if role == "原告" else None
            entries.append((label, party, rep))

    labels = (
        "当事人",
        "姓名/名称",
        "证件号码/统一社会信用代码",
        "联系电话",
        "送达地址",
        "送达地址来源",
        "备注",
    )

    if not entries:
        entries = [("（未填写当事人）", None, None)]

    blocks = []
    for label, party, rep in entries:
        note_text = "如地址、电话变更，应及时书面告知人民法院。"
        confirm_text = "确认人（本人或有权代收人）："
        if party is None:
            name = id_number = phone = addr = ""
            source_text = SERVICE_ADDRESS_SOURCE_LABELS["unconfirmed"]
        else:
            name = getattr(party, "name", "") or ""
            if getattr(party, "is_company", False):
                id_number = getattr(party, "credit_code", "") or ""
            else:
                id_number = getattr(party, "id_number", "") or ""
            phone = getattr(party, "phone", "") or ""
            addr = getattr(party, "address", "") or ""
            source_key = getattr(party, "service_address_source", "unconfirmed")
            if rep is not None:
                rep_name = (getattr(rep, "name", "") or "").strip()
                rep_rel = (getattr(rep, "relation", "") or "").strip()
                if not phone and (getattr(rep, "phone", "") or "").strip():
                    phone = (getattr(rep, "phone", "") or "").strip()
                if not addr and (getattr(rep, "address", "") or "").strip():
                    addr = (getattr(rep, "address", "") or "").strip()
                    source_key = getattr(rep, "service_address_source", source_key)
                rel_part = f"（{rep_rel}）" if rep_rel else ""
                rep_indices = getattr(rep, "plaintiff_indices", None) or (getattr(rep, "plaintiff_index", 0),)
                is_shared_multi = len(rep_indices) > 1 and len(model.party_manager.plaintiffs) > 1
                rep_title = "共同法定代理人" if is_shared_multi else "法定代理人"
                note_text = (
                    f"未成年原告由{rep_title}{rep_name}{rel_part}代为接收并确认送达地址；"
                    "如地址、电话变更，应及时书面告知人民法院。"
                )
                if is_shared_multi:
                    confirm_text = f"确认人（各未成年原告之共同法定代理人{rep_name}代为确认）："
                else:
                    confirm_text = f"确认人（未成年原告之法定代理人{rep_name}代为确认）："
            source_text = SERVICE_ADDRESS_SOURCE_LABELS.get(
                source_key,
                SERVICE_ADDRESS_SOURCE_LABELS["unconfirmed"],
            )
        values = (label, name, id_number, phone, addr, source_text, note_text)
        blocks.append(AddressBlock(tuple(zip(labels, values, strict=True)), confirm_text))

    return AddressDocument("送 达 地 址 确 认 书", introduction, tuple(blocks))


__all__ = [
    "AddressBlock",
    "AddressDocument",
    "EvidenceDocument",
    "build_address_document",
    "build_evidence_document",
    "PartyLine",
    "PleadingDocument",
    "birth_text",
    "build_arbitration_document",
    "build_complaint_document",
    "build_preservation_document",
    "ethnicity_text",
    "format_agent_text",
    "format_party_line",
    "format_statutory_rep_text",
    "rep_plaintiff_names",
]
