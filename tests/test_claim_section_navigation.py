"""Claim-form navigation is a view-only aid, not a legal readiness gate."""
import re

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLineEdit

from helpers import make_wizard, prepare_case
from views.pages.common import _ClaimSectionNavigation


CASES = ["loan", "contract", "property", "labor", "divorce", "rental", "child_support", "labor_service"]


def open_claim(qapp, case):
    wizard, _ = make_wizard()
    wizard.resize(wizard.minimumSize())
    wizard.show()
    prepare_case(wizard, case)
    wizard.setCurrentId(getattr(wizard, f"PAGE_{case.upper()}_CLAIM"))
    qapp.processEvents()
    qapp.processEvents()
    page = getattr(wizard, f"{case}_claim_page")
    nav = page.findChild(_ClaimSectionNavigation)
    assert nav is not None and nav.isVisible()
    return wizard, page, nav


def labels(nav):
    return [nav.section_combo.itemText(i) for i in range(nav.section_combo.count())]


def progress(nav):
    return tuple(map(int, re.search(r"(\d+)/(\d+)", nav.progress_label.text()).groups()))


def text(field):
    return field.text() if isinstance(field, QLineEdit) else field.toPlainText()


@pytest.mark.parametrize("case", CASES)
def test_navigation_all_claim_pages_and_keyboard_jump(qapp, case):
    wizard, page, nav = open_claim(qapp, case)
    assert len(labels(nav)) >= 3 and labels(nav) == [box.title() for box in nav._sections if box.isVisibleTo(nav._content)]
    assert nav.height() <= 60
    assert nav._scroll.viewport().height() > nav.height() * 3
    initial = [text(field) for _, field in nav._text_fields]
    before_id = wizard.currentId()
    nav.section_combo.setCurrentIndex(nav.section_combo.count() - 1)
    section = nav._visible_sections[-1]
    nav.jump_btn.setFocus()
    QTest.keyClick(nav.jump_btn, Qt.Key.Key_Space)
    qapp.processEvents()
    expected = min(section.mapTo(nav._content, QPoint()).y(), nav._scroll.verticalScrollBar().maximum())
    assert nav._scroll.verticalScrollBar().value() == expected
    assert wizard.currentId() == before_id and page.isVisible()
    assert [text(field) for _, field in nav._text_fields] == initial
    nav.section_combo.setCurrentIndex(0)
    nav.section_combo.setFocus()
    QTest.keyClick(nav.section_combo, Qt.Key.Key_Return)
    qapp.processEvents()
    expected = min(nav._visible_sections[0].mapTo(nav._content, QPoint()).y(), nav._scroll.verticalScrollBar().maximum())
    assert nav._scroll.verticalScrollBar().value() == expected
    assert wizard.currentId() == before_id
    nav.section_combo.setCurrentIndex(nav.section_combo.count() - 1)
    nav.jump_btn.setFocus()
    QTest.keyClick(nav.jump_btn, Qt.Key.Key_Return)
    qapp.processEvents()
    assert wizard.currentId() == before_id
    assert nav._scroll.verticalScrollBar().value() == min(nav._visible_sections[-1].mapTo(nav._content, QPoint()).y(), nav._scroll.verticalScrollBar().maximum())
    assert wizard.evidence_page.findChild(_ClaimSectionNavigation) is None


def test_visible_text_markers_follow_loan_branch_and_edits(qapp):
    _, page, nav = open_claim(qapp, "loan")
    initial = progress(nav)
    page.loan_reason.clear()
    qapp.processEvents()
    assert progress(nav) == (initial[0] - 1, initial[1])
    page.loan_reason.setText("   ")
    qapp.processEvents()
    assert progress(nav) == (initial[0] - 1, initial[1])
    page.loan_reason.setText("fixture")
    qapp.processEvents()
    assert progress(nav) == initial
    single = page.get_disbursement_mode()
    page.set_disbursement_mode("multiple")
    qapp.processEvents()
    assert not page.loan_date.isVisible() and not page.payment_method.isVisible()
    assert progress(nav)[1] == initial[1] - 2
    page.set_disbursement_mode(single)
    qapp.processEvents()
    assert progress(nav) == initial


@pytest.mark.parametrize("case,role_setter,initial_role,alternate_role,hidden,shown", [
    ("contract", "set_contract_role", "seller", "buyer", "seller_amounts_box", "buyer_facts_box"),
    ("rental", "set_rental_role", "lessor", "lessee", "arrears_box", "lessee_claims_box"),
    ("child_support", "set_claim_mode", "arrears", "increase_standard", "arrears_box", "increase_box"),
])
def test_branch_visibility_changes_navigation_without_stale_titles(qapp, case, role_setter, initial_role, alternate_role, hidden, shown):
    _, page, nav = open_claim(qapp, case)
    getattr(page, role_setter)(initial_role)
    qapp.processEvents()
    hidden_box, shown_box = getattr(page, hidden), getattr(page, shown)
    assert hidden_box.title() in labels(nav) and shown_box.title() not in labels(nav)
    nav.section_combo.setCurrentIndex(labels(nav).index(hidden_box.title()))
    getattr(page, role_setter)(alternate_role)
    qapp.processEvents()
    assert hidden_box.title() not in labels(nav) and shown_box.title() in labels(nav)
    assert nav.section_combo.currentText() in labels(nav)
    getattr(page, role_setter)(initial_role)
    qapp.processEvents()
    assert hidden_box.title() in labels(nav) and shown_box.title() not in labels(nav)


def test_labor_dynamic_text_marker_updates_progress(qapp):
    from utils.labor_security import PROCEDURE_NOT_APPLIED
    _, page, nav = open_claim(qapp, "labor")
    before = page.procedure_combo.currentIndex()
    assert page._court_label.isVisible()
    initial = progress(nav)
    page.procedure_combo.setCurrentIndex(page.procedure_combo.findData(PROCEDURE_NOT_APPLIED))
    qapp.processEvents()
    assert "*" not in page._court_label.property("plainLabelText")
    assert progress(nav)[1] != initial[1]
    page.procedure_combo.setCurrentIndex(before)
    qapp.processEvents()
    assert progress(nav) == initial
