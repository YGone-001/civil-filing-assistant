# File: utils/security_check.py
# Purpose: Best-effort in-process cleanup of sensitive case fields
# Encoding: UTF-8

class SecurityGuard:
    @staticmethod
    def wipe_memory(model):
        """Best-effort overwrite of sensitive model strings in this process.

        Python strings are immutable and may be interned or copied, so this
        does NOT guarantee that the original values are irreversibly erased
        from memory. It only shortens the time the current model object keeps
        the original strings, and it does not touch files already written to
        disk.
        """
        if not model:
            return

        def mask(record, fields):
            for key in fields:
                value = getattr(record, key, None)
                if isinstance(value, str):
                    setattr(record, key, "X" * len(value))

        if hasattr(model, 'party_manager'):
            from models.case_model import OPTIONAL_PARTY_FIELDS

            for group in ("plaintiffs", "defendants", "third_parties"):
                for party in getattr(model.party_manager, group, ()):
                    mask(party, (
                        "name", "id_number", "address", "phone", "legal_representative",
                        "credit_code", "gender", "birth_date", "ethnicity", "occupation",
                        *OPTIONAL_PARTY_FIELDS,
                    ))
        mask(getattr(model, "agent", None), ("name", "type", "org", "phone", "authority"))
        for rep in getattr(model, "statutory_representatives", ()) or ():
            mask(
                rep,
                (
                    "name", "gender", "birth_date", "ethnicity", "relation",
                    "qualification_basis", "id_type", "id_number", "phone", "address",
                ),
            )
        for row in getattr(model, "support_payments", ()) or ():
            if isinstance(row, dict):
                for key, val in list(row.items()):
                    if isinstance(val, str):
                        row[key] = "X" * len(val) if val else ""

        # Wipe claims
        if hasattr(model, 'principal_amount'):
            model.principal_amount = "0"
        if hasattr(model, 'interest_rate'):
            model.interest_rate = "0"
        if hasattr(model, 'interest_start_date'):
            model.interest_start_date = "X" * len(model.interest_start_date) if model.interest_start_date else ""
        if hasattr(model, 'payment_method'):
            model.payment_method = "X" * len(model.payment_method) if model.payment_method else ""
        if hasattr(model, 'collection_process'):
            model.collection_process = "X" * len(model.collection_process) if model.collection_process else ""
        if hasattr(model, 'court_name'):
            model.court_name = "X" * len(model.court_name) if model.court_name else ""

        for attr in [
            "loan_date",
            "loan_reason",
            "demand_date",
            "demand_method",
            "contract_date",
            "contract_name",
            "product_name",
            "total_amount",
            "delivery_date",
            "unpaid_amount",
            "penalty_amount",
            "penalty_start_date",
            "penalty_cutoff_date",
            "penalty_calc_method",
            "penalty_calc_cutoff",
            "penalty_calc_standard",
            "liquidated_damages_formula",
            "property_addr",
            "house_area",
            "fee_rate",
            "period_start",
            "period_end",
            "late_fee_logic",
            "demand_record",
            "total_principal",
            "emp_join_date",
            "job_title",
            "monthly_salary",
            "unpaid_months",
            "emp_term_date",
            "overtime_hours",
            "overtime_pay",
            "social_sec_info",
            "total_unpaid_amount",
            "arb_commission",
            "arb_case_no",
            "arb_receipt_date",
            "arb_application_date",
            "arb_acceptance_date",
            "labor_procedure",
            "labor_refusal_ground",
            "labor_role",
            "labor_delay_exception",
            "marriage_date",
            "child_name",
            "child_birthday",
            "custody_preference",
            "support_monthly",
            "divorce_reason",
            "separation_start_date",
            "asset_description",
            "property_address",
            "lease_start",
            "lease_end",
            "monthly_rent",
            "payment_cycle",
            "defendant_obligations",
            "defendant_obligation_rows",
            "arrears_start",
            "arrears_end",
            "arrears_amount",
            "late_fee",
            "termination_date",
            "lease_status",
            "property_returned",
            "rental_role",
            "lessee_claims",
            "deposit_paid",
            "deposit_amount",
            "deposit_pay_date",
            "deposit_refund_status",
            "deposit_deduction_note",
            "deposit_refund_amount",
            "prepaid_period",
            "prepaid_refund_amount",
            "premises_delivered",
            "delivery_date",
            "undelivered_reason",
            "lessee_termination_basis",
            "lessee_termination_reason",
            "divorce_reg_date",
            "agreement_date",
            "enforcement_basis",
            "claim_mode",
            "plaintiff_capacity",
            "prior_instrument",
            "prior_case_no",
            "adult_hs_enrolled",
            "adult_independent",
            "agreed_payment_rule",
            "arrears_period",
            "confirmed_balance",
            "prior_monthly_amount",
            "proposed_monthly_amount",
            "increase_effective_date",
            "increase_grounds",
            "increase_reason_detail",
            "support_payments",
            "statutory_representatives",
            "extra_claims",
            "extra_facts",
        ]:
            if hasattr(model, attr):
                v = getattr(model, attr)
                if isinstance(v, str):
                    setattr(model, attr, "X" * len(v) if v else "")
                elif isinstance(v, list):
                    v.clear()
                elif isinstance(v, tuple):
                    setattr(model, attr, ())
                else:
                    try:
                        setattr(model, attr, None)
                    except Exception:
                        pass

        if hasattr(model, "evidences") and isinstance(model.evidences, list):
            for ev in model.evidences:
                if hasattr(ev, "name") and isinstance(ev.name, str):
                    ev.name = "X" * len(ev.name) if ev.name else ""
                if hasattr(ev, "target") and isinstance(ev.target, str):
                    ev.target = "X" * len(ev.target) if ev.target else ""
            model.evidences.clear()
