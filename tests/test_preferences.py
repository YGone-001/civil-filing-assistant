# File: tests/test_preferences.py
# Purpose: Tests for local export-directory preference persistence & Desktop reset.
# Encoding: UTF-8

import json
import os
from pathlib import Path

from PySide6.QtWidgets import QFileDialog

from helpers import make_wizard
from utils.preferences import (
    clear_preferred_output_dir,
    default_output_directory,
    load_preferred_output_dir,
    preferences_path,
    resolve_initial_output_dir,
    save_preferred_output_dir,
)


def test_default_output_dir_without_preferences(qapp):
    wizard, _ = make_wizard()
    assert load_preferred_output_dir() is None
    assert resolve_initial_output_dir() == default_output_directory()
    assert wizard.export_page.get_output_directory() == default_output_directory()


def test_change_directory_persists_existing_dir_across_launches(qapp, monkeypatch, tmp_path):
    custom_dir = tmp_path / "custom_exports"
    custom_dir.mkdir()

    wizard1, _ = make_wizard()
    monkeypatch.setattr(
        QFileDialog,
        "getExistingDirectory",
        staticmethod(lambda *a, **kw: str(custom_dir)),
    )
    wizard1.export_page.change_directory()
    assert wizard1.export_page.get_output_directory() == str(custom_dir)
    assert wizard1.export_page.dir_label.text() == str(custom_dir)

    prefs_file = preferences_path()
    assert prefs_file.is_file()
    payload = json.loads(prefs_file.read_text(encoding="utf-8"))
    assert payload["output_dir"] == str(custom_dir)

    wizard2, _ = make_wizard()
    assert wizard2.export_page.get_output_directory() == str(custom_dir)
    assert wizard2.export_page.dir_label.text() == str(custom_dir)


def test_change_directory_does_not_persist_nonexistent_path(qapp, monkeypatch):
    wizard, _ = make_wizard()
    nonexistent = "C:/nonexistent_cfa_test_dir_12345"
    monkeypatch.setattr(
        QFileDialog,
        "getExistingDirectory",
        staticmethod(lambda *a, **kw: nonexistent),
    )
    wizard.export_page.change_directory()
    assert wizard.export_page.get_output_directory() == nonexistent
    assert load_preferred_output_dir() is None
    assert not preferences_path().exists()


def test_deleted_directory_or_corrupt_json_falls_back_to_desktop(qapp, tmp_path):
    victim_dir = tmp_path / "to_be_deleted"
    victim_dir.mkdir()
    save_preferred_output_dir(str(victim_dir))
    assert load_preferred_output_dir() == str(victim_dir)

    victim_dir.rmdir()
    assert load_preferred_output_dir() is None
    assert resolve_initial_output_dir() == default_output_directory()

    wizard, _ = make_wizard()
    assert wizard.export_page.get_output_directory() == default_output_directory()

    # Corrupt JSON file must also fall back gracefully without raising.
    prefs_file = preferences_path()
    prefs_file.parent.mkdir(parents=True, exist_ok=True)
    prefs_file.write_text("{corrupt-json", encoding="utf-8")
    assert load_preferred_output_dir() is None
    assert resolve_initial_output_dir() == default_output_directory()


def test_reset_directory_restores_desktop_and_clears_preference(qapp, monkeypatch, tmp_path):
    custom_dir = tmp_path / "saved_exports"
    custom_dir.mkdir()

    wizard1, _ = make_wizard()
    monkeypatch.setattr(
        QFileDialog,
        "getExistingDirectory",
        staticmethod(lambda *a, **kw: str(custom_dir)),
    )
    wizard1.export_page.change_directory()
    assert wizard1.export_page.get_output_directory() == str(custom_dir)

    wizard1.export_page.reset_directory()
    assert wizard1.export_page.get_output_directory() == default_output_directory()
    assert wizard1.export_page.dir_label.text() == default_output_directory()
    assert load_preferred_output_dir() is None

    wizard2, _ = make_wizard()
    assert wizard2.export_page.get_output_directory() == default_output_directory()

    # Clearing when extra custom keys exist preserves non-output keys cleanly.
    prefs_file = preferences_path()
    prefs_file.parent.mkdir(parents=True, exist_ok=True)
    prefs_file.write_text(
        json.dumps({"output_dir": str(custom_dir), "other_key": 1}),
        encoding="utf-8",
    )
    clear_preferred_output_dir()
    remaining = json.loads(Path(prefs_file).read_text(encoding="utf-8"))
    assert remaining == {"other_key": 1}
