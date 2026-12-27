# File: models/field_registry.py
# Purpose: Single source of truth for case fields, flags, defaults, and wipe rules.
# Encoding: UTF-8
"""Unified field and factual-flag registry shared across drafts, UI, builder, and cleanup.

Zero Qt imports live here so ``drafts.schema`` stays Qt-free while ``views.draft_io``,
``presenters.model_builder``, and ``utils.security_check`` read the exact same field
and flag declarations.
"""

from dataclasses import dataclass
from typing import Optional

from models.constants import (
    BUYER_BREACH_TYPES,
    BUYER_DELIVERY_STATUSES,
    BUYER_TERMINATION_BASES,
    CAPACITY_MINOR,
    CLAIM_MODES,
    CONTRACT_GOODS_TYPES,
    CONTRACT_ROLES,
    DEPOSIT_REFUND_STATUSES,
    ENFORCEMENT_BASIS_TYPES,
    LABOR_PROCEDURES,
    LABOR_REFUSAL_GROUNDS,
    LABOR_ROLES,
    LABOR_SERVICE_INTEREST_MODES,
    LABOR_SERVICE_INTEREST_NONE,
    LABOR_SEVERANCE_BASES,
    LABOR_TERMINATION_CLAIMS,
    LESSEE_TERMINATION_BASES,
    LOAN_DISBURSEMENT_MODES,
    LOAN_DISBURSEMENT_SINGLE,
    LOAN_GUARANTOR_MODES,
    LOAN_GUARANTOR_NONE,
    PLAINTIFF_CAPACITIES,
    PRIOR_INSTRUMENT_TYPES,
    RENTAL_LEASE_STATUSES,
    RENTAL_PAYMENT_STATUSES,
    RENTAL_ROLES,
)

TEXT_LIMIT = 2000
LONG_TEXT_LIMIT = 8000
NUMERIC_LIMIT = 40

CASE_TYPES = ("loan", "contract", "property", "labor", "divorce", "rental", "child_support", "labor_service")

CLAIM_PAGE_NAMES_BY_CASE = {
    "loan": "loan_claim",
    "contract": "contract_claim",
    "property": "property_claim",
    "labor": "labor_claim",
    "divorce": "divorce_claim",
    "rental": "rental_claim",
    "child_support": "child_support_claim",
    "labor_service": "labor_service_claim",
}

#: Registered field prefix used by each claim page's supplement section.
EXTRA_FIELD_PREFIX = {
    "loan": "loan",
    "contract": "c",
    "property": "p",
    "labor": "l",
    "divorce": "d",
    "rental": "r",
    "child_support": "cs",
    "labor_service": "ls",
}


@dataclass(frozen=True)
class FieldSpec:
    """One case-specific text input shared by drafts, UI adapter, model builder, and cleanup."""

    key: str
    widget: str
    limit: int = TEXT_LIMIT
    numeric: bool = False
    model_attr: Optional[str] = None
    initial: str = ""
    sensitive: bool = True


@dataclass(frozen=True)
class FlagSpec:
    """One persisted confirmation or classification flag across drafts, UI, builder, and cleanup."""

    name: str
    kind: str  # "tri_state" or "string"
    control: str  # "tri_state_radios", "combo", or "choice_buttons"
    getter: str
    control_attrs: tuple
    model_attr: Optional[str] = None
    model_default: Optional[object] = None
    getter_key: Optional[str] = None
    allowed_values: tuple = ()
    error_label: str = ""
    initial: Optional[object] = None
    sensitive: bool = True


def read_flag_from_page(page, spec):
    """Read *spec* cleanly from its claim page without duplicating branching logic."""
    value = getattr(page, spec.getter)()
    if spec.getter_key is not None:
        return value[spec.getter_key]
    return value


def _field_specs(entries):
    resolved = []
    for key, widget, limit, numeric, model_attr, *rest in entries:
        initial = rest[0] if rest else ""
        resolved.append(
            FieldSpec(
                key=key,
                widget=widget,
                limit=limit,
                numeric=numeric,
                model_attr=model_attr,
                initial=initial,
            )
        )
    return tuple(resolved)


#: Case-specific text inputs, in fixed wire/schema order.
TEXT_FIELDS = {
    "loan": _field_specs((
        ("loan_date", "loan_date", TEXT_LIMIT, False, "loan_date"),
        ("loan_reason", "loan_reason", TEXT_LIMIT, False, "loan_reason"),
        ("principal", "principal", NUMERIC_LIMIT, True, "principal_amount"),
        ("remaining_principal", "remaining_principal", NUMERIC_LIMIT, True, "remaining_principal"),
        ("payment_method", "payment_method", TEXT_LIMIT, False, "payment_method"),
        ("rate", "rate", NUMERIC_LIMIT, True, "interest_rate"),
        ("start_date", "start_date", TEXT_LIMIT, False, "interest_start_date"),
        ("demand_date", "demand_date", TEXT_LIMIT, False, "demand_date"),
        ("demand_method", "demand_method", TEXT_LIMIT, False, "demand_method"),
        ("loan_extra_claims", "extra_claims", LONG_TEXT_LIMIT, False, None),
        ("loan_extra_facts", "extra_facts", LONG_TEXT_LIMIT, False, None),
        ("court_name", "court_name", TEXT_LIMIT, False, "court_name"),
    )),
    "contract": _field_specs((
        ("c_contract_date", "contract_date", TEXT_LIMIT, False, "contract_date"),
        ("c_contract_name", "contract_name", TEXT_LIMIT, False, "contract_name"),
        ("c_product_name", "product_name", TEXT_LIMIT, False, "product_name"),
        ("c_total_amount", "total_amount", NUMERIC_LIMIT, True, "total_amount"),
        ("c_delivery_date", "delivery_date", TEXT_LIMIT, False, "delivery_date"),
        ("c_unpaid_amount", "unpaid_amount", NUMERIC_LIMIT, True, "unpaid_amount"),
        ("c_penalty_amount", "penalty_amount", NUMERIC_LIMIT, True, "penalty_amount"),
        ("c_court_name", "court_name", TEXT_LIMIT, False, "court_name"),
        ("c_overdue_start", "overdue_start", TEXT_LIMIT, False, "penalty_start_date"),
        ("c_overdue_end", "overdue_end", TEXT_LIMIT, False, "penalty_cutoff_date"),
        ("c_lpr_value", "lpr_value", NUMERIC_LIMIT, True, None, "3.45"),
        ("c_lpr_multiple", "lpr_multiple", NUMERIC_LIMIT, True, None, "4"),
        ("c_buyer_claims", "buyer_claims_edit", TEXT_LIMIT, False, None),
        ("c_buyer_paid_amount", "buyer_paid_amount", NUMERIC_LIMIT, True, "buyer_paid_amount"),
        ("c_buyer_pay_date", "buyer_pay_date", TEXT_LIMIT, False, "buyer_pay_date"),
        ("c_buyer_breach_detail", "buyer_breach_detail", LONG_TEXT_LIMIT, False, "buyer_breach_detail"),
        ("c_buyer_objection_date", "buyer_objection_date", TEXT_LIMIT, False, "buyer_objection_date"),
        ("c_buyer_termination_date", "buyer_termination_date", TEXT_LIMIT, False, "buyer_termination_date"),
        ("c_buyer_refund_amount", "buyer_refund_amount", NUMERIC_LIMIT, True, "buyer_refund_amount"),
        ("c_buyer_price_reduction_amount", "buyer_price_reduction_amount", NUMERIC_LIMIT, True, "buyer_price_reduction_amount"),
        ("c_buyer_penalty_amount", "buyer_penalty_amount", NUMERIC_LIMIT, True, "buyer_penalty_amount"),
        ("c_buyer_demand_record", "buyer_demand_record", LONG_TEXT_LIMIT, False, "buyer_demand_record"),
        ("c_extra_claims", "extra_claims", LONG_TEXT_LIMIT, False, None),
        ("c_extra_facts", "extra_facts", LONG_TEXT_LIMIT, False, None),
    )),
    "property": _field_specs((
        ("p_property_addr", "property_addr", TEXT_LIMIT, False, "property_addr"),
        ("p_house_area", "house_area", NUMERIC_LIMIT, True, "house_area"),
        ("p_fee_rate", "fee_rate", NUMERIC_LIMIT, True, "fee_rate"),
        ("p_period_start", "period_start", TEXT_LIMIT, False, "period_start"),
        ("p_period_end", "period_end", TEXT_LIMIT, False, "period_end"),
        ("p_late_fee_logic", "late_fee_logic", TEXT_LIMIT, False, "late_fee_logic"),
        ("p_demand_record", "demand_record", LONG_TEXT_LIMIT, False, "demand_record"),
        ("p_total_input", "total_input", NUMERIC_LIMIT, True, "total_principal"),
        ("p_extra_claims", "extra_claims", LONG_TEXT_LIMIT, False, None),
        ("p_extra_facts", "extra_facts", LONG_TEXT_LIMIT, False, None),
        ("p_court_name", "court_name", TEXT_LIMIT, False, "court_name"),
    )),
    "labor": _field_specs((
        ("l_emp_join_date", "emp_join_date", TEXT_LIMIT, False, "emp_join_date"),
        ("l_job_title", "job_title", TEXT_LIMIT, False, "job_title"),
        ("l_monthly_salary", "monthly_salary", NUMERIC_LIMIT, True, "monthly_salary"),
        ("l_unpaid_months", "unpaid_months", TEXT_LIMIT, False, "unpaid_months"),
        ("l_emp_term_date", "emp_term_date", TEXT_LIMIT, False, "emp_term_date"),
        ("l_overtime_hours", "overtime_hours", NUMERIC_LIMIT, True, "overtime_hours"),
        ("l_overtime_pay", "overtime_pay", NUMERIC_LIMIT, True, "overtime_pay"),
        ("l_social_sec_info", "social_sec_info", TEXT_LIMIT, False, "social_sec_info"),
        ("l_court_name", "court_name", TEXT_LIMIT, False, "court_name"),
        ("l_arb_commission", "arb_commission", TEXT_LIMIT, False, "arb_commission"),
        ("l_arb_case_no", "arb_case_no", TEXT_LIMIT, False, "arb_case_no"),
        ("l_arb_receipt_date", "arb_receipt_date", TEXT_LIMIT, False, "arb_receipt_date"),
        ("l_arb_application_date", "arb_application_date", TEXT_LIMIT, False, "arb_application_date"),
        ("l_arb_acceptance_date", "arb_acceptance_date", TEXT_LIMIT, False, "arb_acceptance_date"),
        ("l_double_wage_period", "double_wage_period", TEXT_LIMIT, False, "double_wage_period"),
        ("l_double_wage_amount", "double_wage_amount", NUMERIC_LIMIT, True, "double_wage_amount"),
        ("l_termination_reason", "termination_reason", LONG_TEXT_LIMIT, False, "termination_reason"),
        ("l_avg_monthly_salary", "avg_monthly_salary", NUMERIC_LIMIT, True, "avg_monthly_salary"),
        ("l_service_years", "service_years", NUMERIC_LIMIT, True, "service_years"),
        ("l_severance_amount", "severance_amount", NUMERIC_LIMIT, True, "severance_amount"),
        ("l_annual_leave_days", "annual_leave_days", NUMERIC_LIMIT, True, "annual_leave_days"),
        ("l_annual_leave_amount", "annual_leave_amount", NUMERIC_LIMIT, True, "annual_leave_amount"),
        ("l_extra_claims", "extra_claims", LONG_TEXT_LIMIT, False, None),
        ("l_extra_facts", "extra_facts", LONG_TEXT_LIMIT, False, None),
    )),
    "divorce": _field_specs((
        ("d_marriage_date", "marriage_date", TEXT_LIMIT, False, "marriage_date"),
        ("d_child_name", "child_name", TEXT_LIMIT, False, "child_name"),
        ("d_child_birthday", "child_birthday", TEXT_LIMIT, False, "child_birthday"),
        ("d_custody_preference", "custody_preference", TEXT_LIMIT, False, "custody_preference"),
        ("d_support_monthly", "support_monthly", NUMERIC_LIMIT, True, "support_monthly"),
        ("d_divorce_reason", "divorce_reason", TEXT_LIMIT, False, "divorce_reason"),
        ("d_separation_start_date", "separation_start_date", TEXT_LIMIT, False, "separation_start_date"),
        ("d_asset_description", "asset_description", TEXT_LIMIT, False, "asset_description"),
        ("d_extra_claims", "extra_claims", LONG_TEXT_LIMIT, False, None),
        ("d_extra_facts", "extra_facts", LONG_TEXT_LIMIT, False, None),
        ("d_court_name", "court_name", TEXT_LIMIT, False, "court_name"),
    )),
    "rental": _field_specs((
        ("r_property_address", "property_address", TEXT_LIMIT, False, "property_address"),
        ("r_contract_date", "contract_date", TEXT_LIMIT, False, "contract_date"),
        ("r_lease_start", "lease_start", TEXT_LIMIT, False, "lease_start"),
        ("r_lease_end", "lease_end", TEXT_LIMIT, False, "lease_end"),
        ("r_monthly_rent", "monthly_rent", NUMERIC_LIMIT, True, "monthly_rent"),
        ("r_payment_cycle", "payment_cycle", TEXT_LIMIT, False, "payment_cycle"),
        ("r_arrears_start", "arrears_start", TEXT_LIMIT, False, "arrears_start"),
        ("r_arrears_end", "arrears_end", TEXT_LIMIT, False, "arrears_end"),
        ("r_arrears_amount", "arrears_amount", NUMERIC_LIMIT, True, "arrears_amount"),
        ("r_late_fee", "late_fee", NUMERIC_LIMIT, True, "late_fee"),
        ("r_demand_record", "demand_record", LONG_TEXT_LIMIT, False, "demand_record"),
        ("r_defendant_obligations", "defendant_obligations", LONG_TEXT_LIMIT, False, "defendant_obligations"),
        ("r_termination_date", "termination_date", TEXT_LIMIT, False, "termination_date"),
        ("r_lessee_claims", "lessee_claims_edit", TEXT_LIMIT, False, None),
        ("r_deposit_amount", "deposit_amount", NUMERIC_LIMIT, True, "deposit_amount"),
        ("r_deposit_pay_date", "deposit_pay_date", TEXT_LIMIT, False, "deposit_pay_date"),
        ("r_deposit_deduction_note", "deposit_deduction_note", LONG_TEXT_LIMIT, False, "deposit_deduction_note"),
        ("r_deposit_refund_amount", "deposit_refund_amount", NUMERIC_LIMIT, True, "deposit_refund_amount"),
        ("r_prepaid_period", "prepaid_period", TEXT_LIMIT, False, "prepaid_period"),
        ("r_prepaid_refund_amount", "prepaid_refund_amount", NUMERIC_LIMIT, True, "prepaid_refund_amount"),
        ("r_delivery_date", "delivery_date", TEXT_LIMIT, False, "delivery_date"),
        ("r_undelivered_reason", "undelivered_reason", LONG_TEXT_LIMIT, False, "undelivered_reason"),
        ("r_lessee_termination_reason", "lessee_termination_reason", LONG_TEXT_LIMIT, False, "lessee_termination_reason"),
        ("r_extra_claims", "extra_claims", LONG_TEXT_LIMIT, False, None),
        ("r_extra_facts", "extra_facts", LONG_TEXT_LIMIT, False, None),
        ("r_court_name", "court_name", TEXT_LIMIT, False, "court_name"),
    )),
    "child_support": _field_specs((
        ("cs_divorce_reg_date", "divorce_reg_date", TEXT_LIMIT, False, "divorce_reg_date"),
        ("cs_agreement_date", "agreement_date", TEXT_LIMIT, False, "agreement_date"),
        ("cs_prior_case_no", "prior_case_no", TEXT_LIMIT, False, "prior_case_no"),
        ("cs_agreed_payment_rule", "agreed_payment_rule", LONG_TEXT_LIMIT, False, "agreed_payment_rule"),
        ("cs_arrears_period", "arrears_period", TEXT_LIMIT, False, "arrears_period"),
        ("cs_confirmed_balance", "confirmed_balance", NUMERIC_LIMIT, True, "confirmed_balance"),
        ("cs_demand_record", "demand_record", LONG_TEXT_LIMIT, False, "demand_record"),
        ("cs_prior_monthly_amount", "prior_monthly_amount", NUMERIC_LIMIT, True, "prior_monthly_amount"),
        ("cs_proposed_monthly_amount", "proposed_monthly_amount", NUMERIC_LIMIT, True, "proposed_monthly_amount"),
        ("cs_increase_effective_date", "increase_effective_date", TEXT_LIMIT, False, "increase_effective_date"),
        ("cs_increase_grounds", "increase_grounds_edit", TEXT_LIMIT, False, None),
        ("cs_increase_reason_detail", "increase_reason_detail", LONG_TEXT_LIMIT, False, "increase_reason_detail"),
        ("cs_extra_claims", "extra_claims", LONG_TEXT_LIMIT, False, None),
        ("cs_extra_facts", "extra_facts", LONG_TEXT_LIMIT, False, None),
        ("cs_court_name", "court_name", TEXT_LIMIT, False, "court_name"),
    )),
    "labor_service": _field_specs((
        ("ls_work_content", "work_content", TEXT_LIMIT, False, "work_content"),
        ("ls_work_location", "work_location", TEXT_LIMIT, False, "work_location"),
        ("ls_work_period", "work_period", TEXT_LIMIT, False, "work_period"),
        ("ls_pay_standard", "pay_standard", TEXT_LIMIT, False, "pay_standard"),
        ("ls_agreed_total", "agreed_total", NUMERIC_LIMIT, True, "agreed_total"),
        ("ls_unpaid_amount", "unpaid_amount", NUMERIC_LIMIT, True, "unpaid_amount"),
        ("ls_settlement_date", "settlement_date", TEXT_LIMIT, False, "settlement_date"),
        ("ls_demand_record", "demand_record", LONG_TEXT_LIMIT, False, "demand_record"),
        ("ls_interest_start_date", "interest_start_date", TEXT_LIMIT, False, "interest_start_date"),
        ("ls_interest_rate", "interest_rate", NUMERIC_LIMIT, True, "interest_rate"),
        ("ls_extra_claims", "extra_claims", LONG_TEXT_LIMIT, False, None),
        ("ls_extra_facts", "extra_facts", LONG_TEXT_LIMIT, False, None),
        ("ls_court_name", "court_name", TEXT_LIMIT, False, "court_name"),
    )),
}

#: Persisted confirmations and classifications per case type, in fixed wire order.
FLAG_SPECS = {
    "loan": (
        FlagSpec(
            name="loan_disbursement_mode",
            kind="string",
            control="combo",
            getter="get_disbursement_mode",
            control_attrs=("disbursement_mode_combo",),
            model_attr="disbursement_mode",
            initial=LOAN_DISBURSEMENT_SINGLE,
            model_default=LOAN_DISBURSEMENT_SINGLE,
            allowed_values=LOAN_DISBURSEMENT_MODES,
            error_label="出借方式",
        ),
        FlagSpec(
            name="loan_guarantor_mode",
            kind="string",
            control="combo",
            getter="get_guarantor_mode",
            control_attrs=("guarantor_mode_combo",),
            model_attr="guarantor_mode",
            initial=LOAN_GUARANTOR_NONE,
            model_default=LOAN_GUARANTOR_NONE,
            allowed_values=LOAN_GUARANTOR_MODES,
            error_label="保证人设置",
        ),
        FlagSpec(
            name="has_iou",
            kind="tri_state",
            control="tri_state_radios",
            getter="get_has_iou",
            control_attrs=("iou_yes", "iou_no", "iou_unknown"),
            model_attr="has_iou",
        ),
        FlagSpec(
            name="has_repayment",
            kind="tri_state",
            control="tri_state_radios",
            getter="get_has_repayment",
            control_attrs=("repayment_yes", "repayment_no", "repayment_unknown"),
            model_attr="has_repayment",
        ),
    ),
    "contract": (
        FlagSpec(
            name="contract_role",
            kind="string",
            control="combo",
            getter="get_contract_role",
            control_attrs=("contract_role_combo",),
            model_attr="contract_role",
            model_default="seller",
            allowed_values=CONTRACT_ROLES,
            error_label="原告身份",
        ),
        FlagSpec(
            name="is_delivered",
            kind="tri_state",
            control="tri_state_radios",
            getter="get_flags",
            getter_key="is_delivered",
            control_attrs=("del_yes", "del_no", "del_unknown"),
            model_attr="is_delivered",
        ),
        FlagSpec(
            name="is_signed",
            kind="tri_state",
            control="tri_state_radios",
            getter="get_flags",
            getter_key="is_signed",
            control_attrs=("sign_yes", "sign_no", "sign_unknown"),
            model_attr="is_signed",
        ),
        FlagSpec(
            name="buyer_subject_type",
            kind="string",
            control="combo",
            getter="get_buyer_subject_type",
            control_attrs=("buyer_subject_combo",),
            model_attr="buyer_subject_type",
            allowed_values=CONTRACT_GOODS_TYPES,
            error_label="标的物类型",
        ),
        FlagSpec(
            name="buyer_delivery_status",
            kind="string",
            control="combo",
            getter="get_buyer_delivery_status",
            control_attrs=("buyer_delivery_combo",),
            model_attr="buyer_delivery_status",
            allowed_values=BUYER_DELIVERY_STATUSES,
            error_label="买方收货状态",
        ),
        FlagSpec(
            name="buyer_breach_type",
            kind="string",
            control="combo",
            getter="get_buyer_breach_type",
            control_attrs=("buyer_breach_combo",),
            model_attr="buyer_breach_type",
            allowed_values=BUYER_BREACH_TYPES,
            error_label="卖方违约类型",
        ),
        FlagSpec(
            name="buyer_quality_notified",
            kind="tri_state",
            control="tri_state_radios",
            getter="get_buyer_quality_notified",
            control_attrs=(
                "quality_notified_yes",
                "quality_notified_no",
                "quality_notified_unknown",
            ),
            model_attr="buyer_quality_notified",
        ),
        FlagSpec(
            name="buyer_termination_basis",
            kind="string",
            control="combo",
            getter="get_buyer_termination_basis",
            control_attrs=("buyer_term_basis_combo",),
            model_attr="buyer_termination_basis",
            allowed_values=BUYER_TERMINATION_BASES,
            error_label="合同解除依据",
        ),
    ),
    "property": (),
    "labor": (
        FlagSpec(
            name="labor_procedure",
            kind="string",
            control="combo",
            getter="get_labor_procedure",
            control_attrs=("procedure_combo",),
            model_attr="labor_procedure",
            allowed_values=LABOR_PROCEDURES,
            error_label="程序状态",
        ),
        FlagSpec(
            name="labor_refusal_ground",
            kind="string",
            control="choice_buttons",
            getter="get_refusal_ground",
            control_attrs=("_refusal_buttons",),
            model_attr="labor_refusal_ground",
            allowed_values=LABOR_REFUSAL_GROUNDS,
            error_label="不予受理理由",
        ),
        FlagSpec(
            name="labor_role",
            kind="string",
            control="choice_buttons",
            getter="get_labor_role",
            control_attrs=("_role_buttons",),
            model_attr="labor_role",
            allowed_values=LABOR_ROLES,
            error_label="原告身份",
        ),
        FlagSpec(
            name="labor_delay_exception",
            kind="tri_state",
            control="tri_state_radios",
            getter="get_delay_exception",
            control_attrs=("delay_yes", "delay_no", "delay_unknown"),
            model_attr="labor_delay_exception",
        ),
        FlagSpec(
            name="is_no_contract",
            kind="tri_state",
            control="tri_state_radios",
            getter="get_has_no_contract",
            control_attrs=("no_contract_yes", "no_contract_no", "no_contract_unknown"),
            model_attr="is_no_contract",
        ),
        FlagSpec(
            name="labor_termination_claim",
            kind="string",
            control="combo",
            getter="get_termination_claim",
            control_attrs=("termination_claim_combo",),
            model_attr="labor_termination_claim",
            allowed_values=LABOR_TERMINATION_CLAIMS,
            error_label="经济补偿／赔偿金主张",
        ),
        FlagSpec(
            name="labor_termination_basis",
            kind="string",
            control="combo",
            getter="get_termination_basis",
            control_attrs=("termination_basis_combo",),
            model_attr="labor_termination_basis",
            allowed_values=LABOR_SEVERANCE_BASES,
            error_label="经济补偿法定情形",
        ),
        FlagSpec(
            name="has_unpaid_annual_leave",
            kind="tri_state",
            control="tri_state_radios",
            getter="get_has_unpaid_annual_leave",
            control_attrs=("annual_leave_yes", "annual_leave_no", "annual_leave_unknown"),
            model_attr="has_unpaid_annual_leave",
        ),
    ),
    "divorce": (),
    "rental": (
        FlagSpec(
            name="rental_role",
            kind="string",
            control="combo",
            getter="get_rental_role",
            control_attrs=("rental_role_combo",),
            model_attr="rental_role",
            model_default="lessor",
            allowed_values=RENTAL_ROLES,
            error_label="原告身份",
        ),
        FlagSpec(
            name="lease_status",
            kind="string",
            control="combo",
            getter="get_lease_status",
            control_attrs=("lease_status_combo",),
            model_attr="lease_status",
            allowed_values=RENTAL_LEASE_STATUSES,
            error_label="合同状态",
        ),
        FlagSpec(
            name="property_returned",
            kind="tri_state",
            control="tri_state_radios",
            getter="get_property_returned",
            control_attrs=("returned_yes", "returned_no", "returned_unknown"),
            model_attr="property_returned",
        ),
        FlagSpec(
            name="payment_status",
            kind="string",
            control="combo",
            getter="get_payment_status",
            control_attrs=("payment_status_combo",),
            model_attr="payment_status",
            allowed_values=RENTAL_PAYMENT_STATUSES,
            error_label="租金支付情况",
        ),
        FlagSpec(
            name="lessee_deposit_paid",
            kind="tri_state",
            control="tri_state_radios",
            getter="get_deposit_paid",
            control_attrs=("deposit_paid_yes", "deposit_paid_no", "deposit_paid_unknown"),
            model_attr="deposit_paid",
        ),
        FlagSpec(
            name="lessee_deposit_refund_status",
            kind="string",
            control="combo",
            getter="get_deposit_refund_status",
            control_attrs=("deposit_refund_status_combo",),
            model_attr="deposit_refund_status",
            allowed_values=DEPOSIT_REFUND_STATUSES,
            error_label="押金退还状态",
        ),
        FlagSpec(
            name="lessee_premises_delivered",
            kind="tri_state",
            control="tri_state_radios",
            getter="get_premises_delivered",
            control_attrs=(
                "premises_delivered_yes",
                "premises_delivered_no",
                "premises_delivered_unknown",
            ),
            model_attr="premises_delivered",
        ),
        FlagSpec(
            name="lessee_termination_basis",
            kind="string",
            control="combo",
            getter="get_lessee_termination_basis",
            control_attrs=("lessee_term_basis_combo",),
            model_attr="lessee_termination_basis",
            allowed_values=LESSEE_TERMINATION_BASES,
            error_label="承租人合同终止状态",
        ),
    ),
    "child_support": (
        FlagSpec(
            name="cs_claim_mode",
            kind="string",
            control="combo",
            getter="get_claim_mode",
            control_attrs=("claim_mode_combo",),
            model_attr="claim_mode",
            model_default="arrears",
            allowed_values=CLAIM_MODES,
            error_label="抚养费诉求类型",
        ),
        FlagSpec(
            name="cs_plaintiff_capacity",
            kind="string",
            control="combo",
            getter="get_plaintiff_capacity",
            control_attrs=("capacity_combo",),
            model_attr="plaintiff_capacity",
            model_default=CAPACITY_MINOR,
            allowed_values=PLAINTIFF_CAPACITIES,
            error_label="原告年龄与学历状态",
        ),
        FlagSpec(
            name="cs_adult_hs_enrolled",
            kind="tri_state",
            control="tri_state_radios",
            getter="get_adult_hs_enrolled",
            control_attrs=("adult_hs_yes", "adult_hs_no", "adult_hs_unknown"),
            model_attr="adult_hs_enrolled",
        ),
        FlagSpec(
            name="cs_adult_independent",
            kind="tri_state",
            control="tri_state_radios",
            getter="get_adult_independent",
            control_attrs=("adult_indep_yes", "adult_indep_no", "adult_indep_unknown"),
            model_attr="adult_independent",
        ),
        FlagSpec(
            name="divorce_registered",
            kind="tri_state",
            control="tri_state_radios",
            getter="get_divorce_registered",
            control_attrs=("divorce_reg_yes", "divorce_reg_no", "divorce_reg_unknown"),
            model_attr="divorce_registered",
        ),
        FlagSpec(
            name="enforcement_basis",
            kind="string",
            control="combo",
            getter="get_enforcement_basis",
            control_attrs=("enforcement_basis_combo",),
            model_attr="enforcement_basis",
            allowed_values=ENFORCEMENT_BASIS_TYPES,
            error_label="文书来源",
        ),
        FlagSpec(
            name="cs_prior_instrument",
            kind="string",
            control="combo",
            getter="get_prior_instrument",
            control_attrs=("prior_instrument_combo",),
            model_attr="prior_instrument",
            allowed_values=PRIOR_INSTRUMENT_TYPES,
            error_label="原抚养费标准依据",
        ),
    ),
    "labor_service": (
        FlagSpec(
            name="is_not_labor_relation",
            kind="tri_state",
            control="tri_state_radios",
            getter="get_is_not_labor_relation",
            control_attrs=("not_labor_yes", "not_labor_no", "not_labor_unknown"),
            model_attr="is_not_labor_relation",
        ),
        FlagSpec(
            name="no_personal_injury",
            kind="tri_state",
            control="tri_state_radios",
            getter="get_no_personal_injury",
            control_attrs=("no_injury_yes", "no_injury_no", "no_injury_unknown"),
            model_attr="no_personal_injury",
        ),
        FlagSpec(
            name="no_construction_project",
            kind="tri_state",
            control="tri_state_radios",
            getter="get_no_construction_project",
            control_attrs=("no_construction_yes", "no_construction_no", "no_construction_unknown"),
            model_attr="no_construction_project",
        ),
        FlagSpec(
            name="has_settlement_doc",
            kind="tri_state",
            control="tri_state_radios",
            getter="get_has_settlement_doc",
            control_attrs=("settlement_yes", "settlement_no", "settlement_unknown"),
            model_attr="has_settlement_doc",
        ),
        FlagSpec(
            name="has_partial_payment",
            kind="tri_state",
            control="tri_state_radios",
            getter="get_has_partial_payment",
            control_attrs=("partial_yes", "partial_no", "partial_unknown"),
            model_attr="has_partial_payment",
        ),
        FlagSpec(
            name="ls_interest_mode",
            kind="string",
            control="combo",
            getter="get_ls_interest_mode",
            control_attrs=("ls_interest_mode_combo",),
            model_attr="ls_interest_mode",
            initial=LABOR_SERVICE_INTEREST_NONE,
            model_default=LABOR_SERVICE_INTEREST_NONE,
            allowed_values=LABOR_SERVICE_INTEREST_MODES,
            error_label="逾期利息主张方式",
        ),
    ),
}

# Derived tables so schema, draft_io, model_builder and wipe_memory cannot drift.
FLAG_FIELDS = {
    case_type: tuple(spec.name for spec in specs)
    for case_type, specs in FLAG_SPECS.items()
}

_ALL_FLAG_SPECS = tuple(
    spec for case_type in CASE_TYPES for spec in FLAG_SPECS[case_type]
)

TRI_STATE_FLAGS = tuple(
    spec.name for spec in _ALL_FLAG_SPECS if spec.kind == "tri_state"
)
STRING_FLAGS = tuple(
    spec.name for spec in _ALL_FLAG_SPECS if spec.kind == "string"
)
STRING_FLAG_VALUES = {
    spec.name: spec.allowed_values
    for spec in _ALL_FLAG_SPECS
    if spec.kind == "string"
}

INITIAL_FIELD_VALUES = {
    spec.key: spec.initial
    for case_type in CASE_TYPES
    for spec in TEXT_FIELDS[case_type]
    if spec.initial != ""
}

INITIAL_FLAG_VALUES = {
    spec.name: spec.initial
    for spec in _ALL_FLAG_SPECS
}

#: Derived, structured or shared attributes cleared during best-effort wipe
#: that are not 1:1 text/flag specs.
EXTRA_WIPE_MODEL_ATTRS = (
    "_total_principal",
    "collection_process",
    "penalty_calc_method",
    "penalty_calc_cutoff",
    "penalty_calc_standard",
    "liquidated_damages_formula",
    "total_unpaid_amount",
    "disbursement_records",
    "guarantor_rows",
    "repayment_records",
    "defendant_obligation_rows",
    "lessee_claims",
    "buyer_claims",
    "increase_grounds",
    "support_payments",
    "payment_records",
    "statutory_representatives",
    "extra_claims",
    "extra_facts",
)


def _collect_wipe_attrs():
    seen = set()
    ordered = []
    for case_type in CASE_TYPES:
        for spec in TEXT_FIELDS[case_type]:
            if spec.sensitive and spec.model_attr and spec.model_attr not in seen:
                seen.add(spec.model_attr)
                ordered.append(spec.model_attr)
    for spec in _ALL_FLAG_SPECS:
        if spec.sensitive and spec.model_attr and spec.model_attr not in seen:
            seen.add(spec.model_attr)
            ordered.append(spec.model_attr)
    for attr in EXTRA_WIPE_MODEL_ATTRS:
        if attr not in seen:
            seen.add(attr)
            ordered.append(attr)
    return tuple(ordered)


WIPE_MODEL_ATTRS = _collect_wipe_attrs()
ZERO_WIPE_ATTRS = frozenset({"principal_amount", "interest_rate"})

__all__ = [
    "CASE_TYPES",
    "CLAIM_PAGE_NAMES_BY_CASE",
    "EXTRA_FIELD_PREFIX",
    "EXTRA_WIPE_MODEL_ATTRS",
    "FLAG_FIELDS",
    "FLAG_SPECS",
    "FieldSpec",
    "FlagSpec",
    "INITIAL_FIELD_VALUES",
    "INITIAL_FLAG_VALUES",
    "LONG_TEXT_LIMIT",
    "NUMERIC_LIMIT",
    "STRING_FLAGS",
    "STRING_FLAG_VALUES",
    "TEXT_FIELDS",
    "TEXT_LIMIT",
    "TRI_STATE_FLAGS",
    "WIPE_MODEL_ATTRS",
    "ZERO_WIPE_ATTRS",
    "read_flag_from_page",
]
