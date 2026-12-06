# File: models/case_model.py
# Purpose: Backward-compatible facade re-exporting split domain case models.
# Encoding: UTF-8
"""Backward-compatible re-export facade for all case models and helpers.

Domain implementations live in focused modules under :mod:`models`:
:mod:`models.constants`, :mod:`models.base`, :mod:`models.loan`,
:mod:`models.contract`, :mod:`models.rental`, :mod:`models.property`,
:mod:`models.divorce`, :mod:`models.labor`, and :mod:`models.child_support`.
"""

from models.base import (  # noqa: F401
    AgentInfo,
    CaseTemplate,
    EvidenceItem,
    PartyInfo,
    PartyManager,
    StatutoryRepresentativeInfo,
)
from models.calculations import (  # noqa: F401
    CalculationError,
    MAX_MONETARY_OPERAND,
    calculate_property_fee,
    format_money as _format_money,
    inclusive_month_count,
    is_whole_month_span,
    parse_decimal as _to_decimal,
    parse_month_range,
    quantize_money,
    validate_month_range_text,
)
from models.child_support import ChildSupportCaseModel  # noqa: F401
from models.constants import (  # noqa: F401
    AGENT_AUTHORITY_LIMIT,
    AGENT_TYPES,
    LABOR_SERVICE_INTEREST_AGREED,
    LABOR_SERVICE_INTEREST_LABELS,
    LABOR_SERVICE_INTEREST_LPR,
    LABOR_SERVICE_INTEREST_MODES,
    LABOR_SERVICE_INTEREST_NONE,
    LABOR_SERVICE_PAYMENT_KEYS,
    LABOR_SERVICE_PAYMENT_TEXT_LIMITS,
    MAX_LABOR_SERVICE_PAYMENTS,
    OPTIONAL_PARTY_FIELDS,
    RENTAL_LEASE_LABELS,
    RENTAL_LEASE_STATUSES,
    RENTAL_OBLIGATION_TEXT_LIMITS,
    RENTAL_PAYMENT_LABELS,
    RENTAL_PAYMENT_STATUSES,
    SERVICE_ADDRESS_SOURCES,
    SERVICE_ADDRESS_SOURCE_LABELS,
    STATUTORY_REP_KEYS,
    STATUTORY_REP_TEXT_LIMITS,
)
from models.contract import ContractCaseModel  # noqa: F401
from models.divorce import DivorceCaseModel  # noqa: F401
from models.labor import LaborCaseModel  # noqa: F401
from models.labor_service import (  # noqa: F401
    LaborServiceCaseModel,
    labor_service_payment_issue,
    summarize_labor_service_payments,
)
from models.loan import (  # noqa: F401
    LoanCaseModel,
    loan_disbursement_issue,
    loan_guarantor_issue,
    loan_guarantor_warnings,
    loan_repayment_issue,
    summarize_loan_disbursements,
)
from models.property import PropertyCaseModel  # noqa: F401
from models.rental import (  # noqa: F401
    RentalCaseModel,
    rental_obligation_issue,
    rental_obligation_total_hint,
)
