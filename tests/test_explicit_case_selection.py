"""The fresh user must deliberately select one supported case."""
import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QWizard

from helpers import CASE_TYPES, make_wizard, prepare_case
from views.draft_io import apply_draft, capture_draft
from drafts import validate_document


def test_fresh_start_has_no_selected_case_and_next_is_blocked(qapp):
    wizard, _ = make_wizard(case_type=None)
    wizard.show()
    wizard.welcome_page.start_btn.click()
    qapp.processEvents()
    page = wizard.case_selection_page
    assert wizard.currentId() == wizard.PAGE_CASE_SELECTION
    assert wizard.field("case_type") is None
    assert not page.isComplete()
    assert not wizard.button(QWizard.NextButton).isEnabled()
    assert "尚未选择" in page.selection_hint.text()
    assert not any(card.isChecked() for _, card in page._case_cards)
    # Even an attempt through keyboard / direct next() may not route into Party.
    QTest.keyClick(wizard, Qt.Key.Key_Return)
    wizard.next()
    assert wizard.currentId() == wizard.PAGE_CASE_SELECTION
    target = dict(page._case_cards)["loan"]
    target.setFocus()
    QTest.keyClick(target, Qt.Key.Key_Space)
    qapp.processEvents()
    assert wizard.field("case_type") == "loan"
    assert wizard.button(QWizard.NextButton).isEnabled()
    assert "已选择" in page.selection_hint.text()
    wizard.next()
    assert wizard.currentId() == wizard.PAGE_PARTY
    wizard.back()
    assert target.isChecked()
    assert wizard.field("case_type") == "loan"


@pytest.mark.parametrize("case_type", CASE_TYPES)
def test_home_quick_route_is_explicit_selection_without_skipping_page(qapp, case_type):
    wizard, _ = make_wizard(case_type=None)
    wizard.show()
    buttons = dict(wizard.welcome_page._quick_case_buttons)
    buttons[case_type].click()
    qapp.processEvents()
    assert wizard.currentId() == wizard.PAGE_CASE_SELECTION
    assert wizard.field("case_type") == case_type
    assert wizard.button(QWizard.NextButton).isEnabled()
    assert [key for key, card in wizard.case_selection_page._case_cards if card.isChecked()] == [case_type]
    wizard.next()
    assert wizard.currentId() == wizard.PAGE_PARTY


@pytest.mark.parametrize("case_type", CASE_TYPES)
def test_restored_case_remains_explicit_after_replacement(qapp, case_type):
    origin, _ = make_wizard(case_type=None)
    prepare_case(origin, case_type)
    document = validate_document(capture_draft(origin, "case_selection"))
    restored, _ = make_wizard(case_type=None)
    restored.restart()
    apply_draft(restored, document)
    assert restored.field("case_type") == case_type
    assert restored.case_selection_page.isComplete()
    assert [key for key, card in restored.case_selection_page._case_cards if card.isChecked()] == [case_type]

def test_compact_labor_notice_is_complete_and_reachable_without_crushing_cards(qapp):
    from PySide6.QtCore import QRect
    from views.theme import apply_theme

    previous = qapp.styleSheet()
    wizard, _ = make_wizard(case_type=None)
    try:
        apply_theme(qapp)
        wizard.setMinimumSize(0, 0)
        wizard.resize(944, 472)
        wizard.show()
        wizard.welcome_page.start_btn.click()
        page = wizard.case_selection_page
        dict(page._case_cards)["labor"].click()
        qapp.processEvents()
        assert page.labor_notice_btn.isVisible()
        assert page.labor_notice.text() == page.labor_guard.get_warning_text()
        assert page.case_scroll.viewport().height() >= 140
        assert page.labor_notice.height() >= page.labor_notice.heightForWidth(page.labor_notice.width())
        assert page.case_scroll.horizontalScrollBar().maximum() == 0
        page.labor_notice_btn.setFocus()
        QTest.keyClick(page.labor_notice_btn, Qt.Key.Key_Space)
        qapp.processEvents()
        assert page.case_scroll.verticalScrollBar().value() > 0
        assert wizard.currentId() == wizard.PAGE_CASE_SELECTION
        page.case_scroll.verticalScrollBar().setValue(page.case_scroll.verticalScrollBar().maximum())
        qapp.processEvents()
        bottom = page.labor_notice.mapTo(
            page.case_scroll.viewport(), page.labor_notice.rect().bottomRight()
        )
        assert page.case_scroll.viewport().rect().contains(bottom)
        page.case_scroll.verticalScrollBar().setValue(0)
        dict(page._case_cards)["loan"].click()
        qapp.processEvents()
        assert not page.labor_notice.isVisible()
        assert not page.labor_notice_btn.isVisible()
    finally:
        wizard.hide()
        wizard.deleteLater()
        qapp.setStyleSheet(previous)
