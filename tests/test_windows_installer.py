# File: tests/test_windows_installer.py
# Purpose: Contract & build-driver tests for the Inno Setup Windows installer (C2).
# Encoding: UTF-8
"""Contract and mocked build tests for Inno Setup packaging (CI-safe, no ISCC required)."""

import hashlib
import json
import os
from pathlib import Path
import shutil

import pytest

from tools import build_windows_installer as installer_builder
from tools import package_windows_release as pkg


REPO_ROOT = Path(__file__).resolve().parents[1]
ISS_PATH = REPO_ROOT / "installer" / "civil_filing_assistant.iss"


def test_iss_script_has_utf8_bom_lgpl_parity_and_safe_uninstall():
    raw = ISS_PATH.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf"), "Inno Setup script must start with UTF-8 BOM"
    text = raw.decode("utf-8-sig")

    assert "AppId={{" in text
    assert "AppName=民事立案文书助手" in text
    assert "PrivilegesRequired=lowest" in text
    assert "ArchitecturesAllowed=x64compatible" in text
    assert "ArchitecturesInstallIn64BitMode=x64compatible" in text
    assert "THIRD_PARTY_NOTICES.md" in text
    assert "sources\\*" in text and "nocompression" in text
    # A non-rooted sources exclusion also drops the upstream PySide/Shiboken
    # COPYING and attribution files below licenses/Qt-for-Python/sources.
    assert 'Excludes: "\\sources\\*"' in text
    assert 'Excludes: "sources\\*"' not in text
    assert "desktopicon" in text
    assert "{uninstallexe}" in text

    # Uninstall safety boundary: never delete user drafts, profiles, Word docs, or preferences
    lowered = text.lower()
    assert "[uninstalldelete]" not in lowered
    assert ".cfdraft" not in lowered
    assert ".cfprofiles" not in lowered
    assert ".civil_filing_assistant" not in lowered


def test_validate_installer_version_rejects_unsafe_strings():
    assert installer_builder.validate_installer_version("0.4.0") == "0.4.0"
    assert installer_builder.validate_installer_version("0.4.0-preview.1") == "0.4.0-preview.1"

    for bad in ("", "v0.4.0", "1", "0.4.0 & calc", "../bad", "0.4.0/1"):
        with pytest.raises(ValueError):
            installer_builder.validate_installer_version(bad)


def test_find_iscc_raises_helpful_error_when_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda *_args: None)
    for key in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
        monkeypatch.setenv(key, str(tmp_path / "missing"))

    with pytest.raises(FileNotFoundError, match="JRSoftware.InnoSetup"):
        installer_builder.find_iscc()

    with pytest.raises(FileNotFoundError, match="不存在"):
        installer_builder.find_iscc(tmp_path / "missing-iscc.exe")


def test_write_sha256_file_format(tmp_path):
    target = tmp_path / "Sample-Installer.exe"
    payload = b"sample-installer-payload"
    target.write_bytes(payload)

    sha_path, digest = pkg.write_sha256_file(target)
    expected_digest = hashlib.sha256(payload).hexdigest().lower()

    assert digest == expected_digest
    assert sha_path == tmp_path / "Sample-Installer.exe.sha256"
    raw = sha_path.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf")
    assert raw.decode("utf-8") == f"{expected_digest}  Sample-Installer.exe\n"


def test_build_installer_invokes_iscc_cleans_staging_and_writes_sha256(tmp_path, monkeypatch):
    # Prepare fake ISCC compiler (.cmd script on Windows) and Simplified Chinese .isl
    inno_dir = tmp_path / "Inno Setup 6"
    lang_dir = inno_dir / "Languages"
    lang_dir.mkdir(parents=True)
    chinese_isl = lang_dir / "ChineseSimplified.isl"
    chinese_isl.write_text("[LangOptions]\n", encoding="utf-8")

    fake_iscc = inno_dir / "ISCC.cmd"
    fake_iscc.write_text("@echo off\r\nexit /b 0\r\n", encoding="ascii")

    captured = {}
    staged_dirs = []
    staged_records = []

    def fake_stage_distribution(app_dir, sources, target_dir, *, expected_sha):
        assert expected_sha == "a" * 40
        staged_dirs.append(Path(target_dir))
        target_dir = Path(target_dir)
        target_dir.mkdir(parents=True, exist_ok=True)
        (target_dir / "民事立案文书助手.exe").write_bytes(b"exe")
        (target_dir / "THIRD_PARTY_NOTICES.md").write_text("notices", encoding="utf-8")
        (target_dir / "sources").mkdir()
        (target_dir / "sources" / "qtbase-everywhere-src-6.12.0.tar.xz").write_bytes(b"qt")
        record = {
            "schema_version": 2,
            "source": {"commit": "a" * 40, "tree": "b" * 40, "tracked_digest": "c" * 64},
            "executable": {"name": "民事立案文书助手.exe", "sha256": hashlib.sha256(b"exe").hexdigest()},
        }

        staged_records.append(record)
        return target_dir / "民事立案文书助手.exe", record

    def fake_run(cmd, check=False):
        captured["cmd"] = list(cmd)
        defines = {
            part[2:].split("=", 1)[0]: part[2:].split("=", 1)[1]
            for part in cmd
            if part.startswith("/D") and "=" in part
        }
        captured["defines"] = defines
        out_exe = Path(defines["OutputDir"]) / f"{defines['OutputBaseFilename']}.exe"
        out_exe.write_bytes(b"fake-setup-binary")

        class _Completed:
            returncode = 0

        return _Completed()

    monkeypatch.setattr(installer_builder, "stage_distribution", fake_stage_distribution)
    monkeypatch.setattr(installer_builder, "source_provenance", lambda *_: staged_records[-1]["source"])
    monkeypatch.setattr(installer_builder, "build_record", lambda *_: staged_records[-1])
    monkeypatch.setattr(installer_builder.subprocess, "run", fake_run)

    app_dir = tmp_path / "app"
    sources_dir = tmp_path / "sources"
    out_dir = tmp_path / "out"
    app_dir.mkdir()
    sources_dir.mkdir()

    installer_path, sha_path, digest = installer_builder.build_installer(
        app_dir,
        sources_dir,
        "0.4.0-preview.1",
        out_dir,
        expected_sha="a" * 40,
        iscc_path=fake_iscc,
    )

    assert installer_path == out_dir / "Civil-Filing-Assistant-0.4.0-preview.1-Windows-x64-Setup.exe"
    assert installer_path.is_file()
    assert sha_path == Path(f"{installer_path}.sha256")
    assert sha_path.read_text(encoding="utf-8") == (
        f"{hashlib.sha256(b'fake-setup-binary').hexdigest()}  {installer_path.name}\n"
    )
    assert digest == hashlib.sha256(b"fake-setup-binary").hexdigest()

    receipt_path = Path(f"{installer_path}.release.json")
    receipt = json.loads(receipt_path.read_bytes())
    assert receipt["source"]["commit"] == "a" * 40
    assert receipt["executable"]["sha256"] == hashlib.sha256(b"exe").hexdigest()
    assert receipt["installer"] == {"name": installer_path.name, "sha256": digest}
    defines = captured["defines"]
    assert defines["OutputBaseFilename"] == "cfa"
    assert defines["AppVersion"] == "0.4.0-preview.1"
    assert defines["ChineseLanguageFile"] == str(chinese_isl.resolve())
    assert Path(captured["cmd"][-1]) == ISS_PATH.resolve()

    # Temp staging directory is cleaned up after build
    assert len(staged_dirs) == 1
    assert not staged_dirs[0].exists()

    # Overwrite=False must fail closed on existing output
    with pytest.raises(FileExistsError):
        installer_builder.build_installer(
            app_dir,
            sources_dir,
            "0.4.0-preview.1",
            out_dir,
            expected_sha="a" * 40,
            iscc_path=fake_iscc,
            overwrite=False,
        )


    # Rejected provenance must preserve a previously built pair, even with --overwrite.
    original_exe = installer_path.read_bytes()
    original_sha = sha_path.read_bytes()
    def reject_stage(*args, **kwargs):
        raise ValueError("source SHA mismatch")
    monkeypatch.setattr(installer_builder, "stage_distribution", reject_stage)
    with pytest.raises(ValueError, match="source SHA mismatch"):
        installer_builder.build_installer(
            app_dir, sources_dir, "0.4.0-preview.1", out_dir,
            expected_sha="a" * 40, iscc_path=fake_iscc, overwrite=True,
        )
    assert installer_path.read_bytes() == original_exe
    assert sha_path.read_bytes() == original_sha
    assert json.loads(receipt_path.read_bytes()) == receipt
    assert not list(out_dir.glob(".i-*"))

    # A simulated compiler error must not expose its partial output.
    monkeypatch.setattr(installer_builder, "stage_distribution", fake_stage_distribution)
    monkeypatch.setattr(installer_builder, "source_provenance", lambda *_: staged_records[-1]["source"])
    monkeypatch.setattr(installer_builder, "build_record", lambda *_: staged_records[-1])
    def partial_compiler(cmd, check=False):
        fake_run(cmd, check)
        raise RuntimeError("compiler failed")
    monkeypatch.setattr(installer_builder.subprocess, "run", partial_compiler)
    with pytest.raises(RuntimeError, match="compiler failed"):
        installer_builder.build_installer(
            app_dir, sources_dir, "0.4.0-preview.1", out_dir,
            expected_sha="a" * 40, iscc_path=fake_iscc, overwrite=True,
        )
    assert installer_path.read_bytes() == original_exe
    assert sha_path.read_bytes() == original_sha
    assert json.loads(receipt_path.read_bytes()) == receipt
    assert not list(out_dir.glob(".i-*"))

    # A source mutation after the compiler must not publish an installer or receipt.
    monkeypatch.setattr(installer_builder.subprocess, "run", fake_run)
    monkeypatch.setattr(installer_builder, "source_provenance", lambda *_: {"commit": "b" * 40})
    with pytest.raises(ValueError, match="changed during installer compilation"):
        installer_builder.build_installer(
            app_dir, sources_dir, "0.4.0-preview.1", out_dir,
            expected_sha="a" * 40, iscc_path=fake_iscc, overwrite=True,
        )
    assert installer_path.read_bytes() == original_exe
    assert sha_path.read_bytes() == original_sha
    assert json.loads(receipt_path.read_bytes()) == receipt
    monkeypatch.setattr(installer_builder, "source_provenance", lambda *_: staged_records[-1]["source"])

    # --no-sha256 must not leave a sidecar from an earlier binary.
    monkeypatch.setattr(installer_builder.subprocess, "run", fake_run)
    _, new_sha, _ = installer_builder.build_installer(
        app_dir, sources_dir, "0.4.0-preview.1", out_dir,
        expected_sha="a" * 40, iscc_path=fake_iscc, overwrite=True,
        write_sha256=False,
    )
    assert new_sha is None and not sha_path.exists()
    assert json.loads(receipt_path.read_bytes()) == receipt
