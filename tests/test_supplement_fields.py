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
from utils.evidence_library import EvidenceLibrary
from views import dialogs
from views.draft_io import apply_draft, capture_draft
from views.pages.common import (
    LawyerFeeQuickDialog,
    apply_lawyer_fee_quick_claim,
    find_amount_placeholders,
    has_amount_placeholder,
    validate_positive_money_amount,
)
from views.pages.divorce import VisitationQuickDialog


@pytest.mark.parametrize(
    "page_attr,prefix",
    (
        ("loan_claim_page", "loan"),
        ("contract_claim_page", "c"),
        ("property_claim_page", "p"),
        ("labor_claim_page", "l"),
        ("divorce_claim_page", "d"),
        ("rental_claim_page", "r"),
        ("child_support_claim_page", "cs"),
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


def test_lawyer_fee_quick_fill_pilot_scope_includes_property_and_rental(qapp):
    wizard, _ = make_wizard()
    assert hasattr(wizard.loan_claim_page, "lawyer_fee_quick_btn")
    assert hasattr(wizard.contract_claim_page, "lawyer_fee_quick_btn")
    assert hasattr(wizard.property_claim_page, "lawyer_fee_quick_btn")
    assert hasattr(wizard.rental_claim_page, "lawyer_fee_quick_btn")
    for attr in (
        "labor_claim_page",
        "divorce_claim_page",
        "child_support_claim_page",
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


def test_property_fee_requires_specific_basis_and_roundtrips_with_evidence(qapp, monkeypatch, tmp_path):
    wizard, _ = make_wizard()
    prepare_case(wizard, "property")
    page = wizard.property_claim_page

    def fill(dialog):
        assert "物业服务合同" in dialog.basis_combo.itemText(0)
        dialog.amount_edit.setText("1200")
        dialog.submit_btn.click()
        assert dialog.generated_claim == ""
        dialog.basis_detail_edit.setText("虚构物业服务合同第八条")
        dialog.submit_btn.click()
        return dialog.result()

    monkeypatch.setattr(LawyerFeeQuickDialog, "exec", fill)
    page.lawyer_fee_quick_btn.click()
    wizard.evidence_page.initializePage()
    checkbox, name, _ = wizard.evidence_page._linked_candidate_checks[0]
    assert name == "委托代理合同、律师费发票及付款凭证"
    assert all(name != item[0] for item in wizard.evidence_page.get_exportable_evidence_items())
    checkbox.setChecked(True)
    assert wizard.evidence_page.add_selected_linked_candidates() == 1

    restored, _ = make_wizard()
    draft = schema.validate_document(capture_draft(wizard, "property_claim"))
    apply_draft(restored, draft)
    model = build_case_model(restored)
    expected = "律师费人民币1200.00元（依据：虚构物业服务合同第八条）"
    assert expected in build_complaint_text(model)
    assert any(name == item[0] for item in restored.evidence_page.get_exportable_evidence_items())
    path = tmp_path / "property.docx"
    DocumentGenerator().export_complaint(model, str(path))
    exported = "\n".join(p.text for p in Document(path).paragraphs)
    assert exported.index(expected) < exported.index("本案诉讼费由被告承担")


def test_property_fee_requires_named_defendant_in_multi_party_cases(qapp):
    dialog = LawyerFeeQuickDialog("property", defendant_names=["甲（测试）", "乙（测试）"])
    dialog.amount_edit.setText("1200")
    dialog.basis_detail_edit.setText("虚构合同第八条")
    dialog.submit_btn.click()
    assert not dialog.generated_claim
    assert dialog.party_combo.findData("被告方") == -1
    dialog.party_combo.setCurrentIndex(2)
    dialog.submit_btn.click()
    assert dialog.generated_claim.startswith("判令被告乙（测试）支付原告律师费")


def test_visitation_quick_fill_cancel_replace_and_word_roundtrip(qapp, monkeypatch, tmp_path):
    from datetime import date

    wizard, _ = make_wizard()
    prepare_case(wizard, "divorce")
    page = wizard.divorce_claim_page
    page.child_birthday.setText("1980-01-01")
    assert page.visitation_quick_btn.isHidden()
    page.child_birthday.setText(date(date.today().year - 6, 1, 1).isoformat())
    assert not page.visitation_quick_btn.isHidden()
    page.extra_claims.setPlainText("原有手写请求；")

    def fill(dialog):
        dialog.submit.click()
        assert not dialog.generated_claim
        dialog.visitor.setCurrentIndex(2)
        dialog.schedule.setText("每月第一周周六")
        dialog.handoff.setText("在双方约定地点交接")
        dialog.submit.click()
        return dialog.result()

    monkeypatch.setattr(VisitationQuickDialog, "exec", lambda self: QDialog.DialogCode.Rejected)
    page.visitation_quick_btn.click()
    assert page.extra_claims.toPlainText() == "原有手写请求；"
    monkeypatch.setattr(VisitationQuickDialog, "exec", fill)
    page.visitation_quick_btn.click()

    def fill_replacement(dialog):
        dialog.visitor.setCurrentIndex(1)
        dialog.schedule.setText("每月第二周周日")
        dialog.handoff.setText("在双方约定地点交接")
        dialog.submit.click()
        return dialog.result()

    monkeypatch.setattr(VisitationQuickDialog, "exec", fill_replacement)
    monkeypatch.setattr(dialogs, "confirm", lambda *args, **kwargs: False)
    page.visitation_quick_btn.click()
    assert "由被告探望" in page.extra_claims.toPlainText()
    monkeypatch.setattr(dialogs, "confirm", lambda *args, **kwargs: True)
    page.visitation_quick_btn.click()

    restored, _ = make_wizard()
    apply_draft(restored, schema.validate_document(capture_draft(wizard, "divorce_claim")))
    model = build_case_model(restored)
    text = build_complaint_text(model)
    assert "原有手写请求" in text and "每月第一周" not in text
    assert "由原告探望子女测试子女，由被告予以协助" in text
    path = tmp_path / "visitation.docx"
    DocumentGenerator().export_complaint(model, str(path))
    exported = "\n".join(p.text for p in Document(path).paragraphs)
    assert exported.index("每月第二周周日") < exported.index("本案诉讼费由被告承担")


def test_property_fee_dialog_preserves_contract_prefix_and_guards_limits(qapp, monkeypatch):
    wizard, _ = make_wizard()
    prepare_case(wizard, "property")
    page = wizard.property_claim_page
    page.extra_claims.setPlainText("原有手写物业请求；")

    dialog = LawyerFeeQuickDialog("property", defendant_names=["甲（测试）"])
    assert "请先确认《物业服务合同》中确有律师费承担约定" in dialog.intro_label.text()
    dialog.amount_edit.setText("1200")
    dialog.basis_detail_edit.setText("第八条")
    dialog.submit_btn.click()
    assert dialog.generated_claim == "判令被告支付原告律师费人民币1200.00元（依据：物业服务合同约定（第八条））；"
    assert len(EvidenceLibrary.get_linked_evidence_candidates("property", dialog.generated_claim)) == 1

    dialog_other = LawyerFeeQuickDialog("property", defendant_names=["甲（测试）"])
    dialog_other.amount_edit.setText("1500")
    dialog_other.basis_combo.setCurrentIndex(1)
    dialog_other.basis_detail_edit.setText("补充协议第三条")
    dialog_other.submit_btn.click()
    assert dialog_other.generated_claim == "判令被告支付原告律师费人民币1500.00元（依据：补充协议第三条）；"

    # Cancel keeps existing text intact.
    monkeypatch.setattr(LawyerFeeQuickDialog, "exec", lambda self: QDialog.DialogCode.Rejected)
    page.lawyer_fee_quick_btn.click()
    assert page.extra_claims.toPlainText() == "原有手写物业请求；"

    # Append, duplicate check, and replace confirmation.
    info_calls = []
    monkeypatch.setattr(dialogs, "information", lambda *args, **kwargs: info_calls.append(args))
    assert apply_lawyer_fee_quick_claim(page, page.extra_claims, dialog.generated_claim) is True
    assert apply_lawyer_fee_quick_claim(page, page.extra_claims, dialog.generated_claim) is False
    assert len(info_calls) == 1

    monkeypatch.setattr(dialogs, "confirm", lambda *args, **kwargs: False)
    assert apply_lawyer_fee_quick_claim(page, page.extra_claims, dialog_other.generated_claim) is False
    assert "物业服务合同约定（第八条）" in page.extra_claims.toPlainText()

    monkeypatch.setattr(dialogs, "confirm", lambda *args, **kwargs: True)
    assert apply_lawyer_fee_quick_claim(page, page.extra_claims, dialog_other.generated_claim) is True
    assert "原有手写物业请求；" in page.extra_claims.toPlainText()
    assert "补充协议第三条" in page.extra_claims.toPlainText()
    assert "物业服务合同约定（第八条）" not in page.extra_claims.toPlainText()

    # LONG_TEXT_LIMIT (8000 chars) blocks appending cleanly.
    warn_calls = []
    monkeypatch.setattr(dialogs, "warning", lambda *args, **kwargs: warn_calls.append(args))
    long_line = "超" * (schema.LONG_TEXT_LIMIT - 10)
    page.extra_claims.setPlainText(long_line)
    assert apply_lawyer_fee_quick_claim(page, page.extra_claims, dialog.generated_claim) is False
    assert page.extra_claims.toPlainText() == long_line
    assert len(warn_calls) == 1

    # 50-row evidence limit blocks adding a 51st linked evidence row.
    page.extra_claims.setPlainText(dialog.generated_claim)
    ev_page = wizard.evidence_page
    ev_page.initializePage()
    ev_page.clear_all_rows()
    for i in range(schema.MAX_EVIDENCE_ROWS):
        ev_page.add_row(f"已有证据{i + 1}", "证明目的", suggested=False, auto_edit=False)
    ev_page.refresh_linked_candidates("property")
    checkbox, _, _ = ev_page._linked_candidate_checks[0]
    checkbox.setChecked(True)
    assert ev_page.add_selected_linked_candidates() == 0
    assert ev_page.table.rowCount() == schema.MAX_EVIDENCE_ROWS
    assert len(warn_calls) == 2


def test_visitation_date_formats_minor_boundary_and_hint(qapp):
    from datetime import date

    wizard, _ = make_wizard()
    prepare_case(wizard, "divorce")
    page = wizard.divorce_claim_page

    # Blank birthday with named child hides button and shows guidance hint.
    page.child_name.setText("测试子女")
    page.child_birthday.setText("")
    assert page.visitation_quick_btn.isHidden() is True
    assert page.visitation_hint.isHidden() is False
    assert "出生日期" in page.visitation_hint.text()

    # Non-ISO valid dates are accepted by shared parse_full_date().
    minor_year = date.today().year - 6
    for fmt in (f"{minor_year}年1月1日", f"{minor_year}/1/1", f"{minor_year}-1-1"):
        page.child_birthday.setText(fmt)
        assert page.visitation_quick_btn.isHidden() is False
        assert page.visitation_hint.isHidden() is True

    # Turning 18 today is no longer a minor -> hides button without showing date hint.
    today = date.today()
    eighteen_today = date(today.year - 18, today.month, 28 if (today.month == 2 and today.day == 29) else today.day)
    page.child_birthday.setText(eighteen_today.isoformat())
    assert page.visitation_quick_btn.isHidden() is True
    assert page.visitation_hint.isHidden() is True


def test_visitation_dialog_custody_reminder_and_non_1v1_party_block(qapp, monkeypatch):
    from datetime import date

    dialog = VisitationQuickDialog("测试子女", custody_preference="由原告抚养")
    assert "第一千零八十六条" in dialog.intro_label.text()
    assert dialog.custody_hint.isHidden() is False
    assert "由原告抚养" in dialog.custody_hint.text()
    dialog.submit.click()
    assert dialog.issue.isHidden() is False
    dialog.visitor.setCurrentIndex(1)
    assert dialog.issue.isHidden() is True

    wizard, _ = make_wizard()
    prepare_case(wizard, "divorce")
    page = wizard.divorce_claim_page
    page.child_birthday.setText(date(date.today().year - 6, 1, 1).isoformat())

    # Multiple defendants block quick dialog and guide user to manual input.
    wizard.party_page.add_party_ui(1)
    wizard.party_page.defendant_widgets[1]["name"].setText("第三者（测试）")
    info_calls = []
    monkeypatch.setattr(dialogs, "information", lambda *args, **kwargs: info_calls.append(args))
    page.visitation_quick_btn.click()
    assert len(info_calls) == 1
    assert "其他诉讼请求" in info_calls[0][2]

    # Single company defendant also blocks quick dialog.
    wizard.party_page.remove_party_ui(1, 1)
    wizard.party_page.defendant_widgets[0]["is_company"].setChecked(True)
    page.visitation_quick_btn.click()
    assert len(info_calls) == 2


def test_rental_lawyer_fee_quick_fill_strict_basis_multi_defendant_and_order(
    qapp, monkeypatch, tmp_path
):
    wizard, _ = make_wizard()
    prepare_case(wizard, "rental")
    wizard.party_page.add_party_ui(1)
    wizard.party_page.defendant_widgets[1]["name"].setText("丙（测试）")
    page = wizard.rental_claim_page
    page.defendant_obligations.setPlainText("被告乙为承租人，承担租金及违约责任；被告丙为保证人。")

    def fill(dialog):
        assert "房屋租赁合同" in dialog.intro_label.text()
        assert dialog.party_combo.findData("被告方") == -1
        assert "房屋租赁合同" in dialog.basis_combo.itemText(0)
        dialog.amount_edit.setText("5000")
        dialog.basis_detail_edit.setText("第十二条")
        dialog.submit_btn.click()
        assert dialog.generated_claim == ""  # Multi-defendant requires explicit selection.
        dialog.party_combo.setCurrentIndex(1)
        dialog.submit_btn.click()
        return dialog.result()

    monkeypatch.setattr(LawyerFeeQuickDialog, "exec", fill)
    page.lawyer_fee_quick_btn.click()
    expected = "判令被告乙（测试）支付原告律师费人民币5000.00元（依据：房屋租赁合同约定（第十二条））；"
    assert page.extra_claims.toPlainText().strip() == expected

    wizard.evidence_page.initializePage()
    checkbox, name, _ = wizard.evidence_page._linked_candidate_checks[0]
    assert name == "委托代理合同、律师费发票及付款凭证"
    checkbox.setChecked(True)
    assert wizard.evidence_page.add_selected_linked_candidates() == 1

    restored, _ = make_wizard()
    draft = schema.validate_document(capture_draft(wizard, "rental_claim"))
    assert draft.schema_version == schema.SCHEMA_VERSION
    apply_draft(restored, draft)
    model = build_case_model(restored)
    preview = build_complaint_text(model)
    assert preview.index(expected) < preview.index("本案诉讼费由被告方承担。")
    assert any(name == item[0] for item in restored.evidence_page.get_exportable_evidence_items())

    out_path = tmp_path / "rental_lawyer_fee.docx"
    DocumentGenerator().export_complaint(model, str(out_path))
    exported = "\n".join(p.text for p in Document(str(out_path)).paragraphs)
    assert exported.index(expected) < exported.index("本案诉讼费由被告方承担。")
