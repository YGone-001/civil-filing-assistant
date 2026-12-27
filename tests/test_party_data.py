# File: tests/test_party_data.py
# Purpose: Regression tests for party extraction/validation across case types.
# Encoding: UTF-8

import pytest

from helpers import DEFAULT_DEFENDANTS, DEFAULT_PLAINTIFFS, make_wizard, select_case, set_parties
from models.case_model import OPTIONAL_PARTY_FIELDS


def test_unselected_ethnicity_stays_blank_through_draft_and_word(qapp, tmp_path):
    from drafts.schema import validate_document
    from helpers import docx_all_text, prepare_case
    from presenters.model_builder import build_case_model
    from utils.doc_generator import DocumentGenerator
    from utils.document_preview import build_complaint_text
    from views.draft_io import apply_draft, capture_draft, has_meaningful_session

    wizard, _ = make_wizard()
    restored, _ = make_wizard()
    try:
        wizard.party_page.initializePage()
        assert not has_meaningful_session(wizard)
        card = wizard.party_page.plaintiff_widgets[0]
        assert card["ethnicity"].currentText() == ""
        assert card["ethnicity"].accessibleName() == "原告1民族"
        card["ethnicity"].setCurrentText("汉")
        assert has_meaningful_session(wizard)
        prepare_case(wizard, "loan", defendants=[{"name": "被告（虚构）", "ethnicity": "回"}])
        document = validate_document(capture_draft(wizard, "party"))
        assert document.plaintiffs[0]["ethnicity"] == ""
        restored.restart()
        apply_draft(restored, document)
        model = build_case_model(restored)
        path = tmp_path / "fictional.docx"
        DocumentGenerator().export_complaint(model, str(path))
        for text in (build_complaint_text(model), docx_all_text(path)):
            assert "汉族" not in text
            assert "回族" in text
    finally:
        wizard.deleteLater()
        restored.deleteLater()


def test_cancelling_card_and_agent_removal_preserves_data(qapp, monkeypatch):
    from views import dialogs

    wizard, _ = make_wizard()
    try:
        set_parties(wizard)
        page = wizard.party_page
        page.set_agent_data({"name": "代理人（虚构）", "authority": "测试权限"})
        assert page.agent_toggle_btn.accessibleName() == "移除代理人"
        saved = (page.get_party_data(), page.get_agent_data())
        monkeypatch.setattr(dialogs, "confirm", lambda *args, **kwargs: False)
        page.defendant_widgets[0]["delete_btn"].click()
        page.agent_toggle_btn.click()
        assert (page.get_party_data(), page.get_agent_data()) == saved
        monkeypatch.setattr(dialogs, "confirm", lambda *args, **kwargs: True)
        page.agent_toggle_btn.click()
        assert page.get_agent_data() is None
        assert page.agent_toggle_btn.accessibleName() == "添加代理人"
    finally:
        wizard.deleteLater()


def test_party_guidance_distinguishes_format_reminders_from_blockers(qapp):
    from views.theme import ERROR_LABEL, REMINDER_LABEL

    wizard, _ = make_wizard()
    try:
        set_parties(wizard)
        page = wizard.party_page
        page.plaintiff_widgets[0]["phone"].setText("123")
        page._on_field_edited()
        assert page.parties_complete()
        assert page.msg_label.objectName() == REMINDER_LABEL
        page.defendant_widgets[0]["name"].clear()
        assert not page.parties_complete()
        assert page.msg_label.objectName() == ERROR_LABEL
        assert "被告1" in page.msg_label.text()
    finally:
        wizard.deleteLater()


@pytest.mark.parametrize("case_type", ["loan", "contract", "property", "labor", "divorce"])
def test_get_party_data_never_raises_for_any_case(qapp, case_type):
    """Regression: company fields used to be None for non-property cases."""
    wizard, _ = make_wizard()
    select_case(wizard, case_type)
    set_parties(wizard)

    data = wizard.party_page.get_party_data()
    assert len(data["plaintiffs"]) >= 1
    assert len(data["defendants"]) >= 1
    assert data["plaintiffs"][0]["name"] == "原告甲（测试）"

    expected_keys = {
        "name",
        "id_number",
        "address",
        "phone",
        "is_company",
        "credit_code",
        "legal_representative",
        "gender",
        "birth_date",
        "ethnicity",
        "ethnicity_other",
        "occupation",
        "service_address_source",
        *OPTIONAL_PARTY_FIELDS,
    }
    assert set(data["plaintiffs"][0]) == expected_keys


def test_company_party_values_extracted(qapp):
    wizard, _ = make_wizard()
    select_case(wizard, "contract")
    set_parties(
        wizard,
        plaintiffs=[
            {
                "name": "示例物业服务有限公司",
                "is_company": True,
                "credit_code": "91310000MA1FL0XXXX",
                "legal_rep": "王五",
                "address": "上海市示例区示例路9号",
                "phone": "021-12345678",
            }
        ],
    )

    data = wizard.party_page.get_party_data()
    plaintiff = data["plaintiffs"][0]
    assert plaintiff["is_company"] is True
    assert plaintiff["credit_code"] == "91310000MA1FL0XXXX"
    assert plaintiff["legal_representative"] == "王五"


def test_multiple_plaintiffs_and_defendants_preserved(qapp):
    wizard, _ = make_wizard()
    select_case(wizard, "loan")
    set_parties(
        wizard,
        plaintiffs=[
            {"name": "原告甲（测试）", "id_number": "示例A", "address": "地A", "phone": "13800000001"},
            {"name": "原告丙（测试）", "id_number": "示例C", "address": "地C", "phone": "13800000003"},
        ],
        defendants=[
            {"name": "被告乙（测试）", "id_number": "示例B", "address": "地B", "phone": "13800000002"},
            {"name": "被告丁（测试）", "id_number": "示例D", "address": "地D", "phone": "13800000004"},
        ],
    )

    data = wizard.party_page.get_party_data()
    assert [p["name"] for p in data["plaintiffs"]] == ["原告甲（测试）", "原告丙（测试）"]
    assert [d["name"] for d in data["defendants"]] == ["被告乙（测试）", "被告丁（测试）"]


def test_missing_plaintiff_detected(qapp):
    wizard, _ = make_wizard()
    select_case(wizard, "loan")
    set_parties(wizard, plaintiffs=[{"name": ""}], defendants=DEFAULT_DEFENDANTS)

    issues = wizard.party_page.validate_parties()
    assert any("原告" in i for i in issues)
    assert wizard.party_page.isComplete() is False


def test_missing_defendant_detected(qapp):
    wizard, _ = make_wizard()
    select_case(wizard, "loan")
    set_parties(wizard, plaintiffs=DEFAULT_PLAINTIFFS, defendants=[{"name": "  "}])

    issues = wizard.party_page.validate_parties()
    assert any("被告" in i for i in issues)
    assert wizard.party_page.isComplete() is False


def test_blank_party_name_reported(qapp):
    wizard, _ = make_wizard()
    select_case(wizard, "loan")
    set_parties(wizard, plaintiffs=[{"name": "   "}], defendants=DEFAULT_DEFENDANTS)

    issues = wizard.party_page.validate_parties()
    assert any("不能为空" in i for i in issues)


def test_phone_length_warning_is_advisory(qapp):
    wizard, _ = make_wizard()
    select_case(wizard, "loan")
    set_parties(wizard, plaintiffs=[{**DEFAULT_PLAINTIFFS[0], "phone": "123"}])

    issues = wizard.party_page.validate_parties()
    assert any("电话" in i for i in issues)
    # Advisory only: a named plaintiff/defendant is still considered complete.
    assert wizard.party_page.isComplete() is True


def test_company_credit_code_format_warning(qapp):
    wizard, _ = make_wizard()
    select_case(wizard, "property")
    set_parties(
        wizard,
        plaintiffs=[
            {"name": "示例公司", "is_company": True, "credit_code": "BAD-CODE"}
        ],
    )

    issues = wizard.party_page.validate_parties()
    assert any("统一社会信用代码" in i for i in issues)


def test_complete_with_valid_parties(qapp):
    wizard, _ = make_wizard()
    select_case(wizard, "divorce")
    set_parties(wizard)
    assert wizard.party_page.isComplete() is True


# --- 当事人卡片：个人/企业切换、删除与重新编号 ----------------------------


def test_identity_fields_allow_other_documents_and_limit_credit_codes(qapp):
    """Non-ID-card document numbers may exceed the credit-code length."""
    wizard, _ = make_wizard()
    select_case(wizard, "loan")
    set_parties(wizard)
    card = wizard.party_page.plaintiff_widgets[0]

    assert card["id"].property("draftCodepointLimit") == 100
    assert card["credit_code"].property("draftUtf16Limit") == 18
    identifier = chr(0x20000) * 100
    card["id"].setText(identifier)
    assert card["id"].text() == identifier
    credit = card["credit_code"]
    credit.setText("ABC")
    credit.selectAll()
    credit.insert("Z" * 19)
    assert credit.text() == "ABC", "overlong credit code must be rejected whole"
    credit.selectAll()
    credit.insert("Z" * 18)
    assert credit.text() == "Z" * 18


def test_company_toggle_swaps_identity_fields(qapp):
    wizard, _ = make_wizard()
    select_case(wizard, "contract")
    set_parties(wizard)
    w = wizard.party_page.plaintiff_widgets[0]

    # 自然人默认：显示身份证号，隐藏企业字段。
    assert not w["id"].isHidden()
    assert not w["id_label"].isHidden()
    assert w["credit_code"].isHidden()
    assert w["credit_code_label"].isHidden()
    assert w["legal_rep"].isHidden()
    assert w["legal_rep_label"].isHidden()

    w["is_company"].setChecked(True)
    assert w["id"].isHidden()
    assert w["id_label"].isHidden()
    assert not w["credit_code"].isHidden()
    assert not w["credit_code_label"].isHidden()
    assert not w["legal_rep"].isHidden()
    assert not w["legal_rep_label"].isHidden()

    w["is_company"].setChecked(False)
    assert not w["id"].isHidden()
    assert not w["id_label"].isHidden()
    assert w["credit_code"].isHidden()
    assert w["credit_code_label"].isHidden()
    assert w["legal_rep"].isHidden()
    assert w["legal_rep_label"].isHidden()


def test_delete_button_removes_card_and_renumbers(qapp):
    wizard, _ = make_wizard()
    select_case(wizard, "loan")
    set_parties(
        wizard,
        plaintiffs=[
            {"name": "原告甲（测试）"},
            {"name": "原告丙（测试）"},
        ],
        defendants=DEFAULT_DEFENDANTS,
    )
    p = wizard.party_page
    assert [g["group"].title() for g in p.plaintiff_widgets] == ["原告1", "原告2"]

    # 点击第一张卡片的“删除”按钮。
    p.plaintiff_widgets[0]["delete_btn"].click()
    qapp.processEvents()

    assert len(p.plaintiff_widgets) == 1
    assert p.plaintiff_widgets[0]["name"].text() == "原告丙（测试）"
    assert p.plaintiff_widgets[0]["group"].title() == "原告1"

    data = p.get_party_data()
    assert [d["name"] for d in data["plaintiffs"]] == ["原告丙（测试）"]


def test_remove_last_party_leaves_page_incomplete(qapp):
    wizard, _ = make_wizard()
    select_case(wizard, "loan")
    set_parties(wizard)  # 一名原告 + 一名被告
    p = wizard.party_page

    p.remove_party_ui(0, 0)  # 删除唯一原告

    assert p.plaintiff_widgets == []
    assert p.isComplete() is False
    assert any("原告" in i for i in p.validate_parties())


def test_validate_parties_emits_single_message_per_empty_card(qapp):
    wizard, _ = make_wizard()
    select_case(wizard, "loan")
    set_parties(wizard, plaintiffs=[{"name": ""}], defendants=[{"name": ""}])

    issues = wizard.party_page.validate_parties()
    # 每张空白卡片只有一条“不能为空”提示，不再出现向导级的重复提示。
    assert [i for i in issues if "不能为空" in i].__len__() == 2
    assert not any("请至少填写" in i for i in issues)


def test_added_blank_party_blocks_validate_page(qapp):
    wizard, _ = make_wizard()
    select_case(wizard, "loan")
    set_parties(
        wizard,
        plaintiffs=[{"name": "原告甲（测试）"}, {"name": ""}],
        defendants=DEFAULT_DEFENDANTS,
    )

    page = wizard.party_page
    assert page.isComplete() is True  # The standard Next button can be active.
    assert page.validatePage() is False
    assert "原告2的姓名/名称不能为空" in page.msg_label.text()
