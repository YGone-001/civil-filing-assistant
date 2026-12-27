# File: tests/test_profiles.py
# Purpose: Storage, security, and Qt UI integration tests for local DPAPI profiles.
# Encoding: UTF-8
"""Comprehensive tests for local DPAPI-encrypted reusable profiles.

All party, agent, and court data here is deliberately fictional.
"""

import ast
import json
import os
from pathlib import Path
import struct

from PySide6.QtWidgets import QApplication, QScrollArea
import pytest

from drafts.errors import (
    DraftFileTooLargeError,
    DraftFormatError,
    DraftStorageError,
    DraftValidationError,
    ProtectionFailed,
)
from drafts.profiles import (
    MAX_AGENT_PROFILES,
    MAX_COURT_PROFILES,
    MAX_PARTY_PROFILES,
    MAX_PROFILE_FILE_BYTES,
    MAX_PROFILE_PLAINTEXT_BYTES,
    PROFILES_ENV_VAR,
    PROFILE_ENVELOPE_VERSION,
    PROFILE_HEADER_SIZE,
    PROFILE_MAGIC,
    PROFILE_SCHEMA_VERSION,
    ProfileStore,
    add_agent_profile,
    add_court_profile,
    add_party_profile,
    build_profile_envelope,
    default_profiles_path,
    delete_all_profiles,
    load_profiles,
    parse_profile_envelope,
    profiles_from_json_bytes,
    profiles_to_json_bytes,
    remove_profile,
    save_profiles,
    validate_profiles,
)
from drafts.schema import PARTY_KEYS, SCHEMA_VERSION
from drafts.storage import save_draft_file
from helpers import (
    fill_case_facts,
    make_wizard,
    prepare_case,
    select_case,
)
from presenters.model_builder import build_case_model
from views import dialogs
from views.draft_io import has_meaningful_session
from views.profile_dialog import ProfileManagerDialog


REPO_ROOT = Path(__file__).resolve().parents[1]


class _RoundtripProtector:
    """Deterministic prefix protector for storage/tamper unit tests."""

    _TAG = b"MOCKDPAPI:"

    def protect(self, data: bytes) -> bytes:
        return self._TAG + bytes(data)

    def unprotect(self, data: bytes) -> bytes:
        blob = bytes(data)
        if not blob.startswith(self._TAG):
            raise ProtectionFailed("模拟密钥校验失败。")
        return blob[len(self._TAG):]


def _sample_party_record(*, is_company=False, name="测试当事人甲（虚构）"):
    record = {key: "" for key in PARTY_KEYS}
    record["name"] = name
    record["is_company"] = is_company
    record["address"] = "示例省示例市示例区测试路100号"
    record["phone"] = "13800001111"
    record["service_address_source"] = "party_confirmed"
    if is_company:
        record["credit_code"] = "91000000000000001X"
        record["legal_representative"] = "测试法人代表（虚构）"
    else:
        record["id_number"] = "示例证件号-TEST-001"
        record["gender"] = "女"
        record["birth_date"] = "1991-05-06"
        record["ethnicity"] = "其他"
        record["ethnicity_other"] = "示例民族"
        record["occupation"] = "测试职工"
    return record


def _sample_agent_record():
    return {
        "name": "测试代理人（虚构）",
        "type": "律师",
        "org": "示例律师事务所",
        "phone": "13900002222",
        "authority": "特别授权（代为起诉、调解、接收法律文书）",
    }


def test_profiles_module_has_no_qt_or_ui_or_docx_imports():
    path = REPO_ROOT / "drafts" / "profiles.py"
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    forbidden = {"PySide6", "views", "presenters", "docx"}
    violations = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.split(".", 1)[0] in forbidden:
                    violations.append(alias.name)
        elif isinstance(node, ast.ImportFrom) and node.module:
            if node.module.split(".", 1)[0] in forbidden:
                violations.append(node.module)
    assert violations == []


def test_default_profiles_path_respects_env_override(tmp_path, monkeypatch):
    monkeypatch.delenv(PROFILES_ENV_VAR, raising=False)
    default = default_profiles_path()
    assert default.name == "profiles.cfprofiles"
    assert default.parent.name == ".civil_filing_assistant"

    custom = tmp_path / "nested" / "custom.cfprofiles"
    monkeypatch.setenv(PROFILES_ENV_VAR, str(custom))
    assert default_profiles_path() == custom


def test_profile_store_roundtrip_mock_and_real_dpapi(tmp_path):
    store = ProfileStore.empty()
    store = add_party_profile(store, _sample_party_record(), label="常驻个人原告")
    store = add_party_profile(
        store,
        _sample_party_record(is_company=True, name="测试甲有限公司（虚构）"),
    )
    store = add_agent_profile(store, _sample_agent_record(), label="常驻代理律师")
    store = add_court_profile(store, "北京市测试区人民法院（虚构）")

    mock_path = tmp_path / "mock.cfprofiles"
    assert load_profiles(mock_path, protector=_RoundtripProtector()).is_empty()

    save_profiles(store, path=mock_path, protector=_RoundtripProtector())
    raw = mock_path.read_bytes()
    assert raw[:8] == PROFILE_MAGIC
    loaded_mock = load_profiles(mock_path, protector=_RoundtripProtector())
    assert loaded_mock == store

    dpapi_path = tmp_path / "real_dpapi.cfprofiles"
    save_profiles(store, path=dpapi_path)
    dpapi_raw = dpapi_path.read_bytes()
    assert dpapi_raw[:8] == PROFILE_MAGIC
    assert "北京市测试区人民法院".encode("utf-8") not in dpapi_raw
    loaded_dpapi = load_profiles(dpapi_path)
    assert loaded_dpapi == store


def test_profile_envelope_and_json_security_rejections(tmp_path):
    protector = _RoundtripProtector()

    # Reject a case draft disguised as a profile file
    draft_path = tmp_path / "wrong_magic.cfdraft"
    save_draft_file(draft_path, b'{"dummy":1}', protector=protector)
    with pytest.raises(DraftFormatError):
        load_profiles(draft_path, protector=protector)

    # Reject truncated, oversized, trailing, and unknown-version envelopes
    with pytest.raises(DraftFormatError):
        parse_profile_envelope(b"CFAPROF")
    with pytest.raises(DraftFormatError):
        parse_profile_envelope(
            struct.pack(">8sBI", PROFILE_MAGIC, PROFILE_ENVELOPE_VERSION + 1, 3) + b"abc"
        )
    with pytest.raises(DraftFormatError):
        parse_profile_envelope(
            struct.pack(">8sBI", PROFILE_MAGIC, PROFILE_ENVELOPE_VERSION, 0)
        )
    with pytest.raises(DraftFormatError):
        parse_profile_envelope(build_profile_envelope(b"abc") + b"extra")
    with pytest.raises(DraftFileTooLargeError):
        build_profile_envelope(b"x" * (MAX_PROFILE_FILE_BYTES - PROFILE_HEADER_SIZE + 1))

    # Reject wrong DPAPI protector / corrupted ciphertext
    valid_path = tmp_path / "valid.cfprofiles"
    save_profiles(ProfileStore.empty(), path=valid_path, protector=protector)
    tampered = bytearray(valid_path.read_bytes())
    tampered[PROFILE_HEADER_SIZE] ^= 0xFF
    tampered_path = tmp_path / "tampered.cfprofiles"
    tampered_path.write_bytes(bytes(tampered))
    with pytest.raises(ProtectionFailed):
        load_profiles(tampered_path, protector=protector)

    # Reject invalid UTF-8, duplicate keys, NaN, control chars, oversized plaintext
    with pytest.raises(DraftValidationError):
        profiles_from_json_bytes(b"\xff\xfe")
    with pytest.raises(DraftValidationError):
        profiles_from_json_bytes(b'{"schema_version":1,"schema_version":1,"parties":[],"agents":[],"courts":[]}')
    with pytest.raises(DraftValidationError):
        profiles_from_json_bytes(b'{"schema_version":NaN,"parties":[],"agents":[],"courts":[]}')
    with pytest.raises(DraftFileTooLargeError):
        profiles_from_json_bytes(b" " * (MAX_PROFILE_PLAINTEXT_BYTES + 1))

    for bad_version in (2, True, "1", 0):
        with pytest.raises(DraftValidationError):
            validate_profiles({
                "schema_version": bad_version,
                "parties": [],
                "agents": [],
                "courts": [],
            })

    bad_party = _sample_party_record()
    bad_party["name"] = "测试\x00控制符"
    with pytest.raises(DraftValidationError):
        add_party_profile(ProfileStore.empty(), bad_party)

    bad_source = _sample_party_record()
    bad_source["service_address_source"] = "invented_source"
    with pytest.raises(DraftValidationError):
        add_party_profile(ProfileStore.empty(), bad_source)

    bad_agent = _sample_agent_record()
    bad_agent["type"] = "未定义代理类型"
    with pytest.raises(DraftValidationError):
        add_agent_profile(ProfileStore.empty(), bad_agent)


def test_profile_store_bounds_duplicates_remove_and_delete_all(tmp_path, monkeypatch):
    store = ProfileStore.empty()
    store = add_court_profile(store, "北京市海淀区人民法院（虚构）")
    with pytest.raises(DraftValidationError, match="已在常用法院列表中"):
        add_court_profile(store, "  北京市海淀区人民法院（虚构）  ")
    with pytest.raises(DraftValidationError):
        add_court_profile(store, "   ")

    # Enforce collection caps
    party_store = ProfileStore.empty()
    for idx in range(MAX_PARTY_PROFILES):
        party_store = add_party_profile(party_store, _sample_party_record(name=f"当事人{idx}"))
    with pytest.raises(DraftValidationError):
        add_party_profile(party_store, _sample_party_record(name="超限当事人"))

    agent_store = ProfileStore.empty()
    for idx in range(MAX_AGENT_PROFILES):
        rec = _sample_agent_record()
        rec["name"] = f"代理人{idx}"
        agent_store = add_agent_profile(agent_store, rec)
    with pytest.raises(DraftValidationError):
        add_agent_profile(agent_store, _sample_agent_record())

    court_store = ProfileStore.empty()
    for idx in range(MAX_COURT_PROFILES):
        court_store = add_court_profile(court_store, f"法院{idx}")
    with pytest.raises(DraftValidationError):
        add_court_profile(court_store, "超限法院")

    # Remove single item and delete_all_profiles
    target = tmp_path / "store.cfprofiles"
    protector = _RoundtripProtector()
    save_profiles(store, path=target, protector=protector)
    assert target.exists()

    removed = remove_profile(store, "courts", store.courts[0]["id"])
    assert removed.is_empty()

    # Atomic failure preserves previous file and leaves no .cfaprof-*.tmp behind
    def failing_replace(_src, _dst):
        raise OSError("disk error")

    monkeypatch.setattr(os, "replace", failing_replace)
    with pytest.raises(DraftStorageError):
        save_profiles(removed, path=target, protector=protector)
    monkeypatch.undo()
    assert load_profiles(target, protector=protector) == store
    assert list(tmp_path.glob(".cfaprof-*.tmp")) == []

    assert delete_all_profiles(target) is True
    assert not target.exists()
    assert delete_all_profiles(target) is False


def test_profile_dialog_save_apply_parity_and_before_party_visit(qapp, tmp_path):
    profiles_path = tmp_path / "ui_profiles.cfprofiles"
    protector = _RoundtripProtector()

    wizard, _ = make_wizard()
    assert has_meaningful_session(wizard) is False
    # DraftActionBar exposes 常用档案 across wizard pages without dirtying session
    assert wizard.welcome_page.parent() is None or len(wizard._draft_bars) == 13
    assert all(bar.profiles_button.text() == "常用档案" for _, bar in wizard._draft_bars)

    # Populate source wizard with company plaintiff, natural-person defendant (其他民族), agent, and court
    prepare_case(wizard, "loan")
    p0 = wizard.party_page.plaintiff_widgets[0]
    p0["name"].setText("原告科技有限公司（虚构）")
    p0["addr"].setText("示例省示例市科技园1号")
    p0["phone"].setText("010-80001111")
    p0["credit_code"].setText("91000000000000002Y")
    p0["legal_rep"].setText("测试法定代表人")
    p0["is_company"].setChecked(True)

    d0 = wizard.party_page.defendant_widgets[0]
    d0["name"].setText("被告自然人乙（虚构）")
    d0["id"].setText("示例证件号-DEF-002")
    d0["addr"].setText("示例省示例市花园路8号")
    d0["phone"].setText("13700003333")
    d0["gender"].setCurrentText("男")
    d0["birth"].setText("1988-08-18")
    d0["ethnicity"].setCurrentText("其他")
    d0["ethnicity_other"].setText("示例少数民族")
    d0["occupation"].setText("自由职业")
    d0["service_address_source"].setCurrentIndex(
        d0["service_address_source"].findData("party_confirmed")
    )

    wizard.party_page.set_agent_data(_sample_agent_record())
    fill_case_facts(wizard, "loan")
    wizard.loan_claim_page.court_name.setText("示例市东区人民法院（虚构）")

    expected_model = build_case_model(wizard)

    # Save profiles through ProfileManagerDialog
    dlg1 = ProfileManagerDialog(
        wizard, wizard, profiles_path=profiles_path, protector=protector
    )
    dlg1.party_source_combo.setCurrentIndex(0)  # Plaintiff
    dlg1.party_label_edit.setText("常用企业原告")
    assert dlg1.save_selected_party(notify=False) is True

    dlg1.party_source_combo.setCurrentIndex(1)  # Defendant
    assert dlg1.save_selected_party(notify=False) is True

    dlg1.agent_label_edit.setText("常用律师")
    assert dlg1.save_current_agent(notify=False) is True

    assert dlg1.court_input.text() == "示例市东区人民法院（虚构）"
    assert dlg1.save_court_text(notify=False) is True
    assert profiles_path.exists()

    # Apply profiles onto a brand-new wizard BEFORE PartyPage has ever been shown
    fresh2, _ = make_wizard()
    assert fresh2.party_page.is_initialized is False
    dlg2 = ProfileManagerDialog(
        fresh2, fresh2, profiles_path=profiles_path, protector=protector
    )
    assert dlg2.party_list.count() == 2
    assert dlg2.agent_list.count() == 1
    assert dlg2.court_list.count() == 1

    # Apply plaintiff profile to 原告1
    dlg2.party_list.setCurrentRow(0)
    idx_p = dlg2.party_target_combo.findData({"mode": "replace", "kind": 0, "index": 0})
    assert idx_p >= 0
    dlg2.party_target_combo.setCurrentIndex(idx_p)
    assert dlg2.apply_selected_party(notify=False) is True

    # Apply defendant profile to 被告1
    dlg2.party_list.setCurrentRow(1)
    idx_d = dlg2.party_target_combo.findData({"mode": "replace", "kind": 1, "index": 0})
    assert idx_d >= 0
    dlg2.party_target_combo.setCurrentIndex(idx_d)
    assert dlg2.apply_selected_party(notify=False) is True

    # Apply agent profile
    dlg2.agent_list.setCurrentRow(0)
    assert dlg2.apply_selected_agent(notify=False) is True

    # Now select loan, navigate through PartyPage (must NOT wipe applied cards!) and apply court
    fresh2.restart()
    fresh2.next()
    select_case(fresh2, "loan")
    fresh2.next()  # PartyPage
    assert fresh2.party_page.plaintiff_widgets[0]["name"].text() == "原告科技有限公司（虚构）"
    assert fresh2.party_page.defendant_widgets[0]["ethnicity_other"].text() == "示例少数民族"
    assert fresh2.party_page.get_agent_data() == _sample_agent_record()

    fresh2.next()  # LoanClaimPage
    fill_case_facts(fresh2, "loan")
    dlg2.court_list.setCurrentRow(0)
    assert dlg2.apply_selected_court(notify=False) is True
    assert fresh2.loan_claim_page.court_name.text() == "示例市东区人民法院（虚构）"

    restored_model = build_case_model(fresh2)
    assert restored_model.court_name == expected_model.court_name
    assert [p.name for p in restored_model.party_manager.plaintiffs] == [
        p.name for p in expected_model.party_manager.plaintiffs
    ]
    assert [p.is_company for p in restored_model.party_manager.plaintiffs] == [True]
    assert restored_model.party_manager.defendants[0].ethnicity == "示例少数民族"
    assert restored_model.agent.name == expected_model.agent.name


def test_replacing_a_defendant_does_not_transfer_associations(qapp, tmp_path, monkeypatch):
    from views import dialogs

    wizard, _ = make_wizard()
    prepare_case(wizard, "loan")
    page = wizard.party_page
    first = page.defendant_widgets[0]
    original = first["party_id"]
    wizard.loan_claim_page.restore_guarantor_rows([{"is_guarantor": True}])
    wizard.rental_claim_page.restore_obligation_rows([{"scope": "虚构义务"}])
    wizard.export_page.set_preservation_data({"target_defendant_indices": [0]})
    path = tmp_path / "fictional.cfprofiles"
    protector = _RoundtripProtector()
    store = add_party_profile(ProfileStore.empty(), _sample_party_record(name=first["name"].text()))
    assert "party_id" not in store.parties[0]["record"]
    save_profiles(store, path=path, protector=protector)
    dlg = ProfileManagerDialog(wizard, wizard, profiles_path=path, protector=protector)
    dlg.party_list.setCurrentRow(0)
    targets = dlg.party_target_combo
    targets.setCurrentIndex(targets.findData({"mode": "replace", "kind": 1, "index": 0}))
    monkeypatch.setattr(dialogs, "confirm", lambda *args, **kwargs: False)
    assert not dlg.apply_selected_party()
    assert first["party_id"] == original
    assert wizard.export_page.get_preservation_data()["target_defendant_indices"] == [0]
    assert wizard.loan_claim_page.get_guarantor_rows()[0]["is_guarantor"]
    assert wizard.rental_claim_page.get_obligation_rows(for_draft=True)[0]["scope"] == "虚构义务"
    monkeypatch.setattr(dialogs, "confirm", lambda *args, **kwargs: True)
    assert dlg.apply_selected_party()
    assert first["party_id"] != original
    assert wizard.export_page.get_preservation_data()["target_defendant_indices"] == []
    assert not wizard.loan_claim_page.get_guarantor_rows()[0]["is_guarantor"]
    assert wizard.rental_claim_page.get_obligation_rows(for_draft=True)[0]["scope"] == ""


def test_profile_dialog_corrupt_lockout_and_destructive_delete_all(qapp, tmp_path, monkeypatch):
    profiles_path = tmp_path / "corrupt.cfprofiles"
    profiles_path.write_bytes(b"NOT_A_VALID_PROFILE")

    wizard, _ = make_wizard()
    dlg = ProfileManagerDialog(
        wizard, wizard, profiles_path=profiles_path, protector=_RoundtripProtector()
    )
    assert dlg._load_corrupted is True
    assert dlg.status_banner.isHidden() is False
    assert dlg.save_court_btn.isEnabled() is False

    # Cancelling delete_all keeps file untouched
    monkeypatch.setattr(dialogs, "confirm", lambda *_args, **_kwargs: False)
    dlg._on_delete_all_clicked()
    assert profiles_path.exists()
    assert dlg._load_corrupted is True

    # Confirming delete_all removes file and unlocks dialog
    info_calls = []
    monkeypatch.setattr(dialogs, "confirm", lambda *_args, **_kwargs: True)
    monkeypatch.setattr(dialogs, "information", lambda *_args, **_kwargs: info_calls.append(True))
    dlg._on_delete_all_clicked()
    assert not profiles_path.exists()
    assert dlg._load_corrupted is False
    assert dlg.save_court_btn.isEnabled() is True
    assert len(info_calls) == 1


def test_profile_action_bar_and_dialog_fit_minimum_window_and_screen(qapp, tmp_path):
    wizard, _ = make_wizard()
    wizard.resize(wizard.minimumSize())
    wizard.show()
    prepare_case(wizard, "loan")
    wizard.setCurrentId(wizard.PAGE_LOAN_CLAIM)
    qapp.processEvents()

    for area in wizard.loan_claim_page.findChildren(QScrollArea):
        assert area.horizontalScrollBar().maximum() == 0

    dlg = ProfileManagerDialog(
        wizard,
        wizard,
        profiles_path=tmp_path / "size_check.cfprofiles",
        protector=_RoundtripProtector(),
    )
    screen = dlg.screen() or QApplication.primaryScreen()
    available = screen.availableGeometry()
    assert dlg.size().width() <= available.width()
    assert dlg.size().height() <= available.height()
