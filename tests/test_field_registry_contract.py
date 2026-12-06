# File: tests/test_field_registry_contract.py
# Purpose: Single-source-of-truth contract & byte-parity tests for models.field_registry.
# Encoding: UTF-8
"""Contract tests pinning models.field_registry to pages, models, drafts, and cleanup."""

import pytest

from drafts import schema
from helpers import make_wizard, prepare_case
from models import field_registry as reg
from models.case_model import (
    ChildSupportCaseModel,
    ContractCaseModel,
    DivorceCaseModel,
    LaborCaseModel,
    LaborServiceCaseModel,
    LoanCaseModel,
    PropertyCaseModel,
    RentalCaseModel,
)
from presenters.model_builder import SUPPORTED_CASE_TYPES, build_case_model
from utils.child_support_security import CAPACITY_MINOR, CLAIM_MODE_INCREASE, PRIOR_INSTRUMENT_AGREEMENT
from utils.rental_security import (
    DEPOSIT_REFUND_UNPAID,
    LESSEE_CLAIM_DEPOSIT,
    LESSEE_TERM_EXPIRED,
    RENTAL_ROLE_LESSEE,
)
from utils.security_check import SecurityGuard
from views import draft_io

MODEL_CLASSES = {
    "loan": LoanCaseModel,
    "contract": ContractCaseModel,
    "property": PropertyCaseModel,
    "labor": LaborCaseModel,
    "divorce": DivorceCaseModel,
    "rental": RentalCaseModel,
    "child_support": ChildSupportCaseModel,
    "labor_service": LaborServiceCaseModel,
}


def test_registry_matches_schema_and_draft_io_tables():
    assert set(reg.CASE_TYPES) == set(SUPPORTED_CASE_TYPES)
    assert schema.TEXT_FIELDS is reg.TEXT_FIELDS
    assert schema.FLAG_FIELDS is reg.FLAG_FIELDS
    assert schema.TRI_STATE_FLAGS is reg.TRI_STATE_FLAGS
    assert schema.STRING_FLAGS is reg.STRING_FLAGS
    assert schema.STRING_FLAG_VALUES is reg.STRING_FLAG_VALUES
    assert schema.CLAIM_PAGE_NAMES_BY_CASE is reg.CLAIM_PAGE_NAMES_BY_CASE
    assert draft_io.INITIAL_FIELD_VALUES is reg.INITIAL_FIELD_VALUES
    assert draft_io.INITIAL_FLAG_VALUES is reg.INITIAL_FLAG_VALUES


def test_registry_widgets_getters_and_model_attrs_all_exist(qapp):
    wizard, _ = make_wizard()
    try:
        for case_type in reg.CASE_TYPES:
            page = draft_io.claim_page(wizard, case_type)
            model = MODEL_CLASSES[case_type]()

            for spec in reg.TEXT_FIELDS[case_type]:
                assert hasattr(page, spec.widget), (case_type, spec.key, spec.widget)
                if spec.model_attr is not None:
                    assert hasattr(model, spec.model_attr), (case_type, spec.key, spec.model_attr)

            for flag in reg.FLAG_SPECS[case_type]:
                assert callable(getattr(page, flag.getter, None)), (case_type, flag.name, flag.getter)
                for attr in flag.control_attrs:
                    assert hasattr(page, attr), (case_type, flag.name, attr)
                if flag.model_attr is not None:
                    assert hasattr(model, flag.model_attr), (case_type, flag.name, flag.model_attr)
    finally:
        wizard.hide()
        wizard.deleteLater()


@pytest.mark.parametrize("case_type", sorted(MODEL_CLASSES))
def test_every_model_string_attribute_covered_and_wiped(case_type):
    model = MODEL_CLASSES[case_type]()
    for attr, value in list(vars(model).items()):
        if attr == "case_type_name":
            continue
        if isinstance(value, str):
            assert attr in reg.WIPE_MODEL_ATTRS, (case_type, attr)
            setattr(model, attr, "12345" if attr in reg.ZERO_WIPE_ATTRS else f"测试_{attr}")
        elif attr in reg.WIPE_MODEL_ATTRS and value is None:
            setattr(model, attr, f"测试_{attr}")

    SecurityGuard.wipe_memory(model)

    for attr, value in vars(model).items():
        if attr == "case_type_name":
            continue
        if isinstance(value, str):
            assert value == "" or value == "0" or set(value) == {"X"}, (case_type, attr, value)


@pytest.mark.parametrize("case_type", reg.CASE_TYPES)
def test_draft_json_roundtrip_and_model_build_parity_all_cases(qapp, case_type):
    wizard, _ = make_wizard()
    restored = None
    try:
        prepare_case(wizard, case_type)
        if case_type == "rental":
            p = wizard.rental_claim_page
            p.set_rental_role(RENTAL_ROLE_LESSEE)
            p.premises_delivered_yes.setChecked(True)
            p.lessee_term_basis_combo.setCurrentIndex(
                p.lessee_term_basis_combo.findData(LESSEE_TERM_EXPIRED)
            )
            p.returned_yes.setChecked(True)
            p.deposit_paid_yes.setChecked(True)
            p.deposit_amount.setText("5000")
            p.deposit_refund_status_combo.setCurrentIndex(
                p.deposit_refund_status_combo.findData(DEPOSIT_REFUND_UNPAID)
            )
            p.deposit_refund_amount.setText("5000")
            p.set_lessee_claims([LESSEE_CLAIM_DEPOSIT])
        elif case_type == "child_support":
            p = wizard.child_support_claim_page
            p.set_claim_mode(CLAIM_MODE_INCREASE)
            p.set_plaintiff_capacity(CAPACITY_MINOR)
            p.prior_instrument_combo.setCurrentIndex(
                p.prior_instrument_combo.findData(PRIOR_INSTRUMENT_AGREEMENT)
            )
            p.prior_monthly_amount.setText("1500")
            p.proposed_monthly_amount.setText("2600")

        payload_before = draft_io.capture_draft(wizard, resume_page=schema.CLAIM_PAGE_NAMES_BY_CASE[case_type])
        doc_before = schema.validate_document(payload_before)
        wire_bytes = schema.to_json_bytes(doc_before)
        doc_after = schema.from_json_bytes(wire_bytes)
        assert doc_after == doc_before

        model_before = build_case_model(wizard)

        restored, _ = make_wizard()
        draft_io.apply_draft(restored, doc_after)
        payload_after = draft_io.capture_draft(restored, resume_page=schema.CLAIM_PAGE_NAMES_BY_CASE[case_type])
        assert payload_after == payload_before

        model_after = build_case_model(restored)
        assert model_after.all_claims() == model_before.all_claims()
        assert model_after.all_facts() == model_before.all_facts()
    finally:
        wizard.hide()
        wizard.deleteLater()
        if restored is not None:
            restored.hide()
            restored.deleteLater()
