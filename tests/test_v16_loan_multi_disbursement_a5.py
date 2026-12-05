# File: tests/test_v16_loan_multi_disbursement_a5.py
# Purpose: End-to-end tests for A5 Step 1 (private-loan multi-advance
#          disbursement ledger, unified loan_security evaluator, draft v16).
# Encoding: UTF-8
"""Comprehensive tests for private-loan multi-advance disbursements & schema v16."""

import datetime

import pytest
from PySide6.QtWidgets import QScrollArea

from drafts import SCHEMA_VERSION, load_draft, save_draft, schema
from drafts.errors import DraftValidationError
from helpers import docx_all_text, make_wizard, prepare_case, select_case, set_parties
from models.document_ir import build_complaint_document
from models.loan import LoanCaseModel
from presenters.model_builder import build_case_model
from utils.doc_generator import DocumentGenerator
from utils.document_preview import build_complaint_text
from utils.evidence_library import EvidenceLibrary
from utils.loan_security import (
    LOAN_DISBURSEMENT_MULTIPLE,
    LOAN_DISBURSEMENT_SINGLE,
    evaluate_loan_eligibility,
)
from utils.security_check import SecurityGuard
from views.draft_io import apply_draft, capture_draft, has_meaningful_session

TODAY = datetime.date(2026, 12, 5)

SAMPLE_DISBURSEMENTS = [
    {
        "date": "2024-02-01",
        "amount": "20000",
        "method": "银行转账",
        "voucher": "示例网银回单-001",
    },
    {
        "date": "2024-04-15",
        "amount": "30000",
        "method": "微信转账",
        "voucher": "示例微信转账截图-002",
    },
]

SAMPLE_REPAYMENTS = [
    {
        "date": "2025-01-10",
        "amount": "10000",
        "method": "银行转账",
        "note": "示例第一笔归还",
    },
]


def _multi_loan_kwargs(**overrides):
    data = {
        "disbursement_mode": LOAN_DISBURSEMENT_MULTIPLE,
        "loan_date": "",
        "loan_reason": "经营周转（虚构示例）",
        "principal_amount": "50000.00",
        "payment_method": "",
        "disbursement_records": [dict(r) for r in SAMPLE_DISBURSEMENTS],
        "interest_rate": "12",
        "interest_start_date": "2024-04-15",
        "has_repayment": False,
        "repayment_records": [],
        "remaining_principal": "",
        "demand_date": "2025-06-01",
        "demand_method": "微信催告",
        "court_name": "广州市天河区人民法院",
        "require_required_fields": True,
        "require_court": True,
        "today": TODAY,
    }
    data.update(overrides)
    return data


# --------------------------------------------------------------------------- #
# 1. Pure evaluator matrix (utils/loan_security.py)
# --------------------------------------------------------------------------- #


def test_a5_loan_disbursement_evaluator_matrix():
    # Single-advance backward compatibility passes without disbursement rows
    single_ok = evaluate_loan_eligibility(
        disbursement_mode=LOAN_DISBURSEMENT_SINGLE,
        loan_date="2024-01-10",
        loan_reason="资金周转",
        principal_amount="50000",
        payment_method="银行转账",
        has_repayment=False,
        court_name="广州市天河区人民法院",
        today=TODAY,
    )
    assert single_ok.eligible
    assert single_ok.warning == ""

    # Multi-advance rejects < 2 rows
    too_few = evaluate_loan_eligibility(
        **_multi_loan_kwargs(disbursement_records=[dict(SAMPLE_DISBURSEMENTS[0])])
    )
    assert not too_few.eligible
    assert "至少填写 2 笔" in too_few.reason

    # Invalid date & future date blocked
    bad_date = evaluate_loan_eligibility(
        **_multi_loan_kwargs(
            disbursement_records=[
                {"date": "2024-02", "amount": "20000", "method": "银行转账", "voucher": ""},
                dict(SAMPLE_DISBURSEMENTS[1]),
            ]
        )
    )
    assert not bad_date.eligible
    assert "YYYY-MM-DD" in bad_date.reason

    future_date = evaluate_loan_eligibility(
        **_multi_loan_kwargs(
            disbursement_records=[
                dict(SAMPLE_DISBURSEMENTS[0]),
                {"date": "2026-12-06", "amount": "30000", "method": "银行转账", "voucher": ""},
            ]
        )
    )
    assert not future_date.eligible
    assert "不能晚于今天" in future_date.reason

    # Non-positive / invalid / 3-decimal amount blocked
    for bad_amt in ("0", "-100", "abc", "100.123"):
        bad = evaluate_loan_eligibility(
            **_multi_loan_kwargs(
                disbursement_records=[
                    dict(SAMPLE_DISBURSEMENTS[0]),
                    {"date": "2024-04-15", "amount": bad_amt, "method": "微信", "voucher": ""},
                ]
            )
        )
        assert not bad.eligible

    # Missing payment method blocked
    no_method = evaluate_loan_eligibility(
        **_multi_loan_kwargs(
            disbursement_records=[
                dict(SAMPLE_DISBURSEMENTS[0]),
                {"date": "2024-04-15", "amount": "30000", "method": "", "voucher": ""},
            ]
        )
    )
    assert not no_method.eligible
    assert "交付方式" in no_method.reason

    # Principal mismatch vs sum blocked
    mismatch = evaluate_loan_eligibility(
        **_multi_loan_kwargs(principal_amount="45000")
    )
    assert not mismatch.eligible
    assert "不一致" in mismatch.reason
    assert mismatch.focus_key == "principal"

    # Matching sum + interest emits multi-advance non-temporary-interest warning
    multi_ok = evaluate_loan_eligibility(**_multi_loan_kwargs())
    assert multi_ok.eligible
    assert "不自动逐笔暂计利息总额" in multi_ok.warning

    # Multi-advance + repayment emits both interest & no-auto-offset advisories
    multi_rep = evaluate_loan_eligibility(
        **_multi_loan_kwargs(
            has_repayment=True,
            repayment_records=[dict(SAMPLE_REPAYMENTS[0])],
            remaining_principal="42000",
        )
    )
    assert multi_rep.eligible
    assert "《民法典》第560–561条" in multi_rep.warning

    # Partial demand / missing court blocked
    half_demand = evaluate_loan_eligibility(
        **_multi_loan_kwargs(demand_date="2025-06-01", demand_method="")
    )
    assert not half_demand.eligible

    no_court = evaluate_loan_eligibility(**_multi_loan_kwargs(court_name=""))
    assert not no_court.eligible
    assert no_court.focus_key == "court_name"


# --------------------------------------------------------------------------- #
# 2. Model / Document IR / DOCX / Preview parity (no auto temporary interest)
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("with_repayment", [False, True])
@pytest.mark.parametrize("with_start_date", [True, False])
def test_a5_multi_disbursement_model_ir_docx_preview_parity(
    tmp_path, with_repayment, with_start_date
):
    model = LoanCaseModel()
    model.disbursement_mode = LOAN_DISBURSEMENT_MULTIPLE
    model.disbursement_records = [dict(r) for r in SAMPLE_DISBURSEMENTS]
    model.loan_reason = "资金周转"
    model.principal_amount = "50000.00"
    model.interest_rate = "12"
    model.interest_start_date = "2024-04-15" if with_start_date else ""
    model.has_iou = True
    model.has_repayment = with_repayment
    if with_repayment:
        model.repayment_records = [dict(r) for r in SAMPLE_REPAYMENTS]
        model.remaining_principal = "42000"
    model.demand_date = "2025-06-01"
    model.demand_method = "微信催告"
    model.court_name = "广州市天河区人民法院"
    from models.base import EvidenceItem, PartyInfo

    model.evidences = [
        EvidenceItem(name, target)
        for name, target in EvidenceLibrary.get_default_evidence(
            "loan", loan_multi_disbursement=True
        )
    ]

    model.party_manager.add_party(0, PartyInfo(name="张三（虚构原告）", id_number="示例原告证件"))
    model.party_manager.add_party(1, PartyInfo(name="李四（虚构被告）", id_number="示例被告证件"))

    claims = model.render_claims()
    facts = model.render_facts()
    claims_text = "\n".join(claims)

    # Multi-advance must NEVER synthesize a temporary calculated interest sum.
    assert "暂计至" not in claims_text
    assert "分 2 笔向原告借款" in facts
    assert "2024-02-01至2024-04-15期间" in facts
    assert "示例网银回单-001" in facts
    assert "示例微信转账截图-002" in facts

    if with_repayment:
        assert "剩余借款本金人民币 42000 元" in claims_text
        assert "冲抵顺序" in claims_text
        assert "冲抵顺序" in facts
        assert "示例第一笔归还" in facts
    else:
        assert "借款本金人民币 50000.00 元" in claims_text

    ir = build_complaint_document(model)
    preview = build_complaint_text(model)
    out_path = tmp_path / "loan_multi.docx"
    DocumentGenerator().export_complaint(model, str(out_path))
    docx_text = docx_all_text(out_path)

    for block in ir.claims:
        assert block in preview
        assert block in docx_text
    assert facts in preview
    assert facts in docx_text


# --------------------------------------------------------------------------- #
# 3. Qt Wizard UI, no-overwrite tally, responsive layout & MainPresenter gate
# --------------------------------------------------------------------------- #


def _populate_multi_loan_wizard(wizard, *, sync_principal=True, with_repayment=False):
    wizard.restart()
    wizard.next()  # -> case selection
    select_case(wizard, "loan")
    wizard.next()  # -> party
    set_parties(
        wizard,
        plaintiffs=[{"name": "张三（多笔出借原告）", "id_number": "示例证件号-原告", "address": "北京市示例区示例路1号", "phone": "13800000001"}],
        defendants=[{"name": "李四（多笔出借被告）", "id_number": "示例证件号-被告", "address": "上海市示例区示例街2号", "phone": "13900000002"}],
    )
    wizard.next()  # -> loan claim page

    p = wizard.loan_claim_page
    p.set_disbursement_mode(LOAN_DISBURSEMENT_MULTIPLE)
    p.loan_reason.setText("经营周转")
    p.set_disbursement_rows(SAMPLE_DISBURSEMENTS)
    if sync_principal:
        p.apply_disbursement_total_to_principal()
    else:
        p.principal.setText("45000")
    p.iou_yes.setChecked(True)
    p.rate.setText("12")
    p.start_date.setText("2024-04-15")
    if with_repayment:
        p.repayment_yes.setChecked(True)
        p.set_repayment_rows(SAMPLE_REPAYMENTS)
        p.remaining_principal.setText("42000")
    else:
        p.repayment_no.setChecked(True)
    p.demand_date.setText("2025-06-01")
    p.demand_method.setText("微信催告")
    p.court_name.setText("广州市天河区人民法院")
    return p


def test_a5_loan_multi_ui_no_silent_overwrite_layout_and_export_gate(
    qapp, tmp_path, monkeypatch, dialog_recorder
):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setattr("os.path.expanduser", lambda *a, **k: str(home))

    wizard, presenter = make_wizard()
    try:
        assert not has_meaningful_session(wizard)
        p = _populate_multi_loan_wizard(wizard, sync_principal=False, with_repayment=True)

        # Switching to multi mode hides single-advance controls and reveals table
        assert p.loan_date.isHidden()
        assert p.payment_method.isHidden()
        assert not p.disbursement_panel.isHidden()

        # Manual principal "45000" is NOT silently overwritten when rows sum to 50000.00
        assert p.principal.text() == "45000"
        assert "50,000.00 元" in p.disbursement_summary_label.text() or "50000.00 元" in p.disbursement_summary_label.text()
        assert p.apply_disbursement_total_btn.isEnabled()
        assert not p.isComplete()
        assert not p.validatePage()

        # MainPresenter export gate blocks mismatched principal
        result = presenter.attempt_finish()
        assert result == presenter.FINISH_VALIDATION_FAILED
        assert any(d["kind"] == "warning" for d in dialog_recorder)
        assert not list(home.rglob("*.docx"))

        # Check responsive minimum width (880x640) with both ledgers visible
        wizard.resize(880, 640)
        wizard.show()
        qapp.processEvents()
        scroll = p.findChild(QScrollArea)
        assert scroll is not None
        assert scroll.horizontalScrollBar().maximum() <= 2

        # User explicitly clicks "按明细合计填入本金" -> reconciled -> export succeeds
        dialog_recorder.clear()
        p.apply_disbursement_total_btn.click()
        qapp.processEvents()
        assert p.principal.text() == "50000.00"
        assert p.isComplete()

        wizard.next()  # -> evidence page
        ev_names = [
            row["name"] for row in wizard.evidence_page.snapshot_evidence("loan")["rows"]
        ]
        assert any("多笔出借汇总明细" in name for name in ev_names)
        wizard.evidence_page.confirm_all_suggestions()

        wizard.next()  # -> export page
        assert wizard.currentId() == wizard.PAGE_EXPORT

        result = presenter.attempt_finish()
        assert result == presenter.FINISH_SUCCESS
        docs = sorted((home / "Desktop").rglob("*.docx"))
        assert len(docs) == 3
        complaint = [d for d in docs if "民事起诉状" in d.name][0]
        text = docx_all_text(complaint)
        assert "分 2 笔向原告借款" in text
        assert "暂计至" not in text
    finally:
        wizard.hide()
        wizard.deleteLater()


# --------------------------------------------------------------------------- #
# 4. Schema v16 DPAPI roundtrip, v15 -> v16 migration, v17 reject & memory wipe
# --------------------------------------------------------------------------- #


def test_v16_dpapi_roundtrip_v15_migration_and_wipe(qapp, tmp_path):
    assert SCHEMA_VERSION >= 16

    wizard, _ = make_wizard()
    restored = None
    try:
        _populate_multi_loan_wizard(wizard, sync_principal=True, with_repayment=True)
        payload = capture_draft(wizard, "evidence")
        document = schema.validate_document(payload)
        assert document.schema_version == SCHEMA_VERSION
        assert document.factual_flags["loan_disbursement_mode"] == LOAN_DISBURSEMENT_MULTIPLE
        assert len(document.loan_disbursements) == 2
        assert document.loan_disbursements[0]["voucher"] == "示例网银回单-001"

        draft_path = tmp_path / "loan_multi_v16.cfdraft"
        save_draft(str(draft_path), document)
        loaded = load_draft(str(draft_path))
        assert loaded == document

        restored, _ = make_wizard()
        restored.restart()
        result = apply_draft(restored, loaded)
        assert result.resume_page == "evidence"
        rp = restored.loan_claim_page
        assert rp.get_disbursement_mode() == LOAN_DISBURSEMENT_MULTIPLE
        assert len(rp.get_disbursement_rows()) == 2
        assert rp.principal.text() == "50000.00"
        assert rp.remaining_principal.text() == "42000"

        model = build_case_model(restored)
        SecurityGuard.wipe_memory(model)
        assert model.disbursement_records == []
        assert model.disbursement_mode in (None, "") or set(str(model.disbursement_mode)) == {"X"}
    finally:
        wizard.hide()
        wizard.deleteLater()
        if restored is not None:
            restored.hide()
            restored.deleteLater()

    # v15 -> v16 migration initializes loan_disbursements=[] and mode=None
    v15_payload = {
        "schema_version": 15,
        "case_type": "loan",
        "fields": {spec.key: "" for spec in schema.TEXT_FIELDS["loan"]},
        "parties": {"plaintiffs": [], "defendants": [], "third_parties": []},
        "factual_flags": {"has_iou": True, "has_repayment": False},
        "evidence": {"state": "NOT_INITIALIZED", "rows": []},
        "repayments": [],
        "rental_obligations": [],
        "statutory_representatives": [],
        "support_payments": [],
        "resume_page": "loan_claim",
        "agent": None,
    }
    v15_payload["fields"]["loan_date"] = "2024-01-01"
    v15_payload["fields"]["principal"] = "30000"
    upgraded = schema.validate_document(v15_payload)
    assert upgraded.schema_version == SCHEMA_VERSION
    assert upgraded.loan_disbursements == ()
    assert upgraded.factual_flags["loan_disbursement_mode"] is None
    assert upgraded.fields["principal"] == "30000"

    # Non-loan draft carrying loan_disbursements must be rejected
    bad_other = upgraded.to_payload()
    bad_other["case_type"] = "property"
    bad_other["fields"] = {spec.key: "" for spec in schema.TEXT_FIELDS["property"]}
    bad_other["factual_flags"] = {}
    bad_other["loan_disbursements"] = [dict(SAMPLE_DISBURSEMENTS[0])]
    with pytest.raises(DraftValidationError):
        schema.validate_document(bad_other)

    # Non-numeric disbursement amount must be rejected
    bad_amt = upgraded.to_payload()
    bad_amt["loan_disbursements"] = [
        {"date": "2024-02-01", "amount": "invalid-money", "method": "银行转账", "voucher": ""}
    ]
    with pytest.raises(DraftValidationError):
        schema.validate_document(bad_amt)

    # Unknown future version must fail closed
    bad_future = {**upgraded.to_payload(), "schema_version": SCHEMA_VERSION + 1}
    with pytest.raises(DraftValidationError):
        schema.validate_document(bad_future)
