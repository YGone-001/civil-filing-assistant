"""F2: current input, proposed filenames and historical export transaction state."""

import ctypes
import os
import shutil
from pathlib import Path

import pytest
from docx import Document
from PySide6.QtGui import QTextCursor

from helpers import make_wizard, navigate_to_export, prepare_case, select_case
from models.base import EvidenceItem
from presenters.export_state import export_context
from presenters.model_builder import build_export_snapshot
from utils.doc_generator import DocumentGenerator
from utils.labor_security import PROCEDURE_NOT_APPLIED
from views.theme import ERROR_LABEL, REFERENCE_LABEL, SUCCESS_LABEL


def _prepare(tmp_path, case_type="loan"):
    wizard, presenter = make_wizard(case_type)
    prepare_case(wizard, case_type)
    navigate_to_export(wizard)
    page = wizard.export_page
    page.output_dir = tmp_path / "generated"
    return wizard, presenter, page


def _successful_files(page):
    folder = Path(page.last_export_dir)
    files = {path: path.read_bytes() for path in folder.glob("*.docx")}
    assert files
    for path in files:
        Document(path)
    return folder, files


def test_current_success_becomes_history_for_content_destination_and_naming_changes(qapp, tmp_path):
    wizard, presenter, page = _prepare(tmp_path)
    directory = page.directory
    assert "拟生成 3 份" in directory.plan_label.text()
    assert ".docx" not in directory.plan_label.text()
    assert "尚未生成" in directory.current_status.text()
    assert presenter.attempt_finish() == presenter.FINISH_SUCCESS
    folder, old_files = _successful_files(page)
    assert len(old_files) == 3
    assert directory.current_status.objectName() == SUCCESS_LABEL
    assert "已生成 3 份文件：" in directory.result_label.text()
    assert "历史文件（非本次）" not in directory.result_label.text()

    # Destination-only and anonymous-option-only changes do not regenerate
    # anything; toggling back to the exact prior context is recognized.
    old_destination = page.output_dir
    page.output_dir = tmp_path / "other"
    assert directory.result_label.objectName() == REFERENCE_LABEL
    assert "上次成功生成 3 份历史文件（非本次）：" in directory.result_label.text()
    assert "已生成 3 份文件：" not in directory.result_label.text()
    page.output_dir = old_destination
    assert directory.current_status.objectName() == SUCCESS_LABEL
    page.omit_party_names.setChecked(True)
    assert "匿名" in directory.plan_label.text()
    assert "尚未生成" in directory.current_status.text()
    page.omit_party_names.setChecked(False)
    assert directory.current_status.objectName() == SUCCESS_LABEL

    # Return to the same export step after a real claim edit.
    wizard._jump_to_step(3)
    wizard.loan_claim_page.principal.setText("60000")
    wizard.next()
    wizard.next()
    assert wizard.currentPage() is page
    assert "尚未生成" in directory.current_status.text()
    assert directory.result_label.objectName() == REFERENCE_LABEL
    assert "上次成功生成 3 份历史文件（非本次）：" in directory.result_label.text()
    assert "已生成 3 份文件：" not in directory.result_label.text()
    assert "最近一次成功" in directory.open_result_btn.text()
    assert directory.last_export_dir == str(folder)
    assert all(path.read_bytes() == data for path, data in old_files.items())

    # Category switch clears old case links and text, without erasing files.
    wizard._jump_to_step(1)
    select_case(wizard, "rental")
    assert page.last_export_dir is None
    assert directory.result_group.isHidden()
    assert not directory.result_label.text()
    assert all(path.read_bytes() == data for path, data in old_files.items())


def test_validation_and_real_io_failure_preserve_history_then_retry_succeeds(qapp, tmp_path):
    wizard, presenter, page = _prepare(tmp_path)
    directory = page.directory
    assert presenter.attempt_finish() == presenter.FINISH_SUCCESS
    first, old_files = _successful_files(page)
    card = wizard.party_page.plaintiff_widgets[0]
    name = card["name"].text()
    card["name"].clear()
    assert presenter.attempt_finish() == presenter.FINISH_VALIDATION_FAILED
    assert "未导出任何文件" in directory.failure_label.text()
    assert directory.current_status.objectName() == ERROR_LABEL
    assert directory.result_label.objectName() == REFERENCE_LABEL
    assert "上次成功生成 3 份历史文件（非本次）：" in directory.result_label.text()
    assert "已生成 3 份文件：" not in directory.result_label.text()
    card["name"].setText(name)

    bad = tmp_path / "not-a-directory"
    bad.write_text("Synthetic fixture", encoding="utf-8")
    page.output_dir = bad
    assert presenter.attempt_finish() == presenter.FINISH_EXPORT_FAILED
    assert "文件写入或校验失败" in directory.failure_label.text()
    assert directory.current_status.objectName() == ERROR_LABEL
    assert directory.result_label.objectName() == REFERENCE_LABEL
    assert "上次成功生成 3 份历史文件（非本次）：" in directory.result_label.text()
    assert "已生成 3 份文件：" not in directory.result_label.text()
    assert page.last_export_dir == str(first)
    assert all(path.read_bytes() == data for path, data in old_files.items())
    assert bad.read_text(encoding="utf-8") == "Synthetic fixture"

    page.output_dir = first.parent
    assert presenter.attempt_finish() == presenter.FINISH_SUCCESS
    second, new_files = _successful_files(page)
    assert first != second and len(new_files) == 3
    assert directory.current_status.objectName() == SUCCESS_LABEL
    assert directory.failure_label.isHidden() and not directory.failure_label.text()
    assert "已生成 3 份文件：" in directory.result_label.text()
    assert "历史文件（非本次）" not in directory.result_label.text()
    assert all(path.read_bytes() == data for path, data in old_files.items())


def test_context_uses_actual_evidence_and_order_and_raw_choices(qapp, tmp_path):
    wizard, _, page = _prepare(tmp_path)
    model, choices = build_export_snapshot(wizard)
    model.evidences = [EvidenceItem("Synthetic A", "Purpose A"), EvidenceItem("Synthetic B", "Purpose B")]
    original = export_context(model, choices, tmp_path, False)
    assert original.digest is not None
    assert original == export_context(model, choices, tmp_path, False)
    model.evidences.reverse()
    assert export_context(model, choices, tmp_path, False) != original
    model.evidences.reverse()
    model.evidences[0].target = "Changed purpose"
    assert export_context(model, choices, tmp_path, False) != original
    model.evidences[0].target = "Purpose A"
    assert export_context(model, {**choices, "synthetic_raw_choice": None}, tmp_path, False) != original
    assert "Synthetic" not in repr(original)


def test_document_plan_matches_real_two_and_four_document_transactions(qapp, tmp_path):
    from test_v19_preservation_application import _valid_loan_preservation

    wizard, presenter, page = _prepare(tmp_path / "arbitration", "labor")
    wizard._jump_to_step(3)
    combo = wizard.labor_claim_page.procedure_combo
    combo.setCurrentIndex(combo.findData(PROCEDURE_NOT_APPLIED))
    wizard.next()
    wizard.next()
    assert "拟生成 2 份" in page.directory.plan_label.text()
    assert "劳动仲裁申请书" in page.directory.plan_label.text()
    assert "送达地址确认书" not in page.directory.plan_label.text()
    assert presenter.attempt_finish() == presenter.FINISH_SUCCESS
    assert len(_successful_files(page)[1]) == 2

    wizard2, presenter2, page2 = _prepare(tmp_path / "preservation")
    page2.set_preservation_data(_valid_loan_preservation())
    page2.refresh_inline_preview()
    assert "拟生成 4 份" in page2.directory.plan_label.text()
    assert "财产保全申请书" in page2.directory.plan_label.text()
    assert presenter2.attempt_finish() == presenter2.FINISH_SUCCESS
    assert len(_successful_files(page2)[1]) == 4
    assert page2.directory.current_status.objectName() == SUCCESS_LABEL


@pytest.mark.skipif(os.name != "nt", reason="Native Windows file sharing")
def test_real_sharing_lock_leaves_selectable_failure_path_and_old_files(qapp, tmp_path, monkeypatch):
    from ctypes import wintypes

    wizard, presenter, page = _prepare(tmp_path)
    directory = page.directory
    assert presenter.attempt_finish() == presenter.FINISH_SUCCESS
    first, old_files = _successful_files(page)

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    create = kernel32.CreateFileW
    create.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                       wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    create.restype = wintypes.HANDLE
    close = kernel32.CloseHandle
    close.argtypes = [wintypes.HANDLE]
    close.restype = wintypes.BOOL
    staged = []
    handles = []

    def write_lock(self, model, path):
        Document().save(path)
        staged.append(Path(path))
        handle = create(path, 0x80000000, 1, None, 3, 0x80, None)
        assert handle != ctypes.c_void_p(-1).value, ctypes.get_last_error()
        handles.append(handle)

    def fail(self, model, path):
        raise OSError("SYNTHETIC_PRIVATE_EXCEPTION")

    real_complaint = DocumentGenerator.export_complaint
    real_evidence = DocumentGenerator.export_evidence_list
    monkeypatch.setattr(DocumentGenerator, "export_complaint", write_lock)
    monkeypatch.setattr(DocumentGenerator, "export_evidence_list", fail)
    try:
        assert presenter.attempt_finish() == presenter.FINISH_EXPORT_FAILED
        assert len(staged) == 1 and staged[0].exists()
        residue = staged[0].parent
        assert residue.parent == first.parent
        label = directory.failure_label
        text = label.text()
        assert str(residue) in text and "无法清理" in text and "完整初稿" in text
        assert "SYNTHETIC_PRIVATE_EXCEPTION" not in text
        assert label.isReadOnly()
        cursor = label.textCursor()
        cursor.select(QTextCursor.SelectionType.Document)
        assert cursor.selection().toPlainText() == text
        assert directory.result_label.objectName() == REFERENCE_LABEL
        assert page.last_export_dir == str(first)
        assert all(path.read_bytes() == data for path, data in old_files.items())
        # Releasing the lock and successfully regenerating never proves the
        # older residual directory was removed. Preserve a separate warning.
        for handle in handles:
            assert close(handle)
        handles.clear()
        monkeypatch.setattr(DocumentGenerator, "export_complaint", real_complaint)
        monkeypatch.setattr(DocumentGenerator, "export_evidence_list", real_evidence)
        assert presenter.attempt_finish() == presenter.FINISH_SUCCESS
        second, new_files = _successful_files(page)
        assert second != first and len(new_files) == 3
        assert staged[0].exists()
        assert directory.failure_label.isHidden()
        assert str(residue) in directory.residual_label.text()
        assert "临时残留待核对" in directory.state_summary
        assert directory.current_status.objectName() == SUCCESS_LABEL
        assert all(path.read_bytes() == data for path, data in old_files.items())
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        wizard.show()
        qapp.processEvents()
        page.workbench_splitter.widget(0).ensureWidgetVisible(directory.ack_residual_btn)
        directory.ack_residual_btn.setFocus()
        qapp.processEvents()
        QTest.keyClick(directory.ack_residual_btn, Qt.Key.Key_Return)
        qapp.processEvents()
        assert page.last_export_dir == str(second)  # acknowledgement is not Finish
        assert directory.residual_label.isHidden() and staged[0].exists()
        assert "临时残留待核对" not in directory.state_summary
    finally:
        for handle in handles:
            close(handle)
        if staged:
            residue = staged[0].parent
            assert residue.parent == first.parent and residue != first
            if residue.exists():
                shutil.rmtree(residue)  # only the test-created fixture


def test_unexpected_final_evaluator_failure_blocks_writes_without_exception_text(qapp, tmp_path, monkeypatch, dialog_recorder):
    from presenters import main_presenter

    _, presenter, page = _prepare(tmp_path)
    def unavailable(*args, **kwargs):
        raise ValueError("SYNTHETIC_PRIVATE_FAILURE")
    monkeypatch.setattr(main_presenter, "case_notice", unavailable)
    assert presenter.attempt_finish() == presenter.FINISH_VALIDATION_FAILED
    assert not list(tmp_path.rglob("*.docx"))
    assert page.directory.current_status.objectName() == ERROR_LABEL
    assert "暂无法核对" in page.directory.failure_label.text()
    assert "SYNTHETIC_PRIVATE_FAILURE" not in page.directory.failure_label.text()
    assert any(entry["kind"] == "warning" and "本次未导出任何文件" in entry["args"][2]
               for entry in dialog_recorder)


@pytest.mark.parametrize("case_type", ["loan", "contract", "property", "labor", "divorce", "rental", "child_support", "labor_service"])
def test_same_input_fingerprint_remains_current_after_fresh_preview_for_all_cases(qapp, tmp_path, case_type):
    wizard, presenter, page = _prepare(tmp_path, case_type)
    directory = page.directory
    assert presenter.attempt_finish() == presenter.FINISH_SUCCESS
    assert directory.current_status.objectName() == SUCCESS_LABEL
    page.refresh_inline_preview()
    assert directory.current_status.objectName() == SUCCESS_LABEL
    assert directory.state_summary == "当前填写与最近成功一致"


def test_dynamic_current_and_history_result_inset_keeps_full_text_selectable(qapp, tmp_path):
    from views.theme import apply_theme
    import math

    old_sheet, old_font = qapp.styleSheet(), qapp.font()
    wizard = None
    try:
        apply_theme(qapp)
        wizard, presenter, page = _prepare(tmp_path)
        wizard.show()
        qapp.processEvents()
        assert presenter.attempt_finish() == presenter.FINISH_SUCCESS
        widget = page.result_label
        for _ in range(4):
            qapp.processEvents()
        assert widget.document().documentMargin() == 12
        assert widget.viewport().height() >= math.ceil(widget.document().size().height())
        assert widget.horizontalScrollBar().maximum() == 0
        original_path = str(page.last_export_dir)
        assert original_path in widget.text()
        page.omit_party_names.toggle()
        for _ in range(4):
            qapp.processEvents()
        assert widget.document().documentMargin() == 0
        assert widget.viewport().height() >= math.ceil(widget.document().size().height())
        assert widget.horizontalScrollBar().maximum() == 0
        assert original_path in widget.text()
        cursor = widget.textCursor()
        cursor.select(QTextCursor.SelectionType.Document)
        assert cursor.selection().toPlainText() == widget.text()
        page.omit_party_names.toggle()
        for _ in range(4):
            qapp.processEvents()
        assert widget.document().documentMargin() == 12
        assert widget.viewport().height() >= math.ceil(widget.document().size().height())
        assert widget.horizontalScrollBar().maximum() == 0
    finally:
        if wizard is not None:
            wizard.hide()
            wizard.deleteLater()
        qapp.setStyleSheet(old_sheet)
        qapp.setFont(old_font)
