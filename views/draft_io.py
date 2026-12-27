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
import hashlib
import json
import os

from PySide6.QtWidgets import QAbstractItemView, QLineEdit, QTableWidget

from drafts.errors import DraftValidationError
from drafts.party_links import encode_party_links
from drafts.schema import (
    CLAIM_PAGE_NAMES_BY_CASE,
    SCHEMA_VERSION,
    TEXT_FIELDS,
)
from models.case_model import OPTIONAL_PARTY_FIELDS
from models.field_registry import (
    FLAG_SPECS,
    INITIAL_FIELD_VALUES,
    INITIAL_FLAG_VALUES,
    read_flag_from_page,
)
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
    "labor_service_claim": "PAGE_LABOR_SERVICE_CLAIM",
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
    "labor_service": "labor_service_claim_page",
}

#: Initial field/flag values are owned by :mod:`models.field_registry`
#: and re-exported here for callers/tests inspecting adapter defaults.
#:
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

# The current UI's credit-code editor intentionally accepts at most 18 UTF-16
# code units. Older schema versions allow more; do not silently discard them.
PARTY_CREDIT_CODE_INPUT_LIMIT = 18

_PARTY_FIELD_WIDGETS = {
    "name": "name", "id_number": "id", "address": "addr", "phone": "phone",
    "credit_code": "credit_code", "legal_representative": "legal_rep",
    "gender": "gender", "birth_date": "birth", "ethnicity": "ethnicity",
    "ethnicity_other": "ethnicity_other", "occupation": "occupation",
    **{key: key for key in OPTIONAL_PARTY_FIELDS},
}


def _unrepresentable(label):
    # Field labels are declared by code, never interpolated from user values.
    raise DraftValidationError(
        f"{label} 无法无损填入当前界面。请核对并修正来源记录后重试；"
        "原有内容不会被截断或替换。"
    )


def _validate_plain_text_for_ui(value, label):
    # QTextDocument.toPlainText changes these valid Unicode characters.
    # Normal LF newlines remain losslessly representable and accepted.
    if any(char in value for char in ("\u00a0", "\u2028", "\u2029")):
        _unrepresentable(label)


def validate_widget_text_for_ui(widget, value, label):
    """Preflight the actual widget capacity and known Qt normalizations."""
    if isinstance(widget, QLineEdit):
        units = len(value.encode("utf-16-le", errors="surrogatepass")) // 2
        codepoint_limit = widget.property("draftCodepointLimit")
        utf16_limit = widget.property("draftUtf16Limit")
        if (units > widget.maxLength()
                or (isinstance(codepoint_limit, int) and len(value) > codepoint_limit)
                or (isinstance(utf16_limit, int) and units > utf16_limit)):
            _unrepresentable(label)
    elif hasattr(widget, "toPlainText"):
        _validate_plain_text_for_ui(value, label)
    elif hasattr(widget, "findText") and not widget.isEditable():
        if widget.findText(value) < 0:
            _unrepresentable(label)


def validate_party_credit_code_for_ui(record):
    code = record["credit_code"]
    if len(code.encode("utf-16-le", errors="surrogatepass")) // 2 > PARTY_CREDIT_CODE_INPUT_LIMIT:
        raise DraftValidationError(
            "当事人统一社会信用代码超出当前输入框支持的长度（18位），"
            "无法无损填入。请核对并修正来源记录后重试；原有内容不会被截断。"
        )


def validate_party_record_for_ui(record, widget=None):
    """Validate shared card constraints before append/replacement or ID changes."""
    from views.pages.party import ETHNICITY_OPTIONS

    validate_party_credit_code_for_ui(record)
    if record["gender"] not in ("", "男", "女"):
        _unrepresentable("当事人性别")
    if record["ethnicity"] not in ("", *ETHNICITY_OPTIONS):
        _unrepresentable("当事人民族")
    if widget is not None:
        for key, attr in _PARTY_FIELD_WIDGETS.items():
            validate_widget_text_for_ui(widget[attr], record[key], f"当事人.{key}")


def validate_agent_record_for_ui(page, record):
    if record is None:
        return
    controls = {
        "name": page.agent_name_edit, "type": page.agent_type_combo,
        "org": page.agent_org_edit, "phone": page.agent_phone_edit,
        "authority": page.agent_authority_edit,
    }
    for key, widget in controls.items():
        validate_widget_text_for_ui(widget, record[key], f"委托代理人.{key}")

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
    "fill_party_card",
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
        has_disbursement_rows = getattr(page, "has_user_disbursement_rows", None)
        if callable(has_disbursement_rows) and has_disbursement_rows():
            return True
        has_guarantor_input = getattr(page, "has_user_guarantor_input", None)
        if callable(has_guarantor_input) and has_guarantor_input():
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

    export_page = getattr(wizard, "export_page", None)
    has_preservation = getattr(export_page, "has_preservation_input", None)
    if callable(has_preservation) and has_preservation():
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
    if case_type not in FLAG_SPECS:
        raise AssertionError(f"未登记的事实确认项：{case_type}")
    return {
        spec.name: read_flag_from_page(page, spec)
        for spec in FLAG_SPECS[case_type]
    }


def capture_draft(wizard, resume_page=None):
    """Build a draft payload from the wizard's current, possibly incomplete state.

    Nothing is validated against the export gate: blank required fields, empty
    party cards, unresolved confirmations and an untouched evidence page are
    all legitimate draft content.
    """
    case_type = wizard.field("case_type")
    if not is_supported_case_type(case_type):
        raise ValueError("当前案由无法保存为草稿，请先选择受支持的案件类型。")
    return _capture_case_payload(wizard, case_type, resume_page or page_name(wizard))


def _capture_parties(wizard):
    parties = wizard.party_page.get_party_data()
    for kind, side in enumerate(("plaintiffs", "defendants", "third_parties")):
        cards = wizard.party_page.party_widgets(kind)
        for record, card in zip(parties[side], cards, strict=True):
            record["party_id"] = card["party_id"]
    return parties


def _capture_case_payload(wizard, case_type, resume_page, *, parties=None):
    """Snapshot any retained case without changing the selected route or widgets."""

    page = claim_page(wizard, case_type)
    fields = {
        spec.key: _read_text(getattr(page, spec.widget))
        for spec in TEXT_FIELDS[case_type]
    }

    if parties is None:
        parties = _capture_parties(wizard)
    evidence = wizard.evidence_page.snapshot_evidence(case_type)
    repayments = (
        wizard.loan_claim_page.get_repayment_rows() if case_type == "loan" else []
    )
    loan_disbursements = (
        wizard.loan_claim_page.get_disbursement_rows() if case_type == "loan" else []
    )
    loan_guarantors = (
        wizard.loan_claim_page.get_guarantor_rows(for_draft=True)
        if case_type == "loan" and wizard.loan_claim_page.has_user_guarantor_input()
        else []
    )
    rental_rows = page.get_obligation_rows(for_draft=True) if case_type == "rental" else []
    statutory_reps = (
        page.get_statutory_rep_data(for_draft=True) if case_type == "child_support" else []
    )
    support_payments = (
        page.get_payment_rows() if case_type == "child_support" else []
    )
    labor_service_payments = (
        page.get_payment_rows() if case_type == "labor_service" else []
    )
    preservation = wizard.export_page.snapshot_case_preservation(case_type)
    defendant_count = len(parties["defendants"])
    preservation["target_defendant_indices"] = [
        idx
        for idx in preservation.get("target_defendant_indices", [])
        if isinstance(idx, int) and not isinstance(idx, bool) and 0 <= idx < defendant_count
    ]

    return encode_party_links({
        "schema_version": SCHEMA_VERSION,
        "case_type": case_type,
        "fields": fields,
        "parties": parties,
        "factual_flags": _capture_flags(page, case_type),
        "evidence": evidence,
        "repayments": repayments,
        "loan_disbursements": loan_disbursements,
        "loan_guarantors": loan_guarantors,
        "rental_obligations": rental_rows if any(any(row.values()) for row in rental_rows) else [],
        "statutory_representatives": statutory_reps,
        "support_payments": support_payments,
        "labor_service_payments": labor_service_payments,
        "preservation": preservation,
        "resume_page": resume_page,
        "agent": wizard.party_page.get_agent_data(),
    })


def canonical_draft_path(path):
    """Compare Windows paths case-insensitively, including relative aliases."""
    return os.path.normcase(os.path.realpath(os.path.abspath(os.fspath(path))))


def _content_digest(value):
    encoded = json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _session_fingerprints(wizard):
    parties = _capture_parties(wizard)
    agent = wizard.party_page.get_agent_data()
    # Simply visiting the party page creates a blank card on each side. Only
    # the generated placeholder cards are normalized; populated/added cards
    # and all stable IDs they carry remain part of the fingerprint.
    meaningful_parties = _has_party_input(wizard.party_page)
    shared = _content_digest({"parties": parties if meaningful_parties else {}, "agent": agent})
    case_digests = {}
    for case_type in CLAIM_PAGE_ATTR_BY_CASE:
        content = _capture_case_payload(wizard, case_type, "welcome", parties=parties)
        for key in ("parties", "agent", "resume_page"):
            content.pop(key)
        if content["evidence"]["state"] in ("NOT_INITIALIZED", "INITIALIZED_WITH_SUGGESTIONS"):
            content["evidence"] = {"state": "NOT_INITIALIZED", "rows": []}
        case_digests[case_type] = _content_digest(content)
    return shared, case_digests, meaningful_parties or agent is not None


def active_table_editor(table):
    """Resolve the actual transient Qt delegate and its backing item.

    Row selection can move currentIndex to column zero independently of the
    edited cell. indexWidget is the model-index/editor association maintained
    by Qt itself, unlike currentItem or viewport geometry.
    """
    if table.state() != QAbstractItemView.State.EditingState:
        return None
    editors = [editor for editor in table.viewport().findChildren(QLineEdit)
               if editor.parentWidget() is table.viewport() and not editor.isHidden()]
    if len(editors) == 1:
        editor = editors[0]
        model = table.model()
        current = table.currentIndex()
        if current.isValid() and table.indexWidget(current) is editor:
            item = table.item(current.row(), current.column())
            if item is not None:
                return editor, item
        for row in range(table.rowCount()):
            for column in range(table.columnCount()):
                index = model.index(row, column)
                if table.indexWidget(index) is editor and table.item(row, column) is not None:
                    return editor, table.item(row, column)
    raise DraftValidationError("当前表格单元格仍在编辑，请先完成输入后重试。")


def _pending_table_edits(wizard):
    """Observe default Qt text delegates before their model item is committed."""
    tables = [(wizard.evidence_page._loaded_case_type, wizard.evidence_page.table)]
    for case in CLAIM_PAGE_ATTR_BY_CASE:
        tables.extend((case, table) for table in claim_page(wizard, case).findChildren(QTableWidget))
    for case, table in tables:
        if not is_supported_case_type(case):
            continue
        active = active_table_editor(table)
        if active is None:
            continue
        editor, item = active
        if item is not None and editor.text() != item.text():
            yield case, table, editor, item


def commit_pending_table_edits(wizard):
    """Only after explicit Save authorization, commit an in-progress cell edit."""
    for _, table, editor, item in list(_pending_table_edits(wizard)):
        value = editor.text()
        table.commitData(editor)
        if item.text() != value:
            raise DraftValidationError("当前表格输入尚未完成，请先确认单元格内容后重试保存。")


@dataclass(frozen=True)
class DraftSessionState:
    selected: str | None
    dirty_cases: frozenset
    shared_without_case: bool
    selected_path: str | None
    state: str

    @property
    def dirty(self):
        return bool(self.dirty_cases or self.shared_without_case)

    @property
    def hidden_dirty(self):
        return self.dirty_cases - {self.selected}


class DraftSession:
    """In-memory fingerprints only; no saved file access or automatic writes."""

    def __init__(self, wizard):
        _, self._initial_cases, _ = _session_fingerprints(wizard)
        self._checkpoints = {}
        self._tracked = set()
        self._last_event = None

    def _read(self, wizard):
        shared, cases, meaningful_shared = _session_fingerprints(wizard)
        selected = wizard.field("case_type")
        if not is_supported_case_type(selected):
            selected = None
        return selected, shared, cases, meaningful_shared

    def checkpoint(self, wizard, path, *, restored=False):
        selected, shared, cases, _ = self._read(wizard)
        if selected is None:
            raise ValueError("没有可以保存的案由")
        canonical = canonical_draft_path(path)
        for case, (_, _, previous_path, _) in list(self._checkpoints.items()):
            if case != selected and canonical_draft_path(previous_path) == canonical:
                del self._checkpoints[case]
        self._tracked.add(selected)
        self._checkpoints[selected] = (shared, cases[selected], os.fspath(path), restored)
        self._last_event = None

    def record_event(self, wizard, event):
        selected, shared, cases, _ = self._read(wizard)
        self._last_event = (selected, shared, cases, event)

    def inspect(self, wizard):
        selected, shared, cases, meaningful_shared = self._read(wizard)
        dirty = set()
        for case, digest in cases.items():
            checkpoint = self._checkpoints.get(case)
            relevant = case == selected or case in self._tracked or digest != self._initial_cases[case]
            if not relevant:
                continue
            if checkpoint is not None:
                if (shared, digest) != checkpoint[:2]:
                    dirty.add(case)
            elif (case in self._tracked or digest != self._initial_cases[case]
                  or (case == selected and meaningful_shared)):
                dirty.add(case)
        pending_cases = {case for case, _, _, _ in _pending_table_edits(wizard)}
        dirty.update(pending_cases)
        shared_without_case = selected is None and meaningful_shared
        checkpoint = self._checkpoints.get(selected)
        if not pending_cases and self._last_event and self._last_event[:3] == (selected, shared, cases):
            label = self._last_event[3]
        elif selected in dirty:
            label = "dirty"
        elif checkpoint:
            label = "restored" if checkpoint[3] else "saved"
        elif selected is not None:
            label = "new"
        else:
            label = "pristine"
        return DraftSessionState(selected, frozenset(dirty), shared_without_case,
                                 checkpoint[2] if checkpoint else None, label)


# --------------------------------------------------------------------------- #
# Restore
# --------------------------------------------------------------------------- #


def _apply_case_type(wizard, case_type):
    combo = wizard.case_selection_page.case_combo
    index = combo.findData(case_type)
    if index < 0:
        raise ValueError("草稿中的案件类型不在当前支持范围内。")
    combo.setCurrentIndex(index)


def fill_party_card(widget, record):
    validate_party_record_for_ui(record, widget)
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


_fill_party_card = fill_party_card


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
        widget["party_id"] = record["party_id"]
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
        widget = getattr(page, spec.widget)
        value = document.fields[spec.key]
        validate_widget_text_for_ui(widget, value, f"案情字段 {spec.key}")
        _write_text(widget, value)


_TRIMMED_PARTY_FIELDS = frozenset(("gender", "birth_date", "ethnicity", "ethnicity_other", "occupation", *OPTIONAL_PARTY_FIELDS))
_TOKEN_FIELDS = frozenset(("r_lessee_claims", "c_buyer_claims", "cs_increase_grounds"))


def _trim_record(record):
    return {key: value.strip() if isinstance(value, str) else value for key, value in record.items()}


def _assert_record_values(expected, actual, label):
    if expected.keys() != actual.keys():
        _unrepresentable(label)
    for key in expected:
        if expected[key] != actual[key]:
            _unrepresentable(f"{label}.{key}")


def _blank_generated_party(record):
    return all(
        value == ("unconfirmed" if key == "service_address_source" else False if key == "is_company" else "")
        for key, value in record.items() if key != "party_id"
    )


def _verify_persistent_restore(wizard, document):
    """Reject an isolated candidate if a persistent value would be lost.

    Compare before route replay: page history, automatic evidence suggestions
    and preview/fee calculations are not persisted user content. Only the
    established adapter's trimming, set-like checkbox tokens and generated
    blank placeholder rules are normalized here. IDs remain exact.
    """
    expected = document.to_payload()
    actual = _capture_case_payload(wizard, document.case_type, document.resume_page)
    for key, value in expected["fields"].items():
        observed = actual["fields"][key]
        if key in _TOKEN_FIELDS:
            tokens = lambda raw: {part.strip() for part in raw.split(",") if part.strip()}
            if tokens(value) == tokens(observed):
                continue
        if value != observed:
            _unrepresentable(f"案情字段 {key}")
    _assert_record_values(expected["factual_flags"], actual["factual_flags"], "事实确认")

    for side, old_rows in expected["parties"].items():
        new_rows = actual["parties"][side]
        if not old_rows and side in ("plaintiffs", "defendants") and len(new_rows) == 1 and _blank_generated_party(new_rows[0]):
            continue
        if len(old_rows) != len(new_rows):
            _unrepresentable(f"当事人 {side}")
        for i, (old, new) in enumerate(zip(old_rows, new_rows, strict=True), 1):
            old = {key: value.strip() if key in _TRIMMED_PARTY_FIELDS else value for key, value in old.items()}
            _assert_record_values(old, new, f"当事人 {side}[{i}]")

    old_agent, new_agent = expected["agent"], actual["agent"]
    if old_agent is not None and new_agent is not None:
        _assert_record_values(_trim_record(old_agent), new_agent, "委托代理人")
    elif old_agent != new_agent:
        _unrepresentable("委托代理人")

    # The ledger adapters omit entirely blank rows, while association rows
    # retain every stable defendant ID once any entry holds user content.
    for key in ("repayments", "loan_disbursements", "loan_guarantors", "rental_obligations",
                "statutory_representatives", "support_payments", "labor_service_payments"):
        old_rows = [_trim_record(row) for row in expected[key]]
        new_rows = actual[key]
        if key in ("repayments", "loan_disbursements", "support_payments", "labor_service_payments"):
            old_rows = [row for row in old_rows if any(row.values())]
        elif key in ("loan_guarantors", "rental_obligations") and not any(
            any(value for field, value in row.items() if field != "defendant_id") for row in old_rows
        ):
            old_rows = []
        if len(old_rows) != len(new_rows):
            _unrepresentable(f"草稿 {key}")
        for i, (old, new) in enumerate(zip(old_rows, new_rows, strict=True), 1):
            if key == "statutory_representatives":
                old = dict(old, plaintiff_ids=sorted(old["plaintiff_ids"]))
                new = dict(new, plaintiff_ids=sorted(new["plaintiff_ids"]))
            _assert_record_values(old, new, f"草稿 {key}[{i}]")

    _assert_record_values(expected["evidence"], actual["evidence"], "证据清单")
    _assert_record_values(expected["preservation"], actual["preservation"], "财产保全")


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

    for spec in FLAG_SPECS[case_type]:
        value = flags[spec.name]
        if spec.control == "tri_state_radios":
            yes_btn, no_btn, unknown_btn = (
                getattr(page, attr) for attr in spec.control_attrs
            )
            _set_tri_state(yes_btn, no_btn, unknown_btn, value)
        elif spec.control == "combo":
            combo = getattr(page, spec.control_attrs[0])
            index = combo.findData(value)
            if value is not None and index < 0:
                raise AssertionError(f"草稿中的{spec.error_label}不在当前支持范围内。")
            combo.setCurrentIndex(index if index >= 0 else 0)
        elif spec.control == "choice_buttons":
            _select_choice(getattr(page, spec.control_attrs[0]), value)
        else:
            raise AssertionError(f"未知的控件类型：{spec.control}")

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
    for records in (document.plaintiffs, document.defendants, document.third_parties):
        for record in records:
            validate_party_record_for_ui(record)
    validate_agent_record_for_ui(wizard.party_page, document.agent)
    # The preservation panel keeps raw data until its editor opens. Check the
    # modal's multiline values now as well, so accepting an unchanged dialog
    # later cannot silently normalize a restored legacy value.
    for key in ("guarantee_detail", "network_inquiry_reason", "urgency_facts"):
        _validate_plain_text_for_ui(document.preservation[key], f"财产保全.{key}")
    _apply_case_type(wizard, document.case_type)
    _apply_parties(wizard, document)

    page = claim_page(wizard, document.case_type)
    _apply_fields(page, document)
    _apply_flags(page, document)
    if document.case_type == "rental":
        page.restore_obligation_rows(document.rental_obligations)
    if document.case_type == "loan":
        page.set_disbursement_rows(document.loan_disbursements)
        page.restore_guarantor_rows(document.loan_guarantors)
        page.set_repayment_rows(document.repayment_rows)
    if document.case_type == "child_support":
        page.set_statutory_rep_data(document.statutory_representatives)
        page.set_payment_rows(document.support_payments)
    if document.case_type == "labor_service":
        page.set_payment_rows(document.labor_service_payments)

    wizard.evidence_page.restore_evidence(
        document.case_type, document.evidence_state, document.evidence_rows
    )
    wizard.export_page.set_preservation_data(document.preservation)
    _verify_persistent_restore(wizard, document)

    resume_page, note = resolve_resume_page(wizard, document)
    target_id = page_id(wizard, resume_page)
    wizard._restoring_draft_route = True
    try:
        reached_id = _replay_visited_route(wizard, target_id)
    finally:
        wizard._restoring_draft_route = False
    if reached_id != target_id:
        # Defensive: the replay stopped at a page whose prerequisites are not
        # met. Report the page the wizard really opened instead of claiming the
        # stored step was honoured.
        resume_page = page_name(wizard)
        note = note or "草稿记录的步骤暂无法直接恢复，已从最近的有效步骤继续。"
    return RestoreResult(resume_page=resume_page, resume_page_id=reached_id, note=note)
