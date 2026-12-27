# File: tests/test_document_ir_contract.py
# Purpose: Contract & DOCX-vs-preview parity tests for models.document_ir.
# Encoding: UTF-8
"""Verify Word export and preview share one layout-independent PleadingDocument IR."""

import html
import re
import subprocess
import sys

import pytest
from docx import Document

from helpers import docx_all_text, make_wizard, prepare_case
from models import document_ir
from models.field_registry import CASE_TYPES
from presenters.model_builder import build_case_model
from utils.child_support_security import (
    CAPACITY_MINOR,
    CLAIM_MODE_INCREASE,
    INCREASE_GROUND_LIVING,
    PRIOR_INSTRUMENT_AGREEMENT,
)
from utils.doc_generator import DocumentGenerator
from utils.document_preview import (
    build_address_html,
    build_address_text,
    build_arbitration_html,
    build_arbitration_text,
    build_complaint_html,
    build_complaint_text,
    build_evidence_html,
    build_evidence_text,
    build_preservation_html,
    build_preservation_text,
)
from utils.labor_security import PROCEDURE_NOT_APPLIED
from utils.preservation_security import (
    PRESERVATION_CLUES_SPECIFIC,
    PRESERVATION_GUARANTEE_INSURANCE,
    PreservationApplication,
)
from utils.rental_security import (
    DEPOSIT_REFUND_UNPAID,
    LESSEE_CLAIM_DEPOSIT,
    LESSEE_TERM_EXPIRED,
    RENTAL_ROLE_LESSEE,
)


def test_document_ir_and_preview_import_without_docx_or_qt():
    probe = (
        "import sys; "
        "import models.document_ir, utils.document_preview; "
        "assert 'docx' not in sys.modules, sys.modules.keys(); "
        "assert 'PySide6' not in sys.modules, sys.modules.keys()"
    )
    proc = subprocess.run([sys.executable, "-c", probe], check=True, capture_output=True, text=True)
    assert proc.returncode == 0


@pytest.mark.parametrize("empty", [False, True])
def test_evidence_ir_matches_all_word_cells_and_escaped_previews(qapp, tmp_path, empty):
    from models.base import EvidenceItem

    wizard, _ = make_wizard()
    try:
        prepare_case(wizard, "loan")
        model = build_case_model(wizard)
        assert not model.evidences  # Suggestions alone are never documents.
        if not empty:
            model.evidences.extend([
                EvidenceItem("虚构材料 <甲>", "目的 & 说明", "虚构备注"),
                EvidenceItem("示例材料乙", "多行\n说明"),
            ])
        path = tmp_path / "evidence.docx"
        ir = document_ir.build_evidence_document(model)
        DocumentGenerator().export_evidence_list(model, path)
        table = Document(path).tables[0]
        assert tuple(tuple(cell.text for cell in row.cells) for row in table.rows) == (
            ir.headers, *ir.rows
        )
        text, markup = build_evidence_text(model), build_evidence_html(model)
        if empty:
            assert ir.empty_note and ir.empty_note in text and ir.empty_note in markup
            assert ir.empty_note in docx_all_text(path)
        else:
            assert not ir.empty_note
            assert "<甲>" in text and "<甲>" not in markup and "&lt;甲&gt;" in markup
            assert "目的 &amp; 说明" in markup and "多行<br/>说明" in markup
            assert "虚构备注" in text and "虚构备注" in markup
    finally:
        wizard.deleteLater()


def test_address_ir_matches_word_and_previews_for_representative_company_and_third_party(qapp, tmp_path):
    wizard, _ = make_wizard()
    try:
        prepare_case(wizard, "child_support")
        wizard.party_page.add_party_ui(2)
        wizard.party_page.third_party_widgets[0]["name"].setText("第三人（虚构）")
        model = build_case_model(wizard)
        model.party_manager.plaintiffs[0].address = ""
        rep = model.statutory_representatives[0]
        rep.address = "虚构地址 <代理人> & 测试"
        rep.service_address_source = "party_confirmed"
        defendant = model.party_manager.defendants[0]
        defendant.is_company = True
        defendant.credit_code = "虚构企业代码"
        defendant.id_number = "不应写入的测试证件号"
        path = tmp_path / "address.docx"
        DocumentGenerator().export_address_form(model, path)
        doc = Document(path)
        ir = document_ir.build_address_document(model)
        text = build_address_text(model)
        markup = build_address_html(model)
        assert len(doc.tables) == len(ir.blocks) == 3
        for table, block in zip(doc.tables, ir.blocks, strict=True):
            assert tuple(tuple(cell.text for cell in row.cells) for row in table.rows) == block.rows
            for label, value in block.rows:
                assert f"{label}：{value}" in text
                assert html.escape(value) in markup
            assert block.confirmation in text and block.confirmation in markup
        assert "虚构企业代码" in text and "不应写入的测试证件号" not in text
        assert "<代理人>" not in markup and "&lt;代理人&gt;" in markup
        assert rep.address in text and "当事人确认" in text
    finally:
        wizard.deleteLater()


def test_doc_generator_legacy_formatters_delegate_to_document_ir(qapp):
    wizard, _ = make_wizard()
    try:
        prepare_case(wizard, "child_support")
        model = build_case_model(wizard)
        p = model.party_manager.plaintiffs[0]
        assert DocumentGenerator.format_party_line(p) == document_ir.format_party_line(p)
        assert DocumentGenerator.format_agent_text(model.agent) == document_ir.format_agent_text(model.agent)
        rep = model.statutory_representatives[0]
        assert DocumentGenerator.format_statutory_rep_text(rep, ["测试"]) == document_ir.format_statutory_rep_text(rep, ["测试"])
    finally:
        wizard.hide()
        wizard.deleteLater()


def _assert_ir_parity(ir, docx_text, text_preview, html_preview):
    unescaped_html = html.unescape(re.sub(r"<[^>]+>", "", html_preview)).replace("\xa0", " ")
    assert ir.title in docx_text
    assert ir.title in text_preview
    assert ir.title in unescaped_html

    for line in ir.parties:
        rendered = f"{line.label}：{line.content}"
        assert rendered in docx_text
        assert rendered in text_preview
        assert rendered in unescaped_html

    assert ir.claim_heading in docx_text
    assert ir.claim_heading in text_preview
    assert ir.claim_heading in unescaped_html

    for idx, claim in enumerate(ir.claims, 1):
        numbered = f"{idx}. {claim}"
        assert numbered in docx_text
        assert numbered in text_preview
        assert numbered in unescaped_html

    for para in ir.fact_paragraphs:
        assert para in docx_text
        assert para in text_preview
        assert para in unescaped_html

    if ir.appendix:
        assert ir.appendix in docx_text
        assert ir.appendix in text_preview
        assert ir.appendix in unescaped_html

    if ir.recipient:
        assert ir.recipient in docx_text
        assert ir.recipient in text_preview
        assert ir.recipient in unescaped_html

    if (ir.statutory_rep_name or "").strip():
        footer_line = f"{ir.signer_label}：{ir.signer_name}"
        assert footer_line in docx_text
        assert footer_line in text_preview
        assert footer_line in unescaped_html
        assert "法定代理人（代签）：" in docx_text
        assert "法定代理人（代签）：" in text_preview
        assert "法定代理人（代签）：" in unescaped_html
    else:
        footer_line = f"{ir.signer_label}："
        assert footer_line in docx_text
        assert footer_line in text_preview
        assert footer_line in unescaped_html


@pytest.mark.parametrize("case_type", CASE_TYPES)
def test_complaint_ir_matches_docx_and_preview_for_all_cases(qapp, tmp_path, case_type):
    wizard, _ = make_wizard()
    try:
        if case_type == "child_support":
            plaintiffs = [
                {
                    "name": "林大宝（测试未成年人）",
                    "birth_date": "2016-05-10",
                    "gender": "男",
                    "ethnicity": "汉",
                    "id_number": "示例证件号-1",
                    "address": "",
                    "phone": "",
                },
                {
                    "name": "林二宝（测试未成年人）",
                    "birth_date": "2018-09-20",
                    "gender": "女",
                    "ethnicity": "汉",
                    "id_number": "示例证件号-2",
                    "address": "",
                    "phone": "",
                },
            ]
            prepare_case(wizard, case_type, plaintiffs=plaintiffs)
            p = wizard.child_support_claim_page
            p.set_statutory_rep_data([{
                "plaintiff_indices": [0, 1],
                "name": "周某（测试法定代理人）",
                "gender": "女",
                "birth_date": "1989-08-08",
                "ethnicity": "汉",
                "relation": "母亲",
                "qualification_basis": "离婚协议约定直接抚养",
                "id_number": "示例证件号-共代",
                "phone": "13700000088",
                "address": "北京市示例区示例路66号",
                "service_address_source": "party_confirmed",
                "confirmed": True,
            }])
            p.set_claim_mode(CLAIM_MODE_INCREASE)
            p.set_plaintiff_capacity(CAPACITY_MINOR)
            p.prior_instrument_combo.setCurrentIndex(
                p.prior_instrument_combo.findData(PRIOR_INSTRUMENT_AGREEMENT)
            )
            p.prior_monthly_amount.setText("2000")
            p.proposed_monthly_amount.setText("3600")
            p.set_increase_grounds([INCREASE_GROUND_LIVING])
            p.increase_reason_detail.setPlainText("教育及生活支出显著增加。")
        else:
            prepare_case(wizard, case_type)
            if case_type == "rental":
                p = wizard.rental_claim_page
                p.set_rental_role(RENTAL_ROLE_LESSEE)
                p.premises_delivered_yes.setChecked(True)
                p.lessee_term_basis_combo.setCurrentIndex(
                    p.lessee_term_basis_combo.findData(LESSEE_TERM_EXPIRED)
                )
                p.returned_yes.setChecked(True)
                p.deposit_paid_yes.setChecked(True)
                p.deposit_amount.setText("5000")
                p.deposit_refund_status_combo.setCurrentIndex(
                    p.deposit_refund_status_combo.findData(DEPOSIT_REFUND_UNPAID)
                )
                p.deposit_refund_amount.setText("5000")
                p.set_lessee_claims([LESSEE_CLAIM_DEPOSIT])

        model = build_case_model(wizard)
        ir = document_ir.build_complaint_document(model)
        out_path = tmp_path / f"{case_type}_complaint.docx"
        DocumentGenerator().export_complaint(model, str(out_path))

        _assert_ir_parity(
            ir,
            docx_all_text(out_path),
            build_complaint_text(model),
            build_complaint_html(model),
        )
    finally:
        wizard.hide()
        wizard.deleteLater()


def test_arbitration_ir_matches_docx_and_preview(qapp, tmp_path):
    wizard, _ = make_wizard()
    try:
        prepare_case(wizard, "labor")
        p = wizard.labor_claim_page
        p.procedure_combo.setCurrentIndex(p.procedure_combo.findData(PROCEDURE_NOT_APPLIED))
        p.arb_commission.setText("北京市朝阳区劳动人事争议仲裁委员会")

        model = build_case_model(wizard)
        ir = document_ir.build_arbitration_document(model)
        out_path = tmp_path / "labor_arb.docx"
        DocumentGenerator().export_arbitration_application(model, str(out_path))

        _assert_ir_parity(
            ir,
            docx_all_text(out_path),
            build_arbitration_text(model),
            build_arbitration_html(model),
        )
    finally:
        wizard.hide()
        wizard.deleteLater()


def test_preservation_ir_matches_docx_and_preview(qapp, tmp_path):
    wizard, _ = make_wizard()
    try:
        prepare_case(wizard, "loan")
        model = build_case_model(wizard)
        model.preservation = PreservationApplication(
            enabled=True,
            amount="50000",
            guarantee_mode=PRESERVATION_GUARANTEE_INSURANCE,
            guarantee_provider="示例财产保险股份有限公司",
            guarantee_detail="投保诉讼财产保全责任险并出具电子保函",
            clues_mode=PRESERVATION_CLUES_SPECIFIC,
            clues=[{"clue_type": "bank_account", "identifier": "示例银行尾号8899账户", "detail": "日常收款户"}],
            target_defendant_indices=[0],
            urgency_facts="被告经催讨拒不还款且存在转移资金风险。",
            error_liability_acknowledged=True,
        )
        ir = document_ir.build_preservation_document(model)
        out_path = tmp_path / "loan_preservation.docx"
        DocumentGenerator().export_preservation_application(model, str(out_path))

        _assert_ir_parity(
            ir,
            docx_all_text(out_path),
            build_preservation_text(model),
            build_preservation_html(model),
        )
    finally:
        wizard.hide()
        wizard.deleteLater()
