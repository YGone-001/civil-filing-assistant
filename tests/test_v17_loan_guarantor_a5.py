# File: tests/test_v17_loan_guarantor_a5.py
# Purpose: End-to-end tests for A5 Step 2 (private-loan structured guarantors,
#          general/joint distinction, explicit period checks, draft v17).
# Encoding: UTF-8
"""Comprehensive tests for private-loan guarantor support & draft schema v17."""

import datetime

import pytest
from PySide6.QtWidgets import QScrollArea

from drafts import SCHEMA_VERSION, load_draft, save_draft, schema
from drafts.errors import DraftValidationError
from helpers import docx_all_text, make_wizard, select_case, set_parties
from models.base import EvidenceItem, PartyInfo
from models.document_ir import build_complaint_document
from models.loan import LoanCaseModel
from presenters.model_builder import build_case_model
from utils.doc_generator import DocumentGenerator
from utils.document_preview import build_complaint_text
from utils.evidence_library import EvidenceLibrary
from utils.loan_security import (
    GUARANTEE_PERIOD_AGREED,
    GUARANTEE_PERIOD_UNAGREED,
    GUARANTEE_TYPE_GENERAL,
    GUARANTEE_TYPE_JOINT,
    LOAN_DISBURSEMENT_SINGLE,
    LOAN_GUARANTOR_NONE,
    LOAN_GUARANTOR_PRESENT,
    evaluate_loan_eligibility,
)
from utils.security_check import SecurityGuard
from views.draft_io import apply_draft, capture_draft, has_meaningful_session

TODAY = datetime.date(2026, 12, 5)


def _guarantor_row(
    *,
    is_guarantor=True,
    guarantee_type=GUARANTEE_TYPE_JOINT,
    guarantee_period_mode=GUARANTEE_PERIOD_AGREED,
    guarantee_period_text="主债务履行期限届满之日起二年",
    guarantee_date="2024-03-01",
    guarantee_scope="借款本金、利息及实现债权的费用",
):
    return {
        "is_guarantor": is_guarantor,
        "guarantee_type": guarantee_type,
        "guarantee_period_mode": guarantee_period_mode,
        "guarantee_period_text": guarantee_period_text,
        "guarantee_date": guarantee_date,
        "guarantee_scope": guarantee_scope,
    }


def _loan_guarantor_kwargs(**overrides):
    data = {
        "disbursement_mode": LOAN_DISBURSEMENT_SINGLE,
        "loan_date": "2024-03-01",
        "loan_reason": "资金周转（虚构测试）",
        "principal_amount": "80000",
        "payment_method": "银行转账",
        "guarantor_mode": LOAN_GUARANTOR_PRESENT,
        "guarantor_rows": [
            _guarantor_row(
                is_guarantor=False,
                guarantee_type=None,
                guarantee_period_mode=None,
                guarantee_period_text="",
                guarantee_date="",
                guarantee_scope="",
            ),
            _guarantor_row(guarantee_type=GUARANTEE_TYPE_JOINT),
        ],
        "defendant_names": ["李四（借款人）", "王五（保证人）"],
        "interest_rate": "10",
        "interest_start_date": "2024-03-01",
        "has_repayment": False,
        "court_name": "广州市天河区人民法院",
        "require_required_fields": True,
        "require_court": True,
        "today": TODAY,
    }
    data.update(overrides)
    return data


# --------------------------------------------------------------------------- #
# 1. Pure evaluator matrix (general vs joint, no inference, Art. 686/687/692)
# --------------------------------------------------------------------------- #


def test_a5_guarantor_evaluator_matrix():
    # None mode remains backward compatible
    none_ok = evaluate_loan_eligibility(
        disbursement_mode=LOAN_DISBURSEMENT_SINGLE,
        loan_date="2024-03-01",
        loan_reason="资金周转",
        principal_amount="50000",
        payment_method="银行转账",
        guarantor_mode=LOAN_GUARANTOR_NONE,
        has_repayment=False,
        court_name="广州市天河区人民法院",
        today=TODAY,
    )
    assert none_ok.eligible
    assert none_ok.warning == ""

    # Present with 0 marked guarantors is blocked
    unmarked = evaluate_loan_eligibility(
        **_loan_guarantor_kwargs(
            guarantor_rows=[
                _guarantor_row(
                    is_guarantor=False,
                    guarantee_type=None,
                    guarantee_period_mode=None,
                    guarantee_period_text="",
                    guarantee_date="",
                    guarantee_scope="",
                ),
            ],
            defendant_names=["李四（借款人）"],
        )
    )
    assert not unmarked.eligible
    assert "至少将一名被告标记为保证人" in unmarked.reason

    # Marked guarantor without explicit guarantee_type must fail closed (never infer Art. 686)
    no_type = evaluate_loan_eligibility(
        **_loan_guarantor_kwargs(
            guarantor_rows=[
                _guarantor_row(is_guarantor=False, guarantee_type=None, guarantee_period_mode=None, guarantee_period_text="", guarantee_date="", guarantee_scope=""),
                _guarantor_row(guarantee_type=None),
            ]
        )
    )
    assert not no_type.eligible
    assert "第六百八十六条" in no_type.reason

    # Missing period mode / missing period text on agreed / bad & future guarantee_date
    no_period = evaluate_loan_eligibility(
        **_loan_guarantor_kwargs(
            guarantor_rows=[
                _guarantor_row(is_guarantor=False, guarantee_type=None, guarantee_period_mode=None, guarantee_period_text="", guarantee_date="", guarantee_scope=""),
                _guarantor_row(guarantee_period_mode=None),
            ]
        )
    )
    assert not no_period.eligible

    agreed_empty = evaluate_loan_eligibility(
        **_loan_guarantor_kwargs(
            guarantor_rows=[
                _guarantor_row(is_guarantor=False, guarantee_type=None, guarantee_period_mode=None, guarantee_period_text="", guarantee_date="", guarantee_scope=""),
                _guarantor_row(guarantee_period_mode=GUARANTEE_PERIOD_AGREED, guarantee_period_text=""),
            ]
        )
    )
    assert not agreed_empty.eligible

    bad_date = evaluate_loan_eligibility(
        **_loan_guarantor_kwargs(
            guarantor_rows=[
                _guarantor_row(is_guarantor=False, guarantee_type=None, guarantee_period_mode=None, guarantee_period_text="", guarantee_date="", guarantee_scope=""),
                _guarantor_row(guarantee_date="2024-03"),
            ]
        )
    )
    assert not bad_date.eligible

    future_date = evaluate_loan_eligibility(
        **_loan_guarantor_kwargs(
            guarantor_rows=[
                _guarantor_row(is_guarantor=False, guarantee_type=None, guarantee_period_mode=None, guarantee_period_text="", guarantee_date="", guarantee_scope=""),
                _guarantor_row(guarantee_date="2026-12-06"),
            ]
        )
    )
    assert not future_date.eligible

    # General guarantor alone without any borrower defendant is blocked (Art. 687)
    general_only = evaluate_loan_eligibility(
        **_loan_guarantor_kwargs(
            guarantor_rows=[_guarantor_row(guarantee_type=GUARANTEE_TYPE_GENERAL)],
            defendant_names=["王五（仅一般保证人）"],
        )
    )
    assert not general_only.eligible
    assert "第六百八十七条" in general_only.reason

    # General guarantor + borrower + unagreed period passes with Art. 687 & Art. 692 warnings
    general_ok = evaluate_loan_eligibility(
        **_loan_guarantor_kwargs(
            guarantor_rows=[
                _guarantor_row(is_guarantor=False, guarantee_type=None, guarantee_period_mode=None, guarantee_period_text="", guarantee_date="", guarantee_scope=""),
                _guarantor_row(
                    guarantee_type=GUARANTEE_TYPE_GENERAL,
                    guarantee_period_mode=GUARANTEE_PERIOD_UNAGREED,
                    guarantee_period_text="",
                ),
            ]
        )
    )
    assert general_ok.eligible
    assert "先诉抗辩权" in general_ok.warning
    assert "六个月" in general_ok.warning
    assert "第六百九十二条" in general_ok.warning

    # Joint-guarantor-only allowed with Art. 688 advisory warning
    joint_only = evaluate_loan_eligibility(
        **_loan_guarantor_kwargs(
            guarantor_rows=[_guarantor_row(guarantee_type=GUARANTEE_TYPE_JOINT)],
            defendant_names=["王五（连带保证人）"],
        )
    )
    assert joint_only.eligible
    assert "第六百八十八条" in joint_only.warning


# --------------------------------------------------------------------------- #
# 2. Model / Document IR / DOCX / Preview parity
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("joint_only", [False, True])
def test_a5_guarantor_model_ir_docx_preview_parity(tmp_path, joint_only):
    model = LoanCaseModel()
    model.loan_date = "2024-03-01"
    model.loan_reason = "经营周转"
    model.principal_amount = "80000"
    model.payment_method = "银行转账"
    model.interest_rate = "10"
    model.interest_start_date = "2024-03-01"
    model.has_iou = True
    model.has_repayment = False
    model.demand_date = "2025-05-01"
    model.demand_method = "微信催告"
    model.court_name = "广州市天河区人民法院"
    model.guarantor_mode = LOAN_GUARANTOR_PRESENT
    model.evidences = [
        EvidenceItem(name, target)
        for name, target in EvidenceLibrary.get_default_evidence(
            "loan", loan_has_guarantor=True
        )
    ]
    model.party_manager.add_party(0, PartyInfo(name="张三（虚构原告）", id_number="示例原告证件"))

    if joint_only:
        model.party_manager.add_party(1, PartyInfo(name="赵六（连带保证人）", id_number="示例保证人证件1"))
        model.guarantor_rows = [_guarantor_row(guarantee_type=GUARANTEE_TYPE_JOINT)]
    else:
        model.party_manager.add_party(1, PartyInfo(name="李四（主借款人）", id_number="示例借款人证件"))
        model.party_manager.add_party(1, PartyInfo(name="王五（一般保证人）", id_number="示例保证人证件1"))
        model.party_manager.add_party(1, PartyInfo(name="赵六（连带保证人）", id_number="示例保证人证件2"))
        model.guarantor_rows = [
            _guarantor_row(is_guarantor=False, guarantee_type=None, guarantee_period_mode=None, guarantee_period_text="", guarantee_date="", guarantee_scope=""),
            _guarantor_row(
                guarantee_type=GUARANTEE_TYPE_GENERAL,
                guarantee_period_mode=GUARANTEE_PERIOD_UNAGREED,
                guarantee_period_text="",
            ),
            _guarantor_row(guarantee_type=GUARANTEE_TYPE_JOINT),
        ]

    claims_text = "\n".join(model.render_claims())
    facts = model.render_facts()

    if joint_only:
        assert "被告赵六（连带保证人）就上述借款本金人民币 80000 元向原告承担连带清偿责任" in claims_text
        assert "主借款人因经营周转向原告借款" in facts
        assert "被告赵六（连带保证人）为上述借款提供连带责任保证" in facts
    else:
        assert "判令被告李四（主借款人）向原告偿还借款本金" in claims_text
        assert "判令被告赵六（连带保证人）对上述借款债务承担连带清偿责任" in claims_text
        assert "判令被告王五（一般保证人）对上述借款债务承担一般保证责任" in claims_text
        assert "强制执行仍不能履行时" in claims_text
        assert "被告王五（一般保证人）为上述借款提供一般保证" in facts
        assert "第六百九十二条人工核对" in facts

    ir = build_complaint_document(model)
    preview = build_complaint_text(model)
    out_path = tmp_path / "loan_guarantor.docx"
    DocumentGenerator().export_complaint(model, str(out_path))
    docx_text = docx_all_text(out_path)

    for block in ir.claims:
        assert block in preview
        assert block in docx_text
    assert facts in preview
    assert facts in docx_text


# --------------------------------------------------------------------------- #
# 3. Qt Wizard UI, party binding, export gate, responsive layout & draft v17
# --------------------------------------------------------------------------- #


def _populate_guarantor_wizard(wizard, *, complete_guarantor=True):
    wizard.restart()
    wizard.next()  # -> case selection
    select_case(wizard, "loan")
    wizard.next()  # -> party
    set_parties(
        wizard,
        plaintiffs=[{"name": "张三（虚构原告）", "id_number": "示例证件-原告", "address": "北京市示例区示例路1号", "phone": "13800000001"}],
        defendants=[
            {"name": "李四（借款人）", "id_number": "示例证件-借款人", "address": "上海市示例区示例街2号", "phone": "13900000002"},
            {"name": "王五（保证人）", "id_number": "示例证件-保证人", "address": "广州市示例区示例路3号", "phone": "13900000003"},
        ],
    )
    wizard.next()  # -> loan claim page (triggers initializePage -> sync_guarantor_rows)

    p = wizard.loan_claim_page
    p.loan_date.setText("2024-03-01")
    p.loan_reason.setText("经营周转")
    p.payment_method.setText("银行转账")
    p.principal.setText("80000")
    p.iou_yes.setChecked(True)
    p.repayment_no.setChecked(True)
    p.court_name.setText("广州市天河区人民法院")

    p.set_guarantor_mode(LOAN_GUARANTOR_PRESENT)
    cards = p._defendant_cards()
    guarantor_state = p._guarantor_rows[cards[1]["party_id"]]
    guarantor_state["is_guarantor"].setChecked(True)
    if complete_guarantor:
        guarantor_state["guarantee_type"].setCurrentIndex(
            guarantor_state["guarantee_type"].findData(GUARANTEE_TYPE_GENERAL)
        )
        guarantor_state["guarantee_period_mode"].setCurrentIndex(
            guarantor_state["guarantee_period_mode"].findData(GUARANTEE_PERIOD_AGREED)
        )
        guarantor_state["guarantee_period_text"].setText("主债务履行期届满之日起二年")
        guarantor_state["guarantee_date"].setText("2024-03-01")
        guarantor_state["guarantee_scope"].setText("本金及利息")
    return p, guarantor_state


def test_a5_guarantor_ui_fail_closed_layout_and_export_gate(
    qapp, tmp_path, monkeypatch, dialog_recorder
):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setattr("os.path.expanduser", lambda *a, **k: str(home))

    wizard, presenter = make_wizard()
    try:
        assert not has_meaningful_session(wizard)
        p, g_state = _populate_guarantor_wizard(wizard, complete_guarantor=False)

        assert not p.guarantor_container.isHidden()
        assert has_meaningful_session(wizard)
        assert not p.isComplete()
        assert not p.validatePage()
        assert "第六百八十六条" in p.guarantor_hint.text()

        # Export gate must block unconfirmed guarantee type
        result = presenter.attempt_finish()
        assert result == presenter.FINISH_VALIDATION_FAILED
        assert any(d["kind"] == "warning" for d in dialog_recorder)
        assert not list(home.rglob("*.docx"))

        # Complete guarantee fields and check 880x640 responsive layout
        g_state["guarantee_type"].setCurrentIndex(
            g_state["guarantee_type"].findData(GUARANTEE_TYPE_GENERAL)
        )
        g_state["guarantee_period_mode"].setCurrentIndex(
            g_state["guarantee_period_mode"].findData(GUARANTEE_PERIOD_AGREED)
        )
        g_state["guarantee_period_text"].setText("主债务履行期届满之日起二年")
        assert p.isComplete()

        wizard.resize(880, 640)
        wizard.show()
        qapp.processEvents()
        scroll = p.findChild(QScrollArea)
        assert scroll is not None
        assert scroll.horizontalScrollBar().maximum() <= 2

        wizard.next()  # -> evidence page
        ev_names = [
            row["name"] for row in wizard.evidence_page.snapshot_evidence("loan")["rows"]
        ]
        assert any("保证合同" in name for name in ev_names)
        wizard.evidence_page.confirm_all_suggestions()

        wizard.next()  # -> export page
        assert wizard.currentId() == wizard.PAGE_EXPORT

        dialog_recorder.clear()
        result = presenter.attempt_finish()
        assert result == presenter.FINISH_SUCCESS
        docs = sorted((home / "Desktop").rglob("*.docx"))
        assert len(docs) == 3
        complaint = [d for d in docs if "民事起诉状" in d.name][0]
        text = docx_all_text(complaint)
        assert "承担一般保证责任" in text
        assert "被告王五（保证人）为上述借款提供一般保证" in text
    finally:
        wizard.hide()
        wizard.deleteLater()


def test_v17_dpapi_roundtrip_v16_migration_and_wipe(qapp, tmp_path):
    assert SCHEMA_VERSION >= 17

    wizard, _ = make_wizard()
    restored = None
    try:
        _populate_guarantor_wizard(wizard, complete_guarantor=True)
        payload = capture_draft(wizard, "evidence")
        document = schema.validate_document(payload)
        assert document.schema_version == SCHEMA_VERSION
        assert document.factual_flags["loan_guarantor_mode"] == LOAN_GUARANTOR_PRESENT
        assert len(document.loan_guarantors) == 2
        assert document.loan_guarantors[0]["is_guarantor"] is False
        assert document.loan_guarantors[1]["is_guarantor"] is True
        assert document.loan_guarantors[1]["guarantee_type"] == GUARANTEE_TYPE_GENERAL

        draft_path = tmp_path / "loan_guarantor_v17.cfdraft"
        save_draft(str(draft_path), document)
        loaded = load_draft(str(draft_path))
        assert loaded == document

        restored, _ = make_wizard()
        restored.restart()
        result = apply_draft(restored, loaded)
        assert result.resume_page == "evidence"
        rp = restored.loan_claim_page
        assert rp.get_guarantor_mode() == LOAN_GUARANTOR_PRESENT
        rows = rp.get_guarantor_rows()
        assert len(rows) == 2
        assert rows[1]["is_guarantor"] is True
        assert rows[1]["guarantee_type"] == GUARANTEE_TYPE_GENERAL
        assert rows[1]["guarantee_period_text"] == "主债务履行期届满之日起二年"

        model = build_case_model(restored)
        SecurityGuard.wipe_memory(model)
        assert model.guarantor_rows == []
        assert model.guarantor_mode in (None, "") or set(str(model.guarantor_mode)) == {"X"}
    finally:
        wizard.hide()
        wizard.deleteLater()
        if restored is not None:
            restored.hide()
            restored.deleteLater()

    # v16 -> v17 migration leaves loan_guarantors=[] and loan_guarantor_mode=None
    v16_payload = {
        "schema_version": 16,
        "case_type": "loan",
        "fields": {spec.key: "" for spec in schema.TEXT_FIELDS["loan"]},
        "parties": {"plaintiffs": [], "defendants": [], "third_parties": []},
        "factual_flags": {
            "loan_disbursement_mode": LOAN_DISBURSEMENT_SINGLE,
            "has_iou": True,
            "has_repayment": False,
        },
        "evidence": {"state": "NOT_INITIALIZED", "rows": []},
        "repayments": [],
        "loan_disbursements": [],
        "rental_obligations": [],
        "statutory_representatives": [],
        "support_payments": [],
        "resume_page": "loan_claim",
        "agent": None,
    }
    upgraded = schema.validate_document(v16_payload)
    assert upgraded.schema_version == SCHEMA_VERSION
    assert upgraded.loan_guarantors == ()
    assert upgraded.factual_flags["loan_guarantor_mode"] is None

    # Mismatched guarantor length vs defendant count must fail closed
    bad_len = upgraded.to_payload()
    bad_len["loan_guarantors"] = [_guarantor_row()]
    with pytest.raises(DraftValidationError):
        schema.validate_document(bad_len)

    # Non-loan draft carrying loan_guarantors must fail closed
    bad_other = upgraded.to_payload()
    bad_other["case_type"] = "contract"
    bad_other["fields"] = {spec.key: "" for spec in schema.TEXT_FIELDS["contract"]}
    bad_other["factual_flags"] = {name: None for name in schema.FLAG_FIELDS["contract"]}
    bad_other["parties"]["defendants"] = [{
        "party_id": "a" * 32,
        "name": "测试被告",
        "id_number": "",
        "address": "",
        "phone": "",
        "is_company": False,
        "credit_code": "",
        "legal_representative": "",
        "gender": "",
        "birth_date": "",
        "ethnicity": "",
        "ethnicity_other": "",
        "occupation": "",
        "service_address_source": "unconfirmed",
        "id_type": "",
        "workplace": "",
        "position": "",
        "habitual_residence": "",
        "registered_address": "",
        "organization_type": "",
    }]
    bad_other["loan_guarantors"] = [dict(_guarantor_row(), defendant_id="a" * 32)]
    with pytest.raises(DraftValidationError):
        schema.validate_document(bad_other)

    # Unknown future version must fail closed
    bad_future = {**upgraded.to_payload(), "schema_version": SCHEMA_VERSION + 1}
    with pytest.raises(DraftValidationError):
        schema.validate_document(bad_future)
