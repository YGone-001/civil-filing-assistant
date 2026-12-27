"""Role navigation and compact party cards keep required fields reachable."""

import pytest
from PySide6.QtCore import QRect, Qt
from PySide6.QtTest import QTest

from helpers import make_wizard, select_case, set_parties


def _settle(qapp):
    for _ in range(5):
        qapp.processEvents()


@pytest.mark.parametrize("compact", [True, False])
def test_role_navigation_and_missing_collapsed_card(qapp, monkeypatch, compact):
    from views import main_window
    from views.theme import apply_theme

    previous_sheet, previous_font = qapp.styleSheet(), qapp.font()
    original = main_window._wizard_window_sizes
    if compact:
        monkeypatch.setattr(main_window, "_wizard_window_sizes",
                            lambda _: original(QRect(0, 0, 960, 520)))
    wizard = None
    try:
        apply_theme(qapp)
        wizard, _ = make_wizard()
        if not compact:
            wizard.resize(960, 620)
        wizard.show()
        select_case(wizard, "loan")
        set_parties(wizard)
        wizard.setCurrentId(wizard.PAGE_PARTY)
        _settle(qapp)
        page = wizard.party_page
        assert wizard.currentPage() is page
        assert all(b.isVisible() for b in page.role_buttons)
        assert "1" in page.role_buttons[0].text()
        first = page.plaintiff_widgets[0]
        for key in ("name", "id", "addr", "phone", "service_address_source"):
            assert first[key].isVisible()
        assert not first["gender"].isVisible()
        assert not first["birth"].isVisible()
        assert not first["occupation"].isVisible()
        assert page.scroll_area.horizontalScrollBar().maximum() == 0

        # The role counters and buttons update as cards are added or filled.
        page.add_party_ui(1)
        page.add_party_ui(2)
        page.third_party_widgets[0]["name"].setText("Synthetic third party")
        page.role_buttons[1].setFocus()
        QTest.keyClick(page.role_buttons[1], Qt.Key.Key_Space)
        _settle(qapp)
        assert page.defendant_widgets[0]["name"].hasFocus()
        viewport = page.scroll_area.viewport()
        heading = page.defendant_section_label
        assert viewport.rect().contains(heading.mapTo(viewport, heading.rect().topLeft()))
        page.role_buttons[2].click()
        _settle(qapp)
        heading = page.third_party_section_label
        assert viewport.rect().contains(heading.mapTo(viewport, heading.rect().topLeft()))

        # The extra defendant is deliberately empty, even though both sides
        # have one named party. Revealing it must not alter another card.
        card = page.defendant_widgets[1]
        party_id = card["party_id"]
        page._set_party_collapsed(card, True)
        page._touched = True
        page._refresh_validation_message()
        assert page.error_jump_btn.isVisible()
        page.error_jump_btn.click()
        _settle(qapp)
        assert not card["collapsed"]
        assert card["party_id"] == party_id
        assert card["name"].hasFocus()
        assert viewport.rect().contains(card["name"].mapTo(viewport, card["name"].rect().topLeft()))
        assert viewport.rect().contains(card["name"].mapTo(viewport, card["name"].rect().bottomRight()))
        card["name"].setText("Synthetic second defendant")
        assert page.parties_complete()
        assert page.error_jump_btn.isHidden()
    finally:
        if wizard is not None:
            wizard.hide()
            wizard.deleteLater()
        qapp.setFont(previous_font)
        qapp.setStyleSheet(previous_sheet)


def test_personal_disclosure_keeps_filled_and_hidden_values(qapp):
    wizard, _ = make_wizard()
    try:
        select_case(wizard, "loan")
        set_parties(wizard)
        card = wizard.party_page.plaintiff_widgets[0]
        page = wizard.party_page
        assert not card["optional_expanded"]
        card["birth"].setText("1990-01-02")
        assert card["optional_expanded"]
        page._set_optional_expanded(card, False)
        assert card["birth"].isHidden()
        before = page.get_party_data()
        card["is_company"].setChecked(True)
        assert card["birth"].isHidden()
        card["is_company"].setChecked(False)
        page._set_optional_expanded(card, True)
        assert page.get_party_data() == before
        assert card["birth"].text() == "1990-01-02"
    finally:
        wizard.deleteLater()
