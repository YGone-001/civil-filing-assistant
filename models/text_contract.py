"""Shared, non-Qt text storage bounds; no normalization or truncation.

These are the existing draft contract, measured in Python Unicode code points.
XML renderability and business eligibility are distinct export-time checks.
"""


import re

# One source of truth for existing non-field storage and UI/model capacities.
from models.constants import AGENT_AUTHORITY_LIMIT, OPTIONAL_PARTY_FIELDS

MAX_PARTIES_PER_SIDE = 20
MAX_EVIDENCE_ROWS = 50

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

EVIDENCE_TEXT_LIMITS = {"name": 500, "target": 1000}

#: Loan repayment ledger. The amount is stored as text so the draft keeps the
#: user's exact input; validation only checks that it is a finite number.
MAX_REPAYMENT_ROWS = 50
REPAYMENT_TEXT_LIMITS = {"date": 20, "amount": 40, "method": 100, "note": 500}

AGENT_TEXT_LIMITS = {
    "name": 100, "type": 20, "org": 200, "phone": 50, "authority": AGENT_AUTHORITY_LIMIT,
}
# This single character class finds the first prohibited character, exactly
# matching the prior loop and error precedence. It does not normalize content.
_FORBIDDEN_STORAGE_CHAR = re.compile(r"[\x00-\x08\x0b-\x1f\ud800-\udfff]")


def text_contract_error(value, limit):
    """Return a safe reason (without input values), or None for accepted text."""
    if not isinstance(value, str):
        return "必须是字符串。"
    if len(value) > limit:
        return "超出允许的长度上限。"
    match = _FORBIDDEN_STORAGE_CHAR.search(value)
    if match:
        if ord(match.group()) < 0x20:
            return "含有不支持的控制字符。"
        return "含有无效的 Unicode 代理字符。"
    return None
