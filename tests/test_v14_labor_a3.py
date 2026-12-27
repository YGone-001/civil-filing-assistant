# File: tests/test_v14_labor_a3.py
# Purpose: End-to-end tests for A3 labor extensions (double wages, N/2N, annual leave)
#          and draft schema v14 migration/roundtrip.
# Encoding: UTF-8
"""Comprehensive tests for A3 employee-side labor extensions & draft v14."""

import datetime

import pytest

from drafts import SCHEMA_VERSION, load_draft, save_draft, schema
from drafts.errors import DraftValidationError
from helpers import (
    docx_all_text,
    make_wizard,
    prepare_case,
    select_case,
    set_parties,
)
from models.document_ir import build_arbitration_document, build_complaint_document
from models.labor import LaborCaseModel
from presenters.model_builder import build_case_model
from utils.doc_generator import DocumentGenerator
from utils.document_preview import build_arbitration_text, build_complaint_text
from utils.evidence_library import EvidenceLibrary
from utils.labor_security import (
    LABOR_TERM_ILLEGAL_2N,
    LABOR_TERM_NONE,
    LABOR_TERM_SEVERANCE_N,
    PROCEDURE_NON_FINAL_AWARD,
    PROCEDURE_NOT_APPLIED,
    ROLE_EMPLOYEE,
    ROLE_EMPLOYER,
    SEVERANCE_BASIS_FORCED_RESIGN,
    build_annual_leave_formula_hint,
    build_termination_formula_hint,
    evaluate_labor_eligibility,
)
from utils.security_check import SecurityGuard
from views.draft_io import apply_draft, capture_draft

TODAY = datetime.date(2026, 12, 5)


def _base_a3_kwargs(**overrides):
    data = {
        "role": ROLE_EMPLOYEE,
        "commission": "示例劳动人事争议仲裁委员会",
        "receipt_date": "2026-12-01",
        "today": TODAY,
        "emp_join_date": "2022-03-01",
        "job_title": "示例岗位",
        "monthly_salary": "8000",
        "emp_term_date": "2026-11-15",
        "unpaid_months": "",
        "overtime_pay": "",
        "is_no_contract": None,
        "termination_claim": LABOR_TERM_NONE,
        "has_unpaid_annual_leave": None,
        "require_substantive_claim": True,
    }
    data.update(overrides)
    return data


# --------------------------------------------------------------------------- #
# Pure evaluator & read-only formula hints
# --------------------------------------------------------------------------- #


def test_a3_requires_at_least_one_substantive_claim_when_flag_set():
    blocked = evaluate_labor_eligibility(PROCEDURE_NON_FINAL_AWARD, **_base_a3_kwargs())
    assert not blocked.eligible
    assert "至少填写或勾选一项实质劳动争议请求" in blocked.reason


def test_wage_period_guidance_and_finish_use_same_claim_state(qapp, tmp_path):
    wizard, presenter = make_wizard()
    try:
        prepare_case(wizard, "labor")
        wizard.export_page.output_dir = str(tmp_path)
        page = wizard.labor_claim_page
        page.overtime_pay.clear()
        page.unpaid_months.clear()
        assert not page.isComplete()
        assert presenter.attempt_finish() == presenter.FINISH_VALIDATION_FAILED
        assert not list(tmp_path.rglob("*.docx"))
        page.unpaid_months.setText("12月至2月")
        assert "人工核对" in page.unpaid_period_hint.text()
        assert "人工确认" in build_complaint_text(build_case_model(wizard))
        page.unpaid_months.setText("2023年12月至2月")
        assert "推断" in page.unpaid_period_hint.text()
        page.unpaid_months.setText("2023年12月至2024年2月")
        assert "3个月" in page.unpaid_period_hint.text()
        assert page.isComplete()
    finally:
        wizard.deleteLater()


@pytest.mark.parametrize("procedure", [PROCEDURE_NON_FINAL_AWARD, PROCEDURE_NOT_APPLIED])
@pytest.mark.parametrize("field, value, expected", [
    ("emp_join_date", "2024-02-31", "入职日期"),
    ("emp_term_date", "2021-12-30", "早于入职日期"),
    ("job_title", "　 ", "岗位"),
    ("monthly_salary", "0", "月工资标准"),
    ("monthly_salary", "1e6", "月工资标准"),
    ("overtime_pay", "0.00", "加班费"),
])
def test_invalid_employment_data_blocks_page_and_finish(
    qapp, tmp_path, dialog_recorder, procedure, field, value, expected,
):
    wizard, presenter = make_wizard()
    prepare_case(wizard, "labor")
    wizard.export_page.output_dir = str(tmp_path)
    page = wizard.labor_claim_page
    page.procedure_combo.setCurrentIndex(page.procedure_combo.findData(procedure))
    if field == "overtime_pay":
        page.unpaid_months.clear()
    entry = getattr(page, field)
    original = entry.text()
    entry.setText(value)
    assert not page.isComplete()
    assert expected in page.employment_hint.text()
    assert presenter.attempt_finish() == presenter.FINISH_VALIDATION_FAILED
    assert page.employment_hint.text() in dialog_recorder[-1]["args"][2]
    assert not list(tmp_path.rglob("*.docx"))
    entry.setText(original)
    assert page.isComplete()
    assert not page.employment_hint.text()


def test_a3_allows_n_only_without_unpaid_months_and_validates_all_gates():
    res = evaluate_labor_eligibility(
        PROCEDURE_NON_FINAL_AWARD,
        **_base_a3_kwargs(
            termination_claim=LABOR_TERM_SEVERANCE_N,
            termination_basis=SEVERANCE_BASIS_FORCED_RESIGN,
            termination_reason="单位连续三个月拖欠工资，劳动者书面通知被迫解除劳动合同。",
            avg_monthly_salary="8500",
            service_years="5",
            severance_amount="42500",
        ),
    )
    assert res.eligible, res.reason
    assert "三倍封顶" in res.warning

    # Missing termination date
    bad_date = evaluate_labor_eligibility(
        PROCEDURE_NON_FINAL_AWARD,
        **_base_a3_kwargs(
            emp_term_date="",
            termination_claim=LABOR_TERM_SEVERANCE_N,
            termination_basis=SEVERANCE_BASIS_FORCED_RESIGN,
            termination_reason="单位拖欠工资被迫解除。",
            avg_monthly_salary="8500",
            service_years="5",
            severance_amount="42500",
        ),
    )
    assert not bad_date.eligible
    assert "离职/截止日期" in bad_date.reason

    # Termination earlier than join date
    bad_order = evaluate_labor_eligibility(
        PROCEDURE_NON_FINAL_AWARD,
        **_base_a3_kwargs(
            emp_join_date="2025-05-01",
            emp_term_date="2024-01-01",
            termination_claim=LABOR_TERM_SEVERANCE_N,
            termination_basis=SEVERANCE_BASIS_FORCED_RESIGN,
            termination_reason="被迫解除。",
            avg_monthly_salary="8500",
            service_years="1",
            severance_amount="8500",
        ),
    )
    assert not bad_order.eligible
    assert "早于入职日期" in bad_order.reason

    # Missing Article 46 basis
    no_basis = evaluate_labor_eligibility(
        PROCEDURE_NON_FINAL_AWARD,
        **_base_a3_kwargs(
            termination_claim=LABOR_TERM_SEVERANCE_N,
            termination_basis=None,
            termination_reason="被迫解除。",
            avg_monthly_salary="8500",
            service_years="5",
            severance_amount="42500",
        ),
    )
    assert not no_basis.eligible
    assert "第四十六条" in no_basis.reason


def test_a3_illegal_2n_blocks_employer_and_validates_manual_total():
    ok = evaluate_labor_eligibility(
        PROCEDURE_NOT_APPLIED,
        **_base_a3_kwargs(
            termination_claim=LABOR_TERM_ILLEGAL_2N,
            termination_reason="用人单位无合法理由单方出具解除通知。",
            avg_monthly_salary="9000",
            service_years="4.5",
            severance_amount="81000",
        ),
    )
    assert ok.eligible, ok.reason
    assert "三倍封顶" in ok.warning

    employer = evaluate_labor_eligibility(
        PROCEDURE_NOT_APPLIED,
        **_base_a3_kwargs(
            role=ROLE_EMPLOYER,
            termination_claim=LABOR_TERM_ILLEGAL_2N,
            termination_reason="单方解除。",
            avg_monthly_salary="9000",
            service_years="4",
            severance_amount="72000",
        ),
    )
    assert not employer.eligible
    assert "用人单位" in employer.reason

    zero_amt = evaluate_labor_eligibility(
        PROCEDURE_NOT_APPLIED,
        **_base_a3_kwargs(
            termination_claim=LABOR_TERM_ILLEGAL_2N,
            termination_reason="单方解除。",
            avg_monthly_salary="9000",
            service_years="4",
            severance_amount="0",
        ),
    )
    assert not zero_amt.eligible
    assert "必须大于 0" in zero_amt.reason


def test_a3_double_wage_and_annual_leave_validation_and_hints():
    # Legacy blank double-wage amount allowed when is_no_contract=True
    legacy_ok = evaluate_labor_eligibility(
        PROCEDURE_NOT_APPLIED,
        **_base_a3_kwargs(is_no_contract=True, double_wage_amount=""),
    )
    assert legacy_ok.eligible, legacy_ok.reason

    bad_dw = evaluate_labor_eligibility(
        PROCEDURE_NOT_APPLIED,
        **_base_a3_kwargs(is_no_contract=True, double_wage_amount="-100"),
    )
    assert not bad_dw.eligible

    bad_days = evaluate_labor_eligibility(
        PROCEDURE_NOT_APPLIED,
        **_base_a3_kwargs(
            has_unpaid_annual_leave=True,
            annual_leave_days="400",
            annual_leave_amount="5000",
        ),
    )
    assert not bad_days.eligible
    assert "365" in bad_days.reason

    ok_leave = evaluate_labor_eligibility(
        PROCEDURE_NOT_APPLIED,
        **_base_a3_kwargs(
            has_unpaid_annual_leave=True,
            annual_leave_days="5",
            annual_leave_amount="3678.16",
        ),
    )
    assert ok_leave.eligible

    hint_2n = build_termination_formula_hint(LABOR_TERM_ILLEGAL_2N, "9000", "3.5")
    assert "2N+1" in hint_2n
    assert "三倍封顶" in hint_2n
    assert "63000.00" in hint_2n

    hint_leave = build_annual_leave_formula_hint("8700", "5")
    assert "21.75" in hint_leave
    assert "4000.00" in hint_leave


# --------------------------------------------------------------------------- #
# Model rendering, IR, preview, and DOCX parity (arbitration + complaint)
# --------------------------------------------------------------------------- #


def _populate_a3_wizard(wizard, *, procedure=PROCEDURE_NON_FINAL_AWARD, term_claim=LABOR_TERM_SEVERANCE_N):
    select_case(wizard, "labor")
    prepare_case(wizard, "labor")
    p = wizard.labor_claim_page
    idx = p.procedure_combo.findData(procedure)
    p.procedure_combo.setCurrentIndex(idx)
    p._role_buttons[ROLE_EMPLOYEE].setChecked(True)
    p.arb_commission.setText("北京市朝阳区劳动人事争议仲裁委员会")
    if procedure == PROCEDURE_NON_FINAL_AWARD:
        p.arb_receipt_date.setText("2026-12-01")
        p.court_name.setText("北京市朝阳区人民法院")
    p.emp_join_date.setText("2022-03-01")
    p.emp_term_date.setText("2026-11-15")
    p.job_title.setText("测试工程师")
    p.monthly_salary.setText("8700")
    p.unpaid_months.setText("")  # Deliberately omit unpaid wages (N/2N-only path)
    p.no_contract_yes.setChecked(True)
    p.double_wage_period.setText("2022年4月1日至2023年2月28日")
    p.double_wage_amount.setText("95700")
    tc_idx = p.termination_claim_combo.findData(term_claim)
    p.termination_claim_combo.setCurrentIndex(tc_idx)
    if term_claim == LABOR_TERM_SEVERANCE_N:
        tb_idx = p.termination_basis_combo.findData(SEVERANCE_BASIS_FORCED_RESIGN)
        p.termination_basis_combo.setCurrentIndex(tb_idx)
    p.termination_reason.setPlainText("单位长期拖欠报酬且未缴社保。")
    p.avg_monthly_salary.setText("9000")
    p.service_years.setText("5")
    p.severance_amount.setText("45000" if term_claim == LABOR_TERM_SEVERANCE_N else "90000")
    p.annual_leave_yes.setChecked(True)
    p.annual_leave_days.setText("5")
    p.annual_leave_amount.setText("4000")
    return p


def test_a3_complaint_and_arbitration_parity_and_no_auto_override(qapp, tmp_path):
    # 1) Complaint path (N-only without unpaid wages + double wage + annual leave)
    wizard, _ = make_wizard()
    page = _populate_a3_wizard(
        wizard, procedure=PROCEDURE_NON_FINAL_AWARD, term_claim=LABOR_TERM_SEVERANCE_N
    )
    assert page.isComplete()
    assert page.severance_amount.text() == "45000"  # Never auto-overwritten by hint

    model = build_case_model(wizard)
    assert isinstance(model, LaborCaseModel)
    claims_text = "\n".join(model.all_claims())
    facts_text = model.all_facts()

    assert "欠付工资" not in claims_text
    assert "二倍工资差额人民币 95700.00 元（对应期间：2022年4月1日至2023年2月28日）" in claims_text
    assert "解除（终止）劳动合同经济补偿金人民币 45000.00 元" in claims_text
    assert "违法解除" not in claims_text
    assert "未休带薪年休假工资报酬人民币 4000.00 元（主张未休 5 天）" in claims_text
    assert "本案诉讼费由被告承担" in claims_text
    assert "第三十八条、第四十六条第一项" in facts_text
    assert "当地社平工资封顶及适用金额以仲裁机构或人民法院核定为准" in facts_text

    ir = build_complaint_document(model)
    docx_path = tmp_path / "labor_a3_complaint.docx"
    DocumentGenerator().export_complaint(model, str(docx_path))
    doc_text = docx_all_text(str(docx_path))
    preview_text = build_complaint_text(model)
    for phrase in ir.claims:
        assert phrase in doc_text
        assert phrase in preview_text

    # 2) Arbitration application path (2N without N, without litigation costs)
    wizard_arb, _ = make_wizard()
    page_arb = _populate_a3_wizard(
        wizard_arb, procedure=PROCEDURE_NOT_APPLIED, term_claim=LABOR_TERM_ILLEGAL_2N
    )
    assert page_arb.isComplete()
    assert not page_arb.termination_basis_combo.isVisible()

    model_arb = build_case_model(wizard_arb)
    assert model_arb.is_arbitration_application()
    arb_claims = "\n".join(model_arb.all_arbitration_claims())
    arb_facts = model_arb.all_arbitration_facts()

    assert "裁决被申请人向申请人支付违法解除（终止）劳动合同赔偿金人民币 90000.00 元" in arb_claims
    assert "经济补偿金" not in arb_claims
    assert "诉讼费" not in arb_claims
    assert "已构成违法解除" not in arb_facts
    assert "是否构成违法解除及具体赔付基数、封顶标准以仲裁机构或人民法院核定为准" in arb_facts

    arb_ir = build_arbitration_document(model_arb)
    arb_docx = tmp_path / "labor_a3_arb.docx"
    DocumentGenerator().export_arbitration_application(model_arb, str(arb_docx))
    arb_doc_text = docx_all_text(str(arb_docx))
    arb_preview_text = build_arbitration_text(model_arb)
    for phrase in arb_ir.claims:
        assert phrase in arb_doc_text
        assert phrase in arb_preview_text

    for w in (wizard, wizard_arb):
        w.hide()
        w.deleteLater()


def test_a3_evidence_library_and_export_gate_blocks_incomplete_2n(qapp, tmp_path):
    items = EvidenceLibrary.get_default_evidence(
        "labor",
        labor_termination_claim=LABOR_TERM_ILLEGAL_2N,
        labor_no_contract=True,
        labor_annual_leave=True,
    )
    names = [name for name, _ in items]
    assert any("未签订书面劳动合同" in n for n in names)
    assert any("辞退通知" in n for n in names)
    assert any("年休假" in n for n in names)

    wizard, presenter = make_wizard()
    try:
        page = _populate_a3_wizard(
            wizard, procedure=PROCEDURE_NON_FINAL_AWARD, term_claim=LABOR_TERM_ILLEGAL_2N
        )
        page.severance_amount.setText("")  # Missing mandatory manual 2N total
        assert not page.isComplete()

        out_dir = tmp_path / "out"
        out_dir.mkdir()
        wizard.export_page.output_dir = str(out_dir)
        assert presenter.attempt_finish() == presenter.FINISH_VALIDATION_FAILED
        assert list(out_dir.glob("*.docx")) == []
    finally:
        wizard.hide()
        wizard.deleteLater()


# --------------------------------------------------------------------------- #
# Draft v14 roundtrip, v13 migration, unknown v15 rejection & memory cleanup
# --------------------------------------------------------------------------- #


def test_v14_dpapi_roundtrip_and_v13_migration_and_wipe(qapp, tmp_path):
    assert SCHEMA_VERSION >= 14

    wizard, _ = make_wizard()
    try:
        _populate_a3_wizard(
            wizard, procedure=PROCEDURE_NON_FINAL_AWARD, term_claim=LABOR_TERM_SEVERANCE_N
        )
        payload = capture_draft(wizard, "evidence")
        document = schema.validate_document(payload)
        assert document.schema_version == SCHEMA_VERSION
        assert document.fields["l_double_wage_amount"] == "95700"
        assert document.fields["l_severance_amount"] == "45000"
        assert document.fields["l_annual_leave_days"] == "5"
        assert document.factual_flags["labor_termination_claim"] == LABOR_TERM_SEVERANCE_N
        assert document.factual_flags["labor_termination_basis"] == SEVERANCE_BASIS_FORCED_RESIGN
        assert document.factual_flags["has_unpaid_annual_leave"] is True

        draft_path = tmp_path / "labor_a3_v14.cfdraft"
        save_draft(str(draft_path), document)
        loaded = load_draft(str(draft_path))
        assert loaded == document

        restored, _ = make_wizard()
        restored.restart()
        result = apply_draft(restored, loaded)
        assert result.resume_page == "evidence"
        rp = restored.labor_claim_page
        assert rp.get_termination_claim() == LABOR_TERM_SEVERANCE_N
        assert rp.get_termination_basis() == SEVERANCE_BASIS_FORCED_RESIGN
        assert rp.get_has_unpaid_annual_leave() is True
        assert rp.severance_amount.text() == "45000"
        assert rp.double_wage_period.text() == "2022年4月1日至2023年2月28日"

        model = build_case_model(restored)
        SecurityGuard.wipe_memory(model)
        assert model.severance_amount in ("", "0") or set(model.severance_amount) == {"X"}
        assert model.termination_reason in ("", "0") or set(model.termination_reason) == {"X"}
        assert model.annual_leave_amount in ("", "0") or set(model.annual_leave_amount) == {"X"}
    finally:
        wizard.hide()
        wizard.deleteLater()
        restored.hide()
        restored.deleteLater()

    # v13 -> v14 explicit migration leaves new A3 fields blank and flags None
    v13_payload = {
        "schema_version": 13,
        "case_type": "labor",
        "fields": {
            spec.key: ""
            for spec in schema.TEXT_FIELDS["labor"]
            if spec.key not in schema._LABOR_FIELDS_ADDED_IN_V14
        },
        "parties": {"plaintiffs": [], "defendants": [], "third_parties": []},
        "rental_obligations": [],
        "statutory_representatives": [],
        "support_payments": [],
        "repayments": [],
        "factual_flags": {
            "labor_procedure": PROCEDURE_NOT_APPLIED,
            "labor_refusal_ground": None,
            "labor_role": ROLE_EMPLOYEE,
            "labor_delay_exception": None,
            "is_no_contract": True,
        },
        "evidence": {"state": "NOT_INITIALIZED", "rows": []},
        "resume_page": "labor_claim",
        "agent": None,
    }
    upgraded = schema.validate_document(v13_payload)
    assert upgraded.schema_version == SCHEMA_VERSION
    for key in schema._LABOR_FIELDS_ADDED_IN_V14:
        assert upgraded.fields[key] == ""
    for flag in schema._LABOR_FLAGS_ADDED_IN_V14:
        assert upgraded.factual_flags[flag] is None

    # Unknown future version must fail closed
    bad_future = {
        **schema.validate_document(v13_payload).to_payload(),
        "schema_version": SCHEMA_VERSION + 1,
    }
    with pytest.raises(DraftValidationError):
        schema.validate_document(bad_future)
