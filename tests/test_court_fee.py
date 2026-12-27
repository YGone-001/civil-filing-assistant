# File: tests/test_court_fee.py
# Purpose: Unit and Qt integration tests for read-only court fee estimation hints.
# Encoding: UTF-8
"""Tests for :mod:`models.court_fee` and ExportPage's read-only fee card.

All case data is strictly fictional.
"""

from decimal import Decimal
import json

from docx import Document
from PySide6.QtWidgets import QScrollArea
import pytest

from drafts.schema import SCHEMA_VERSION
from helpers import (
    CASE_TYPES,
    fill_case_facts,
    make_wizard,
    navigate_to_export,
    prepare_case,
    select_case,
    set_parties,
)
from models.calculations import CalculationError, MAX_MONETARY_OPERAND
from models.case_model import (
    ChildSupportCaseModel,
    ContractCaseModel,
    DivorceCaseModel,
    LaborCaseModel,
    LoanCaseModel,
    PartyInfo,
    PropertyCaseModel,
    RentalCaseModel,
)
from models.constants import (
    BUYER_CLAIM_DELIVERY,
    BUYER_CLAIM_PENALTY,
    BUYER_CLAIM_PRICE_REDUCTION,
    BUYER_CLAIM_REFUND,
    BUYER_CLAIM_RETURN_GOODS,
    BUYER_CLAIM_TERMINATION,
    CLAIM_MODE_ARREARS,
    CLAIM_MODE_INCREASE,
    CONTRACT_ROLE_BUYER,
    LESSEE_CLAIM_DELIVERY,
    LESSEE_CLAIM_DEPOSIT,
    LESSEE_CLAIM_PREPAID,
    PROCEDURE_NON_FINAL_AWARD,
    PROCEDURE_NOT_APPLIED,
    RENTAL_ROLE_LESSEE,
    ROLE_EMPLOYEE,
)
from models.court_fee import (
    COURT_FEE_DISCLAIMER,
    build_court_fee_hint,
    estimate_property_case_fee,
)
from utils.doc_generator import DocumentGenerator
from views.draft_io import capture_draft, has_meaningful_session


@pytest.mark.parametrize("by_product", [True, False])
def test_large_aggregate_preserves_base_without_breaking_estimates_or_preservation(by_product):
    from models.preservation import extract_known_monetary_base

    if by_product:
        model = PropertyCaseModel()
        model.house_area = str(MAX_MONETARY_OPERAND)
        model.fee_rate = "2"
        model.period_start, model.period_end = "2024-02-01", "2024-02-29"
    else:
        model = ContractCaseModel()
        model.unpaid_amount = model.penalty_amount = str(MAX_MONETARY_OPERAND)
    hint = build_court_fee_hint(model)
    assert hint.mode == "property_uncomputed"
    assert hint.base_amount == MAX_MONETARY_OPERAND * 2
    assert hint.ordinary_fee is None and hint.simplified_fee is None
    assert "超出" in hint.summary_text
    assert extract_known_monetary_base(model) == (hint.base_amount, True, "")


@pytest.mark.parametrize(
    "amount,expected_ordinary,expected_simplified",
    [
        ("0.01", Decimal("50.00"), Decimal("25.00")),
        ("5000", Decimal("50.00"), Decimal("25.00")),
        ("10000", Decimal("50.00"), Decimal("25.00")),
        ("10000.01", Decimal("50.00"), Decimal("25.00")),
        ("50000", Decimal("1050.00"), Decimal("525.00")),
        ("100000", Decimal("2300.00"), Decimal("1150.00")),
        ("100000.01", Decimal("2300.00"), Decimal("1150.00")),
        ("200000", Decimal("4300.00"), Decimal("2150.00")),
        ("250000", Decimal("5050.00"), Decimal("2525.00")),
        ("500000", Decimal("8800.00"), Decimal("4400.00")),
        ("1000000", Decimal("13800.00"), Decimal("6900.00")),
        ("2000000", Decimal("22800.00"), Decimal("11400.00")),
        ("5000000", Decimal("46800.00"), Decimal("23400.00")),
        ("10000000", Decimal("81800.00"), Decimal("40900.00")),
        ("20000000", Decimal("141800.00"), Decimal("70900.00")),
        ("25000000", Decimal("166800.00"), Decimal("83400.00")),
    ],
)
def test_estimate_property_case_fee_brackets(amount, expected_ordinary, expected_simplified):
    result = estimate_property_case_fee(amount)
    assert result.ordinary_fee == expected_ordinary
    assert result.simplified_fee == expected_simplified


@pytest.mark.parametrize(
    "bad_value",
    [None, "", "   ", "0", "-100", "abc", "NaN", "Infinity", True, False, Decimal("9999999999999.00")],
)
def test_estimate_property_case_fee_rejects_invalid_amounts(bad_value):
    with pytest.raises(CalculationError):
        estimate_property_case_fee(bad_value)


def test_build_court_fee_hint_labor_divorce_and_child_support_differentiation():
    # Labor: pre-arbitration is 0 yuan; post-arbitration litigation is 10 / 5 yuan
    labor_pre = LaborCaseModel()
    labor_pre.labor_procedure = PROCEDURE_NOT_APPLIED
    labor_pre.labor_role = ROLE_EMPLOYEE
    labor_pre.monthly_salary = "12000"
    labor_pre.unpaid_months = "2024年1月至2024年6月"
    hint_pre = build_court_fee_hint(labor_pre)
    assert hint_pre.mode == "free_arbitration"
    assert hint_pre.ordinary_fee == Decimal("0.00")
    assert hint_pre.simplified_fee == Decimal("0.00")
    assert hint_pre.allow_custom_trial is False
    assert "劳动争议仲裁不收费" in hint_pre.summary_text

    labor_suit = LaborCaseModel()
    labor_suit.labor_procedure = PROCEDURE_NON_FINAL_AWARD
    labor_suit.labor_role = ROLE_EMPLOYEE
    labor_suit.monthly_salary = "12000"
    labor_suit.unpaid_months = "2024年1月至2024年6月"
    hint_suit = build_court_fee_hint(labor_suit)
    assert hint_suit.mode == "fixed_labor"
    assert hint_suit.ordinary_fee == Decimal("10.00")
    assert hint_suit.simplified_fee == Decimal("5.00")
    assert hint_suit.allow_custom_trial is False
    assert "10.00" in hint_suit.summary_text

    # Divorce
    divorce = DivorceCaseModel()
    divorce.asset_description = "共同房产一处（测试）"
    divorce.support_monthly = "2000"
    hint_divorce = build_court_fee_hint(divorce)
    assert hint_divorce.mode == "divorce_rule"
    assert "50 元至 300 元" in hint_divorce.summary_text
    assert "20 万元" in hint_divorce.summary_text
    assert len(hint_divorce.excluded_notes) == 2

    # Child support: arrears uses progressive table; increase_standard uses periodic rule
    cs_arrears = ChildSupportCaseModel()
    cs_arrears.claim_mode = CLAIM_MODE_ARREARS
    cs_arrears.confirmed_balance = "50000"
    hint_arrears = build_court_fee_hint(cs_arrears)
    assert hint_arrears.mode == "property_progressive"
    assert hint_arrears.ordinary_fee == Decimal("1050.00")
    assert hint_arrears.simplified_fee == Decimal("525.00")
    assert "司法救助" in hint_arrears.summary_text

    cs_increase = ChildSupportCaseModel()
    cs_increase.claim_mode = CLAIM_MODE_INCREASE
    cs_increase.proposed_monthly_amount = "3000"
    hint_increase = build_court_fee_hint(cs_increase)
    assert hint_increase.mode == "periodic_rule"
    assert "不按剩余年限" in hint_increase.summary_text


def test_build_court_fee_hint_property_cases_and_non_mutation():
    # Loan: unpaid uses principal, repaid uses remaining_principal
    loan = LoanCaseModel()
    loan.principal_amount = "100000"
    loan.has_repayment = False
    loan.interest_rate = "3.45"
    loan.extra_claims = ["补充主张律师费 5000 元"]
    hint_unpaid = build_court_fee_hint(loan)
    assert hint_unpaid.base_amount == Decimal("100000")
    assert hint_unpaid.ordinary_fee == Decimal("2300.00")
    assert len(hint_unpaid.excluded_notes) == 2

    loan.has_repayment = True
    loan.remaining_principal = "50000"
    hint_repaid = build_court_fee_hint(loan)
    assert hint_repaid.base_amount == Decimal("50000")
    assert hint_repaid.ordinary_fee == Decimal("1050.00")

    # Contract buyer vs seller
    buyer = ContractCaseModel()
    buyer.contract_role = CONTRACT_ROLE_BUYER
    buyer.buyer_claims = (BUYER_CLAIM_TERMINATION, BUYER_CLAIM_RETURN_GOODS, BUYER_CLAIM_REFUND, BUYER_CLAIM_PENALTY)
    buyer.buyer_refund_amount = "80000"
    buyer.buyer_penalty_amount = "20000"
    buyer.buyer_price_reduction_amount = "999999"  # ignored because not selected
    hint_buyer = build_court_fee_hint(buyer)
    assert hint_buyer.base_amount == Decimal("100000.00")
    assert hint_buyer.ordinary_fee == Decimal("2300.00")
    assert any("返还瑕疵货物" in n for n in hint_buyer.excluded_notes)

    delivery_only = ContractCaseModel()
    delivery_only.contract_role = CONTRACT_ROLE_BUYER
    delivery_only.buyer_claims = (BUYER_CLAIM_DELIVERY,)
    assert build_court_fee_hint(delivery_only).mode == "property_uncomputed"

    # Rental lessee vs lessor
    lessee = RentalCaseModel()
    lessee.rental_role = RENTAL_ROLE_LESSEE
    lessee.lessee_claims = (LESSEE_CLAIM_DEPOSIT, LESSEE_CLAIM_PREPAID)
    lessee.deposit_refund_amount = "6000"
    lessee.prepaid_refund_amount = "4000"
    hint_lessee = build_court_fee_hint(lessee)
    assert hint_lessee.base_amount == Decimal("10000.00")
    assert hint_lessee.ordinary_fee == Decimal("50.00")

    # Property: reads computed total WITHOUT mutating total_principal
    prop = PropertyCaseModel()
    prop.house_area = "100"
    prop.fee_rate = "2.50"
    prop.period_start = "2024-01-01"
    prop.period_end = "2024-12-31"
    prop.total_principal = ""
    hint_prop = build_court_fee_hint(prop)
    assert hint_prop.base_amount == Decimal("3000.00")
    assert hint_prop.ordinary_fee == Decimal("50.00")
    assert prop.total_principal == ""


@pytest.mark.parametrize("case_type", CASE_TYPES)
def test_export_page_displays_court_fee_hint_without_overflow_or_draft_leak(qapp, tmp_path, case_type):
    wizard, _ = make_wizard()
    wizard.resize(wizard.minimumSize())
    wizard.show()
    prepare_case(wizard, case_type)
    navigate_to_export(wizard)
    qapp.processEvents()

    page = wizard.export_page
    assert page.court_fee_group.title() == "诉讼费参考（只读，不写入文书）"
    assert page.court_fee_label.text() != ""
    assert page.court_fee_disclaimer.text() == COURT_FEE_DISCLAIMER

    for area in page.findChildren(QScrollArea):
        assert area.horizontalScrollBar().maximum() == 0, case_type

    # Typing into custom trial box updates live display without polluting draft
    before_draft = json.dumps(capture_draft(wizard), sort_keys=True)
    if page.court_fee_trial_row.isVisible():
        page.court_fee_custom_input.setText("200000")
        qapp.processEvents()
        assert "4300.00" in page.court_fee_custom_result.text()
        assert "2150.00" in page.court_fee_custom_result.text()
        page.court_fee_custom_input.setText("-5")
        qapp.processEvents()
        assert "有效金额数字" in page.court_fee_custom_result.text()
    after_draft = json.dumps(capture_draft(wizard), sort_keys=True)
    assert before_draft == after_draft
    assert capture_draft(wizard)["schema_version"] == SCHEMA_VERSION


def test_export_page_labor_pre_arbitration_and_docx_unmodified(qapp, tmp_path):
    wizard, _ = make_wizard()
    select_case(wizard, "labor")
    set_parties(wizard)
    p = wizard.labor_claim_page
    index = p.procedure_combo.findData(PROCEDURE_NOT_APPLIED)
    p.procedure_combo.setCurrentIndex(index)
    p._role_buttons[ROLE_EMPLOYEE].setChecked(True)
    p.emp_join_date.setText("2023年1月1日")
    p.job_title.setText("测试岗位")
    p.monthly_salary.setText("10000")
    p.unpaid_months.setText("2024年1月至2024年3月")
    p.arb_commission.setText("示例仲裁委员会")
    navigate_to_export(wizard)
    qapp.processEvents()

    page = wizard.export_page
    assert "劳动争议仲裁不收费" in page.court_fee_label.text()
    assert page.court_fee_trial_row.isVisible() is False

    # Export DOCX on a fresh loan case and verify read-only court fee disclaimer never appears
    loan_wizard, _ = make_wizard()
    assert has_meaningful_session(loan_wizard) is False
    prepare_case(loan_wizard, "loan")
    navigate_to_export(loan_wizard)
    loan_wizard.export_page.court_fee_custom_input.setText("500000")
    from presenters.model_builder import build_case_model

    model = build_case_model(loan_wizard)
    out_docx = tmp_path / "loan_no_fee_leak.docx"
    DocumentGenerator().export_complaint(model, str(out_docx))
    doc_text = "\n".join(par.text for par in Document(str(out_docx)).paragraphs)
    assert "诉讼费参考" not in doc_text
    assert "简易程序减半参考" not in doc_text
    assert "8800.00" not in doc_text
