# File: tests/test_supplement_fields.py
# Purpose: Optional user-supplied claims/facts across UI, model, draft and DOCX.
# Encoding: UTF-8

import pytest
from docx import Document
from PySide6.QtWidgets import QPlainTextEdit

from drafts import schema
from helpers import make_wizard, prepare_case
from models.case_model import LoanCaseModel
from presenters.model_builder import build_case_model
from utils.doc_generator import DocumentGenerator
from utils.document_preview import build_complaint_html, build_complaint_text
from views.draft_io import apply_draft, capture_draft
from views.pages.common import find_amount_placeholders, has_amount_placeholder


@pytest.mark.parametrize(
    "page_attr,prefix",
    (
        ("loan_claim_page", "loan"),
        ("contract_claim_page", "c"),
        ("property_claim_page", "p"),
        ("labor_claim_page", "l"),
        ("divorce_claim_page", "d"),
        ("rental_claim_page", "r"),
    ),
)
def test_every_claim_page_exposes_supplement_fields(qapp, page_attr, prefix):
    wizard, _ = make_wizard()
    page = getattr(wizard, page_attr)
    assert isinstance(page.extra_claims, QPlainTextEdit)
    assert isinstance(page.extra_facts, QPlainTextEdit)
    assert wizard.field(f"{prefix}_extra_claims") == ""
    assert wizard.field(f"{prefix}_extra_facts") == ""


def test_model_inserts_extra_claims_before_the_cost_claim_and_appends_facts():
    model = LoanCaseModel()
    model.has_repayment = False
    model.extra_claims = [
        "判令被告支付律师费人民币1000元；",
        "   ",
        "判令被告承担本案保全费",
    ]
    model.extra_facts = "另：被告曾书面确认欠款。"

    claims = model.all_claims()
    assert claims[-1] == model.LITIGATION_COST_CLAIM
    assert "判令被告支付律师费人民币1000元；" in claims
    assert "判令被告承担本案保全费；" in claims
    assert claims.index("判令被告承担本案保全费；") < len(claims) - 1

    facts = model.all_facts()
    assert facts.endswith("补充说明：另：被告曾书面确认欠款。")


def test_empty_supplements_leave_generated_content_unchanged():
    model = LoanCaseModel()
    model.has_repayment = False
    model.principal_amount = "1000"
    assert model.all_claims() == model.render_claims()
    assert model.all_facts() == model.render_facts()


def test_model_builder_reads_the_page_supplements(qapp):
    wizard, _ = make_wizard()
    prepare_case(wizard, "contract")
    page = wizard.contract_claim_page
    page.extra_claims.setPlainText("判令被告支付律师费\n\n判令被告承担保全费")
    page.extra_facts.setPlainText("另：双方曾对欠款进行对账。")

    model = build_case_model(wizard)
    assert model.extra_claims == ["判令被告支付律师费", "判令被告承担保全费"]
    assert model.extra_facts == "另：双方曾对欠款进行对账。"


def test_preview_includes_supplements(qapp):
    wizard, _ = make_wizard()
    prepare_case(wizard, "loan")
    wizard.loan_claim_page.extra_claims.setPlainText("判令被告支付律师费1000元")
    wizard.loan_claim_page.extra_facts.setPlainText("另：被告曾书面承诺还款。")
    model = build_case_model(wizard)

    text = build_complaint_text(model)
    html = build_complaint_html(model)
    assert "律师费1000元" in text
    assert "补充说明：另：被告曾书面承诺还款。" in text
    assert "律师费1000元" in html
    assert "补充说明：另：被告曾书面承诺还款。" in html


def test_exported_complaint_contains_supplements(qapp, tmp_path):
    wizard, _ = make_wizard()
    prepare_case(wizard, "loan")
    wizard.loan_claim_page.extra_claims.setPlainText("判令被告支付律师费1000元")
    wizard.loan_claim_page.extra_facts.setPlainText("另：被告曾书面承诺还款。")
    model = build_case_model(wizard)

    path = tmp_path / "complaint.docx"
    DocumentGenerator().export_complaint(model, str(path))
    text = "\n".join(paragraph.text for paragraph in Document(str(path)).paragraphs)

    assert "律师费1000元" in text
    assert "补充说明：另：被告曾书面承诺还款。" in text
    assert text.index("律师费1000元") < text.index("本案诉讼费由被告承担")


def test_supplements_survive_draft_capture_and_restore(qapp):
    wizard, _ = make_wizard()
    prepare_case(wizard, "loan")
    wizard.loan_claim_page.extra_claims.setPlainText("判令被告支付律师费1000元")
    wizard.loan_claim_page.extra_facts.setPlainText("另：被告曾书面承诺还款。")

    payload = capture_draft(wizard, resume_page="party")
    document = schema.validate_document(payload)
    assert document.fields["loan_extra_claims"] == "判令被告支付律师费1000元"
    assert document.fields["loan_extra_facts"] == "另：被告曾书面承诺还款。"

    restored, _ = make_wizard()
    apply_draft(restored, document)
    assert restored.loan_claim_page.extra_claims.toPlainText() == (
        "判令被告支付律师费1000元"
    )
    assert restored.loan_claim_page.extra_facts.toPlainText() == (
        "另：被告曾书面承诺还款。"
    )


@pytest.mark.parametrize(
    "text",
    [
        "XXX元",
        "XX元",
        "xxx万元",
        "×××元",
        "____元",
        "____元整",
        "＿＿＿万元",
        "人民币XXX",
        "人民币____",
        "￥XXX",
        "¥____",
        "[金额]元",
        "【待填】元",
        "（金额）万元",
        "判令被告支付律师费人民币XXX元整；",
    ],
)
def test_amount_placeholder_detection_positive(text):
    assert has_amount_placeholder(text) is True
    assert len(find_amount_placeholders(text)) >= 1


@pytest.mark.parametrize(
    "text",
    [
        "",
        "判令被告支付律师费1000元",
        "人民币5000.00元",
        "证据_1：合同复印件",
        "attachment_01.pdf",
        "contract_2026_v1.docx",
        "file_name_元.txt",
        "file__元.txt",
        "evidence__01",
        "doc___2026.pdf",
        "XX公司确认欠款5000元",
        "采购Model X元器件一批",
    ],
)
def test_amount_placeholder_detection_ignores_normal_text_and_filenames(text):
    assert has_amount_placeholder(text) is False
    assert find_amount_placeholders(text) == []


def test_placeholder_reminder_is_non_blocking_and_tracks_both_fields(qapp, tmp_path):
    wizard, _ = make_wizard()
    prepare_case(wizard, "loan")
    page = wizard.loan_claim_page

    assert page.extra_claims_placeholder_hint.isHidden() is True
    assert page.extra_facts_placeholder_hint.isHidden() is True

    page.extra_claims.setPlainText("判令被告支付律师费人民币XXX元；")
    assert page.extra_claims_placeholder_hint.isHidden() is False
    assert "金额占位符" in page.extra_claims_placeholder_hint.text()
    assert page.extra_facts_placeholder_hint.isHidden() is True
    assert page.isComplete() is True
    assert page.validatePage() is True

    page.extra_facts.setPlainText("另有违约损失____元待核算，详见附件evidence_01.pdf。")
    assert page.extra_facts_placeholder_hint.isHidden() is False

    # Raw text still flows to preview, DOCX export, and draft round-trip.
    model = build_case_model(wizard)
    preview = build_complaint_text(model)
    assert "人民币XXX元" in preview
    assert "____元" in preview
    out_path = tmp_path / "placeholder_preserved.docx"
    DocumentGenerator().export_complaint(model, str(out_path))
    exported = "\n".join(p.text for p in Document(str(out_path)).paragraphs)
    assert "人民币XXX元" in exported
    assert "____元" in exported

    payload = capture_draft(wizard, resume_page="party")
    document = schema.validate_document(payload)
    restored, _ = make_wizard()
    apply_draft(restored, document)
    restored_page = restored.loan_claim_page
    assert restored_page.extra_claims.toPlainText() == "判令被告支付律师费人民币XXX元；"
    assert restored_page.extra_claims_placeholder_hint.isHidden() is False
    assert restored_page.extra_facts_placeholder_hint.isHidden() is False

    restored_page.extra_claims.setPlainText("判令被告支付律师费人民币3000元；")
    restored_page.extra_facts.setPlainText("详见附件evidence_01.pdf。")
    assert restored_page.extra_claims_placeholder_hint.isHidden() is True
    assert restored_page.extra_facts_placeholder_hint.isHidden() is True
