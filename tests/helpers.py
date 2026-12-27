# File: tests/helpers.py
# Purpose: Shared, fictional-data helpers for the test suite.
# Encoding: UTF-8
"""Helpers for building wizards and inspecting generated documents.

All sample data here is deliberately fictional (names like "原告甲（测试）",
"示例证件号-…") and must never be replaced with real litigant information.
"""

from pathlib import Path

CASE_INDEX = {
    "loan": 0,
    "contract": 1,
    "property": 2,
    "labor": 3,
    "divorce": 4,
    "rental": 5,
    "child_support": 6,
    "labor_service": 7,
}
CASE_TYPES = tuple(CASE_INDEX)

CASE_LABELS = {
    "loan": "民间借贷纠纷",
    "contract": "买卖合同纠纷",
    "property": "物业服务合同纠纷",
    "labor": "劳动报酬/工资追索",
    "divorce": "离婚纠纷",
    "rental": "租赁合同纠纷",
    "child_support": "抚养费纠纷",
    "labor_service": "劳务合同纠纷",
}


def make_wizard(case_type="loan"):
    """Create a wired fictional fixture with an explicit initial case.

    Pass case_type=None to exercise the real fresh, unselected onboarding.
    Historical fixture callers used the loan route before choosing another.
    """
    from views.main_window import LawsuitWizard
    from presenters.main_presenter import MainPresenter

    wizard = LawsuitWizard()
    presenter = MainPresenter(wizard)
    if case_type is not None:
        select_case(wizard, case_type)
    return wizard, presenter


def set_labor_non_final_award(page):
    """Record a completed arbitration with a received non-final award.

    The labour complaint gate requires a procedurally eligible classification
    AND an explicitly confirmed employee plaintiff (the wage template is
    employee-only); the non-final-award state is the ordinary
    post-arbitration path and needs the commission and the document date.
    """
    from utils.labor_security import PROCEDURE_NON_FINAL_AWARD, ROLE_EMPLOYEE

    index = page.procedure_combo.findData(PROCEDURE_NON_FINAL_AWARD)
    page.procedure_combo.setCurrentIndex(index)
    page._role_buttons[ROLE_EMPLOYEE].setChecked(True)
    page.arb_commission.setText("示例劳动人事争议仲裁委员会")
    page.arb_receipt_date.setText("2024-06-01")


# Backwards-compatible alias for older local scripts; new tests should call the
# named helper above so the fixture intent stays explicit.
set_labor_arbitrated = set_labor_non_final_award


def select_case(wizard, case_type):
    wizard.case_selection_page.case_combo.setCurrentIndex(CASE_INDEX[case_type])
    assert wizard.field("case_type") == case_type
    return case_type


def _set_party(widget, spec):
    widget["name"].setText(spec.get("name", ""))
    widget["id"].setText(spec.get("id_number", ""))
    widget["addr"].setText(spec.get("address", ""))
    widget["phone"].setText(spec.get("phone", ""))
    widget["is_company"].setChecked(spec.get("is_company", False))
    widget["credit_code"].setText(spec.get("credit_code", ""))
    widget["legal_rep"].setText(spec.get("legal_rep", ""))
    widget["gender"].setCurrentText(spec.get("gender", ""))
    widget["birth"].setText(spec.get("birth_date", ""))
    widget["ethnicity"].setCurrentText(spec.get("ethnicity", ""))
    widget["ethnicity_other"].setText(spec.get("ethnicity_other", ""))
    widget["occupation"].setText(spec.get("occupation", ""))
    source_index = widget["service_address_source"].findData(
        spec.get("service_address_source", "unconfirmed")
    )
    widget["service_address_source"].setCurrentIndex(
        source_index if source_index >= 0 else 0
    )


def _set_party_list(page, kind, specs):
    widgets = page.plaintiff_widgets if kind == 0 else page.defendant_widgets
    for i, spec in enumerate(specs):
        if i >= len(widgets):
            page.add_party_ui(kind)
        _set_party(widgets[i], spec)


DEFAULT_PLAINTIFFS = [
    {
        "name": "原告甲（测试）",
        "id_number": "示例证件号-原告甲",
        "address": "北京市示例区示例路1号",
        "phone": "13800000000",
    }
]
DEFAULT_DEFENDANTS = [
    {
        "name": "被告乙（测试）",
        "id_number": "示例证件号-被告乙",
        "address": "上海市示例区示例街2号",
        "phone": "13900000000",
    }
]


def set_parties(wizard, plaintiffs=None, defendants=None):
    """(Re)populate the party page with the given fictional parties."""
    page = wizard.party_page
    page.initializePage()
    _set_party_list(page, 0, plaintiffs if plaintiffs is not None else DEFAULT_PLAINTIFFS)
    _set_party_list(page, 1, defendants if defendants is not None else DEFAULT_DEFENDANTS)


def fill_case_facts(wizard, case_type, confirm_flags=True):
    """Fill the case-specific "facts and reasons" page.

    ``confirm_flags=False`` leaves the tri-state factual controls (delivery,
    receipt, IOU) untouched so a test can exercise the *unknown* state.
    """
    if case_type == "loan":
        p = wizard.loan_claim_page
        p.repayment_no.setChecked(True)
        p.loan_date.setText("2023年1月1日")
        p.loan_reason.setText("资金周转")
        p.principal.setText("50000")
        p.payment_method.setText("银行转账")
        p.rate.setText("14.6")
        p.start_date.setText("2023-05-01")
        if confirm_flags:
            p.iou_yes.setChecked(True)
        p.demand_date.setText("2023年10月")
        p.demand_method.setText("微信及电话")
        p.court_name.setText("上海市徐汇区人民法院")
    elif case_type == "contract":
        p = wizard.contract_claim_page
        p.set_contract_role("seller")
        p.contract_date.setText("2023年1月1日")
        p.contract_name.setText("产品购销合同")
        p.product_name.setText("10台测试电脑")
        p.total_amount.setText("50000")
        p.delivery_date.setText("2023年2月1日")
        if confirm_flags:
            p.del_yes.setChecked(True)
            p.sign_yes.setChecked(True)
        p.unpaid_amount.setText("30000")
        p.penalty_amount.setText("5000")
        p.overdue_start.setText("2023-03-01")
        p.overdue_end.setText("")
        p.lpr_value.setText("3.45")
        p.lpr_multiple.setText("4")
        p.court_name.setText("上海市徐汇区人民法院")
    elif case_type == "property":
        p = wizard.property_claim_page
        p.property_addr.setText("示例小区3栋1201室")
        p.house_area.setText("115.5")
        p.fee_rate.setText("2.8")
        p.period_start.setText("2024-01-01")
        p.period_end.setText("2025-12-31")
        p.late_fee_logic.setText("按合同约定计算")
        p.demand_record.setPlainText("2025年6月多次张贴催缴通知并发送短信。")
        p.total_input.setText("")
        p.court_name.setText("上海市徐汇区人民法院")
        p.update_calc()
    elif case_type == "labor":
        p = wizard.labor_claim_page
        set_labor_arbitrated(p)
        p.emp_join_date.setText("2023-01-15")
        p.job_title.setText("测试工程师")
        p.monthly_salary.setText("8000")
        p.unpaid_months.setText("2023年12月至2024年2月")
        p.emp_term_date.setText("2024-03-20")
        p.overtime_hours.setText("40")
        p.overtime_pay.setText("3500")
        p.no_contract_no.setChecked(True)
        p.social_sec_info.setText("未按实际工资基数缴纳")
        p.court_name.setText("北京市朝阳区人民法院")
    elif case_type == "divorce":
        p = wizard.divorce_claim_page
        p.marriage_date.setText("2018-05-20")
        p.child_name.setText("测试子女")
        p.child_birthday.setText("2020-01-01")
        p.custody_preference.setText("由原告抚养")
        p.support_monthly.setText("3000")
        p.divorce_reason.setText("感情不和")
        p.separation_start_date.setText("2022-01-01")
        p.asset_description.setText("房产归原告，车辆归被告")
        p.court_name.setText("北京市朝阳区人民法院")
    elif case_type == "rental":
        p = wizard.rental_claim_page
        p.set_rental_role("lessor")
        p.property_address.setText("示例市示例区示例路5号602室")
        p.contract_date.setText("2023-01-01")
        p.lease_start.setText("2023-01-01")
        p.lease_end.setText("2024-12-31")
        p.monthly_rent.setText("3000")
        p.payment_cycle.setText("按月支付")
        p.arrears_start.setText("2024-01-01")
        p.arrears_end.setText("2024-03-31")
        p.arrears_amount.setText("9000")
        p.late_fee.setText("500")
        p.payment_status_combo.setCurrentIndex(
            p.payment_status_combo.findData("unpaid")
        )
        p.demand_record.setPlainText("2024年4月通过微信和短信催缴。")
        status_index = p.lease_status_combo.findData("request_termination")
        p.lease_status_combo.setCurrentIndex(status_index)
        p.returned_no.setChecked(True)
        p.court_name.setText("上海市徐汇区人民法院")
    elif case_type == "child_support":
        from utils.child_support_security import (
            CAPACITY_MINOR,
            CLAIM_MODE_ARREARS,
            ENFORCEMENT_DIVORCE_AGREEMENT,
        )

        if wizard.party_page.plaintiff_widgets and not wizard.party_page.plaintiff_widgets[0]["birth"].text().strip():
            wizard.party_page.plaintiff_widgets[0]["birth"].setText("2019-06-01")
        p = wizard.child_support_claim_page
        p.set_claim_mode(CLAIM_MODE_ARREARS)
        p.set_plaintiff_capacity(CAPACITY_MINOR)
        p.divorce_reg_yes.setChecked(True)
        p.divorce_reg_date.setText("2023-10-15")
        p.agreement_date.setText("2023-10-15")
        p.enforcement_basis_combo.setCurrentIndex(
            p.enforcement_basis_combo.findData(ENFORCEMENT_DIVORCE_AGREEMENT)
        )
        p.set_statutory_rep_data([
            {
                "name": "法定代理人（测试）",
                "relation": "母亲",
                "qualification_basis": "离婚协议约定由其直接抚养",
                "id_number": "示例证件号-法定代理人",
                "phone": "13700000000",
                "address": "北京市示例区示例路1号",
                "service_address_source": "party_confirmed",
                "confirmed": True,
            }
        ])
        p.agreed_payment_rule.setPlainText("被告每月20日前支付抚养费人民币2000元，至子女年满18周岁止。")
        p.arrears_period.setText("2024年1月至2025年10月")
        p.confirmed_balance.setText("44000")
        p.demand_record.setPlainText("2025年3月多次微信催要未果。")
        p.court_name.setText("北京市朝阳区人民法院")
    elif case_type == "labor_service":
        p = wizard.labor_service_claim_page
        p.not_labor_yes.setChecked(True)
        p.no_injury_yes.setChecked(True)
        p.no_construction_yes.setChecked(True)
        p.work_content.setText("室内木工清工")
        p.work_location.setText("北京市示例区示例路9号")
        p.work_period.setText("2025年3月1日至2025年4月30日")
        p.pay_standard.setText("每日350元，按工期结算")
        p.agreed_total.setText("10500")
        p.unpaid_amount.setText("10500")
        p.settlement_yes.setChecked(True)
        p.settlement_date.setText("2025-05-02")
        p.partial_no.setChecked(True)
        p.court_name.setText("北京市朝阳区人民法院")
    return case_type


def prepare_case(wizard, case_type, plaintiffs=None, defendants=None, with_evidence=True,
                 confirm_flags=True):
    """Select a case, fill parties and facts, and load default evidence."""
    select_case(wizard, case_type)
    set_parties(wizard, plaintiffs=plaintiffs, defendants=defendants)
    fill_case_facts(wizard, case_type, confirm_flags=confirm_flags)
    if with_evidence:
        wizard.evidence_page.initializePage()
    return wizard


def fill_minimal_case(wizard, case_type, plaintiffs=None, defendants=None):
    """Select a case and fill only the required fields with fictional data.

    Optional factual fields are deliberately left empty so a test can prove that
    their absence does not produce an invented factual assertion.
    """
    select_case(wizard, case_type)
    set_parties(wizard, plaintiffs=plaintiffs, defendants=defendants)

    if case_type == "loan":
        p = wizard.loan_claim_page
        p.repayment_no.setChecked(True)
        p.loan_date.setText("2023年1月1日")
        p.loan_reason.setText("资金周转")
        p.principal.setText("10000")
        p.payment_method.setText("银行转账")
        p.demand_date.setText("2023年10月")
        p.demand_method.setText("微信")
        p.court_name.setText("示例人民法院")
    elif case_type == "contract":
        p = wizard.contract_claim_page
        p.set_contract_role("seller")
        p.contract_date.setText("2023年1月1日")
        p.contract_name.setText("示例合同")
        p.product_name.setText("示例货物")
        p.total_amount.setText("10000")
        p.delivery_date.setText("2023年2月1日")
        p.unpaid_amount.setText("8000")
        p.court_name.setText("示例人民法院")
    elif case_type == "property":
        p = wizard.property_claim_page
        p.property_addr.setText("示例小区1栋101室")
        p.house_area.setText("100")
        p.fee_rate.setText("2.0")
        p.period_start.setText("2024-01-01")
        p.period_end.setText("2024-12-31")
        p.court_name.setText("示例人民法院")
    elif case_type == "labor":
        p = wizard.labor_claim_page
        set_labor_arbitrated(p)
        p.emp_join_date.setText("2023-01-15")
        p.job_title.setText("示例岗位")
        p.monthly_salary.setText("6000")
        p.unpaid_months.setText("2023年12月")
        p.emp_term_date.setText("2024-03-20")
        p.court_name.setText("示例人民法院")
    elif case_type == "divorce":
        p = wizard.divorce_claim_page
        p.marriage_date.setText("2018-05-20")
        p.child_name.setText("示例子女")
        p.child_birthday.setText("2020-01-01")
        p.support_monthly.setText("2000")
        p.court_name.setText("示例人民法院")
    elif case_type == "rental":
        p = wizard.rental_claim_page
        p.set_rental_role("lessor")
        p.property_address.setText("示例市示例区示例路5号602室")
        p.contract_date.setText("2023-01-01")
        p.lease_start.setText("2023-01-01")
        p.lease_end.setText("2024-12-31")
        p.monthly_rent.setText("3000")
        p.payment_cycle.setText("按月支付")
        p.arrears_start.setText("2024-01-01")
        p.arrears_end.setText("2024-03-31")
        p.arrears_amount.setText("9000")
        p.payment_status_combo.setCurrentIndex(
            p.payment_status_combo.findData("unknown")
        )
        status_index = p.lease_status_combo.findData("active")
        p.lease_status_combo.setCurrentIndex(status_index)
        p.court_name.setText("示例人民法院")
    elif case_type == "child_support":
        from utils.child_support_security import (
            CAPACITY_MINOR,
            CLAIM_MODE_ARREARS,
            ENFORCEMENT_DIVORCE_AGREEMENT,
        )

        if wizard.party_page.plaintiff_widgets and not wizard.party_page.plaintiff_widgets[0]["birth"].text().strip():
            wizard.party_page.plaintiff_widgets[0]["birth"].setText("2019-06-01")
        p = wizard.child_support_claim_page
        p.set_claim_mode(CLAIM_MODE_ARREARS)
        p.set_plaintiff_capacity(CAPACITY_MINOR)
        p.divorce_reg_yes.setChecked(True)
        p.divorce_reg_date.setText("2023-10-15")
        p.enforcement_basis_combo.setCurrentIndex(
            p.enforcement_basis_combo.findData(ENFORCEMENT_DIVORCE_AGREEMENT)
        )
        p.set_statutory_rep_data([
            {
                "name": "法定代理人（测试）",
                "relation": "母亲",
                "qualification_basis": "离婚协议约定由其直接抚养",
                "confirmed": True,
            }
        ])
        p.agreed_payment_rule.setPlainText("每月支付抚养费2000元。")
        p.arrears_period.setText("2024年1月至2024年6月")
        p.confirmed_balance.setText("12000")
        p.court_name.setText("示例人民法院")
    elif case_type == "labor_service":
        p = wizard.labor_service_claim_page
        p.not_labor_yes.setChecked(True)
        p.no_injury_yes.setChecked(True)
        p.no_construction_yes.setChecked(True)
        p.work_content.setText("仓库装卸")
        p.work_period.setText("2025年3月")
        p.pay_standard.setText("按日计酬300元")
        p.unpaid_amount.setText("6000")
        p.settlement_no.setChecked(True)
        p.partial_no.setChecked(True)
        p.court_name.setText("示例人民法院")
    return wizard


def navigate_to_export(wizard):
    """Navigate a prepared wizard to the export page and return its Finish button.

    The wizard is restarted and advanced with real ``next()`` navigation so the
    test exercises the same page transitions the user triggers by clicking
    "Next".
    """
    from PySide6.QtWidgets import QWizard

    wizard.restart()
    wizard.next()  # welcome -> case selection
    wizard.next()  # case selection -> party
    wizard.next()  # party -> claim
    wizard.next()  # claim -> evidence
    wizard.next()  # evidence -> export
    assert wizard.currentId() == wizard.PAGE_EXPORT
    return wizard.button(QWizard.FinishButton)


def docx_all_text(path):
    """Return every paragraph and table cell of a .docx as one string."""
    from docx import Document

    document = Document(str(path))
    parts = [p.text for p in document.paragraphs]
    for table in document.tables:
        for row in table.rows:
            for cell in row.cells:
                parts.append(cell.text)
    return "\n".join(parts)


def verify_docx_package(path):
    """Raise ``AssertionError`` unless *path* is a valid .docx package."""
    import zipfile

    path = Path(path)
    assert path.exists(), f"missing document: {path}"
    assert zipfile.is_zipfile(path), f"not a zip/docx package: {path}"
    with zipfile.ZipFile(path) as archive:
        assert "word/document.xml" in archive.namelist(), f"missing document.xml: {path}"
        assert archive.testzip() is None, f"corrupt docx package: {path}"
    return True
