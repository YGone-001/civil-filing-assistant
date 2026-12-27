# File: tests/test_required_markers.py
# Purpose: Required-field markers must match what each page's own gate enforces.
# Encoding: UTF-8
"""The red ``*`` on a form label is a promise: fill this in or you cannot move on.

That promise is only worth something if the marker and the page's own validator
agree, so this module audits both directions in a prepared state:

* a marked field must actually be enforced (blanking it must block the page);
* a visible enforced field must be marked — except for the handful pinned in
  :data:`EXPECTED_UNMARKED`, each with the reason it is not a required field.

A page that gains or loses a required field therefore fails here until the label
is updated (or the exception is re-justified), which is what keeps the markers
from drifting away from ``utils/*_security.py`` and the page evaluators.

The audit blanks one field at a time and restores it, so it never leaves a page
in a broken state.
"""

import pytest
from PySide6.QtWidgets import (
    QComboBox,
    QFormLayout,
    QGridLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QRadioButton,
    QTextEdit,
    QWidget,
)

from helpers import CASE_TYPES, make_wizard, prepare_case
from views.main_window import LawsuitWizard

CLAIM_PAGE_ID = {
    "loan": "PAGE_LOAN_CLAIM",
    "contract": "PAGE_CONTRACT_CLAIM",
    "property": "PAGE_PROPERTY_CLAIM",
    "labor": "PAGE_LABOR_CLAIM",
    "divorce": "PAGE_DIVORCE_CLAIM",
    "rental": "PAGE_RENTAL_CLAIM",
    "child_support": "PAGE_CHILD_SUPPORT_CLAIM",
    "labor_service": "PAGE_LABOR_SERVICE_CLAIM",
}

#: Visible fields the audit reports as enforced but that must stay unmarked.
#: Each entry is a deliberate decision, not an oversight.
EXPECTED_UNMARKED = {
    # 催款时间 / 催款方式 are a pair: the validator requires both or neither
    # ("未催款的可以不填"), so neither is individually required.
    "loan": {"催款时间:", "催款方式:"},
}

#: The same, for the labour "not yet applied for arbitration" branch.
EXPECTED_UNMARKED_LABOR_NOT_APPLIED: set[str] = set()


# --------------------------------------------------------------------------- #
# Audit mechanics
# --------------------------------------------------------------------------- #


def _field_inputs(cell):
    """Return the input widgets a form cell holds (directly or wrapped)."""
    if cell is None:
        return []
    if isinstance(cell, (QLineEdit, QComboBox, QTextEdit, QPlainTextEdit, QRadioButton)):
        return [cell]
    return [
        child
        for child in cell.findChildren(QWidget)
        if isinstance(child, (QLineEdit, QComboBox, QTextEdit, QPlainTextEdit, QRadioButton))
    ]


def _blank_one(widget):
    """Put *widget* into a reachable unanswered state.

    Returns a restore callable, or ``None`` when the control has no such state.
    A dropdown with no blank/unconfirmed item is always answered (the loan
    disbursement-mode selector is the example), so forcing it to index -1 would
    test a state the UI never offers.
    """
    if isinstance(widget, QLineEdit):
        old = widget.text()
        widget.setText("")
        return lambda: widget.setText(old)
    if isinstance(widget, QComboBox):
        old = widget.currentIndex()
        unknown = next(
            (index for index in range(widget.count()) if widget.itemData(index) is None),
            None,
        )
        if unknown is None or unknown == old:
            return None
        widget.setCurrentIndex(unknown)
        return lambda: widget.setCurrentIndex(old)
    if isinstance(widget, (QTextEdit, QPlainTextEdit)):
        old = widget.toPlainText()
        widget.setPlainText("")
        return lambda: widget.setPlainText(old)
    return None


def _blank_radios(radios):
    """Answer a radio row with its explicit 未确认 option; ``None`` if it has none.

    A row without an "unconfirmed" option cannot be put back into an unanswered
    state from the outside, so it is skipped rather than guessed at.
    """
    unknown = next((radio for radio in radios if "未确认" in radio.text()), None)
    if unknown is None:
        return None
    checked = [radio for radio in radios if radio.isChecked()]
    unknown.setChecked(True)

    def restore():
        for radio in checked:
            radio.setChecked(True)

    return restore


def _gate_refuses(page):
    """Whether the page would refuse to advance right now."""
    if not page.isComplete():
        return True
    try:
        return not page.validatePage()
    except Exception:
        return True


def _is_visible(widget):
    current = widget
    while current is not None:
        if current.isHidden():
            return False
        current = current.parentWidget()
    return True


def _iter_label_fields(page):
    """Yield ``(label, targets)`` for labelled inputs in grids and nested forms."""
    for grid in page.findChildren(QGridLayout):
        for row in range(grid.rowCount()):
            for column in range(grid.columnCount()):
                item = grid.itemAtPosition(row, column)
                label = item.widget() if item else None
                if not isinstance(label, QLabel):
                    continue
                text = label.property("plainLabelText") or label.text()
                cell_item = grid.itemAtPosition(row, column + 1)
                cell = cell_item.widget() if cell_item else None
                targets = _field_inputs(cell)
                if not targets:
                    continue
                yield label, targets

    # QFormLayout rows are not covered by the grid walk. They hold real required
    # inputs (remaining principal, guarantor details) and the loan page creates
    # some of them only after initializePage, so they must be part of the audit.
    for form in page.findChildren(QFormLayout):
        for row in range(form.rowCount()):
            label_item = form.itemAt(row, QFormLayout.ItemRole.LabelRole)
            field_item = form.itemAt(row, QFormLayout.ItemRole.FieldRole)
            label = label_item.widget() if label_item is not None else None
            field = field_item.widget() if field_item is not None else None
            if not isinstance(label, QLabel):
                continue
            targets = _field_inputs(field)
            if targets:
                yield label, targets


def audit_required_markers(page):
    """Return ``(label_text, marked, enforced, visible)`` for every labelled field."""
    rows = []
    seen = set()
    for label, targets in _iter_label_fields(page):
        key = (id(label), tuple(id(target) for target in targets))
        if key in seen:
            continue
        seen.add(key)
        text = label.property("plainLabelText") or label.text()
        visible = _is_visible(targets[0])

        radios = [widget for widget in targets if isinstance(widget, QRadioButton)]
        others = [widget for widget in targets if not isinstance(widget, QRadioButton)]
        restores = []

        # Blanking a control must not trigger its change handlers: a combo that
        # switches branch would otherwise rewrite the page state halfway
        # through the audit. The gate reads widget values directly, so the
        # blocked state is still a faithful "user left it unanswered" probe.
        previous_blocked = [(widget, widget.signalsBlocked()) for widget in targets]
        for widget in targets:
            widget.blockSignals(True)
        try:
            skipped = False
            if radios:
                restore = _blank_radios(radios)
                if restore is None:
                    skipped = True
                else:
                    restores.append(restore)
            if not skipped:
                for widget in others:
                    restore = _blank_one(widget)
                    if restore is None:
                        skipped = True
                        break
                    restores.append(restore)
            if skipped:
                for restore in reversed(restores):
                    restore()
                continue

            enforced = _gate_refuses(page)
            for restore in reversed(restores):
                restore()
        finally:
            for widget, was_blocked in previous_blocked:
                widget.blockSignals(was_blocked)

        rows.append((text, "*" in text, enforced, visible))
    return rows


def _assert_markers_match_gate(page, expected_unmarked, context):
    rows = audit_required_markers(page)
    assert rows, f"{context}: the audit found no labelled fields"

    marked_but_optional = {
        label for label, marked, enforced, visible in rows if marked and visible and not enforced
    }
    assert not marked_but_optional, (
        f"{context}: marked as required but the gate does not enforce it: "
        f"{sorted(marked_but_optional)}"
    )

    enforced_unmarked = {
        label for label, marked, enforced, visible in rows if enforced and visible and not marked
    }
    assert enforced_unmarked == expected_unmarked, (
        f"{context}: enforced-but-unmarked fields changed: {sorted(enforced_unmarked)} "
        f"(expected {sorted(expected_unmarked)})"
    )


# --------------------------------------------------------------------------- #
# Tests
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("case_type", CASE_TYPES)
def test_markers_match_the_page_gate(qapp, case_type):
    """Every marker is enforced, and every visible enforced field is marked."""
    wizard, _ = make_wizard()
    try:
        # setCurrentId() only works on a started wizard.
        wizard.show()
        prepare_case(wizard, case_type)
        wizard.setCurrentId(getattr(wizard, CLAIM_PAGE_ID[case_type]))
        qapp.processEvents()
        page = wizard.currentPage()

        assert not _gate_refuses(page), "the prepared state must pass its own gate"
        _assert_markers_match_gate(
            page, EXPECTED_UNMARKED.get(case_type, set()), f"{case_type} (default branch)"
        )
    finally:
        wizard.close_without_prompt()


def test_markers_match_the_gate_before_arbitration_is_applied_for(qapp):
    """The labour "not yet applied" branch exports an arbitration application."""
    wizard = LawsuitWizard(demo_mode=True, demo_labor_status="not_applied")
    try:
        wizard.show()
        wizard.fill_template_data(notify=False)
        wizard.setCurrentId(wizard.PAGE_LABOR_CLAIM)
        qapp.processEvents()
        page = wizard.labor_claim_page

        assert not _gate_refuses(page), "the demo state must pass its own gate"
        _assert_markers_match_gate(
            page, EXPECTED_UNMARKED_LABOR_NOT_APPLIED, "labor (not applied)"
        )
    finally:
        wizard.close_without_prompt()


def test_markers_match_gate_on_contract_buyer_branch(qapp):
    """The buyer role has its own required fields; the default audit only saw the seller."""
    from test_v15_contract_buyer_a4 import _populate_buyer_wizard

    wizard, _ = make_wizard()
    try:
        wizard.show()
        _populate_buyer_wizard(wizard)
        wizard.setCurrentId(wizard.PAGE_CONTRACT_CLAIM)
        qapp.processEvents()
        page = wizard.contract_claim_page
        assert not _gate_refuses(page)
        _assert_markers_match_gate(page, set(), "contract buyer")
    finally:
        wizard.close_without_prompt()


def test_contract_delivery_date_marker_follows_delivery_state(qapp):
    """The date is mandatory only while '已交货' is confirmed."""
    wizard, _ = make_wizard()
    try:
        wizard.show()
        prepare_case(wizard, "contract")
        wizard.setCurrentId(wizard.PAGE_CONTRACT_CLAIM)
        qapp.processEvents()
        page = wizard.contract_claim_page
        assert page.del_yes.isChecked()
        assert "*" in page._delivery_date_label.property("plainLabelText")

        page.del_unknown.setChecked(True)
        page.delivery_date.setText("")
        qapp.processEvents()
        assert "*" not in page._delivery_date_label.property("plainLabelText")
        assert "必填" not in page.delivery_date.accessibleDescription()
        assert not _gate_refuses(page)

        page.del_yes.setChecked(True)
        qapp.processEvents()
        assert "*" in page._delivery_date_label.property("plainLabelText")
        assert _gate_refuses(page)
    finally:
        wizard.close_without_prompt()


def test_contract_buyer_paid_marker_follows_selected_claims(qapp):
    """The paid total is not required when no refund/price-reduction claim is chosen."""
    from models.constants import BUYER_CLAIM_TERMINATION
    from test_v15_contract_buyer_a4 import _populate_buyer_wizard

    wizard, _ = make_wizard()
    try:
        wizard.show()
        page = _populate_buyer_wizard(wizard)
        assert "*" in page._buyer_paid_label.property("plainLabelText")
        page.set_buyer_claims([BUYER_CLAIM_TERMINATION])
        page.buyer_paid_amount.setText("")
        wizard.setCurrentId(wizard.PAGE_CONTRACT_CLAIM)
        qapp.processEvents()
        assert "*" not in page._buyer_paid_label.property("plainLabelText")
        assert "必填" not in page.buyer_paid_amount.accessibleDescription()
        assert not _gate_refuses(page)
    finally:
        wizard.close_without_prompt()


def test_markers_match_gate_on_rental_lessee_branch(qapp, monkeypatch, tmp_path):
    """The lessee role leaves the six contract basics optional; markers must follow it."""
    from test_v13_rental_lessee_and_c4 import _setup_rental_lessee_wizard

    wizard, _presenter, _home = _setup_rental_lessee_wizard(monkeypatch, tmp_path)
    try:
        wizard.show()
        wizard.setCurrentId(wizard.PAGE_RENTAL_CLAIM)
        qapp.processEvents()
        page = wizard.rental_claim_page
        assert not _gate_refuses(page)
        _assert_markers_match_gate(page, set(), "rental lessee")
    finally:
        wizard.close_without_prompt()


def test_markers_match_gate_on_other_labor_procedure_states(qapp):
    """Final award, refusal and both overdue states have their own conditionally required rows."""
    from helpers import prepare_case

    for state, setup in (
        ("final_award", None),
        ("not_accepted", "refusal"),
        ("acceptance_overdue", "overdue"),
        ("award_overdue", "overdue"),
    ):
        wizard, _ = make_wizard()
        try:
            wizard.show()
            prepare_case(wizard, "labor")
            wizard.setCurrentId(wizard.PAGE_LABOR_CLAIM)
            qapp.processEvents()
            page = wizard.labor_claim_page
            page.procedure_combo.setCurrentIndex(
                page.procedure_combo.findData(state)
            )
            qapp.processEvents()
            if setup == "refusal":
                buttons = list(page.refusal_group.buttons())
                buttons[0].setChecked(True)
            elif setup == "overdue":
                page.delay_no.setChecked(True)
                page.arb_application_date.setText("2024-01-05")
                page.arb_acceptance_date.setText("2024-01-10")
            qapp.processEvents()

            assert not _gate_refuses(page), state
            _assert_markers_match_gate(page, set(), f"labor ({state})")
        finally:
            wizard.close_without_prompt()


def test_optional_groups_do_not_advertise_inactive_required_fields(qapp):
    wizard, _ = make_wizard()
    try:
        loan = wizard.loan_claim_page
        assert loan._repayment_label.isHidden()
        loan.repayment_yes.setChecked(True)
        assert not loan._repayment_label.isHidden()
        loan.repayment_no.setChecked(True)
        assert loan._repayment_label.isHidden()

        divorce = wizard.divorce_claim_page
        assert "必填" not in divorce.child_name.accessibleDescription()
        for edit, value in (
            (divorce.support_monthly, "500"),
            (divorce.child_birthday, "2020-01-01"),
            (divorce.custody_preference, "由原告抚养"),
        ):
            edit.setText(value)
            assert "必填" in divorce.child_name.accessibleDescription()
            assert "*" in divorce._child_name_label.property("plainLabelText")
            edit.clear()
            assert "必填" not in divorce.child_name.accessibleDescription()
    finally:
        wizard.deleteLater()


def test_markers_match_gate_on_loan_repayment_branch(qapp):
    """The demo repayment branch requires 剩余未还本金 and 还款明细 — once hidden labels."""
    wizard = LawsuitWizard(demo_mode=True, demo_loan_repayment=True)
    try:
        wizard.show()
        wizard.fill_template_data(notify=False)
        wizard.setCurrentId(wizard.PAGE_LOAN_CLAIM)
        qapp.processEvents()
        page = wizard.loan_claim_page
        assert not _gate_refuses(page)
        _assert_markers_match_gate(page, EXPECTED_UNMARKED["loan"], "loan (repayment)")
    finally:
        wizard.close_without_prompt()


def test_markers_match_gate_on_loan_multi_disbursement_branch(qapp):
    from test_v16_loan_multi_disbursement_a5 import _populate_multi_loan_wizard

    for with_repayment in (False, True):
        wizard, _ = make_wizard()
        try:
            wizard.show()
            page = _populate_multi_loan_wizard(wizard, with_repayment=with_repayment)
            wizard.setCurrentId(wizard.PAGE_LOAN_CLAIM)
            qapp.processEvents()
            assert not _gate_refuses(page)
            _assert_markers_match_gate(
                page,
                EXPECTED_UNMARKED["loan"],
                f"loan (multi, repayment={with_repayment})",
            )
        finally:
            wizard.close_without_prompt()


def test_markers_match_gate_on_loan_guarantor_branch(qapp):
    """Nested QFormLayout guarantor rows are now part of the audit."""
    from test_v17_loan_guarantor_a5 import _populate_guarantor_wizard

    wizard, _ = make_wizard()
    try:
        wizard.show()
        page, _state = _populate_guarantor_wizard(wizard)
        wizard.setCurrentId(wizard.PAGE_LOAN_CLAIM)
        qapp.processEvents()
        assert not _gate_refuses(page)
        _assert_markers_match_gate(page, set(), "loan (guarantor)")
    finally:
        wizard.close_without_prompt()


def test_markers_match_gate_on_child_support_increase_branch(qapp, monkeypatch, tmp_path):
    """Increase-standard and adult-high-school states gate on fields the default state hides."""
    from test_child_support_phase2 import _setup_adult_hs_wizard
    from utils.child_support_security import CLAIM_MODE_INCREASE

    wizard, _presenter, _home = _setup_adult_hs_wizard(
        monkeypatch, tmp_path, claim_mode=CLAIM_MODE_INCREASE
    )
    try:
        wizard.show()
        wizard.setCurrentId(wizard.PAGE_CHILD_SUPPORT_CLAIM)
        qapp.processEvents()
        page = wizard.child_support_claim_page
        assert not _gate_refuses(page)
        _assert_markers_match_gate(page, set(), "child_support (adult, increase)")
    finally:
        wizard.close_without_prompt()


def test_child_support_prior_monthly_marker_is_state_dependent(qapp, monkeypatch, tmp_path):
    """'原未明确约定标准' does not require a prior amount, so the star must disappear."""
    from test_child_support_phase2 import _setup_adult_hs_wizard
    from utils.child_support_security import (
        CLAIM_MODE_INCREASE,
        PRIOR_INSTRUMENT_NO_STANDARD,
    )

    wizard, _presenter, _home = _setup_adult_hs_wizard(
        monkeypatch, tmp_path, claim_mode=CLAIM_MODE_INCREASE
    )
    try:
        wizard.show()
        wizard.setCurrentId(wizard.PAGE_CHILD_SUPPORT_CLAIM)
        qapp.processEvents()
        page = wizard.child_support_claim_page
        idx = page.prior_instrument_combo.findData(PRIOR_INSTRUMENT_NO_STANDARD)
        page.prior_instrument_combo.setCurrentIndex(idx)
        page.prior_monthly_amount.setText("")
        qapp.processEvents()
        assert not _gate_refuses(page), "原未明确约定标准时不应要求原定金额"
        assert "*" not in page._prior_monthly_label.property("plainLabelText")
        assert "必填" not in page.prior_monthly_amount.accessibleDescription()
    finally:
        wizard.close_without_prompt()


def test_rental_shared_basics_stay_required_for_both_roles(qapp):
    """Both rental roles pass the same require_required_fields block for the six basics."""
    wizard, _ = make_wizard()
    try:
        wizard.show()
        prepare_case(wizard, "rental")
        wizard.setCurrentId(wizard.PAGE_RENTAL_CLAIM)
        qapp.processEvents()
        page = wizard.rental_claim_page

        for role in ("lessor", "lessee"):
            page.set_rental_role(role)
            qapp.processEvents()
            assert "*" in page._address_label.property("plainLabelText"), role
            # The marker must never reach the accessible name of the input.
            assert page.property_address.accessibleName() == "房屋地址"
            assert "必填" in page.property_address.accessibleDescription(), role
        # A field that only exists for the lessor keeps its marker even while
        # hidden: it is still required the moment the lessor pathway is chosen.
        assert "*" in page._lease_status_label.property("plainLabelText")
    finally:
        wizard.close_without_prompt()


def test_branch_dependent_labels_keep_their_marker(qapp):
    """Labels whose wording changes with the branch are re-rendered with the marker."""
    from models.constants import CLAIM_MODE_INCREASE
    from utils.labor_security import PROCEDURE_NOT_ACCEPTED

    wizard, _ = make_wizard()
    try:
        wizard.show()
        prepare_case(wizard, "labor")
        wizard.setCurrentId(wizard.PAGE_LABOR_CLAIM)
        qapp.processEvents()
        labor = wizard.labor_claim_page
        labor.procedure_combo.setCurrentIndex(
            labor.procedure_combo.findData(PROCEDURE_NOT_ACCEPTED)
        )
        qapp.processEvents()
        receipt = labor._receipt_label.property("plainLabelText")
        assert "不予受理" in receipt and "*" in receipt

        prepare_case(wizard, "child_support")
        wizard.setCurrentId(wizard.PAGE_CHILD_SUPPORT_CLAIM)
        qapp.processEvents()
        child_support = wizard.child_support_claim_page
        child_support.set_claim_mode(CLAIM_MODE_INCREASE)
        qapp.processEvents()
        assert "*" in child_support._divorce_date_label.property("plainLabelText")
        assert "裁判" in child_support._divorce_date_label.property("plainLabelText")
    finally:
        wizard.close_without_prompt()


@pytest.mark.parametrize("case_type", CASE_TYPES)
def test_required_marker_never_leaks_into_an_accessible_name(qapp, case_type):
    """The marker is punctuation, not a name: screen readers must not read it."""
    wizard, _ = make_wizard()
    try:
        # setCurrentId() only works on a started wizard.
        wizard.show()
        prepare_case(wizard, case_type)
        wizard.setCurrentId(getattr(wizard, CLAIM_PAGE_ID[case_type]))
        qapp.processEvents()
        page = wizard.currentPage()

        for widget in page.findChildren(QWidget):
            name = widget.accessibleName()
            if name:
                assert "*" not in name, f"{case_type}: accessible name carries a marker: {name}"
    finally:
        wizard.close_without_prompt()
