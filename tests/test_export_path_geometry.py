"""Regression checks for selectable, wrapped output paths at minimum width."""

import math
import os

from PySide6.QtGui import QTextCursor
from PySide6.QtCore import QRect, QSize
from PySide6.QtWidgets import QWizard

from helpers import make_wizard, prepare_case
from views.theme import apply_theme


def _settle(qapp):
    # QTextDocument reflow and the enclosing scroll area's range can each
    # schedule another layout on the event queue.
    for _ in range(5):
        qapp.processEvents()


def _assert_fits(widget):
    document = widget.document()
    viewport = widget.viewport()
    assert viewport.height() >= math.ceil(document.size().height())
    assert viewport.width() >= math.ceil(document.size().width())
    assert widget.horizontalScrollBar().maximum() == 0
    assert widget.verticalScrollBar().maximum() == 0
    # Verify the actual selection payload without modifying the clipboard.
    cursor = widget.textCursor()
    cursor.select(QTextCursor.SelectionType.Document)
    assert cursor.selection().toPlainText() == widget.toPlainText()


def test_export_long_paths_fit_both_splitter_extremes(qapp, tmp_path):
    previous_sheet = qapp.styleSheet()
    previous_font = qapp.font()
    wizard = None
    try:
        apply_theme(qapp)
        wizard, _ = make_wizard()
        wizard.resize(wizard.minimumSize())
        wizard.show()
        prepare_case(wizard, "loan")
        wizard.setCurrentId(wizard.PAGE_EXPORT)
        page = wizard.export_page
        _settle(qapp)

        # Synthetic names only; no files are created and no real case is read.
        target = os.fspath(tmp_path / ("x" * 160))
        files = [os.path.join(target, str(i) + "y" * 100 + ".docx") for i in range(4)]
        page.output_dir = target
        page.show_export_result(target, files)
        _settle(qapp)

        assert page.dir_label.text() == target
        assert target in page.result_label.text()
        assert all(os.path.basename(file) in page.result_label.text() for file in files)
        assert page.result_group.isVisible()

        page.preview.configure(False, True)
        splitter = page.workbench_splitter
        left = splitter.widget(0)
        # These requests intentionally exceed the allowable splitter range.
        # The actual minimum geometry, not a hand-picked comfortable width,
        # must leave the left panel with vertical scrolling only.
        for sizes in ([1, 10000], [10000, 1], [1, 10000]):
            splitter.setSizes(sizes)
            _settle(qapp)
            assert left.widget().width() <= left.viewport().width()
            assert left.horizontalScrollBar().maximum() == 0
            for tab in page.preview._preview_tabs.values():
                assert tab.isVisible()
                assert tab.geometry().right() < page.preview.width()
                assert tab.width() >= tab.minimumSizeHint().width()
            for widget in (page.dir_label, page.result_label):
                _assert_fits(widget)

        # Shrinking the text must reclaim the height as well as preserve the
        # exact new path; otherwise the directory occupies excessive space.
        old_height = page.dir_label.height()
        page.output_dir = "C:/synthetic"
        page.show_export_result(page.output_dir, ["C:/synthetic/file.docx"])
        _settle(qapp)
        assert page.dir_label.height() < old_height
        assert page.dir_label.text() == "C:/synthetic"
        assert left.horizontalScrollBar().maximum() == 0
        _assert_fits(page.dir_label)
        _assert_fits(page.result_label)
    finally:
        if wizard is not None:
            wizard.hide()
            wizard.deleteLater()
        qapp.setFont(previous_font)
        qapp.setStyleSheet(previous_sheet)


def test_wizard_compact_high_dpi_keeps_export_actions_visible(qapp, monkeypatch):
    from views import main_window

    normal = QRect(0, 0, 1366, 700)
    compact = QRect(0, 0, 960, 520)  # e.g. 1920x1080 at 200%, less taskbar
    original_sizes = main_window._wizard_window_sizes
    _, normal_min = original_sizes(normal)
    default_size, minimum_size = original_sizes(compact)
    assert normal_min == QSize(960, 620)
    assert minimum_size.width() + 16 <= compact.width()
    assert minimum_size.height() + 48 <= compact.height()
    assert default_size == minimum_size

    # Simulate the logical work area; test actual laid-out Qt widgets, not
    # the host screen's incidental resolution or physical pixel count.
    monkeypatch.setattr(main_window, "_wizard_window_sizes", lambda _: original_sizes(compact))
    previous_sheet, previous_font = qapp.styleSheet(), qapp.font()
    wizard = None
    try:
        apply_theme(qapp)
        wizard, _ = make_wizard()
        wizard.show()
        prepare_case(wizard, "loan")
        wizard.setCurrentId(wizard.PAGE_EXPORT)
        _settle(qapp)
        assert wizard.minimumSize() == minimum_size
        assert wizard.size() == default_size
        assert wizard.currentPage() is wizard.export_page
        for role in (QWizard.BackButton, QWizard.FinishButton, QWizard.CancelButton):
            button = wizard.button(role)
            assert button.isVisible()
            assert wizard.rect().contains(button.mapTo(wizard, button.rect().topLeft()))
            assert wizard.rect().contains(button.mapTo(wizard, button.rect().bottomRight()))
        assert wizard.export_page.inline_preview.height() > 100
        assert wizard.export_page.workbench_splitter.widget(0).horizontalScrollBar().maximum() == 0
    finally:
        if wizard is not None:
            wizard.hide()
            wizard.deleteLater()
        qapp.setFont(previous_font)
        qapp.setStyleSheet(previous_sheet)