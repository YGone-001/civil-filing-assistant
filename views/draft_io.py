# File: views/draft_io.py
# Purpose: The only Qt-aware adapter between wizard widgets and draft documents.
# Encoding: UTF-8
"""Capture a wizard's user input into a draft payload, and restore one.

This module is deliberately the *single* place that touches widgets for the
draft feature. ``drafts.schema`` validates the payload without Qt, and
``drafts.storage`` only moves bytes, so the widget knowledge stays here.

Two rules drive the implementation:

1. **Preserve user intent, not derived results.** Only text the user can edit,
   the party card list, the tri-state confirmations and the evidence rows are
   captured. Rendered claims, calculated totals and the contract calculator
   provenance are recomputed (or deliberately dropped) on restore.
2. **Restore without re-initialising.** ``PartyPage.initializePage()`` and
   ``EvidencePage.initializePage()`` rebuild their content when the page is
   first shown. A restored page is therefore marked as already initialised for
   the restored case type, so a later visit does not wipe the restored cards or
   resurrect evidence suggestions the user had deliberately deleted.
3. **Restore the walked route, not just the destination.** Qt's 上一步 walks
   an internal visited-pages history in reverse; a bare ``setCurrentId()``
   appends only the destination, so a restored wizard's Back button used to
   jump straight back to the welcome page. ``apply_draft()`` therefore replays
   every page between the start and the resolved resume page, reproducing the
   history a user would have built by pressing 下一步 through the same
   case-specific route.
"""

from dataclasses import dataclass

from drafts.schema import (
    CLAIM_PAGE_NAMES_BY_CASE,
    FLAG_FIELDS,
    SCHEMA_VERSION,
    TEXT_FIELDS,
)
from models.case_model import OPTIONAL_PARTY_FIELDS
from presenters.model_builder import is_supported_case_type

#: Draft page name -> wizard attribute holding the numeric Qt page id.
PAGE_ATTR_BY_NAME = {
    "welcome": "PAGE_WELCOME",
    "case_selection": "PAGE_CASE_SELECTION",
    "party": "PAGE_PARTY",
    "loan_claim": "PAGE_LOAN_CLAIM",
    "contract_claim": "PAGE_CONTRACT_CLAIM",
    "property_claim": "PAGE_PROPERTY_CLAIM",
    "labor_claim": "PAGE_LABOR_CLAIM",
    "divorce_claim": "PAGE_DIVORCE_CLAIM",
    "rental_claim": "PAGE_RENTAL_CLAIM",
    "child_support_claim": "PAGE_CHILD_SUPPORT_CLAIM",
    "evidence": "PAGE_EVIDENCE",
    "export": "PAGE_EXPORT",
}

#: Case type -> wizard attribute holding the matching claim page.
CLAIM_PAGE_ATTR_BY_CASE = {
    "loan": "loan_claim_page",
    "contract": "contract_claim_page",
    "property": "property_claim_page",
    "labor": "labor_claim_page",
    "divorce": "divorce_claim_page",
    "rental": "rental_claim_page",
    "child_support": "child_support_claim_page",
}

#: Registered text inputs whose widget starts *non-empty*. Everything else in
#: ``drafts.schema.TEXT_FIELDS`` starts blank, so "text differs from this
#: table" is exactly "the user edited it". Kept narrow (two calculator
#: parameters) and pinned to the real page constructors by tests.
INITIAL_FIELD_VALUES = {
    "c_lpr_value": "3.45",
    "c_lpr_multiple": "4",
}

#: Initial state of every persisted confirmation: ``None`` is the tri-state
#: "未确认" default of every control (and the unselected classification combo).
INITIAL_FLAG_VALUES = {
    "has_iou": None,
    "has_repayment": None,
    "is_delivered": None,
    "is_signed": None,
    "labor_procedure": None,
    "labor_refusal_ground": None,
    "labor_role": None,
    "labor_delay_exception": None,
    "is_no_contract": None,
    "rental_role": None,
    "lease_status": None,
    "property_returned": None,
    "payment_status": None,
    "lessee_deposit_paid": None,
    "lessee_deposit_refund_status": None,
    "lessee_premises_delivered": None,
    "lessee_termination_basis": None,
    "divorce_registered": None,
    "enforcement_basis": None,
    "cs_claim_mode": None,
    "cs_plaintiff_capacity": None,
    "cs_adult_hs_enrolled": None,
    "cs_adult_independent": None,
    "cs_prior_instrument": None,
}

#: Party-card widget keys that hold user-editable values. ``is_company`` is a
#: checkbox and is checked separately. ``gender`` and ``ethnicity`` are combo
#: boxes; :func:`_read_text`/:func:`_write_text` branch on ``currentText`` for
#: them. ``service_address_source`` is a data-bearing combo whose default
#: "unconfirmed" is not itself user input.
PARTY_TEXT_WIDGET_KEYS = (
    "name",
    "id",
    "addr",
    "phone",
    "credit_code",
    "legal_rep",
    "gender",
    "birth",
    "ethnicity",
    "ethnicity_other",
    "occupation",
    "service_address_source",
    *OPTIONAL_PARTY_FIELDS,
)

#: Cards the wizard creates per side when the party page is first shown. An
#: additional card is a user-created entry even while it is still blank.
PRISTINE_PARTY_CARDS = 1

#: Pages that only make sense once both sides have a named party. Resuming
#: directly onto one of them with an incomplete party list would drop the user
#: into a page whose prerequisites are unmet, so the restore falls back.
_PARTY_DEPENDENT_PAGES = frozenset(
    {"evidence", "export", *CLAIM_PAGE_NAMES_BY_CASE.values()}
)

#: Pages that also require the case-fact page to be complete. Without this a
#: restored draft could land on the export page with blank required fields and
#: an enabled Finish button, producing a document full of empty placeholders.
_CLAIM_DEPENDENT_PAGES = frozenset({"evidence", "export"})

__all__ = [
    "CLAIM_PAGE_ATTR_BY_CASE",
    "INITIAL_FIELD_VALUES",
    "INITIAL_FLAG_VALUES",
    "PAGE_ATTR_BY_NAME",
    "PARTY_TEXT_WIDGET_KEYS",
    "PRISTINE_PARTY_CARDS",
    "RestoreResult",
    "apply_draft",
    "capture_draft",
    "claim_page",
    "has_meaningful_session",
    "page_id",
    "page_name",
    "resolve_resume_page",
]


@dataclass(frozen=True)
class RestoreResult:
    """Where the restored wizard was left, and why it may differ from the draft."""

    resume_page: str
    resume_page_id: int
    note: str = ""


# --------------------------------------------------------------------------- #
# Small widget helpers
# --------------------------------------------------------------------------- #


def _read_text(widget):
    """Read the current text of a combo, line edit or multi-line edit."""
    if hasattr(widget, "toPlainText"):
        return widget.toPlainText()
    if hasattr(widget, "currentText"):
        return widget.currentText()
    return widget.text()


def _write_text(widget, value):
    """Write *value* into a combo, line edit or multi-line edit."""
    if hasattr(widget, "setPlainText"):
        widget.setPlainText(value)
    elif hasattr(widget, "setCurrentText"):
        widget.setCurrentText(value)
    else:
        widget.setText(value)


def claim_page(wizard, case_type):
    """Return the claim page that owns *case_type*'s inputs."""
    return getattr(wizard, CLAIM_PAGE_ATTR_BY_CASE[case_type])


def page_id(wizard, name):
    """Return the numeric Qt page id for a draft page name."""
    return getattr(wizard, PAGE_ATTR_BY_NAME[name])


def page_name(wizard):
    """Return the draft page name of the wizard's current page."""
    current = wizard.currentId()
    for name, attribute in PAGE_ATTR_BY_NAME.items():
        if getattr(wizard, attribute) == current:
            return name
    # ``currentId()`` is -1 before the wizard has started; treat that as the
    # landing page instead of inventing a page id.
    return "welcome"


# --------------------------------------------------------------------------- #
# Meaningful-session detection
# --------------------------------------------------------------------------- #


def _has_party_input(page):
    """Return whether any party card holds user input or a user-added card.

    A party counts even when its name is blank: an identity number, an address
    or a phone number typed into an unnamed card is exactly the data the
    replacement guard used to lose. A card the wizard created itself stays
    blank, so the pristine page (one blank card per side) reports nothing.
    """
    for kind in range(3):
        cards = page.party_widgets(kind)
        if len(cards) > (0 if kind == 2 else PRISTINE_PARTY_CARDS):
            # The user added a card; it is their entry even before it is typed.
            return True
        for card in cards:
            if card["is_company"].isChecked():
                return True
            source = card.get("service_address_source")
            if source is not None and source.currentData() != "unconfirmed":
                return True
            for key in PARTY_TEXT_WIDGET_KEYS:
                if key == "service_address_source":
                    continue
                if _read_text(card[key]).strip():
                    return True
    return False


def _has_edited_fields(page, case_type):
    """Return whether any registered text input differs from its initial text."""
    for spec in TEXT_FIELDS[case_type]:
        value = _read_text(getattr(page, spec.widget))
        if value != INITIAL_FIELD_VALUES.get(spec.key, ""):
            return True
    return False


def _has_edited_flags(page, case_type):
    """Return whether any confirmation differs from its initial state.

    The comparison keeps ``None`` distinct from ``False``: ``None`` is
    "未确认", so a confirmed "否" is a real user decision.
    """
    for name, value in _capture_flags(page, case_type).items():
        if value != INITIAL_FLAG_VALUES[name]:
            return True
    return False


def has_meaningful_session(wizard):
    """Return whether the current wizard holds state a replacement would lose.

    This is the contract behind "ask before opening another draft". It is
    deliberately observational - it never initialises a page, creates or
    renumbers a party card, or loads evidence - so calling it cannot itself
    change the session.

    A session is meaningful when any of the following is true:

    * a party card holds any user-editable value, or the user added a card;
    * *any* of the case pages holds a registered input that differs from
      the value its page starts with (blank, except the contract LPR reference
      and multiplier), or a factual confirmation that differs from its initial
      state;
    * evidence was edited or explicitly cleared in *any* category, including
      one the user has since switched away from.

    Every claim page is inspected, not only the selected case's page. Switching
    the case category leaves the previous page's widgets untouched (the page's
    ``cleanupPage()`` deliberately preserves them), so data entered under an
    earlier category stays in memory even though it is no longer visible. That
    retained state is still the user's work and must not be replaced silently.

    Selecting a case category without entering anything is not treated as
    meaningful: nothing typed is lost, and prompting there would be a false
    positive on a brand-new wizard. The registered default values
    (``INITIAL_FIELD_VALUES`` / ``INITIAL_FLAG_VALUES``) are likewise not
    treated as user input.
    """
    if _has_party_input(wizard.party_page):
        return True

    # An opened agent section is a deliberate user action even before anything
    # is typed into it - same philosophy as a user-added blank party card.
    if wizard.party_page.get_agent_data() is not None:
        return True

    for case_type in CLAIM_PAGE_ATTR_BY_CASE:
        page = claim_page(wizard, case_type)
        if _has_edited_fields(page, case_type):
            return True
        if _has_edited_flags(page, case_type):
            return True
        has_repayment_rows = getattr(page, "has_user_repayment_rows", None)
        if callable(has_repayment_rows) and has_repayment_rows():
            return True
        has_rep_input = getattr(page, "has_statutory_rep_input", None)
        if callable(has_rep_input) and has_rep_input():
            return True
        get_payment_rows = getattr(page, "get_payment_rows", None)
        if callable(get_payment_rows) and get_payment_rows():
            return True

    return wizard.evidence_page.has_user_evidence()


# --------------------------------------------------------------------------- #
# Capture
# --------------------------------------------------------------------------- #


def _capture_flags(page, case_type):
    """Return the confirmation/classification states for *case_type*.

    Classification strings (``None`` = not yet selected) and tri-state values
    are both captured exactly as shown; nothing is inferred.
    """
    names = FLAG_FIELDS[case_type]
    if not names:
        return {}
    if case_type == "loan":
        return {"has_iou": page.get_has_iou(), "has_repayment": page.get_has_repayment()}
    if case_type == "contract":
        flags = page.get_flags()
        return {"is_delivered": flags["is_delivered"], "is_signed": flags["is_signed"]}
    if case_type == "labor":
        return {
            "labor_procedure": page.get_labor_procedure(),
            "labor_refusal_ground": page.get_refusal_ground(),
            "labor_role": page.get_labor_role(),
            "labor_delay_exception": page.get_delay_exception(),
            "is_no_contract": page.get_has_no_contract(),
        }
    if case_type == "rental":
        return {
            "rental_role": page.get_rental_role(),
            "lease_status": page.get_lease_status(),
            "property_returned": page.get_property_returned(),
            "payment_status": page.get_payment_status(),
            "lessee_deposit_paid": page.get_deposit_paid(),
            "lessee_deposit_refund_status": page.get_deposit_refund_status(),
            "lessee_premises_delivered": page.get_premises_delivered(),
            "lessee_termination_basis": page.get_lessee_termination_basis(),
        }
    if case_type == "child_support":
        return {
            "cs_claim_mode": page.get_claim_mode(),
            "cs_plaintiff_capacity": page.get_plaintiff_capacity(),
            "cs_adult_hs_enrolled": page.get_adult_hs_enrolled(),
            "cs_adult_independent": page.get_adult_independent(),
            "divorce_registered": page.get_divorce_registered(),
            "enforcement_basis": page.get_enforcement_basis(),
            "cs_prior_instrument": page.get_prior_instrument(),
        }
    raise AssertionError(f"未登记的事实确认项：{case_type}")


def capture_draft(wizard, resume_page=None):
    """Build a draft payload from the wizard's current, possibly incomplete state.

    Nothing is validated against the export gate: blank required fields, empty
    party cards, unresolved confirmations and an untouched evidence page are
    all legitimate draft content.
    """
    case_type = wizard.field("case_type")
    if not is_supported_case_type(case_type):
        raise ValueError("当前案由无法保存为草稿，请先选择受支持的案件类型。")

    page = claim_page(wizard, case_type)
    fields = {
        spec.key: _read_text(getattr(page, spec.widget))
        for spec in TEXT_FIELDS[case_type]
    }

    parties = wizard.party_page.get_party_data()
    evidence = wizard.evidence_page.snapshot_evidence(case_type)
    repayments = (
        wizard.loan_claim_page.get_repayment_rows() if case_type == "loan" else []
    )
    rental_rows = page.get_obligation_rows(for_draft=True) if case_type == "rental" else []
    statutory_reps = (
        page.get_statutory_rep_data(for_draft=True) if case_type == "child_support" else []
    )
    support_payments = (
        page.get_payment_rows() if case_type == "child_support" else []
    )

    return {
        "schema_version": SCHEMA_VERSION,
        "case_type": case_type,
        "fields": fields,
        "parties": parties,
        "factual_flags": _capture_flags(page, case_type),
        "evidence": evidence,
        "repayments": repayments,
        "rental_obligations": rental_rows if any(any(row.values()) for row in rental_rows) else [],
        "statutory_representatives": statutory_reps,
        "support_payments": support_payments,
        "resume_page": resume_page or page_name(wizard),
        "agent": wizard.party_page.get_agent_data(),
    }


# --------------------------------------------------------------------------- #
# Restore
# --------------------------------------------------------------------------- #


def _apply_case_type(wizard, case_type):
    combo = wizard.case_selection_page.case_combo
    index = combo.findData(case_type)
    if index < 0:
        raise ValueError("草稿中的案件类型不在当前支持范围内。")
    combo.setCurrentIndex(index)


def _fill_party_card(widget, record):
    widget["name"].setText(record["name"])
    widget["id"].setText(record["id_number"])
    widget["addr"].setText(record["address"])
    widget["phone"].setText(record["phone"])
    widget["credit_code"].setText(record["credit_code"])
    widget["legal_rep"].setText(record["legal_representative"])
    # Combos first: selecting "其他" flips the ethnicity companion edit's
    # visibility, so the stored companion text must land after the selection.
    widget["gender"].setCurrentText(record["gender"])
    widget["birth"].setText(record["birth_date"])
    widget["ethnicity"].setCurrentText(record["ethnicity"])
    widget["ethnicity_other"].setText(record["ethnicity_other"])
    widget["occupation"].setText(record["occupation"])
    for key in OPTIONAL_PARTY_FIELDS:
        widget[key].setText(record[key])
    source_index = widget["service_address_source"].findData(
        record["service_address_source"]
    )
    widget["service_address_source"].setCurrentIndex(
        source_index if source_index >= 0 else 0
    )
    # Checked last: toggling swaps the visible identity fields, and the values
    # above must already be in place when that happens.
    widget["is_company"].setChecked(bool(record["is_company"]))


def _restore_side(page, kind, records):
    """Rebuild one side's cards so the restored list matches *records*.

    The wizard never presents an empty party page, so a draft that recorded no
    cards for a side is restored as one blank card - the same state a fresh
    wizard starts in. Every recorded card, including a deliberately blank one,
    is restored verbatim and in order.
    """
    target = max(0 if kind == 2 else 1, len(records))
    cards = page.party_widgets(kind)
    while len(cards) < target:
        page.add_party_ui(kind)
    while len(cards) > target:
        page.remove_party_ui(kind, len(cards) - 1)
    for record, widget in zip(records, cards):
        _fill_party_card(widget, record)


def _apply_agent(wizard, agent):
    """Restore the optional agent section; ``None`` leaves it closed."""
    if agent is not None:
        wizard.party_page.set_agent_data(agent)


def _apply_parties(wizard, document):
    page = wizard.party_page
    _restore_side(page, 0, document.plaintiffs)
    _restore_side(page, 1, document.defendants)
    _restore_side(page, 2, document.third_parties)
    _apply_agent(wizard, document.agent)

    # Mark the page as initialised for this case type: the next
    # ``initializePage()`` must not delete the restored cards.
    page.current_case_type = document.case_type
    page.is_initialized = True
    page._touched = False
    page._renumber_parties()
    page._rebuild_party_tab_order()
    page._refresh_validation_message()


def _apply_fields(page, document):
    for spec in TEXT_FIELDS[document.case_type]:
        _write_text(getattr(page, spec.widget), document.fields[spec.key])


def _set_tri_state(yes_button, no_button, unknown_button, value):
    """Select the button matching *value*; ``None`` selects "未确认"."""
    if value is True:
        yes_button.setChecked(True)
    elif value is False:
        no_button.setChecked(True)
    else:
        unknown_button.setChecked(True)


def _select_choice(buttons, value):
    """Check the radio mapped to *value*; leave untouched when ``None``.

    A ``None`` classification keeps every button unchecked, which is exactly
    the "未选择" state a fresh page starts in.
    """
    if value is None:
        return
    for candidate, button in buttons.items():
        if candidate == value:
            button.setChecked(True)
            return
    raise AssertionError("草稿中的分类取值没有对应的选项。")


def _apply_flags(page, document):
    case_type = document.case_type
    flags = document.factual_flags

    if case_type == "loan":
        _set_tri_state(page.iou_yes, page.iou_no, page.iou_unknown, flags["has_iou"])
        _set_tri_state(
            page.repayment_yes, page.repayment_no, page.repayment_unknown, flags["has_repayment"]
        )
    elif case_type == "contract":
        _set_tri_state(page.del_yes, page.del_no, page.del_unknown, flags["is_delivered"])
        _set_tri_state(page.sign_yes, page.sign_no, page.sign_unknown, flags["is_signed"])
    elif case_type == "labor":
        index = page.procedure_combo.findData(flags["labor_procedure"])
        if flags["labor_procedure"] is not None and index < 0:
            raise AssertionError("草稿中的程序状态不在当前支持范围内。")
        page.procedure_combo.setCurrentIndex(index if index >= 0 else 0)
        _select_choice(page._refusal_buttons, flags["labor_refusal_ground"])
        _select_choice(page._role_buttons, flags["labor_role"])
        _set_tri_state(
            page.delay_yes, page.delay_no, page.delay_unknown,
            flags["labor_delay_exception"],
        )
        _set_tri_state(
            page.no_contract_yes, page.no_contract_no, page.no_contract_unknown,
            flags["is_no_contract"],
        )
    elif case_type == "rental":
        role_index = page.rental_role_combo.findData(flags["rental_role"])
        if flags["rental_role"] is not None and role_index < 0:
            raise AssertionError("草稿中的原告身份不在当前支持范围内。")
        page.rental_role_combo.setCurrentIndex(role_index if role_index >= 0 else 0)

        index = page.lease_status_combo.findData(flags["lease_status"])
        if flags["lease_status"] is not None and index < 0:
            raise AssertionError("草稿中的合同状态不在当前支持范围内。")
        page.lease_status_combo.setCurrentIndex(index if index >= 0 else 0)
        _set_tri_state(
            page.returned_yes, page.returned_no, page.returned_unknown,
            flags["property_returned"],
        )
        payment_index = page.payment_status_combo.findData(flags["payment_status"])
        if flags["payment_status"] is not None and payment_index < 0:
            raise AssertionError("草稿中的租金支付情况不在当前支持范围内。")
        page.payment_status_combo.setCurrentIndex(
            payment_index if payment_index >= 0 else 0
        )

        _set_tri_state(
            page.deposit_paid_yes, page.deposit_paid_no, page.deposit_paid_unknown,
            flags["lessee_deposit_paid"],
        )
        dep_status_index = page.deposit_refund_status_combo.findData(
            flags["lessee_deposit_refund_status"]
        )
        if flags["lessee_deposit_refund_status"] is not None and dep_status_index < 0:
            raise AssertionError("草稿中的押金退还状态不在当前支持范围内。")
        page.deposit_refund_status_combo.setCurrentIndex(
            dep_status_index if dep_status_index >= 0 else 0
        )
        _set_tri_state(
            page.premises_delivered_yes,
            page.premises_delivered_no,
            page.premises_delivered_unknown,
            flags["lessee_premises_delivered"],
        )
        term_index = page.lessee_term_basis_combo.findData(
            flags["lessee_termination_basis"]
        )
        if flags["lessee_termination_basis"] is not None and term_index < 0:
            raise AssertionError("草稿中的承租人合同终止状态不在当前支持范围内。")
        page.lessee_term_basis_combo.setCurrentIndex(
            term_index if term_index >= 0 else 0
        )
    elif case_type == "child_support":
        mode_index = page.claim_mode_combo.findData(flags["cs_claim_mode"])
        if flags["cs_claim_mode"] is not None and mode_index < 0:
            raise AssertionError("草稿中的抚养费诉求类型不在当前支持范围内。")
        page.claim_mode_combo.setCurrentIndex(mode_index if mode_index >= 0 else 0)

        cap_index = page.capacity_combo.findData(flags["cs_plaintiff_capacity"])
        if flags["cs_plaintiff_capacity"] is not None and cap_index < 0:
            raise AssertionError("草稿中的原告年龄与学历状态不在当前支持范围内。")
        page.capacity_combo.setCurrentIndex(cap_index if cap_index >= 0 else 0)

        _set_tri_state(
            page.adult_hs_yes,
            page.adult_hs_no,
            page.adult_hs_unknown,
            flags["cs_adult_hs_enrolled"],
        )
        _set_tri_state(
            page.adult_indep_yes,
            page.adult_indep_no,
            page.adult_indep_unknown,
            flags["cs_adult_independent"],
        )
        _set_tri_state(
            page.divorce_reg_yes,
            page.divorce_reg_no,
            page.divorce_reg_unknown,
            flags["divorce_registered"],
        )
        basis_index = page.enforcement_basis_combo.findData(flags["enforcement_basis"])
        if flags["enforcement_basis"] is not None and basis_index < 0:
            raise AssertionError("草稿中的文书来源不在当前支持范围内。")
        page.enforcement_basis_combo.setCurrentIndex(
            basis_index if basis_index >= 0 else 0
        )
        prior_index = page.prior_instrument_combo.findData(flags["cs_prior_instrument"])
        if flags["cs_prior_instrument"] is not None and prior_index < 0:
            raise AssertionError("草稿中的原抚养费标准依据不在当前支持范围内。")
        page.prior_instrument_combo.setCurrentIndex(
            prior_index if prior_index >= 0 else 0
        )

    # Re-evaluate the page's conditional requirement for the restored state so
    # the on-screen hint and the Next button tell the truth immediately.
    refresh = getattr(page, "_refresh_conditional", None)
    if callable(refresh):
        refresh()


def resolve_resume_page(wizard, document):
    """Return ``(page_name, note)`` for the page the restored wizard opens on.

    A draft stores a page *name*, never a numeric id, and the page is only
    honoured when the restored state can actually stand on it. Otherwise the
    wizard opens on the earliest page that makes sense and the caller explains
    the downgrade - it never pretends an incomplete case has been validated.
    """
    name = document.resume_page

    expected_claim_page = CLAIM_PAGE_NAMES_BY_CASE[document.case_type]
    if name in CLAIM_PAGE_NAMES_BY_CASE.values() and name != expected_claim_page:
        return "party", "草稿记录的步骤与案由不一致，已从“当事人”步骤开始。"

    if name in _PARTY_DEPENDENT_PAGES and not wizard.party_page.parties_complete():
        return "party", "草稿中的当事人信息尚未填写完整，已从“当事人”步骤开始。"

    if name in _CLAIM_DEPENDENT_PAGES and not claim_page(wizard, document.case_type).isComplete():
        return (
            expected_claim_page,
            "草稿中的案情与请求尚未填写完整，已从该步骤开始，请补齐后再继续。",
        )

    return name, ""


def _replay_visited_route(wizard, target_id):
    """Replay the real forward route up to *target_id* and return the page reached.

    Qt records visited pages in an internal history that the 上一步 button
    walks in reverse, and ``setCurrentId()`` only appends its destination to
    that history. Re-visiting every page between the start and *target_id*
    appends each one, so the restored wizard ends up with exactly the history
    a user would have built by pressing 下一步 through the same case-specific
    route - and Back therefore leads to the logically preceding step.

    Qt refuses ``setCurrentId()`` away from a page whose ``isComplete()`` is
    False, so the replay stops by itself at the first page the restored data
    cannot legitimately leave. ``resolve_resume_page()`` already honours the
    same completeness predicates when it picks *target_id*, so an early stop
    can only mean the stored page no longer stands on its prerequisites;
    the caller reports where the wizard actually opened instead.
    """
    for _ in range(len(PAGE_ATTR_BY_NAME) + 1):
        if wizard.currentId() == target_id:
            break
        next_id = wizard.nextId()
        if next_id == -1:
            break
        # QWizard.setCurrentId() treats next_id < currentId() as a backward
        # jump and pops history instead of pushing; use next() when a higher
        # claim page id (e.g. PAGE_CHILD_SUPPORT_CLAIM=11) advances to
        # PAGE_EVIDENCE=9.
        if next_id > wizard.currentId():
            wizard.setCurrentId(next_id)
        else:
            wizard.next()
        if wizard.currentId() != next_id:
            break
    return wizard.currentId()


def apply_draft(wizard, document):
    """Restore *document* into a freshly created wizard and return the outcome.

    The wizard passed in must be a new instance: restoring onto a live session
    would mix two cases if any later step failed. Callers construct the
    replacement first and only swap it in once this function returns.
    """
    _apply_case_type(wizard, document.case_type)
    _apply_parties(wizard, document)

    page = claim_page(wizard, document.case_type)
    _apply_fields(page, document)
    _apply_flags(page, document)
    if document.case_type == "rental":
        page.restore_obligation_rows(document.rental_obligations)
    if document.case_type == "loan":
        page.set_repayment_rows(document.repayment_rows)
    if document.case_type == "child_support":
        page.set_statutory_rep_data(document.statutory_representatives)
        page.set_payment_rows(document.support_payments)

    wizard.evidence_page.restore_evidence(
        document.case_type, document.evidence_state, document.evidence_rows
    )

    resume_page, note = resolve_resume_page(wizard, document)
    target_id = page_id(wizard, resume_page)
    reached_id = _replay_visited_route(wizard, target_id)
    if reached_id != target_id:
        # Defensive: the replay stopped at a page whose prerequisites are not
        # met. Report the page the wizard really opened instead of claiming the
        # stored step was honoured.
        resume_page = page_name(wizard)
        note = note or "草稿记录的步骤暂无法直接恢复，已从最近的有效步骤继续。"
    return RestoreResult(resume_page=resume_page, resume_page_id=reached_id, note=note)
