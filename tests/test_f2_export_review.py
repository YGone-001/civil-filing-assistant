"""F2 final-page review: real routes, exact gate outcomes, and keyboard safety."""
import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QWizard

from helpers import make_wizard, navigate_to_export, prepare_case
from presenters.case_checks import case_notice, preservation_notice
from presenters.model_builder import build_export_snapshot
from views.theme import PRIMARY_BUTTON, SECONDARY_BUTTON
from views.pages.common import _ClaimSectionNavigation


CASES = ("loan", "contract", "property", "labor", "divorce", "rental", "child_support", "labor_service")


def ready(qapp, case):
    wizard, presenter = make_wizard()
    prepare_case(wizard, case)
    finish = navigate_to_export(wizard)
    wizard.show()
    qapp.processEvents()
    return wizard, presenter, wizard.export_page, finish


def press(widget, key, qapp):
    widget.setFocus()
    QTest.keyClick(widget, key)
    qapp.processEvents()


@pytest.mark.parametrize("case", CASES)
def test_all_real_routes_keep_generation_available_for_ordinary_reminders(qapp, case):
    wizard, _, page, finish = ready(qapp, case)
    assert page.review_summary.isVisible()
    assert page.first_blocking_review is None
    assert any(not item.blocking for item in page.review_panel._items)
    assert finish.objectName() == PRIMARY_BUTTON and finish.isEnabled()
    submissions = []
    wizard.set_finish_handler(lambda: submissions.append(True))
    press(page.court_fee_custom_input, Qt.Key.Key_Return, qapp)
    assert not submissions
    press(finish, Qt.Key.Key_Return, qapp)
    assert submissions == [True] and wizard.currentPage() is page


@pytest.mark.parametrize("case,change,field_name", [
    ("loan", lambda p: p.principal.clear(), "principal"),
    ("contract", lambda p: p.set_contract_role("buyer"), "buyer_subject_combo"),
    ("property", lambda p: p.house_area.clear(), "house_area"),
    ("labor", lambda p: p.court_name.clear(), "court_name"),
    ("labor_service", lambda p: p.work_content.clear(), "work_content"),
    ("child_support", lambda p: p.rep_confirmed.setChecked(False), "rep_confirmed"),
    ("rental", lambda p: p.set_rental_role("lessee"), "first_lessee_claim"),
])
def test_blocked_finish_uses_exact_gate_and_focuses_correct_field(qapp, case, change, field_name):
    wizard, presenter, page, finish = ready(qapp, case)
    claim = getattr(wizard, f"{case}_claim_page")
    change(claim)
    page.refresh_inline_preview()
    qapp.processEvents()
    model, choices = build_export_snapshot(wizard)
    notice = case_notice(case, model, choices)
    assert notice and notice.blocking
    assert page.first_blocking_review.message == notice.message
    assert finish.objectName() == SECONDARY_BUTTON and finish.isEnabled()
    assert presenter.attempt_finish() == presenter.FINISH_VALIDATION_FAILED
    calls = []
    wizard.set_finish_handler(lambda: calls.append(True))
    press(finish, Qt.Key.Key_Return, qapp)
    assert not calls and wizard.currentPage() is claim
    field = next(iter(claim._lessee_claim_checks.values())) if field_name == "first_lessee_claim" else getattr(claim, field_name)
    assert field.hasFocus(), (case, field_name, wizard.focusWidget())
    nav = claim.findChild(_ClaimSectionNavigation)
    assert nav._visible_sections[nav.section_combo.currentIndex()].isAncestorOf(field)


def test_missing_party_name_routes_to_actual_card_even_for_divorce(qapp):
    wizard, _, page, finish = ready(qapp, "divorce")
    card = wizard.party_page.defendant_widgets[0]
    card["name"].clear()
    page.refresh_inline_preview()
    qapp.processEvents()
    assert page.first_blocking_review.target == "party"
    assert finish.objectName() == SECONDARY_BUTTON
    calls = []
    wizard.set_finish_handler(lambda: calls.append(True))
    press(finish, Qt.Key.Key_Space, qapp)
    assert not calls and wizard.currentPage() is wizard.party_page
    assert card["name"].hasFocus()


def test_child_support_birth_problem_uses_truthful_plaintiff_group(qapp):
    wizard, _, page, finish = ready(qapp, "child_support")
    wizard.party_page.plaintiff_widgets[0]["birth"].clear()
    page.refresh_inline_preview()
    assert page.first_blocking_review.target == "party_plaintiff"
    press(finish, Qt.Key.Key_Space, qapp)
    assert wizard.currentPage() is wizard.party_page
    assert wizard.party_page.plaintiff_widgets[0]["name"].hasFocus()


def test_independent_preservation_gate_and_case_gate_are_both_visible(qapp):
    wizard, _, page, finish = ready(qapp, "loan")
    wizard.loan_claim_page.court_name.clear()
    page.preservation_checkbox.click()
    page.refresh_inline_preview()
    model, choices = build_export_snapshot(wizard)
    case_gate = case_notice("loan", model, choices)
    protection = preservation_notice(model)
    blocks = [item for item in page.review_panel._items if item.blocking]
    assert [item.message for item in blocks] == [case_gate.message, protection.message]
    assert len(blocks) == 2 and page.first_blocking_review.focus_key == "court_name"
    assert finish.objectName() == SECONDARY_BUTTON
    press(finish, Qt.Key.Key_Return, qapp)
    assert wizard.currentPage() is wizard.loan_claim_page and wizard.loan_claim_page.court_name.hasFocus()
    nav = wizard.loan_claim_page.findChild(_ClaimSectionNavigation)
    assert nav._visible_sections[nav.section_combo.currentIndex()].isAncestorOf(wizard.loan_claim_page.court_name)


def test_preservation_only_block_keeps_preview_and_never_calls_export(qapp, monkeypatch):
    wizard, _, page, finish = ready(qapp, "loan")
    page.preservation_checkbox.click()
    model, _ = build_export_snapshot(wizard)
    assert page.first_blocking_review.message == preservation_notice(model).message
    assert finish.objectName() == SECONDARY_BUTTON
    dialogs, submitted = [], []
    monkeypatch.setattr(page, "open_preservation_dialog", lambda **kwargs: dialogs.append(kwargs))
    wizard.set_finish_handler(lambda: submitted.append(True))
    press(finish, Qt.Key.Key_Return, qapp)
    assert len(dialogs) == 1 and not submitted and wizard.currentPage() is page
    page.preservation_checkbox.click()
    assert page.first_blocking_review is None and finish.objectName() == PRIMARY_BUTTON


def test_snapshot_failure_blocks_without_exposing_exception_and_routes_back(qapp, monkeypatch):
    from presenters import model_builder
    wizard, _, page, finish = ready(qapp, "loan")
    def fail(_):
        raise ValueError("sensitive synthetic exception")
    monkeypatch.setattr(model_builder, "build_export_snapshot", fail)
    page.refresh_inline_preview()
    assert page.first_blocking_review is not None
    assert "sensitive synthetic exception" not in page.first_blocking_review.message
    assert finish.objectName() == SECONDARY_BUTTON
    calls = []
    wizard.set_finish_handler(lambda: calls.append(True))
    press(finish, Qt.Key.Key_Return, qapp)
    assert not calls and wizard.currentPage() is wizard.loan_claim_page


@pytest.mark.parametrize("clear_selection", [False, True])
def test_unsupported_case_routes_to_selection_not_default_loan(qapp, monkeypatch, clear_selection):
    wizard, _, page, finish = ready(qapp, "rental")
    if clear_selection:
        wizard.case_selection_page.case_combo.setCurrentIndex(-1)
    original_selection = wizard.case_selection_page.case_combo.currentData()
    original = wizard.field
    monkeypatch.setattr(wizard, "field", lambda key: "unsupported-fixture" if key == "case_type" else original(key))
    page.refresh_inline_preview()
    assert page.first_blocking_review.target == "case"
    assert finish.objectName() == SECONDARY_BUTTON
    press(finish, Qt.Key.Key_Return, qapp)
    assert wizard.currentPage() is wizard.case_selection_page
    selection = wizard.case_selection_page
    cards = [card for _, card in selection._case_cards if card.isVisible() and card.isEnabled()]
    assert wizard.focusWidget() in cards
    assert selection.case_combo.currentData() == original_selection
    assert len([card for card in cards if card.isChecked()]) == (0 if clear_selection else 1)


def test_compact_review_summary_remains_above_scroll_and_finish_visible(qapp):
    wizard, _, page, finish = ready(qapp, "loan")
    wizard.setMinimumSize(944, 472)
    wizard.resize(944, 472)
    page.preservation_checkbox.click()
    qapp.processEvents()
    left = page.workbench_splitter.widget(0)
    left.verticalScrollBar().setValue(left.verticalScrollBar().maximum())
    qapp.processEvents()
    assert page.review_summary.isVisible() and finish.isVisible()
    assert not left.isAncestorOf(page.review_summary)
    assert page.review_summary.height() <= 60
    assert page.directory.state_summary in page.review_summary.text()
    assert left.horizontalScrollBar().maximum() == 0
    assert wizard.height() == 472 and wizard.width() == 944



def test_fixed_summary_follows_current_result_without_changing_gate(qapp, tmp_path):
    wizard, _, page, finish = ready(qapp, "loan")
    assert page.directory.state_summary in page.review_summary.text()
    page.show_export_result(str(tmp_path), ["synthetic.docx"])
    qapp.processEvents()
    assert page.directory.state_summary in page.review_summary.text()
    assert page.first_blocking_review is None and finish.objectName() == PRIMARY_BUTTON
    page.directory.show_export_failure("synthetic failure")
    qapp.processEvents()
    assert page.directory.state_summary in page.review_summary.text()
    # Prior I/O failure is a result status, never an invented legal gate.
    assert page.first_blocking_review is None and finish.objectName() == PRIMARY_BUTTON
