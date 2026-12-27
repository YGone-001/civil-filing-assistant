# File: presenters/model_builder.py
# Purpose: Build a case model from wizard field values (shared by export and preview)
# Encoding: UTF-8
"""Collect wizard input into a case model.

``build_case_model`` is the single place that maps wizard fields onto a
:class:`~models.case_model.CaseTemplate`. Both the on-screen preview and the
finally exported document are derived from this same source, so they cannot
drift apart.
"""

from models.case_model import (
    AgentInfo,
    ChildSupportCaseModel,
    ContractCaseModel,
    DivorceCaseModel,
    EvidenceItem,
    LaborCaseModel,
    LaborServiceCaseModel,
    LoanCaseModel,
    PartyInfo,
    PropertyCaseModel,
    RentalCaseModel,
    StatutoryRepresentativeInfo,
)
from models.field_registry import (
    EXTRA_FIELD_PREFIX,
    FLAG_SPECS,
    TEXT_FIELDS,
    read_flag_from_page,
)
from models.preservation import PreservationApplication

_MODEL_BY_CASE_TYPE = {
    "loan": LoanCaseModel,
    "contract": ContractCaseModel,
    "property": PropertyCaseModel,
    "labor": LaborCaseModel,
    "divorce": DivorceCaseModel,
    "rental": RentalCaseModel,
    "child_support": ChildSupportCaseModel,
    "labor_service": LaborServiceCaseModel,
}

# Single supported-case registry shared by model building, wizard routing and
# presenter validation. Unknown identifiers must fail closed everywhere: they
# may never silently become a loan case.
SUPPORTED_CASE_TYPES = frozenset(_MODEL_BY_CASE_TYPE)


def is_supported_case_type(case_type):
    """Return ``True`` only for the supported case-type identifiers; never raises.

    This is the one validation contract shared by model construction, wizard
    routing, preview and Finish/export. Malformed strings, unsupported
    strings, missing values, non-string values and unhashable values (which
    would raise ``TypeError`` on a frozenset membership test) are all rejected
    without raising, and nothing is coerced into a valid identifier.
    """
    return isinstance(case_type, str) and case_type in _MODEL_BY_CASE_TYPE


class UnsupportedCaseTypeError(ValueError):
    """Raised when the wizard reports a case type outside the supported registry."""


def _model_for(case_type):
    """Return the model instance for a supported case type; fail closed otherwise."""
    if not is_supported_case_type(case_type):
        raise UnsupportedCaseTypeError(f"不支持的案由类型：{case_type!r}")
    return _MODEL_BY_CASE_TYPE[case_type]()


def _text(value):
    return (value or "").strip()


def _resolve_ethnicity(p_data):
    """Resolve the raw combo choice plus free-text companion into the final value.

    The party page stores ``ethnicity`` verbatim (it may literally be "其他")
    so a draft can restore the combo state; only here does "其他" become the
    user's typed name.
    """
    ethnicity = _text(p_data.get("ethnicity"))
    if ethnicity == "其他":
        return _text(p_data.get("ethnicity_other"))
    return ethnicity


def named_defendant_indices(defendants, selected):
    """Map card positions to the named parties actually added to the model."""
    named = [i for i, party in enumerate(defendants) if _text(party.get("name"))]
    positions = {card: index for index, card in enumerate(named)}
    if any(card not in positions for card in selected):
        # Never substitute a different party or silently accept a subset.
        return []
    return [positions[card] for card in selected]


def _add_parties(model, party_data):
    for party_type, key in enumerate(("plaintiffs", "defendants", "third_parties")):
        for p_data in party_data.get(key, []):
            if not _text(p_data.get("name")):
                # Incomplete parties are skipped here, but the presenter blocks
                # export entirely when a required party is missing.
                continue
            # Keyword arguments: PartyInfo's parameter list keeps growing with
            # the document conventions, and positional order is a trap.
            model.party_manager.add_party(party_type, PartyInfo(
                name=p_data["name"],
                id_number=p_data.get("id_number", ""),
                address=p_data.get("address", ""),
                phone=p_data.get("phone", ""),
                is_company=p_data.get("is_company", False),
                legal_representative=p_data.get("legal_representative", ""),
                credit_code=p_data.get("credit_code", ""),
                gender=p_data.get("gender", ""),
                birth_date=p_data.get("birth_date", ""),
                ethnicity=_resolve_ethnicity(p_data),
                occupation=p_data.get("occupation", ""),
                service_address_source=p_data.get(
                    "service_address_source", "unconfirmed"
                ),
                id_type=p_data.get("id_type", ""),
                workplace=p_data.get("workplace", ""),
                position=p_data.get("position", ""),
                habitual_residence=p_data.get("habitual_residence", ""),
                registered_address=p_data.get("registered_address", ""),
                organization_type=p_data.get("organization_type", ""),
            ))


def _add_agent(model, view):
    """Attach the optional agent; the section stays case-level, plaintiff-side."""
    agent_data = view.party_page.get_agent_data()
    if not agent_data:
        return
    if not _text(agent_data.get("name")):
        # An opened-but-nameless section is a UI state, not an agent: the
        # document paragraph needs a name to attach the remaining details to.
        return
    model.agent = AgentInfo(
        name=_text(agent_data.get("name")),
        type=_text(agent_data.get("type")),
        org=_text(agent_data.get("org")),
        phone=_text(agent_data.get("phone")),
        authority=_text(agent_data.get("authority")),
    )


_CLAIM_PAGE_ATTR = {
    "loan": "loan_claim_page",
    "contract": "contract_claim_page",
    "property": "property_claim_page",
    "labor": "labor_claim_page",
    "divorce": "divorce_claim_page",
    "rental": "rental_claim_page",
    "child_support": "child_support_claim_page",
    "labor_service": "labor_service_claim_page",
}


def _fill_registered_fields(view, model, case_type, page=None):
    """Map every declared FieldSpec and FlagSpec onto *model* from *view*/*page*.

    Advisory-only fields declared in :mod:`models.field_registry` (such as
    ``social_sec_info`` on the labor case) are preserved onto the model verbatim.
    """
    for spec in TEXT_FIELDS[case_type]:
        if spec.model_attr:
            setattr(model, spec.model_attr, view.field(spec.key))
    choices = {}
    for spec in FLAG_SPECS[case_type]:
        if not spec.model_attr:
            continue
        value = read_flag_from_page(page, spec)
        choices[spec.name] = value
        if value is None and spec.model_default is not None:
            value = spec.model_default
        setattr(model, spec.model_attr, value)
    return choices


def _fill_loan_custom(view, page, model):
    model.disbursement_records = page.get_disbursement_rows()
    model.guarantor_rows = page.get_guarantor_rows()
    model.repayment_records = page.get_repayment_rows()


def _penalty_calc_standard_for(method, lpr_value, lpr_multiple):
    """Map a verified calculator method to the standard it actually used.

    Explicit method-to-standard contract: a daily 万五 calculation is
    described by its own convention, never by the LPR parameters, and an LPR
    calculation is described only by the parameters in effect. Any unknown
    method (or missing LPR parameters for the LPR method) yields an empty
    standard so the claim falls back to the neutral manual-amount wording.
    """
    if method == "daily_5_per_10k":
        return "日万分之五"
    if method == "lpr_multiple" and lpr_value and lpr_multiple:
        return f"{lpr_value}%×{lpr_multiple}"
    return ""


def _fill_contract_custom(view, page, model):
    model.buyer_claims = page.get_buyer_claims()
    lpr_value = _text(view.field("c_lpr_value"))
    lpr_multiple = _text(view.field("c_lpr_multiple"))

    # The calculation description is derived from the verified provenance
    # (which calculator actually produced the amount) and only from the
    # parameters that calculator uses; a manually typed amount carries no
    # calculation description at all.
    basis = page.get_penalty_calc_basis()
    standard = _penalty_calc_standard_for(
        basis["method"] if basis else None, lpr_value, lpr_multiple
    )
    if basis is not None and standard:
        model.penalty_calc_method = basis["method"]
        model.penalty_calc_cutoff = basis["cutoff"]
        model.penalty_calc_standard = standard
    else:
        # No valid provenance: fail closed to the neutral description instead
        # of risking a mismatched calculation standard.
        model.penalty_calc_method = ""
        model.penalty_calc_cutoff = ""
        model.penalty_calc_standard = ""


def _fill_rental_custom(_view, page, model):
    model.defendant_obligation_rows = page.get_obligation_rows()
    model.lessee_claims = page.get_lessee_claims()


def _fill_child_support_custom(_view, page, model):
    from utils.child_support_security import CAPACITY_MINOR

    model.support_payments = page.get_payment_rows()
    model.increase_grounds = page.get_increase_grounds()
    if model.plaintiff_capacity == CAPACITY_MINOR:
        p_indices = tuple(range(max(1, len(model.party_manager.plaintiffs))))
        model.statutory_representatives = [
            StatutoryRepresentativeInfo(
                plaintiff_indices=row.get("plaintiff_indices", p_indices),
                name=row.get("name", ""),
                gender=row.get("gender", ""),
                birth_date=row.get("birth_date", ""),
                ethnicity=row.get("ethnicity", ""),
                relation=row.get("relation", ""),
                qualification_basis=row.get("qualification_basis", ""),
                id_type=row.get("id_type", ""),
                id_number=row.get("id_number", ""),
                phone=row.get("phone", ""),
                address=row.get("address", ""),
                service_address_source=row.get("service_address_source", "unconfirmed"),
                confirmed=bool(row.get("confirmed", False)),
            )
            for row in page.get_statutory_rep_data(for_draft=False)
        ]
    else:
        model.statutory_representatives = []


def _fill_labor_service_custom(_view, page, model):
    model.payment_records = page.get_payment_rows()


_CUSTOM_FILLERS = {
    "loan": _fill_loan_custom,
    "contract": _fill_contract_custom,
    "rental": _fill_rental_custom,
    "child_support": _fill_child_support_custom,
    "labor_service": _fill_labor_service_custom,
}


def _fill_extras(view, model, case_type):
    """Copy the optional user-supplied claims/facts onto the model."""
    prefix = EXTRA_FIELD_PREFIX[case_type]
    claims_text = view.field(f"{prefix}_extra_claims") or ""
    facts_text = view.field(f"{prefix}_extra_facts") or ""
    model.extra_claims = [
        line.strip() for line in str(claims_text).splitlines() if line.strip()
    ]
    model.extra_facts = str(facts_text).strip()


def build_case_model(view):
    """Return a populated case model for the wizard's current selection."""
    model, _ = build_export_snapshot(view)
    return model


def build_export_snapshot(view):
    """Read once. Eligibility must see unset roles even if rendering has defaults."""
    case_type = view.field("case_type")
    model = _model_for(case_type)

    party_data = view.party_page.get_party_data()
    _add_parties(model, party_data)

    _add_agent(model, view)

    custom_filler = _CUSTOM_FILLERS.get(case_type)
    page = (
        getattr(view, _CLAIM_PAGE_ATTR[case_type])
        if (FLAG_SPECS[case_type] or custom_filler is not None)
        else None
    )
    choices = _fill_registered_fields(view, model, case_type, page=page)
    if custom_filler is not None:
        custom_filler(view, page, model)
    _fill_extras(view, model, case_type)

    for name, target in view.evidence_page.get_exportable_evidence_items():
        model.evidences.append(EvidenceItem(name, target))

    export_page = getattr(view, "export_page", None)
    if export_page is not None and hasattr(export_page, "get_preservation_data"):
        model.preservation = PreservationApplication.from_dict(
            export_page.get_preservation_data()
        )
        model.preservation.target_defendant_indices = named_defendant_indices(
            party_data["defendants"], model.preservation.target_defendant_indices,
        )
        model.preservation.manual_claim_confirmed = (
            getattr(export_page, "manual_claim_confirmed", False) is True
        )

    return model, choices
