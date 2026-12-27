"""Keyboard safety on the final page, with an inert export handler."""

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QFileDialog, QWizard

from helpers import make_wizard, navigate_to_export, prepare_case


@pytest.fixture
def export_wizard(qapp, isolated_home, tmp_path):
    wizard, _ = make_wizard()
    prepare_case(wizard, "loan")
    navigate_to_export(wizard)
    wizard.export_page.output_dir = tmp_path / "fictional-output"
    submitted = []
    wizard.set_finish_handler(lambda: submitted.append(True))
    wizard.show()
    qapp.processEvents()
    return wizard, submitted


def _press(widget, qapp, key):
    assert widget.isVisible() and widget.isEnabled()
    widget.setFocus()
    qapp.processEvents()
    assert widget.hasFocus()
    QTest.keyClick(widget, key)
    qapp.processEvents()


@pytest.mark.parametrize("key", [Qt.Key.Key_Return, Qt.Key.Key_Enter])
def test_enter_from_non_action_controls_does_not_export(qapp, export_wizard, key, tmp_path):
    wizard, submitted = export_wizard
    page = wizard.export_page
    finish = wizard.button(QWizard.FinishButton)
    # Leave the native default mechanism active as on the actual wizard.
    assert finish.isDefault()
    assert wizard.focusWidget() is not finish
    QTest.keyClick(wizard.focusWidget(), key)
    page.court_fee_custom_input.setText("12345")
    returned = []
    page.court_fee_custom_input.returnPressed.connect(lambda: returned.append(True))
    page.show_export_result(str(tmp_path), ["fictional.docx"])
    qapp.processEvents()
    for widget in (
        page.court_fee_custom_input, page.omit_party_names,
        page.preservation_checkbox, page.inline_preview,
        page.dir_label, page.result_label,
    ):
        _press(widget, qapp, key)
        assert not submitted
        assert wizard.currentPage() is page
    assert returned == [True]
    assert page.court_fee_custom_input.text() == "12345"
    assert page.court_fee_custom_result.text()
    assert not page.omit_party_names.isChecked()
    assert not page.preservation_checkbox.isChecked()

    _press(page.omit_party_names, qapp, Qt.Key.Key_Space)
    assert page.omit_party_names.isChecked() and not submitted
    _press(page.preservation_checkbox, qapp, Qt.Key.Key_Space)
    assert page.preservation_checkbox.isChecked() and not submitted
    QTest.keyClick(page.preservation_checkbox, Qt.Key.Key_Tab)
    qapp.processEvents()
    assert wizard.focusWidget() is not page.preservation_checkbox
    assert not submitted


@pytest.mark.parametrize("key", [Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space])
def test_keyboard_actions_keep_their_own_meaning(qapp, export_wizard, key, monkeypatch, tmp_path, dialog_recorder):
    wizard, submitted = export_wizard
    page = wizard.export_page
    _press(page._preview_tabs["evidence"], qapp, key)
    assert page._active_preview_tab == "evidence" and not submitted
    _press(page._doc_cards[0][0], qapp, key)
    assert page._active_preview_tab == "main" and not submitted

    before = len(dialog_recorder)
    _press(page.preview_btn, qapp, key)
    assert len(dialog_recorder) == before + 1
    assert dialog_recorder[-1]["kind"] == "dialog_exec" and not submitted
    new_path = str(tmp_path / "changed-destination")
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *a, **kw: new_path)
    # Exercise the fallback even when a secondary push button is not
    # auto-default (e.g. a future custom button style).
    page.change_dir_btn.setAutoDefault(False)
    _press(page.change_dir_btn, qapp, key)
    assert page.output_dir == new_path and not submitted

    _press(wizard.button(QWizard.FinishButton), qapp, key)
    assert submitted == [True] and wizard.currentPage() is page
