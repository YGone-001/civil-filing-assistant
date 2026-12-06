# File: tests/test_architecture_dependencies.py
# Purpose: Contract tests locking unidirectional dependencies and split model facades.
# Encoding: UTF-8
"""Lock unidirectional ``utils -> models`` dependencies and split ``models/`` modules."""

import ast
from pathlib import Path

from models import (
    base,
    calculations,
    case_model,
    child_support,
    constants,
    contract,
    divorce,
    labor,
    labor_eligibility,
    labor_service,
    labor_service_eligibility,
    loan,
    preservation,
    property as property_model,
    rental,
)
from utils import (
    child_support_security,
    contract_security,
    labor_security,
    labor_service_security,
    loan_security,
    preservation_security,
    rental_security,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
MODELS_DIR = REPO_ROOT / "models"
FORBIDDEN_MODEL_IMPORT_ROOTS = frozenset({
    "utils",
    "views",
    "presenters",
    "drafts",
    "PySide6",
    "docx",
})


def test_models_package_has_no_reverse_or_ui_or_docx_imports():
    """Every file under models/ must be free of reverse/UI/DOCX imports at any scope."""
    violations = []
    for path in sorted(MODELS_DIR.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    root = alias.name.split(".", 1)[0]
                    if root in FORBIDDEN_MODEL_IMPORT_ROOTS:
                        violations.append(f"{path.name}:{node.lineno}: import {alias.name}")
            elif isinstance(node, ast.ImportFrom) and node.module:
                root = node.module.split(".", 1)[0]
                if root in FORBIDDEN_MODEL_IMPORT_ROOTS:
                    violations.append(
                        f"{path.name}:{node.lineno}: from {node.module} import ..."
                    )
    assert violations == [], f"Unexpected reverse imports in models/: {violations}"


def test_case_model_facade_reexports_identical_objects():
    """Every symbol kept on models.case_model must alias its canonical module object."""
    expected_bindings = {
        "PartyInfo": base.PartyInfo,
        "AgentInfo": base.AgentInfo,
        "StatutoryRepresentativeInfo": base.StatutoryRepresentativeInfo,
        "PartyManager": base.PartyManager,
        "EvidenceItem": base.EvidenceItem,
        "CaseTemplate": base.CaseTemplate,
        "loan_disbursement_issue": loan.loan_disbursement_issue,
        "loan_guarantor_issue": loan.loan_guarantor_issue,
        "loan_guarantor_warnings": loan.loan_guarantor_warnings,
        "loan_repayment_issue": loan.loan_repayment_issue,
        "summarize_loan_disbursements": loan.summarize_loan_disbursements,
        "LoanCaseModel": loan.LoanCaseModel,
        "ContractCaseModel": contract.ContractCaseModel,
        "rental_obligation_issue": rental.rental_obligation_issue,
        "rental_obligation_total_hint": rental.rental_obligation_total_hint,
        "RentalCaseModel": rental.RentalCaseModel,
        "PropertyCaseModel": property_model.PropertyCaseModel,
        "DivorceCaseModel": divorce.DivorceCaseModel,
        "LaborCaseModel": labor.LaborCaseModel,
        "LaborServiceCaseModel": labor_service.LaborServiceCaseModel,
        "labor_service_payment_issue": labor_service.labor_service_payment_issue,
        "summarize_labor_service_payments": labor_service.summarize_labor_service_payments,
        "ChildSupportCaseModel": child_support.ChildSupportCaseModel,
        "SERVICE_ADDRESS_SOURCES": constants.SERVICE_ADDRESS_SOURCES,
        "SERVICE_ADDRESS_SOURCE_LABELS": constants.SERVICE_ADDRESS_SOURCE_LABELS,
        "OPTIONAL_PARTY_FIELDS": constants.OPTIONAL_PARTY_FIELDS,
        "AGENT_AUTHORITY_LIMIT": constants.AGENT_AUTHORITY_LIMIT,
        "AGENT_TYPES": constants.AGENT_TYPES,
        "RENTAL_LEASE_STATUSES": constants.RENTAL_LEASE_STATUSES,
        "RENTAL_LEASE_LABELS": constants.RENTAL_LEASE_LABELS,
        "RENTAL_PAYMENT_STATUSES": constants.RENTAL_PAYMENT_STATUSES,
        "RENTAL_PAYMENT_LABELS": constants.RENTAL_PAYMENT_LABELS,
        "RENTAL_OBLIGATION_TEXT_LIMITS": constants.RENTAL_OBLIGATION_TEXT_LIMITS,
        "STATUTORY_REP_TEXT_LIMITS": constants.STATUTORY_REP_TEXT_LIMITS,
        "STATUTORY_REP_KEYS": constants.STATUTORY_REP_KEYS,
        "CalculationError": calculations.CalculationError,
        "MAX_MONETARY_OPERAND": calculations.MAX_MONETARY_OPERAND,
        "calculate_property_fee": calculations.calculate_property_fee,
        "_format_money": calculations.format_money,
        "inclusive_month_count": calculations.inclusive_month_count,
        "is_whole_month_span": calculations.is_whole_month_span,
        "_to_decimal": calculations.parse_decimal,
        "parse_month_range": calculations.parse_month_range,
        "quantize_money": calculations.quantize_money,
        "validate_month_range_text": calculations.validate_month_range_text,
    }
    for name, canonical in expected_bindings.items():
        assert getattr(case_model, name) is canonical, f"{name} drifted from canonical module"


def test_utils_security_modules_reexport_canonical_model_constants_and_labor_evaluator():
    """Legacy utils.*_security exports stay identical to their canonical models definitions."""
    assert labor_security.evaluate_labor_eligibility is labor_eligibility.evaluate_labor_eligibility
    assert labor_security.LaborProcedureGuard is labor_eligibility.LaborProcedureGuard
    assert labor_security.LaborEligibility is labor_eligibility.LaborEligibility
    assert labor_security.LABOR_PROCEDURES is constants.LABOR_PROCEDURES
    assert labor_security.LABOR_REFUSAL_GROUNDS is constants.LABOR_REFUSAL_GROUNDS
    assert labor_security.LABOR_ROLES is constants.LABOR_ROLES

    assert rental_security.RENTAL_ROLES is constants.RENTAL_ROLES
    assert rental_security.LESSEE_CLAIMS is constants.LESSEE_CLAIMS
    assert rental_security.DEPOSIT_REFUND_STATUSES is constants.DEPOSIT_REFUND_STATUSES
    assert rental_security.LESSEE_TERMINATION_BASES is constants.LESSEE_TERMINATION_BASES
    assert rental_security.parse_lessee_claims is constants.parse_lessee_claims

    assert child_support_security.CLAIM_MODES is constants.CLAIM_MODES
    assert child_support_security.PLAINTIFF_CAPACITIES is constants.PLAINTIFF_CAPACITIES
    assert child_support_security.ENFORCEMENT_BASIS_TYPES is constants.ENFORCEMENT_BASIS_TYPES
    assert child_support_security.PRIOR_INSTRUMENT_TYPES is constants.PRIOR_INSTRUMENT_TYPES
    assert child_support_security.INCREASE_GROUNDS is constants.INCREASE_GROUNDS
    assert child_support_security.parse_increase_grounds is constants.parse_increase_grounds

    assert contract_security.CONTRACT_ROLES is constants.CONTRACT_ROLES
    assert contract_security.CONTRACT_GOODS_TYPES is constants.CONTRACT_GOODS_TYPES
    assert contract_security.BUYER_DELIVERY_STATUSES is constants.BUYER_DELIVERY_STATUSES
    assert contract_security.BUYER_BREACH_TYPES is constants.BUYER_BREACH_TYPES
    assert contract_security.BUYER_CLAIMS is constants.BUYER_CLAIMS
    assert contract_security.BUYER_TERMINATION_BASES is constants.BUYER_TERMINATION_BASES
    assert contract_security.parse_buyer_claims is constants.parse_buyer_claims

    assert loan_security.LOAN_DISBURSEMENT_MODES is constants.LOAN_DISBURSEMENT_MODES
    assert loan_security.DISBURSEMENT_KEYS is constants.DISBURSEMENT_KEYS
    assert loan_security.LOAN_GUARANTOR_MODES is constants.LOAN_GUARANTOR_MODES
    assert loan_security.GUARANTEE_TYPES is constants.GUARANTEE_TYPES
    assert loan_security.GUARANTEE_PERIOD_MODES is constants.GUARANTEE_PERIOD_MODES
    assert loan_security.LOAN_GUARANTOR_KEYS is constants.LOAN_GUARANTOR_KEYS
    assert loan_security.loan_disbursement_issue is loan.loan_disbursement_issue
    assert loan_security.loan_guarantor_issue is loan.loan_guarantor_issue
    assert loan_security.loan_guarantor_warnings is loan.loan_guarantor_warnings
    assert loan_security.loan_repayment_issue is loan.loan_repayment_issue
    assert loan_security.summarize_loan_disbursements is loan.summarize_loan_disbursements

    assert labor_service_security.evaluate_labor_service_eligibility is labor_service_eligibility.evaluate_labor_service_eligibility
    assert labor_service_security.LaborServiceEligibility is labor_service_eligibility.LaborServiceEligibility
    assert labor_service_security.LABOR_SERVICE_INTEREST_MODES is constants.LABOR_SERVICE_INTEREST_MODES
    assert labor_service_security.LABOR_SERVICE_PAYMENT_KEYS is constants.LABOR_SERVICE_PAYMENT_KEYS
    assert labor_service_security.labor_service_payment_issue is labor_service.labor_service_payment_issue
    assert labor_service_security.summarize_labor_service_payments is labor_service.summarize_labor_service_payments

    assert preservation_security.evaluate_preservation_eligibility is preservation.evaluate_preservation_eligibility
    assert preservation_security.PreservationApplication is preservation.PreservationApplication
    assert preservation_security.PreservationEligibility is preservation.PreservationEligibility
    assert preservation_security.default_preservation_dict is preservation.default_preservation_dict
    assert preservation_security.extract_known_monetary_base is preservation.extract_known_monetary_base
    assert preservation_security.resolve_target_defendants is preservation.resolve_target_defendants
    assert preservation_security.PRESERVATION_GUARANTEE_MODES is constants.PRESERVATION_GUARANTEE_MODES
    assert preservation_security.PRESERVATION_CLUE_TYPES is constants.PRESERVATION_CLUE_TYPES


def test_case_model_facade_remains_compact():
    """Guard against regrowing a monolithic models/case_model.py."""
    line_count = len((MODELS_DIR / "case_model.py").read_text(encoding="utf-8").splitlines())
    assert line_count < 120, f"models/case_model.py grew to {line_count} lines"
