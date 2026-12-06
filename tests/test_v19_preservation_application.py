# File: tests/test_v19_preservation_application.py
# Purpose: Comprehensive domain, gate, IR/DOCX, draft v19, and UI acceptance tests
#          for the optional litigation property preservation application.
# Encoding: UTF-8
"""Tests for v19 optional litigation-stage property preservation application."""

from decimal import Decimal
import os

from docx import Document
from docx.oxml.ns import qn
from PySide6.QtWidgets import QScrollArea
import pytest

from drafts import load_draft, save_draft, schema
from drafts.errors import DraftValidationError
from helpers import (
    docx_all_text,
    make_wizard,
    navigate_to_export,
    prepare_case,
    verify_docx_package,
)
from models.calculations import CalculationError, MAX_MONETARY_OPERAND
from models.court_fee import PRESERVATION_FEE_DISCLAIMER, estimate_preservation_fee
from presenters.model_builder import build_case_model
from utils.child_support_security import CLAIM_MODE_INCREASE
from utils.document_preview import build_preservation_html, build_preservation_text
from utils.labor_security import (
    PROCEDURE_NON_FINAL_AWARD,
    PROCEDURE_NOT_APPLIED,
    ROLE_EMPLOYEE,
)
from utils.loan_security import (
    GUARANTEE_PERIOD_AGREED,
    GUARANTEE_TYPE_GENERAL,
    LOAN_GUARANTOR_PRESENT,
)
from utils.preservation_security import (
    PRESERVATION_CLUES_NETWORK,
    PRESERVATION_CLUES_SPECIFIC,
    PRESERVATION_GUARANTEE_CASH,
    PRESERVATION_GUARANTEE_EXEMPTION,
    PRESERVATION_GUARANTEE_INSURANCE,
    PRESERVATION_GUARANTEE_OWN_PROPERTY,
    PRESERVATION_GUARANTEE_THIRD_PARTY,
    PreservationApplication,
    default_preservation_dict,
    evaluate_preservation_eligibility,
)
from utils.rental_security import LESSEE_CLAIM_DELIVERY, RENTAL_ROLE_LESSEE
from utils.security_check import SecurityGuard
from views.draft_io import apply_draft, capture_draft, has_meaningful_session
from views.preservation_dialog import PreservationConfigDialog


def _valid_loan_preservation(**overrides) -> dict:
    data = default_preservation_dict()
    data.update({
        "enabled": True,
        "amount": "50000",
        "guarantee_mode": PRESERVATION_GUARANTEE_INSURANCE,
        "guarantee_provider": "示例财产保险有限公司",
        "guarantee_detail": "提交诉讼财产保全责任保险保单保函",
        "clues_mode": PRESERVATION_CLUES_SPECIFIC,
        "clues": [
            {
                "clue_type": "bank_account",
                "identifier": "示例银行账号尾号6618",
                "detail": "常用收款账户",
            }
        ],
        "target_defendant_indices": [0],
        "urgency_facts": "被告拒绝清偿借款且存在转移名下存款的现实风险，不保全将导致生效判决难以执行。",
        "error_liability_acknowledged": True,
    })
    data.update(overrides)
    return data


@pytest.mark.parametrize(
    "amount,expected_fee,expected_capped",
    [
        ("500", Decimal("30.00"), False),
        ("1000", Decimal("30.00"), False),
        ("10000", Decimal("120.00"), False),
        ("100000", Decimal("1020.00"), False),
        ("500000", Decimal("3020.00"), False),
        ("896000", Decimal("5000.00"), True),
        ("5000000", Decimal("5000.00"), True),
    ],
)
def test_v19_estimate_preservation_fee_brackets_and_cap(amount, expected_fee, expected_capped):
    est = estimate_preservation_fee(amount)
    assert est.fee == expected_fee
    assert est.capped is expected_capped


@pytest.mark.parametrize(
    "bad_amount",
    ["0", "-100", True, "abc", str(MAX_MONETARY_OPERAND + Decimal("1"))],
)
def test_v19_estimate_preservation_fee_rejects_invalid_inputs(bad_amount):
    with pytest.raises(CalculationError):
        estimate_preservation_fee(bad_amount)


def test_v19_preservation_pr0_through_pr5_fail_closed_and_exemption_rules(qapp):
    # PR0: pre-arbitration labor is blocked
    w_arb, _ = make_wizard()
    try:
        prepare_case(w_arb, "labor")
        lp = w_arb.labor_claim_page
        lp.procedure_combo.setCurrentIndex(lp.procedure_combo.findData(PROCEDURE_NOT_APPLIED))
        lp.arb_commission.setText("北京市朝阳区劳动人事争议仲裁委员会")
        m_arb = build_case_model(w_arb)
        res_arb = evaluate_preservation_eligibility(m_arb, _valid_loan_preservation())
        assert not res_arb.eligible
        assert "尚未申请劳动仲裁" in res_arb.reason
    finally:
        w_arb.hide()
        w_arb.deleteLater()

    # PR0: non-monetary child_support increase_standard blocked
    w_cs_inc, _ = make_wizard()
    try:
        prepare_case(w_cs_inc, "child_support")
        w_cs_inc.child_support_claim_page.set_claim_mode(CLAIM_MODE_INCREASE)
        m_cs_inc = build_case_model(w_cs_inc)
        res_inc = evaluate_preservation_eligibility(m_cs_inc, _valid_loan_preservation())
        assert not res_inc.eligible
        assert "非金钱诉求" in res_inc.reason
    finally:
        w_cs_inc.hide()
        w_cs_inc.deleteLater()

    # PR0: non-monetary lessee delivery-only blocked
    w_rent, _ = make_wizard()
    try:
        prepare_case(w_rent, "rental")
        rp = w_rent.rental_claim_page
        rp.set_rental_role(RENTAL_ROLE_LESSEE)
        rp.set_lessee_claims([LESSEE_CLAIM_DELIVERY])
        m_rent = build_case_model(w_rent)
        res_rent = evaluate_preservation_eligibility(m_rent, _valid_loan_preservation())
        assert not res_rent.eligible
        assert "非金钱诉求" in res_rent.reason
    finally:
        w_rent.hide()
        w_rent.deleteLater()

    # PR0 missing court, PR1 excess without/with explanation, PR2 modes & exemption guard,
    # PR3 clues dual path, PR5 urgency & Art. 108 ack on Loan
    w_loan, _ = make_wizard()
    try:
        prepare_case(w_loan, "loan")
        m_loan = build_case_model(w_loan)
        saved_court = m_loan.court_name
        m_loan.court_name = ""
        assert not evaluate_preservation_eligibility(m_loan, _valid_loan_preservation()).eligible
        m_loan.court_name = saved_court

        # PR1: invalid amounts & excess without explanation
        for bad_amt in ("", "0", "-50", "not_a_num"):
            assert not evaluate_preservation_eligibility(
                m_loan, _valid_loan_preservation(amount=bad_amt)
            ).eligible
        res_excess = evaluate_preservation_eligibility(
            m_loan, _valid_loan_preservation(amount="60000", exceed_explanation="")
        )
        assert not res_excess.eligible
        assert "第105条" in res_excess.reason
        res_excess_ok = evaluate_preservation_eligibility(
            m_loan,
            _valid_loan_preservation(amount="60000", exceed_explanation="包含截至起诉日暂计利息 10000 元"),
        )
        assert res_excess_ok.eligible

        # PR2: guarantee validations & loan statutory_exemption block
        assert not evaluate_preservation_eligibility(
            m_loan, _valid_loan_preservation(guarantee_mode=None)
        ).eligible
        assert not evaluate_preservation_eligibility(
            m_loan, _valid_loan_preservation(guarantee_provider="")
        ).eligible
        for mode in (
            PRESERVATION_GUARANTEE_CASH,
            PRESERVATION_GUARANTEE_OWN_PROPERTY,
            PRESERVATION_GUARANTEE_THIRD_PARTY,
        ):
            assert not evaluate_preservation_eligibility(
                m_loan,
                _valid_loan_preservation(guarantee_mode=mode, guarantee_detail=""),
            ).eligible
            assert evaluate_preservation_eligibility(
                m_loan,
                _valid_loan_preservation(guarantee_mode=mode, guarantee_detail="明确担保物说明"),
            ).eligible

        res_exempt_loan = evaluate_preservation_eligibility(
            m_loan,
            _valid_loan_preservation(guarantee_mode=PRESERVATION_GUARANTEE_EXEMPTION),
        )
        assert not res_exempt_loan.eligible
        assert "第5、9条" in res_exempt_loan.reason

        # PR3: clues dual path
        assert not evaluate_preservation_eligibility(
            m_loan, _valid_loan_preservation(clues_mode=None)
        ).eligible
        assert not evaluate_preservation_eligibility(
            m_loan, _valid_loan_preservation(clues=[])
        ).eligible
        assert not evaluate_preservation_eligibility(
            m_loan,
            _valid_loan_preservation(clues=[{"clue_type": "bank_account", "identifier": "", "detail": ""}]),
        ).eligible
        assert not evaluate_preservation_eligibility(
            m_loan,
            _valid_loan_preservation(clues_mode=PRESERVATION_CLUES_NETWORK, clues=[], network_inquiry_reason=""),
        ).eligible
        assert evaluate_preservation_eligibility(
            m_loan,
            _valid_loan_preservation(
                clues_mode=PRESERVATION_CLUES_NETWORK,
                clues=[],
                network_inquiry_reason="客观无法掌握具体银行开户行及账号",
            ),
        ).eligible

        # PR5: urgency facts & Art. 108 ack
        assert not evaluate_preservation_eligibility(
            m_loan, _valid_loan_preservation(urgency_facts="")
        ).eligible
        res_no_ack = evaluate_preservation_eligibility(
            m_loan, _valid_loan_preservation(error_liability_acknowledged=False)
        )
        assert not res_no_ack.eligible
        assert "第108条" in res_no_ack.reason
    finally:
        w_loan.hide()
        w_loan.deleteLater()

    # PR2 allowed ONLY for child_support arrears and labor court filing
    for allowed_case in ("child_support", "labor"):
        w_ok, _ = make_wizard()
        try:
            prepare_case(w_ok, allowed_case)
            if allowed_case == "labor":
                lp = w_ok.labor_claim_page
                lp.procedure_combo.setCurrentIndex(lp.procedure_combo.findData(PROCEDURE_NON_FINAL_AWARD))
                lp._role_buttons[ROLE_EMPLOYEE].setChecked(True)
                lp.arb_receipt_date.setText("2025-05-01")
            m_ok = build_case_model(w_ok)
            res = evaluate_preservation_eligibility(
                m_ok,
                _valid_loan_preservation(
                    amount="10000",
                    guarantee_mode=PRESERVATION_GUARANTEE_EXEMPTION,
                    guarantee_provider="",
                    guarantee_detail="追索生活费/工资困难",
                ),
            )
            assert res.eligible, (allowed_case, res.reason)
        finally:
            w_ok.hide()
            w_ok.deleteLater()


def test_v19_pr4_multi_defendant_selection_and_general_guarantor_warning(qapp):
    wizard, _ = make_wizard()
    try:
        prepare_case(
            wizard,
            "loan",
            defendants=[
                {"name": "债务人甲（测试）", "phone": "13800000001"},
                {"name": "一般保证人乙（测试）", "phone": "13800000002"},
            ],
        )
        lp = wizard.loan_claim_page
        lp.guarantor_mode_combo.setCurrentIndex(
            lp.guarantor_mode_combo.findData(LOAN_GUARANTOR_PRESENT)
        )
        lp.restore_guarantor_rows([
            {
                "is_guarantor": False,
                "guarantee_type": None,
                "guarantee_period_mode": None,
                "guarantee_period_text": "",
                "guarantee_date": "",
                "guarantee_scope": "",
            },
            {
                "is_guarantor": True,
                "guarantee_type": GUARANTEE_TYPE_GENERAL,
                "guarantee_period_mode": GUARANTEE_PERIOD_AGREED,
                "guarantee_period_text": "二年",
                "guarantee_date": "2024-01-01",
                "guarantee_scope": "本息",
            },
        ])
        model = build_case_model(wizard)

        # Multiple defendants with empty target_defendant_indices blocks
        res_empty = evaluate_preservation_eligibility(
            model, _valid_loan_preservation(target_defendant_indices=[])
        )
        assert not res_empty.eligible
        assert "多名被告" in res_empty.reason

        # Out-of-range index blocks
        assert not evaluate_preservation_eligibility(
            model, _valid_loan_preservation(target_defendant_indices=[3])
        ).eligible

        # Selecting the general guarantor emits warning citing Art. 687
        res_warn = evaluate_preservation_eligibility(
            model, _valid_loan_preservation(target_defendant_indices=[1])
        )
        assert res_warn.eligible
        assert res_warn.warnings
        assert "第687条" in res_warn.warnings[0]
        assert "一般保证人乙（测试）" in res_warn.warnings[0]
    finally:
        wizard.hide()
        wizard.deleteLater()


def test_v19_disabled_default_exports_three_files_without_leak(qapp, tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setattr(os.path, "expanduser", lambda *a, **k: str(home))

    wizard, presenter = make_wizard()
    try:
        prepare_case(wizard, "loan")
        navigate_to_export(wizard)
        assert not wizard.export_page.preservation_checkbox.isChecked()
        assert wizard.export_page._preservation_card.isHidden()
        assert presenter.attempt_finish() == presenter.FINISH_SUCCESS

        docs = sorted((home / "Desktop").rglob("*.docx"))
        assert len(docs) == 3, [d.name for d in docs]
        assert not any("财产保全申请书" in d.name for d in docs)
    finally:
        wizard.hide()
        wizard.deleteLater()


def test_v19_e2e_four_doc_export_fonts_defendant_filter_and_preview_parity(
    qapp, tmp_path, monkeypatch, dialog_recorder
):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setattr(os.path, "expanduser", lambda *a, **k: str(home))

    wizard, presenter = make_wizard()
    try:
        prepare_case(
            wizard,
            "loan",
            defendants=[
                {"name": "被告一（主债务人测试）", "phone": "13800000011"},
                {"name": "被告二（未保全测试）", "phone": "13800000012"},
            ],
        )
        wizard.party_page.add_party_ui(2)
        tp_card = wizard.party_page.third_party_widgets[0]
        tp_card["name"].setText("第三人丙（排除测试）")

        navigate_to_export(wizard)
        wizard.export_page.set_preservation_data(
            _valid_loan_preservation(
                amount="50000",
                clues_mode=PRESERVATION_CLUES_NETWORK,
                clues=[],
                network_inquiry_reason="申请人系自然人，无法自行查明被告银行开户信息",
                target_defendant_indices=[0],
            )
        )
        assert not wizard.export_page._preservation_card.isHidden()

        model = build_case_model(wizard)
        preview_txt = build_preservation_text(model)
        preview_html = build_preservation_html(model)

        assert presenter.attempt_finish() == presenter.FINISH_SUCCESS
        docs = sorted((home / "Desktop").rglob("*.docx"))
        assert len(docs) == 4, [d.name for d in docs]

        pres_doc_path = [d for d in docs if "财产保全申请书" in d.name][0]
        verify_docx_package(pres_doc_path)
        text = docx_all_text(pres_doc_path)

        assert "财 产 保 全 申 请 书" in text
        assert "申请人：" in text
        assert "被告一（主债务人测试）" in text
        assert "被告二（未保全测试）" not in text
        assert "第三人丙（排除测试）" not in text
        assert "网络执行查控系统" in text
        assert "第11条" in text or "第十一条" in text
        assert "第一百零八条" in text
        assert "50000.00 元" in text

        # Verify GB/T 9704 font compliance on the generated DOCX
        docx_obj = Document(str(pres_doc_path))
        fonts = {
            run._element.rPr.rFonts.get(qn("w:eastAsia"))
            for para in docx_obj.paragraphs
            for run in para.runs
            if run._element.rPr is not None and run._element.rPr.rFonts is not None
        }
        assert {"SimSun", "SimHei", "FangSong_GB2312"} <= fonts

        # Preview text and HTML stay in sync
        assert "财 产 保 全 申 请 书" in preview_txt
        assert "财 产 保 全 申 请 书" in preview_html
        assert "被告一（主债务人测试）" in preview_txt
        assert "被告二（未保全测试）" not in preview_txt
    finally:
        wizard.hide()
        wizard.deleteLater()


def test_v19_child_support_exemption_and_statutory_rep_cosign_preservation(
    qapp, tmp_path, monkeypatch, dialog_recorder
):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setattr(os.path, "expanduser", lambda *a, **k: str(home))

    wizard, presenter = make_wizard()
    try:
        prepare_case(wizard, "child_support")
        navigate_to_export(wizard)
        wizard.export_page.set_preservation_data(
            _valid_loan_preservation(
                amount="44000",
                guarantee_mode=PRESERVATION_GUARANTEE_EXEMPTION,
                guarantee_provider="",
                guarantee_detail="追索抚养费经济困难",
                target_defendant_indices=[0],
            )
        )
        assert presenter.attempt_finish() == presenter.FINISH_SUCCESS
        docs = sorted((home / "Desktop").rglob("*.docx"))
        assert len(docs) == 4
        pres_doc = [d for d in docs if "财产保全申请书" in d.name][0]
        text = docx_all_text(pres_doc)
        assert "法定代理人：" in text
        assert "法定代理人（代签）：" in text
        assert "第九条" in text
        assert "是否准予免除担保，以贵院审查裁定为准；如贵院要求补充担保，申请人将按期提供。" in text
    finally:
        wizard.hide()
        wizard.deleteLater()


def test_v19_draft_dpapi_roundtrip_dirty_tracking_strict_validation_and_wipe(qapp, tmp_path):
    assert schema.SCHEMA_VERSION == 19

    # Strict schema rejections
    wizard, _ = make_wizard()
    restored = None
    try:
        prepare_case(wizard, "loan")
        assert has_meaningful_session(wizard) is True

        # Fresh wizard with only toggled preservation counts as meaningful dirty input
        fresh, _ = make_wizard()
        try:
            assert has_meaningful_session(fresh) is False
            fresh.export_page.preservation_checkbox.setChecked(True)
            assert has_meaningful_session(fresh) is True
        finally:
            fresh.hide()
            fresh.deleteLater()

        navigate_to_export(wizard)
        wizard.export_page.set_preservation_data(_valid_loan_preservation())
        payload = capture_draft(wizard, "export")
        document = schema.validate_document(payload)
        assert document.schema_version == 19
        assert document.preservation["enabled"] is True
        assert len(document.preservation["clues"]) == 1

        # Negative strict schema cases
        bad_unknown_key = document.to_payload()
        bad_unknown_key["preservation"]["extra"] = 1
        with pytest.raises(DraftValidationError):
            schema.validate_document(bad_unknown_key)

        bad_guarantee = document.to_payload()
        bad_guarantee["preservation"]["guarantee_mode"] = "magic"
        with pytest.raises(DraftValidationError):
            schema.validate_document(bad_guarantee)

        bad_clue = document.to_payload()
        bad_clue["preservation"]["clues"][0]["clue_type"] = "crypto_wallet"
        with pytest.raises(DraftValidationError):
            schema.validate_document(bad_clue)

        bad_dup_idx = document.to_payload()
        bad_dup_idx["preservation"]["target_defendant_indices"] = [0, 0]
        with pytest.raises(DraftValidationError):
            schema.validate_document(bad_dup_idx)

        bad_oob_idx = document.to_payload()
        bad_oob_idx["preservation"]["target_defendant_indices"] = [99]
        with pytest.raises(DraftValidationError):
            schema.validate_document(bad_oob_idx)

        bad_bool_amt = document.to_payload()
        bad_bool_amt["preservation"]["amount"] = True
        with pytest.raises(DraftValidationError):
            schema.validate_document(bad_bool_amt)

        bad_v20 = {**document.to_payload(), "schema_version": 20}
        with pytest.raises(DraftValidationError):
            schema.validate_document(bad_v20)

        # DPAPI encrypted save -> load -> apply_draft
        draft_path = tmp_path / "preservation_v19.cfdraft"
        save_draft(str(draft_path), document)
        loaded = load_draft(str(draft_path))
        assert loaded == document

        restored, _ = make_wizard()
        restored.restart()
        result = apply_draft(restored, loaded)
        assert result.resume_page == "export"
        assert restored.export_page.preservation_checkbox.isChecked()
        restored_data = restored.export_page.get_preservation_data()
        assert restored_data["amount"] == "50000"
        assert restored_data["guarantee_mode"] == PRESERVATION_GUARANTEE_INSURANCE
        assert restored_data["clues"][0]["identifier"] == "示例银行账号尾号6618"

        # Wipe memory masks all preservation fields cleanly
        model = build_case_model(restored)
        SecurityGuard.wipe_memory(model)
        assert model.preservation.enabled is False
        assert model.preservation.clues == []
        assert model.preservation.target_defendant_indices == []
        assert model.preservation.guarantee_mode is None
        assert set(model.preservation.amount) == {"X"}
        assert set(model.preservation.urgency_facts) == {"X"}
    finally:
        wizard.hide()
        wizard.deleteLater()
        if restored is not None:
            restored.hide()
            restored.deleteLater()


def test_v19_export_page_and_preservation_dialog_responsive_layout(qapp):
    wizard, _ = make_wizard()
    try:
        wizard.resize(wizard.minimumSize())
        wizard.show()
        prepare_case(wizard, "loan")
        navigate_to_export(wizard)
        wizard.export_page.set_preservation_data(_valid_loan_preservation())
        qapp.processEvents()
        for area in wizard.export_page.findChildren(QScrollArea):
            assert area.horizontalScrollBar().maximum() == 0

        dialog = PreservationConfigDialog(wizard, wizard.export_page.get_preservation_data(), wizard.export_page)
        try:
            dialog.show()
            qapp.processEvents()
            assert "5,000" in PRESERVATION_FEE_DISCLAIMER
            assert "520.00 元" in dialog.fee_hint_label.text()
            assert dialog.scroll_area.horizontalScrollBar().maximum() == 0
            saved = dialog.get_data()
            assert saved["enabled"] is True
            assert saved["amount"] == "50000"
        finally:
            dialog.hide()
            dialog.deleteLater()
    finally:
        wizard.hide()
        wizard.deleteLater()


def test_v19_trailing_punctuation_normalized_without_double_periods(qapp):
    wizard, _ = make_wizard()
    try:
        prepare_case(wizard, "loan")
        wizard.export_page.set_preservation_data(
            _valid_loan_preservation(
                exceed_explanation="含截至起诉日暂计利息。",
                guarantee_detail="提交保单保函。",
                clues_mode=PRESERVATION_CLUES_NETWORK,
                clues=[],
                network_inquiry_reason="无法掌握对方银行开户行信息。",
                urgency_facts="存在转移财产风险",
            )
        )
        model = build_case_model(wizard)
        text = build_preservation_text(model)
        assert "。。" not in text
        assert "。，" not in text
        assert "。）。" not in text
        assert "保全必要性与事实理由：存在转移财产风险。" in text
    finally:
        wizard.hide()
        wizard.deleteLater()
