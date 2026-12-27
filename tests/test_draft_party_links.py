"""Fictional draft identities, encrypted save-as and relationship validation."""

from copy import deepcopy

import pytest

from drafts import load_draft, save_draft, schema
from drafts.errors import DraftValidationError
from helpers import make_wizard, prepare_case
from presenters.case_checks import case_notice
from presenters.model_builder import build_export_snapshot
from views.draft_io import apply_draft, capture_draft, claim_page


def _prepare(case_type):
    wizard, _ = make_wizard()
    prepare_case(wizard, case_type, defendants=[
        {"name": "同名被告（虚构）", "address": f"示例地址{tag}"} for tag in "甲乙"
    ])
    wizard.party_page.add_party_ui(2)
    wizard.party_page.third_party_widgets[0]["name"].setText("第三人（虚构）")
    if case_type == "loan":
        wizard.loan_claim_page.restore_guarantor_rows([
            {}, {"is_guarantor": True, "guarantee_scope": "乙的虚构保证范围"},
        ])
    if case_type == "rental":
        wizard.rental_claim_page.restore_obligation_rows([
            {"scope": "甲的虚构范围"}, {"scope": "乙的虚构范围"},
        ])
    wizard.export_page.set_preservation_data({"target_defendant_indices": [1]})
    return wizard


def _as_v19(payload):
    old = deepcopy(payload)
    old["schema_version"] = 19
    for side in old["parties"].values():
        for record in side:
            record.pop("party_id")
    for key in ("loan_guarantors", "rental_obligations"):
        for row in old[key]:
            row.pop("defendant_id")
    for rep in old["statutory_representatives"]:
        rep.pop("plaintiff_ids")
        rep["plaintiff_indices"] = [0]
    old["preservation"].pop("target_defendant_ids")
    old["preservation"]["target_defendant_indices"] = [1]
    return old


@pytest.mark.parametrize("case_type,rows", [
    ("loan", "loan_guarantors"), ("rental", "rental_obligations"),
])
@pytest.mark.parametrize("legacy", [True, False])
def test_ids_survive_reordering_and_encrypted_save_as(qapp, tmp_path, case_type, rows, legacy):
    wizard = _prepare(case_type)
    original = capture_draft(wizard, "party")
    assert capture_draft(wizard, "party") == original
    data = _as_v19(original) if legacy else original
    untouched = deepcopy(data)
    linked = schema.validate_document(data).to_payload()
    assert data == untouched
    assert linked["schema_version"] == 20
    ids = [p["party_id"] for side in linked["parties"].values() for p in side]
    assert len(ids) == len(set(ids)) == 4
    chosen = linked["parties"]["defendants"][1]["party_id"]
    assert linked["preservation"]["target_defendant_ids"] == [chosen]
    assert linked[rows][1]["defendant_id"] == chosen
    # Change only the party order. The associated records keep their original order.
    linked["parties"]["defendants"].reverse()
    for label in ("首次保存", "另存"):
        path = tmp_path / f"{label}.cfdraft"
        doc = schema.validate_document(linked)
        save_draft(str(path), doc)
        assert chosen.encode() not in path.read_bytes()
        stored = load_draft(str(path))
        assert stored == doc
        assert stored.preservation["target_defendant_indices"] == [0]
        assert stored.defendants[0]["address"] == "示例地址乙"
        restored, _ = make_wizard()
        restored.restart()
        apply_draft(restored, stored)
        linked = capture_draft(restored, "party")
        assert linked["parties"] == stored.to_payload()["parties"]
        assert linked[rows][0]["defendant_id"] == chosen
        assert linked["preservation"]["target_defendant_ids"] == [chosen]
        assert "party_id" not in restored.party_page.get_party_data()["defendants"][0]
        if case_type == "loan":
            assert linked[rows][0]["guarantee_scope"] == "乙的虚构保证范围"
            assert not linked[rows][1]["is_guarantor"]
        else:
            assert [row["scope"] for row in linked[rows]] == ["乙的虚构范围", "甲的虚构范围"]
    restored.party_page.remove_party_ui(1, 0)
    restored.party_page.add_party_ui(1)
    restored.party_page.defendant_widgets[-1]["name"].setText("同名被告（虚构）")
    final = capture_draft(restored, "party")
    assert final["preservation"]["target_defendant_ids"] == []
    assert final["parties"]["defendants"][1]["party_id"] not in ids
    assert chosen not in str(final)


def test_independent_cases_never_match_on_name_or_profile_data(qapp):
    a, b = (capture_draft(_prepare("loan"), "party") for _ in range(2))
    assert {p["party_id"] for side in a["parties"].values() for p in side}.isdisjoint(
        p["party_id"] for side in b["parties"].values() for p in side
    )
    b["preservation"] = a["preservation"]
    with pytest.raises(DraftValidationError):
        schema.validate_document(b)


@pytest.mark.parametrize("case_type,key", [("loan", "loan_guarantors"), ("rental", "rental_obligations")])
def test_malformed_duplicate_missing_and_wrong_side_links_are_rejected(qapp, case_type, key):
    payload = capture_draft(_prepare(case_type), "party")
    plaintiff = payload["parties"]["plaintiffs"][0]["party_id"]
    defendant = payload["parties"]["defendants"][0]["party_id"]
    for invalid in (None, True, [], "虚构错误标识", plaintiff, defendant):
        bad = deepcopy(payload)
        bad["parties"]["third_parties"][0]["party_id"] = invalid
        with pytest.raises(DraftValidationError) as error:
            schema.validate_document(bad)
        assert "虚构错误标识" not in str(error.value)
        bad = deepcopy(payload)
        bad[key][1]["defendant_id"] = invalid
        with pytest.raises(DraftValidationError):
            schema.validate_document(bad)
    for key_to_drop in ("party_id", "defendant_id"):
        bad = deepcopy(payload)
        target = bad[key][0] if key_to_drop == "defendant_id" else bad["parties"]["defendants"][0]
        del target[key_to_drop]
        with pytest.raises(DraftValidationError):
            schema.validate_document(bad)
    for invalid in ([plaintiff], [defendant, defendant], [False], [[]], "bad"):
        bad = deepcopy(payload)
        bad["preservation"]["target_defendant_ids"] = invalid
        with pytest.raises(DraftValidationError):
            schema.validate_document(bad)
    old = _as_v19(payload)
    for invalid in ([True], [1, 1], [2], [-1]):
        old["preservation"]["target_defendant_indices"] = invalid
        with pytest.raises(DraftValidationError):
            schema.validate_document(old)


def test_representative_cannot_inherit_new_children_or_confirm_partial_legacy_binding(qapp):
    wizard = _prepare("child_support")
    page = wizard.child_support_claim_page
    before = capture_draft(wizard, "party")
    old_id = before["parties"]["plaintiffs"][0]["party_id"]
    assert before["statutory_representatives"][0]["plaintiff_ids"] == [old_id]
    wizard.party_page.add_party_ui(0)
    assert not page.rep_confirmed.isChecked()
    partial = capture_draft(wizard, "party")
    assert partial["statutory_representatives"][0]["plaintiff_ids"] == [old_id]
    partial["statutory_representatives"][0]["confirmed"] = True
    with pytest.raises(DraftValidationError):
        schema.validate_document(partial)
    migrated = schema.validate_document(_as_v19(partial))
    assert not migrated.statutory_representatives[0]["confirmed"]
    assert migrated.statutory_representatives[0]["name"] == page.rep_name.text()
    page.rep_confirmed.setChecked(True)
    wizard.party_page.plaintiff_widgets.reverse()
    payload = capture_draft(wizard, "party")
    rep = payload["statutory_representatives"][0]
    assert rep["confirmed"] and rep["plaintiff_ids"] == [
        row["party_id"] for row in payload["parties"]["plaintiffs"]
    ]
    rep["plaintiff_ids"] = [payload["parties"]["defendants"][0]["party_id"]]
    with pytest.raises(DraftValidationError):
        schema.validate_document(payload)
    wizard.party_page.remove_party_ui(0, 1)
    wizard.party_page.remove_party_ui(0, 0)
    assert not page.rep_confirmed.isChecked()
    pending = schema.validate_document(capture_draft(wizard, "party"))
    assert pending.statutory_representatives[0]["plaintiff_indices"] == []


@pytest.mark.parametrize("case_type,flag,setter", [
    ("loan", "loan_guarantor_mode", "set_guarantor_mode"),
    ("loan", "loan_disbursement_mode", "set_disbursement_mode"),
    ("rental", "rental_role", "set_rental_role"),
    ("contract", "contract_role", "set_contract_role"),
    ("child_support", "cs_claim_mode", "set_claim_mode"),
    ("child_support", "cs_plaintiff_capacity", "set_plaintiff_capacity"),
])
def test_unset_choice_cannot_inherit_rendering_default_after_restore(
    qapp, dialog_recorder, case_type, flag, setter,
):
    wizard, direct = make_wizard()
    prepare_case(wizard, case_type)
    page = claim_page(wizard, case_type)
    getattr(page, setter)(None)
    assert not page.isComplete()
    reason = page.evaluate_current().reason
    assert reason
    assert direct.attempt_finish() == direct.FINISH_VALIDATION_FAILED
    assert reason in dialog_recorder[-1]["args"][2]
    payload = capture_draft(wizard, "export")
    assert payload["factual_flags"][flag] is None
    restored, presenter = make_wizard()
    restored.restart()
    apply_draft(restored, schema.validate_document(payload))
    assert claim_page(restored, case_type).evaluate_current().reason == reason
    model, choices = build_export_snapshot(restored)
    assert choices[flag] is None
    assert capture_draft(restored, "party")["factual_flags"][flag] is None
    notice = case_notice(case_type, model, choices)
    assert notice and notice.blocking and notice.message == reason
    assert presenter.attempt_finish() == presenter.FINISH_VALIDATION_FAILED
    assert reason in dialog_recorder[-1]["args"][2]
