# File: tests/test_ui_responsive_layout.py
# Purpose: Responsive window/layout guarantees (P3B-03 / P3B-13).
# Encoding: UTF-8
"""Layout guarantees for smaller desktops (1366x768 with taskbar/title bar
leaves roughly 1366x700 usable) and large displays.

These are behavioural layout assertions, not pixel snapshots: minimum window
size fits small screens, forms never require horizontal scrolling at the
minimum window size, and the preview dialog never opens larger than the
available screen.
"""

from PySide6.QtWidgets import QApplication, QScrollArea

import pytest

from helpers import make_wizard, prepare_case, select_case, set_parties
from views.pages.export import _PreviewDialog

MIN_WIDTH_BOUND = 1100   # comfortably below the 1366px physical width
MIN_HEIGHT_BOUND = 700   # comfortably below ~700px usable height on 1366x768


def test_minimum_size_fits_small_desktops(qapp):
    wizard, _ = make_wizard()
    minimum = wizard.minimumSize()
    assert 680 <= minimum.width() <= MIN_WIDTH_BOUND, minimum
    assert 560 <= minimum.height() <= MIN_HEIGHT_BOUND, minimum


def test_default_size_respects_available_geometry(qapp):
    """The default geometry is clamped to a fraction of the available screen."""
    wizard, _ = make_wizard()
    screen = wizard.screen() or QApplication.primaryScreen()
    available = screen.availableGeometry()
    size = wizard.size()
    assert size.width() <= max(int(available.width() * 0.92), wizard.minimumSize().width())
    assert size.height() <= max(int(available.height() * 0.9), wizard.minimumSize().height())


@pytest.mark.parametrize(
    "case_type",
    ["loan", "contract", "property", "labor", "divorce", "rental", "child_support", "labor_service"],
)
def test_claim_pages_need_no_horizontal_scroll_at_minimum_width(qapp, case_type):
    """At the minimum window size the claim forms must still fit horizontally.

    The page under test must be the wizard's CURRENT page — layout geometry is
    only computed for the visible page."""
    wizard, _ = make_wizard()
    wizard.resize(wizard.minimumSize())
    wizard.show()
    prepare_case(wizard, case_type)
    page_id = {
        "loan": "PAGE_LOAN_CLAIM", "contract": "PAGE_CONTRACT_CLAIM",
        "property": "PAGE_PROPERTY_CLAIM", "labor": "PAGE_LABOR_CLAIM",
        "divorce": "PAGE_DIVORCE_CLAIM", "rental": "PAGE_RENTAL_CLAIM",
        "child_support": "PAGE_CHILD_SUPPORT_CLAIM", "labor_service": "PAGE_LABOR_SERVICE_CLAIM",
    }[case_type]
    wizard.setCurrentId(getattr(wizard, page_id))
    qapp.processEvents()
    page = getattr(wizard, {
        "loan": "loan_claim_page", "contract": "contract_claim_page",
        "property": "property_claim_page", "labor": "labor_claim_page",
        "divorce": "divorce_claim_page", "rental": "rental_claim_page",
        "child_support": "child_support_claim_page", "labor_service": "labor_service_claim_page",
    }[case_type])
    areas = page.findChildren(QScrollArea)
    assert areas, "claim pages wrap their content in a scroll area"
    for area in areas:
        bar = area.horizontalScrollBar()
        assert bar.maximum() == 0, (case_type, bar.maximum())


@pytest.mark.parametrize("rental_role", ["lessor", "lessee"])
def test_rental_page_needs_no_horizontal_scroll_for_both_roles(qapp, rental_role):
    wizard, _ = make_wizard()
    wizard.resize(wizard.minimumSize())
    wizard.show()
    prepare_case(wizard, "rental")
    page = wizard.rental_claim_page
    page.set_rental_role(rental_role)
    wizard.setCurrentId(wizard.PAGE_RENTAL_CLAIM)
    qapp.processEvents()
    for area in page.findChildren(QScrollArea):
        bar = area.horizontalScrollBar()
        assert bar.maximum() == 0, (rental_role, bar.maximum())


@pytest.mark.parametrize(
    "claim_mode,capacity",
    [
        ("arrears", "minor"),
        ("increase_standard", "minor"),
        ("increase_standard", "adult_high_school"),
    ],
)
def test_child_support_page_needs_no_horizontal_scroll_across_modes(qapp, claim_mode, capacity):
    wizard, _ = make_wizard()
    wizard.resize(wizard.minimumSize())
    wizard.show()
    prepare_case(wizard, "child_support")
    page = wizard.child_support_claim_page
    page.set_claim_mode(claim_mode)
    page.set_plaintiff_capacity(capacity)
    wizard.setCurrentId(wizard.PAGE_CHILD_SUPPORT_CLAIM)
    qapp.processEvents()
    for area in page.findChildren(QScrollArea):
        bar = area.horizontalScrollBar()
        assert bar.maximum() == 0, ((claim_mode, capacity), bar.maximum())


def test_preview_dialog_never_exceeds_available_screen(qapp):
    wizard, _ = make_wizard()
    prepare_case(wizard, "loan")
    dialog = _PreviewDialog("关键信息预览", "测试预览内容", wizard.export_page)
    screen = dialog.screen() or QApplication.primaryScreen()
    available = screen.availableGeometry()
    size = dialog.size()
    assert size.width() <= available.width(), size
    assert size.height() <= available.height(), size


def test_party_page_needs_no_horizontal_scroll_with_multiple_parties(qapp):
    wizard, _ = make_wizard()
    wizard.resize(wizard.minimumSize())
    wizard.show()
    qapp.processEvents()
    from helpers import select_case, set_parties

    select_case(wizard, "loan")
    set_parties(wizard)
    for _ in range(2):  # two extra parties per side
        wizard.party_page.add_party_ui(0)
        wizard.party_page.add_party_ui(1)
    qapp.processEvents()

    from PySide6.QtWidgets import QScrollArea

    page = wizard.party_page
    for area in page.findChildren(QScrollArea):
        assert area.horizontalScrollBar().maximum() == 0


def _indicator_outer_width(qss_block):
    import re

    w_match = re.search(r"width:\s*(\d+)px", qss_block)
    b_match = re.search(r"border:\s*(\d+)px", qss_block)
    assert w_match and b_match, qss_block
    return int(w_match.group(1)) + 2 * int(b_match.group(1))


def test_radio_button_checked_state_preserves_size_hint_and_text_width(qapp):
    from utils.rental_security import RENTAL_ROLE_LESSEE
    from views.theme import APP_STYLESHEET, apply_theme

    base_at = APP_STYLESHEET.find("QRadioButton::indicator {")
    checked_at = APP_STYLESHEET.find("QRadioButton::indicator:checked {")
    assert base_at != -1 and checked_at != -1
    base_block = APP_STYLESHEET[base_at:APP_STYLESHEET.find("}", base_at) + 1]
    checked_block = APP_STYLESHEET[checked_at:APP_STYLESHEET.find("}", checked_at) + 1]
    assert _indicator_outer_width(base_block) == _indicator_outer_width(checked_block)

    wizard = None
    prev_sheet = qapp.styleSheet()
    try:
        apply_theme(qapp)
        wizard, _ = make_wizard()
        wizard.resize(wizard.minimumSize())
        wizard.show()

        prepare_case(wizard, "rental")
        rental_page = wizard.rental_claim_page
        rental_page.set_rental_role(RENTAL_ROLE_LESSEE)
        wizard.setCurrentId(wizard.PAGE_RENTAL_CLAIM)
        qapp.processEvents()

        for radio, other in (
            (rental_page.premises_delivered_yes, rental_page.premises_delivered_unknown),
            (rental_page.deposit_paid_yes, rental_page.deposit_paid_unknown),
            (rental_page.returned_yes, rental_page.returned_unknown),
        ):
            other.setChecked(True)
            qapp.processEvents()
            unchecked_w = radio.sizeHint().width()
            radio.setChecked(True)
            qapp.processEvents()
            checked_w = radio.sizeHint().width()
            assert abs(checked_w - unchecked_w) <= 1, (radio.text(), unchecked_w, checked_w)
            min_needed = radio.fontMetrics().horizontalAdvance(radio.text()) + 24
            assert radio.width() >= min_needed, (radio.text(), radio.width(), min_needed)

        prepare_case(wizard, "child_support")
        cs_page = wizard.child_support_claim_page
        wizard.setCurrentId(wizard.PAGE_CHILD_SUPPORT_CLAIM)
        qapp.processEvents()
        cs_radio = cs_page.divorce_reg_yes
        cs_page.divorce_reg_unknown.setChecked(True)
        qapp.processEvents()
        unchecked_w = cs_radio.sizeHint().width()
        cs_radio.setChecked(True)
        qapp.processEvents()
        checked_w = cs_radio.sizeHint().width()
        assert abs(checked_w - unchecked_w) <= 1, (cs_radio.text(), unchecked_w, checked_w)
        min_needed = cs_radio.fontMetrics().horizontalAdvance(cs_radio.text()) + 24
        assert cs_radio.width() >= min_needed, (cs_radio.text(), cs_radio.width(), min_needed)
    finally:
        if wizard is not None:
            wizard.hide()
            wizard.deleteLater()
        qapp.setStyleSheet(prev_sheet)


def test_wizard_title_bar_has_minimize_maximize_and_close_buttons(qapp):
    from PySide6.QtCore import QSize, Qt

    wizard, _ = make_wizard()
    try:
        flags = wizard.windowFlags()
        assert bool(flags & Qt.WindowType.WindowMinimizeButtonHint)
        assert bool(flags & Qt.WindowType.WindowMaximizeButtonHint)
        assert bool(flags & Qt.WindowType.WindowCloseButtonHint)
        assert not bool(flags & Qt.WindowType.WindowContextHelpButtonHint)

        wizard.show()
        qapp.processEvents()
        expected_max = QSize(16777215, 16777215)
        assert wizard.maximumSize() == expected_max

        wizard.next()
        qapp.processEvents()
        assert wizard.maximumSize() == expected_max
    finally:
        wizard.hide()
        wizard.deleteLater()
