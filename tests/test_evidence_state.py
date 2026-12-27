# File: tests/test_evidence_state.py
# Purpose: Evidence-page state machine and cross-category isolation (P1-03 / D-03).
# Encoding: UTF-8
"""Regression coverage for deterministic evidence initialization.

The evidence page used to reload suggestions whenever the table happened to be
empty (resurrecting deliberately deleted rows) and kept stale rows across case
category switches. It now tracks per-category state, stashes rows when the
category changes, and marks suggested rows with item data instead of a bare
row index. All data is fictional.
"""

import os

import pytest
from PySide6.QtCore import QItemSelectionModel, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtTest import QTest

from drafts import schema
from helpers import docx_all_text, make_wizard, prepare_case, select_case, set_parties
from presenters.model_builder import build_case_model
from utils.evidence_library import EvidenceLibrary
from views.draft_io import apply_draft, capture_draft, has_meaningful_session

EXPECTED_SUGGESTIONS = {
    "loan": ("借条/借款协议", "银行转账凭证/现金收据", "催款聊天记录/通话录音/催告函"),
    "divorce": ("结婚证/户口本", "出生医学证明", "财产凭证（产证/存折）", "收入证明/银行流水"),
}


def _init(wizard, case_type):
    select_case(wizard, case_type)
    page = wizard.evidence_page
    page.initializePage()
    return page


def _names(page):
    return [page.table.item(r, 0).text() for r in range(page.table.rowCount())]


def _delete_all(page, dialog_recorder):
    dialog_recorder.clear()
    page.table.selectAll()
    page.remove_selected_rows()
    assert page.table.rowCount() == 0


def test_first_visit_loads_category_suggestions(qapp):
    wizard, _ = make_wizard()
    page = _init(wizard, "loan")

    assert tuple(_names(page)) == EXPECTED_SUGGESTIONS["loan"]
    assert page._suggested_count == len(EXPECTED_SUGGESTIONS["loan"])
    assert page.get_case_state() == page.INITIALIZED_WITH_SUGGESTIONS


def test_same_case_reentry_preserves_user_rows(qapp):
    wizard, _ = make_wizard()
    page = _init(wizard, "loan")
    page.add_row("用户补充证据（测试）", "证明目的（测试）", auto_edit=False)

    page.initializePage()  # navigate away and back within the same category

    assert "用户补充证据（测试）" in _names(page)
    assert page.get_case_state() == page.USER_MODIFIED


def test_delete_all_stays_empty_across_reentry(qapp, dialog_recorder):
    wizard, _ = make_wizard()
    page = _init(wizard, "loan")
    _delete_all(page, dialog_recorder)
    assert page.get_case_state() == page.USER_EXPLICITLY_CLEARED

    page.initializePage()  # re-entry must not resurrect deleted suggestions

    assert page.table.rowCount() == 0
    assert page.get_evidence_items() == []
    assert page.get_case_state() == page.USER_EXPLICITLY_CLEARED


def test_editing_a_suggestion_is_preserved(qapp):
    wizard, _ = make_wizard()
    page = _init(wizard, "loan")
    page.table.item(0, 0).setText("修改后的借条（测试）")

    assert page.get_case_state() == page.USER_MODIFIED
    assert page._is_suggested_row(0) is True
    assert page.get_exportable_evidence_items() == []
    assert all("修改后的借条" not in ev.name for ev in build_case_model(wizard).evidences)

    page.initializePage()
    assert _names(page)[0] == "修改后的借条（测试）"
    assert page._is_suggested_row(0) is True
    assert page.get_exportable_evidence_items() == []

    page.confirm_all_suggestions()
    assert page._is_suggested_row(0) is False
    assert ("修改后的借条（测试）", page.table.item(0, 1).text()) in page.get_exportable_evidence_items()
    assert any(ev.name == "修改后的借条（测试）" for ev in build_case_model(wizard).evidences)


def test_confirm_hint_explains_edited_suggestions_stay_suggested(qapp):
    wizard, _ = make_wizard()
    hint = wizard.evidence_page.confirm_hint.text()
    assert "系统建议不代表本人确有该证据" in hint
    assert "修改文字也不会确认" in hint
    assert "本人确有并选择列入" in hint
    assert wizard.evidence_page.confirm_selected_btn.text() == "确认选中列入"
    assert wizard.evidence_page.confirm_suggested_btn.text() == "确认全部列入"
    assert wizard.evidence_page.revoke_confirmation_btn.text() == "撤销选中确认"


def test_selective_confirmation_survives_case_switch_draft_preview_and_export(qapp, tmp_path):
    from docx import Document
    from PySide6.QtWidgets import QTableWidgetSelectionRange

    wizard, _ = make_wizard()
    prepare_case(wizard, "loan")
    page = wizard.evidence_page
    names = _names(page)
    assert not page.confirm_selected_btn.isEnabled()
    page.table.selectRow(2)
    page.table.setRangeSelected(QTableWidgetSelectionRange(0, 0, 0, 1), True)
    assert page.confirm_selected_btn.isEnabled()
    page.confirm_selected_btn.click()
    assert not page.confirm_selected_btn.isEnabled()
    assert page.confirm_suggested_btn.isEnabled()
    assert page._suggested_count == 1
    assert "已确认 2 项" in page.summary_label.text()
    assert "待确认" in page.table.verticalHeaderItem(1).text()
    assert "已确认" in page.table.verticalHeaderItem(2).text()
    selected_names = [names[0], names[2]]
    _init(wizard, "divorce")
    assert not page.get_exportable_evidence_items()
    _init(wizard, "loan")
    assert [name for name, _ in page.get_exportable_evidence_items()] == selected_names
    draft = schema.validate_document(capture_draft(wizard, resume_page="evidence"))
    restored, presenter = make_wizard()
    restored.restart()
    apply_draft(restored, draft)
    assert restored.currentId() == restored.PAGE_EVIDENCE
    assert restored.evidence_page._suggested_count == 1
    assert [ev.name for ev in build_case_model(restored).evidences] == selected_names
    restored.next()
    assert restored.currentId() == restored.PAGE_EXPORT
    page = restored.export_page
    page._preview_tabs["evidence"].click()
    text = page.inline_preview.toPlainText()
    assert text.index(names[0]) < text.index(names[2])
    assert names[1] not in text
    page.output_dir = str(tmp_path)
    assert presenter.attempt_finish() == presenter.FINISH_SUCCESS
    table = Document(next(tmp_path.rglob("*证据清单.docx"))).tables[0]
    assert [row.cells[1].text for row in table.rows[1:]] == selected_names


def _select_single_evidence_row(page, row):
    # A programmatic single-row fixture must not emulate Ctrl/Shift ranges
    # from keyboard modifiers left by other GUI tests.
    selection = page.table.selectionModel()
    flags = QItemSelectionModel.SelectionFlag
    selection.setCurrentIndex(page.table.model().index(row, 0), flags.ClearAndSelect | flags.Rows)
    assert [index.row() for index in selection.selectedRows()] == [row]


def test_evidence_action_state_after_move_delete_clear_and_mixed_selection(qapp):
    wizard, _ = make_wizard()
    page = _init(wizard, "loan")
    _select_single_evidence_row(page, 1)
    page.confirm_selected_btn.click()
    assert page.move_selected_row(-1)
    assert [index.row() for index in page.table.selectionModel().selectedRows()] == [0]
    assert page.table.currentRow() == 0
    assert "已确认" in page.table.verticalHeaderItem(0).text()
    assert "待确认" in page.table.verticalHeaderItem(1).text()
    assert not page.confirm_selected_btn.isEnabled()
    _select_single_evidence_row(page, 1)
    page.remove_selected_rows()
    assert page._suggested_count == 1
    page.add_row(auto_edit=False)
    assert "空白" in page.table.verticalHeaderItem(2).text()
    page.table.selectAll()
    page.confirm_selected_btn.click()
    assert page._suggested_count == 0
    assert "已确认 2 项" in page.summary_label.text()
    assert not page.confirm_suggested_btn.isEnabled()
    assert not page.confirm_selected_btn.isEnabled()
    page.clear_all_rows()
    assert not page.confirm_suggested_btn.isEnabled()
    assert not page.confirm_selected_btn.isEnabled()
    assert page.get_case_state() == page.USER_EXPLICITLY_CLEARED


@pytest.mark.parametrize(
    ("key", "modifier"),
    [
        (Qt.Key.Key_Control, Qt.KeyboardModifier.ControlModifier),
        (Qt.Key.Key_Shift, Qt.KeyboardModifier.ShiftModifier),
    ],
    ids=["ctrl-held", "shift-held"],
)
@pytest.mark.parametrize("source,target", [(1, 0), (1, 2)], ids=["up", "down"])
@pytest.mark.parametrize("confirmed", [False, True], ids=["pending", "confirmed"])
def test_evidence_move_preserves_single_row_selection_with_held_modifier(
    qapp, key, modifier, source, target, confirmed,
):
    wizard, _ = make_wizard()
    page = _init(wizard, "loan")
    table = page.table
    _select_single_evidence_row(page, source)
    if confirmed:
        page.confirm_selected_btn.click()
    before = page.get_evidence_items()
    before_export = page.get_exportable_evidence_items()
    expected = list(before)
    expected[source], expected[target] = expected[target], expected[source]

    # A real held modifier, not a mocked widget: selectRow() in Qt's
    # ExtendedSelection mode used to extend/toggle the selection during a
    # programmatic move, enabling confirmation/deletion for a second row.
    QTest.keyPress(table, key, modifier)
    try:
        assert QGuiApplication.keyboardModifiers() & modifier
        assert page.move_selected_row(target - source)
        assert [index.row() for index in table.selectionModel().selectedRows()] == [target]
        assert sorted((index.row(), index.column()) for index in table.selectedIndexes()) == [
            (target, 0), (target, 1),
        ]
        assert table.currentRow() == target
        assert page.get_evidence_items() == expected
        assert page.get_exportable_evidence_items() == before_export
        assert page._suggested_count == 3 - int(confirmed)
        assert page._is_suggested_row(target) is not confirmed
        assert page._is_suggested_row(source)
        assert page.confirm_selected_btn.isEnabled() is not confirmed
        assert page.revoke_confirmation_btn.isEnabled() is confirmed
        assert page.confirm_suggested_btn.isEnabled()
        assert page.remove_row_btn.isEnabled()
        assert page.read_row_btn.isEnabled()
        assert page.move_up_btn.isEnabled() == (target > 0)
        assert page.move_down_btn.isEnabled() == (target < table.rowCount() - 1)
    finally:
        QTest.keyRelease(table, key, Qt.KeyboardModifier.NoModifier)

    # Users can still explicitly select another row; the move itself must
    # not create a mixed selection as a side effect of the held modifier.
    flags = QItemSelectionModel.SelectionFlag
    table.selectionModel().select(table.model().index(source, 0), flags.Select | flags.Rows)
    assert {index.row() for index in table.selectionModel().selectedRows()} == {source, target}
    assert not page.move_up_btn.isEnabled()
    assert not page.move_down_btn.isEnabled()
    assert page.confirm_selected_btn.isEnabled()


def test_case_switch_before_evidence_visit_isolates_draft_model_preview_and_word(qapp, tmp_path):
    from docx import Document
    from helpers import fill_case_facts

    wizard, presenter = make_wizard()
    prepare_case(wizard, "loan")
    page = wizard.evidence_page
    loan = "借贷专用（虚构）"
    divorce = "离婚专用（虚构）"
    page.add_row(" " + loan + " ", " 证明甲 ", auto_edit=False)
    page.add_row(" ", "", auto_edit=False)
    loan_snapshot = page.snapshot_evidence("loan")
    select_case(wizard, "divorce")
    fill_case_facts(wizard, "divorce")
    # The hidden table still belongs to the previous category.
    assert capture_draft(wizard, "divorce_claim")["evidence"]["rows"] == []
    assert page.get_case_state() is None
    assert page.get_evidence_items() == []
    assert build_case_model(wizard).evidences == []
    assert page.snapshot_evidence("loan") == loan_snapshot

    page.initializePage()
    page.add_row(divorce, "证明乙", auto_edit=False)
    select_case(wizard, "loan")
    assert capture_draft(wizard, "loan_claim")["evidence"] == loan_snapshot
    assert page.get_case_state() == page.USER_MODIFIED
    assert [name for name, _ in page.get_evidence_items()] == [*EXPECTED_SUGGESTIONS["loan"], loan]
    assert page.get_exportable_evidence_items() == [(loan, "证明甲")]
    assert [item.name for item in build_case_model(wizard).evidences] == [loan]
    export = wizard.export_page
    export.initializePage()
    export._preview_tabs["evidence"].click()
    preview = export.inline_preview.toPlainText()
    assert loan in preview and divorce not in preview
    export.output_dir = str(tmp_path)
    assert presenter.attempt_finish() == presenter.FINISH_SUCCESS
    table = Document(next(tmp_path.rglob("*证据清单.docx"))).tables[0]
    assert [row.cells[1].text for row in table.rows[1:]] == [loan]
    assert page._loaded_case_type == "divorce"
    assert divorce in _names(page)


def test_demo_clear_and_direct_add_after_switch_never_edit_previous_category(qapp):
    wizard, _ = make_wizard()
    prepare_case(wizard, "loan")
    page = wizard.evidence_page
    page.add_row("借贷记录（虚构）", "证明甲", auto_edit=False)
    before = page.snapshot_evidence("loan")
    select_case(wizard, "divorce")
    wizard.fill_template_data(notify=False)
    assert page.snapshot_evidence("loan") == before
    assert page.snapshot_evidence("divorce") == {
        "state": page.USER_EXPLICITLY_CLEARED, "rows": [],
    }

    select_case(wizard, "property")
    page.add_row("物业记录（虚构）", "证明乙", auto_edit=False)
    assert _names(page) == ["物业记录（虚构）"]
    page.initializePage()
    assert _names(page) == ["物业记录（虚构）"]
    assert page.get_exportable_evidence_items() == [("物业记录（虚构）", "证明乙")]
    assert page.snapshot_evidence("divorce")["rows"] == []
    assert _init(wizard, "loan").snapshot_evidence("loan") == before


def test_selection_actions_cannot_apply_a_hidden_cases_selection(qapp):
    wizard, _ = make_wizard()
    prepare_case(wizard, "loan")
    page = wizard.evidence_page
    before = page.snapshot_evidence("loan")
    for action in (page.confirm_selected_suggestions, page.confirm_all_suggestions,
                   page.remove_selected_rows, lambda: page.move_selected_row(1)):
        page.table.selectRow(0)
        select_case(wizard, "divorce")
        action()
        assert not page.get_exportable_evidence_items()
        assert tuple(_names(page)) == EXPECTED_SUGGESTIONS["divorce"]
        assert _init(wizard, "loan").snapshot_evidence("loan") == before


def test_case_switch_does_not_leak_suggestions_across_categories(qapp):
    wizard, _ = make_wizard()
    page = _init(wizard, "loan")
    assert "借条/借款协议" in _names(page)

    page2 = _init(wizard, "divorce")

    assert tuple(_names(page2)) == EXPECTED_SUGGESTIONS["divorce"]
    assert not any("借条" in name for name in _names(page2))
    assert page2._suggested_count == len(EXPECTED_SUGGESTIONS["divorce"])


def test_switching_back_restores_previous_category_edits(qapp):
    wizard, _ = make_wizard()
    page = _init(wizard, "loan")
    page.add_row("用户补充证据（测试）", "证明目的（测试）", auto_edit=False)
    loan_rows = _names(page)

    _init(wizard, "divorce")
    assert "用户补充证据（测试）" not in _names(page)
    _init(wizard, "loan")

    assert _names(page) == loan_rows
    assert page.get_case_state() == page.USER_MODIFIED


def test_multi_category_switching_is_deterministic(qapp):
    wizard, _ = make_wizard()
    page = _init(wizard, "loan")
    page.add_row("借贷专用补充（测试）", "", auto_edit=False)

    for case_type in ("contract", "labor", "divorce", "property", "loan"):
        _init(wizard, case_type)

    names = _names(page)
    assert tuple(names[:3]) == EXPECTED_SUGGESTIONS["loan"]
    assert "借贷专用补充（测试）" in names
    assert page._suggested_count == len(EXPECTED_SUGGESTIONS["loan"])


def test_suggested_identity_survives_arbitrary_deletions(qapp):
    """Row index alone must not decide suggested status after deletions."""
    wizard, _ = make_wizard()
    page = _init(wizard, "loan")

    page.table.selectRow(0)
    page.remove_selected_rows()  # delete the first suggested row (confirmed)
    assert page._suggested_count == 2

    page.add_row("用户证据（测试）", "", auto_edit=False)
    assert page._suggested_count == 2
    # The remaining suggested rows keep their tint; the user row does not.
    assert page._is_suggested_row(0) and page._is_suggested_row(1)
    assert not page._is_suggested_row(2)

    page.table.selectRow(1)
    page.remove_selected_rows()
    assert page._suggested_count == 1
    assert not page._is_suggested_row(1)


def test_suggested_evidence_is_not_exported_until_confirmed(qapp):
    wizard, _ = make_wizard()
    prepare_case(wizard, "loan")
    page = wizard.evidence_page

    assert page.get_exportable_evidence_items() == []
    model = build_case_model(wizard)
    assert all("借条" not in ev.name for ev in model.evidences)

    page.add_row("用户补充证据（测试）", "证明目的（测试）", auto_edit=False)
    assert ("用户补充证据（测试）", "证明目的（测试）") in page.get_exportable_evidence_items()

    page.confirm_all_suggestions()
    assert page._suggested_count == 0
    assert len(page.get_exportable_evidence_items()) == len(EXPECTED_SUGGESTIONS["loan"]) + 1
    model = build_case_model(wizard)
    assert any("借条" in ev.name for ev in model.evidences)


def test_intentionally_empty_evidence_list_exports_empty(qapp, monkeypatch, tmp_path, dialog_recorder):
    """The evidence list document must reflect a deliberate empty selection."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setattr(os.path, "expanduser", lambda *a, **k: str(home))

    wizard, presenter = make_wizard()
    prepare_case(wizard, "loan")
    _delete_all(wizard.evidence_page, dialog_recorder)

    presenter.on_wizard_accepted()

    docs = sorted((home / "Desktop").rglob("*.docx"))
    assert len(docs) == 3
    evidence = next(d for d in docs if "证据清单" in d.name)
    text = docx_all_text(evidence)
    assert "证据名称" in text  # header intact
    for suggested in EXPECTED_SUGGESTIONS["loan"]:
        assert suggested not in text, f"deleted suggestion {suggested!r} reappeared"


def test_contract_optional_acceptance_suggestion_requires_confirmation(
    qapp, monkeypatch, tmp_path
):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setattr(os.path, "expanduser", lambda *a, **k: str(home))

    wizard, presenter = make_wizard()
    prepare_case(wizard, "contract")
    page = wizard.evidence_page
    assert "验收单/质量异议沟通记录（如有）" in _names(page)
    assert page.get_exportable_evidence_items() == []

    page.confirm_all_suggestions()
    assert any(
        name == "验收单/质量异议沟通记录（如有）"
        for name, _ in page.get_exportable_evidence_items()
    )

    presenter.on_wizard_accepted()
    docs = sorted((home / "Desktop").rglob("*.docx"))
    evidence_doc = next(d for d in docs if "证据清单" in d.name)
    assert "验收单/质量异议沟通记录（如有）" in docx_all_text(evidence_doc)


def test_divorce_child_support_suggestion_tracks_input_and_respects_user_state(
    qapp, monkeypatch, tmp_path, dialog_recorder
):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setattr(os.path, "expanduser", lambda *a, **k: str(home))

    support_name = "子女抚养实际支出票据（教育、医疗、生活等，如有）"
    wizard, presenter = make_wizard()
    select_case(wizard, "divorce")
    set_parties(wizard)
    divorce_page = wizard.divorce_claim_page
    divorce_page.marriage_date.setText("2018-05-20")
    divorce_page.child_name.setText("测试子女")
    divorce_page.support_monthly.setText("")
    divorce_page.court_name.setText("北京市朝阳区人民法院")

    page = wizard.evidence_page
    page.initializePage()
    assert support_name not in _names(page)

    # Zero support amount still does not trigger the receipt suggestion.
    divorce_page.support_monthly.setText("0")
    page.initializePage()
    assert support_name not in _names(page)

    # Positive support amount refreshes untouched suggestions on re-entry.
    divorce_page.support_monthly.setText("3000")
    page.initializePage()
    assert support_name in _names(page)
    assert page.get_exportable_evidence_items() == []

    # Removing the support amount hides it again while still untouched.
    divorce_page.support_monthly.setText("")
    page.initializePage()
    assert support_name not in _names(page)

    # Restore positive support, confirm, and verify export contains it.
    divorce_page.support_monthly.setText("3000")
    page.initializePage()
    assert support_name in _names(page)
    page.confirm_all_suggestions()
    assert page.get_case_state() == page.USER_MODIFIED

    # Once modified, changing support amount back does not overwrite user rows.
    divorce_page.support_monthly.setText("")
    page.initializePage()
    assert support_name in _names(page)

    presenter.on_wizard_accepted()
    docs = sorted((home / "Desktop").rglob("*.docx"))
    evidence_doc = next(d for d in docs if "证据清单" in d.name)
    assert support_name in docx_all_text(evidence_doc)

    # Deliberately cleared table must stay empty even if support amount changes.
    _delete_all(page, dialog_recorder)
    assert page.get_case_state() == page.USER_EXPLICITLY_CLEARED
    divorce_page.support_monthly.setText("4000")
    page.initializePage()
    assert page.table.rowCount() == 0
    assert page.get_case_state() == page.USER_EXPLICITLY_CLEARED


def test_browsing_loan_contract_loan_does_not_mark_evidence_modified(qapp):
    wizard, _ = make_wizard()
    page = _init(wizard, "loan")
    assert page.get_case_state("loan") == page.INITIALIZED_WITH_SUGGESTIONS

    _init(wizard, "contract")
    assert page.get_case_state("contract") == page.INITIALIZED_WITH_SUGGESTIONS

    _init(wizard, "loan")
    assert page.get_case_state("loan") == page.INITIALIZED_WITH_SUGGESTIONS
    assert page.has_user_evidence() is False
    assert has_meaningful_session(wizard) is False
    assert page._suggested_count == len(EXPECTED_SUGGESTIONS["loan"])


def test_all_four_evidence_states_survive_category_switches(qapp, dialog_recorder):
    wizard, _ = make_wizard()
    page = wizard.evidence_page
    assert page.get_case_state("property") is None

    # loan -> untouched suggestions
    _init(wizard, "loan")
    assert page.get_case_state("loan") == page.INITIALIZED_WITH_SUGGESTIONS

    # contract -> user modified
    _init(wizard, "contract")
    page.add_row("买卖补充证据（测试）", "证明履约", auto_edit=False)
    assert page.get_case_state("contract") == page.USER_MODIFIED

    # divorce -> explicitly cleared
    _init(wizard, "divorce")
    _delete_all(page, dialog_recorder)
    assert page.get_case_state("divorce") == page.USER_EXPLICITLY_CLEARED

    # Switching back preserves each category's exact state without leaking.
    _init(wizard, "loan")
    assert page.get_case_state("loan") == page.INITIALIZED_WITH_SUGGESTIONS
    assert tuple(_names(page)) == EXPECTED_SUGGESTIONS["loan"]

    _init(wizard, "contract")
    assert page.get_case_state("contract") == page.USER_MODIFIED
    assert "买卖补充证据（测试）" in _names(page)

    _init(wizard, "divorce")
    assert page.get_case_state("divorce") == page.USER_EXPLICITLY_CLEARED
    assert page.table.rowCount() == 0


def test_linked_evidence_candidates_require_explicit_opt_in_and_recompute(
    qapp, monkeypatch, tmp_path, dialog_recorder
):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setattr(os.path, "expanduser", lambda *a, **k: str(home))

    wizard, presenter = make_wizard()
    prepare_case(wizard, "loan", with_evidence=False)
    page = wizard.evidence_page
    linked_name = "委托代理合同、律师费发票及付款凭证"

    # Bare keyword or negative statement must not trigger candidates.
    wizard.loan_claim_page.extra_claims.setPlainText("暂不主张律师费；仅提示需请律师。")
    page.initializePage()
    assert page.linked_candidates_box.isHidden() is True

    # Quick-filled lawyer-fee claim triggers candidate without auto-adding to table.
    wizard.loan_claim_page.extra_claims.setPlainText(
        "判令被告支付原告律师费人民币5000.00元（依据：借款协议约定）；"
    )
    page.initializePage()
    assert page.linked_candidates_box.isHidden() is False
    assert linked_name not in _names(page)

    # Going back and removing the claim recomputes and hides the candidate.
    wizard.loan_claim_page.extra_claims.setPlainText("")
    page.initializePage()
    assert page.linked_candidates_box.isHidden() is True

    # Switching to contract with a quick claim shows candidate; switching to divorce hides it.
    select_case(wizard, "contract")
    wizard.contract_claim_page.extra_claims.setPlainText(
        "判令被告支付原告律师费人民币6000.00元（依据：双方合同约定）；"
    )
    page.initializePage()
    assert page.linked_candidates_box.isHidden() is False

    select_case(wizard, "divorce")
    wizard.divorce_claim_page.extra_claims.setPlainText(
        "判令被告支付原告律师费人民币6000.00元（依据：双方协议约定）；"
    )
    page.initializePage()
    assert page.linked_candidates_box.isHidden() is True

    # Switch back to loan with lawyer-fee claim, explicitly clear table, and verify
    # re-entry stays empty until user checks and adds the candidate.
    select_case(wizard, "loan")
    wizard.loan_claim_page.extra_claims.setPlainText(
        "判令被告支付原告律师费人民币5000.00元（依据：借款协议约定）；"
    )
    page.initializePage()
    _delete_all(page, dialog_recorder)
    assert page.table.rowCount() == 0
    assert page.linked_candidates_box.isHidden() is False
    page.initializePage()
    assert page.table.rowCount() == 0

    # User explicitly checks and adds the linked candidate.
    checkbox, _, _ = page._linked_candidate_checks[0]
    assert checkbox.isEnabled() is True
    checkbox.setChecked(True)
    added = page.add_selected_linked_candidates()
    assert added == 1
    assert _names(page) == [linked_name]
    assert page._is_suggested_row(0) is False
    assert checkbox.isEnabled() is False

    # Adding again does not create duplicates.
    checkbox.setChecked(True)
    assert page.add_selected_linked_candidates() == 0
    assert _names(page) == [linked_name]

    # Confirmed linked evidence exports to DOCX.
    presenter.on_wizard_accepted()
    docs = sorted((home / "Desktop").rglob("*.docx"))
    evidence_doc = next(d for d in docs if "证据清单" in d.name)
    assert linked_name in docx_all_text(evidence_doc)


def test_linked_evidence_candidate_deduplicates_against_existing_row_name(qapp):
    wizard, _ = make_wizard()
    prepare_case(wizard, "contract", with_evidence=False)
    wizard.contract_claim_page.extra_claims.setPlainText(
        "判令被告支付原告律师费人民币3000.00元（依据：双方合同约定）；"
    )
    page = wizard.evidence_page
    page.initializePage()
    page.add_row("委托代理合同、律师费发票及付款凭证", "已有自定义说明", auto_edit=False)

    checkbox, _, _ = page._linked_candidate_checks[0]
    assert checkbox.isEnabled() is False
    assert page.add_selected_linked_candidates() == 0


def test_linked_evidence_respects_50_row_limit_and_draft_roundtrip(
    qapp, monkeypatch, dialog_recorder
):
    monkeypatch.setattr(
        EvidenceLibrary,
        "get_linked_evidence_candidates",
        staticmethod(
            lambda case_type, claims: [
                ("关联候选证据一（测试）", "证明目的1"),
                ("关联候选证据二（测试）", "证明目的2"),
            ]
        ),
    )

    wizard, _ = make_wizard()
    prepare_case(wizard, "loan")
    page = wizard.evidence_page

    # Fill table up to 49 rows (MAX_EVIDENCE_ROWS - 1).
    while page.table.rowCount() < schema.MAX_EVIDENCE_ROWS - 1:
        page.add_row(f"测试证据_{page.table.rowCount() + 1}", "证明目的", auto_edit=False)
    assert page.table.rowCount() == 49

    # Check both candidates: only 1 may be added to reach 50 rows.
    for cb, _, _ in page._linked_candidate_checks:
        cb.setChecked(True)
    dialog_recorder.clear()
    added = page.add_selected_linked_candidates()
    assert added == 1
    assert page.table.rowCount() == 50
    assert "关联候选证据一（测试）" in _names(page)
    assert "关联候选证据二（测试）" not in _names(page)
    assert any(item["kind"] == "warning" for item in dialog_recorder)

    # At 50 rows, attempting to add row 51 warns and keeps table at 50 rows.
    dialog_recorder.clear()
    page._linked_candidate_checks[1][0].setChecked(True)
    assert page.add_selected_linked_candidates() == 0
    assert page.table.rowCount() == 50
    assert any(item["kind"] == "warning" for item in dialog_recorder)

    dialog_recorder.clear()
    page._on_add_blank_row()
    assert page.table.rowCount() == 50
    assert any(item["kind"] == "warning" for item in dialog_recorder)

    # The 50-row table remains valid for draft capture and restore.
    doc = schema.validate_document(capture_draft(wizard, resume_page="evidence"))
    restored, _ = make_wizard()
    apply_draft(restored, doc)
    assert restored.evidence_page.table.rowCount() == 50
