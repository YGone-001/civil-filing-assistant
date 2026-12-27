"""Regression coverage for optional parties, rental obligations and empty evidence."""

from docx import Document
import pytest
from PySide6.QtWidgets import QWizard

from drafts.schema import from_json_bytes, to_json_bytes, validate_document
from helpers import CASE_TYPES, fill_case_facts, make_wizard, select_case, set_parties
from presenters.model_builder import build_case_model
from utils.doc_generator import DocumentGenerator
from utils.document_preview import build_arbitration_text, build_complaint_text
from views.draft_io import apply_draft, capture_draft


@pytest.mark.parametrize("case_type", CASE_TYPES)
def test_civil_wizard_and_documents_include_ordered_third_parties(qapp, tmp_path, case_type):
    wizard, _ = make_wizard()
    wizard.show()
    next_button = wizard.button(QWizard.NextButton)
    next_button.click()
    select_case(wizard, case_type)
    next_button.click()
    assert wizard.currentId() == wizard.PAGE_PARTY
    set_parties(wizard)
    page = wizard.party_page
    for name in ("第三人甲（虚构）", "测试第三人乙公司"):
        page.add_third_btn.click()
        page.third_party_widgets[-1]["name"].setText(name)
    individual, company = page.third_party_widgets
    individual["id_type"].setText("护照")
    individual["id"].setText("虚构护照编号-仅作测试")
    individual["workplace"].setText("虚构工作单位")
    individual["position"].setText("虚构职务")
    individual["habitual_residence"].setText("虚构经常居住地")
    company["is_company"].setChecked(True)
    company["registered_address"].setText("虚构登记注册地")
    company["organization_type"].setText("虚构单位类型")
    company["workplace"].setText("切换前的虚构个人字段")
    page.set_agent_data({"name": "代理人（虚构）", "authority": "代收文书（测试）"})

    next_button.click()
    fill_case_facts(wizard, case_type)
    next_button.click()
    assert wizard.currentId() == wizard.PAGE_EVIDENCE
    next_button.click()
    assert wizard.currentId() == wizard.PAGE_EXPORT
    model = build_case_model(wizard)
    preview = build_complaint_text(model)
    assert "第三人1：第三人甲（虚构）" in preview
    assert "第三人2：测试第三人乙公司" in preview
    assert "代理权限：代收文书（测试）" in preview
    assert "证件号码：虚构护照编号-仅作测试" in preview
    assert "职务：虚构职务" in preview
    assert "登记注册地：虚构登记注册地" in preview
    assert "切换前的虚构个人字段" not in preview
    complaint_path = tmp_path / "complaint.docx"
    address_path = tmp_path / "address.docx"
    generator = DocumentGenerator()
    generator.export_complaint(model, complaint_path)
    generator.export_address_form(model, address_path)
    assert any("第三人2：测试第三人乙公司" in p.text for p in Document(complaint_path).paragraphs)
    assert [table.cell(0, 1).text for table in Document(address_path).tables] == [
        "原告", "被告", "第三人1", "第三人2",
    ]
    if case_type == "labor":
        assert "第三人甲（虚构）" not in build_arbitration_text(model)
        arbitration_path = tmp_path / "arbitration.docx"
        generator.export_arbitration_application(model, arbitration_path)
        assert all("第三人甲（虚构）" not in p.text for p in Document(arbitration_path).paragraphs)
    wizard.hide()


def test_rental_obligations_restore_and_follow_the_card_after_deletion(qapp):
    wizard, _ = make_wizard()
    select_case(wizard, "rental")
    set_parties(wizard, defendants=[
        {"name": "第一被告（虚构）"},
        {"name": "第二被告（虚构）"},
        {"name": "第三被告（虚构）"},
    ])
    page = wizard.rental_claim_page
    fill_case_facts(wizard, "rental")
    page.restore_obligation_rows([
        {"capacity": "承租人", "duty": "支付租金", "scope": "", "rent_share": amount}
        for amount in ("1000", "2000", "3000")
    ])
    page.defendant_obligations.setPlainText("补充事实（测试）")
    page.arrears_amount.setText("6000")
    assert "与欠租总额一致" in page._obligation_total.text()
    wizard.party_page.add_party_ui(2)
    third_party = wizard.party_page.third_party_widgets[0]
    third_party["name"].setText("第三人（虚构）")
    third_party["workplace"].setText("工作单位（虚构）")
    wizard.party_page.set_agent_data({"name": "代理人（虚构）", "authority": "核对材料（测试）"})

    captured = validate_document(capture_draft(wizard, resume_page="party"))
    restored_document = from_json_bytes(to_json_bytes(captured))
    restored, _ = make_wizard()
    apply_draft(restored, restored_document)
    assert restored.party_page.third_party_widgets[0]["workplace"].text() == "工作单位（虚构）"
    assert restored.party_page.get_agent_data()["authority"] == "核对材料（测试）"
    restored.party_page.remove_party_ui(1, 0)

    page = restored.rental_claim_page
    assert [row["rent_share"] for row in page.get_obligation_rows()] == ["2000", "3000"]
    assert "与欠租总额不一致" in page._obligation_total.text()
    assert not page._conditional_issue()[0]
    preview = build_complaint_text(build_case_model(restored))
    assert "第二被告（虚构）（签约身份：承租人" in preview
    assert "第一被告（虚构）" not in preview
    assert "补充说明：补充事实（测试）" in preview

    _, edits = page._obligation_rows[restored.party_page.defendant_widgets[0]["party_id"]]
    edits["rent_share"][1].setText("-7")
    assert "非负金额" in page._conditional_issue()[0]


def test_export_hint_follows_actual_evidence_confirmation(qapp):
    wizard, _ = make_wizard()
    select_case(wizard, "loan")
    wizard.evidence_page.initializePage()
    wizard.export_page.initializePage()
    assert "暂无可导出的证据" in wizard.export_page.evidence_hint.text()
    assert not build_case_model(wizard).evidences

    wizard.evidence_page.confirm_all_suggestions()
    wizard.export_page.initializePage()
    assert wizard.export_page.evidence_hint.isHidden()
    assert build_case_model(wizard).evidences
