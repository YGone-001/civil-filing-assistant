"""F3 lossless Qt input and collection boundaries."""

import pytest
from PySide6.QtWidgets import QLineEdit

from drafts.errors import DraftValidationError
from drafts.schema import MAX_REPAYMENT_ROWS, MAX_EVIDENCE_ROWS
from helpers import make_wizard, prepare_case
from models.constants import (
    LOAN_DISBURSEMENT_MULTIPLE, MAX_DISBURSEMENT_ROWS, MAX_LABOR_SERVICE_PAYMENTS,
    PRESERVATION_TEXT_LIMITS, PRESERVATION_CLUE_TEXT_LIMITS,
)


def _settle(qapp):
    for _ in range(5):
        qapp.processEvents()


@pytest.mark.parametrize("case,table,button,setter,keys,maximum", [
    ("loan", "repayment_table", "add_repayment_btn", "set_repayment_rows",
     ("date","amount","method","note"), MAX_REPAYMENT_ROWS),
    ("loan", "disbursement_table", "add_disbursement_btn", "set_disbursement_rows",
     ("date","amount","method","voucher"), MAX_DISBURSEMENT_ROWS),
    ("labor_service", "payment_table", "add_payment_btn", "set_payment_rows",
     ("date","amount","method","note"), MAX_LABOR_SERVICE_PAYMENTS),
    ("child_support", "payment_table", "add_payment_btn", "set_payment_rows",
     ("date","amount","method","note"), MAX_REPAYMENT_ROWS),
])
def test_production_ledger_button_and_restore_reject_excess_without_loss(
        qapp, dialog_recorder, case, table, button, setter, keys, maximum):
    wizard, _ = make_wizard()
    try:
        prepare_case(wizard, case)
        page = getattr(wizard, case + "_claim_page")
        if table == "disbursement_table":
            page.set_disbursement_mode(LOAN_DISBURSEMENT_MULTIPLE)
        if table == "repayment_table":
            page.repayment_yes.setChecked(True)
        rows = [{key: ("1" if key == "amount" else "") for key in keys} for _ in range(maximum)]
        set_rows = getattr(page, setter)
        set_rows(rows)
        view = getattr(page, table)
        assert view.rowCount() == maximum
        def snapshot():
            return tuple(tuple(view.item(r,c).text() for c in range(view.columnCount()))
                         for r in range(view.rowCount()))
        before = snapshot()
        dialog_recorder.clear()
        getattr(page, button).click()
        assert view.rowCount() == maximum
        assert snapshot() == before
        assert any(entry["kind"] == "warning" for entry in dialog_recorder)
        with pytest.raises(DraftValidationError):
            set_rows(rows + [rows[-1]])
        assert snapshot() == before
        bad = dict(rows[0], method="X"*101)
        with pytest.raises(DraftValidationError):
            set_rows([rows[0], bad])
        assert snapshot() == before
    finally:
        wizard.deleteLater()


def test_credit_atomic_rejection_and_nonbmp_fields(qapp):
    wizard, _ = make_wizard()
    try:
        prepare_case(wizard, "loan")
        card = wizard.party_page.plaintiff_widgets[0]
        nonbmp = chr(0x20000)
        card["id"].setText(nonbmp * 100)
        assert card["id"].text() == nonbmp * 100
        card["name"].setText("N"*201)
        assert card["name"].text() == "N"*201  # explicit save/export check, no clipping
        credit = card["credit_code"]
        credit.setText("ABC")
        rejected = []
        credit.inputRejected.connect(lambda: rejected.append(True))
        for content in ("Z"*19, nonbmp*10):
            credit.selectAll()
            credit.insert(content)
            assert credit.text() == "ABC"
        assert len(rejected) == 2
        credit.selectAll()
        credit.insert(nonbmp*9)
        assert credit.text() == nonbmp*9
        page = wizard.party_page
        page.agent_authority_edit.setText(nonbmp*150)
        assert page.agent_authority_edit.text() == nonbmp*150
        wizard.child_support_claim_page.prior_case_no.setText(nonbmp * 2000)
        wizard.child_support_claim_page.increase_effective_date.setText(nonbmp * 2000)
        wizard.rental_claim_page.prepaid_period.setText(nonbmp * 2000)
        assert all(field.text() == nonbmp*2000 for field in (
            wizard.child_support_claim_page.prior_case_no,
            wizard.child_support_claim_page.increase_effective_date,
            wizard.rental_claim_page.prepaid_period))
    finally:
        wizard.deleteLater()


def test_evidence_collection_atomic_restore_and_editor_preserves_overlong(qapp):
    wizard, _ = make_wizard()
    try:
        prepare_case(wizard, "loan")
        wizard.show()
        wizard.setCurrentId(wizard.PAGE_EVIDENCE)
        _settle(qapp)
        page = wizard.evidence_page
        rows = [{"name": f"Row {index}", "target": "Purpose", "suggested": False}
                for index in range(MAX_EVIDENCE_ROWS)]
        page.restore_evidence("loan", page.USER_MODIFIED, rows)
        before = page.snapshot_evidence("loan")
        page.add_row("Excess", "Purpose", auto_edit=False)
        assert page.snapshot_evidence("loan") == before
        with pytest.raises(DraftValidationError):
            page.restore_evidence("loan", page.USER_MODIFIED, rows + [rows[-1]])
        with pytest.raises(DraftValidationError):
            page.restore_evidence("loan", page.USER_MODIFIED, [dict(rows[0], name="X"*501)])
        with pytest.raises(DraftValidationError):
            page.restore_evidence("loan", page.USER_MODIFIED, [{"name":"Missing flag"}])
        assert page.snapshot_evidence("loan") == before
        table = page.table
        item = table.item(0,0)
        table.setCurrentItem(item)
        table.editItem(item)
        _settle(qapp)
        editor = qapp.focusWidget()
        assert isinstance(editor, QLineEdit)
        raw = "X"*33000
        editor.selectAll()
        editor.insert(raw)
        assert editor.text() == raw
        assert page._settle_active_editor()
        assert item.text() == raw
    finally:
        wizard.hide()
        wizard.deleteLater()


def test_preservation_long_text_not_sliced_and_incomplete_valid_length_can_save(qapp, dialog_recorder):
    from models.preservation import default_preservation_dict
    from views.preservation_dialog import PreservationConfigDialog

    wizard, _ = make_wizard()
    try:
        prepare_case(wizard, "loan")
        dialog = PreservationConfigDialog(wizard, default_preservation_dict())
        cap = PRESERVATION_TEXT_LIMITS["guarantee_detail"]
        raw = chr(0x20000) * (cap+1)
        dialog.guarantee_detail_edit.setPlainText(raw)
        assert dialog.get_data()["guarantee_detail"] == raw
        assert not dialog.save_btn.isEnabled()
        assert not dialog.length_notice.isHidden()
        assert not dialog.scroll_area.isAncestorOf(dialog.length_status_label)
        assert "担保说明" in dialog.length_status_label.text() and str(cap) in dialog.length_status_label.text()
        dialog.show()
        qapp.processEvents()
        dialog.length_focus_btn.click()
        qapp.processEvents()
        assert dialog.focusWidget() is dialog.guarantee_detail_edit
        dialog_recorder.clear()
        dialog.accept()
        assert dialog.result() == 0
        assert any(entry["kind"] == "warning" for entry in dialog_recorder)
        dialog.guarantee_detail_edit.setPlainText(raw[:-1])
        assert dialog.get_data()["guarantee_detail"] == raw[:-1]
        assert dialog.save_btn.isEnabled()  # existing incomplete-save contract
        assert dialog.length_notice.isHidden() and not dialog.length_status_label.text()
        clue = dialog.add_clue_row()
        ident = chr(0x20000)*PRESERVATION_CLUE_TEXT_LIMITS["identifier"]
        clue["identifier"].setText(ident)
        assert dialog.get_clue_rows()[-1]["identifier"] == ident
        clue["identifier"].setText(ident+"X")
        assert dialog.get_clue_rows()[-1]["identifier"] == ident+"X"
        assert not dialog.save_btn.isEnabled()
        assert not dialog.length_notice.isHidden() and "财产线索第 1 行" in dialog.length_status_label.text()
        # Retained hidden branch: the locator points to the existing selector
        # without silently changing the applicant's chosen clue mode.
        before_mode = dialog.get_data()["clues_mode"]
        dialog.length_focus_btn.click()
        qapp.processEvents()
        if not clue["identifier"].isVisibleTo(dialog):
            assert dialog.focusWidget() is dialog.clues_mode_specific
            assert dialog.get_data()["clues_mode"] == before_mode
            dialog.clues_mode_specific.click()
            qapp.processEvents()
            dialog.length_focus_btn.click()
            qapp.processEvents()
        assert dialog.focusWidget() is clue["identifier"]
        assert clue["identifier"].text() == ident+"X"
        clue["identifier"].setText(ident)
        dialog.accept()
        assert dialog.result() == 1
        dialog.deleteLater()
    finally:
        wizard.deleteLater()
def test_specialized_record_restores_reject_excess_before_mutation(qapp):
    wizard, _ = make_wizard()
    try:
        prepare_case(wizard, "loan")
        loan = wizard.loan_claim_page
        rental = wizard.rental_claim_page
        child = wizard.child_support_claim_page
        loan.restore_guarantor_rows([{"guarantee_scope": "Original guarantee"}])
        rental.restore_obligation_rows([{"scope": "Original obligation"}])
        child.set_statutory_rep_data([{"name": "Original representative"}])
        before_loan = loan.get_guarantor_rows(for_draft=True)
        before_rental = rental.get_obligation_rows(for_draft=True)
        before_child = child.get_statutory_rep_data(for_draft=True)
        assert before_loan[0]["guarantee_scope"] == "Original guarantee"
        assert before_rental[0]["scope"] == "Original obligation"
        assert before_child[0]["name"] == "Original representative"
        with pytest.raises(DraftValidationError):
            loan.restore_guarantor_rows([{"guarantee_scope": "Changed"}, {}])
        with pytest.raises(DraftValidationError):
            rental.restore_obligation_rows([{"scope": "Changed"}, {}])
        with pytest.raises(DraftValidationError):
            child.set_statutory_rep_data([{"name":"Changed"}, {"name":"Excess"}])
        assert loan.get_guarantor_rows(for_draft=True) == before_loan
        assert rental.get_obligation_rows(for_draft=True) == before_rental
        assert child.get_statutory_rep_data(for_draft=True) == before_child
    finally:
        wizard.deleteLater()
