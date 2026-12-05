# File: tests/test_child_support_case.py
# Purpose: Comprehensive coverage for independent child-support arrears claims,
#          statutory representative, fail-closed gates, DOCX output, and v11 drafts.
# Encoding: UTF-8
"""Tests for the ``child_support`` (抚养费纠纷) workflow and v11 draft roundtrip.

All parties, dates, ID numbers, and amounts are fictional placeholders.
"""

import datetime
import os
from pathlib import Path

import pytest
from docx import Document

from drafts import load_draft, save_draft, schema
from helpers import docx_all_text, make_wizard, prepare_case
from presenters.main_presenter import MainPresenter
from presenters.model_builder import build_case_model
from utils.child_support_security import (
    CAPACITY_MINOR,
    CLAIM_MODE_ARREARS,
    ENFORCEMENT_COURT_DOCUMENT,
    ENFORCEMENT_DIVORCE_AGREEMENT,
    ENFORCEMENT_NOTARIZED_DOCUMENT,
    ENFORCEMENT_UNCERTAIN,
    evaluate_child_support_eligibility,
)
from utils.doc_generator import DocumentGenerator
from utils.document_preview import build_complaint_html, build_complaint_text
from views import dialogs
from views.draft_io import apply_draft, capture_draft


def _setup_valid_child_support_wizard(monkeypatch, tmp_path):
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    monkeypatch.setattr(os.path, "expanduser", lambda *a, **k: str(home))
    wizard, presenter = make_wizard()
    minor_plaintiff = [
        {
            "name": "张小宝（虚构未成年人）",
            "birth_date": "2019-06-01",
            "gender": "男",
            "ethnicity": "汉",
            "id_number": "示例证件号-未成年原告",
            "address": "",
            "phone": "",
        }
    ]
    defendants = [
        {
            "name": "张某乙（虚构被告）",
            "id_number": "示例证件号-被告",
            "address": "北京市示例区示例街8号",
            "phone": "13900000001",
        }
    ]
    prepare_case(
        wizard,
        "child_support",
        plaintiffs=minor_plaintiff,
        defendants=defendants,
    )
    page = wizard.child_support_claim_page
    page.set_statutory_rep_data([
        {
            "name": "李某甲（虚构法定代理人）",
            "gender": "女",
            "birth_date": "1990-02-02",
            "ethnicity": "汉",
            "relation": "母亲",
            "qualification_basis": "离婚协议约定子女由李某甲直接抚养",
            "id_number": "示例证件号-法定代理人",
            "phone": "13700000001",
            "address": "北京市示例区示例路1号",
            "service_address_source": "party_confirmed",
            "confirmed": True,
        }
    ])
    wizard.evidence_page.confirm_all_suggestions()
    return wizard, presenter, home


def test_scenario_1_normal_unpaid_exports_three_docx_and_coexists_with_agent(
    qapp, monkeypatch, tmp_path
):
    """Scenario 1: normal divorce-agreement arrears -> preview + 3 DOCX + optional agent."""
    wizard, presenter, desktop = _setup_valid_child_support_wizard(monkeypatch, tmp_path)
    wizard.party_page.set_agent_data({
        "name": "王律师（虚构代理人）",
        "type": "律师",
        "org": "示例律师事务所",
        "phone": "13600000001",
        "authority": "一般代理",
    })

    page = wizard.child_support_claim_page
    assert page.isComplete() is True
    model = build_case_model(wizard)

    preview_text = build_complaint_text(model)
    preview_html = build_complaint_html(model)
    assert "法定代理人：李某甲（虚构法定代理人）" in preview_text
    assert "诉讼代理人：王律师（虚构代理人）" in preview_text
    assert "具状人：张小宝（虚构未成年人）" in preview_text
    assert "法定代理人（代签）：" in preview_text
    assert "法定代理人（代签）：" in preview_html
    assert preview_text.index("原告：张小宝") < preview_text.index("法定代理人：")
    assert preview_text.index("法定代理人：") < preview_text.index("诉讼代理人：")

    assert presenter.attempt_finish() == MainPresenter.FINISH_SUCCESS
    docs = sorted(Path(desktop).rglob("*.docx"))
    assert len(docs) == 3

    complaint_doc = next(p for p in docs if p.name.endswith("_民事起诉状.docx"))
    address_doc = next(p for p in docs if p.name.endswith("_送达地址确认书.docx"))
    evidence_doc = next(p for p in docs if p.name.endswith("_证据清单.docx"))

    complaint_text = "\n".join(p.text for p in Document(str(complaint_doc)).paragraphs)
    assert "法定代理人：李某甲（虚构法定代理人）" in complaint_text
    assert "系原告张小宝（虚构未成年人）之母亲" in complaint_text
    assert "离婚协议约定子女由李某甲直接抚养" in complaint_text
    assert "诉讼代理人：王律师（虚构代理人）" in complaint_text
    assert "44000.00元" in complaint_text
    assert "具状人：张小宝（虚构未成年人）" in complaint_text
    assert "法定代理人（代签）：" in complaint_text

    address_text = docx_all_text(address_doc)
    assert "未成年原告由法定代理人李某甲（虚构法定代理人）（母亲）代为接收并确认送达地址" in address_text
    assert "确认人（未成年原告之法定代理人李某甲（虚构法定代理人）代为确认）：" in address_text
    assert "北京市示例区示例路1号" in address_text

    evidence_text = docx_all_text(evidence_doc)
    assert "离婚证及婚姻登记材料" in evidence_text
    assert "离婚协议书" in evidence_text


def test_scenario_2_partial_payments_preserve_confirmed_balance(
    qapp, monkeypatch, tmp_path
):
    """Scenario 2: partial payment ledger never overwrites user-confirmed balance."""
    wizard, presenter, desktop = _setup_valid_child_support_wizard(monkeypatch, tmp_path)
    page = wizard.child_support_claim_page
    page.set_payment_rows([
        {"date": "2024-03-10", "amount": "3000", "method": "银行转账", "note": "首笔"},
        {"date": "2024-08-15", "amount": "5000", "method": "微信转账", "note": "第二笔"},
    ])
    page.confirmed_balance.setText("36000")

    assert "8000.00 元" in page.payments_sum_label.text()
    assert page.confirmed_balance.text() == "36000"

    model = build_case_model(wizard)
    facts = model.render_facts()
    claims = model.render_claims()
    assert "2024-03-10通过银行转账支付3000元（首笔）" in facts
    assert "2024-08-15通过微信转账支付5000元（第二笔）" in facts
    assert "以上共已付8000.00元" in facts
    assert "原告方确认尚欠已到期未付抚养费人民币36000.00元" in facts
    assert "人民币36000.00元" in claims[0]

    assert presenter.attempt_finish() == MainPresenter.FINISH_SUCCESS
    assert len(list(Path(desktop).rglob("*.docx"))) == 3


def test_scenario_3_missing_agreement_or_non_positive_balance_blocks(
    qapp, monkeypatch, tmp_path
):
    """Scenario 3: missing agreement terms or balance <= 0 blocks page and export."""
    wizard, presenter, desktop = _setup_valid_child_support_wizard(monkeypatch, tmp_path)
    warnings = []
    monkeypatch.setattr(dialogs, "warning", lambda *a, **k: warnings.append(a))
    page = wizard.child_support_claim_page

    page.agreed_payment_rule.setPlainText("")
    assert page.isComplete() is False
    assert presenter.attempt_finish() == MainPresenter.FINISH_VALIDATION_FAILED
    assert len(list(Path(desktop).rglob("*.docx"))) == 0

    page.agreed_payment_rule.setPlainText("每月2000元。")
    page.confirmed_balance.setText("0")
    assert page.isComplete() is False
    assert presenter.attempt_finish() == MainPresenter.FINISH_VALIDATION_FAILED
    assert len(warnings) == 2
    assert len(list(Path(desktop).rglob("*.docx"))) == 0


def test_scenario_4_unregistered_unconfirmed_rep_adult_or_company_blocks(
    qapp, monkeypatch, tmp_path
):
    """Scenario 4: G1/G3/G4 block unregistered divorce, unconfirmed rep, adult, company."""
    today = datetime.date(2026, 12, 1)
    base_kwargs = {
        "claim_mode": CLAIM_MODE_ARREARS,
        "plaintiff_capacity": CAPACITY_MINOR,
        "divorce_registered": True,
        "divorce_reg_date": "2023-10-15",
        "enforcement_basis": ENFORCEMENT_DIVORCE_AGREEMENT,
        "plaintiff_count": 1,
        "plaintiff_is_company": False,
        "plaintiff_birth_date": "2019-06-01",
        "rep_name": "李某甲（虚构）",
        "rep_relation": "母亲",
        "rep_qualification": "离婚协议约定直接抚养",
        "rep_confirmed": True,
        "agreed_payment_rule": "每月2000元",
        "arrears_period": "2024年1月至2025年10月",
        "confirmed_balance": "44000",
        "today": today,
    }
    assert evaluate_child_support_eligibility(**base_kwargs).eligible is True

    for overrides in (
        {"divorce_registered": None},
        {"divorce_registered": False},
        {"rep_confirmed": False},
        {"rep_relation": ""},
        {"rep_qualification": ""},
        {"plaintiff_birth_date": "2008-12-01"},  # exactly 18 on 2026-12-01
        {"plaintiff_is_company": True},
        {"plaintiff_count": 2},
    ):
        res = evaluate_child_support_eligibility(**{**base_kwargs, **overrides})
        assert res.eligible is False and res.reason

    # Verify wizard + export gate enforce the same blocks.
    wizard, presenter, desktop = _setup_valid_child_support_wizard(monkeypatch, tmp_path)
    monkeypatch.setattr(dialogs, "warning", lambda *a, **k: None)
    wizard.child_support_claim_page.rep_confirmed.setChecked(False)
    assert wizard.child_support_claim_page.isComplete() is False
    assert presenter.attempt_finish() == MainPresenter.FINISH_VALIDATION_FAILED
    assert len(list(Path(desktop).rglob("*.docx"))) == 0


@pytest.mark.parametrize(
    "basis",
    [
        ENFORCEMENT_COURT_DOCUMENT,
        ENFORCEMENT_NOTARIZED_DOCUMENT,
        ENFORCEMENT_UNCERTAIN,
        None,
    ],
)
def test_scenario_5_existing_enforcement_basis_or_uncertain_blocks(
    qapp, monkeypatch, tmp_path, basis
):
    """Scenario 5: court judgment/mediation, notarized doc, or uncertain blocks."""
    wizard, presenter, desktop = _setup_valid_child_support_wizard(monkeypatch, tmp_path)
    monkeypatch.setattr(dialogs, "warning", lambda *a, **k: None)
    page = wizard.child_support_claim_page

    idx = page.enforcement_basis_combo.findData(basis)
    page.enforcement_basis_combo.setCurrentIndex(idx if idx >= 0 else 0)
    assert page.isComplete() is False
    assert presenter.attempt_finish() == MainPresenter.FINISH_VALIDATION_FAILED
    assert len(list(Path(desktop).rglob("*.docx"))) == 0


def test_v13_encrypted_draft_roundtrip_preserves_statutory_rep_and_payments(
    qapp, monkeypatch, tmp_path
):
    """Encrypted DPAPI/storage draft roundtrip preserves child-support v13 fields."""
    wizard, _, _ = _setup_valid_child_support_wizard(monkeypatch, tmp_path)
    page = wizard.child_support_claim_page
    page.set_payment_rows([
        {"date": "2024-05-01", "amount": "2000", "method": "银行转账", "note": "已付部分"},
    ])
    page.confirmed_balance.setText("42000")

    payload = capture_draft(wizard, "evidence")
    document = schema.validate_document(payload)
    assert document.schema_version == schema.SCHEMA_VERSION

    draft_path = tmp_path / "child_support_v13.cfdraft"
    save_draft(str(draft_path), document)

    restored_doc = load_draft(str(draft_path))
    assert restored_doc == document

    restored_wizard, _ = make_wizard()
    restored_wizard.restart()
    result = apply_draft(restored_wizard, restored_doc)
    assert result.resume_page == "evidence"

    r_page = restored_wizard.child_support_claim_page
    assert r_page.get_claim_mode() == CLAIM_MODE_ARREARS
    assert r_page.get_plaintiff_capacity() == CAPACITY_MINOR
    assert r_page.get_divorce_registered() is True
    assert r_page.get_enforcement_basis() == ENFORCEMENT_DIVORCE_AGREEMENT
    assert r_page.rep_name.text() == "李某甲（虚构法定代理人）"
    assert r_page.rep_confirmed.isChecked() is True
    assert r_page.get_payment_rows() == [
        {"date": "2024-05-01", "amount": "2000", "method": "银行转账", "note": "已付部分"},
    ]
    assert r_page.confirmed_balance.text() == "42000"
    assert r_page.isComplete() is True
