"""Lossless draft/profile acceptance with synthetic records and stable IDs."""

import json
import pytest
from PySide6.QtWidgets import QFileDialog

from drafts import load_draft, save_draft, validate_document
from drafts.profiles import (
    COURT_NAME_LIMIT, PROFILE_LABEL_LIMIT, ProfileStore, add_agent_profile,
    add_court_profile, add_party_profile, load_profiles, save_profiles,
)
from drafts.schema import MAX_DOCUMENT_BYTES, PARTY_TEXT_LIMITS, to_json_bytes
from helpers import make_wizard, prepare_case
from models.constants import (
    AGENT_AUTHORITY_LIMIT, LOAN_GUARANTOR_TEXT_LIMITS,
    RENTAL_OBLIGATION_TEXT_LIMITS, STATUTORY_REP_TEXT_LIMITS,
)
from models.field_registry import LONG_TEXT_LIMIT, TEXT_LIMIT
from presenters.draft_presenter import DraftPresenter
from test_profiles import _RoundtripProtector, _sample_agent_record, _sample_party_record
from views import dialogs
from views.draft_io import apply_draft, capture_draft
from views.profile_dialog import ProfileManagerDialog


ASTRAL = "\U0001f642"


@pytest.mark.parametrize("case,record_kind,key,limit", [
    ("loan", "parties", "id_number", PARTY_TEXT_LIMITS["id_number"]),
    ("loan", "parties", "workplace", PARTY_TEXT_LIMITS["workplace"]),
    ("loan", "agent", "authority", AGENT_AUTHORITY_LIMIT),
    ("loan", "loan_guarantors", "guarantee_scope", LOAN_GUARANTOR_TEXT_LIMITS["guarantee_scope"]),
    ("rental", "rental_obligations", "scope", RENTAL_OBLIGATION_TEXT_LIMITS["scope"]),
    ("child_support", "statutory_representatives", "name", STATUTORY_REP_TEXT_LIMITS["name"]),
])
def test_schema_maximum_non_bmp_data_restores_without_truncation(qapp, isolated_home, tmp_path, case, record_kind, key, limit):
    wizard, _ = make_wizard()
    prepare_case(wizard, case)
    if record_kind == "loan_guarantors":
        wizard.loan_claim_page.restore_guarantor_rows([{"is_guarantor": True, "guarantee_scope": "Synthetic"}])
    elif record_kind == "rental_obligations":
        wizard.rental_claim_page.restore_obligation_rows([{"scope": "Synthetic"}])
    payload = capture_draft(wizard)
    if record_kind == "agent":
        payload["agent"] = _sample_agent_record()
        record = payload[record_kind]
    elif record_kind == "parties":
        record = payload[record_kind]["plaintiffs"][0]
    else:
        record = payload[record_kind][0]
    record[key] = ASTRAL * limit
    protector = _RoundtripProtector()
    path = tmp_path / "fictional.cfdraft"
    save_draft(path, validate_document(payload), protector=protector)
    original = path.read_bytes()
    restored, _ = make_wizard()
    restored.restart()
    apply_draft(restored, load_draft(path, protector=protector))
    observed = capture_draft(restored)
    assert observed[record_kind] == payload[record_kind]
    assert observed["parties"] == payload["parties"]
    assert path.read_bytes() == original


@pytest.mark.parametrize("key,value", [("gender", "UNKNOWN"), ("ethnicity", "UNKNOWN"), ("credit_code", "1" * 19)])
@pytest.mark.parametrize("mode", ["append", "replace"])
def test_unrepresentable_profile_party_rejected_before_identity_or_link_changes(qapp, isolated_home, tmp_path, key, value, mode, monkeypatch, dialog_recorder):
    wizard, _ = make_wizard()
    prepare_case(wizard, "loan")
    wizard.loan_claim_page.restore_guarantor_rows([{"is_guarantor": True, "guarantee_scope": "Synthetic scope"}])
    wizard.rental_claim_page.restore_obligation_rows([{"scope": "Synthetic obligation"}])
    wizard.export_page.set_preservation_data({"target_defendant_indices": [0]})
    before = capture_draft(wizard)
    old_rental = wizard.rental_claim_page.get_obligation_rows(for_draft=True)
    record = _sample_party_record()
    record[key] = value
    protector = _RoundtripProtector()
    path = tmp_path / "fictional.cfprofiles"
    save_profiles(add_party_profile(ProfileStore.empty(), record), path=path, protector=protector)
    original = path.read_bytes()
    manager = ProfileManagerDialog(wizard, wizard, profiles_path=path, protector=protector)
    target = {"mode": mode, "kind": 1}
    if mode == "replace":
        target["index"] = 0
    manager.party_target_combo.setCurrentIndex(manager.party_target_combo.findData(target))
    monkeypatch.setattr(dialogs, "confirm", lambda *a, **kw: pytest.fail("invalid record must fail before replacement approval"))
    assert not manager.apply_selected_party(notify=True)
    assert capture_draft(wizard) == before
    assert wizard.rental_claim_page.get_obligation_rows(for_draft=True) == old_rental
    assert path.read_bytes() == original
    message = next(call["args"][2] for call in dialog_recorder if call["kind"] == "warning")
    assert "无法无损填入" in message and value not in message


def test_stale_profile_target_index_never_overwrites_different_party(qapp, isolated_home, tmp_path):
    wizard, _ = make_wizard()
    prepare_case(wizard, "loan")
    protector = _RoundtripProtector()
    path = tmp_path / "fictional.cfprofiles"
    store = add_party_profile(ProfileStore.empty(), _sample_party_record())
    save_profiles(store, path=path, protector=protector)
    manager = ProfileManagerDialog(wizard, wizard, profiles_path=path, protector=protector)
    target = {"mode": "replace", "kind": 1, "index": 0}
    manager.party_target_combo.setCurrentIndex(manager.party_target_combo.findData(target))
    page = wizard.party_page
    old_id = page.defendant_widgets[0]["party_id"]
    page.remove_party_ui(1, 0)
    page.add_party_ui(1)
    page.defendant_widgets[0]["name"].setText("Synthetic different party")
    assert page.defendant_widgets[0]["party_id"] != old_id
    before = capture_draft(wizard)
    assert not manager.apply_selected_party()
    assert capture_draft(wizard) == before


def test_valid_profile_party_agent_court_unicode_roundtrip(qapp, isolated_home, tmp_path):
    wizard, _ = make_wizard()
    prepare_case(wizard, "loan")
    protector = _RoundtripProtector()
    path = tmp_path / "fictional.cfprofiles"
    party = _sample_party_record()
    party["id_number"] = ASTRAL * PARTY_TEXT_LIMITS["id_number"]
    agent = _sample_agent_record()
    agent["authority"] = ASTRAL * AGENT_AUTHORITY_LIMIT
    court = ASTRAL * COURT_NAME_LIMIT
    store = add_party_profile(ProfileStore.empty(), party, label=ASTRAL * PROFILE_LABEL_LIMIT)
    store = add_agent_profile(store, agent)
    store = add_court_profile(store, court)
    save_profiles(store, path=path, protector=protector)
    original = path.read_bytes()
    manager = ProfileManagerDialog(wizard, wizard, profiles_path=path, protector=protector)
    manager.party_target_combo.setCurrentIndex(manager.party_target_combo.findData({"mode": "append", "kind": 1}))
    assert manager.apply_selected_party()
    assert wizard.party_page.get_party_data()["defendants"][-1] == party
    assert manager.apply_selected_agent()
    assert wizard.party_page.get_agent_data() == agent
    assert manager.apply_selected_court()
    assert wizard.loan_claim_page.court_name.text() == court
    assert path.read_bytes() == original


@pytest.mark.parametrize("kind", ["party-gender", "party-ethnicity", "representative-gender", "multiline-nbsp", "multiline-separator", "preservation-multiline"])
def test_schema_valid_unrepresentable_draft_cannot_replace_live_session(qapp, isolated_home, tmp_path, kind, monkeypatch, dialog_recorder):
    live, presenter = make_wizard()
    prepare_case(live, "loan")
    before = capture_draft(live)
    candidate, _ = make_wizard()
    prepare_case(candidate, "child_support" if kind.startswith("representative") else "loan")
    payload = capture_draft(candidate)
    if kind == "party-gender":
        payload["parties"]["plaintiffs"][0]["gender"] = "UNKNOWN"
    elif kind == "party-ethnicity":
        payload["parties"]["plaintiffs"][0]["ethnicity"] = "UNKNOWN"
    elif kind == "representative-gender":
        payload["statutory_representatives"][0]["gender"] = "UNKNOWN"
    elif kind == "preservation-multiline":
        payload["preservation"]["urgency_facts"] = "Synthetic A\u2029B"
    else:
        payload["fields"]["loan_extra_facts"] = "Synthetic A" + ("\u00a0" if kind.endswith("nbsp") else "\u2028") + "B"
    protector = _RoundtripProtector()
    path = tmp_path / "fictional.cfdraft"
    save_draft(path, validate_document(payload), protector=protector)
    original = path.read_bytes()
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a, **kw: (str(path), ""))
    monkeypatch.setattr(dialogs, "unsaved_choice", lambda *a: pytest.fail("unrepresentable candidate must fail before asking to replace live work"))
    drafts = DraftPresenter(live, presenter, protector=protector)
    assert not drafts.open_draft()
    assert drafts.wizard is live is presenter.view
    assert capture_draft(live) == before
    assert path.read_bytes() == original
    message = next(call["args"][2] for call in dialog_recorder if call["kind"] == "warning")
    assert "无法无损填入" in message and "UNKNOWN" not in message


def test_plain_multiline_lf_and_incomplete_date_restore_without_legal_reinterpretation(qapp, isolated_home):
    wizard, _ = make_wizard()
    prepare_case(wizard, "loan")
    payload = capture_draft(wizard, "loan_claim")
    payload["fields"]["loan_extra_facts"] = "Synthetic line one\nSynthetic line two\n"
    payload["fields"]["loan_date"] = "2027-02-30"
    restored, _ = make_wizard()
    restored.restart()
    apply_draft(restored, validate_document(payload))
    assert capture_draft(restored)["fields"] == payload["fields"]


@pytest.mark.parametrize("case,field", [("rental", "r_prepaid_period"), ("child_support", "cs_prior_case_no"), ("child_support", "cs_increase_effective_date")])
def test_previously_narrow_ui_caps_now_restore_schema_supported_text(qapp, isolated_home, case, field):
    wizard, _ = make_wizard()
    prepare_case(wizard, case)
    payload = capture_draft(wizard)
    payload["fields"][field] = ASTRAL * TEXT_LIMIT
    restored, _ = make_wizard()
    restored.restart()
    apply_draft(restored, validate_document(payload))
    assert capture_draft(restored)["fields"][field] == payload["fields"][field]


def populate_aggregate_at_limit(wizard):
    """Fill all 60 party cards + 50 evidence rows, exactly 512 KiB of JSON."""
    party_page = wizard.party_page
    for kind in range(3):
        cards = party_page.party_widgets(kind)
        while len(cards) < 20:
            party_page.add_party_ui(kind)
        for i, card in enumerate(cards):
            prefix = f"P{kind}-{i:02}-"
            card["name"].setText(prefix + ASTRAL * (PARTY_TEXT_LIMITS["name"] - len(prefix)))
            card["addr"].setText(ASTRAL * PARTY_TEXT_LIMITS["address"])
    evidence = wizard.evidence_page
    evidence.clear_all_rows()
    for i in range(50):
        prefix = f"E{i:02}-"
        evidence.add_row(prefix + ASTRAL * (500 - len(prefix)), ASTRAL * 1000, auto_edit=False)
    claim = wizard.loan_claim_page
    claim.extra_facts.clear()
    claim.extra_claims.clear()
    payload = validate_document(capture_draft(wizard)).to_payload()
    base = len(json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8"))
    room = MAX_DOCUMENT_BYTES - base
    assert 0 < room < LONG_TEXT_LIMIT * 8
    for edit in (claim.extra_facts, claim.extra_claims):
        count = min(room // 4, LONG_TEXT_LIMIT)
        room -= count * 4
        ascii_count = min(room, LONG_TEXT_LIMIT - count) if room < 4 else 0
        edit.setPlainText(ASTRAL * count + "x" * ascii_count)
        room -= ascii_count
    assert room == 0
    exact = validate_document(capture_draft(wizard))
    assert len(to_json_bytes(exact)) == MAX_DOCUMENT_BYTES
    return exact


def test_aggregate_draft_limit_preserves_existing_file_and_widgets(qapp, isolated_home, tmp_path, monkeypatch, dialog_recorder):
    wizard, presenter = make_wizard()
    prepare_case(wizard, "loan")
    populate_aggregate_at_limit(wizard)
    path = tmp_path / "fictional-max.cfdraft"
    protector = _RoundtripProtector()
    drafts = DraftPresenter(wizard, presenter, protector=protector)
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **kw: (str(path), ""))
    assert drafts.save_draft()
    original = path.read_bytes()
    assert len(to_json_bytes(load_draft(path, protector=protector))) == MAX_DOCUMENT_BYTES
    # Push only one byte over the aggregate limit; every individual field is
    # still inside its own schema cap. No destructive clipping or overwrite.
    wizard.party_page.plaintiff_widgets[0]["workplace"].setText("x")
    before = capture_draft(wizard)
    payload = validate_document(before).to_payload()
    assert len(json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")) == MAX_DOCUMENT_BYTES + 1
    assert not drafts.save_draft()
    assert capture_draft(wizard) == before
    assert path.read_bytes() == original
    assert any("512 KiB" in call["args"][2] for call in dialog_recorder if call["kind"] == "warning")
