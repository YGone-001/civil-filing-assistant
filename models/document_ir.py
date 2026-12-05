# File: models/document_ir.py
# Purpose: Layout-independent intermediate representation for pleadings shared by
#          Word export and HTML/text preview.
# Encoding: UTF-8
"""Unified pleading intermediate representation (pure Python, no Qt, no python-docx)."""

from dataclasses import dataclass

from models.case_model import RentalCaseModel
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

    recipient_groups = [(defendant_label, model.party_manager.defendants)]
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


__all__ = [
    "PartyLine",
    "PleadingDocument",
    "birth_text",
    "build_arbitration_document",
    "build_complaint_document",
    "ethnicity_text",
    "format_agent_text",
    "format_party_line",
    "format_statutory_rep_text",
    "rep_plaintiff_names",
]
