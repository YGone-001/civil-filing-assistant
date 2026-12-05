# File: tests/test_child_support_phase2.py
# Purpose: Comprehensive coverage for R2 child-support standard increase (C3-A)
#          and adult high-school-or-below student own-name claims (C3-B).
# Encoding: UTF-8
"""Tests for R2 ``child_support`` (C3-A increase standard & C3-B adult high school).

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
    CAPACITY_ADULT_HIGH_SCHOOL,
    CAPACITY_ADULT_OTHER,
    CAPACITY_MINOR,
    CLAIM_MODE_ARREARS,
    CLAIM_MODE_INCREASE,
    ENFORCEMENT_DIVORCE_AGREEMENT,
    INCREASE_GROUND_CUSTODIAN_COST,
    INCREASE_GROUND_ILLNESS_SCHOOL,
    INCREASE_GROUND_LIVING,
    PRIOR_INSTRUMENT_AGREEMENT,
    PRIOR_INSTRUMENT_COURT,
    PRIOR_INSTRUMENT_NO_STANDARD,
    PRIOR_INSTRUMENT_UNCERTAIN,
    evaluate_child_support_eligibility,
)
from utils.document_preview import build_complaint_html, build_complaint_text
from utils.evidence_library import EvidenceLibrary
from views import dialogs
from views.draft_io import apply_draft, capture_draft


def _setup_minor_wizard(monkeypatch, tmp_path):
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


def _setup_adult_hs_wizard(monkeypatch, tmp_path, *, claim_mode=CLAIM_MODE_INCREASE):
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    monkeypatch.setattr(os.path, "expanduser", lambda *a, **k: str(home))
    wizard, presenter = make_wizard()
    adult_plaintiff = [
        {
            "name": "林小明（虚构成年在校生）",
            "birth_date": "2007-05-01",
            "gender": "男",
            "ethnicity": "汉",
            "id_number": "示例证件号-成年高中学历原告",
            "address": "北京市示例区学院路66号",
            "phone": "13800000066",
            "service_address_source": "party_confirmed",
        }
    ]
    defendants = [
        {
            "name": "林某丙（虚构被告）",
            "id_number": "示例证件号-被告",
            "address": "北京市示例区示例街18号",
            "phone": "13900000066",
        }
    ]
    prepare_case(
        wizard,
        "child_support",
        plaintiffs=adult_plaintiff,
        defendants=defendants,
    )
    page = wizard.child_support_claim_page
    page.set_statutory_rep_data([])
    page.set_claim_mode(claim_mode)
    page.set_plaintiff_capacity(CAPACITY_ADULT_HIGH_SCHOOL)
    page.adult_hs_yes.setChecked(True)
    page.adult_indep_no.setChecked(True)
    page.divorce_reg_yes.setChecked(True)
    page.divorce_reg_date.setText("2018-08-08")
    page.agreement_date.setText("2018-08-08")
    if claim_mode == CLAIM_MODE_INCREASE:
        idx = page.prior_instrument_combo.findData(PRIOR_INSTRUMENT_AGREEMENT)
        page.prior_instrument_combo.setCurrentIndex(idx)
        page.prior_monthly_amount.setText("1200")
        page.proposed_monthly_amount.setText("2600")
        page.set_increase_grounds([INCREASE_GROUND_LIVING, INCREASE_GROUND_ILLNESS_SCHOOL])
        page.increase_reason_detail.setPlainText(
            "原告现就读示例中学高三年级，学费、教材及基本生活开支较离婚时显著增加。"
        )
    else:
        idx = page.enforcement_basis_combo.findData(ENFORCEMENT_DIVORCE_AGREEMENT)
        page.enforcement_basis_combo.setCurrentIndex(idx)
        page.agreed_payment_rule.setPlainText("被告每月支付抚养费2000元。")
        page.arrears_period.setText("2025年1月至2025年10月")
        page.confirmed_balance.setText("20000")
    page.court_name.setText("北京市朝阳区人民法院")
    wizard.evidence_page.initializePage()
    wizard.evidence_page.confirm_all_suggestions()
    return wizard, presenter, home


def test_c3a_court_judgment_increase_exports_three_docx_and_cites_article_55(
    qapp, monkeypatch, tmp_path
):
    """C3-A: minor post-divorce increase based on court judgment/mediation exports 3 DOCX."""
    wizard, presenter, desktop = _setup_minor_wizard(monkeypatch, tmp_path)
    page = wizard.child_support_claim_page
    page.set_claim_mode(CLAIM_MODE_INCREASE)
    page.set_plaintiff_capacity(CAPACITY_MINOR)
    idx = page.prior_instrument_combo.findData(PRIOR_INSTRUMENT_COURT)
    page.prior_instrument_combo.setCurrentIndex(idx)
    page.prior_case_no.setText("(2021)京0105民初9999号")
    page.prior_monthly_amount.setText("1500")
    page.proposed_monthly_amount.setText("2800")
    page.increase_effective_date.setText("2026年1月1日")
    page.set_increase_grounds([INCREASE_GROUND_ILLNESS_SCHOOL])
    page.increase_reason_detail.setPlainText(
        "原告升入小学后教育培训及医疗日常支出明显增加，原定1500元已难以保障。"
    )
    page.demand_record.setPlainText("2025年10月多次协商增加标准未果")

    assert page.isComplete() is True
    model = build_case_model(wizard)
    claims = model.render_claims()
    facts = model.render_facts()

    assert "由原人民币1500.00元增加至人民币2800.00元，至原告年满18周岁止" in claims[0]
    assert "自2026年1月1日起" in claims[0]
    assert "(2021)京0105民初9999号" in facts
    assert "《最高人民法院关于适用〈中华人民共和国民法典〉婚姻家庭编的解释（一）》第五十五条、第五十八条" in facts
    assert "20%–30%" not in facts and "30%" not in facts

    assert presenter.attempt_finish() == MainPresenter.FINISH_SUCCESS
    docs = sorted(Path(desktop).rglob("*.docx"))
    assert len(docs) == 3
    complaint_doc = next(p for p in docs if p.name.endswith("_民事起诉状.docx"))
    complaint_text = "\n".join(p.text for p in Document(str(complaint_doc)).paragraphs)
    assert "增加至人民币2800.00元" in complaint_text
    assert "法定代理人（代签）：" in complaint_text


def test_c3a_zero_agreement_and_no_prior_standard_cite_interpretation_2_article_16(
    qapp, monkeypatch, tmp_path
):
    """C3-A: zero prior payment agreement or unstated standard invokes Interpretation II Art 16."""
    wizard, presenter, desktop = _setup_minor_wizard(monkeypatch, tmp_path)
    page = wizard.child_support_claim_page
    page.set_claim_mode(CLAIM_MODE_INCREASE)
    page.set_plaintiff_capacity(CAPACITY_MINOR)

    # Zero-payment agreement
    page.prior_instrument_combo.setCurrentIndex(
        page.prior_instrument_combo.findData(PRIOR_INSTRUMENT_AGREEMENT)
    )
    page.prior_monthly_amount.setText("0")
    page.proposed_monthly_amount.setText("2200")
    page.set_increase_grounds([INCREASE_GROUND_CUSTODIAN_COST])
    page.increase_reason_detail.setPlainText(
        "离婚时曾约定互不负担抚养费，现直接抚养方收入大幅减少且子女开销明显增加。"
    )

    assert page.isComplete() is True
    model_zero = build_case_model(wizard)
    claim_zero = model_zero.render_claims()[0]
    facts_zero = model_zero.render_facts()
    assert "每月向原告支付抚养费人民币2200.00元，至原告年满18周岁止" in claim_zero
    assert "增加至" not in claim_zero
    assert "原离婚协议约定暂不支付或互不负担抚养费" in facts_zero
    assert "《最高人民法院关于适用〈中华人民共和国民法典〉婚姻家庭编的解释（二）》第十六条" in facts_zero

    # No prior standard stated after divorce (blank prior_monthly_amount allowed)
    page.prior_instrument_combo.setCurrentIndex(
        page.prior_instrument_combo.findData(PRIOR_INSTRUMENT_NO_STANDARD)
    )
    page.prior_monthly_amount.setText("")
    assert page.isComplete() is True
    model_none = build_case_model(wizard)
    assert "原协议／裁判未明确约定抚养费给付标准" in model_none.render_facts()
    assert "解释（二）》第十六条" in model_none.render_facts()
    assert presenter.attempt_finish() == MainPresenter.FINISH_SUCCESS
    assert len(list(Path(desktop).rglob("*.docx"))) == 3


@pytest.mark.parametrize("claim_mode", [CLAIM_MODE_ARREARS, CLAIM_MODE_INCREASE])
def test_c3b_adult_high_school_student_own_name_no_statutory_rep(
    qapp, monkeypatch, tmp_path, claim_mode
):
    """C3-B: adult high-school student files in own name without statutory rep."""
    wizard, presenter, desktop = _setup_adult_hs_wizard(
        monkeypatch, tmp_path, claim_mode=claim_mode
    )
    wizard.party_page.set_agent_data({
        "name": "陈律师（虚构代理人）",
        "type": "律师",
        "org": "示例律师事务所",
        "phone": "13600000099",
        "authority": "一般代理",
    })

    page = wizard.child_support_claim_page
    assert page.rep_box.isVisibleTo(page) is False
    assert page.isComplete() is True

    model = build_case_model(wizard)
    assert model.statutory_representatives == []

    preview_text = build_complaint_text(model)
    preview_html = build_complaint_html(model)
    assert "法定代理人：" not in preview_text
    assert "法定代理人（代签）：" not in preview_text
    assert "法定代理人（代签）：" not in preview_html
    assert "\n具状人：\n" in preview_text
    assert "诉讼代理人：陈律师（虚构代理人）" in preview_text

    facts = model.render_facts()
    assert "未成年子女" not in facts
    assert "高中及其以下学历教育" in facts
    assert "第四十一条" in facts
    if claim_mode == CLAIM_MODE_INCREASE:
        assert "至原告高中阶段学历教育毕业或能够独立生活时止" in model.render_claims()[0]

    assert presenter.attempt_finish() == MainPresenter.FINISH_SUCCESS
    docs = sorted(Path(desktop).rglob("*.docx"))
    assert len(docs) == 3

    complaint_doc = next(p for p in docs if p.name.endswith("_民事起诉状.docx"))
    address_doc = next(p for p in docs if p.name.endswith("_送达地址确认书.docx"))
    evidence_doc = next(p for p in docs if p.name.endswith("_证据清单.docx"))

    complaint_text = "\n".join(p.text for p in Document(str(complaint_doc)).paragraphs)
    assert "法定代理人：" not in complaint_text
    assert "法定代理人（代签）：" not in complaint_text
    assert "\n具状人：\n" in complaint_text
    assert "未成年子女" not in complaint_text

    address_text = docx_all_text(address_doc)
    assert "确认人（本人或有权代收人）：" in address_text
    assert "代为接收并确认送达地址" not in address_text

    evidence_text = docx_all_text(evidence_doc)
    assert "高中及以下阶段学校在读证明/学生证/学籍证明" in evidence_text
    assert "法定代理人身份证件" not in evidence_text


def test_c3b_switching_from_minor_to_adult_hs_ignores_hidden_minor_rep_and_direct_call_still_blocks(
    qapp, monkeypatch, tmp_path
):
    """Toggling minor -> adult_high_school ignores hidden minor rep in UI/presenter, while API fails closed."""
    wizard, presenter, desktop = _setup_minor_wizard(monkeypatch, tmp_path)
    # _setup_minor_wizard leaves rep_confirmed=True filled. Switch plaintiff birth & capacity to adult_high_school.
    wizard.party_page.plaintiff_widgets[0]["birth"].setText("2007-05-01")
    page = wizard.child_support_claim_page
    page.set_plaintiff_capacity(CAPACITY_ADULT_HIGH_SCHOOL)
    page.adult_hs_yes.setChecked(True)
    page.adult_indep_no.setChecked(True)

    assert page.rep_confirmed.isChecked() is True
    assert page.isComplete() is True
    assert presenter.attempt_finish() == MainPresenter.FINISH_SUCCESS
    docs = sorted(Path(desktop).rglob("*.docx"))
    complaint_doc = next(p for p in docs if p.name.endswith("_民事起诉状.docx"))
    complaint_text = "\n".join(p.text for p in Document(str(complaint_doc)).paragraphs)
    assert "法定代理人：" not in complaint_text

    # Direct evaluator call with adult_high_school + rep_confirmed=True must fail closed (G3).
    blocked = evaluate_child_support_eligibility(
        claim_mode=CLAIM_MODE_ARREARS,
        plaintiff_capacity=CAPACITY_ADULT_HIGH_SCHOOL,
        divorce_registered=True,
        divorce_reg_date="2020-01-01",
        enforcement_basis=ENFORCEMENT_DIVORCE_AGREEMENT,
        plaintiff_birth_date="2007-05-01",
        adult_hs_enrolled=True,
        adult_independent=False,
        rep_confirmed=True,
        agreed_payment_rule="每月2000元",
        arrears_period="2025年1月至6月",
        confirmed_balance="12000",
        today=datetime.date(2026, 12, 2),
    )
    assert blocked.eligible is False
    assert "不能由父母以“法定代理人”身份代为起诉或代签" in blocked.reason


def test_phase2_fail_closed_gates_g0_through_g5():
    """Verify every Phase-2 scope & validation boundary fails closed."""
    today = datetime.date(2026, 12, 2)
    valid_increase = dict(
        claim_mode=CLAIM_MODE_INCREASE,
        plaintiff_capacity=CAPACITY_ADULT_HIGH_SCHOOL,
        divorce_registered=True,
        divorce_reg_date="2020-05-20",
        prior_instrument=PRIOR_INSTRUMENT_AGREEMENT,
        plaintiff_count=1,
        plaintiff_is_company=False,
        plaintiff_birth_date="2007-05-01",
        adult_hs_enrolled=True,
        adult_independent=False,
        prior_monthly_amount="1500",
        proposed_monthly_amount="2500",
        increase_grounds=(INCREASE_GROUND_LIVING,),
        increase_reason_detail="高中阶段实际必要教育生活费用上涨明显。",
        today=today,
    )
    assert evaluate_child_support_eligibility(**valid_increase).eligible is True

    invalid_cases = [
        {"claim_mode": None},
        {"plaintiff_capacity": None},
        {"plaintiff_capacity": CAPACITY_ADULT_OTHER},
        {"adult_hs_enrolled": None},
        {"adult_hs_enrolled": False},
        {"adult_independent": None},
        {"adult_independent": True},
        {"plaintiff_birth_date": "2010-01-01"},  # <18 paired with adult_high_school
        {
            "plaintiff_capacity": CAPACITY_MINOR,
            "plaintiff_birth_date": "2007-05-01",  # >=18 paired with minor
            "rep_name": "李某",
            "rep_relation": "母亲",
            "rep_qualification": "直接抚养",
            "rep_confirmed": True,
        },
        {"prior_instrument": None},
        {"prior_instrument": PRIOR_INSTRUMENT_UNCERTAIN},
        {"proposed_monthly_amount": "1500"},  # equal
        {"proposed_monthly_amount": "1200"},  # lower
        {"proposed_monthly_amount": "0"},
        {"increase_grounds": ()},
        {"increase_reason_detail": "   "},
    ]
    for overrides in invalid_cases:
        res = evaluate_child_support_eligibility(**{**valid_increase, **overrides})
        assert res.eligible is False and res.reason, overrides


def test_evidence_library_and_page_switch_between_modes_and_capacities(qapp):
    """Evidence suggestions add high-school proof for C3-B and switch arrears vs increase items."""
    inc_adult = EvidenceLibrary.get_default_evidence(
        "child_support",
        child_support_mode=CLAIM_MODE_INCREASE,
        child_support_adult_hs=True,
    )
    inc_adult_names = [name for name, _ in inc_adult]
    assert "高中及以下阶段学校在读证明/学生证/学籍证明" in inc_adult_names
    assert "教育、医疗及日常必要开支上涨凭证（发票/缴费单/病历等）" in inc_adult_names
    assert "法定代理人身份证件" not in inc_adult_names

    arr_minor = EvidenceLibrary.get_default_evidence(
        "child_support",
        child_support_mode=CLAIM_MODE_ARREARS,
        child_support_adult_hs=False,
    )
    arr_minor_names = [name for name, _ in arr_minor]
    assert "法定代理人身份证件" in arr_minor_names
    assert "高中及以下阶段学校在读证明/学生证/学籍证明" not in arr_minor_names

    wizard, _ = make_wizard()
    prepare_case(wizard, "child_support")
    page = wizard.child_support_claim_page
    page.set_claim_mode(CLAIM_MODE_INCREASE)
    page.set_plaintiff_capacity(CAPACITY_ADULT_HIGH_SCHOOL)
    wizard.evidence_page.initializePage()
    row_names = [
        wizard.evidence_page.table.item(r, 0).text()
        for r in range(wizard.evidence_page.table.rowCount())
    ]
    assert "高中及以下阶段学校在读证明/学生证/学籍证明" in row_names
    assert "法定代理人身份证件" not in row_names


def test_v13_adult_hs_increase_encrypted_draft_roundtrip(qapp, monkeypatch, tmp_path):
    """Encrypted DPAPI v13 draft roundtrip preserves C3-A/C3-B fields, checkboxes and route."""
    wizard, _, _ = _setup_adult_hs_wizard(
        monkeypatch, tmp_path, claim_mode=CLAIM_MODE_INCREASE
    )
    page = wizard.child_support_claim_page
    idx = page.prior_instrument_combo.findData(PRIOR_INSTRUMENT_COURT)
    page.prior_instrument_combo.setCurrentIndex(idx)
    page.prior_case_no.setText("(2020)京0105民初888号")
    page.increase_effective_date.setText("2026年2月1日")

    payload = capture_draft(wizard, "evidence")
    document = schema.validate_document(payload)
    assert document.schema_version == schema.SCHEMA_VERSION
    assert document.factual_flags["cs_claim_mode"] == CLAIM_MODE_INCREASE
    assert document.factual_flags["cs_plaintiff_capacity"] == CAPACITY_ADULT_HIGH_SCHOOL
    assert document.factual_flags["cs_adult_hs_enrolled"] is True
    assert document.factual_flags["cs_adult_independent"] is False
    assert document.factual_flags["cs_prior_instrument"] == PRIOR_INSTRUMENT_COURT

    draft_path = tmp_path / "child_support_phase2_v13.cfdraft"
    save_draft(str(draft_path), document)
    restored_doc = load_draft(str(draft_path))
    assert restored_doc == document

    restored_wizard, _ = make_wizard()
    restored_wizard.restart()
    result = apply_draft(restored_wizard, restored_doc)
    assert result.resume_page == "evidence"

    r_page = restored_wizard.child_support_claim_page
    assert r_page.get_claim_mode() == CLAIM_MODE_INCREASE
    assert r_page.get_plaintiff_capacity() == CAPACITY_ADULT_HIGH_SCHOOL
    assert r_page.get_adult_hs_enrolled() is True
    assert r_page.get_adult_independent() is False
    assert r_page.get_prior_instrument() == PRIOR_INSTRUMENT_COURT
    assert r_page.prior_case_no.text() == "(2020)京0105民初888号"
    assert r_page.prior_monthly_amount.text() == "1200"
    assert r_page.proposed_monthly_amount.text() == "2600"
    assert r_page.increase_effective_date.text() == "2026年2月1日"
    assert r_page.get_increase_grounds() == (
        INCREASE_GROUND_LIVING,
        INCREASE_GROUND_ILLNESS_SCHOOL,
    )
    assert r_page._increase_ground_checks[INCREASE_GROUND_LIVING].isChecked() is True
    assert r_page._increase_ground_checks[INCREASE_GROUND_ILLNESS_SCHOOL].isChecked() is True
    assert r_page._increase_ground_checks[INCREASE_GROUND_CUSTODIAN_COST].isChecked() is False
    assert r_page.rep_box.isVisible() is False
    assert r_page.isComplete() is True
