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

from drafts import load_draft, save_draft, validate_document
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

    results["ok"] = bool(
        results["draft"].get("ok") and results["labour"].get("ok")
    )
    with open(output_path, "w", encoding="utf-8") as handle:
        json.dump(results, handle, ensure_ascii=False, sort_keys=True)
    return 0 if results["ok"] else 1
