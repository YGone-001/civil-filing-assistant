"""Evidence workbench remains usable in a compact logical client area."""

from PySide6.QtCore import QRect
from PySide6.QtWidgets import QScrollArea
from helpers import make_wizard, prepare_case
from views.theme import apply_theme


def _settle(qapp):
    for _ in range(5):
        qapp.processEvents()


def test_compact_linked_evidence_and_last_row_remain_reachable(qapp, monkeypatch):
    from views import main_window

    previous_sheet, previous_font = qapp.styleSheet(), qapp.font()
    original = main_window._wizard_window_sizes
    monkeypatch.setattr(main_window, "_wizard_window_sizes",
                        lambda _: original(QRect(0, 0, 960, 520)))
    wizard = None
    try:
        apply_theme(qapp)
        wizard, _ = make_wizard()
        wizard.show()
        prepare_case(wizard, "loan", with_evidence=False)
        wizard.loan_claim_page.extra_claims.setPlainText(
            "判令被告支付原告律师费人民币5000.00元（依据：借款协议约定）；"
        )
        wizard.setCurrentId(wizard.PAGE_EVIDENCE)
        _settle(qapp)
        page = wizard.evidence_page
        page.refresh_linked_candidates("loan")
        _settle(qapp)
        assert wizard.currentPage() is page
        outer = page.findChild(QScrollArea)
        assert outer.horizontalScrollBar().maximum() == 0
        assert outer.verticalScrollBar().maximum() > 0
        assert page.linked_candidates_box.isVisible()
        assert page.linked_candidates_hint.height() > 0
        assert page.linked_candidates_box.height() >= page.linked_candidates_box.minimumSizeHint().height()
        outer.ensureWidgetVisible(page.add_linked_btn)
        _settle(qapp)
        bounds = outer.viewport().rect()
        button = page.add_linked_btn
        assert bounds.contains(button.mapTo(outer.viewport(), button.rect().topLeft()))
        assert bounds.contains(button.mapTo(outer.viewport(), button.rect().bottomRight()))

        for index in range(10):
            page.add_row(f"Item {index}", "Synthetic purpose", auto_edit=False)
        _settle(qapp)
        assert page.table.viewport().height() >= page.table.rowHeight(0) * 3
        outer.ensureWidgetVisible(page.table)
        page.table.scrollToBottom()
        _settle(qapp)
        last = page.table.model().index(page.table.rowCount() - 1, 0)
        last_rect = page.table.visualRect(last)
        assert page.table.viewport().rect().contains(last_rect)
        assert outer.viewport().rect().contains(
            page.table.viewport().mapTo(outer.viewport(), last_rect.bottomRight())
        )
    finally:
        if wizard is not None:
            wizard.hide()
            wizard.deleteLater()
        qapp.setFont(previous_font)
        qapp.setStyleSheet(previous_sheet)


def test_full_cell_tooltip_follows_edit_and_move_without_confirming_suggestion(qapp):
    wizard, _ = make_wizard()
    try:
        prepare_case(wizard, "loan")
        page = wizard.evidence_page
        page.initializePage()
        item = page.table.item(0, 0)
        assert page._is_suggested_row(0)
        item.setText("long <synthetic> & value " * 10)
        assert "&lt;synthetic&gt; &amp; value" in item.toolTip()
        assert page._is_suggested_row(0)
        page.table.selectRow(0)
        assert page.move_selected_row(1)
        assert page._is_suggested_row(1)
        assert page.table.item(1, 0).text() == "long <synthetic> & value " * 10
        assert "&lt;synthetic&gt; &amp; value" in page.table.item(1, 0).toolTip()
        page.clear_all_rows()
        assert "\u4e0a\u65b9\u5efa\u8bae\u8bc1\u636e" not in page.summary_label.text()
        assert "\u7ee7\u7eed\u4e0b\u4e00\u6b65" in page.summary_label.text()
    finally:
        wizard.deleteLater()
