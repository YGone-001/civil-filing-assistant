"""F3 input domains: active technical validation and real export/navigation outcomes."""
import io
from decimal import Decimal
from xml.etree import ElementTree
from zipfile import ZipFile

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QWizard

from helpers import make_wizard, navigate_to_export, prepare_case
from models.base import EvidenceItem, PartyInfo
from models.input_contract import (
    first_case_input_issue, first_document_text_issue, validate_full_date_text,
    validate_numeric_text, validate_xml_text,
)
from presenters.case_checks import case_notice, preservation_notice
from presenters.model_builder import build_export_snapshot
from utils.doc_generator import DocumentGenerator
from views.theme import SECONDARY_BUTTON


@pytest.mark.parametrize("raw", ["0", "0.", "1.00", "999999999999.99", " 15.0 ", 100, Decimal("1E3"), 10.0, ""])
def test_numeric_contract_preserves_existing_editor_forms(raw):
    assert validate_numeric_text(raw, "amount") is None


@pytest.mark.parametrize("raw", ["-1", "+1", "1e3", "1_000", "NaN", "Infinity", "1.001", "1000000000000",
                                  "1E999999", "abc", "１２", Decimal("Infinity"), Decimal("1E99"), True])
def test_malformed_numeric_inputs_have_safe_non_echoing_issue(raw):
    issue = validate_numeric_text(raw, "amount")
    assert issue and "amount" in issue
    assert str(raw) not in issue


@pytest.mark.parametrize("raw", ["2024-02-29", "2024/2/29", "2024.2.29", "2024年2月29日", ""])
def test_existing_complete_date_forms(raw):
    assert validate_full_date_text(raw, "date") is None


@pytest.mark.parametrize("raw", ["2024-02-30", "2023-02-29", "2101-01-01", "2024-02", "2024-02/01", "not-a-date"])
def test_invalid_complete_dates_are_not_guessed(raw):
    issue = validate_full_date_text(raw, "date")
    assert issue and str(raw) not in issue


@pytest.mark.parametrize("raw", ["\x00", "\x01", "\x0b", "\x0c", "\x1f", "\ud800", "\ufffe", "\uffff"])
def test_xml_noncharacters_controls_and_surrogates_rejected_without_echo(raw):
    issue = validate_xml_text(raw, "text")
    assert issue and raw not in issue


def test_xml_supports_unicode_and_normal_escaping():
    assert validate_xml_text("中文\U00020000🙂\t\n\r<&>", "text") is None


@pytest.mark.parametrize("case", ["loan", "contract", "property", "labor", "divorce", "rental", "child_support", "labor_service"])
def test_all_eight_valid_models_keep_existing_gate_available(qapp, case):
    wizard, _ = make_wizard()
    prepare_case(wizard, case)
    model, choices = build_export_snapshot(wizard)
    assert first_case_input_issue(case, model, choices) is None
    assert first_document_text_issue(case, model, choices) is None
    notice = case_notice(case, model, choices)
    assert not notice or not notice.blocking
    navigate_to_export(wizard)


@pytest.mark.parametrize("case,field,bad", [
    ("loan", "loan_date", "2024-02-30"), ("loan", "start_date", "2024-02-30"),
    ("loan", "rate", "1E999999"), ("loan", "principal", "1_000"),
    ("contract", "contract_date", "2024-02-30"), ("contract", "delivery_date", "2024-02-30"),
    ("contract", "unpaid_amount", "NaN"), ("contract", "penalty_amount", "-20"),
    ("divorce", "marriage_date", "2024-02-30"), ("divorce", "child_birthday", "2024-02-30"),
    ("divorce", "support_monthly", "-5"), ("rental", "late_fee", "abc"),
    ("labor", "overtime_hours", "NaN"), ("child_support", "agreement_date", "2024-02-30"),
    ("labor_service", "agreed_total", "1_000"), ("labor_service", "settlement_date", "2024-02-30"),
])
def test_actual_finish_blocks_corrupted_field_without_writing(qapp, tmp_path, case, field, bad):
    wizard, presenter = make_wizard()
    prepare_case(wizard, case)
    finish = navigate_to_export(wizard)
    page = getattr(wizard, f"{case}_claim_page")
    widget = getattr(page, field)
    widget.setText(bad)
    model, choices = build_export_snapshot(wizard)
    issue = first_case_input_issue(case, model, choices)
    assert issue and issue.focus_key == field
    notice = case_notice(case, model, choices)
    assert notice and notice.blocking
    wizard.export_page.output_dir = str(tmp_path)
    wizard.export_page.refresh_inline_preview()
    assert wizard.export_page.first_blocking_review is not None
    assert finish.objectName() == SECONDARY_BUTTON
    assert presenter.attempt_finish() == presenter.FINISH_VALIDATION_FAILED
    assert widget.text() == bad and not list(tmp_path.iterdir())


@pytest.mark.parametrize("case,attr", [
    ("contract", "buyer_refund_amount"), ("rental", "deposit_amount"),
    ("labor", "annual_leave_amount"), ("child_support", "proposed_monthly_amount"),
    ("labor_service", "interest_rate"), ("loan", "remaining_principal"),
    ("child_support", "prior_case_no"),
])
def test_inactive_branch_raw_values_do_not_create_false_gate(qapp, case, attr):
    wizard, _ = make_wizard(); prepare_case(wizard, case)
    model, choices = build_export_snapshot(wizard)
    setattr(model, attr, "invalid dormant historical data\x01")
    assert first_case_input_issue(case, model, choices) is None
    assert first_document_text_issue(case, model, choices) is None
    notice = case_notice(case, model, choices)
    assert not notice or not notice.blocking
    assert getattr(model, attr) == "invalid dormant historical data\x01"


def test_text_periods_remain_free_text_and_unicode_round_trips(qapp):
    wizard, _ = make_wizard(); prepare_case(wizard, "loan")
    page = wizard.loan_claim_page
    page.demand_date.setText("2023年10月")
    raw = "中文补充\U00020000🙂 & < >\n第二行"
    page.extra_facts.setPlainText(raw)
    model, choices = build_export_snapshot(wizard)
    assert case_notice("loan", model, choices) is None
    output = io.BytesIO(); DocumentGenerator().export_complaint(model, output)
    with ZipFile(output) as archive:
        xml = ElementTree.fromstring(archive.read("word/document.xml"))
    text = "".join(n.text or "" for n in xml.iter("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t"))
    assert "中文补充\U00020000🙂 & < >" in text
    assert "第二行" in text and page.extra_facts.toPlainText() == raw


def test_precise_xml_sources_and_model_collection_caps(qapp):
    wizard, _ = make_wizard(); prepare_case(wizard, "loan")
    model, choices = build_export_snapshot(wizard)
    model.party_manager.plaintiffs[0].name = "synthetic\x01name"
    issue = first_document_text_issue("loan", model, choices)
    assert issue and issue.focus_key == "party:0:0:name" and "synthetic" not in issue.message
    model.party_manager.plaintiffs[0].name = "fixture"
    model.evidences = [EvidenceItem("synthetic\x01evidence", "target")]
    issue = first_document_text_issue("loan", model, choices)
    assert issue and issue.focus_key == "evidence:0:name" and "synthetic" not in issue.message
    model.evidences = [EvidenceItem("a", "b") for _ in range(51)]
    issue = first_document_text_issue("loan", model, choices)
    assert issue and issue.target == "evidence"
    assert case_notice("loan", model, choices).blocking
    model.evidences = []
    model.party_manager.plaintiffs = [PartyInfo(name="fixture") for _ in range(21)]
    issue = first_document_text_issue("loan", model, choices)
    assert issue and issue.focus_key == "limit:party-role:0"
    assert case_notice("loan", model, choices).blocking


def test_raw_case_field_limit_not_applied_to_assembled_document(qapp):
    wizard, _ = make_wizard(); prepare_case(wizard, "loan")
    model, choices = build_export_snapshot(wizard)
    model.loan_reason = "a" * 2001
    assert first_case_input_issue("loan", model, choices).focus_key == "loan_reason"
    model.loan_reason = "a" * 2000
    model.extra_facts = "b" * 8000
    assert first_case_input_issue("loan", model, choices) is None
    assert first_document_text_issue("loan", model, choices) is None


def test_programmatic_next_does_not_bypass_technical_gate(qapp):
    wizard, _ = make_wizard(); prepare_case(wizard, "loan")
    wizard.restart(); wizard.next(); wizard.next(); wizard.next()
    page = wizard.loan_claim_page
    assert wizard.currentPage() is page
    page.loan_date.setText("2024-02-30")
    wizard.next()
    assert wizard.currentPage() is page and page.loan_date.text() == "2024-02-30"
    page.loan_date.setText("2024-02-29")
    wizard.next()
    assert wizard.currentPage() is wizard.evidence_page


def test_preservation_technical_issue_is_independent_of_main_document(qapp):
    from test_v19_preservation_application import _valid_loan_preservation
    wizard, _ = make_wizard(); prepare_case(wizard, "loan")
    model, choices = build_export_snapshot(wizard)
    from models.preservation import PreservationApplication
    model.preservation = PreservationApplication.from_dict(_valid_loan_preservation(amount="1e3"))
    assert case_notice("loan", model, choices) is None
    notice = preservation_notice(model)
    assert notice and notice.blocking and notice.target == "configure"


@pytest.mark.parametrize("field", ["loan_reason", "extra_facts"])
def test_actual_xml_unsafe_input_is_retained_but_never_exported(qapp, tmp_path, field):
    wizard, presenter = make_wizard(); prepare_case(wizard, "loan")
    navigate_to_export(wizard)
    widget = getattr(wizard.loan_claim_page, field)
    raw = "synthetic\x01control"
    if hasattr(widget, "setPlainText"):
        widget.setPlainText(raw)
    else:
        widget.setText(raw)
    model, choices = build_export_snapshot(wizard)
    issue = first_case_input_issue("loan", model, choices)
    assert issue and issue.focus_key == field and "synthetic" not in issue.message
    wizard.export_page.output_dir = str(tmp_path)
    wizard.export_page.refresh_inline_preview()
    assert wizard.export_page.first_blocking_review is not None
    assert presenter.attempt_finish() == presenter.FINISH_VALIDATION_FAILED
    assert (widget.toPlainText() if hasattr(widget, "toPlainText") else widget.text()) == raw
    assert not list(tmp_path.iterdir())


def test_actual_rendered_ir_backstop_catches_unmapped_unsafe_content(qapp, monkeypatch):
    wizard, _ = make_wizard(); prepare_case(wizard, "loan")
    model, choices = build_export_snapshot(wizard)
    monkeypatch.setattr(model, "all_facts", lambda: "synthetic\x01derived")
    issue = first_document_text_issue("loan", model, choices)
    assert issue and issue.target == "claim" and "synthetic" not in issue.message
    assert case_notice("loan", model, choices).blocking



def test_direct_model_preserves_valid_cr_lf_tab_without_storage_normalization(qapp):
    wizard, _ = make_wizard(); prepare_case(wizard, "loan")
    model, choices = build_export_snapshot(wizard)
    raw = "first\rsecond\nthird\tfourth"
    model.extra_facts = raw
    assert first_case_input_issue("loan", model, choices) is None
    assert first_document_text_issue("loan", model, choices) is None
    assert case_notice("loan", model, choices) is None
    assert model.extra_facts == raw
    output = io.BytesIO(); DocumentGenerator().export_complaint(model, output)
    assert ZipFile(output).testzip() is None
    model.extra_facts = "first\rsecond\x01bad"
    assert first_case_input_issue("loan", model, choices) is not None



def test_guarantor_unagreed_period_dormant_raw_text_not_a_technical_error(qapp):
    from models.constants import LOAN_GUARANTOR_PRESENT, GUARANTEE_PERIOD_UNAGREED, GUARANTEE_PERIOD_AGREED
    wizard, _ = make_wizard(); prepare_case(wizard, "loan")
    model, choices = build_export_snapshot(wizard)
    model.guarantor_mode = LOAN_GUARANTOR_PRESENT
    choices["loan_guarantor_mode"] = LOAN_GUARANTOR_PRESENT
    model.guarantor_rows = [{"is_guarantor": True, "guarantee_period_mode": GUARANTEE_PERIOD_UNAGREED,
                            "guarantee_period_text": "dormant\x01"}]
    assert first_case_input_issue("loan", model, choices) is None
    model.guarantor_rows[0]["guarantee_period_mode"] = GUARANTEE_PERIOD_AGREED
    assert first_case_input_issue("loan", model, choices).focus_key == "guarantor_panel"
