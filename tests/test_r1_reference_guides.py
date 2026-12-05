# File: tests/test_r1_reference_guides.py
# Purpose: Tests for R1 page-only collapsible checklists (rental/divorce),
#          preservation-fee anti-duplication reminder, and zero doc/draft leakage.
# Encoding: UTF-8
"""Verify R1 page-only checklists and preservation-fee reminders stay out of exports."""

import json
import os
from pathlib import Path

import pytest

from drafts import SCHEMA_VERSION
from helpers import docx_all_text, make_wizard, prepare_case
from presenters.main_presenter import MainPresenter
from presenters.model_builder import build_case_model
from utils.document_preview import build_complaint_text
from views.draft_io import capture_draft, has_meaningful_session


@pytest.mark.parametrize(
    ("case_type", "page_attr", "expand_text", "collapse_text", "required_phrases", "leak_probe"),
    [
        (
            "rental",
            "rental_claim_page",
            "展开租赁专项费用与承租人核对提示",
            "收起租赁专项费用与承租人核对提示",
            (
                "代垫水电、燃气、物业等费用",
                "不定期租赁",
                "第七百一十条",
                "正常损耗",
                "2026 年 12 月 2 日",
            ),
            "租赁专项费用与承租人核对提示",
        ),
        (
            "divorce",
            "divorce_claim_page",
            "展开离婚专项请求与共同债务核对提示",
            "收起离婚专项请求与共同债务核对提示",
            (
                "不能对抗外部债权人",
                "离婚诉讼同时提出",
                "第二十一条",
                "第二十二条",
                "2026 年 12 月 2 日",
            ),
            "离婚专项请求与共同债务核对提示",
        ),
    ],
)
def test_collapsible_reference_panel_is_page_only_and_never_leaks(
    qapp,
    monkeypatch,
    tmp_path,
    case_type,
    page_attr,
    expand_text,
    collapse_text,
    required_phrases,
    leak_probe,
):
    """Collapsible checklists toggle cleanly, keep drafts clean, and never enter DOCX."""
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    monkeypatch.setattr(os.path, "expanduser", lambda *a, **k: str(home))
    wizard, presenter = make_wizard()
    page = getattr(wizard, page_attr)

    assert page.special_claims_ref_panel.isHidden() is False
    assert page.special_claims_ref_toggle.isCheckable() is True
    assert page.special_claims_ref_toggle.isChecked() is False
    assert page.special_claims_ref_toggle.text() == expand_text
    assert page.special_claims_ref_body.isHidden() is True
    assert page.special_claims_ref_toggle.accessibleName()

    body_text = page.special_claims_ref_body.text()
    for phrase in required_phrases:
        assert phrase in body_text, phrase

    # Expanding or collapsing alone must never flag a session as having user data.
    assert has_meaningful_session(wizard) is False
    page.special_claims_ref_toggle.setChecked(True)
    assert page.special_claims_ref_toggle.text() == collapse_text
    assert page.special_claims_ref_body.isHidden() is False
    assert has_meaningful_session(wizard) is False

    prepare_case(wizard, case_type)
    page.special_claims_ref_toggle.setChecked(True)

    draft_json = json.dumps(capture_draft(wizard), ensure_ascii=False)
    assert leak_probe not in draft_json
    assert "以下内容仅用于您在页面自行核对" not in draft_json

    model = build_case_model(wizard)
    preview_text = build_complaint_text(model)
    assert leak_probe not in preview_text
    assert "以下内容仅用于您在页面自行核对" not in preview_text

    assert presenter.attempt_finish() == MainPresenter.FINISH_SUCCESS
    docs = sorted(Path(home).rglob("*.docx"))
    assert len(docs) == 3
    for doc_path in docs:
        text = docx_all_text(doc_path)
        assert leak_probe not in text
        assert "以下内容仅用于您在页面自行核对" not in text
        assert "财产保全申请费" not in text


@pytest.mark.parametrize(
    "page_attr",
    [
        "loan_claim_page",
        "contract_claim_page",
        "property_claim_page",
        "rental_claim_page",
        "divorce_claim_page",
        "child_support_claim_page",
    ],
)
def test_civil_pages_show_preservation_fee_anti_duplication_hint(qapp, page_attr):
    wizard, _ = make_wizard()
    page = getattr(wizard, page_attr)
    hint_text = page.supplement_hint.text()
    assert "财产保全申请费" in hint_text
    assert "《诉讼费用交纳办法》第10、14、29条" in hint_text


def test_labor_page_omits_civil_preservation_fee_hint_and_schema_is_current(qapp):
    wizard, _ = make_wizard()
    assert "财产保全申请费" not in wizard.labor_claim_page.supplement_hint.text()
    assert SCHEMA_VERSION == 16
