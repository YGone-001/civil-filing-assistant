"""Fictional wizard scenarios for the export checklist and output naming."""

from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QPushButton

from helpers import docx_all_text, make_wizard, navigate_to_export, prepare_case, select_case


def test_switch_case_clears_review_and_result_but_retains_output_options(qapp, tmp_path):
    wizard, _ = make_wizard()
    prepare_case(wizard, "loan")
    navigate_to_export(wizard)
    page = wizard.export_page
    page.output_dir = tmp_path
    page.omit_party_names.click()
    page.court_fee_custom_input.setText("12345")
    page.preservation_checkbox.click()
    page.show_preview()
    page.show_export_result(str(tmp_path), ["虚构文件.docx"])
    assert page._last_preview_text and page.preservation_status_label.text()
    assert page.court_fee_custom_result.text() and page.result_label.text()

    wizard._jump_to_step(1)
    select_case(wizard, "rental")
    qapp.processEvents()
    assert not page.inline_preview.toPlainText()
    assert not page._last_preview_text and not page._last_preview_html
    assert not page.court_fee_custom_input.text() and not page.court_fee_label.text()
    assert not page.preservation_checkbox.isChecked() and not page.preservation_status_label.text()
    assert page.result_group.isHidden() and not page.result_label.text()
    assert page.last_export_dir is None
    assert page.get_output_directory() == page.dir_label.text() == str(tmp_path)
    assert page.omit_party_names.isChecked()
    select_case(wizard, "loan")
    assert page.preservation_checkbox.isChecked()


def test_output_changes_do_not_rebuild_case_or_reset_preview(qapp, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QFileDialog
    from presenters import model_builder

    wizard, _ = make_wizard()
    prepare_case(wizard, "loan")
    navigate_to_export(wizard)
    page = wizard.export_page
    page._preview_tabs["evidence"].click()
    before = page.inline_preview.toPlainText()
    assert "证 据 清 单" in before
    builds = []
    monkeypatch.setattr(model_builder, "build_export_snapshot", lambda view: builds.append(view))
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *args: str(tmp_path))
    page.change_dir_btn.click()
    assert page.dir_label.text() == page.get_output_directory() == str(tmp_path)
    page.reset_dir_btn.click()
    assert page.get_output_directory() == page.dir_label.text() != str(tmp_path)
    assert not builds
    assert page.inline_preview.toPlainText() == before
    assert page._preview_tabs["evidence"].isChecked()


def _review_buttons(page):
    return {
        b.text(): b for b in page.review_panel.findChildren(QPushButton) if not b.isHidden()
    }


def _activate(button, qapp):
    button.setFocus()
    QTest.keyClick(button, Qt.Key.Key_Space)
    qapp.processEvents()


@pytest.mark.parametrize("key", [Qt.Key.Key_Return, Qt.Key.Key_Enter])
def test_enter_on_review_button_never_submits_the_wizard(qapp, key):
    wizard, _ = make_wizard()
    prepare_case(wizard, "loan")
    navigate_to_export(wizard)
    submitted = []
    wizard.set_finish_handler(lambda: submitted.append(True))
    wizard.show()
    qapp.processEvents()
    button = _review_buttons(wizard.export_page)["查看证据"]
    button.setFocus()
    QTest.keyClick(button, key)
    qapp.processEvents()
    assert not submitted
    assert wizard.currentPage() == wizard.evidence_page


@pytest.mark.parametrize("case_type,action,raw", [
    ("labor", "核对期间", "约3个月"),
    ("property", "核对总额", "1234.56"),
])
def test_advisories_navigate_without_losing_input_or_blocking_export(qapp, tmp_path, case_type, action, raw):
    wizard, presenter = make_wizard()
    prepare_case(wizard, case_type)
    field = (wizard.labor_claim_page.unpaid_months if case_type == "labor"
             else wizard.property_claim_page.total_input)
    field.setText(raw)
    evidence = wizard.evidence_page
    evidence.table.selectRow(0)
    evidence.confirm_selected_suggestions()
    assert evidence.pending_suggestion_rows()[0] == 1
    page = wizard.export_page
    page.output_dir = str(tmp_path)
    wizard.resize(wizard.minimumSize())
    navigate_to_export(wizard)
    wizard.show()
    qapp.processEvents()
    buttons = _review_buttons(page)
    assert set(buttons) == {action, "查看证据"}
    assert all("请人工核对" in b.accessibleDescription() for b in buttons.values())
    assert presenter.attempt_finish() == presenter.FINISH_SUCCESS
    _activate(buttons[action], qapp)
    assert wizard.currentPage().isAncestorOf(field)
    assert field.hasFocus() and field.text() == raw
    field.setText("2024年1月" if case_type == "labor" else "")
    wizard.next()
    wizard.next()
    assert wizard.currentPage() == page
    assert set(_review_buttons(page)) == {"查看证据"}
    _activate(_review_buttons(page)["查看证据"], qapp)
    assert wizard.currentPage() == evidence
    assert evidence.table.hasFocus() and evidence.table.currentRow() == 1
    evidence.confirm_all_suggestions()
    wizard.next()
    assert page.review_panel.isHidden()


@pytest.mark.parametrize("case_type", ["loan", "contract", "property", "labor", "divorce",
                                      "rental", "child_support", "labor_service"])
def test_private_filenames_keep_the_body_and_default_naming(qapp, tmp_path, case_type):
    wizard, presenter = make_wizard()
    prepare_case(wizard, case_type)
    navigate_to_export(wizard)
    page = wizard.export_page
    page.output_dir = str(tmp_path)
    assert not page.omit_party_names.isChecked()
    names = [p["name"] for p in wizard.party_page.get_party_data()["plaintiffs"]]
    assert presenter.attempt_finish() == presenter.FINISH_SUCCESS
    normal = Path(page.last_export_dir)
    assert names[0] in normal.name
    page.omit_party_names.click()
    for _ in range(2):
        assert presenter.attempt_finish() == presenter.FINISH_SUCCESS
        private = Path(page.last_export_dir)
        assert private.name.startswith("文书_")
        files = list(private.glob("*.docx"))
        assert len(files) == 3
        assert all(path.name.startswith("初稿_") for path in files)
        assert all(name not in str(path.relative_to(tmp_path)) for name in names for path in files)
        assert sorted(map(docx_all_text, files)) == sorted(map(docx_all_text, normal.glob("*.docx")))
    assert len(list(tmp_path.iterdir())) == 3
    # Revisit earlier steps, including routes where the claim page's numeric
    # ID is greater than the ID of the final page.
    route = wizard.visitedIds()
    wizard._jump_to_step(2)
    assert wizard.currentPage() == wizard.party_page
    assert wizard.visitedIds() == route[:3]
    for _ in range(3):
        wizard.next()
    assert wizard.currentPage() == page
    assert wizard.visitedIds() == route
    assert page.omit_party_names.isChecked()
