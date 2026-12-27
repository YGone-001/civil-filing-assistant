"""F2 evidence intent, reversible listing and real delegate boundaries."""

from PySide6.QtCore import QRect, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QDialog, QLineEdit, QPlainTextEdit, QScrollArea

from helpers import make_wizard, prepare_case, select_case
from views import dialogs


def _settle(qapp):
    for _ in range(5):
        qapp.processEvents()


def _page(wizard, qapp):
    prepare_case(wizard, "loan")
    wizard.show()
    wizard.setCurrentId(wizard.PAGE_EVIDENCE)
    _settle(qapp)
    return wizard.evidence_page


def test_selected_bulk_cancel_and_revoke_preserve_rows(qapp, monkeypatch):
    wizard, _ = make_wizard()
    try:
        page = _page(wizard, qapp)
        before = page._collect_rows()
        assert before and all(row[2] for row in before)
        assert page.get_exportable_evidence_items() == []
        attempts = []

        def decline(*args, **kwargs):
            attempts.append((args, kwargs))
            return False

        monkeypatch.setattr(dialogs, "confirm", decline)
        page.table.selectRow(0)
        page.confirm_selected_btn.click()
        page.confirm_suggested_btn.click()
        assert len(attempts) == 2
        assert all(kwargs.get("destructive", True) for _, kwargs in attempts)
        assert all(kwargs["positive"] == "\u672c\u4eba\u786e\u6709\u5e76\u5217\u5165" for _, kwargs in attempts)
        assert "1" in attempts[0][0][2]
        assert str(len(before)) in attempts[1][0][2]
        assert page._collect_rows() == before
        assert not page.get_exportable_evidence_items()

        monkeypatch.setattr(dialogs, "confirm", lambda *a, **k: True)
        page.confirm_selected_btn.click()
        assert page.get_exportable_evidence_items() == [before[0][:2]]
        page.revoke_confirmation_btn.click()
        assert page._collect_rows() == before
        assert not page.get_exportable_evidence_items()
        page.confirm_suggested_btn.click()
        assert page.get_exportable_evidence_items() == [row[:2] for row in before]
        page.table.selectRow(1)
        page.revoke_confirmation_btn.click()
        assert page.get_exportable_evidence_items() == [row[:2] for i, row in enumerate(before) if i != 1]
        assert [row[:2] for row in page._collect_rows()] == [row[:2] for row in before]
        select_case(wizard, "divorce")
        page.initializePage()
        select_case(wizard, "loan")
        page.initializePage()
        assert page._is_suggested_row(1)
        assert not page._is_suggested_row(0)
    finally:
        wizard.hide()
        wizard.deleteLater()


def test_direct_edit_then_move_cancel_confirm_and_revoke(qapp, monkeypatch):
    wizard, _ = make_wizard()
    try:
        page = _page(wizard, qapp)
        table = page.table
        item = table.item(0, 0)
        old = item.text()
        table.setCurrentItem(item)
        table.editItem(item)
        _settle(qapp)
        editor = qapp.focusWidget()
        assert isinstance(editor, QLineEdit)
        assert editor.parentWidget() is table.viewport()
        editor.selectAll()
        QTest.keyClicks(editor, "Synthetic changed suggestion")
        assert item.text() == old
        assert page.get_exportable_evidence_items() == []
        monkeypatch.setattr(dialogs, "confirm", lambda *a, **k: False)
        page.confirm_selected_suggestions()
        assert item.text() == "Synthetic changed suggestion"
        assert page._is_suggested_row(0)
        assert not page.get_exportable_evidence_items()

        table.setCurrentItem(item)
        table.editItem(item)
        _settle(qapp)
        editor = qapp.focusWidget()
        editor.selectAll()
        QTest.keyClicks(editor, "Synthetic moved value")
        assert page.move_selected_row(1)
        assert table.item(1, 0).text() == "Synthetic moved value"
        assert page._is_suggested_row(1)
        monkeypatch.setattr(dialogs, "confirm", lambda *a, **k: True)
        page.confirm_selected_suggestions()
        assert page.get_exportable_evidence_items()[0][0] == "Synthetic moved value"
        page.revoke_selected_confirmation()
        assert page._is_suggested_row(1)
        assert page.get_exportable_evidence_items() == []
    finally:
        wizard.hide()
        wizard.deleteLater()


def test_linked_candidate_confirmation_cancel_never_adds(qapp, monkeypatch):
    from utils.evidence_library import EvidenceLibrary

    wizard, _ = make_wizard()
    try:
        page = _page(wizard, qapp)
        monkeypatch.setattr(EvidenceLibrary, "get_linked_evidence_candidates",
                            staticmethod(lambda *_: [("Synthetic linked", "Synthetic purpose")]))
        page.refresh_linked_candidates("loan")
        page._linked_candidate_checks[0][0].setChecked(True)
        before = page._collect_rows()
        monkeypatch.setattr(dialogs, "confirm", lambda *a, **k: False)
        assert page.add_selected_linked_candidates() == 0
        assert page._collect_rows() == before
        monkeypatch.setattr(dialogs, "confirm", lambda *a, **k: True)
        assert page.add_selected_linked_candidates() == 1
        assert page.get_exportable_evidence_items() == [("Synthetic linked", "Synthetic purpose")]
        page.table.selectRow(page.table.rowCount() - 1)
        page.revoke_selected_confirmation()
        assert not page.get_exportable_evidence_items()
    finally:
        wizard.hide()
        wizard.deleteLater()


def test_full_row_reader_has_exact_readonly_text_and_keyboard_action(qapp, monkeypatch):
    wizard, _ = make_wizard()
    try:
        page = _page(wizard, qapp)
        name = ("Synthetic <name> & long text" * 20)
        purpose = ("Synthetic purpose" * 30)
        page.add_row(name, purpose, suggested=True, auto_edit=False)
        row = page.table.rowCount() - 1
        page.table.selectRow(row)
        before = page._collect_rows()
        captured = []

        def inspect(box):
            reader = box.findChild(QPlainTextEdit)
            assert reader.isReadOnly()
            captured.append(reader.toPlainText())
            return QDialog.DialogCode.Rejected

        monkeypatch.setattr(QDialog, "exec", inspect)
        page.read_row_btn.setFocus()
        QTest.keyClick(page.read_row_btn, Qt.Key.Key_Space)
        assert len(captured) == 1 and name in captured[0] and purpose in captured[0]
        assert page._collect_rows() == before
        assert page.table.item(row, 0).text() == name
    finally:
        wizard.hide()
        wizard.deleteLater()


def test_compact_action_groups_and_table_width(qapp, monkeypatch):
    from views import main_window
    from views.theme import apply_theme

    original = main_window._wizard_window_sizes
    monkeypatch.setattr(main_window, "_wizard_window_sizes",
                        lambda _: original(QRect(0, 0, 960, 520)))
    previous_sheet, previous_font = qapp.styleSheet(), qapp.font()
    wizard = None
    try:
        apply_theme(qapp)
        wizard, _ = make_wizard()
        page = _page(wizard, qapp)
        outer = page.findChild(QScrollArea)
        assert outer.horizontalScrollBar().maximum() == 0
        assert page.table.horizontalScrollBar().maximum() == 0
        for button in (page.add_row_btn, page.confirm_selected_btn,
                       page.confirm_suggested_btn, page.revoke_confirmation_btn, page.read_row_btn):
            outer.ensureWidgetVisible(button)
            _settle(qapp)
            viewport = outer.viewport()
            assert viewport.rect().contains(button.mapTo(viewport,button.rect().bottomRight()))
        assert "0" in page.summary_label.text()
        assert page.table.columnCount() == 2
    finally:
        if wizard is not None:
            wizard.hide()
            wizard.deleteLater()
        qapp.setFont(previous_font)
        qapp.setStyleSheet(previous_sheet)
def test_delete_cancel_and_revoke_settle_active_editor(qapp, monkeypatch):
    wizard, _ = make_wizard()
    try:
        page = _page(wizard, qapp)
        monkeypatch.setattr(dialogs, "confirm", lambda *a, **k: True)
        page.table.selectRow(0)
        page.confirm_selected_suggestions()
        item = page.table.item(0, 0)
        page.table.setCurrentItem(item)
        page.table.editItem(item)
        _settle(qapp)
        editor = qapp.focusWidget()
        assert isinstance(editor, QLineEdit)
        editor.selectAll()
        QTest.keyClicks(editor, "Edited before deletion cancellation")
        before_count = page.table.rowCount()
        monkeypatch.setattr(dialogs, "confirm", lambda *a, **k: False)
        page.remove_selected_rows()
        assert page.table.rowCount() == before_count
        assert item.text() == "Edited before deletion cancellation"
        assert not page._is_suggested_row(0)
        page.table.setCurrentItem(item)
        page.table.editItem(item)
        _settle(qapp)
        editor = qapp.focusWidget()
        editor.selectAll()
        QTest.keyClicks(editor, "Edited before revoke")
        page.revoke_selected_confirmation()
        assert page.table.rowCount() == before_count
        assert item.text() == "Edited before revoke"
        assert page._is_suggested_row(0)
        assert page.get_exportable_evidence_items() == []
        monkeypatch.setattr(dialogs, "confirm", lambda *a, **k: True)
        page.remove_selected_rows()
        assert page.table.rowCount() == before_count - 1
    finally:
        wizard.hide()
        wizard.deleteLater()


def test_production_add_button_blocks_row_51_without_changing_existing_rows(qapp, dialog_recorder):
    wizard, _ = make_wizard()
    try:
        page = _page(wizard, qapp)
        page.clear_all_rows()
        for index in range(50):
            page.add_row(f"Synthetic {index}", f"Purpose {index}", auto_edit=False)
        before = page.snapshot_evidence("loan")
        dialog_recorder.clear()
        page.add_row_btn.click()
        assert page.table.rowCount() == 50
        assert page.snapshot_evidence("loan") == before
        assert page.get_exportable_evidence_items() == [
            (f"Synthetic {index}", f"Purpose {index}") for index in range(50)]
        assert any(entry["kind"] == "warning" for entry in dialog_recorder)
    finally:
        wizard.hide()
        wizard.deleteLater()
def test_secondary_column_real_editor_index_survives_reorder(qapp):
    wizard, _ = make_wizard()
    try:
        page = _page(wizard, qapp)
        table = page.table
        original_name = table.item(0, 0).text()
        item = table.item(0, 1)
        table.setCurrentCell(0, 1)
        table.selectRow(0)  # Qt may point currentItem at column zero.
        table.editItem(item)
        _settle(qapp)
        editor = qapp.focusWidget()
        assert isinstance(editor, QLineEdit)
        editor.selectAll()
        QTest.keyClicks(editor, "Synthetic changed purpose")
        assert page.move_selected_row(1)
        assert table.item(1, 0).text() == original_name
        assert table.item(1, 1).text() == "Synthetic changed purpose"
        assert page._is_suggested_row(1)
        assert page.get_exportable_evidence_items() == []
    finally:
        wizard.hide()
        wizard.deleteLater()
