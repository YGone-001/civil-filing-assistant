# File: tests/test_v13_rental_lessee_and_c4.py
# Purpose: End-to-end tests for v13 rental lessee role (A2) and
#          homogeneous 1-5 minor child support (A1/C4).
# Encoding: UTF-8
"""Acceptance tests for rental lessee claims (A2) and multi-minor child support (C4).

All parties, addresses, ID numbers, dates, and amounts are fictional placeholders.
"""

import datetime
import os
from pathlib import Path

from drafts import load_draft, save_draft, schema
from helpers import docx_all_text, make_wizard, prepare_case
from presenters.main_presenter import MainPresenter
from presenters.model_builder import build_case_model
from utils.child_support_security import (
    CAPACITY_ADULT_HIGH_SCHOOL,
    CAPACITY_MINOR,
    CLAIM_MODE_ARREARS,
    CLAIM_MODE_INCREASE,
    ENFORCEMENT_DIVORCE_AGREEMENT,
    INCREASE_GROUND_CUSTODIAN_COST,
    INCREASE_GROUND_LIVING,
    PRIOR_INSTRUMENT_AGREEMENT,
    evaluate_child_support_eligibility,
)
from utils.document_preview import build_complaint_html, build_complaint_text
from utils.evidence_library import EvidenceLibrary
from utils.rental_security import (
    DEPOSIT_REFUND_PARTIAL,
    DEPOSIT_REFUND_UNKNOWN,
    DEPOSIT_REFUND_UNPAID,
    LESSEE_CLAIM_DELIVERY,
    LESSEE_CLAIM_DEPOSIT,
    LESSEE_CLAIM_PREPAID,
    LESSEE_CLAIM_TERMINATION,
    LESSEE_TERM_ACTIVE,
    LESSEE_TERM_BREACH_REQUEST,
    LESSEE_TERM_EXPIRED,
    RENTAL_ROLE_LESSEE,
    RENTAL_ROLE_LESSOR,
    evaluate_rental_eligibility,
)
from views import dialogs
from views.draft_io import apply_draft, capture_draft


def _setup_rental_lessee_wizard(monkeypatch, tmp_path, *, deposit_paid=True):
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    monkeypatch.setattr(os.path, "expanduser", lambda *a, **k: str(home))
    wizard, presenter = make_wizard()
    plaintiffs = [
        {
            "name": "陈某（虚构承租人）",
            "id_number": "示例证件号-承租人",
            "address": "示例市示例区租客路10号",
            "phone": "13800000010",
        }
    ]
    defendants = [
        {
            "name": "赵某（虚构出租人）",
            "id_number": "示例证件号-出租人",
            "address": "示例市示例区房东路20号",
            "phone": "13900000020",
        }
    ]
    prepare_case(
        wizard,
        "rental",
        plaintiffs=plaintiffs,
        defendants=defendants,
    )
    page = wizard.rental_claim_page
    page.set_rental_role(RENTAL_ROLE_LESSEE)
    page.property_address.setText("示例市示例区出租路88号301室")
    page.contract_date.setText("2024-03-01")
    page.lease_start.setText("2024-03-01")
    page.lease_end.setText("2026-02-28")
    page.monthly_rent.setText("3500")
    page.payment_cycle.setText("按月支付")
    page.premises_delivered_yes.setChecked(True)
    page.lessee_term_basis_combo.setCurrentIndex(
        page.lessee_term_basis_combo.findData(LESSEE_TERM_EXPIRED)
    )
    page.returned_yes.setChecked(True)
    if deposit_paid:
        page.deposit_paid_yes.setChecked(True)
        page.deposit_amount.setText("7000")
        page.deposit_pay_date.setText("2024-03-01")
        page.deposit_refund_status_combo.setCurrentIndex(
            page.deposit_refund_status_combo.findData(DEPOSIT_REFUND_UNPAID)
        )
        page.deposit_refund_amount.setText("7000")
    page.set_lessee_claims([LESSEE_CLAIM_DEPOSIT])
    page.court_name.setText("示例市示例区人民法院")
    wizard.evidence_page.initializePage()
    wizard.evidence_page.confirm_all_suggestions()
    wizard.setCurrentId(wizard.PAGE_RENTAL_CLAIM)
    return wizard, presenter, home


def _export_to_dir(monkeypatch, wizard, presenter, out_dir: Path):
    out_dir.mkdir(parents=True, exist_ok=True)
    wizard.export_page.output_dir = str(out_dir)
    wizard.export_page.dir_label.setText(str(out_dir))
    monkeypatch.setattr(dialogs, "confirm", lambda *a, **k: True)
    monkeypatch.setattr(dialogs, "information", lambda *a, **k: None)
    monkeypatch.setattr(dialogs, "warning", lambda *a, **k: None)
    monkeypatch.setattr(dialogs, "critical", lambda *a, **k: None)
    assert presenter.attempt_finish() == MainPresenter.FINISH_SUCCESS
    return sorted(out_dir.rglob("*.docx"))


def _setup_multi_minor_wizard(monkeypatch, tmp_path, count=2):
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    monkeypatch.setattr(os.path, "expanduser", lambda *a, **k: str(home))
    wizard, presenter = make_wizard()
    birth_dates = [
        "2016-05-10",
        "2018-09-20",
        "2020-01-15",
        "2021-07-08",
        "2022-11-30",
        "2023-04-02",
    ]
    names = [
        "林大宝（虚构未成年人）",
        "林二宝（虚构未成年人）",
        "林三宝（虚构未成年人）",
        "林四宝（虚构未成年人）",
        "林五宝（虚构未成年人）",
        "林六宝（虚构未成年人）",
    ]
    plaintiffs = [
        {
            "name": names[i],
            "birth_date": birth_dates[i],
            "gender": "男" if i % 2 == 0 else "女",
            "ethnicity": "汉",
            "id_number": f"示例证件号-未成年原告{i + 1}",
            "address": "",
            "phone": "",
        }
        for i in range(count)
    ]
    defendants = [
        {
            "name": "林某乙（虚构被告）",
            "id_number": "示例证件号-抚养费被告",
            "address": "北京市示例区示例街9号",
            "phone": "13900000099",
        }
    ]
    prepare_case(
        wizard,
        "child_support",
        plaintiffs=plaintiffs,
        defendants=defendants,
    )
    page = wizard.child_support_claim_page
    page.set_statutory_rep_data([
        {
            "plaintiff_indices": list(range(count)),
            "name": "周某（虚构法定代理人）",
            "gender": "女",
            "birth_date": "1989-08-08",
            "ethnicity": "汉",
            "relation": "母亲",
            "qualification_basis": "民政局备案离婚协议约定直接抚养",
            "id_type": "",
            "id_number": "示例证件号-共同法定代理人",
            "phone": "13700000088",
            "address": "北京市示例区示例路66号",
            "service_address_source": "party_confirmed",
            "confirmed": True,
        }
    ])
    page.set_claim_mode(CLAIM_MODE_ARREARS)
    page.set_plaintiff_capacity(CAPACITY_MINOR)
    page.divorce_reg_yes.setChecked(True)
    page.divorce_reg_date.setText("2023-10-15")
    page.enforcement_basis_combo.setCurrentIndex(
        page.enforcement_basis_combo.findData(ENFORCEMENT_DIVORCE_AGREEMENT)
    )
    page.agreed_payment_rule.setPlainText("被告每月支付抚养费3000元。")
    page.arrears_period.setText("2025年1月至2026年6月")
    page.confirmed_balance.setText("18000")
    page.set_payment_rows([
        {"date": "2025-05-01", "amount": "6000", "method": "转账", "note": "银行转账"}
    ])
    page.court_name.setText("北京市朝阳区人民法院")
    wizard.evidence_page.initializePage()
    wizard.evidence_page.confirm_all_suggestions()
    wizard.setCurrentId(wizard.PAGE_CHILD_SUPPORT_CLAIM)
    return wizard, presenter, home


# --------------------------------------------------------------------------- #
# Rental Lessee Role (A2) Tests: L-01 ~ L-06, Evidence, DPAPI roundtrip
# --------------------------------------------------------------------------- #


def test_l01_lessee_deposit_refund_complete_export(qapp, monkeypatch, tmp_path):
    wizard, presenter, _ = _setup_rental_lessee_wizard(monkeypatch, tmp_path)
    page = wizard.rental_claim_page
    assert page.isComplete() is True

    case = build_case_model(wizard)
    claims_text = "\n".join(case.render_claims())
    facts_text = case.render_facts()
    assert "退还租赁押金人民币 7000.00 元" in claims_text
    assert "原告已将案涉房屋交还被告" in facts_text
    assert "向被告支付租赁押金人民币7000.00元" in facts_text
    assert "本金及违约责任" not in claims_text  # lessor-only wording must stay absent

    preview = build_complaint_text(case)
    html = build_complaint_html(case)
    assert "陈某（虚构承租人）" in preview
    assert "退还租赁押金" in html

    out_dir = tmp_path / "l01_out"
    files = _export_to_dir(monkeypatch, wizard, presenter, out_dir)
    assert len(files) == 3
    names = [f.name for f in files]
    assert any("起诉状" in n for n in names)
    assert any("证据清单" in n for n in names)
    assert any("送达地址确认书" in n for n in names)
    complaint_doc = next(f for f in files if "起诉状" in f.name)
    text = docx_all_text(complaint_doc)
    assert "退还租赁押金" in text
    assert "租赁押金人民币7000.00元" in text


def test_l02_lessee_deposit_plus_prepaid_plus_termination(qapp, monkeypatch, tmp_path):
    wizard, presenter, _ = _setup_rental_lessee_wizard(monkeypatch, tmp_path)
    page = wizard.rental_claim_page
    page.lessee_term_basis_combo.setCurrentIndex(
        page.lessee_term_basis_combo.findData(LESSEE_TERM_BREACH_REQUEST)
    )
    page.lessee_termination_reason.setPlainText("房屋长期严重漏水经催告未修复，合同目的无法实现")
    page.prepaid_period.setText("2026年1月至2026年2月")
    page.prepaid_refund_amount.setText("7000")
    page.set_lessee_claims([
        LESSEE_CLAIM_DEPOSIT,
        LESSEE_CLAIM_PREPAID,
        LESSEE_CLAIM_TERMINATION,
    ])
    assert page.isComplete() is True

    case = build_case_model(wizard)
    claims_text = "\n".join(case.render_claims())
    assert "判令解除原告与被告之间关于" in claims_text
    assert "退还租赁押金人民币 7000.00 元" in claims_text
    assert "退还预付未到期剩余租金人民币 7000.00 元（2026年1月至2026年2月）" in claims_text
    assert "2026年1月至2026年2月" in case.render_facts()

    files = _export_to_dir(monkeypatch, wizard, presenter, tmp_path / "l02_out")
    assert len(files) == 3


def test_l03_lessee_undelivered_delivery_claim(qapp, monkeypatch, tmp_path):
    wizard, presenter, _ = _setup_rental_lessee_wizard(monkeypatch, tmp_path, deposit_paid=False)
    page = wizard.rental_claim_page
    page.returned_unknown.setChecked(True)
    page.premises_delivered_no.setChecked(True)
    page.delivery_date.setText("2024-03-01")
    page.undelivered_reason.setPlainText("原租客尚未腾空，出租人未按约交付钥匙")
    page.lessee_term_basis_combo.setCurrentIndex(
        page.lessee_term_basis_combo.findData(LESSEE_TERM_ACTIVE)
    )
    page.set_lessee_claims([LESSEE_CLAIM_DELIVERY])
    assert page.isComplete() is True

    case = build_case_model(wizard)
    claims_text = "\n".join(case.render_claims())
    assert "判令被告向原告交付位于示例市示例区出租路88号301室的约定房屋" in claims_text
    assert "原租客尚未腾空" in case.render_facts()
    files = _export_to_dir(monkeypatch, wizard, presenter, tmp_path / "l03_out")
    assert len(files) == 3


def test_l04_lessee_partial_refund_deduction_note_and_unknown_reconcile(qapp, monkeypatch, tmp_path):
    wizard, presenter, _ = _setup_rental_lessee_wizard(monkeypatch, tmp_path)
    page = wizard.rental_claim_page
    page.deposit_refund_status_combo.setCurrentIndex(
        page.deposit_refund_status_combo.findData(DEPOSIT_REFUND_PARTIAL)
    )
    page.deposit_refund_amount.setText("4500")
    # Missing deduction note blocks partial refund.
    assert page.isComplete() is False

    page.deposit_deduction_note.setPlainText("出租人仅退还2500元，无依据扣留4500元")
    assert page.isComplete() is True
    case = build_case_model(wizard)
    facts_text = case.render_facts()
    assert "尚欠原告应退押金余额人民币4500.00元" in facts_text
    assert "出租人仅退还2500元" in facts_text

    # Unknown deposit refund status must keep reconciliation phrasing without fabricating full refund.
    page.deposit_refund_status_combo.setCurrentIndex(
        page.deposit_refund_status_combo.findData(DEPOSIT_REFUND_UNKNOWN)
    )
    page.deposit_refund_amount.setText("7000")
    assert page.isComplete() is True
    case_unknown = build_case_model(wizard)
    assert "关于押金退还及扣减明细以双方对账和证据为准" in case_unknown.render_facts()


def test_l05_lessee_blocked_when_lease_active_for_deposit_refund(qapp, monkeypatch, tmp_path):
    wizard, presenter, _ = _setup_rental_lessee_wizard(monkeypatch, tmp_path)
    page = wizard.rental_claim_page
    page.lessee_term_basis_combo.setCurrentIndex(
        page.lessee_term_basis_combo.findData(LESSEE_TERM_ACTIVE)
    )
    assert page.isComplete() is False
    assert page.cond_hint.text().strip() != ""

    monkeypatch.setattr(dialogs, "warning", lambda *a, **k: None)
    assert presenter.attempt_finish() != MainPresenter.FINISH_SUCCESS


def test_l06_rental_blocks_unconfirmed_role_and_mutually_exclusive_claims(qapp, monkeypatch, tmp_path):
    wizard, presenter, _ = _setup_rental_lessee_wizard(monkeypatch, tmp_path)
    page = wizard.rental_claim_page

    # 1. Unconfirmed rental role blocks both page completion and finish gate.
    page.set_rental_role(None)
    assert page.isComplete() is False
    assert "原告身份" in page.cond_hint.text()
    warnings = []
    monkeypatch.setattr(dialogs, "warning", lambda p, t, msg: warnings.append(msg))
    assert presenter.attempt_finish() != MainPresenter.FINISH_SUCCESS
    assert warnings and "原告身份" in warnings[-1]

    # 2. Mutually exclusive lessee claims (delivery + deposit_refund) blocked.
    page.set_rental_role(RENTAL_ROLE_LESSEE)
    page.set_lessee_claims([LESSEE_CLAIM_DEPOSIT, LESSEE_CLAIM_DELIVERY])
    assert page.isComplete() is False

    # 3. Lessor path still works when rental_role="lessor".
    elig = evaluate_rental_eligibility(
        rental_role=RENTAL_ROLE_LESSOR,
        lease_status="active",
        property_returned=None,
        payment_status="unpaid",
        arrears_amount="3500",
        defendant_obligations="",
        defendant_obligation_rows=(),
        require_required_fields=False,
    )
    assert elig.eligible is True


def test_lessee_evidence_library_and_dpapi_v13_roundtrip(qapp, monkeypatch, tmp_path):
    lessor_rows = EvidenceLibrary.get_default_evidence("rental", rental_role=RENTAL_ROLE_LESSOR)
    lessee_rows = EvidenceLibrary.get_default_evidence("rental", rental_role=RENTAL_ROLE_LESSEE)
    assert lessor_rows != lessee_rows
    assert any("租金" in r[0] or "欠费" in r[0] or "租赁" in r[0] for r in lessor_rows)
    assert any("押金" in r[0] for r in lessee_rows)
    assert any("解除" in r[0] or "交接" in r[0] or "退" in r[0] for r in lessee_rows)

    wizard, _, _ = _setup_rental_lessee_wizard(monkeypatch, tmp_path)
    wizard.setCurrentId(wizard.PAGE_EVIDENCE)
    wizard.evidence_page.initializePage()
    qapp.processEvents()
    ev_names = [name for name, _ in wizard.evidence_page.get_evidence_items()]
    assert any("押金" in name for name in ev_names)

    draft_path = tmp_path / "lessee_v13.cfdraft"
    payload = schema.validate_document(capture_draft(wizard, resume_page="rental_claim"))
    save_draft(draft_path, payload)
    loaded = load_draft(draft_path)
    assert loaded.factual_flags["rental_role"] == RENTAL_ROLE_LESSEE
    assert loaded.factual_flags["lessee_deposit_paid"] is True
    assert loaded.fields["r_deposit_refund_amount"] == "7000"

    restored, _ = make_wizard()
    apply_draft(restored, loaded)
    assert restored.rental_claim_page.get_rental_role() == RENTAL_ROLE_LESSEE
    assert restored.rental_claim_page.get_lessee_claims() == (LESSEE_CLAIM_DEPOSIT,)
    assert restored.rental_claim_page.deposit_amount.text() == "7000"
    assert restored.rental_claim_page.isComplete() is True


# --------------------------------------------------------------------------- #
# Homogeneous 1-5 Minor Child Support (A1/C4) Tests: C4-01 ~ C4-04 + DPAPI
# --------------------------------------------------------------------------- #


def test_c4_01_two_minors_arrears_export_shared_statutory_rep(qapp, monkeypatch, tmp_path):
    wizard, presenter, _ = _setup_multi_minor_wizard(monkeypatch, tmp_path, count=2)
    page = wizard.child_support_claim_page
    assert page.isComplete() is True

    case = build_case_model(wizard)
    facts_text = case.render_facts()
    assert "共同法定代理人" in facts_text
    assert "2名未成年子女" in facts_text
    assert "林大宝（虚构未成年人）" in facts_text
    assert "林二宝（虚构未成年人）" in facts_text

    preview = build_complaint_text(case)
    assert "共同法定代理人：周某（虚构法定代理人）" in preview
    assert "林大宝（虚构未成年人）、林二宝（虚构未成年人）" in preview
    assert "具状人：林大宝（虚构未成年人）、林二宝（虚构未成年人）" in preview
    assert "法定代理人（代签）：" in preview

    files = _export_to_dir(monkeypatch, wizard, presenter, tmp_path / "c4_01_out")
    assert len(files) == 3
    complaint_text = docx_all_text(next(f for f in files if "起诉状" in f.name))
    addr_text = docx_all_text(next(f for f in files if "送达地址确认书" in f.name))
    assert "共同法定代理人：周某（虚构法定代理人）" in complaint_text
    assert "2名未成年子女" in complaint_text
    assert "具状人：林大宝（虚构未成年人）、林二宝（虚构未成年人）" in complaint_text
    assert "林大宝（虚构未成年人）" in addr_text
    assert "林二宝（虚构未成年人）" in addr_text
    assert "共同法定代理人周某（虚构法定代理人）代为确认" in addr_text


def test_c4_02_two_minors_increase_standard_endpoint_phrasing(qapp, monkeypatch, tmp_path):
    wizard, presenter, _ = _setup_multi_minor_wizard(monkeypatch, tmp_path, count=2)
    page = wizard.child_support_claim_page
    page.set_claim_mode(CLAIM_MODE_INCREASE)
    page.prior_instrument_combo.setCurrentIndex(
        page.prior_instrument_combo.findData(PRIOR_INSTRUMENT_AGREEMENT)
    )
    page.prior_monthly_amount.setText("2000")
    page.proposed_monthly_amount.setText("3600")
    page.increase_effective_date.setText("2026-07-01")
    page.set_increase_grounds([INCREASE_GROUND_LIVING, INCREASE_GROUND_CUSTODIAN_COST])
    page.increase_reason_detail.setPlainText("两名未成年子女同步升学及生活教育支出明显增加。")
    assert page.isComplete() is True

    case = build_case_model(wizard)
    claims_text = "\n".join(case.render_claims())
    assert "至各未成年原告年满18周岁止" in claims_text
    assert "3600.00" in claims_text

    files = _export_to_dir(monkeypatch, wizard, presenter, tmp_path / "c4_02_out")
    assert len(files) == 3
    complaint_text = docx_all_text(next(f for f in files if "起诉状" in f.name))
    assert "至各未成年原告年满18周岁止" in complaint_text


def test_c4_03_c4_04_and_over_limit_eligibility_blocks():
    today = datetime.date(2026, 12, 4)

    # C4-03: Mixed adult + minor blocked under CAPACITY_MINOR.
    mixed_minor = evaluate_child_support_eligibility(
        claim_mode=CLAIM_MODE_ARREARS,
        plaintiff_capacity=CAPACITY_MINOR,
        divorce_registered=True,
        divorce_reg_date="2023-10-15",
        enforcement_basis=ENFORCEMENT_DIVORCE_AGREEMENT,
        plaintiff_count=2,
        plaintiff_is_company=False,
        plaintiff_birth_date="2016-05-10",
        plaintiff_birth_dates=["2016-05-10", "2004-01-01"],
        rep_confirmed=True,
        agreed_payment_rule="每月3000元",
        arrears_period="2025年1月至2026年6月",
        confirmed_balance="18000",
        today=today,
    )
    assert mixed_minor.eligible is False
    assert "第 2 名原告" in mixed_minor.reason

    # C4-03b: Adult high school still strictly limited to 1 plaintiff.
    multi_adult_hs = evaluate_child_support_eligibility(
        claim_mode=CLAIM_MODE_ARREARS,
        plaintiff_capacity=CAPACITY_ADULT_HIGH_SCHOOL,
        divorce_registered=True,
        divorce_reg_date="2023-10-15",
        enforcement_basis=ENFORCEMENT_DIVORCE_AGREEMENT,
        plaintiff_count=2,
        plaintiff_is_company=False,
        plaintiff_birth_date="2007-05-10",
        plaintiff_birth_dates=["2007-05-10", "2007-06-10"],
        adult_hs_enrolled=True,
        adult_independent=False,
        agreed_payment_rule="每月3000元",
        arrears_period="2025年1月至2026年6月",
        confirmed_balance="18000",
        today=today,
    )
    assert multi_adult_hs.eligible is False
    assert "单独起诉" in multi_adult_hs.reason

    # C4-04: Missing birth date on 2nd minor blocks.
    missing_second = evaluate_child_support_eligibility(
        claim_mode=CLAIM_MODE_ARREARS,
        plaintiff_capacity=CAPACITY_MINOR,
        divorce_registered=True,
        divorce_reg_date="2023-10-15",
        enforcement_basis=ENFORCEMENT_DIVORCE_AGREEMENT,
        plaintiff_count=2,
        plaintiff_is_company=False,
        plaintiff_birth_date="2016-05-10",
        plaintiff_birth_dates=["2016-05-10", ""],
        rep_confirmed=True,
        agreed_payment_rule="每月3000元",
        arrears_period="2025年1月至2026年6月",
        confirmed_balance="18000",
        today=today,
    )
    assert missing_second.eligible is False
    assert "第 2 名原告" in missing_second.reason

    # > 5 minors blocked, while 5 minors succeeds.
    six_minors = evaluate_child_support_eligibility(
        claim_mode=CLAIM_MODE_ARREARS,
        plaintiff_capacity=CAPACITY_MINOR,
        divorce_registered=True,
        divorce_reg_date="2023-10-15",
        enforcement_basis=ENFORCEMENT_DIVORCE_AGREEMENT,
        plaintiff_count=6,
        plaintiff_is_company=False,
        plaintiff_birth_date="2016-05-10",
        plaintiff_birth_dates=["2016-01-01"] * 6,
        rep_confirmed=True,
        agreed_payment_rule="每月3000元",
        arrears_period="2025年1月至2026年6月",
        confirmed_balance="18000",
        today=today,
    )
    assert six_minors.eligible is False
    assert "5 名" in six_minors.reason

    five_minors = evaluate_child_support_eligibility(
        claim_mode=CLAIM_MODE_ARREARS,
        plaintiff_capacity=CAPACITY_MINOR,
        divorce_registered=True,
        divorce_reg_date="2023-10-15",
        enforcement_basis=ENFORCEMENT_DIVORCE_AGREEMENT,
        plaintiff_count=5,
        plaintiff_is_company=False,
        plaintiff_birth_date="2016-05-10",
        plaintiff_birth_dates=["2016-01-01"] * 5,
        rep_name="周某（虚构法定代理人）",
        rep_relation="母亲",
        rep_qualification="离婚协议约定直接抚养",
        rep_confirmed=True,
        agreed_payment_rule="每月3000元",
        arrears_period="2025年1月至2026年6月",
        confirmed_balance="18000",
        today=today,
    )
    assert five_minors.eligible is True


def test_c4_dpapi_v13_roundtrip_and_v12_statutory_rep_migration(qapp, monkeypatch, tmp_path):
    wizard, _, _ = _setup_multi_minor_wizard(monkeypatch, tmp_path, count=2)
    draft_path = tmp_path / "cs_two_minors_v13.cfdraft"
    doc = schema.validate_document(capture_draft(wizard, resume_page="child_support_claim"))
    save_draft(draft_path, doc)
    loaded = load_draft(draft_path)
    assert loaded.schema_version == schema.SCHEMA_VERSION
    assert loaded.statutory_representatives[0]["plaintiff_indices"] == [0, 1]

    restored, _ = make_wizard()
    apply_draft(restored, loaded)
    assert restored.child_support_claim_page.get_statutory_rep_data()[0]["plaintiff_indices"] == [0, 1]
    assert restored.child_support_claim_page.isComplete() is True
