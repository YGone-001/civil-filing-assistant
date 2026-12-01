# File: tests/test_rental_case.py
# Purpose: Rental-contract case model, page validation, draft and DOCX output.
# Encoding: UTF-8

from docx import Document

from drafts import schema
from helpers import make_wizard, prepare_case
from presenters.model_builder import build_case_model
from utils.doc_generator import DocumentGenerator
from utils.document_preview import build_complaint_html, build_complaint_text
from utils.evidence_library import EvidenceLibrary
from views.draft_io import apply_draft, capture_draft


def _set_status(page, value):
    page.lease_status_combo.setCurrentIndex(page.lease_status_combo.findData(value))
    page._refresh_conditional()


def _set_payment_status(page, value):
    page.payment_status_combo.setCurrentIndex(
        page.payment_status_combo.findData(value)
    )
    page._refresh_conditional()


def test_rental_contract_status_is_required_for_completion(qapp):
    wizard, _ = make_wizard()
    prepare_case(wizard, "rental")
    page = wizard.rental_claim_page

    page.lease_status_combo.setCurrentIndex(0)
    page.payment_status_combo.setCurrentIndex(0)
    page._refresh_conditional()
    assert page.isComplete() is False

    _set_status(page, "active")
    assert page.isComplete() is False
    assert "租金支付情况" in page.cond_hint.text()

    _set_payment_status(page, "unknown")
    assert page.isComplete() is True


def test_terminated_rental_requires_a_termination_date(qapp):
    wizard, _ = make_wizard()
    prepare_case(wizard, "rental")
    page = wizard.rental_claim_page

    _set_status(page, "terminated")
    page.termination_date.setText("")
    page._refresh_conditional()
    assert page.isComplete() is False
    assert "解除日期" in page.cond_hint.text()

    page.termination_date.setText("2024-04-01")
    page._refresh_conditional()
    assert page.isComplete() is True


def test_rental_date_order_is_blocked(qapp):
    wizard, _ = make_wizard()
    prepare_case(wizard, "rental")
    page = wizard.rental_claim_page

    page.arrears_end.setText("2023-12-31")
    page._refresh_conditional()
    assert page.isComplete() is False
    assert "早于" in page.cond_hint.text()

    page.arrears_end.setText("2024-03-31")
    page._refresh_conditional()
    assert page.isComplete() is True


def test_active_rental_has_no_termination_or_return_claims(qapp):
    wizard, _ = make_wizard()
    prepare_case(wizard, "rental")
    page = wizard.rental_claim_page
    _set_status(page, "active")

    model = build_case_model(wizard)
    claims = model.all_claims()
    facts = model.all_facts()

    assert not any("解除" in claim for claim in claims)
    assert not any("腾退" in claim for claim in claims)
    assert "双方租赁合同仍在履行中。" in facts
    assert "解除" not in facts


def test_request_termination_adds_termination_and_return_claims(qapp):
    wizard, _ = make_wizard()
    prepare_case(wizard, "rental")  # request_termination + not returned
    model = build_case_model(wizard)

    claims = model.all_claims()
    facts = model.all_facts()

    assert claims[0].startswith("判令解除")
    assert any("腾退" in claim for claim in claims)
    assert "原告因被告欠付租金，请求解除双方租赁合同。" in facts
    assert "被告尚未腾退返还房屋。" in facts
    assert "多次催讨" not in facts


def test_terminated_and_returned_rental_states_are_reflected(qapp):
    wizard, _ = make_wizard()
    prepare_case(wizard, "rental")
    page = wizard.rental_claim_page
    _set_status(page, "terminated")
    page.termination_date.setText("2024-04-01")
    page.returned_yes.setChecked(True)
    page._refresh_conditional()

    model = build_case_model(wizard)
    claims = model.all_claims()
    facts = model.all_facts()

    assert not any("解除" in claim for claim in claims)
    assert not any("腾退" in claim for claim in claims)
    assert "双方租赁合同已于2024-04-01解除。" in facts
    assert "被告已腾退并返还房屋。" in facts


def test_rental_draft_round_trip_preserves_status_and_return(qapp):
    wizard, _ = make_wizard()
    prepare_case(wizard, "rental")
    page = wizard.rental_claim_page
    page.extra_claims.setPlainText("判令被告支付律师费1000元")
    page.extra_facts.setPlainText("另：被告曾书面确认欠租。")

    payload = capture_draft(wizard, resume_page="rental_claim")
    document = schema.validate_document(payload)
    assert document.fields["r_property_address"] == "示例市示例区示例路5号602室"
    assert document.factual_flags["lease_status"] == "request_termination"
    assert document.factual_flags["property_returned"] is False
    assert document.factual_flags["payment_status"] == "unpaid"

    restored, _ = make_wizard()
    apply_draft(restored, document)
    restored_page = restored.rental_claim_page
    assert restored_page.get_lease_status() == "request_termination"
    assert restored_page.get_property_returned() is False
    assert restored_page.extra_claims.toPlainText() == "判令被告支付律师费1000元"


def test_rental_evidence_suggestions_are_available():
    items = EvidenceLibrary.get_default_evidence("rental")
    assert len(items) >= 3
    assert any("租赁合同" in name for name, _target in items)
    assert all(name.strip() and target.strip() for name, target in items)


def test_rental_complaint_contains_the_structured_result(qapp, tmp_path):
    wizard, _ = make_wizard()
    prepare_case(wizard, "rental")
    model = build_case_model(wizard)

    path = tmp_path / "rental.docx"
    DocumentGenerator().export_complaint(model, str(path))
    text = "\n".join(paragraph.text for paragraph in Document(str(path)).paragraphs)

    assert "判令解除原告与被告之间关于示例市示例区示例路5号602室的房屋租赁合同" in text
    assert "判令被告向原告支付欠付租金人民币 9000 元" in text
    assert "判令被告腾退并返还位于示例市示例区示例路5号602室的房屋" in text
    assert "本案诉讼费由被告承担。" in text


def test_partial_payment_does_not_append_blanket_non_payment(qapp):
    wizard, _ = make_wizard()
    prepare_case(wizard, "rental")
    page = wizard.rental_claim_page
    _set_payment_status(page, "partial")
    page.demand_record.setPlainText(
        "2026年4月10日发出催缴通知，2026年4月20日收到部分付款1500元。"
    )
    page._refresh_conditional()

    facts = build_case_model(wizard).all_facts()

    assert "至今未支付" not in facts
    assert "已支付部分租金" in facts
    assert "以双方对账和证据为准" not in facts


def test_unpaid_payment_status_adds_an_explicit_statement(qapp):
    wizard, _ = make_wizard()
    prepare_case(wizard, "rental")
    _set_payment_status(wizard.rental_claim_page, "unpaid")

    facts = build_case_model(wizard).all_facts()

    assert "被告至今未支付。" in facts


def test_unknown_payment_status_defers_to_reconciliation(qapp):
    wizard, _ = make_wizard()
    prepare_case(wizard, "rental")
    _set_payment_status(wizard.rental_claim_page, "unknown")

    facts = build_case_model(wizard).all_facts()

    assert "至今未支付" not in facts
    assert "以双方对账和证据为准" in facts


TWO_DEFENDANTS = [
    {
        "name": "虚构被告甲（测试）",
        "id_number": "示例证件-被告甲",
        "address": "示例市示例区被告路甲号",
        "phone": "13900000001",
    },
    {
        "name": "虚构被告乙（测试）",
        "id_number": "示例证件-被告乙",
        "address": "示例市示例区被告路乙号",
        "phone": "13900000002",
    },
]


def test_multiple_defendants_use_obligation_based_wording(qapp):
    wizard, _ = make_wizard()
    prepare_case(wizard, "rental", defendants=TWO_DEFENDANTS)
    page = wizard.rental_claim_page
    page.defendant_obligations.setPlainText(
        "被告1为承租人，承担租金支付义务；被告2为共同承租人，承担共同付款义务。"
    )
    page._refresh_conditional()

    assert page.isComplete() is True

    model = build_case_model(wizard)
    claims = "\n".join(model.all_claims())
    facts = model.all_facts()

    assert "各被告按照其在租赁合同项下的义务" in claims
    assert "负有返还义务的被告" in claims
    assert "判令被告向原告支付" not in claims
    assert "原告主张与各被告" in facts
    assert "被告1为承租人" in facts


def test_multiple_defendants_require_obligation_description(qapp):
    wizard, _ = make_wizard()
    prepare_case(wizard, "rental", defendants=TWO_DEFENDANTS)
    page = wizard.rental_claim_page
    page.defendant_obligations.clear()
    page._refresh_conditional()

    assert page.isComplete() is False
    assert "多名被告" in page.cond_hint.text()


def test_single_and_multi_defendant_rental_keep_extra_claims_before_litigation_cost(
    qapp, tmp_path
):
    extra_claim = "判令赔偿房屋修复费用人民币2000元"

    # Single defendant: "本案诉讼费由被告承担。" stays last.
    wizard_single, _ = make_wizard()
    prepare_case(wizard_single, "rental")
    wizard_single.rental_claim_page.extra_claims.setPlainText(extra_claim)
    single_model = build_case_model(wizard_single)
    single_claims = single_model.all_claims()
    assert single_claims[-1] == "本案诉讼费由被告承担。"
    assert single_claims.index(f"{extra_claim}；") < len(single_claims) - 1

    # Multiple defendants: "本案诉讼费由被告方承担。" also stays last in model, preview, and DOCX.
    wizard_multi, _ = make_wizard()
    prepare_case(wizard_multi, "rental", defendants=TWO_DEFENDANTS)
    page_multi = wizard_multi.rental_claim_page
    page_multi.defendant_obligations.setPlainText("被告1与被告2共同承担租赁合同义务。")
    page_multi.extra_claims.setPlainText(extra_claim)
    multi_model = build_case_model(wizard_multi)

    multi_claims = multi_model.all_claims()
    assert multi_claims[-1] == "本案诉讼费由被告方承担。"
    assert multi_claims.index(f"{extra_claim}；") < len(multi_claims) - 1

    preview_text = build_complaint_text(multi_model)
    preview_html = build_complaint_html(multi_model)
    assert preview_text.index(f"{extra_claim}；") < preview_text.index("本案诉讼费由被告方承担。")
    assert preview_html.index(f"{extra_claim}；") < preview_html.index("本案诉讼费由被告方承担。")

    docx_path = tmp_path / "rental_multi_extra.docx"
    DocumentGenerator().export_complaint(multi_model, str(docx_path))
    exported = "\n".join(p.text for p in Document(str(docx_path)).paragraphs)
    assert exported.index(f"{extra_claim}；") < exported.index("本案诉讼费由被告方承担。")
