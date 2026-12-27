"""Native Windows regression tests for deep export paths and cleanup residue."""

import ctypes
import os
from pathlib import Path
import shutil
from types import SimpleNamespace

import pytest

from docx import Document
from models.base import PartyInfo
from models.loan import LoanCaseModel
from presenters import main_presenter
from utils import batch_manager as bm
from utils.doc_generator import DocumentGenerator


def _model():
    model = LoanCaseModel()
    model.has_repayment = False
    model.principal_amount = "1000"
    model.loan_date = "2024-01-01"
    model.loan_reason = "Synthetic fixture"
    model.payment_method = "Synthetic transfer"
    model.court_name = "Fixture court"
    model.party_manager.add_party(0, PartyInfo(name="Fixture A"))
    model.party_manager.add_party(1, PartyInfo(name="Fixture B"))
    return model


@pytest.mark.skipif(os.name != "nt", reason="Windows short-path regression")
def test_final_docx_paths_fit_when_old_staging_directory_would_not(tmp_path):
    # Use exactly the base path length that failed on the Windows baseline.
    # The existing system long-path policy is neither changed nor assumed.
    if bm._path_units(tmp_path) >= 225:
        pytest.skip("Test runner temporary root is already too long")
    base = tmp_path / ("x" * (225 - bm._path_units(tmp_path)))
    base.mkdir()
    assert bm._path_units(base) == 226
    target, files = bm.BatchExportManager(DocumentGenerator()).run_batch_export(
        _model(), base, omit_party_names=True,
    )
    assert len(files) == 3
    assert set(Path(target).iterdir()) == set(map(Path, files))
    assert list(base.iterdir()) == [Path(target)]
    assert all(bm._path_units(path) <= 259 for path in files)
    for path in files:
        assert "Fixture" not in Path(path).name
        Document(path)  # a genuine Word package, not a placeholder ZIP


@pytest.mark.skipif(os.name != "nt", reason="Windows native delete-sharing semantics")
def test_locked_staging_is_reported_without_deleting_other_exports(tmp_path, monkeypatch, dialog_recorder):
    from ctypes import wintypes

    # Real exclusive-delete sharing lock, held only by this synthetic test.
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    create = kernel32.CreateFileW
    create.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                       wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    create.restype = wintypes.HANDLE
    close = kernel32.CloseHandle
    close.argtypes = [wintypes.HANDLE]
    close.restype = wintypes.BOOL
    handles = []
    staged = []

    def write_lock(model, path):
        Document().save(path)
        staged.append(Path(path))
        handle = create(path, 0x80000000, 1, None, 3, 0x80, None)
        assert handle != ctypes.c_void_p(-1).value, ctypes.get_last_error()
        handles.append(handle)

    def fail(model, path):
        raise OSError("PRIVATE_SYNTHETIC_EXCEPTION_DETAIL")

    generator = SimpleNamespace(
        export_complaint=write_lock, export_evidence_list=fail, export_address_form=fail,
    )
    # Existing output and similarly named sibling directories are never cleanup targets.
    baseline_dir, baseline_files = bm.BatchExportManager(DocumentGenerator()).run_batch_export(
        _model(), tmp_path, omit_party_names=True,
    )
    old_bytes = {Path(p): Path(p).read_bytes() for p in baseline_files}
    sibling = tmp_path / ".c-old"
    sibling.mkdir()
    sentinel = sibling / "untouched.txt"
    sentinel.write_text("Synthetic unrelated file", encoding="utf-8")

    monkeypatch.setattr(main_presenter, "DocumentGenerator", lambda: generator)
    shown = []
    view = SimpleNamespace(
        set_finish_handler=lambda _: None,
        export_page=SimpleNamespace(
            get_output_directory=lambda: str(tmp_path),
            omit_party_names=SimpleNamespace(isChecked=lambda: True),
            show_export_result=lambda *args: shown.append(args),
        ),
    )
    presenter = main_presenter.MainPresenter(view)
    try:
        result = presenter._write_documents(_model())
        assert result == presenter.FINISH_EXPORT_FAILED
        assert not shown
        assert len(staged) == 1 and staged[0].exists()
        residue = staged[0].parent
        assert residue.parent == tmp_path and residue.name.startswith(".c")
        assert set(tmp_path.iterdir()) == {Path(baseline_dir), residue, sibling, sentinel.parent}
        assert sentinel.read_text(encoding="utf-8") == "Synthetic unrelated file"
        assert all(path.read_bytes() == value for path, value in old_bytes.items())
        errors = [entry for entry in dialog_recorder if entry["kind"] == "critical"]
        assert len(errors) == 1
        text = errors[0]["args"][2]
        assert str(residue) in text
        assert "无法清理" in text and "可能仍包含个人信息" in text
        assert "PRIVATE_SYNTHETIC_EXCEPTION_DETAIL" not in text
    finally:
        for handle in handles:
            assert close(handle)
        # Remove only the synthetic test-owned residual staging path, after release.
        if staged:
            directory = staged[0].parent
            assert directory.parent == tmp_path and directory != Path(baseline_dir) and directory != sibling
            shutil.rmtree(directory)


def test_ordinary_failed_export_removes_all_short_staging_files(tmp_path):
    def write(model, path):
        Document().save(path)

    def fail(model, path):
        raise RuntimeError("synthetic second failure")

    generator = SimpleNamespace(
        export_complaint=write, export_evidence_list=fail, export_address_form=write,
    )
    with pytest.raises(RuntimeError, match="synthetic second failure"):
        bm.BatchExportManager(generator).run_batch_export(_model(), tmp_path)
    assert list(tmp_path.iterdir()) == []
