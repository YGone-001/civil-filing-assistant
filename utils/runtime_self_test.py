# File: utils/runtime_self_test.py
# Purpose: Packaged-only self-test for draft storage and labour state switching.
# Encoding: UTF-8
"""Run deterministic checks from inside the packaged application.

The Windows UI smoke script can drive ordinary wizard flows through UI
Automation, but native file dialogs and Qt combo popups are unreliable in that
harness. This module provides a hidden ``--self-test`` entry point that still
uses the real wizard, draft capture/restore, DPAPI storage and labour
classification code, then writes a small JSON result for the smoke script.

It is dev/test-only: ``main.py`` calls it only when the hidden flag is present.
"""

import json
import os

from PySide6.QtWidgets import QApplication

from drafts import SCHEMA_VERSION, load_draft, save_draft, validate_document
from utils.child_support_security import ENFORCEMENT_DIVORCE_AGREEMENT
from utils.labor_security import LABOR_PROCEDURES, PROCEDURE_LABELS
from views.draft_io import apply_draft, capture_draft
from views.main_window import LawsuitWizard


def _draft_roundtrip(path):
    """Save a demo partial-repayment case, reload it and verify key inputs."""
    wizard = LawsuitWizard(demo_mode=True, demo_loan_repayment=True)
    wizard.case_selection_page.case_combo.setCurrentIndex(0)  # loan
    wizard.fill_template_data(notify=False)

    document = validate_document(capture_draft(wizard))
    save_draft(path, document)
    loaded = load_draft(path)

    restored = LawsuitWizard()
    restored.restart()
    apply_draft(restored, loaded)
    page = restored.loan_claim_page

    return {
        "ok": (
            restored.field("principal") == "50000"
            and restored.field("remaining_principal") == "35000"
            and page.get_has_repayment() is True
            and len(page.get_repayment_rows()) == 2
        ),
        "remaining_principal": restored.field("remaining_principal"),
        "repayment_rows": len(page.get_repayment_rows()),
    }


def _labour_states():
    """Select every labour procedure state and verify the page reports it."""
    wizard = LawsuitWizard(demo_mode=True, demo_labor_status="non_final_award")
    wizard.case_selection_page.case_combo.setCurrentIndex(3)  # labour
    wizard.fill_template_data(notify=False)
    page = wizard.labor_claim_page

    seen = []
    for state in LABOR_PROCEDURES:
        index = page.procedure_combo.findData(state)
        if index < 0:
            return {"ok": False, "states": seen, "error": "missing_state"}
        page.procedure_combo.setCurrentIndex(index)
        QApplication.processEvents()
        if (
            page.get_labor_procedure() != state
            or page.procedure_combo.currentText() != PROCEDURE_LABELS[state]
        ):
            return {"ok": False, "states": seen, "error": "state_mismatch"}
        seen.append(state)

    return {
        "ok": len(seen) == len(LABOR_PROCEDURES),
        "states": seen,
        "state_count": len(seen),
    }


def _child_support_v12_roundtrip(path):
    """Save a fictional child-support v12 draft, reload it and verify route replay."""
    from utils.child_support_security import CAPACITY_MINOR, CLAIM_MODE_ARREARS

    wizard = LawsuitWizard()
    wizard.restart()
    wizard.next()  # Welcome -> CaseSelection
    index = wizard.case_selection_page.case_combo.findData("child_support")
    if index < 0:
        return {"ok": False, "error": "missing_child_support_case"}
    wizard.case_selection_page.case_combo.setCurrentIndex(index)
    wizard.next()  # CaseSelection -> Party

    party_page = wizard.party_page
    p0 = party_page.plaintiff_widgets[0]
    p0["name"].setText("张小宝（自检未成年原告）")
    p0["birth"].setText("2019-06-01")
    p0["id"].setText("示例证件号-自检原告")
    d0 = party_page.defendant_widgets[0]
    d0["name"].setText("张某乙（自检被告）")
    d0["id"].setText("示例证件号-自检被告")
    wizard.next()  # Party -> ChildSupportClaim

    page = wizard.child_support_claim_page
    page.set_claim_mode(CLAIM_MODE_ARREARS)
    page.set_plaintiff_capacity(CAPACITY_MINOR)
    page.divorce_reg_yes.setChecked(True)
    page.divorce_reg_date.setText("2024-06-18")
    page.agreement_date.setText("2024-06-18")
    basis_index = page.enforcement_basis_combo.findData(ENFORCEMENT_DIVORCE_AGREEMENT)
    page.enforcement_basis_combo.setCurrentIndex(basis_index)
    page.set_statutory_rep_data([
        {
            "name": "李某甲（自检法定代理人）",
            "relation": "母亲",
            "qualification_basis": "离婚协议约定由李某甲直接抚养",
            "id_number": "示例证件号-自检法定代理人",
            "phone": "13700000001",
            "address": "北京市示例区示例路1号",
            "service_address_source": "party_confirmed",
            "confirmed": True,
        }
    ])
    page.agreed_payment_rule.setPlainText("被告每月20日前支付抚养费人民币2000元，至子女年满18周岁止。")
    page.arrears_period.setText("2025年1月至2025年12月")
    page.set_payment_rows([
        {"date": "2025-02-10", "amount": "2000", "method": "银行转账", "note": "第一笔实付"},
        {"date": "2025-04-10", "amount": "2000", "method": "微信转账", "note": "第二笔实付"},
    ])
    page.confirmed_balance.setText("20000")
    page.court_name.setText("北京市朝阳区人民法院")
    QApplication.processEvents()

    document = validate_document(capture_draft(wizard))
    save_draft(path, document)
    loaded = load_draft(path)

    restored = LawsuitWizard()
    restored.restart()
    apply_draft(restored, loaded)
    QApplication.processEvents()

    restored_page = restored.child_support_claim_page
    reps = restored_page.get_statutory_rep_data()
    rows = restored_page.get_payment_rows()
    on_claim_page = restored.currentId() == restored.PAGE_CHILD_SUPPORT_CLAIM
    next_is_evidence = restored.nextId() == restored.PAGE_EVIDENCE
    restored.next()
    QApplication.processEvents()
    route_to_evidence_ok = (
        on_claim_page
        and next_is_evidence
        and restored.currentId() == restored.PAGE_EVIDENCE
    )
    rep_confirmed = bool(
        reps and reps[0].get("name") == "李某甲（自检法定代理人）" and reps[0].get("confirmed")
    )

    return {
        "ok": (
            loaded.schema_version == SCHEMA_VERSION
            and restored.field("cs_confirmed_balance") == "20000"
            and len(rows) == 2
            and rep_confirmed
            and route_to_evidence_ok
        ),
        "schema_version": loaded.schema_version,
        "payment_rows": len(rows),
        "statutory_rep_confirmed": rep_confirmed,
        "route_to_evidence_ok": route_to_evidence_ok,
    }


def run_packaged_self_test(output_path):
    """Run the packaged checks and write a JSON result; return a process code."""
    results = {}
    try:
        results["draft"] = _draft_roundtrip(
            os.path.join(os.path.dirname(output_path), "self-test.cfdraft")
        )
    except Exception as exc:  # noqa: BLE001 - result must be reported, not raised
        results["draft"] = {"ok": False, "error": type(exc).__name__}

    try:
        results["labour"] = _labour_states()
    except Exception as exc:  # noqa: BLE001
        results["labour"] = {"ok": False, "error": type(exc).__name__}

    try:
        results["child_support"] = _child_support_v12_roundtrip(
            os.path.join(os.path.dirname(output_path), "self-test-child-support.cfdraft")
        )
    except Exception as exc:  # noqa: BLE001
        results["child_support"] = {"ok": False, "error": type(exc).__name__}

    results["ok"] = bool(
        results["draft"].get("ok")
        and results["labour"].get("ok")
        and results["child_support"].get("ok")
    )
    with open(output_path, "w", encoding="utf-8") as handle:
        json.dump(results, handle, ensure_ascii=False, sort_keys=True)
    return 0 if results["ok"] else 1
