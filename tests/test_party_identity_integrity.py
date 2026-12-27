"""Party identity and address-source integrity across edit, draft and profile."""

import pytest
from docx import Document
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QFileDialog

from drafts import save_draft, validate_document
from drafts.profiles import ProfileStore, add_party_profile, save_profiles
from helpers import make_wizard, prepare_case
from presenters.draft_presenter import DraftPresenter
from presenters.model_builder import build_case_model
from test_profiles import _RoundtripProtector, _sample_party_record
from utils.doc_generator import DocumentGenerator
from views.draft_io import apply_draft, capture_draft
from views.profile_dialog import ProfileManagerDialog


@pytest.mark.parametrize("kind,source_key", [(0, "party_confirmed"), (1, "third_party_lead")])
def test_user_address_change_requires_new_source(qapp, tmp_path, isolated_home, kind, source_key):
    wizard, _ = make_wizard()
    prepare_case(wizard, "loan")
    card = wizard.party_page.party_widgets(kind)[0]
    card["addr"].setText("Synthetic old address")
    source = card["service_address_source"]
    source.setCurrentIndex(source.findData(source_key))

    # Valid saved source stays attached to the unchanged restored address.
    restored, _ = make_wizard()
    restored.restart()
    apply_draft(restored, validate_document(capture_draft(wizard)))
    saved_card = restored.party_page.party_widgets(kind)[0]
    assert saved_card["addr"].text() == "Synthetic old address"
    assert saved_card["service_address_source"].currentData() == source_key

    for i, new_address in enumerate(("Synthetic new address", "")):
        source.setCurrentIndex(source.findData(source_key))
        card["addr"].selectAll()
        if new_address:
            QTest.keyClicks(card["addr"], new_address)
        else:
            QTest.keyClick(card["addr"], Qt.Key.Key_Backspace)
        assert card["addr"].text() == new_address
        assert source.currentData() == "unconfirmed"
        output = tmp_path / f"address-{i}.docx"
        DocumentGenerator().export_address_form(build_case_model(wizard), str(output))
        table = Document(str(output)).tables[kind]
        assert table.rows[4].cells[1].text == new_address
        assert table.rows[5].cells[1].text == "未确认"


def test_profile_restores_valid_source_without_edit_invalidation(qapp, isolated_home, tmp_path):
    wizard, _ = make_wizard()
    prepare_case(wizard, "loan")
    record = _sample_party_record()
    path = tmp_path / "fictional.cfprofiles"
    protector = _RoundtripProtector()
    save_profiles(add_party_profile(ProfileStore.empty(), record), path=path, protector=protector)
    dialog = ProfileManagerDialog(wizard, wizard, profiles_path=path, protector=protector)
    dialog.party_list.setCurrentRow(0)
    for kind in (0, 1):
        target = dialog.party_target_combo.findData({"mode": "replace", "kind": kind, "index": 0})
        assert target >= 0
        dialog.party_target_combo.setCurrentIndex(target)
        assert dialog.apply_selected_party()
        card = wizard.party_page.party_widgets(kind)[0]
        assert card["addr"].text() == record["address"]
        assert card["service_address_source"].currentData() == "party_confirmed"


def test_overlong_legacy_credit_code_blocks_draft_replacement(qapp, tmp_path, isolated_home, monkeypatch, dialog_recorder):
    wizard, presenter = make_wizard()
    prepare_case(wizard, "loan")
    before = capture_draft(wizard)
    payload = capture_draft(wizard)
    payload["parties"]["defendants"][0].update(
        is_company=True, credit_code="1234567890123456789",
    )
    protector = _RoundtripProtector()
    path = tmp_path / "fictional-legacy.cfdraft"
    save_draft(path, validate_document(payload), protector=protector)
    original = path.read_bytes()
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a, **kw: (str(path), ""))
    drafts = DraftPresenter(wizard, presenter, protector=protector)
    assert not drafts.open_draft()
    assert drafts.wizard is wizard
    assert capture_draft(wizard) == before
    assert path.read_bytes() == original
    assert any("无法无损填入" in call["args"][2] for call in dialog_recorder if call["kind"] == "warning")


@pytest.mark.parametrize("mode", ["replace", "append"])
def test_overlong_profile_credit_code_is_rejected_before_changes(qapp, tmp_path, isolated_home, mode, dialog_recorder):
    wizard, _ = make_wizard()
    prepare_case(wizard, "loan")
    wizard.loan_claim_page.restore_guarantor_rows([{"is_guarantor": True}])
    wizard.rental_claim_page.restore_obligation_rows([{"scope": "Synthetic scope"}])
    wizard.export_page.set_preservation_data({"target_defendant_indices": [0]})
    before = capture_draft(wizard)
    rental_before = wizard.rental_claim_page.get_obligation_rows(for_draft=True)
    record = _sample_party_record(is_company=True)
    record["credit_code"] = "1234567890123456789"
    protector = _RoundtripProtector()
    path = tmp_path / "fictional-legacy.cfprofiles"
    save_profiles(add_party_profile(ProfileStore.empty(), record), path=path, protector=protector)
    original = path.read_bytes()
    dialog = ProfileManagerDialog(wizard, wizard, profiles_path=path, protector=protector)
    dialog.party_list.setCurrentRow(0)
    target_data = {"mode": mode, "kind": 1}
    if mode == "replace":
        target_data["index"] = 0
    target = dialog.party_target_combo.findData(target_data)
    assert target >= 0
    dialog.party_target_combo.setCurrentIndex(target)
    assert not dialog.apply_selected_party(notify=True)
    assert capture_draft(wizard) == before
    assert wizard.rental_claim_page.get_obligation_rows(for_draft=True) == rental_before
    assert path.read_bytes() == original
    assert any("无法无损填入" in call["args"][2] for call in dialog_recorder if call["kind"] == "warning")
