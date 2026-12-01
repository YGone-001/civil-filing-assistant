# File: tests/test_supplement_fields.py
# Purpose: Optional user-supplied claims/facts across UI, model, draft and DOCX.
# Encoding: UTF-8

import pytest
from docx import Document
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QDialog, QPlainTextEdit

from drafts import schema
from helpers import make_wizard, prepare_case
from models.case_model import LoanCaseModel
from presenters.model_builder import build_case_model
from utils.doc_generator import DocumentGenerator
from utils.document_preview import build_complaint_html, build_complaint_text
from views import dialogs
from views.draft_io import apply_draft, capture_draft
from views.pages.common import (
    LawyerFeeQuickDialog,
    apply_lawyer_fee_quick_claim,
    find_amount_placeholders,
    has_amount_placeholder,
    validate_positive_money_amount,
)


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


def test_lawyer_fee_quick_fill_pilot_scope_is_limited_to_loan_and_contract(qapp):
    wizard, _ = make_wizard()
    assert hasattr(wizard.loan_claim_page, "lawyer_fee_quick_btn")
    assert hasattr(wizard.contract_claim_page, "lawyer_fee_quick_btn")
    for attr in (
        "property_claim_page",
        "labor_claim_page",
        "divorce_claim_page",
        "rental_claim_page",
    ):
        assert not hasattr(getattr(wizard, attr), "lawyer_fee_quick_btn")


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "   ",
        "0",
        "0.00",
        "1.",
        ".5",
        "-100",
        "+100",
        "100.123",
        "1000000000000",
        "1e3",
        "五千",
    ],
)
def test_lawyer_fee_amount_validation_rejects_invalid_values(raw):
    formatted, err = validate_positive_money_amount(raw)
    assert formatted is None
    assert err


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("1", "1.00"),
        ("5000", "5000.00"),
        ("5000.5", "5000.50"),
        ("5000.50", "5000.50"),
        ("0.01", "0.01"),
        ("999999999999.99", "999999999999.99"),
    ],
)
def test_lawyer_fee_amount_validation_accepts_positive_values(raw, expected):
    formatted, err = validate_positive_money_amount(raw)
    assert formatted == expected
    assert err == ""


def test_lawyer_fee_dialog_labels_validation_cancel_and_esc(qapp):
    dialog = LawyerFeeQuickDialog("loan")
    assert dialog.submit_btn.text() == "填入请求"
    assert dialog.cancel_btn.text() == "取消"
    assert dialog.error_label.isHidden() is True

    # Invalid/incomplete submission stays open and leaves generated_claim empty.
    for bad in ("", "0", "1.", "100.123"):
        dialog.amount_edit.setText(bad)
        dialog.submit_btn.click()
        assert dialog.generated_claim == ""
        assert dialog.error_label.isHidden() is False

    # Other basis requires explicit detail.
    dialog.amount_edit.setText("5000")
    dialog.basis_combo.setCurrentIndex(dialog.basis_combo.findData("other"))
    dialog.basis_detail_edit.setText("   ")
    dialog.submit_btn.click()
    assert dialog.generated_claim == ""
    assert "依据" in dialog.error_label.text()

    # Esc and Cancel both reject without modifying generated_claim.
    QTest.keyClick(dialog, Qt.Key.Key_Escape)
    assert dialog.result() == QDialog.DialogCode.Rejected
    assert dialog.generated_claim == ""

    dialog2 = LawyerFeeQuickDialog("contract")
    dialog2.amount_edit.setText("3000")
    dialog2.cancel_btn.click()
    assert dialog2.result() == QDialog.DialogCode.Rejected
    assert dialog2.generated_claim == ""


def test_lawyer_fee_dialog_handles_multi_defendant_selection(qapp):
    dialog = LawyerFeeQuickDialog("contract", defendant_names=["甲公司（测试）", "乙公司（测试）"])
    assert dialog.multi_defendant_hint.isHidden() is False
    # Unselected multi-defendant must not accept.
    dialog.amount_edit.setText("8000")
    dialog.submit_btn.click()
    assert dialog.generated_claim == ""
    assert "责任主体" in dialog.error_label.text()

    # Selecting a specific defendant generates a targeted claim.
    idx = dialog.party_combo.findData("被告甲公司（测试）")
    assert idx > 0
    dialog.party_combo.setCurrentIndex(idx)
    dialog.basis_detail_edit.setText("《买卖合同》第8.2条")
    dialog.submit_btn.click()
    assert dialog.result() == QDialog.DialogCode.Accepted
    assert (
        dialog.generated_claim
        == "判令被告甲公司（测试）支付原告律师费人民币8000.00元（依据：《买卖合同》第8.2条）；"
    )


def test_lawyer_fee_quick_fill_dedup_replace_limit_and_roundtrip(
    qapp, monkeypatch, tmp_path, dialog_recorder
):
    wizard, _ = make_wizard()
    prepare_case(wizard, "loan")
    page = wizard.loan_claim_page

    # Cancel in quick-fill dialog leaves existing extra_claims untouched.
    page.extra_claims.setPlainText("判令被告承担本案保全费1200元")
    monkeypatch.setattr(
        LawyerFeeQuickDialog,
        "exec",
        lambda self: QDialog.DialogCode.Rejected,
    )
    page.lawyer_fee_quick_btn.click()
    assert page.extra_claims.toPlainText() == "判令被告承担本案保全费1200元"

    # Quick-fill appends a new entry via the real button callback.
    def _accept_5000(self):
        self.amount_edit.setText("5000")
        self._on_submit()
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(LawyerFeeQuickDialog, "exec", _accept_5000)
    page.lawyer_fee_quick_btn.click()
    expected_5000 = "判令被告支付原告律师费人民币5000.00元（依据：借款协议约定）；"
    assert page.extra_claims.toPlainText() == f"判令被告承担本案保全费1200元\n{expected_5000}"

    # Duplicate entry (even with different trailing punctuation) is deduplicated.
    dialog_recorder.clear()
    page.extra_claims.setPlainText(
        "判令被告承担本案保全费1200元\n判令被告支付原告律师费人民币5000.00元（依据：借款协议约定）。"
    )
    assert apply_lawyer_fee_quick_claim(page, page.extra_claims, expected_5000) is False
    assert any(item["kind"] == "information" for item in dialog_recorder)
    assert page.extra_claims.toPlainText().count("律师费") == 1

    # Different amount prompts replacement: declining preserves original text.
    updated_8000 = "判令被告支付原告律师费人民币8000.00元（依据：借款协议第5条）；"
    monkeypatch.setattr(dialogs, "confirm", lambda *a, **kw: False)
    assert apply_lawyer_fee_quick_claim(page, page.extra_claims, updated_8000) is False
    assert "5000.00" in page.extra_claims.toPlainText()
    assert "8000.00" not in page.extra_claims.toPlainText()

    # Confirming replacement updates only the lawyer-fee line and keeps handwritten lines.
    monkeypatch.setattr(dialogs, "confirm", lambda *a, **kw: True)
    assert apply_lawyer_fee_quick_claim(page, page.extra_claims, updated_8000) is True
    assert page.extra_claims.toPlainText() == f"判令被告承担本案保全费1200元\n{updated_8000}"

    # Exceeding schema LONG_TEXT_LIMIT preserves original text so draft remains valid.
    dialog_recorder.clear()
    near_limit = "手写请求：" + ("测" * (schema.LONG_TEXT_LIMIT - 10))
    page.extra_claims.setPlainText(near_limit)
    assert apply_lawyer_fee_quick_claim(page, page.extra_claims, updated_8000) is False
    assert page.extra_claims.toPlainText() == near_limit
    assert any(item["kind"] == "warning" for item in dialog_recorder)
    schema.validate_document(capture_draft(wizard, resume_page="loan_claim"))

    # Contract page quick-fill survives draft round-trip, preview, and DOCX before cost claim.
    wizard_c, _ = make_wizard()
    prepare_case(wizard_c, "contract")
    contract_page = wizard_c.contract_claim_page

    def _accept_contract_6000(self):
        self.amount_edit.setText("6000")
        self.basis_detail_edit.setText("买卖合同第10条")
        self._on_submit()
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(LawyerFeeQuickDialog, "exec", _accept_contract_6000)
    contract_page.lawyer_fee_quick_btn.click()
    expected_contract = "判令被告支付原告律师费人民币6000.00元（依据：买卖合同第10条）；"
    assert contract_page.extra_claims.toPlainText() == expected_contract

    doc = schema.validate_document(capture_draft(wizard_c, resume_page="contract_claim"))
    restored, _ = make_wizard()
    apply_draft(restored, doc)
    assert restored.contract_claim_page.extra_claims.toPlainText() == expected_contract

    model = build_case_model(restored)
    preview_text = build_complaint_text(model)
    preview_html = build_complaint_html(model)
    assert preview_text.index(expected_contract) < preview_text.index("本案诉讼费由被告承担")
    assert preview_html.index(expected_contract) < preview_html.index("本案诉讼费由被告承担")

    out_path = tmp_path / "contract_lawyer_fee.docx"
    DocumentGenerator().export_complaint(model, str(out_path))
    exported = "\n".join(p.text for p in Document(str(out_path)).paragraphs)
    assert exported.index(expected_contract) < exported.index("本案诉讼费由被告承担")
