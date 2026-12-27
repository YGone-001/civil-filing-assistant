# File: utils/document_preview.py
# Purpose: Render the case model as a document-style HTML/text preview.
# Encoding: UTF-8
"""On-screen rendering of pleadings and supporting documents before export.

The exported Word file remains authoritative. Both this module and
:mod:`utils.doc_generator` consume the same :mod:`models.document_ir`
content so preview and DOCX cannot drift apart.
Every user-provided value is HTML-escaped before it reaches the HTML preview.
"""

import html

from models.document_ir import (
    build_address_document,
    build_arbitration_document,
    build_complaint_document,
    build_evidence_document,
    build_preservation_document,
)


def _escape(value):
    return html.escape(str(value or ""))


def _render_text(ir):
    lines = [ir.title, ""]
    for item in ir.parties:
        lines.append(f"{item.label}：{item.content}")

    lines.extend(["", ir.claim_heading])
    for index, claim in enumerate(ir.claims, 1):
        lines.append(f"{index}. {claim}")

    lines.extend(["", ir.facts_heading, ir.facts_text])

    if ir.appendix:
        lines.extend(["", ir.appendix])

    if (ir.statutory_rep_name or "").strip():
        lines.extend([
            "",
            "此致",
            str(ir.recipient or ""),
            "",
            f"{ir.signer_label}：{ir.signer_name}",
            "法定代理人（代签）：",
            "年   月   日",
        ])
    else:
        lines.extend(["", "此致", str(ir.recipient or ""), "", f"{ir.signer_label}：", "年   月   日"])
    return "\n".join(lines)


def build_complaint_text(model):
    """Return a plain-text rendering of the complaint for tests/fallbacks."""
    return _render_text(build_complaint_document(model))


def build_arbitration_text(model):
    """Return a plain-text rendering of the labour arbitration application."""
    return _render_text(build_arbitration_document(model))


def build_preservation_text(model):
    """Return a plain-text rendering of the property preservation application."""
    return _render_text(build_preservation_document(model))


def build_evidence_text(model):
    ir = build_evidence_document(model)
    lines = [ir.title, ir.empty_note, "\t".join(ir.headers)]
    lines.extend("\t".join(row) for row in ir.rows)
    return "\n".join(lines)


def build_address_text(model):
    ir = build_address_document(model)
    lines = [ir.title, ir.introduction]
    for block in ir.blocks:
        lines.extend(f"{label}：{value}" for label, value in block.rows)
        lines.extend((block.confirmation, block.date_label, ""))
    return "\n".join(lines)


def _render_html(ir):
    party_html = "\n".join(
        f'<p class="party"><span class="label">{_escape(item.label)}：</span>{_escape(item.content)}</p>'
        for item in ir.parties
    )

    # Qt's HTML engine does not apply the CSS ``text-indent`` property, so the
    # conventional two-character first-line indent is rendered with ideographic
    # spaces. This affects the preview only; the DOCX keeps real paragraph
    # indentation.
    indent = "&#12288;&#12288;"
    claims_html = "\n".join(
        f'<p class="claim">{indent}{index}. {_escape(claim)}</p>'
        for index, claim in enumerate(ir.claims, 1)
    )

    facts_html = "\n".join(
        f'<p class="body">{indent}{_escape(part).replace(chr(10), "<br/>")}</p>'
        for part in ir.fact_paragraphs
    )
    appendix_html = f'<p class="appendix">{indent}{_escape(ir.appendix)}</p>' if ir.appendix else ""
    destination = _escape(ir.recipient)

    body = f"""
    {party_html}
    <p class="heading">{_escape(ir.claim_heading)}</p>
    {claims_html}
    <p class="heading">{_escape(ir.facts_heading)}</p>
    {facts_html}
    {appendix_html}
    <p class="court">此致</p>
    <p class="court">{destination}</p>
    <div class="signature">
        {f'<p>{_escape(ir.signer_label)}：{_escape(ir.signer_name)}</p><p>法定代理人（代签）：</p>' if (ir.statutory_rep_name or '').strip() else f'<p>{_escape(ir.signer_label)}：</p>'}
        <p>年&nbsp;&nbsp;&nbsp;月&nbsp;&nbsp;&nbsp;日</p>
    </div>"""
    return _page_html(ir.title, body)


def _page_html(title, body):
    return f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8"/>
<style>
    body {{
        margin: 0;
        padding: 16px 18px;
        background-color: #FFFFFF;
        color: #111827;
        font-family: "FangSong", "FangSong_GB2312", "STFangsong", "SimSun", serif;
        font-size: 12pt;
        line-height: 1.9;
    }}
    .page {{
        background-color: #FFFFFF;
        border: 1px solid #CBD5E1;
        padding: 26px 36px 36px 36px;
    }}
    .preview-note {{
        margin: 0 0 18px 0;
        padding: 0 0 8px 0;
        border-bottom: 1px solid #E5E7EB;
        font-family: "Microsoft YaHei UI", "Microsoft YaHei", sans-serif;
        font-size: 9pt;
        color: #64748B;
        text-align: center;
    }}
    h1 {{
        margin: 0 0 24px 0;
        font-family: "SimSun", "Songti SC", serif;
        font-size: 21pt;
        font-weight: normal;
        text-align: center;
        letter-spacing: 2px;
    }}
    p {{
        margin: 0 0 6px 0;
    }}
    .party {{
        text-indent: 0;
    }}
    .label, .heading {{
        font-family: "SimHei", "Microsoft YaHei", sans-serif;
    }}
    .heading {{
        margin-top: 18px;
        margin-bottom: 8px;
    }}
    .claim, .body, .appendix {{
        text-align: justify;
    }}
    .appendix {{
        margin-top: 14px;
    }}
    .court {{
        text-indent: 0;
    }}
    .signature {{
        margin-top: 28px;
        text-align: right;
    }}
    .signature p {{
        margin-bottom: 10px;
    }}
    table {{
        border-collapse: collapse;
        margin: 10px 0;
        font-size: 11pt;
    }}
    th, td {{
        border: 1px solid #CBD5E1;
        vertical-align: middle;
        line-height: 1.45;
    }}
    th {{
        background-color: #EFF4F8;
        font-family: "Microsoft YaHei UI", sans-serif;
        font-size: 10pt;
        color: #24455A;
        text-align: left;
    }}
</style>
</head>
<body>
<div class="page">
    <p class="preview-note">初稿近似预览 · 最终字体、表格与分页以导出的 Word 文件为准</p>
    <h1>{_escape(title)}</h1>
    {body}
</div>
</body>
</html>"""


def build_complaint_html(model):
    """Return a self-contained HTML rendering with an A4-like page frame."""
    return _render_html(build_complaint_document(model))


def build_arbitration_html(model):
    """Return a self-contained HTML rendering of the arbitration application."""
    return _render_html(build_arbitration_document(model))


def build_preservation_html(model):
    """Return a self-contained HTML rendering of the property preservation application."""
    return _render_html(build_preservation_document(model))


def _cell_html(text):
    return _escape(text).replace("\n", "<br/>")


def build_evidence_html(model):
    ir = build_evidence_document(model)
    headings = "".join(
        f'<th width="{width}%">{_escape(label)}</th>'
        for label, width in zip(ir.headers, (13, 27, 45, 15), strict=True)
    )
    rows = "".join(
        "<tr>" + "".join(f"<td>{_cell_html(value)}</td>" for value in row) + "</tr>"
        for row in ir.rows
    )
    note = f"<p>{_escape(ir.empty_note)}</p>" if ir.empty_note else ""
    return _page_html(
        ir.title, f'{note}<table width="100%" cellspacing="0" cellpadding="6">'
        f"<tr>{headings}</tr>{rows}</table>",
    )


def build_address_html(model):
    ir = build_address_document(model)
    parts = [f'<p class="body">{_escape(ir.introduction)}</p>']
    for block in ir.blocks:
        parts.append('<table width="100%" cellspacing="0" cellpadding="6">')
        parts.extend(
            f'<tr><th width="35%">{_escape(label)}</th><td>{_cell_html(value)}</td></tr>'
            for label, value in block.rows
        )
        parts.append(f"</table><p>{_escape(block.confirmation)}</p><p>{_escape(block.date_label)}</p>")
    return _page_html(ir.title, "".join(parts))
