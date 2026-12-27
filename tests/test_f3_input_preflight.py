"""Real wizard navigation, direct generation and raw-limit recovery."""
import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLineEdit, QWizard

from drafts.errors import DraftValidationError
from drafts.schema import validate_document
from helpers import make_wizard, navigate_to_export, prepare_case, docx_all_text
from models.text_contract import text_contract_error
from views.draft_io import capture_draft
from views.theme import PRIMARY_BUTTON, SECONDARY_BUTTON


def ready(qapp, tmp_path):
    wizard, presenter = make_wizard()
    prepare_case(wizard, "loan")
    finish = navigate_to_export(wizard)
    wizard.export_page.output_dir = tmp_path / "documents"
    wizard.show()
    qapp.processEvents()
    return wizard, presenter, finish


@pytest.mark.parametrize("which", ["party", "claim", "evidence"])
def test_text_limit_blocks_direct_finish_and_real_return_then_recovers(qapp, tmp_path, which):
    wizard, presenter, finish = ready(qapp, tmp_path)
    export = wizard.export_page
    try:
        if which == "party":
            page = wizard.party_page
            widget = page.defendant_widgets[0]["name"]
            setter, getter, limit = widget.setText, widget.text, 200
        elif which == "claim":
            page = wizard.loan_claim_page
            widget = page.extra_facts
            setter, getter, limit = widget.setPlainText, widget.toPlainText, 8000
        else:
            page = wizard.evidence_page
            page.clear_all_rows()
            page.add_row("虚构本人证据", "虚构目的", suggested=False, auto_edit=False)
            widget = page.table
            item = widget.item(0, 1)
            setter, getter, limit = item.setText, item.text, 1000
        bad = "合" * (limit + 1)
        setter(bad)
        assert getter() == bad
        with pytest.raises(DraftValidationError):
            validate_document(capture_draft(wizard))
        assert presenter.attempt_finish() == presenter.FINISH_VALIDATION_FAILED
        assert not list(tmp_path.rglob("*.docx"))
        assert getter() == bad
        export.refresh_inline_preview()
        qapp.processEvents()
        block = export.first_blocking_review
        assert block.target == which and str(limit) in block.message
        assert "合"*20 not in block.message
        assert finish.objectName() == SECONDARY_BUTTON
        finish.setFocus()
        QTest.keyClick(finish, Qt.Key.Key_Return)
        qapp.processEvents()
        assert wizard.currentPage() is page
        assert widget.hasFocus(), (which, wizard.focusWidget())
        assert getter() == bad
        # Shortening is an explicit user correction. Use the exact accepted
        # maximum to also prove the limit is inclusive.
        setter("合" * limit)
        validate_document(capture_draft(wizard))
        while wizard.currentPage() is not export:
            before = wizard.currentId()
            wizard.next()
            qapp.processEvents()
            assert wizard.currentId() != before
        assert export.first_blocking_review is None
        assert finish.objectName() == PRIMARY_BUTTON
        assert presenter.attempt_finish() == presenter.FINISH_SUCCESS
        assert len(list(tmp_path.rglob("*.docx"))) == 3 and getter() == "合"*limit
    finally:
        wizard.close_without_prompt()
        wizard.deleteLater()


def test_real_next_settles_active_evidence_edit_and_does_not_truncate(qapp, tmp_path):
    wizard, presenter, _ = ready(qapp, tmp_path)
    try:
        wizard.back()
        page = wizard.evidence_page
        page.clear_all_rows()
        page.add_row("虚构材料", "原目标", suggested=False, auto_edit=False)
        table = page.table
        table.setCurrentCell(0, 1)
        table.editItem(table.item(0, 1))
        qapp.processEvents()
        editors = [w for w in table.viewport().findChildren(QLineEdit) if not w.isHidden()]
        assert len(editors) == 1
        editor = editors[0]
        value = "\U00020000" * 1001
        editor.selectAll()
        editor.insert(value)
        assert editor.text() == value
        assert table.item(0, 1).text() != value
        wizard.next()
        qapp.processEvents()
        assert wizard.currentPage() is page
        assert table.item(0, 1).text() == value
        assert page.snapshot_evidence("loan")["rows"][0]["target"] == value
        assert not list(tmp_path.rglob("*.docx"))
    finally:
        wizard.close_without_prompt()
        wizard.deleteLater()


@pytest.mark.parametrize("text,limit,accepted", [
    ("\U00020000"*100, 100, True), ("\U00020000"*101, 100, False),
    ("A\tB\nC", 5, True), ("A\x00B", 3, False), ("A\ud800B", 3, False),
])
def test_shared_storage_text_contract_preserves_codepoints(text,limit,accepted):
    assert (text_contract_error(text, limit) is None) is accepted


def test_direct_programmatic_credit_code_cannot_bypass_effective_ui_capacity(qapp,tmp_path):
    wizard,presenter,_=ready(qapp,tmp_path)
    try:
        card=wizard.party_page.defendant_widgets[0]
        card["is_company"].setChecked(True)
        value="\U00020000"*10
        card["credit_code"].setText(value)
        assert card["credit_code"].text()==value
        issue=wizard.input_limit_notice()
        assert issue.target=="party" and "18" in issue.message
        assert presenter.attempt_finish()==presenter.FINISH_VALIDATION_FAILED
        assert not list(tmp_path.rglob("*.docx")) and card["credit_code"].text()==value
    finally:
        wizard.close_without_prompt()
        wizard.deleteLater()


def test_storage_limits_keep_schema_alias_identity_and_all_unicode_scalar_semantics():
    from drafts import schema
    from models import text_contract

    for name in ("EVIDENCE_TEXT_LIMITS", "PARTY_TEXT_LIMITS", "REPAYMENT_TEXT_LIMITS",
                 "MAX_EVIDENCE_ROWS", "MAX_PARTIES_PER_SIDE", "MAX_REPAYMENT_ROWS"):
        assert getattr(schema, name) is getattr(text_contract, name)
    assert schema._AGENT_TEXT_LIMITS is text_contract.AGENT_TEXT_LIMITS

    def old(value, limit):
        if not isinstance(value, str):
            return "必须是字符串。"
        if len(value) > limit:
            return "超出允许的长度上限。"
        for char in value:
            code = ord(char)
            if code < 0x20 and char not in "\n\t":
                return "含有不支持的控制字符。"
            if 0xD800 <= code <= 0xDFFF:
                return "含有无效的 Unicode 代理字符。"
        return None
    # Each Unicode code point, including surrogate code units, plus mixed
    # failures prove the same accepted set and first-error precedence.
    for code in range(0x110000):
        char = chr(code)
        assert text_contract_error(char, 1) == old(char, 1)
    for value in ("\ud800\x01", "\x01\ud800", "A\r", "A\n\tB", "\U00020000"*100, None, 42):
        for limit in (0, 1, 100):
            assert text_contract_error(value, limit) == old(value, limit)
