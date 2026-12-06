# File: utils/labor_service_security.py
# Purpose: Re-exports fail-closed eligibility gate & constants for labor_service.
# Encoding: UTF-8
"""Backward-compatible re-export of personal labor-service rules from :mod:`models`.

All constants and pure evaluation logic live in :mod:`models.constants`,
:mod:`models.labor_service`, and :mod:`models.labor_service_eligibility` so
dependency flows strictly ``utils -> models``.
"""

from models.constants import (  # noqa: F401
    LABOR_SERVICE_INTEREST_AGREED,
    LABOR_SERVICE_INTEREST_LABELS,
    LABOR_SERVICE_INTEREST_LPR,
    LABOR_SERVICE_INTEREST_MODES,
    LABOR_SERVICE_INTEREST_NONE,
    LABOR_SERVICE_PAYMENT_KEYS,
    LABOR_SERVICE_PAYMENT_TEXT_LIMITS,
    MAX_LABOR_SERVICE_PAYMENTS,
)
from models.labor_service import (  # noqa: F401
    labor_service_payment_issue,
    summarize_labor_service_payments,
)
from models.labor_service_eligibility import (  # noqa: F401
    LaborServiceEligibility,
    evaluate_labor_service_eligibility,
)
