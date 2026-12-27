"""Independent evidence editor, draft state and export acceptance.

All content is synthetic. Portable tests use the existing deterministic test
protector; the separate hidden native Windows proof exercises real DPAPI.
"""

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QFileDialog, QLineEdit, QWizard

from drafts import load_draft, save_draft, validate_document
from helpers import docx_all_text, make_wizard, navigate_to_export, prepare_case, select_case
from presenters.draft_presenter import DraftPresenter
from presenters.model_builder import build_case_model
from test_profiles import _RoundtripProtector
from views import dialogs
from views.draft_io import apply_draft, capture_draft


def _evidence_wizard(qapp):
    wizard, presenter = make_wizard()
    prepare_case(wizard, "loan")
    wizard.show()
    qapp.processEvents()
    navigate_to_export(wizard)
    wizard.back()
    qapp.processEvents()
    assert wizard.currentPage() is wizard.evidence_page
    return wizard, presenter


def _start_edit(page, qapp, row, column, value):
    table = page.table
    table.setCurrentCell(row, column)
    table.selectRow(row)
    table.editItem(table.item(row, column))
    qapp.processEvents()
    editors = [widget for widget in table.viewport().findChildren(QLineEdit)
               if widget.parentWidget() is table.viewport() and not widget.isHidden()]
    assert len(editors) == 1
    editor = editors[0]
    editor.selectAll()
    QTest.keyClicks(editor, value)
    qapp.processEvents()
    assert editor.text() == value
    assert table.item(row, column).text() != value
    return editor


def _rows(page):
    return page.snapshot_evidence("loan")["rows"]


@pytest.mark.parametrize("state", ["NOT_INITIALIZED", "INITIALIZED_WITH_SUGGESTIONS", "USER_MODIFIED", "USER_EXPLICITLY_CLEARED"])
def test_evidence_state_roundtrip(qapp, tmp_path, isolated_home, state):
    wizard, _ = make_wizard()
    prepare_case(wizard, "loan", with_evidence=state != "NOT_INITIALIZED")
    page = wizard.evidence_page
    if state == "USER_MODIFIED":
        page.confirm_all_suggestions()
        page.add_row("Synthetic own evidence", "Synthetic purpose", auto_edit=False)
    elif state == "USER_EXPLICITLY_CLEARED":
        page.clear_all_rows()
    before = capture_draft(wizard)
    assert before["evidence"]["state"] == state
    protector = _RoundtripProtector()
    path = tmp_path / "fictional.cfdraft"
    save_draft(path, validate_document(before), protector=protector)
    saved = path.read_bytes()
    replacement, _ = make_wizard()
    replacement.restart()
    apply_draft(replacement, load_draft(path, protector=protector))
    assert capture_draft(replacement)["evidence"] == before["evidence"]
    assert path.read_bytes() == saved
    if state == "USER_EXPLICITLY_CLEARED":
        replacement.evidence_page.initializePage()
        assert replacement.evidence_page.table.rowCount() == 0


def test_direct_confirm_reorder_revoke_settle_editor_before_row_decision(qapp, isolated_home):
    wizard, _ = _evidence_wizard(qapp)
    page = wizard.evidence_page
    page.clear_all_rows()
    page.add_row("ORIGINAL-A", "TARGET-A", suggested=True, auto_edit=False)
    page.add_row("ORIGINAL-B", "TARGET-B", suggested=True, auto_edit=False)
    _start_edit(page, qapp, 0, 0, "EDITED-A")
    assert wizard.refresh_draft_status().dirty
    assert _rows(page)[0]["name"] == "ORIGINAL-A"   # status is observational
    page.confirm_selected_suggestions()
    assert _rows(page)[0] == {"name": "EDITED-A", "target": "TARGET-A", "suggested": False}
    assert page.get_exportable_evidence_items() == [("EDITED-A", "TARGET-A")]
    _start_edit(page, qapp, 0, 1, "EDITED-TARGET")
    assert page.move_selected_row(1)
    assert _rows(page) == [
        {"name": "ORIGINAL-B", "target": "TARGET-B", "suggested": True},
        {"name": "EDITED-A", "target": "EDITED-TARGET", "suggested": False},
    ]
    _start_edit(page, qapp, 1, 0, "REVOKED-EDIT")
    page.revoke_selected_confirmation()
    assert _rows(page)[1] == {"name": "REVOKED-EDIT", "target": "EDITED-TARGET", "suggested": True}
    assert not page.get_exportable_evidence_items()
    assert not [e for e in page.table.viewport().findChildren(QLineEdit) if not e.isHidden()]


def test_delete_cancellation_after_pending_cell_edit_keeps_content(qapp, isolated_home, monkeypatch):
    wizard, _ = _evidence_wizard(qapp)
    page = wizard.evidence_page
    page.clear_all_rows()
    page.add_row("", "", auto_edit=False)
    _start_edit(page, qapp, 0, 0, "SYNTHETIC-NOW-NONEMPTY")
    asked = []
    monkeypatch.setattr(dialogs, "confirm", lambda *a, **kw: asked.append(a[1]) or False)
    page.remove_selected_rows()
    assert asked == ["确认删除"]
    assert _rows(page) == [{"name": "SYNTHETIC-NOW-NONEMPTY", "target": "", "suggested": False}]


@pytest.mark.parametrize("action", ["next", "back", "step", "route"])
def test_active_editor_survives_navigation_and_case_switch(qapp, isolated_home, action):
    wizard, _ = _evidence_wizard(qapp)
    page = wizard.evidence_page
    page.clear_all_rows()
    page.add_row("ORIGINAL", "TARGET", auto_edit=False)
    page.add_row("PENDING", "EXCLUDE", suggested=True, auto_edit=False)
    _start_edit(page, qapp, 0, 0, "FINAL-EDIT")
    if action == "next":
        QTest.mouseClick(wizard.button(QWizard.NextButton), Qt.MouseButton.LeftButton)
        assert wizard.currentPage() is wizard.export_page
    elif action == "back":
        QTest.mouseClick(wizard.button(QWizard.BackButton), Qt.MouseButton.LeftButton)
    elif action == "step":
        wizard._jump_to_step(3)
    else:
        # Direct case switch exercises stash ownership even with the old row
        # editor still running. It must not commit into the new case's table.
        select_case(wizard, "contract")
        page.initializePage()
        assert all(row["name"] != "FINAL-EDIT" for row in page.snapshot_evidence("contract")["rows"])
        select_case(wizard, "loan")
        page.initializePage()
    qapp.processEvents()
    assert _rows(page) == [
        {"name": "FINAL-EDIT", "target": "TARGET", "suggested": False},
        {"name": "PENDING", "target": "EXCLUDE", "suggested": True},
    ]
    assert [e.name for e in build_case_model(wizard).evidences] == ["FINAL-EDIT"]


def test_mixed_fifty_rows_saved_with_pending_editor_restore_and_export(qapp, isolated_home, tmp_path, monkeypatch):
    wizard, presenter = _evidence_wizard(qapp)
    page = wizard.evidence_page
    page.clear_all_rows()
    page.add_row("SYNTHETIC-INCLUDED", "ORIGINAL-PURPOSE", auto_edit=False)
    for i in range(1, 50):
        page.add_row(f"SYNTHETIC-PENDING-{i:02}", f"EXCLUDE-{i:02}", suggested=True, auto_edit=False)
    assert page.table.rowCount() == 50
    path = tmp_path / "mixed.cfdraft"
    protector = _RoundtripProtector()
    drafts = DraftPresenter(wizard, presenter, protector=protector)
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **kw: (str(path), ""))
    assert drafts.save_draft()
    _start_edit(page, qapp, 0, 1, "SYNTHETIC-INCLUDED")
    # The editor value is equal to column zero, but actually belongs to
    # column one. CurrentItem must never mask an unsaved second-column edit.
    assert page.table.currentColumn() == 0
    assert wizard.refresh_draft_status().dirty
    assert _rows(page)[0]["target"] == "ORIGINAL-PURPOSE"
    editor = next(e for e in page.table.viewport().findChildren(QLineEdit) if not e.isHidden())
    editor.selectAll()
    QTest.keyClicks(editor, "SYNTHETIC-FINAL-PURPOSE")
    assert wizard.refresh_draft_status().dirty
    assert _rows(page)[0]["target"] == "ORIGINAL-PURPOSE"
    # Explicit save commits delegate before encrypted storage, not polling.
    assert drafts.save_draft()
    document = load_draft(path, protector=protector)
    assert document.evidence_rows[0]["target"] == "SYNTHETIC-FINAL-PURPOSE"
    assert len(document.evidence_rows) == 50
    assert not wizard.refresh_draft_status().dirty
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a, **kw: (str(path), ""))
    assert drafts.open_draft()
    wizard = drafts.wizard
    restored = wizard.evidence_page
    assert list(document.evidence_rows) == _rows(restored)
    assert len(restored.pending_suggestion_rows()) == 49
    assert not wizard.refresh_draft_status().dirty
    navigate_to_export(wizard)
    wizard.export_page.output_dir = tmp_path / "export"
    wizard.export_page.omit_party_names.setChecked(True)
    assert presenter.attempt_finish() == presenter.FINISH_SUCCESS
    from pathlib import Path
    files = list(Path(wizard.export_page.last_export_dir).glob("*.docx"))
    assert len(files) == 3
    text = "\n".join(docx_all_text(file) for file in files)
    assert "SYNTHETIC-INCLUDED" in text and "SYNTHETIC-FINAL-PURPOSE" in text
    assert "SYNTHETIC-PENDING" not in text and "EXCLUDE-" not in text
