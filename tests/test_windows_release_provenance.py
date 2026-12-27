"""Exact source and artifact gates, using synthetic fixture repositories and payloads."""

import hashlib
import json
import subprocess
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

from tools import build_windows as build
from tools import package_windows_release as package
from tools.release_provenance import source_provenance


def git(root, *args):
    return subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True).stdout.decode().strip()


@pytest.fixture
def source_repo(tmp_path):
    root = tmp_path / "source"
    root.mkdir()
    git(root, "init", "-q")
    git(root, "config", "user.name", "Fixture")
    git(root, "config", "user.email", "fixture@example.invalid")
    git(root, "config", "core.autocrlf", "true")
    (root / ".gitattributes").write_bytes(b"*.bat text eol=crlf\n*.py text eol=lf\n")
    (root / "script.bat").write_bytes(b"@echo off\r\n")
    (root / "app.py").write_bytes(b"print(1)\n")
    (root / "LICENSE").write_bytes(b"fixture license\n")
    (root / "docs").mkdir()
    (root / "docs" / "windows-distribution.md").write_bytes(b"fixture notices\n")
    git(root, "add", ".")
    git(root, "commit", "-qm", "fixture source")
    return root, git(root, "rev-parse", "HEAD")


def test_provenance_matches_git_and_normalizes_crlf(source_repo):
    root, sha = source_repo
    result = source_provenance(root, sha)
    assert result["commit"] == sha
    assert result["tree"] == git(root, "rev-parse", "HEAD^{tree}")
    assert len(result["tracked_digest"]) == 64
    assert source_provenance(root, sha.upper()) == result
    assert (root / "script.bat").read_bytes().endswith(b"\r\n")
    with pytest.raises(ValueError, match="expected release SHA"):
        source_provenance(root, "0" * 40)
    with pytest.raises(ValueError, match="full 40"):
        source_provenance(root, sha[:7])


def test_provenance_rejects_dirty_and_untracked_source(source_repo):
    root, sha = source_repo
    (root / "unexpected.py").write_bytes(b"pass\n")
    with pytest.raises(ValueError, match="clean"):
        source_provenance(root, sha)
    (root / "unexpected.py").unlink()
    (root / "app.py").write_bytes(b"print(2)\n")
    with pytest.raises(ValueError, match="clean"):
        source_provenance(root, sha)


@pytest.mark.parametrize("flag", ["--assume-unchanged", "--skip-worktree"])
def test_provenance_checks_bytes_hidden_from_status(source_repo, flag):
    root, sha = source_repo
    git(root, "update-index", flag, "app.py")
    (root / "app.py").write_bytes(b"print(2)\n")
    assert git(root, "status", "--porcelain") == ""
    with pytest.raises(ValueError, match="Actual tracked source"):
        source_provenance(root, sha)


@pytest.fixture
def release_fixture(source_repo, tmp_path, monkeypatch):
    root, sha = source_repo
    monkeypatch.setattr(package, "ROOT", root)
    monkeypatch.setattr(package, "SOURCES", {})
    monkeypatch.setattr(package, "PYTHON_NOTICES", ())
    monkeypatch.setattr(package, "THIRD_PARTY_DISTRIBUTIONS", ())
    monkeypatch.setattr(package, "CArchiveReader", lambda _name: SimpleNamespace(
        open_embedded_archive=lambda _name: SimpleNamespace(toc={"docx": None}),
    ))
    application = tmp_path / "application"
    application.mkdir()
    executable = application / f"{build.APP_NAME}.exe"
    executable.write_bytes(b"synthetic executable fixture")
    for name in build.QT_PYTHON_FILES:
        target = application / "_internal" / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"synthetic Qt source fixture")
    source = source_provenance(root, sha)
    record = build.build_record(application, source)
    build.write_build_record(application, record)
    return application, executable, record, sha


def test_inspection_rejects_substituted_exe_and_source_claim(release_fixture):
    application, executable, record, sha = release_fixture
    assert package.inspect_bundle(application, sha) == (executable, record)
    executable.write_bytes(b"substituted executable")
    with pytest.raises(ValueError, match="executable"):
        package.inspect_bundle(application, sha)
    executable.write_bytes(b"synthetic executable fixture")
    record["source"]["tree"] = "0" * 40
    build.write_build_record(application, record)
    with pytest.raises(ValueError, match="source"):
        package.inspect_bundle(application, sha)


def test_inspection_rejects_internal_tampering_and_ambiguous_manifest(release_fixture):
    application, _executable, record, sha = release_fixture
    internal = application / "_internal" / sorted(record["files"])[0]
    internal.write_bytes(b"tampered")
    with pytest.raises(ValueError, match="Build files"):
        package.inspect_bundle(application, sha)
    manifest = application / build.BUILD_RECORD
    manifest.write_text('{"schema_version": 2, "schema_version": 2}', encoding="utf-8")
    with pytest.raises(ValueError, match="Duplicate key"):
        package.inspect_bundle(application, sha)
    manifest.write_text('{"schema_version": 1}', encoding="utf-8")
    with pytest.raises(ValueError, match="Legacy"):
        package.inspect_bundle(application, sha)


def test_zip_publishes_final_checksum_and_rejects_stale_sidecar(release_fixture, tmp_path):
    application, executable, record, sha = release_fixture
    output = tmp_path / "fixture.zip"
    sidecar = Path(f"{output}.sha256")
    sidecar.write_bytes(b"stale")
    with pytest.raises(FileExistsError):
        package.package(application, tmp_path, output, expected_sha=sha)
    assert not output.exists()
    sidecar.unlink()
    package.package(application, tmp_path, output, expected_sha=sha)
    digest = hashlib.sha256(output.read_bytes()).hexdigest()
    assert sidecar.read_bytes() == f"{digest}  {output.name}\n".encode()
    with ZipFile(output) as archive:
        name = f"{build.APP_NAME}/{executable.name}"
        assert hashlib.sha256(archive.read(name)).hexdigest() == record["executable"]["sha256"]
        assert json.loads(archive.read(f"{build.APP_NAME}/{build.BUILD_RECORD}")) == record


def test_staging_verifies_exact_payload(release_fixture, tmp_path, monkeypatch):
    application, executable, _record, sha = release_fixture
    stage = tmp_path / "stage"
    original = package._copy_file

    def tamper(src, dst):
        original(src, dst)
        if src == executable:
            dst.write_bytes(b"substituted staged fixture")

    monkeypatch.setattr(package, "_copy_file", tamper)
    with pytest.raises(ValueError, match="Staged application"):
        package.stage_distribution(application, tmp_path, stage, expected_sha=sha)


def test_build_cli_requires_explicit_sha_and_rejects_injected_hooks():
    with pytest.raises(SystemExit):
        build.release_options([])
    with pytest.raises(SystemExit):
        build.release_options(["--expected-sha", "0" * 40, "--runtime-hook", "foreign.py"])
    assert build.release_options(["--expected-sha", "0" * 40]).expected_sha == "0" * 40
    assert build.release_options(["--development"]).development
    with pytest.raises(SystemExit):
        build.release_options(["--development", "--expected-sha", "0" * 40])


@pytest.fixture
def mock_build_driver(tmp_path, monkeypatch):
    root = tmp_path / "build-source"
    root.mkdir()
    spec = root / "app.spec"
    application = root / "dist" / build.APP_NAME
    application.mkdir(parents=True)
    monkeypatch.setattr(build, "ROOT", root)

    def make_spec(*_args, **_kwargs):
        spec.write_text("    noarchive=False,\npyz = PYZ(a.pure)\n", encoding="utf-8")
        return str(spec)

    monkeypatch.setattr(build, "run_makespec", make_spec)
    monkeypatch.setattr(build, "run", lambda _args: None)
    return application


def test_development_build_removes_stale_release_record(mock_build_driver, monkeypatch):
    application = mock_build_driver
    manifest = application / build.BUILD_RECORD
    manifest.write_bytes(b"old release manifest")
    monkeypatch.setattr(build, "release_options", lambda: SimpleNamespace(
        development=True, expected_sha=None, distpath=str(application.parent),
        workpath=str(application.parent / "work"), log_level=None,
    ))

    def no_provenance(*_args):
        pytest.fail("Development build must not claim release source provenance")

    monkeypatch.setattr(build, "source_provenance", no_provenance)
    build.main()
    assert not manifest.exists()


def test_release_build_refuses_source_change_before_emitting_record(mock_build_driver, monkeypatch):
    application = mock_build_driver
    monkeypatch.setattr(build, "release_options", lambda: SimpleNamespace(
        development=False, expected_sha="0" * 40, distpath=str(application.parent),
        workpath=str(application.parent / "work"), log_level=None,
    ))
    results = iter(({"commit": "0" * 40}, {"commit": "1" * 40}))
    monkeypatch.setattr(build, "source_provenance", lambda *_args: next(results))
    with pytest.raises(ValueError, match="source changed"):
        build.main()
    assert not (application / build.BUILD_RECORD).exists()


@pytest.mark.parametrize("name", ["Qt6Pdf.dll", "Qt6Qml.dll", "Qt6QmlMeta.dll", "Qt6QmlModels.dll",
                                  "Qt6QmlWorkerScript.dll", "Qt6Quick.dll", "Qt6Svg.dll",
                                  "Qt6VirtualKeyboard.dll", "Qt6OpenGL.dll"])
def test_qt_pruning_rejects_unreviewed_flattened_and_nested_dlls(name):
    assert not build.keep_distribution_file(name)
    assert not build.keep_distribution_file(f"PySide6/{name}")
    assert not build.keep_distribution_file(f"other/{name}")


@pytest.mark.parametrize("name", sorted(build.QT_RUNTIME_DLLS))
def test_qt_pruning_keeps_reviewed_base_dlls_in_both_layouts(name):
    assert build.keep_distribution_file(name.upper())
    assert build.keep_distribution_file(f"PySide6/{name}")
    assert not build.keep_distribution_file(f"other/{name}")
