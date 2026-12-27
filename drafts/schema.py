# File: drafts/schema.py
# Purpose: Versioned, strictly validated draft document (no Qt, no widgets).
# Encoding: UTF-8
"""The validated draft document contract.

A draft is *not* an export model. ``presenters.model_builder.build_case_model``
produces an export-oriented object whose job is to render documents; a draft
must instead preserve exactly what the user typed - including incomplete
parties, blank optional fields, unresolved confirmations and a deliberately
emptied evidence list - so the wizard can be rebuilt pixel-for-pixel on the
next launch.

The document is therefore a flat, explicit, versioned record:

* ``fields``        - the case-specific text inputs, keyed by their existing
                      wizard field identifiers (never renamed here), including
                      the optional user-supplied claims/facts additions;
* ``parties``       - ordered plaintiff, defendant and optional third-party records;
* ``rental_obligations`` - optional rental breakdown in defendant card order;
* ``factual_flags`` - tri-state confirmations where ``None`` means "unconfirmed";
* ``evidence``      - the row list plus the page's own state label;
* ``resume_page``   - a stable *page name*, never a numeric Qt page id;
* ``agent``         - the optional litigation agent record, ``None`` while the
                      party page's agent section stays closed.

Deliberately excluded: generated DOCX content, rendered claims/facts, derived
calculation results, the contract calculator provenance, temporary paths,
runtime object identities and any application secret. Excluding the
provenance is a security decision, not an omission: a restored amount has not
been recomputed, so it must fall back to the neutral "manual amount" wording
(see :mod:`views.draft_io`).

Validation is strict. Unknown keys, missing keys, unknown case types,
unknown schema versions and out-of-range collections are all rejected; nothing
is coerced or defaulted. The single exception is the explicit, versioned
migration of an older schema (see :func:`_migrate`), which runs before the
strict validation of the current version.
"""

import json
from dataclasses import dataclass, field
from typing import Optional

from drafts.errors import DraftFileTooLargeError, DraftValidationError
from drafts.party_links import check_party_id, encode_party_links, new_party_id, resolve_party_links
from drafts.storage import MAX_PLAINTEXT_BYTES
from models.case_model import (
    AGENT_TYPES,
    AGENT_AUTHORITY_LIMIT,
    OPTIONAL_PARTY_FIELDS,
    RENTAL_OBLIGATION_TEXT_LIMITS,
    SERVICE_ADDRESS_SOURCES,
    STATUTORY_REP_KEYS,
    STATUTORY_REP_TEXT_LIMITS,
)
from models.field_registry import (
    CASE_TYPES,
    CLAIM_PAGE_NAMES_BY_CASE,
    FLAG_FIELDS,
    FieldSpec,
    LONG_TEXT_LIMIT,
    NUMERIC_LIMIT,
    STRING_FLAGS,
    STRING_FLAG_VALUES,
    TEXT_FIELDS,
    TEXT_LIMIT,
    TRI_STATE_FLAGS,
)
from models.constants import (
    BUYER_CLAIMS,
    DISBURSEMENT_KEYS,
    DISBURSEMENT_TEXT_LIMITS,
    GUARANTEE_PERIOD_MODES,
    GUARANTEE_TYPES,
    LABOR_SERVICE_PAYMENT_KEYS,
    LABOR_SERVICE_PAYMENT_TEXT_LIMITS,
    LOAN_GUARANTOR_KEYS,
    LOAN_GUARANTOR_TEXT_LIMITS,
    MAX_DISBURSEMENT_ROWS,
    MAX_LABOR_SERVICE_PAYMENTS,
    MAX_PRESERVATION_CLUES,
    PRESERVATION_CLUES_MODES,
    PRESERVATION_CLUE_KEYS,
    PRESERVATION_CLUE_TEXT_LIMITS,
    PRESERVATION_CLUE_TYPES,
    PRESERVATION_GUARANTEE_MODES,
    PRESERVATION_KEYS,
    PRESERVATION_TEXT_LIMITS,
)
from models.preservation import default_preservation_dict
from utils.child_support_security import INCREASE_GROUNDS, MAX_MINOR_PLAINTIFFS
from utils.rental_security import LESSEE_CLAIMS

#: Version of the *inner* JSON document (independent of the envelope version).
SCHEMA_VERSION = 20

#: Older inner-document versions that :func:`_migrate` can upgrade.
MIGRATABLE_VERSIONS = tuple(range(1, SCHEMA_VERSION))

#: Stable page names used by ``resume_page`` (never numeric Qt ids).
RESUME_PAGES = (
    "welcome",
    "case_selection",
    "party",
    "loan_claim",
    "contract_claim",
    "property_claim",
    "labor_claim",
    "divorce_claim",
    "rental_claim",
    "child_support_claim",
    "labor_service_claim",
    "evidence",
    "export",
)

#: The evidence page's four states, duplicated here so the storage contract
#: stays Qt-free. ``views.pages.evidence`` owns the same names; a test asserts
#: the two definitions cannot drift.
EVIDENCE_STATES = (
    "NOT_INITIALIZED",
    "INITIALIZED_WITH_SUGGESTIONS",
    "USER_MODIFIED",
    "USER_EXPLICITLY_CLEARED",
)

#: States that may not carry any row, enforced on both save and load.
EMPTY_EVIDENCE_STATES = ("NOT_INITIALIZED", "USER_EXPLICITLY_CLEARED")

#: Bounds kept local for non-field records; text-field limits live in
#: :mod:`models.field_registry` (``TEXT_LIMIT``, ``LONG_TEXT_LIMIT``, ``NUMERIC_LIMIT``).
MAX_PARTIES_PER_SIDE = 20
MAX_EVIDENCE_ROWS = 50
MAX_DOCUMENT_BYTES = MAX_PLAINTEXT_BYTES

PARTY_TEXT_LIMITS = {
    "name": 200,
    "id_number": 100,
    "address": 500,
    "phone": 50,
    "credit_code": 100,
    "legal_representative": 100,
    # Natural-person detail fields added in schema version 4. The party page
    # keeps the raw combo selection (``ethnicity`` may literally be "其他")
    # and the free-text companion; the presenter resolves the pair into the
    # model's final ethnicity, so the draft must store both verbatim.
    "gender": 10,
    "birth_date": 20,
    "ethnicity": 30,
    "ethnicity_other": 30,
    "occupation": 100,
    "service_address_source": 40,
    **{key: limit for key, (_, limit, _) in OPTIONAL_PARTY_FIELDS.items()},
}
PARTY_KEYS = tuple(PARTY_TEXT_LIMITS) + ("is_company",)

#: Party record keys that schema version 4 introduced; migration fills them
#: blank instead of guessing any value.
_PARTY_KEYS_ADDED_IN_V4 = ("gender", "birth_date", "ethnicity", "ethnicity_other", "occupation")

#: Party record key introduced in version 7; old drafts never asked for it and
#: are migrated to the safe "unconfirmed" source.
_PARTY_KEY_ADDED_IN_V7 = "service_address_source"

EVIDENCE_TEXT_LIMITS = {"name": 500, "target": 1000}

#: Loan repayment ledger. The amount is stored as text so the draft keeps the
#: user's exact input; validation only checks that it is a finite number.
MAX_REPAYMENT_ROWS = 50
REPAYMENT_TEXT_LIMITS = {"date": 20, "amount": 40, "method": 100, "note": 500}
REPAYMENT_KEYS = tuple(REPAYMENT_TEXT_LIMITS)

#: Top-level keys up to version 3. Version 4 appended ``agent``; the strict
#: top-level key check must run against the document's own version so legacy
#: drafts reach :func:`_migrate` instead of being rejected up front.
_DOCUMENT_KEYS_V3 = (
    "schema_version",
    "case_type",
    "fields",
    "parties",
    "factual_flags",
    "evidence",
    "resume_page",
)

_DOCUMENT_KEYS_V8 = _DOCUMENT_KEYS_V3 + ("agent",)
_DOCUMENT_KEYS_V9 = _DOCUMENT_KEYS_V8 + ("repayments",)
_DOCUMENT_KEYS_V10 = _DOCUMENT_KEYS_V9 + ("rental_obligations",)
_DOCUMENT_KEYS_V15 = _DOCUMENT_KEYS_V10 + ("statutory_representatives", "support_payments")
_DOCUMENT_KEYS_V16 = _DOCUMENT_KEYS_V15 + ("loan_disbursements",)
_DOCUMENT_KEYS_V17 = _DOCUMENT_KEYS_V16 + ("loan_guarantors",)
_DOCUMENT_KEYS_V18 = _DOCUMENT_KEYS_V17 + ("labor_service_payments",)
_DOCUMENT_KEYS = _DOCUMENT_KEYS_V18 + ("preservation",)

#: Agent record contract: ``None`` (section never opened) or a complete
#: record. An empty string for ``type`` means "no role stated".
_AGENT_TEXT_LIMITS = {
    "name": 100, "type": 20, "org": 200, "phone": 50, "authority": AGENT_AUTHORITY_LIMIT,
}
_AGENT_KEYS = tuple(_AGENT_TEXT_LIMITS)

_PARTY_GROUP_KEYS_V9 = ("plaintiffs", "defendants")
_PARTY_GROUP_KEYS = (*_PARTY_GROUP_KEYS_V9, "third_parties")
_EVIDENCE_KEYS = ("state", "rows")

__all__ = [
    "CASE_TYPES",
    "CLAIM_PAGE_NAMES_BY_CASE",
    "DraftDocument",
    "EVIDENCE_STATES",
    "FLAG_FIELDS",
    "FieldSpec",
    "MAX_DOCUMENT_BYTES",
    "PARTY_KEYS",
    "RESUME_PAGES",
    "SCHEMA_VERSION",
    "TEXT_FIELDS",
    "factual_flag_names",
    "from_json_bytes",
    "to_json_bytes",
    "validate_document",
]


def factual_flag_names(case_type):
    """Return the confirmation names stored for *case_type*."""
    return FLAG_FIELDS[case_type]


@dataclass(frozen=True)
class DraftDocument:
    """A fully validated, immutable-in-practice draft document."""

    case_type: str
    fields: dict
    plaintiffs: tuple
    defendants: tuple
    factual_flags: dict
    evidence_state: str
    evidence_rows: tuple
    repayment_rows: tuple
    resume_page: str
    agent: Optional[dict] = None
    schema_version: int = SCHEMA_VERSION
    third_parties: tuple = ()
    rental_obligations: tuple = ()
    statutory_representatives: tuple = ()
    support_payments: tuple = ()
    loan_disbursements: tuple = ()
    loan_guarantors: tuple = ()
    labor_service_payments: tuple = ()
    preservation: dict = field(default_factory=default_preservation_dict)

    def to_payload(self):
        """Return the wire representation (insertion ordered, no extra keys)."""
        pres = dict(self.preservation or default_preservation_dict())
        pres["clues"] = [dict(row) for row in pres.get("clues", [])]
        pres["target_defendant_indices"] = list(pres.get("target_defendant_indices", []))
        return encode_party_links({
            "schema_version": self.schema_version,
            "case_type": self.case_type,
            "fields": dict(self.fields),
            "parties": {
                "plaintiffs": [dict(record) for record in self.plaintiffs],
                "defendants": [dict(record) for record in self.defendants],
                "third_parties": [dict(record) for record in self.third_parties],
            },
            "factual_flags": dict(self.factual_flags),
            "evidence": {
                "state": self.evidence_state,
                "rows": [dict(row) for row in self.evidence_rows],
            },
            "repayments": [dict(row) for row in self.repayment_rows],
            "loan_disbursements": [dict(row) for row in self.loan_disbursements],
            "loan_guarantors": [dict(row) for row in self.loan_guarantors],
            "rental_obligations": [dict(row) for row in self.rental_obligations],
            "statutory_representatives": [
                dict(row) for row in self.statutory_representatives
            ],
            "support_payments": [dict(row) for row in self.support_payments],
            "labor_service_payments": [dict(row) for row in self.labor_service_payments],
            "preservation": pres,
            "resume_page": self.resume_page,
            "agent": dict(self.agent) if self.agent is not None else None,
        })

    def party_count(self):
        return len(self.plaintiffs) + len(self.defendants) + len(self.third_parties)


# --------------------------------------------------------------------------- #
# Validation
# --------------------------------------------------------------------------- #


def _require_mapping(value, label):
    if not isinstance(value, dict):
        raise DraftValidationError(f"{label} 必须是对象。")
    return value


def _require_exact_keys(mapping, expected, label):
    """Reject any structural drift without echoing attacker-controlled keys."""
    if set(mapping) != set(expected):
        raise DraftValidationError(f"{label} 的字段集合不符合草稿格式。")


def _require_text(value, label, limit):
    if not isinstance(value, str):
        raise DraftValidationError(f"{label} 必须是字符串。")
    if len(value) > limit:
        raise DraftValidationError(f"{label} 超出允许的长度上限。")
    for char in value:
        code = ord(char)
        if code < 0x20 and char not in "\n\t":
            raise DraftValidationError(f"{label} 含有不支持的控制字符。")
        if 0xD800 <= code <= 0xDFFF:
            raise DraftValidationError(f"{label} 含有无效的 Unicode 代理字符。")
    return value


def _require_numeric(value, label):
    """Reject non-numeric text in a monetary/rate field.

    The UI validators already block such input; this check exists so a
    tampered file cannot inject arbitrary text into a numeric field. The
    authoritative parser is reused rather than re-implemented.
    """
    from models.calculations import CalculationError, parse_decimal

    try:
        parse_decimal(value, label)
    except CalculationError:
        raise DraftValidationError(f"{label} 不是有效数字。")


def _validate_fields(case_type, value):
    mapping = _require_mapping(value, "fields")
    specs = TEXT_FIELDS[case_type]
    _require_exact_keys(mapping, [spec.key for spec in specs], "fields")
    validated = {}
    for spec in specs:
        text = _require_text(mapping[spec.key], f"字段 {spec.key}", spec.limit)
        if spec.numeric:
            _require_numeric(text, f"字段 {spec.key}")
        if case_type == "child_support" and spec.key == "cs_increase_grounds" and text:
            tokens = [part.strip() for part in text.split(",") if part.strip()]
            if any(token not in INCREASE_GROUNDS for token in tokens):
                raise DraftValidationError(
                    "字段 cs_increase_grounds 包含不受支持的增加抚养费法定事由标识。"
                )
        if case_type == "rental" and spec.key == "r_lessee_claims" and text:
            tokens = [part.strip() for part in text.split(",") if part.strip()]
            if any(token not in LESSEE_CLAIMS for token in tokens):
                raise DraftValidationError(
                    "字段 r_lessee_claims 包含不受支持的承租人诉求标识。"
                )
        if case_type == "contract" and spec.key == "c_buyer_claims" and text:
            tokens = [part.strip() for part in text.split(",") if part.strip()]
            if any(token not in BUYER_CLAIMS for token in tokens):
                raise DraftValidationError(
                    "字段 c_buyer_claims 包含不受支持的买受人诉求标识。"
                )
        validated[spec.key] = text
    return validated


def _validate_party_record(record, label):
    mapping = _require_mapping(record, label)
    _require_exact_keys(mapping, PARTY_KEYS, label)
    validated = {}
    for key, limit in PARTY_TEXT_LIMITS.items():
        validated[key] = _require_text(mapping[key], f"{label}.{key}", limit)
    source = validated["service_address_source"]
    if source not in SERVICE_ADDRESS_SOURCES:
        raise DraftValidationError(
            f"{label}.service_address_source 不是受支持的取值。"
        )
    is_company = mapping["is_company"]
    if not isinstance(is_company, bool):
        raise DraftValidationError(f"{label}.is_company 必须是布尔值。")
    validated["is_company"] = is_company
    return validated


def _validate_party_group(value, label, *, legacy=False):
    mapping = _require_mapping(value, "parties")
    _require_exact_keys(mapping, _PARTY_GROUP_KEYS, "parties")
    groups = {}
    seen = set()
    for key in _PARTY_GROUP_KEYS:
        rows = mapping[key]
        if not isinstance(rows, list):
            raise DraftValidationError(f"{label}.{key} 必须是数组。")
        if len(rows) > MAX_PARTIES_PER_SIDE:
            raise DraftValidationError(f"{label}.{key} 的当事人数量超出上限。")
        validated = []
        for index, record in enumerate(rows):
            path = f"{label}.{key}[{index}]"
            data = dict(_require_mapping(record, path))
            party_id = new_party_id() if legacy else data.pop("party_id", None)
            check_party_id(party_id, seen)
            validated.append(dict(_validate_party_record(data, path), party_id=party_id))
        groups[key] = tuple(validated)
    return groups


def _validate_agent(value):
    """Validate the optional agent record; ``None`` means "section closed".

    Every field stays optional text (an opened-but-blank section is a real
    user state), but a stated role must come from the shared vocabulary the
    party page's combo offers.
    """
    if value is None:
        return None
    mapping = _require_mapping(value, "agent")
    _require_exact_keys(mapping, _AGENT_KEYS, "agent")
    validated = {}
    for key, limit in _AGENT_TEXT_LIMITS.items():
        validated[key] = _require_text(mapping[key], f"agent.{key}", limit)
    if validated["type"] and validated["type"] not in AGENT_TYPES:
        raise DraftValidationError("agent.type 不是受支持的取值。")
    return validated


def _validate_rental_obligations(case_type, value, defendant_count):
    if not isinstance(value, list):
        raise DraftValidationError("rental_obligations 必须是数组。")
    if value and (case_type != "rental" or len(value) != defendant_count):
        raise DraftValidationError("租赁义务记录必须与被告卡片逐一对应。")
    rows = []
    for index, row in enumerate(value):
        label = f"rental_obligations[{index}]"
        record = _require_mapping(row, label)
        _require_exact_keys(record, RENTAL_OBLIGATION_TEXT_LIMITS, label)
        rows.append({
            key: _require_text(record[key], f"{label}.{key}", limit)
            for key, limit in RENTAL_OBLIGATION_TEXT_LIMITS.items()
        })
    return tuple(rows)


def _validate_flags(case_type, value):
    mapping = _require_mapping(value, "factual_flags")
    names = FLAG_FIELDS[case_type]
    _require_exact_keys(mapping, names, "factual_flags")
    validated = {}
    for name in names:
        raw = mapping[name]
        if name in STRING_FLAG_VALUES:
            # Classification flags are ``None`` (未确认) or a known vocabulary
            # string; anything else is rejected instead of coerced.
            if raw is not None and raw not in STRING_FLAG_VALUES[name]:
                raise DraftValidationError(
                    f"factual_flags.{name} 不是受支持的取值。"
                )
        elif raw is not None and not isinstance(raw, bool):
            # ``None`` is the "unconfirmed" state and must survive as such; a
            # missing or malformed value is never interpreted as a negative.
            raise DraftValidationError(
                f"factual_flags.{name} 必须是 true、false 或 null。"
            )
        validated[name] = raw
    return validated


def _validate_evidence(value):
    mapping = _require_mapping(value, "evidence")
    _require_exact_keys(mapping, _EVIDENCE_KEYS, "evidence")

    state = mapping["state"]
    if state not in EVIDENCE_STATES:
        raise DraftValidationError("evidence.state 不是受支持的证据状态。")

    rows = mapping["rows"]
    if not isinstance(rows, list):
        raise DraftValidationError("evidence.rows 必须是数组。")
    if len(rows) > MAX_EVIDENCE_ROWS:
        raise DraftValidationError("evidence.rows 的行数超出上限。")

    validated_rows = []
    for index, row in enumerate(rows):
        label = f"evidence.rows[{index}]"
        record = _require_mapping(row, label)
        _require_exact_keys(record, ("name", "target", "suggested"), label)
        name = _require_text(record["name"], f"{label}.name", EVIDENCE_TEXT_LIMITS["name"])
        target = _require_text(
            record["target"], f"{label}.target", EVIDENCE_TEXT_LIMITS["target"]
        )
        suggested = record["suggested"]
        if not isinstance(suggested, bool):
            raise DraftValidationError(f"{label}.suggested 必须是布尔值。")
        validated_rows.append({"name": name, "target": target, "suggested": suggested})

    if state in EMPTY_EVIDENCE_STATES and validated_rows:
        raise DraftValidationError("evidence.state 与证据行内容相互矛盾。")

    return state, tuple(validated_rows)


def _validate_ledger_rows(
    case_type,
    value,
    *,
    expected_case,
    field_name,
    row_noun,
    row_limits=REPAYMENT_TEXT_LIMITS,
    row_keys=REPAYMENT_KEYS,
    max_rows=MAX_REPAYMENT_ROWS,
):
    """Validate an optional payment/repayment/disbursement ledger."""
    if not isinstance(value, list):
        raise DraftValidationError(f"{field_name} 必须是数组。")
    if len(value) > max_rows:
        raise DraftValidationError(f"{field_name} 的{row_noun}数量超出上限。")
    if case_type != expected_case and value:
        raise DraftValidationError(f"{case_type} 草稿不应包含{row_noun}。")

    validated = []
    for index, record in enumerate(value):
        label = f"{field_name}[{index}]"
        mapping = _require_mapping(record, label)
        _require_exact_keys(mapping, row_keys, label)
        row = {}
        for key, limit in row_limits.items():
            row[key] = _require_text(mapping[key], f"{label}.{key}", limit)
        if row["amount"]:
            _require_numeric(row["amount"], f"{label}.amount")
        validated.append(row)
    return tuple(validated)


def _validate_repayments(case_type, value):
    """Validate the optional loan repayment ledger.

    A draft may be saved before any record is complete, so blank values are
    valid content; export-time completeness is enforced by the page and the
    loan model. Non-loan drafts must keep the list empty.
    """
    return _validate_ledger_rows(
        case_type, value, expected_case="loan", field_name="repayments", row_noun="还款记录"
    )


def _validate_loan_disbursements(case_type, value):
    """Validate the optional private-loan multi-advance disbursement ledger."""
    return _validate_ledger_rows(
        case_type,
        value,
        expected_case="loan",
        field_name="loan_disbursements",
        row_noun="出借记录",
        row_limits=DISBURSEMENT_TEXT_LIMITS,
        row_keys=DISBURSEMENT_KEYS,
        max_rows=MAX_DISBURSEMENT_ROWS,
    )


def _validate_loan_guarantors(case_type, value, defendant_count):
    """Validate per-defendant private-loan guarantor rows."""
    if not isinstance(value, list):
        raise DraftValidationError("loan_guarantors 必须是数组。")
    if value and (case_type != "loan" or len(value) != defendant_count):
        raise DraftValidationError("借贷保证人记录必须与被告卡片逐一对应。")

    validated = []
    for index, raw_row in enumerate(value):
        label = f"loan_guarantors[{index}]"
        mapping = _require_mapping(raw_row, label)
        _require_exact_keys(mapping, LOAN_GUARANTOR_KEYS, label)

        is_guarantor = mapping["is_guarantor"]
        if not isinstance(is_guarantor, bool):
            raise DraftValidationError(f"{label}.is_guarantor 必须是布尔值。")
        g_type = mapping["guarantee_type"]
        if g_type is not None and g_type not in GUARANTEE_TYPES:
            raise DraftValidationError(f"{label}.guarantee_type 不是受支持的取值。")
        p_mode = mapping["guarantee_period_mode"]
        if p_mode is not None and p_mode not in GUARANTEE_PERIOD_MODES:
            raise DraftValidationError(
                f"{label}.guarantee_period_mode 不是受支持的取值。"
            )
        row = {
            "is_guarantor": is_guarantor,
            "guarantee_type": g_type,
            "guarantee_period_mode": p_mode,
        }
        for key, limit in LOAN_GUARANTOR_TEXT_LIMITS.items():
            row[key] = _require_text(mapping[key], f"{label}.{key}", limit)
        validated.append(row)
    return tuple(validated)


def _validate_support_payments(case_type, value):
    """Validate the optional child-support payment ledger."""
    return _validate_ledger_rows(
        case_type,
        value,
        expected_case="child_support",
        field_name="support_payments",
        row_noun="实付记录",
    )


def _validate_labor_service_payments(case_type, value):
    """Validate the optional personal labor-service partial payment ledger."""
    return _validate_ledger_rows(
        case_type,
        value,
        expected_case="labor_service",
        field_name="labor_service_payments",
        row_noun="已付记录",
        row_limits=LABOR_SERVICE_PAYMENT_TEXT_LIMITS,
        row_keys=LABOR_SERVICE_PAYMENT_KEYS,
        max_rows=MAX_LABOR_SERVICE_PAYMENTS,
    )


def _validate_statutory_representatives(case_type, value, plaintiff_count, *, allow_unbound=False):
    """Validate the optional statutory-representative list (max 1 record covering 1-5 minor plaintiffs)."""
    if not isinstance(value, list):
        raise DraftValidationError("statutory_representatives 必须是数组。")
    if len(value) > 1:
        raise DraftValidationError("statutory_representatives 的数量超出上限。")
    if case_type != "child_support" and value:
        raise DraftValidationError(f"{case_type} 草稿不应包含法定代理人记录。")

    max_idx = max(1, plaintiff_count)
    validated = []
    for index, record in enumerate(value):
        label = f"statutory_representatives[{index}]"
        mapping = _require_mapping(record, label)
        _require_exact_keys(mapping, STATUTORY_REP_KEYS, label)
        row = {}
        for key, limit in STATUTORY_REP_TEXT_LIMITS.items():
            row[key] = _require_text(mapping[key], f"{label}.{key}", limit)
        if row["service_address_source"] not in SERVICE_ADDRESS_SOURCES:
            raise DraftValidationError(
                f"{label}.service_address_source 不是受支持的取值。"
            )
        p_indices = mapping["plaintiff_indices"]
        if (
            not isinstance(p_indices, list)
            or (not p_indices and not (allow_unbound and mapping["confirmed"] is False))
            or len(p_indices) > MAX_MINOR_PLAINTIFFS
        ):
            raise DraftValidationError(
                f"{label} 关联的原告数量不符合要求。"
            )
        seen_indices = set()
        normalized_indices = []
        for idx in p_indices:
            if isinstance(idx, bool) or not isinstance(idx, int) or idx < 0 or idx >= max_idx:
                raise DraftValidationError(
                    f"{label}.plaintiff_indices 包含越界或无效索引。"
                )
            if idx in seen_indices:
                raise DraftValidationError(
                    f"{label}.plaintiff_indices 不得包含重复索引。"
                )
            seen_indices.add(idx)
            normalized_indices.append(idx)
        confirmed = mapping["confirmed"]
        if not isinstance(confirmed, bool):
            raise DraftValidationError(f"{label}.confirmed 必须是布尔值。")
        row["plaintiff_indices"] = normalized_indices
        row["confirmed"] = confirmed
        validated.append(row)
    return tuple(validated)


def _validate_preservation(value, defendant_count):
    mapping = _require_mapping(value, "preservation")
    _require_exact_keys(mapping, PRESERVATION_KEYS, "preservation")

    enabled = mapping["enabled"]
    if not isinstance(enabled, bool):
        raise DraftValidationError("preservation.enabled 必须是布尔值。")

    amount = _require_text(
        mapping["amount"], "preservation.amount", PRESERVATION_TEXT_LIMITS["amount"]
    )
    _require_numeric(amount, "preservation.amount")

    validated = {
        "enabled": enabled,
        "amount": amount,
    }
    for key in (
        "exceed_explanation",
        "guarantee_provider",
        "guarantee_detail",
        "network_inquiry_reason",
        "urgency_facts",
    ):
        validated[key] = _require_text(
            mapping[key], f"preservation.{key}", PRESERVATION_TEXT_LIMITS[key]
        )

    guarantee_mode = mapping["guarantee_mode"]
    if guarantee_mode is not None and (
        not isinstance(guarantee_mode, str) or guarantee_mode not in PRESERVATION_GUARANTEE_MODES
    ):
        raise DraftValidationError("preservation.guarantee_mode 不在受支持范围内。")
    validated["guarantee_mode"] = guarantee_mode

    clues_mode = mapping["clues_mode"]
    if clues_mode is not None and (
        not isinstance(clues_mode, str) or clues_mode not in PRESERVATION_CLUES_MODES
    ):
        raise DraftValidationError("preservation.clues_mode 不在受支持范围内。")
    validated["clues_mode"] = clues_mode

    raw_clues = mapping["clues"]
    if not isinstance(raw_clues, list):
        raise DraftValidationError("preservation.clues 必须是数组。")
    if len(raw_clues) > MAX_PRESERVATION_CLUES:
        raise DraftValidationError("preservation.clues 超出允许的最大条数。")
    clues = []
    for raw_row in raw_clues:
        row_map = _require_mapping(raw_row, "preservation.clues 行")
        _require_exact_keys(row_map, PRESERVATION_CLUE_KEYS, "preservation.clues 行")
        clue_type = _require_text(
            row_map["clue_type"],
            "preservation.clues.clue_type",
            PRESERVATION_CLUE_TEXT_LIMITS["clue_type"],
        )
        if clue_type != "" and clue_type not in PRESERVATION_CLUE_TYPES:
            raise DraftValidationError("preservation.clues.clue_type 不在受支持范围内。")
        identifier = _require_text(
            row_map["identifier"],
            "preservation.clues.identifier",
            PRESERVATION_CLUE_TEXT_LIMITS["identifier"],
        )
        detail = _require_text(
            row_map["detail"],
            "preservation.clues.detail",
            PRESERVATION_CLUE_TEXT_LIMITS["detail"],
        )
        clues.append({"clue_type": clue_type, "identifier": identifier, "detail": detail})
    validated["clues"] = clues

    raw_indices = mapping["target_defendant_indices"]
    if not isinstance(raw_indices, list):
        raise DraftValidationError("preservation.target_defendant_indices 必须是数组。")
    seen = set()
    indices = []
    for idx in raw_indices:
        if isinstance(idx, bool) or not isinstance(idx, int) or idx < 0 or idx >= defendant_count:
            raise DraftValidationError(
                "preservation.target_defendant_indices 包含越界或无效索引。"
            )
        if idx in seen:
            raise DraftValidationError("preservation.target_defendant_indices 不得包含重复索引。")
        seen.add(idx)
        indices.append(idx)
    validated["target_defendant_indices"] = indices

    ack = mapping["error_liability_acknowledged"]
    if not isinstance(ack, bool):
        raise DraftValidationError("preservation.error_liability_acknowledged 必须是布尔值。")
    validated["error_liability_acknowledged"] = ack
    return validated


def _migrate(mapping):
    """Return a current-version copy of an older document; never mutates input.

    Version 1 -> 2: the labour case gained the arbitration posture
    (``has_arbitrated`` and three text fields) and its no-contract flag became
    tri-state. A version-1 ``False`` was the binary control's untouched
    default, so it is migrated to ``None`` ("未确认") rather than to a
    confirmed "否"; ``True`` was always an explicit choice and is kept.

    Version 2 -> 3: the labour arbitration posture became an explicit
    procedural classification. ``has_arbitrated`` maps onto ``labor_procedure``
    without inventing any fact: ``None`` stays ``None`` (未确认), ``False``
    becomes ``not_applied`` (the old control's own wording was "尚未申请劳动
    仲裁"), and ``True`` — which never recorded WHICH document the user
    received — becomes ``other_or_uncertain`` so a legacy draft can never
    silently enter the complaint path as a verified award or mediation. The
    refusal ground, party role and delay exception start unconfirmed, and the
    two new date fields start blank; the legacy receipt date is preserved
    verbatim. Non-labour drafts only move to the new version number.

    Version 3 -> 4: every party record gained the natural-person detail keys
    (gender, birth date, ethnicity and its free-text companion, occupation),
    filled blank because the legacy draft simply did not ask for them, and
    the document gained the optional ``agent`` record as ``None``.

    Version 4 -> 5: every case gained the optional user-supplied claim/fact
    fields, filled blank because a v4 draft never asked for them.

    Version 5 -> 6: rental drafts gained the payment-status classification
    (``None`` = unconfirmed) and the multi-defendant obligation description
    (blank), because a v5 draft never asked for either.

    Version 6 -> 7: every party record gained the service-address source,
    filled ``unconfirmed`` because a v6 draft never asked for it.

    Version 7 -> 8: loan drafts gained a repayment confirmation. Earlier
    drafts did not record repayment, so the new flag starts unconfirmed.

    Version 8 -> 9: loan drafts gained an outstanding-principal field and a
    repayment ledger. Earlier drafts never asked for either, so the field is
    blank and the ledger is empty; a v8 loan draft with repayments remains
    blocked until the user fills both.
    """
    upgraded = dict(mapping)
    if upgraded.get("schema_version") == 1:
        upgraded = _migrate_v1_to_v2(upgraded)
    if upgraded.get("schema_version") == 2:
        upgraded = _migrate_v2_to_v3(upgraded)
    if upgraded.get("schema_version") == 3:
        upgraded = _migrate_v3_to_v4(upgraded)
    if upgraded.get("schema_version") == 4:
        upgraded = _migrate_v4_to_v5(upgraded)
    if upgraded.get("schema_version") == 5:
        upgraded = _migrate_v5_to_v6(upgraded)
    if upgraded.get("schema_version") == 6:
        upgraded = _migrate_v6_to_v7(upgraded)
    if upgraded.get("schema_version") == 7:
        if upgraded.get("case_type") == "loan":
            flags = upgraded.get("factual_flags")
            if isinstance(flags, dict):
                if "has_repayment" in flags:
                    raise DraftValidationError("旧版借贷草稿不应包含还款情况。")
                upgraded["factual_flags"] = {**flags, "has_repayment": None}
        upgraded["schema_version"] = 8
    if upgraded.get("schema_version") == 8:
        upgraded = _migrate_v8_to_v9(upgraded)
    if upgraded.get("schema_version") == 9:
        upgraded = _migrate_v9_to_v10(upgraded)
    if upgraded.get("schema_version") == 10:
        upgraded = _migrate_v10_to_v11(upgraded)
    if upgraded.get("schema_version") == 11:
        upgraded = _migrate_v11_to_v12(upgraded)
    if upgraded.get("schema_version") == 12:
        upgraded = _migrate_v12_to_v13(upgraded)
    if upgraded.get("schema_version") == 13:
        upgraded = _migrate_v13_to_v14(upgraded)
    if upgraded.get("schema_version") == 14:
        upgraded = _migrate_v14_to_v15(upgraded)
    if upgraded.get("schema_version") == 15:
        upgraded = _migrate_v15_to_v16(upgraded)
    if upgraded.get("schema_version") == 16:
        upgraded = _migrate_v16_to_v17(upgraded)
    if upgraded.get("schema_version") == 17:
        upgraded = _migrate_v17_to_v18(upgraded)
    if upgraded.get("schema_version") == 18:
        upgraded = _migrate_v18_to_v19(upgraded)
    if upgraded.get("schema_version") == 19:
        upgraded = _migrate_v19_to_v20(upgraded)
    return upgraded


def _migrate_v1_to_v2(mapping):
    """Version 1 -> 2 shape: arbitration posture fields appear on labour drafts."""
    upgraded = dict(mapping)
    if upgraded.get("case_type") == "labor":
        fields = upgraded.get("fields")
        if isinstance(fields, dict):
            fields = dict(fields)
            for key in ("l_arb_commission", "l_arb_case_no", "l_arb_receipt_date"):
                if key in fields:
                    raise DraftValidationError("fields 的字段集合不符合草稿格式。")
                fields[key] = ""
            upgraded["fields"] = fields
        flags = upgraded.get("factual_flags")
        if isinstance(flags, dict):
            if "has_arbitrated" in flags:
                raise DraftValidationError("factual_flags 的字段集合不符合草稿格式。")
            flags = dict(flags)
            if flags.get("is_no_contract") is False:
                flags["is_no_contract"] = None
            flags["has_arbitrated"] = None
            upgraded["factual_flags"] = flags
    upgraded["schema_version"] = 2
    return upgraded


def _migrate_v2_to_v3(mapping):
    """Version 2 -> 3 shape: labour posture becomes a procedural classification."""
    upgraded = dict(mapping)
    if upgraded.get("case_type") == "labor":
        fields = upgraded.get("fields")
        if isinstance(fields, dict):
            fields = dict(fields)
            for key in ("l_arb_application_date", "l_arb_acceptance_date"):
                if key in fields:
                    raise DraftValidationError("fields 的字段集合不符合草稿格式。")
                fields[key] = ""
            upgraded["fields"] = fields
        flags = upgraded.get("factual_flags")
        if isinstance(flags, dict):
            if "labor_procedure" in flags or "labor_role" in flags:
                raise DraftValidationError("factual_flags 的字段集合不符合草稿格式。")
            if "has_arbitrated" not in flags:
                raise DraftValidationError("factual_flags 的字段集合不符合草稿格式。")
            flags = dict(flags)
            legacy = flags.pop("has_arbitrated")
            if legacy is None:
                flags["labor_procedure"] = None
            elif legacy is False:
                flags["labor_procedure"] = "not_applied"
            else:
                # ``True`` only ever meant "some arbitration document was
                # received"; the type is unknown and must not be guessed.
                flags["labor_procedure"] = "other_or_uncertain"
            flags["labor_refusal_ground"] = None
            flags["labor_role"] = None
            flags["labor_delay_exception"] = None
            upgraded["factual_flags"] = flags
    upgraded["schema_version"] = 3
    return upgraded


def _migrate_v3_to_v4(mapping):
    """Version 3 -> 4 shape: party detail keys and the optional agent record."""
    upgraded = dict(mapping)
    parties = upgraded.get("parties")
    if isinstance(parties, dict):
        upgraded["parties"] = {
            group: [
                _complete_party_record_v4(record)
                if isinstance(record, dict) else record
                for record in rows
            ] if isinstance(rows, list) else rows
            for group, rows in parties.items()
        }
    if "agent" in upgraded:
        raise DraftValidationError("草稿文档的字段集合不符合草稿格式。")
    upgraded["agent"] = None
    upgraded["schema_version"] = 4
    return upgraded


def _complete_party_record_v4(record):
    """Return a copy of *record* with the v4 detail keys filled blank."""
    completed = dict(record)
    for key in _PARTY_KEYS_ADDED_IN_V4:
        if key in completed:
            raise DraftValidationError("parties 的当事人记录不符合草稿格式。")
        completed[key] = ""
    return completed


def _extra_field_keys(case_type):
    """Return the optional supplement keys registered for *case_type*."""
    return tuple(
        spec.key
        for spec in TEXT_FIELDS.get(case_type, ())
        if spec.widget in ("extra_claims", "extra_facts")
    )


def _migrate_v4_to_v5(mapping):
    """Version 4 -> 5 shape: optional user-supplied claims/facts fields."""
    upgraded = dict(mapping)
    case_type = upgraded.get("case_type")
    fields = upgraded.get("fields")
    if isinstance(fields, dict) and case_type in TEXT_FIELDS:
        fields = dict(fields)
        for key in _extra_field_keys(case_type):
            if key in fields:
                raise DraftValidationError("fields 的字段集合不符合草稿格式。")
            fields[key] = ""
        upgraded["fields"] = fields
    upgraded["schema_version"] = 5
    return upgraded


def _migrate_v5_to_v6(mapping):
    """Version 5 -> 6 shape: rental payment status and multi-defendant notes."""
    upgraded = dict(mapping)
    if upgraded.get("case_type") == "rental":
        fields = upgraded.get("fields")
        if isinstance(fields, dict):
            fields = dict(fields)
            if "r_defendant_obligations" in fields:
                raise DraftValidationError("fields 的字段集合不符合草稿格式。")
            fields["r_defendant_obligations"] = ""
            upgraded["fields"] = fields
        flags = upgraded.get("factual_flags")
        if isinstance(flags, dict):
            if "payment_status" in flags:
                raise DraftValidationError("factual_flags 的字段集合不符合草稿格式。")
            flags = dict(flags)
            flags["payment_status"] = None
            upgraded["factual_flags"] = flags
    upgraded["schema_version"] = 6
    return upgraded


def _migrate_v6_to_v7(mapping):
    """Version 6 -> 7 shape: every party gains its service-address source."""
    upgraded = dict(mapping)
    parties = upgraded.get("parties")
    if isinstance(parties, dict):
        upgraded["parties"] = {
            group: [
                _complete_party_record_v7(record)
                if isinstance(record, dict) else record
                for record in rows
            ] if isinstance(rows, list) else rows
            for group, rows in parties.items()
        }
    upgraded["schema_version"] = 7
    return upgraded


def _complete_party_record_v7(record):
    """Return a copy of *record* with the v7 source filled safely."""
    completed = dict(record)
    if _PARTY_KEY_ADDED_IN_V7 in completed:
        raise DraftValidationError("parties 的当事人记录不符合草稿格式。")
    completed[_PARTY_KEY_ADDED_IN_V7] = "unconfirmed"
    return completed


def _migrate_v8_to_v9(mapping):
    """Version 8 -> 9 shape: loan outstanding principal and repayment ledger."""
    upgraded = dict(mapping)
    if "repayments" in upgraded:
        raise DraftValidationError("草稿文档的字段集合不符合草稿格式。")
    upgraded["repayments"] = []
    if upgraded.get("case_type") == "loan":
        fields = upgraded.get("fields")
        if isinstance(fields, dict):
            fields = dict(fields)
            if "remaining_principal" in fields:
                raise DraftValidationError("fields 的字段集合不符合草稿格式。")
            fields["remaining_principal"] = ""
            upgraded["fields"] = fields
    upgraded["schema_version"] = 9
    return upgraded


def _migrate_v9_to_v10(mapping):
    parties = _require_mapping(mapping["parties"], "parties")
    _require_exact_keys(parties, _PARTY_GROUP_KEYS_V9, "parties")
    old_keys = tuple(key for key in PARTY_KEYS if key not in OPTIONAL_PARTY_FIELDS)
    upgraded_parties = {"third_parties": []}
    for role, rows in parties.items():
        if not isinstance(rows, list):
            raise DraftValidationError(f"parties.{role} 必须是数组。")
        upgraded_parties[role] = []
        for row in rows:
            record = _require_mapping(row, f"parties.{role}")
            _require_exact_keys(record, old_keys, f"parties.{role}")
            upgraded_parties[role].append({**record, **dict.fromkeys(OPTIONAL_PARTY_FIELDS, "")})
    agent = mapping["agent"]
    if agent is not None:
        agent = _require_mapping(agent, "agent")
        _require_exact_keys(agent, _AGENT_KEYS[:-1], "agent")
        agent = {**agent, "authority": ""}
    return {
        **mapping, "schema_version": 10, "parties": upgraded_parties, "agent": agent,
        "rental_obligations": [],
    }


def _migrate_v10_to_v11(mapping):
    """Version 10 -> 11 shape: statutory representative and child-support ledger."""
    if "statutory_representatives" in mapping or "support_payments" in mapping:
        raise DraftValidationError("草稿文档的字段集合不符合草稿格式。")
    return {
        **mapping,
        "schema_version": 11,
        "statutory_representatives": [],
        "support_payments": [],
    }


_CHILD_SUPPORT_FIELDS_ADDED_IN_V12 = (
    "cs_prior_case_no",
    "cs_prior_monthly_amount",
    "cs_proposed_monthly_amount",
    "cs_increase_effective_date",
    "cs_increase_grounds",
    "cs_increase_reason_detail",
)

_CHILD_SUPPORT_FLAGS_ADDED_IN_V12 = (
    "cs_claim_mode",
    "cs_plaintiff_capacity",
    "cs_adult_hs_enrolled",
    "cs_adult_independent",
    "cs_prior_instrument",
)


def _migrate_v11_to_v12(mapping):
    """Version 11 -> 12 shape: child-support increase standard & adult high-school path."""
    upgraded = dict(mapping)
    if upgraded.get("case_type") == "child_support":
        fields = upgraded.get("fields")
        if isinstance(fields, dict):
            fields = dict(fields)
            for key in _CHILD_SUPPORT_FIELDS_ADDED_IN_V12:
                if key in fields:
                    raise DraftValidationError("fields 的字段集合不符合草稿格式。")
                fields[key] = ""
            upgraded["fields"] = fields
        flags = upgraded.get("factual_flags")
        if isinstance(flags, dict):
            flags = dict(flags)
            for key in _CHILD_SUPPORT_FLAGS_ADDED_IN_V12:
                if key in flags:
                    raise DraftValidationError("factual_flags 的字段集合不符合草稿格式。")
                flags[key] = None
            upgraded["factual_flags"] = flags
    upgraded["schema_version"] = 12
    return upgraded


_RENTAL_FIELDS_ADDED_IN_V13 = (
    "r_lessee_claims",
    "r_deposit_amount",
    "r_deposit_pay_date",
    "r_deposit_deduction_note",
    "r_deposit_refund_amount",
    "r_prepaid_period",
    "r_prepaid_refund_amount",
    "r_delivery_date",
    "r_undelivered_reason",
    "r_lessee_termination_reason",
)

_RENTAL_FLAGS_ADDED_IN_V13 = (
    "rental_role",
    "lessee_deposit_paid",
    "lessee_deposit_refund_status",
    "lessee_premises_delivered",
    "lessee_termination_basis",
)


def _migrate_v12_to_v13(mapping):
    """Version 12 -> 13 shape: rental lessee role & multi-minor plaintiff indices."""
    upgraded = dict(mapping)
    if upgraded.get("case_type") == "rental":
        fields = upgraded.get("fields")
        if isinstance(fields, dict):
            fields = dict(fields)
            for key in _RENTAL_FIELDS_ADDED_IN_V13:
                if key in fields:
                    raise DraftValidationError("fields 的字段集合不符合草稿格式。")
                fields[key] = ""
            upgraded["fields"] = fields
        flags = upgraded.get("factual_flags")
        if isinstance(flags, dict):
            flags = dict(flags)
            for key in _RENTAL_FLAGS_ADDED_IN_V13:
                if key in flags:
                    raise DraftValidationError("factual_flags 的字段集合不符合草稿格式。")
                flags[key] = None
            upgraded["factual_flags"] = flags
    reps = upgraded.get("statutory_representatives")
    if isinstance(reps, list):
        migrated_reps = []
        for record in reps:
            if isinstance(record, dict):
                if "plaintiff_indices" in record or "plaintiff_index" not in record:
                    raise DraftValidationError("statutory_representatives 的字段集合不符合草稿格式。")
                rec = dict(record)
                old_idx = rec.pop("plaintiff_index")
                if isinstance(old_idx, bool) or not isinstance(old_idx, int) or old_idx < 0:
                    raise DraftValidationError("statutory_representatives.plaintiff_index 无效。")
                rec["plaintiff_indices"] = [old_idx]
                migrated_reps.append(rec)
            else:
                migrated_reps.append(record)
        upgraded["statutory_representatives"] = migrated_reps
    upgraded["schema_version"] = 13
    return upgraded


_LABOR_FIELDS_ADDED_IN_V14 = (
    "l_double_wage_period",
    "l_double_wage_amount",
    "l_termination_reason",
    "l_avg_monthly_salary",
    "l_service_years",
    "l_severance_amount",
    "l_annual_leave_days",
    "l_annual_leave_amount",
)

_LABOR_FLAGS_ADDED_IN_V14 = (
    "labor_termination_claim",
    "labor_termination_basis",
    "has_unpaid_annual_leave",
)


def _migrate_v13_to_v14(mapping):
    """Version 13 -> 14 shape: labour double-wage, N/2N severance and annual leave."""
    upgraded = dict(mapping)
    if upgraded.get("case_type") == "labor":
        fields = upgraded.get("fields")
        if isinstance(fields, dict):
            fields = dict(fields)
            for key in _LABOR_FIELDS_ADDED_IN_V14:
                if key in fields:
                    raise DraftValidationError("fields 的字段集合不符合草稿格式。")
                fields[key] = ""
            upgraded["fields"] = fields
        flags = upgraded.get("factual_flags")
        if isinstance(flags, dict):
            flags = dict(flags)
            for key in _LABOR_FLAGS_ADDED_IN_V14:
                if key in flags:
                    raise DraftValidationError("factual_flags 的字段集合不符合草稿格式。")
                flags[key] = None
            upgraded["factual_flags"] = flags
    upgraded["schema_version"] = 14
    return upgraded


_CONTRACT_FIELDS_ADDED_IN_V15 = (
    "c_buyer_claims",
    "c_buyer_paid_amount",
    "c_buyer_pay_date",
    "c_buyer_breach_detail",
    "c_buyer_objection_date",
    "c_buyer_termination_date",
    "c_buyer_refund_amount",
    "c_buyer_price_reduction_amount",
    "c_buyer_penalty_amount",
    "c_buyer_demand_record",
)

_CONTRACT_FLAGS_ADDED_IN_V15 = (
    "contract_role",
    "buyer_subject_type",
    "buyer_delivery_status",
    "buyer_breach_type",
    "buyer_quality_notified",
    "buyer_termination_basis",
)


def _migrate_v14_to_v15(mapping):
    """Version 14 -> 15 shape: sales-contract role & movable-goods buyer fields."""
    upgraded = dict(mapping)
    if upgraded.get("case_type") == "contract":
        fields = upgraded.get("fields")
        if isinstance(fields, dict):
            fields = dict(fields)
            for key in _CONTRACT_FIELDS_ADDED_IN_V15:
                if key in fields:
                    raise DraftValidationError("fields 的字段集合不符合草稿格式。")
                fields[key] = ""
            upgraded["fields"] = fields
        flags = upgraded.get("factual_flags")
        if isinstance(flags, dict):
            flags = dict(flags)
            for key in _CONTRACT_FLAGS_ADDED_IN_V15:
                if key in flags:
                    raise DraftValidationError("factual_flags 的字段集合不符合草稿格式。")
                flags[key] = None
            upgraded["factual_flags"] = flags
    upgraded["schema_version"] = 15
    return upgraded


_LOAN_FLAGS_ADDED_IN_V16 = ("loan_disbursement_mode",)


def _migrate_v15_to_v16(mapping):
    """Version 15 -> 16 shape: private-loan multi-advance mode and disbursement ledger."""
    upgraded = dict(mapping)
    if "loan_disbursements" in upgraded:
        raise DraftValidationError("草稿文档的字段集合不符合草稿格式。")
    upgraded["loan_disbursements"] = []
    if upgraded.get("case_type") == "loan":
        flags = upgraded.get("factual_flags")
        if isinstance(flags, dict):
            flags = dict(flags)
            for key in _LOAN_FLAGS_ADDED_IN_V16:
                if key in flags:
                    raise DraftValidationError("factual_flags 的字段集合不符合草稿格式。")
                flags[key] = None
            upgraded["factual_flags"] = flags
    upgraded["schema_version"] = 16
    return upgraded


_LOAN_FLAGS_ADDED_IN_V17 = ("loan_guarantor_mode",)


def _migrate_v16_to_v17(mapping):
    """Version 16 -> 17 shape: private-loan guarantor mode & per-defendant roles."""
    upgraded = dict(mapping)
    if "loan_guarantors" in upgraded:
        raise DraftValidationError("草稿文档的字段集合不符合草稿格式。")
    upgraded["loan_guarantors"] = []
    if upgraded.get("case_type") == "loan":
        flags = upgraded.get("factual_flags")
        if isinstance(flags, dict):
            flags = dict(flags)
            for key in _LOAN_FLAGS_ADDED_IN_V17:
                if key in flags:
                    raise DraftValidationError("factual_flags 的字段集合不符合草稿格式。")
                flags[key] = None
            upgraded["factual_flags"] = flags
    upgraded["schema_version"] = 17
    return upgraded


def _migrate_v17_to_v18(mapping):
    """Version 17 -> 18 shape: personal labor-service payment ledger."""
    upgraded = dict(mapping)
    if "labor_service_payments" in upgraded:
        raise DraftValidationError("草稿文档的字段集合不符合草稿格式。")
    upgraded["labor_service_payments"] = []
    upgraded["schema_version"] = 18
    return upgraded


def _migrate_v18_to_v19(mapping):
    """Version 18 -> 19 shape: optional litigation property preservation object (disabled)."""
    upgraded = dict(mapping)
    if "preservation" in upgraded:
        raise DraftValidationError("草稿文档的字段集合不符合草稿格式。")
    upgraded["preservation"] = default_preservation_dict()
    upgraded["schema_version"] = 19
    return upgraded


def _migrate_v19_to_v20(mapping):
    """Validate old positions before assigning IDs. No matching by party text."""
    parties = _validate_party_group(mapping["parties"], "parties", legacy=True)
    case = mapping["case_type"]
    count = len(parties["defendants"])
    _validate_loan_guarantors(case, mapping["loan_guarantors"], count)
    _validate_rental_obligations(case, mapping["rental_obligations"], count)
    _validate_preservation(mapping["preservation"], count)
    reps = _validate_statutory_representatives(
        case, mapping["statutory_representatives"], len(parties["plaintiffs"])
    )
    groups = {side: list(rows) for side, rows in parties.items()}
    if reps and not groups["plaintiffs"]:
        # Legacy index 0 could denote the blank card created on restore.
        groups["plaintiffs"].append(dict(
            dict.fromkeys(PARTY_TEXT_LIMITS, ""), is_company=False,
            service_address_source="unconfirmed", party_id=new_party_id(),
        ))
        reps[0]["confirmed"] = False
    if reps and len(reps[0]["plaintiff_indices"]) != len(groups["plaintiffs"]):
        # A partial legacy binding cannot confirm the whole group.
        reps[0]["confirmed"] = False
    return encode_party_links(dict(
        mapping, schema_version=20, parties=groups, statutory_representatives=reps,
    ))


def validate_document(payload):
    """Validate *payload* and return a :class:`DraftDocument`.

    Raises :class:`DraftValidationError` for every structural problem. The
    function never mutates the input and never returns a partially valid
    document. A supported older version is migrated first and then validated
    exactly like a current document.
    """
    mapping = _require_mapping(payload, "草稿文档")

    version = mapping.get("schema_version")
    if isinstance(version, bool) or not isinstance(version, int):
        raise DraftValidationError("schema_version 必须是整数。")
    if version in MIGRATABLE_VERSIONS:
        # v1-v3 documents predate ``agent``; v4-v8 carry it but predate the
        # repayment ledger. The strict check runs against the document's own
        # version so legacy drafts reach migration instead of being rejected
        # for the wrong key set.
        if version <= 3:
            expected_keys = _DOCUMENT_KEYS_V3
        elif version <= 8:
            expected_keys = _DOCUMENT_KEYS_V8
        elif version == 9:
            expected_keys = _DOCUMENT_KEYS_V9
        elif version == 10:
            expected_keys = _DOCUMENT_KEYS_V10
        elif version <= 15:
            expected_keys = _DOCUMENT_KEYS_V15
        elif version == 16:
            expected_keys = _DOCUMENT_KEYS_V16
        elif version == 17:
            expected_keys = _DOCUMENT_KEYS_V17
        elif version == 18:
            expected_keys = _DOCUMENT_KEYS_V18
        else:
            expected_keys = _DOCUMENT_KEYS
        _require_exact_keys(mapping, expected_keys, "草稿文档")
        mapping = _migrate(mapping)
        version = SCHEMA_VERSION
    _require_exact_keys(mapping, _DOCUMENT_KEYS, "草稿文档")
    if version != SCHEMA_VERSION:
        raise DraftValidationError(
            f"草稿文档版本不受支持（文档版本 {version}，当前支持 {SCHEMA_VERSION}）。"
        )

    case_type = mapping["case_type"]
    if not isinstance(case_type, str) or case_type not in CASE_TYPES:
        raise DraftValidationError("case_type 不是受支持的案件类型。")

    resume_page = mapping["resume_page"]
    if not isinstance(resume_page, str) or resume_page not in RESUME_PAGES:
        raise DraftValidationError("resume_page 不是受支持的向导页面。")

    fields = _validate_fields(case_type, mapping["fields"])
    parties = _validate_party_group(mapping["parties"], "parties")
    mapping = resolve_party_links(mapping, parties)
    flags = _validate_flags(case_type, mapping["factual_flags"])
    state, rows = _validate_evidence(mapping["evidence"])
    repayments = _validate_repayments(case_type, mapping["repayments"])
    loan_disbursements = _validate_loan_disbursements(
        case_type, mapping["loan_disbursements"]
    )
    loan_guarantors = _validate_loan_guarantors(
        case_type, mapping["loan_guarantors"], len(parties["defendants"])
    )
    agent = _validate_agent(mapping["agent"])
    rental_obligations = _validate_rental_obligations(
        case_type, mapping["rental_obligations"], len(parties["defendants"])
    )
    statutory_representatives = _validate_statutory_representatives(
        case_type, mapping["statutory_representatives"], len(parties["plaintiffs"]),
        allow_unbound=True,
    )
    if statutory_representatives:
        rep = statutory_representatives[0]
        if rep["confirmed"] and len(rep["plaintiff_indices"]) != len(parties["plaintiffs"]):
            raise DraftValidationError("已确认的法定代理人须关联全部原告。")
    support_payments = _validate_support_payments(
        case_type, mapping["support_payments"]
    )
    labor_service_payments = _validate_labor_service_payments(
        case_type, mapping["labor_service_payments"]
    )
    preservation = _validate_preservation(
        mapping["preservation"], len(parties["defendants"])
    )

    return DraftDocument(
        case_type=case_type,
        fields=fields,
        plaintiffs=parties["plaintiffs"],
        defendants=parties["defendants"],
        third_parties=parties["third_parties"],
        factual_flags=flags,
        evidence_state=state,
        evidence_rows=rows,
        repayment_rows=repayments,
        loan_disbursements=loan_disbursements,
        loan_guarantors=loan_guarantors,
        rental_obligations=rental_obligations,
        statutory_representatives=statutory_representatives,
        support_payments=support_payments,
        labor_service_payments=labor_service_payments,
        preservation=preservation,
        resume_page=resume_page,
        agent=agent,
        schema_version=version,
    )


# --------------------------------------------------------------------------- #
# JSON codec
# --------------------------------------------------------------------------- #


def _reject_duplicate_keys(pairs):
    """``object_pairs_hook`` that refuses a document with repeated keys.

    ``json`` silently keeps the last value, which would let two different
    readers disagree about the same draft; the format forbids that.
    """
    result = {}
    for key, value in pairs:
        if key in result:
            raise DraftValidationError("草稿文档包含重复的字段名。")
        result[key] = value
    return result


def _reject_constant(name):
    raise DraftValidationError("草稿文档包含不支持的数值常量。")


def to_json_bytes(document):
    """Serialize *document* deterministically to UTF-8 JSON bytes.

    Keys are sorted, separators are fixed and non-ASCII text is stored as real
    UTF-8 (the bytes are encrypted anyway), so the same content always yields
    the same plaintext.
    """
    if not isinstance(document, DraftDocument):
        raise DraftValidationError("只能序列化已校验的草稿文档。")
    try:
        text = json.dumps(
            document.to_payload(),
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )
        raw = text.encode("utf-8")
    except (TypeError, ValueError, UnicodeEncodeError):
        raise DraftValidationError("草稿文档无法序列化为 UTF-8 JSON。")
    if len(raw) > MAX_DOCUMENT_BYTES:
        raise DraftFileTooLargeError("草稿文档超出支持的大小上限。")
    return raw


def from_json_bytes(raw):
    """Parse and validate UTF-8 JSON bytes into a :class:`DraftDocument`."""
    data = bytes(raw)
    if not data:
        raise DraftValidationError("草稿内容为空。")
    if len(data) > MAX_DOCUMENT_BYTES:
        raise DraftFileTooLargeError("草稿文档超出支持的大小上限。")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise DraftValidationError("草稿内容不是有效的 UTF-8 文本。")
    if text.startswith("\ufeff"):
        raise DraftValidationError("草稿内容不应包含字节序标记。")
    try:
        payload = json.loads(
            text,
            object_pairs_hook=_reject_duplicate_keys,
            parse_constant=_reject_constant,
        )
    except DraftValidationError:
        raise
    except (json.JSONDecodeError, ValueError):
        raise DraftValidationError("草稿内容不是有效的 JSON 文档。")
    return validate_document(payload)
