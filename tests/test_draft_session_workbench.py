"""Content-based, single-case draft checkpoints and loss-safe transitions."""

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QFileDialog, QMessageBox
import pytest

from drafts import load_draft, save_draft, validate_document
from drafts.errors import ProtectionFailed
from helpers import make_wizard, prepare_case, select_case
from presenters.draft_presenter import DraftPresenter
from test_profiles import _RoundtripProtector
from views import dialogs
from views.draft_io import capture_draft


def _workspace(monkeypatch, path):
    wizard, presenter = make_wizard()
    prepare_case(wizard, "loan")
    drafts = DraftPresenter(wizard, presenter, protector=_RoundtripProtector())
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **kw: (str(path), ""))
    return wizard, presenter, drafts


def test_save_ctrl_s_edit_revert_and_clean_exit(qapp, tmp_path, isolated_home, monkeypatch):
    path = tmp_path / "synthetic.cfdraft"
    wizard, _, drafts = _workspace(monkeypatch, path)
    wizard.show()
    qapp.processEvents()
    state = wizard.refresh_draft_status()
    assert state.dirty and state.selected == "loan"
    field = wizard.loan_claim_page.principal
    value = field.text()
    field.setFocus()
    QTest.keyClick(wizard, Qt.Key.Key_S, Qt.KeyboardModifier.ControlModifier)
    qapp.processEvents()
    assert path.exists()
    assert not wizard.refresh_draft_status().dirty
    assert wizard.refresh_draft_status().state == "saved"
    assert drafts._default_file_path() == str(path)

    field.setText("12345")
    assert wizard.refresh_draft_status().dirty
    assert "未保存" in wizard._last_draft_status
    field.setText(value)
    assert not wizard.refresh_draft_status().dirty
    wizard.export_page.court_fee_custom_input.setText("777")
    assert not wizard.refresh_draft_status().dirty  # non-persistent trial input
    monkeypatch.setattr(dialogs, "unsaved_choice", lambda *a: pytest.fail("clean exit asked to discard"))
    assert wizard.close()
    assert not wizard._draft_status_timer.isActive()


def test_hidden_case_save_is_partial_then_second_case_save_is_clean(qapp, tmp_path, isolated_home, monkeypatch):
    a, b = tmp_path / "loan.cfdraft", tmp_path / "contract.cfdraft"
    wizard, _, drafts = _workspace(monkeypatch, b)
    wizard.loan_claim_page.principal.setText("55555")
    loan_before = capture_draft(wizard)
    select_case(wizard, "contract")
    wizard.contract_claim_page.unpaid_amount.setText("22222")
    state = wizard.refresh_draft_status()
    assert state.dirty_cases == {"loan", "contract"}
    assert drafts.save_draft()
    assert wizard.refresh_draft_status().hidden_dirty == {"loan"}
    assert wizard._last_draft_status == "当前案由已保存，其他案由仍有未保存内容"
    assert load_draft(b, protector=drafts._protector).case_type == "contract"
    assert not a.exists()
    before_bytes = b.read_bytes()
    monkeypatch.setattr(dialogs, "unsaved_choice", lambda *a: "save")
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **kw: pytest.fail("clean case should not save again"))
    assert not drafts._guard_leave("退出确认")
    assert wizard.refresh_draft_status().hidden_dirty == {"loan"}
    assert b.read_bytes() == before_bytes

    select_case(wizard, "loan")
    assert capture_draft(wizard)["fields"] == loan_before["fields"]
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args, **kw: (str(a), ""))
    assert drafts.save_draft()
    assert not wizard.refresh_draft_status().dirty
    assert load_draft(a, protector=drafts._protector).fields["principal"] == "55555"
    assert load_draft(b, protector=drafts._protector).fields["c_unpaid_amount"] == "22222"


def test_overwriting_same_path_invalidates_previous_case_checkpoint(qapp, tmp_path, isolated_home, monkeypatch):
    path = tmp_path / "same.cfdraft"
    wizard, _, drafts = _workspace(monkeypatch, path)
    assert drafts.save_draft()
    select_case(wizard, "contract")
    wizard.contract_claim_page.unpaid_amount.setText("13579")
    assert drafts.save_draft()
    assert wizard.refresh_draft_status().hidden_dirty == {"loan"}
    select_case(wizard, "loan")
    state = wizard.refresh_draft_status()
    assert state.dirty and state.selected_path is None
    assert load_draft(path, protector=drafts._protector).case_type == "contract"


def test_open_save_same_source_blocked_and_cancel_retains_session(qapp, tmp_path, isolated_home, monkeypatch):
    target = tmp_path / "target.cfdraft"
    wizard, presenter, drafts = _workspace(monkeypatch, target)
    target_wizard, _ = make_wizard()
    prepare_case(target_wizard, "contract")
    save_draft(target, validate_document(capture_draft(target_wizard)), protector=drafts._protector)
    source_bytes = target.read_bytes()
    before = capture_draft(wizard)
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a, **kw: (str(target), ""))
    monkeypatch.setattr(dialogs, "unsaved_choice", lambda *a: "save")
    assert not drafts.open_draft()
    assert drafts.wizard is presenter.view is wizard
    assert capture_draft(wizard) == before
    assert target.read_bytes() == source_bytes
    assert wizard.refresh_draft_status().state == "failed"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **kw: ("", ""))
    assert not drafts.open_draft()
    assert target.read_bytes() == source_bytes
    assert capture_draft(wizard) == before
    assert wizard.refresh_draft_status().state == "cancelled"


def test_failed_save_and_exit_leaves_live_source_bytes(qapp, tmp_path, isolated_home, monkeypatch):
    path = tmp_path / "saved.cfdraft"
    wizard, _, drafts = _workspace(monkeypatch, path)
    assert drafts.save_draft()
    source_bytes = path.read_bytes()
    wizard.loan_claim_page.principal.setText("99999")
    before = capture_draft(wizard)
    def fail(_):
        raise ProtectionFailed("synthetic encryption failure")
    monkeypatch.setattr(drafts._protector, "protect", fail)
    monkeypatch.setattr(dialogs, "unsaved_choice", lambda *a: "save")
    assert not drafts._guard_leave("退出确认")
    assert path.read_bytes() == source_bytes
    assert capture_draft(wizard) == before
    assert wizard.refresh_draft_status().dirty


def test_unsaved_dialog_safe_default_and_escape(qapp):
    box = dialogs._unsaved_box(None, "退出确认", "测试")
    buttons = QMessageBox.StandardButton
    assert box.defaultButton() is box.button(buttons.Cancel)
    assert box.escapeButton() is box.button(buttons.Cancel)
    assert box.button(buttons.Save).text() == "保存草稿"
    assert box.button(buttons.Discard).text() == "不保存并继续"
    box.deleteLater()


def test_pending_evidence_editor_is_dirty_without_timer_mutation_and_ctrl_s_commits(qapp, tmp_path, isolated_home, monkeypatch):
    path = tmp_path / "pending.cfdraft"
    wizard, _, drafts = _workspace(monkeypatch, path)
    wizard.setCurrentId(wizard.PAGE_EVIDENCE)
    wizard.show()
    qapp.processEvents()
    page = wizard.evidence_page
    page.confirm_all_suggestions()
    assert drafts.save_draft()
    table = page.table
    item = table.item(0, 0)
    old = item.text()
    table.setCurrentItem(item)
    table.editItem(item)
    qapp.processEvents()
    editor = qapp.focusWidget()
    assert editor.parentWidget() is table.viewport()
    editor.selectAll()
    QTest.keyClicks(editor, "Synthetic edited evidence")
    qapp.processEvents()
    assert item.text() == old
    assert wizard.refresh_draft_status().dirty
    assert item.text() == old  # polling does not commit or close an editor
    monkeypatch.setattr(dialogs, "unsaved_choice", lambda *a: "cancel")
    assert not drafts._guard_leave("退出确认")
    assert item.text() == old and editor.text() == "Synthetic edited evidence"
    QTest.keyClick(editor, Qt.Key.Key_S, Qt.KeyboardModifier.ControlModifier)
    qapp.processEvents()
    assert item.text() == "Synthetic edited evidence"
    assert load_draft(path, protector=drafts._protector).evidence_rows[0]["name"] == item.text()
    assert not wizard.refresh_draft_status().dirty


def test_hidden_dynamic_rows_and_evidence_are_fingerprinted_without_switching(qapp, tmp_path, isolated_home, monkeypatch):
    path = tmp_path / "loan.cfdraft"
    wizard, _, drafts = _workspace(monkeypatch, path)
    assert drafts.save_draft()
    # Retained rental obligations are not on the active page and association
    # identity comes from the existing draft adapter, never a visual row index.
    wizard.rental_claim_page.restore_obligation_rows([{"scope": "Synthetic obligation"}])
    assert "rental" in wizard.refresh_draft_status().hidden_dirty
    loan_before = capture_draft(wizard)
    select_case(wizard, "contract")
    wizard.evidence_page.initializePage()
    wizard.evidence_page.add_row("Synthetic evidence", "Synthetic purpose", auto_edit=False)
    wizard.contract_claim_page.unpaid_amount.setText("24680")
    contract_before = capture_draft(wizard)
    select_case(wizard, "loan")
    original_page = wizard.currentId()
    state = wizard.refresh_draft_status()
    assert state.hidden_dirty == {"rental", "contract"}
    assert wizard.currentId() == original_page and wizard.field("case_type") == "loan"
    assert capture_draft(wizard) == loan_before
    select_case(wizard, "contract")
    assert capture_draft(wizard)["evidence"] == contract_before["evidence"]
    assert capture_draft(wizard)["fields"] == contract_before["fields"]

def test_rapid_edit_and_failed_save_retire_previous_real_success(qapp, tmp_path, isolated_home, monkeypatch, real_toasts):
    path = tmp_path / "saved.cfdraft"
    wizard, _, drafts = _workspace(monkeypatch, path)
    wizard.show()
    qapp.processEvents()
    assert drafts.save_draft()
    source = path.read_bytes()
    def visible_success():
        return [t for t in wizard.findChildren(real_toasts.Toast)
                if t.isVisible() and t.accessibleName() == "草稿已保存"]
    assert len(visible_success()) == 1
    assert not wizard.refresh_draft_status().dirty
    assert len(visible_success()) == 1  # clean observation is not over-dismissed
    wizard.loan_claim_page.principal.setText("999999")
    # Exercise the same observation as the workbench's timer.
    assert wizard.refresh_draft_status().dirty
    assert not visible_success()
    monkeypatch.setattr(QFileDialog, "getSaveFileName",
                        lambda *a, **k: (str(tmp_path / "missing" / "new.cfdraft"), ""))
    assert not drafts.save_draft()
    assert not visible_success()
    assert wizard.refresh_draft_status().state == "failed"
    assert path.read_bytes() == source
    assert wizard.loan_claim_page.principal.text() == "999999"


def test_new_draft_action_retires_only_draft_confirmation(qapp, tmp_path, isolated_home, monkeypatch, real_toasts):
    path = tmp_path / "saved.cfdraft"
    wizard, _, drafts = _workspace(monkeypatch, path)
    wizard.show()
    qapp.processEvents()
    assert drafts.save_draft()
    def visible_success():
        return [t for t in wizard.findChildren(real_toasts.Toast)
                if t.isVisible() and t.accessibleName() == "草稿已保存"]
    assert len(visible_success()) == 1
    # A cancelled open must not leave the former save confirmation on screen.
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a, **k: ("", ""))
    assert not drafts.open_draft()
    assert not visible_success()
    assert not wizard.refresh_draft_status().dirty
    assert drafts.save_draft()
    assert len(visible_success()) == 1
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: ("", ""))
    assert not drafts.save_draft()
    assert not visible_success()
    assert wizard.refresh_draft_status().state == "cancelled"
    # A different feature's transient message is not cancelled by a draft
    # observation/change or by a cancelled draft operation.
    other = real_toasts.show_toast(wizard, "其他操作提示", "仅测试", duration_ms=0)
    wizard.loan_claim_page.principal.setText("654321")
    assert wizard.refresh_draft_status().dirty
    assert other.isVisible()
    assert not drafts.open_draft()
    assert other.isVisible()
