# File: tests/test_v15_contract_buyer_a4.py
# Purpose: End-to-end tests for A4 sales-contract buyer role (movable goods only)
#          and draft schema v15 migration/roundtrip.
# Encoding: UTF-8
"""Comprehensive tests for A4 movable-goods buyer perspective & draft schema v15."""

import datetime

import pytest
from PySide6.QtWidgets import QScrollArea

from drafts import SCHEMA_VERSION, load_draft, save_draft, schema
from drafts.errors import DraftValidationError
from helpers import docx_all_text, make_wizard, prepare_case, select_case, set_parties
from models.contract import ContractCaseModel
from models.document_ir import build_complaint_document
from presenters.model_builder import build_case_model
from utils.contract_security import (
    BUYER_BREACH_NON_DELIVERY,
    BUYER_BREACH_QUALITY_DEFECT,
    BUYER_CLAIM_DELIVERY,
    BUYER_CLAIM_PENALTY,
    BUYER_CLAIM_PRICE_REDUCTION,
    BUYER_CLAIM_REFUND,
    BUYER_CLAIM_RETURN_GOODS,
    BUYER_CLAIM_TERMINATION,
    BUYER_DELIVERY_DEFECTIVE,
    BUYER_DELIVERY_NONE,
    BUYER_DELIVERY_PARTIAL,
    BUYER_TERM_NOTIFIED,
    BUYER_TERM_STATUTORY_FUNDAMENTAL,
    CONTRACT_GOODS_MOVABLE,
    CONTRACT_GOODS_REAL_ESTATE,
    CONTRACT_ROLE_BUYER,
    CONTRACT_ROLE_SELLER,
    evaluate_contract_eligibility,
)
from utils.doc_generator import DocumentGenerator
from utils.document_preview import build_complaint_text
from utils.evidence_library import EvidenceLibrary
from utils.security_check import SecurityGuard
from views.draft_io import apply_draft, capture_draft

TODAY = datetime.date(2026, 12, 5)


def _buyer_kwargs(**overrides):
    data = {
        "contract_role": CONTRACT_ROLE_BUYER,
        "contract_date": "2026-06-01",
        "contract_name": "机械设备买卖合同",
        "product_name": "2台数控加工设备（动产货物）",
        "total_amount": "120000",
        "buyer_subject_type": CONTRACT_GOODS_MOVABLE,
        "buyer_delivery_status": BUYER_DELIVERY_NONE,
        "buyer_breach_type": BUYER_BREACH_NON_DELIVERY,
        "buyer_quality_notified": None,
        "buyer_termination_basis": BUYER_TERM_STATUTORY_FUNDAMENTAL,
        "buyer_claims": (BUYER_CLAIM_TERMINATION, BUYER_CLAIM_REFUND, BUYER_CLAIM_PENALTY),
        "buyer_paid_amount": "60000",
        "buyer_pay_date": "2026-06-05",
        "buyer_breach_detail": "约定2026年8月1日前交付设备，逾期经两次书面催告仍未发货。",
        "buyer_objection_date": "",
        "buyer_termination_date": "",
        "buyer_refund_amount": "60000",
        "buyer_price_reduction_amount": "",
        "buyer_penalty_amount": "12000",
        "court_name": "广州市天河区人民法院",
        "require_required_fields": True,
        "require_court": True,
        "today": TODAY,
    }
    data.update(overrides)
    return data


# --------------------------------------------------------------------------- #
# Pure evaluator matrix (CG0-CG4)
# --------------------------------------------------------------------------- #


def test_a4_role_unselected_and_real_estate_scope_block_fail_closed():
    unselected = evaluate_contract_eligibility(contract_role=None)
    assert not unselected.eligible
    assert "原告身份" in unselected.reason

    unconfirmed_goods = evaluate_contract_eligibility(
        **_buyer_kwargs(buyer_subject_type=None)
    )
    assert not unconfirmed_goods.eligible
    assert "动产货物买卖" in unconfirmed_goods.reason

    housing = evaluate_contract_eligibility(
        **_buyer_kwargs(buyer_subject_type=CONTRACT_GOODS_REAL_ESTATE)
    )
    assert not housing.eligible
    assert "房屋／不动产买卖" in housing.reason


def test_a4_mutual_exclusions_and_delivery_preconditions():
    # Delivery + Termination
    del_term = evaluate_contract_eligibility(
        **_buyer_kwargs(buyer_claims=(BUYER_CLAIM_DELIVERY, BUYER_CLAIM_TERMINATION))
    )
    assert not del_term.eligible
    assert "相互排斥" in del_term.reason

    # Price reduction + Return goods
    red_ret = evaluate_contract_eligibility(
        **_buyer_kwargs(
            buyer_delivery_status=BUYER_DELIVERY_DEFECTIVE,
            buyer_breach_type=BUYER_BREACH_QUALITY_DEFECT,
            buyer_quality_notified=True,
            buyer_claims=(BUYER_CLAIM_PRICE_REDUCTION, BUYER_CLAIM_RETURN_GOODS),
            buyer_price_reduction_amount="15000",
        )
    )
    assert not red_ret.eligible
    assert "相互排斥" in red_ret.reason

    # Delivery claim on fully delivered defective goods blocked
    del_on_def = evaluate_contract_eligibility(
        **_buyer_kwargs(
            buyer_delivery_status=BUYER_DELIVERY_DEFECTIVE,
            buyer_breach_type=BUYER_BREACH_QUALITY_DEFECT,
            buyer_quality_notified=True,
            buyer_claims=(BUYER_CLAIM_DELIVERY,),
        )
    )
    assert not del_on_def.eligible

    # Return / price reduction on undelivered goods blocked
    ret_on_none = evaluate_contract_eligibility(
        **_buyer_kwargs(
            buyer_delivery_status=BUYER_DELIVERY_NONE,
            buyer_claims=(BUYER_CLAIM_RETURN_GOODS,),
        )
    )
    assert not ret_on_none.eligible


def test_a4_refund_cap_termination_date_and_art621_quality_warning():
    over_refund = evaluate_contract_eligibility(
        **_buyer_kwargs(buyer_paid_amount="50000", buyer_refund_amount="60000")
    )
    assert not over_refund.eligible
    assert "不能大于原告已付货款总额" in over_refund.reason

    over_reduction = evaluate_contract_eligibility(
        **_buyer_kwargs(
            buyer_delivery_status=BUYER_DELIVERY_DEFECTIVE,
            buyer_breach_type=BUYER_BREACH_QUALITY_DEFECT,
            buyer_quality_notified=True,
            buyer_claims=(BUYER_CLAIM_PRICE_REDUCTION,),
            buyer_paid_amount="50000",
            buyer_price_reduction_amount="55000",
        )
    )
    assert not over_reduction.eligible
    assert "不能大于原告已付货款总额" in over_reduction.reason

    notified_missing_date = evaluate_contract_eligibility(
        **_buyer_kwargs(
            buyer_termination_basis=BUYER_TERM_NOTIFIED,
            buyer_termination_date="",
        )
    )
    assert not notified_missing_date.eligible
    assert "解除通知发出或送达日期" in notified_missing_date.reason

    # Quality defect requires quality_notified selection; False warns per Art. 621
    q_missing = evaluate_contract_eligibility(
        **_buyer_kwargs(
            buyer_delivery_status=BUYER_DELIVERY_DEFECTIVE,
            buyer_breach_type=BUYER_BREACH_QUALITY_DEFECT,
            buyer_quality_notified=None,
            buyer_claims=(BUYER_CLAIM_RETURN_GOODS, BUYER_CLAIM_TERMINATION, BUYER_CLAIM_REFUND),
        )
    )
    assert not q_missing.eligible
    assert "621" in q_missing.reason

    q_late_warn = evaluate_contract_eligibility(
        **_buyer_kwargs(
            buyer_delivery_status=BUYER_DELIVERY_DEFECTIVE,
            buyer_breach_type=BUYER_BREACH_QUALITY_DEFECT,
            buyer_quality_notified=False,
            buyer_claims=(BUYER_CLAIM_RETURN_GOODS, BUYER_CLAIM_TERMINATION, BUYER_CLAIM_REFUND),
        )
    )
    assert q_late_warn.eligible
    assert "第六百二十一条" in q_late_warn.warning


# --------------------------------------------------------------------------- #
# UI role switch, layout fit, model/IR/DOCX/preview parity, presenter gate
# --------------------------------------------------------------------------- #


def _populate_buyer_wizard(
    wizard,
    *,
    delivery_status=BUYER_DELIVERY_NONE,
    breach_type=BUYER_BREACH_NON_DELIVERY,
    claims=(BUYER_CLAIM_TERMINATION, BUYER_CLAIM_REFUND, BUYER_CLAIM_PENALTY),
    term_basis=BUYER_TERM_NOTIFIED,
):
    select_case(wizard, "contract")
    set_parties(wizard)
    p = wizard.contract_claim_page
    p.set_contract_role(CONTRACT_ROLE_BUYER)
    p.contract_date.setText("2026-06-01")
    p.contract_name.setText("机械设备买卖合同")
    p.product_name.setText("2台数控加工设备")
    p.total_amount.setText("120000")
    p.buyer_subject_combo.setCurrentIndex(
        p.buyer_subject_combo.findData(CONTRACT_GOODS_MOVABLE)
    )
    p.buyer_paid_amount.setText("60000")
    p.buyer_pay_date.setText("2026-06-05")
    p.buyer_delivery_combo.setCurrentIndex(
        p.buyer_delivery_combo.findData(delivery_status)
    )
    p.buyer_breach_combo.setCurrentIndex(
        p.buyer_breach_combo.findData(breach_type)
    )
    p.buyer_breach_detail.setPlainText("约定2026年8月1日交货，卖方经催告仍未交付。")
    if breach_type == BUYER_BREACH_QUALITY_DEFECT or delivery_status == BUYER_DELIVERY_DEFECTIVE:
        p.quality_notified_yes.setChecked(True)
        p.buyer_objection_date.setText("2026-08-10")
    p.set_buyer_claims(claims)
    if BUYER_CLAIM_TERMINATION in claims:
        p.buyer_term_basis_combo.setCurrentIndex(
            p.buyer_term_basis_combo.findData(term_basis)
        )
        if term_basis == BUYER_TERM_NOTIFIED:
            p.buyer_termination_date.setText("2026-09-01")
    if BUYER_CLAIM_REFUND in claims:
        p.buyer_refund_amount.setText("60000")
    if BUYER_CLAIM_PRICE_REDUCTION in claims:
        p.buyer_price_reduction_amount.setText("15000")
    if BUYER_CLAIM_PENALTY in claims:
        p.buyer_penalty_amount.setText("12000")
    p.buyer_demand_record.setPlainText("2026年8月15日微信及快递发函催告。")
    p.court_name.setText("广州市天河区人民法院")
    return p


def test_a4_buyer_model_ir_docx_preview_parity_and_minimum_width_fit(qapp, tmp_path):
    wizard, _ = make_wizard()
    try:
        wizard.resize(wizard.minimumSize())
        wizard.show()
        p = _populate_buyer_wizard(wizard)
        wizard.setCurrentId(wizard.PAGE_CONTRACT_CLAIM)
        qapp.processEvents()

        assert p.isComplete()
        assert p.seller_performance_box.isHidden()
        assert p.seller_amounts_box.isHidden()
        assert not p.buyer_facts_box.isHidden()
        assert not p.buyer_claims_box.isHidden()

        for area in p.findChildren(QScrollArea):
            assert area.horizontalScrollBar().maximum() == 0

        model = build_case_model(wizard)
        assert isinstance(model, ContractCaseModel)
        assert not model.delivery_receipt_conflict()

        claims_text = "\n".join(model.all_claims())
        facts_text = model.all_facts()
        assert "确认原告与被告于2026-06-01签订的《机械设备买卖合同》已解除" in claims_text
        assert "退还已付货款本金人民币 60000.00 元" in claims_text
        assert "违约金（或赔偿损失）人民币 12000.00 元" in claims_text
        assert "（动产货物）" in facts_text
        assert "第五百六十五条" in facts_text

        ir = build_complaint_document(model)
        docx_path = tmp_path / "contract_buyer.docx"
        DocumentGenerator().export_complaint(model, str(docx_path))
        doc_text = docx_all_text(str(docx_path))
        preview_text = build_complaint_text(model)
        for phrase in ir.claims:
            assert phrase in doc_text
            assert phrase in preview_text
    finally:
        wizard.hide()
        wizard.deleteLater()


def test_a4_buyer_defective_price_reduction_and_seller_regression(qapp):
    wizard, _ = make_wizard()
    try:
        p = _populate_buyer_wizard(
            wizard,
            delivery_status=BUYER_DELIVERY_DEFECTIVE,
            breach_type=BUYER_BREACH_QUALITY_DEFECT,
            claims=(BUYER_CLAIM_PRICE_REDUCTION,),
        )
        assert p.isComplete()
        model = build_case_model(wizard)
        claims_text = "\n".join(model.all_claims())
        facts_text = model.all_facts()
        assert "减少价款并向原告退还差价人民币 15000.00 元" in claims_text
        assert "第六百一十七条" in facts_text
        assert "2026-08-10" in facts_text

        # Switching back to seller keeps legacy unpaid-goods template untouched
        p.set_contract_role(CONTRACT_ROLE_SELLER)
        p.del_yes.setChecked(True)
        p.delivery_date.setText("2026-07-01")
        p.unpaid_amount.setText("30000")
        assert p.isComplete()
        seller_model = build_case_model(wizard)
        assert "支付货款本金人民币 30000 元" in "\n".join(seller_model.render_claims())
    finally:
        wizard.hide()
        wizard.deleteLater()


def test_a4_evidence_library_and_export_gate_blocks_real_estate(qapp, tmp_path):
    seller_ev = EvidenceLibrary.get_default_evidence("contract", contract_role=CONTRACT_ROLE_SELLER)
    buyer_ev = EvidenceLibrary.get_default_evidence("contract", contract_role=CONTRACT_ROLE_BUYER)
    assert seller_ev != buyer_ev
    assert any("货款支付凭证" in name for name, _ in buyer_ev)
    assert any("质量异议通知" in name for name, _ in buyer_ev)

    wizard, presenter = make_wizard()
    try:
        p = _populate_buyer_wizard(wizard)
        wizard.setCurrentId(wizard.PAGE_EVIDENCE)
        wizard.evidence_page.initializePage()
        qapp.processEvents()
        ev_names = [name for name, _ in wizard.evidence_page.get_evidence_items()]
        assert any("货款支付凭证" in n for n in ev_names)

        # Real estate selection must fail closed on page & export gate
        p.buyer_subject_combo.setCurrentIndex(
            p.buyer_subject_combo.findData(CONTRACT_GOODS_REAL_ESTATE)
        )
        assert not p.isComplete()
        out_dir = tmp_path / "out"
        out_dir.mkdir()
        wizard.export_page.output_dir = str(out_dir)
        assert presenter.attempt_finish() == presenter.FINISH_VALIDATION_FAILED
        assert list(out_dir.glob("*.docx")) == []
    finally:
        wizard.hide()
        wizard.deleteLater()


# --------------------------------------------------------------------------- #
# Draft v15 DPAPI roundtrip, v14 -> v15 migration, unknown v16 rejection & wipe
# --------------------------------------------------------------------------- #


def test_v15_dpapi_roundtrip_and_v14_migration_and_wipe(qapp, tmp_path):
    assert SCHEMA_VERSION >= 15

    wizard, _ = make_wizard()
    restored = None
    try:
        _populate_buyer_wizard(wizard)
        payload = capture_draft(wizard, "evidence")
        document = schema.validate_document(payload)
        assert document.schema_version == SCHEMA_VERSION
        assert document.factual_flags["contract_role"] == CONTRACT_ROLE_BUYER
        assert document.factual_flags["buyer_subject_type"] == CONTRACT_GOODS_MOVABLE
        assert document.factual_flags["buyer_delivery_status"] == BUYER_DELIVERY_NONE
        assert document.factual_flags["buyer_breach_type"] == BUYER_BREACH_NON_DELIVERY
        assert document.factual_flags["buyer_termination_basis"] == BUYER_TERM_NOTIFIED
        assert document.fields["c_buyer_refund_amount"] == "60000"

        draft_path = tmp_path / "contract_buyer_v15.cfdraft"
        save_draft(str(draft_path), document)
        loaded = load_draft(str(draft_path))
        assert loaded == document

        restored, _ = make_wizard()
        restored.restart()
        result = apply_draft(restored, loaded)
        assert result.resume_page == "evidence"
        rp = restored.contract_claim_page
        assert rp.get_contract_role() == CONTRACT_ROLE_BUYER
        assert rp.get_buyer_subject_type() == CONTRACT_GOODS_MOVABLE
        assert rp.get_buyer_claims() == (
            BUYER_CLAIM_TERMINATION,
            BUYER_CLAIM_REFUND,
            BUYER_CLAIM_PENALTY,
        )
        assert rp.buyer_refund_amount.text() == "60000"
        assert rp.buyer_termination_date.text() == "2026-09-01"

        model = build_case_model(restored)
        SecurityGuard.wipe_memory(model)
        assert model.buyer_refund_amount in ("", "0") or set(model.buyer_refund_amount) == {"X"}
        assert model.buyer_breach_detail in ("", "0") or set(model.buyer_breach_detail) == {"X"}
        assert model.buyer_claims == ()
    finally:
        wizard.hide()
        wizard.deleteLater()
        if restored is not None:
            restored.hide()
            restored.deleteLater()

    # v14 -> v15 migration leaves contract_role & buyer fields blank/None
    v14_payload = {
        "schema_version": 14,
        "case_type": "contract",
        "fields": {
            spec.key: ""
            for spec in schema.TEXT_FIELDS["contract"]
            if spec.key not in schema._CONTRACT_FIELDS_ADDED_IN_V15
        },
        "parties": {"plaintiffs": [], "defendants": [], "third_parties": []},
        "rental_obligations": [],
        "statutory_representatives": [],
        "support_payments": [],
        "repayments": [],
        "factual_flags": {"is_delivered": True, "is_signed": True},
        "evidence": {"state": "NOT_INITIALIZED", "rows": []},
        "resume_page": "contract_claim",
        "agent": None,
    }
    v14_payload["fields"]["c_delivery_date"] = "2024-01-05"
    upgraded = schema.validate_document(v14_payload)
    assert upgraded.schema_version == SCHEMA_VERSION
    for key in schema._CONTRACT_FIELDS_ADDED_IN_V15:
        assert upgraded.fields[key] == ""
    for flag in schema._CONTRACT_FLAGS_ADDED_IN_V15:
        assert upgraded.factual_flags[flag] is None

    # Unknown c_buyer_claims token must fail closed
    bad_claims = upgraded.to_payload()
    bad_claims["fields"]["c_buyer_claims"] = "invalid_claim_code"
    with pytest.raises(DraftValidationError):
        schema.validate_document(bad_claims)

    # Unknown future version must fail closed
    bad_future = {**upgraded.to_payload(), "schema_version": SCHEMA_VERSION + 1}
    with pytest.raises(DraftValidationError):
        schema.validate_document(bad_future)
