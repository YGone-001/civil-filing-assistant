"""Preflight the selected case's stored text/capacity without mutating widgets.

Use the same field declarations and raw draft capture as manual saving. This
is a technical input-bound check, not substantive legal eligibility; numeric
and full-date semantics are assessed separately on the active export model.
"""
from PySide6.QtWidgets import QScrollArea, QWidget

from models.text_contract import (
    AGENT_TEXT_LIMITS as _AGENT_TEXT_LIMITS, EVIDENCE_TEXT_LIMITS,
    MAX_EVIDENCE_ROWS, MAX_PARTIES_PER_SIDE, MAX_REPAYMENT_ROWS,
    PARTY_TEXT_LIMITS, REPAYMENT_TEXT_LIMITS, text_contract_error,
)
from models.constants import (
    DISBURSEMENT_TEXT_LIMITS, LABOR_SERVICE_PAYMENT_TEXT_LIMITS,
    LOAN_GUARANTOR_TEXT_LIMITS, MAX_DISBURSEMENT_ROWS,
    MAX_LABOR_SERVICE_PAYMENTS, MAX_PRESERVATION_CLUES,
    PRESERVATION_CLUE_TEXT_LIMITS, PRESERVATION_TEXT_LIMITS,
    RENTAL_OBLIGATION_TEXT_LIMITS, STATUTORY_REP_TEXT_LIMITS,
)
from models.field_registry import TEXT_FIELDS
from presenters.case_checks import ExportNotice
from views.draft_io import capture_draft, claim_page


_PARTY_FIELDS = {
    "id_number": "id", "address": "addr", "legal_representative": "legal_rep",
    "birth_date": "birth",
}
_ROLES = ("原告", "被告", "第三人")
_SIDES = ("plaintiffs", "defendants", "third_parties")
_ROW_FIELDS = {
    "name": "名称", "target": "证明目的", "date": "日期", "amount": "金额",
    "method": "方式", "note": "备注", "voucher": "凭证", "capacity": "身份",
    "duty": "义务", "scope": "范围", "rent_share": "租金份额",
    "guarantee_date": "保证日期", "guarantee_period_text": "保证期间",
    "guarantee_scope": "保证范围", "guarantee_type": "保证方式",
    "guarantee_period_mode": "保证期间模式",
    "gender": "性别", "birth_date": "出生日期", "ethnicity": "民族",
    "relation": "与原告关系", "qualification_basis": "代理资格依据",
    "id_type": "证件类型", "id_number": "证件号码", "phone": "联系电话",
    "address": "地址", "service_address_source": "送达地址来源",
    "clue_type": "线索类型", "identifier": "线索标识", "detail": "线索详情",
    "exceed_explanation": "超出说明", "guarantee_provider": "担保人",
    "guarantee_detail": "担保详情", "network_inquiry_reason": "网络查控理由",
    "urgency_facts": "紧急情况",
}
_CLAIM_ROWS = (
    ("repayments", "还款记录", MAX_REPAYMENT_ROWS, REPAYMENT_TEXT_LIMITS, "repayment_table"),
    ("loan_disbursements", "放款记录", MAX_DISBURSEMENT_ROWS, DISBURSEMENT_TEXT_LIMITS, "disbursement_table"),
    ("loan_guarantors", "保证人记录", MAX_PARTIES_PER_SIDE, LOAN_GUARANTOR_TEXT_LIMITS, "guarantor_mode_combo"),
    ("rental_obligations", "被告义务记录", MAX_PARTIES_PER_SIDE, RENTAL_OBLIGATION_TEXT_LIMITS, ""),
    ("statutory_representatives", "法定代理人记录", 1, STATUTORY_REP_TEXT_LIMITS, ""),
    ("support_payments", "实付记录", MAX_REPAYMENT_ROWS, REPAYMENT_TEXT_LIMITS, "payment_table"),
    ("labor_service_payments", "已付记录", MAX_LABOR_SERVICE_PAYMENTS, LABOR_SERVICE_PAYMENT_TEXT_LIMITS, "payment_table"),
)


def _label(widget, fallback):
    return widget.accessibleName() or fallback if isinstance(widget, QWidget) else fallback


def _notice(target, label, reason, *, limit=None, key=""):
    if reason == "超出允许的长度上限。":
        reason = f"最多允许 {limit} 个字符，请缩短后重试。"
    message = f"{label}：{reason} 原填写内容已保留。"
    return ExportNotice("输入内容需核对", message, target=target, focus_key=key)


def _text_issue(value, limit, target, label, key):
    reason = text_contract_error(value, limit)
    return _notice(target, label, reason, limit=limit, key=key) if reason else None


def _rows_issue(rows, title, maximum, limits, target, focus):
    if len(rows) > maximum:
        return _notice(target, title, f"最多允许 {maximum} 条，请核对并处理超出的记录。", key=focus)
    for i, row in enumerate(rows):
        for field, limit in limits.items():
            issue = _text_issue(row.get(field, ""), limit, target,
                                f"{title}第 {i+1} 条·{_ROW_FIELDS.get(field, field)}", focus)
            if issue:
                return issue
    return None


def first_input_limit_notice(wizard, *, target=None):
    """One fresh storage-compatible limit notice for the selected case.

    Limits intentionally cover retained raw inputs for the current case,
    including unfinished/unconfirmed rows; other case routes are not scanned.
    No draft is saved and no correction, deletion or confirmation is implicit.
    """
    payload = capture_draft(wizard)
    party_page = wizard.party_page
    page = claim_page(wizard, payload["case_type"])
    if target in (None, "party"):
        for kind, side in enumerate(_SIDES):
            rows = payload["parties"][side]
            if len(rows) > MAX_PARTIES_PER_SIDE:
                return _notice("party", _ROLES[kind], f"最多允许 {MAX_PARTIES_PER_SIDE} 人，请核对当事人卡片。", key=f"limit:party-role:{kind}")
            for i, record in enumerate(rows):
                card = party_page.party_widgets(kind)[i]
                for field, limit in PARTY_TEXT_LIMITS.items():
                    widget_key = _PARTY_FIELDS.get(field, field)
                    widget = card.get(widget_key)
                    label = _label(widget, f"{_ROLES[kind]} {i+1}·{_ROW_FIELDS.get(field, field)}")
                    if not label.startswith(_ROLES[kind]):
                        label = f"{_ROLES[kind]} {i+1}·{label}"
                    issue = _text_issue(record[field], limit, "party", label,
                                        f"limit:party:{kind}:{i}:{widget_key}")
                    if issue:
                        return issue
                    if field == "credit_code":
                        utf16_limit = widget.property("draftUtf16Limit") if isinstance(widget, QWidget) else None
                        if isinstance(utf16_limit, int) and len(record[field].encode("utf-16-le")) // 2 > utf16_limit:
                            return _notice("party", label,
                                           f"最多支持 {utf16_limit} 位（罕见扩展字符按两位计），请核对。",
                                           key=f"limit:party:{kind}:{i}:{widget_key}")
        agent = payload["agent"]
        if agent is not None:
            for field, limit in _AGENT_TEXT_LIMITS.items():
                widget = party_page._agent_widgets.get(field)
                issue = _text_issue(agent[field], limit, "party", _label(widget, f"代理人·{field}"),
                                    f"limit:agent:{field}")
                if issue:
                    return issue
    if target in (None, "claim"):
        for spec in TEXT_FIELDS[payload["case_type"]]:
            widget = getattr(page, spec.widget)
            issue = _text_issue(payload["fields"][spec.key], spec.limit, "claim",
                                _label(widget, spec.key), f"limit:claim:{spec.widget}")
            if issue:
                return issue
        for key, title, maximum, limits, widget in _CLAIM_ROWS:
            issue = _rows_issue(payload[key], title, maximum, limits, "claim", f"limit:claim:{widget}")
            if issue:
                return issue
    if target in (None, "evidence"):
        rows = payload["evidence"]["rows"]
        if len(rows) > MAX_EVIDENCE_ROWS:
            return _notice("evidence", "证据清单", f"最多允许 {MAX_EVIDENCE_ROWS} 条，请核对证据列表。", key="limit:evidence:0:0")
        for i, row in enumerate(rows):
            for col, (field, limit) in enumerate(EVIDENCE_TEXT_LIMITS.items()):
                issue = _text_issue(row[field], limit, "evidence",
                                    f"证据第 {i+1} 条·{_ROW_FIELDS[field]}", f"limit:evidence:{i}:{col}")
                if issue:
                    return issue
    if target in (None, "configure"):
        data = payload["preservation"]
        for field, limit in PRESERVATION_TEXT_LIMITS.items():
            issue = _text_issue(data[field], limit, "configure",
                                f"财产保全·{_ROW_FIELDS.get(field, field)}", "limit:preservation")
            if issue:
                return issue
        return _rows_issue(data["clues"], "财产线索", MAX_PRESERVATION_CLUES,
                           PRESERVATION_CLUE_TEXT_LIMITS, "configure", "limit:preservation")
    return None


def focus_input_limit(wizard, focus_key):
    """Focus a known input or an honest enclosing page/section, not another field."""
    if not focus_key.startswith("limit:"):
        return False
    parts = focus_key.split(":")
    target = parts[1]
    if target == "preservation":
        wizard.export_page.open_preservation_dialog()
        return True
    if target == "party-role":
        wizard._jump_to_step(2)
        if wizard.currentPage() is wizard.party_page:
            wizard.party_page.jump_to_role(int(parts[2]))
        return True
    if target in ("party", "agent"):
        wizard._jump_to_step(2)
        page = wizard.party_page
        if wizard.currentPage() is not page:
            return True
        if target == "agent":
            widget = page._agent_widgets.get(parts[2])
        else:
            kind, index = int(parts[2]), int(parts[3])
            cards = page.party_widgets(kind)
            if index >= len(cards):
                page.jump_to_role(kind)
                return True
            card = cards[index]
            page._set_party_collapsed(card, False)
            widget = card.get(parts[4])
            if isinstance(widget, QWidget) and not widget.isVisibleTo(page):
                page._set_optional_expanded(card, True)
            if not isinstance(widget, QWidget) or not widget.isVisibleTo(page):
                widget = card["optional_toggle_btn"]
        if isinstance(widget, QWidget) and widget.isVisibleTo(page):
            page.scroll_layout.activate()
            widget.setFocus()
            page.scroll_area.ensureWidgetVisible(widget)
        return True
    if target == "evidence":
        wizard._jump_to_step(4)
        table = wizard.evidence_page.table
        if wizard.currentPage() is wizard.evidence_page:
            row, column = int(parts[2]), int(parts[3])
            if 0 <= row < table.rowCount():
                table.setCurrentCell(row, column)
                item = table.item(row, column)
                if item is not None:
                    table.scrollToItem(item)
            table.setFocus()
        return True
    if target == "claim":
        wizard._jump_to_step(3)
        page = wizard.currentPage()
        widget = getattr(page, parts[2], None)
        if isinstance(widget, QWidget) and widget.isVisibleTo(page) and widget.isEnabled():
            widget.setFocus()
            wizard.export_page._sync_claim_section(page, widget)
            parent = widget.parentWidget()
            while parent is not None and parent is not page:
                if isinstance(parent, QScrollArea):
                    parent.ensureWidgetVisible(widget)
                    break
                parent = parent.parentWidget()
        else:
            wizard.export_page._claim_focus(page, "")
        return True
    return False
