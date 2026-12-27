# File: tests/test_case_type_fail_closed.py
# Purpose: Unknown case types must fail closed everywhere (P1-02 / D-01).
# Encoding: UTF-8
"""Regression coverage for the supported-case registry.

An unknown, empty, missing or mistyped case identifier used to silently fall
back to a loan case in both model building and wizard routing. It must now
raise/fail closed instead, and the presenter must classify it as a validation
failure so no document for a wrong category can ever be exported.
"""

from types import SimpleNamespace

import pytest

from helpers import make_wizard, set_parties
from models.case_model import (
    ChildSupportCaseModel,
    ContractCaseModel,
    DivorceCaseModel,
    LaborCaseModel,
    LaborServiceCaseModel,
    LoanCaseModel,
    PropertyCaseModel,
    RentalCaseModel,
)
from presenters.model_builder import (
    SUPPORTED_CASE_TYPES,
    UnsupportedCaseTypeError,
    _model_for,
    build_case_model,
    is_supported_case_type,
)


def _fake_view(case_type):
    return SimpleNamespace(
        field=lambda name: case_type if name == "case_type" else "",
        party_page=SimpleNamespace(
            get_party_data=lambda: {"plaintiffs": [], "defendants": []},
            get_agent_data=lambda: None,
        ),
        evidence_page=SimpleNamespace(
            get_evidence_items=lambda: [],
            get_exportable_evidence_items=lambda: [],
        ),
        loan_claim_page=SimpleNamespace(
            get_disbursement_mode=lambda: "single",
            get_disbursement_rows=lambda: [],
            get_guarantor_mode=lambda: "none",
            get_guarantor_rows=lambda: [],
            get_has_iou=lambda: None,
            get_has_repayment=lambda: None,
            get_repayment_rows=lambda: [],
        ),
        contract_claim_page=SimpleNamespace(
            get_flags=lambda: {"is_delivered": None, "is_signed": None},
            get_penalty_calc_basis=lambda: None,
            get_contract_role=lambda: None,
            get_buyer_subject_type=lambda: None,
            get_buyer_delivery_status=lambda: None,
            get_buyer_breach_type=lambda: None,
            get_buyer_quality_notified=lambda: None,
            get_buyer_termination_basis=lambda: None,
            get_buyer_claims=lambda: (),
        ),
        labor_claim_page=SimpleNamespace(
            get_has_no_contract=lambda: None,
            get_labor_procedure=lambda: None,
            get_refusal_ground=lambda: None,
            get_labor_role=lambda: None,
            get_delay_exception=lambda: None,
            get_termination_claim=lambda: None,
            get_termination_basis=lambda: None,
            get_has_unpaid_annual_leave=lambda: None,
        ),
        rental_claim_page=SimpleNamespace(
            get_rental_role=lambda: "lessor",
            get_obligation_rows=lambda: [],
            get_lease_status=lambda: None,
            get_property_returned=lambda: None,
            get_payment_status=lambda: None,
            get_lessee_claims=lambda: (),
            get_deposit_paid=lambda: None,
            get_deposit_refund_status=lambda: None,
            get_premises_delivered=lambda: None,
            get_lessee_termination_basis=lambda: None,
        ),
        child_support_claim_page=SimpleNamespace(
            get_claim_mode=lambda: None,
            get_plaintiff_capacity=lambda: None,
            get_adult_hs_enrolled=lambda: None,
            get_adult_independent=lambda: None,
            get_divorce_registered=lambda: None,
            get_enforcement_basis=lambda: None,
            get_prior_instrument=lambda: None,
            get_increase_grounds=lambda: (),
            get_payment_rows=lambda: [],
            get_statutory_rep_data=lambda **kwargs: [],
        ),
        labor_service_claim_page=SimpleNamespace(
            get_is_not_labor_relation=lambda: None,
            get_no_personal_injury=lambda: None,
            get_no_construction_project=lambda: None,
            get_has_settlement_doc=lambda: None,
            get_has_partial_payment=lambda: None,
            get_ls_interest_mode=lambda: "none",
            get_payment_rows=lambda: [],
        ),
    )


def test_supported_registry_matches_eight_case_types():
    assert SUPPORTED_CASE_TYPES == frozenset(
        {"loan", "contract", "property", "labor", "divorce", "rental", "child_support", "labor_service"}
    )


@pytest.mark.parametrize(
    "case_type,cls",
    [
        ("loan", LoanCaseModel),
        ("contract", ContractCaseModel),
        ("property", PropertyCaseModel),
        ("labor", LaborCaseModel),
        ("divorce", DivorceCaseModel),
        ("rental", RentalCaseModel),
        ("child_support", ChildSupportCaseModel),
        ("labor_service", LaborServiceCaseModel),
    ],
)
def test_valid_case_types_build_their_own_model(case_type, cls):
    assert isinstance(_model_for(case_type), cls)
    assert isinstance(build_case_model(_fake_view(case_type)), cls)


@pytest.mark.parametrize("bad", ["unknown", "", "LOAN", " loan", "loan ", None, 123, ["loan"], {"type": "loan"}])
def test_unknown_case_type_fails_closed_in_model_builder(bad):
    with pytest.raises(UnsupportedCaseTypeError):
        _model_for(bad)
    with pytest.raises(UnsupportedCaseTypeError):
        build_case_model(_fake_view(bad))


# --- C-02: every entry point must fail closed for unhashable values too -----

INVALID_CASE_TYPES = [None, "", "unknown", "LOAN", " loan", 123, ["loan"], {"type": "loan"}]


def test_supported_case_type_validator_accepts_exactly_eight_identifiers():
    for valid in ("loan", "contract", "property", "labor", "divorce", "rental", "child_support", "labor_service"):
        assert is_supported_case_type(valid) is True


@pytest.mark.parametrize("bad", INVALID_CASE_TYPES)
def test_supported_case_type_validator_rejects_without_raising(bad):
    assert is_supported_case_type(bad) is False


@pytest.mark.parametrize("bad", INVALID_CASE_TYPES)
def test_presenter_finish_fail_closed_for_every_invalid_type(
    qapp, monkeypatch, tmp_path, dialog_recorder, bad
):
    desktop = _redirect_desktop(monkeypatch, tmp_path)
    wizard, presenter = make_wizard()
    monkeypatch.setattr(
        wizard, "field", lambda name, _v=bad: _v if name == "case_type" else ""
    )
    set_parties(wizard)

    result = presenter.attempt_finish()  # must not raise (incl. unhashable)

    assert result == presenter.FINISH_VALIDATION_FAILED
    assert any(entry["kind"] == "warning" for entry in dialog_recorder)
    assert not (desktop.exists() and list(desktop.rglob("*.docx")))
    assert not wizard.result(), "the wizard must not close as if export succeeded"


@pytest.mark.parametrize("bad", INVALID_CASE_TYPES)
def test_wizard_routing_fail_closed_for_every_invalid_type(qapp, monkeypatch, bad):
    wizard, _ = make_wizard()
    monkeypatch.setattr(
        wizard, "field", lambda name, _v=bad: _v if name == "case_type" else ""
    )
    wizard.restart()
    wizard.next()  # welcome -> case selection
    wizard.next()  # -> party
    set_parties(wizard)

    target = wizard.nextId()  # must not raise (incl. unhashable)

    assert target == wizard.PAGE_CASE_SELECTION
    assert target not in (
        wizard.PAGE_LOAN_CLAIM,
        wizard.PAGE_CONTRACT_CLAIM,
        wizard.PAGE_PROPERTY_CLAIM,
        wizard.PAGE_LABOR_CLAIM,
        wizard.PAGE_DIVORCE_CLAIM,
    )


@pytest.mark.parametrize("bad", INVALID_CASE_TYPES)
def test_preview_fail_closed_for_every_invalid_type(qapp, monkeypatch, dialog_recorder, bad):
    wizard, _ = make_wizard()
    monkeypatch.setattr(
        wizard, "field", lambda name, _v=bad: _v if name == "case_type" else ""
    )

    page = wizard.export_page
    page.initializePage()
    assert "无法读取" in page.inline_preview.toPlainText()
    assert not page.evidence_hint.text()
    # An invalid type is now an explicit F2 blocking correction, not a
    # silently hidden review panel. It still cannot construct any preview.
    from presenters.case_checks import unsupported_case_notice
    notice = unsupported_case_notice()
    assert not page.review_panel.isHidden()
    assert len(page.review_panel._items) == 1
    item = page.first_blocking_review
    assert item is not None and item.blocking and item.target == "case"
    assert item.message == notice.message and "重选案由" in item.action
    assert "阻止生成 1 项" in page.review_summary.text()
    page.show_preview()  # must not raise (incl. unhashable)
    assert not page._last_preview_text and not page._last_preview_html

    assert any(entry["kind"] == "warning" for entry in dialog_recorder)
    assert not any(entry["kind"] == "critical" for entry in dialog_recorder)


@pytest.mark.parametrize("bad", INVALID_CASE_TYPES)
def test_invalid_type_review_mouse_keyboard_and_direct_export_never_write(
    qapp, monkeypatch, tmp_path, bad
):
    """Start on the real valid route, then invalidate only the case identity."""
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QWizard
    from helpers import prepare_case, navigate_to_export
    from views.draft_io import capture_draft
    from views.theme import SECONDARY_BUTTON

    wizard, presenter = make_wizard()
    prepare_case(wizard, "loan")
    wizard.show()
    qapp.processEvents()
    output = tmp_path / "must-not-be-created"
    wizard.export_page.output_dir = str(output)

    for activation in ("mouse", "return"):
        finish = navigate_to_export(wizard)
        before = capture_draft(wizard, resume_page="case_selection")
        original = wizard.field
        with monkeypatch.context() as isolated:
            isolated.setattr(wizard, "field", lambda name: bad if name == "case_type" else original(name))
            page = wizard.export_page
            page.refresh_inline_preview()
            qapp.processEvents()
            assert "无法读取" in page.inline_preview.toPlainText()
            assert not page._last_preview_text and not page._last_preview_html
            assert page.first_blocking_review.blocking
            assert page.first_blocking_review.target == "case"
            assert finish.isEnabled() and finish.objectName() == SECONDARY_BUTTON
            assert finish.text() == "先处理必需问题"
            assert presenter.attempt_finish() == presenter.FINISH_VALIDATION_FAILED
            assert not output.exists() and not list(tmp_path.rglob("*.docx"))
            finish.setFocus()
            if activation == "mouse":
                QTest.mouseClick(finish, Qt.MouseButton.LeftButton)
            else:
                QTest.keyClick(finish, Qt.Key.Key_Return)
            qapp.processEvents()
            assert wizard.currentPage() is wizard.case_selection_page
            assert not output.exists() and not list(tmp_path.rglob("*.docx"))
        # The backing case selection and all ordinary input survive; resolving
        # the synthetic invalid accessor doesn't implicitly switch or rewrite it.
        assert wizard.field("case_type") == "loan"
        assert capture_draft(wizard, resume_page="case_selection") == before
    wizard.hide()


def test_wizard_routing_never_reaches_a_claim_page_for_unknown_type(qapp, monkeypatch):
    """Routing must bounce an unknown identifier back to case selection."""
    wizard, _ = make_wizard()
    monkeypatch.setattr(
        wizard, "field", lambda name: "unknown" if name == "case_type" else ""
    )
    wizard.restart()
    wizard.next()  # welcome -> case selection
    assert wizard.nextId() == wizard.PAGE_PARTY
    wizard.next()  # -> party
    set_parties(wizard)  # satisfy party validation so navigation itself proceeds
    # The unknown identifier must never route to any claim page; the only
    # nextId() target is the case-selection page the user already visited.
    assert wizard.nextId() == wizard.PAGE_CASE_SELECTION
    wizard.next()  # Qt refuses to re-enter a visited page; the wizard stays put
    assert wizard.currentId() == wizard.PAGE_PARTY


def _redirect_desktop(monkeypatch, tmp_path):
    home = tmp_path / "home"
    home.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr("os.path.expanduser", lambda *a, **k: str(home))
    return home / "Desktop"


def test_finish_with_unknown_case_type_is_a_validation_failure(
    qapp, monkeypatch, tmp_path, dialog_recorder
):
    desktop = _redirect_desktop(monkeypatch, tmp_path)
    wizard, presenter = make_wizard()
    monkeypatch.setattr(
        wizard, "field", lambda name: "unknown" if name == "case_type" else ""
    )
    set_parties(wizard)

    result = presenter.attempt_finish()

    assert result == presenter.FINISH_VALIDATION_FAILED
    assert any(entry["kind"] == "warning" for entry in dialog_recorder)
    assert not (desktop.exists() and list(desktop.rglob("*.docx")))
    assert wizard.isVisible() or not wizard.result(), "wizard must stay usable"


def test_preview_with_unknown_case_type_recovers(qapp, monkeypatch, dialog_recorder):
    wizard, _ = make_wizard()
    monkeypatch.setattr(
        wizard, "field", lambda name: "unknown" if name == "case_type" else ""
    )

    wizard.export_page.show_preview()  # must not raise

    assert any(entry["kind"] == "warning" for entry in dialog_recorder)
    assert not any(entry["kind"] == "critical" for entry in dialog_recorder)
