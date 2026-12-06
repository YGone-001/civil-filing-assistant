# File: utils/preservation_security.py
# Purpose: Compatibility facade re-exporting canonical preservation security symbols
#          from models.preservation and models.constants (utils -> models).
# Encoding: UTF-8
"""Litigation property preservation eligibility gate facade."""

from models.constants import (
    MAX_PRESERVATION_CLUES,
    PRESERVATION_CLUES_MODES,
    PRESERVATION_CLUES_NETWORK,
    PRESERVATION_CLUES_SPECIFIC,
    PRESERVATION_CLUE_KEYS,
    PRESERVATION_CLUE_TEXT_LIMITS,
    PRESERVATION_CLUE_TYPES,
    PRESERVATION_CLUE_TYPE_LABELS,
    PRESERVATION_GUARANTEE_CASH,
    PRESERVATION_GUARANTEE_EXEMPTION,
    PRESERVATION_GUARANTEE_INSURANCE,
    PRESERVATION_GUARANTEE_LABELS,
    PRESERVATION_GUARANTEE_MODES,
    PRESERVATION_GUARANTEE_OWN_PROPERTY,
    PRESERVATION_GUARANTEE_THIRD_PARTY,
    PRESERVATION_KEYS,
    PRESERVATION_TEXT_LIMITS,
)
from models.preservation import (
    PreservationApplication,
    PreservationEligibility,
    default_preservation_dict,
    evaluate_preservation_eligibility,
    extract_known_monetary_base,
    resolve_target_defendants,
)

__all__ = [
    "MAX_PRESERVATION_CLUES",
    "PRESERVATION_CLUES_MODES",
    "PRESERVATION_CLUES_NETWORK",
    "PRESERVATION_CLUES_SPECIFIC",
    "PRESERVATION_CLUE_KEYS",
    "PRESERVATION_CLUE_TEXT_LIMITS",
    "PRESERVATION_CLUE_TYPES",
    "PRESERVATION_CLUE_TYPE_LABELS",
    "PRESERVATION_GUARANTEE_CASH",
    "PRESERVATION_GUARANTEE_EXEMPTION",
    "PRESERVATION_GUARANTEE_INSURANCE",
    "PRESERVATION_GUARANTEE_LABELS",
    "PRESERVATION_GUARANTEE_MODES",
    "PRESERVATION_GUARANTEE_OWN_PROPERTY",
    "PRESERVATION_GUARANTEE_THIRD_PARTY",
    "PRESERVATION_KEYS",
    "PRESERVATION_TEXT_LIMITS",
    "PreservationApplication",
    "PreservationEligibility",
    "default_preservation_dict",
    "evaluate_preservation_eligibility",
    "extract_known_monetary_base",
    "resolve_target_defendants",
]
