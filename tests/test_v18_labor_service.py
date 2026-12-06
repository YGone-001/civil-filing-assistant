# File: tests/test_v18_labor_service.py
# Purpose: Unit, draft-schema, presenter, DOCX, and Qt UI tests for v18 labor_service.
# Encoding: UTF-8
"""Comprehensive tests for the 8th case type: personal labor-service dispute (v18).

All litigant names, locations, and case facts are deliberately fictional.
"""

from decimal import Decimal
import datetime

from docx import Document
from PySide6.QtWidgets import QScrollArea
import pytest

from drafts import load_draft, save_draft, schema
from drafts.errors import DraftValidationError
from drafts.storage import load_draft_file, save_draft_file
from helpers import make_wizard, navigate_to_export, prepare_case, select_case, set_parties
from models.case_model import (
    LABOR_SERVICE_INTEREST_AGREED,
    LABOR_SERVICE_INTEREST_LPR,
    LABOR_SERVICE_INTEREST_NONE,
    LaborServiceCaseModel,
    PartyInfo,
    labor_service_payment_issue,
    summarize_labor_service_payments,
)
from models.court_fee import build_court_fee_hint
from presenters.model_builder import build_case_model
from utils.doc_generator import DocumentGenerator
from utils.labor_service_security import evaluate_labor_service_eligibility
from utils.security_check import SecurityGuard
from views.draft_io import apply_draft, capture_draft, has_meaningful_session


def _valid_eval_kwargs(**overrides):
    data = dict(
        plaintiff_is_company=False,
        is_not_labor_relation=True,
        no_personal_injury=True,
        no_construction_project=True,
        has_settlement_doc=True,
        has_partial_payment=False,
        ls_interest_mode=LABOR_SERVICE_INTEREST_NONE,
        work_content="木工清工",
        work_period="2025年3月1日至2025年4月30日",
        pay_standard="每日350元",
        agreed_total="10500",
        unpaid_amount="10500",
        payment_records=[],
        interest_start_date="",
        interest_rate="",
        court_name="北京市朝阳区人民法院",
        require_required_fields=True,
        require_court=True,
    )
    data.update(overrides)
    return data


def test_labor_service_gates_ls0_through_ls6():
    assert evaluate_labor_service_eligibility(**_valid_eval_kwargs()).eligible is True

    # LS0: company plaintiff blocked
    res_ls0 = evaluate_labor_service_eligibility(**_valid_eval_kwargs(plaintiff_is_company=True))
    assert not res_ls0.eligible and "自然人" in res_ls0.reason

    # LS1: unconfirmed or confirmed standard labor relationship blocked with arbitration guidance
    assert not evaluate_labor_service_eligibility(**_valid_eval_kwargs(is_not_labor_relation=None)).eligible
    res_ls1 = evaluate_labor_service_eligibility(**_valid_eval_kwargs(is_not_labor_relation=False))
    assert not res_ls1.eligible and "劳动报酬/工资追索" in res_ls1.reason

    # LS2: personal injury excluded
    assert not evaluate_labor_service_eligibility(**_valid_eval_kwargs(no_personal_injury=None)).eligible
    res_ls2 = evaluate_labor_service_eligibility(**_valid_eval_kwargs(no_personal_injury=False))
    assert not res_ls2.eligible and "人身损害" in res_ls2.reason

    # LS3: construction project cost excluded
    assert not evaluate_labor_service_eligibility(**_valid_eval_kwargs(no_construction_project=None)).eligible
    res_ls3 = evaluate_labor_service_eligibility(**_valid_eval_kwargs(no_construction_project=False))
    assert not res_ls3.eligible and "建设工程" in res_ls3.reason

    # LS4: mandatory fields & positive unpaid_amount
    assert not evaluate_labor_service_eligibility(**_valid_eval_kwargs(work_content="")).eligible
    assert not evaluate_labor_service_eligibility(**_valid_eval_kwargs(work_period="")).eligible
    assert not evaluate_labor_service_eligibility(**_valid_eval_kwargs(pay_standard="")).eligible
    assert not evaluate_labor_service_eligibility(**_valid_eval_kwargs(unpaid_amount="0")).eligible
    assert not evaluate_labor_service_eligibility(**_valid_eval_kwargs(court_name="")).eligible

    # LS5: settlement & partial payment validation
    assert not evaluate_labor_service_eligibility(**_valid_eval_kwargs(has_settlement_doc=None)).eligible
    assert not evaluate_labor_service_eligibility(**_valid_eval_kwargs(has_partial_payment=None)).eligible
    assert not evaluate_labor_service_eligibility(**_valid_eval_kwargs(has_partial_payment=True, payment_records=[])).eligible

    # Partial payment mismatch produces non-blocking warning and never overwrites user balance
    res_warn = evaluate_labor_service_eligibility(
        **_valid_eval_kwargs(
            has_partial_payment=True,
            agreed_total="10500",
            unpaid_amount="8000",
            payment_records=[{"date": "2025-04-15", "amount": "2000", "method": "微信", "note": ""}],
        )
    )
    assert res_warn.eligible is True
    assert res_warn.warnings and "不自动改写" in res_warn.warnings[0]

    # LS6: interest modes
    assert evaluate_labor_service_eligibility(
        **_valid_eval_kwargs(ls_interest_mode=LABOR_SERVICE_INTEREST_LPR)
    ).eligible is True
    assert not evaluate_labor_service_eligibility(
        **_valid_eval_kwargs(ls_interest_mode="invalid_mode")
    ).eligible
    assert not evaluate_labor_service_eligibility(
        **_valid_eval_kwargs(ls_interest_mode=LABOR_SERVICE_INTEREST_AGREED, interest_start_date="", interest_rate="4.5")
    ).eligible
    assert not evaluate_labor_service_eligibility(
        **_valid_eval_kwargs(ls_interest_mode=LABOR_SERVICE_INTEREST_AGREED, interest_start_date="2025-05-01", interest_rate="")
    ).eligible
    assert evaluate_labor_service_eligibility(
        **_valid_eval_kwargs(ls_interest_mode=LABOR_SERVICE_INTEREST_AGREED, interest_start_date="2025-05-01", interest_rate="4.5")
    ).eligible is True


def test_labor_service_payment_ledger_and_model_rendering_and_wipe():
    today = datetime.date(2025, 6, 1)
    assert "缺少付款日期" in summarize_labor_service_payments([{"date": "", "amount": "500"}], today=today)[2]
    assert "日期不能晚于今天" in summarize_labor_service_payments([{"date": "2025-07-01", "amount": "500"}], today=today)[2]
    assert "有效数字" in summarize_labor_service_payments([{"date": "2025-05-01", "amount": "bad"}], today=today)[2]
    assert "不能大于" in labor_service_payment_issue(
        True,
        payment_records=[{"date": "2025-05-01", "amount": "1000", "method": "微信", "note": ""}],
        unpaid_amount="9000",
        agreed_total="8000",
        today=today,
    )

    model = LaborServiceCaseModel()
    model.party_manager.add_party(0, PartyInfo(name="王测试（个人）"))
    model.party_manager.add_party(1, PartyInfo(name="赵测试（雇主）"))
    model.work_content = "室内粉刷清工"
    model.work_location = "示例路8号"
    model.work_period = "2025年2月至2025年3月"
    model.pay_standard = "每日300元"
    model.agreed_total = "9000"
    model.unpaid_amount = "6000"
    model.has_settlement_doc = False
    model.has_partial_payment = True
    model.payment_records = [{"date": "2025-03-10", "amount": "3000", "method": "银行转账", "note": "首付款"}]
    model.ls_interest_mode = LABOR_SERVICE_INTEREST_LPR
    model.court_name = "示例人民法院"

    claims = model.render_claims()
    assert "6000.00 元" in claims[0]
    assert "一年期贷款市场报价利率（LPR）" in claims[1]
    assert claims[-1] == model.LITIGATION_COST_CLAIM

    facts = model.render_facts()
    assert "非用人单位劳动关系" in facts
    assert "双方虽未另行出具书面欠条" in facts
    assert "2025-03-10 支付 3000 元（银行转账）[首付款]" in facts
    assert "已付明细合计 3000.00 元" in facts

    fee_hint = build_court_fee_hint(model)
    assert fee_hint.mode == "property_progressive"
    assert fee_hint.base_amount == Decimal("6000")
    assert fee_hint.ordinary_fee == Decimal("50.00")
    assert any("逾期付款利息" in note for note in fee_hint.excluded_notes)

    SecurityGuard.wipe_memory(model)
    assert model.work_content == "X" * len("室内粉刷清工")
    assert model.payment_records == []


def test_v17_migration_to_v18_and_labor_service_draft_roundtrip(qapp, tmp_path):
    # Migrate v17 loan payload cleanly to v18
    v17_payload = {
        "schema_version": 17,
        "case_type": "loan",
        "fields": {spec.key: "" for spec in schema.TEXT_FIELDS["loan"]},
        "parties": {"plaintiffs": [], "defendants": [], "third_parties": []},
        "factual_flags": {name: None for name in schema.FLAG_FIELDS["loan"]},
        "evidence": {"state": "NOT_INITIALIZED", "rows": []},
        "repayments": [],
        "loan_disbursements": [],
        "loan_guarantors": [],
        "rental_obligations": [],
        "statutory_representatives": [],
        "support_payments": [],
        "resume_page": "welcome",
        "agent": None,
    }
    migrated = schema.validate_document(v17_payload)
    assert migrated.schema_version == schema.SCHEMA_VERSION
    assert migrated.labor_service_payments == ()

    # Unknown future version rejected
    future_payload = dict(migrated.to_payload(), schema_version=schema.SCHEMA_VERSION + 1)
    with pytest.raises(DraftValidationError):
        schema.validate_document(future_payload)

    # Full UI capture -> DPAPI encrypted save -> load -> apply_draft roundtrip
    wizard, _ = make_wizard()
    assert has_meaningful_session(wizard) is False
    prepare_case(wizard, "labor_service")
    p = wizard.labor_service_claim_page
    p.partial_yes.setChecked(True)
    p.add_payment_row("2025-04-10", "2500", "微信", "预支工钱")
    p.unpaid_amount.setText("8000")
    idx = p.ls_interest_mode_combo.findData(LABOR_SERVICE_INTEREST_AGREED)
    p.ls_interest_mode_combo.setCurrentIndex(idx)
    p.interest_start_date.setText("2025-05-05")
    p.interest_rate.setText("4.2")
    navigate_to_export(wizard)

    draft_path = tmp_path / "labor_service_v18.cfdraft"
    doc = schema.validate_document(capture_draft(wizard, "export"))
    assert doc.schema_version == schema.SCHEMA_VERSION
    assert len(doc.labor_service_payments) == 1
    save_draft(str(draft_path), doc)

    loaded = load_draft(str(draft_path))
    assert loaded == doc

    restored_wizard, _ = make_wizard()
    restored_wizard.restart()
    result = apply_draft(restored_wizard, loaded)
    assert result.resume_page == "export"
    rp = restored_wizard.labor_service_claim_page
    assert rp.get_is_not_labor_relation() is True
    assert rp.get_no_personal_injury() is True
    assert rp.get_no_construction_project() is True
    assert rp.get_has_partial_payment() is True
    assert rp.get_payment_rows() == [
        {"date": "2025-04-10", "amount": "2500", "method": "微信", "note": "预支工钱"}
    ]
    assert rp.get_ls_interest_mode() == LABOR_SERVICE_INTEREST_AGREED
    assert rp.interest_start_date.text() == "2025-05-05"


def test_labor_service_presenter_gate_docx_and_minimum_width_layout(qapp, tmp_path, monkeypatch, dialog_recorder):
    # Blocked when plaintiff is a company
    bad_wizard, bad_presenter = make_wizard()
    prepare_case(bad_wizard, "labor_service")
    bad_wizard.party_page.plaintiff_widgets[0]["is_company"].setChecked(True)
    assert bad_presenter.attempt_finish() == bad_presenter.FINISH_VALIDATION_FAILED
    assert any(entry["kind"] == "warning" and "自然人" in entry["args"][2] for entry in dialog_recorder)

    # Full valid wizard export produces 3 DOCX drafts cleanly
    wizard, presenter = make_wizard()
    wizard.resize(wizard.minimumSize())
    wizard.show()
    wizard.next()
    qapp.processEvents()
    for area in wizard.case_selection_page.findChildren(QScrollArea):
        assert area.horizontalScrollBar().maximum() == 0

    prepare_case(wizard, "labor_service")
    wizard.setCurrentId(wizard.PAGE_LABOR_SERVICE_CLAIM)
    qapp.processEvents()
    for area in wizard.labor_service_claim_page.findChildren(QScrollArea):
        assert area.horizontalScrollBar().maximum() == 0

    out_dir = tmp_path / "export_out"
    out_dir.mkdir()
    wizard.export_page.output_dir = str(out_dir)
    monkeypatch.setattr("views.dialogs.warning", lambda *args, **kwargs: None)
    assert presenter.attempt_finish() == presenter.FINISH_SUCCESS

    docx_files = sorted(out_dir.rglob("*.docx"))
    assert len(docx_files) == 3
    complaint_path = next(p for p in docx_files if p.name.endswith("_民事起诉状.docx"))
    doc_text = "\n".join(par.text for par in Document(str(complaint_path)).paragraphs)
    assert "个人提供劳务者" in doc_text
    assert "室内木工清工" in doc_text
    assert "10500.00" in doc_text

    # Trailing Chinese punctuation on user fields must not double up
    punct_model = LaborServiceCaseModel()
    punct_model.work_content = "室内木工清工"
    punct_model.work_period = "2025年3月至4月"
    punct_model.pay_standard = "每日350元。"
    punct_model.unpaid_amount = "10500"
    punct_model.has_settlement_doc = True
    punct_model.has_partial_payment = False
    punct_model.demand_record = "2025年5月多次微信催要未果。"
    facts = punct_model.render_facts()
    assert "。。" not in facts
    assert "每日350元。" in facts
    assert "2025年5月多次微信催要未果。" in facts
