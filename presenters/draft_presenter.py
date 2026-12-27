# File: presenters/draft_presenter.py
# Purpose: Orchestrates explicit draft save/open between the wizard and storage.
# Encoding: UTF-8
"""User-initiated draft save and open.

This layer owns everything the user sees and everything that changes the
application state; it deliberately contains no cryptography, no JSON and no
widget field knowledge:

* ``drafts`` validates and encrypts,
* ``views.draft_io`` reads and writes the wizard's widgets,
* this presenter decides *when* those happen, asks for confirmation, and swaps
  in a fully restored wizard only after a load has completely succeeded.

Disk writes are strictly manual. The optional Save choice on exit or replacement
uses the same sensitive-save and destination confirmations as 保存草稿. A timer
only inspects in-memory draft status; mere edits, navigation or closing without
an explicit Save choice never write a draft to disk.
"""

import datetime
import os

from PySide6.QtWidgets import QFileDialog

from drafts import (
    DRAFT_EXTENSION,
    DRAFT_FILE_FILTER,
    DraftError,
    DraftFileTooLargeError,
    load_draft,
    save_draft,
    validate_document,
)
from presenters.model_builder import is_supported_case_type
from views import dialogs
from views import toast as toast_view
from views.draft_io import (
    apply_draft,
    canonical_draft_path,
    capture_draft,
    commit_pending_table_edits,
    page_name,
)
from views.widgets import CASE_TYPE_LABELS


class DraftPresenter:
    """Wires the wizard's 保存草稿 / 打开草稿 actions to encrypted storage."""

    SAVE_TITLE = "保存草稿"
    OPEN_TITLE = "打开草稿"

    def __init__(self, wizard, presenter, wizard_factory=None, protector=None):
        self.presenter = presenter
        self._wizard_factory = wizard_factory or self._default_wizard_factory
        self._protector = protector
        self._replacement_source = None
        self.wizard = None
        self.attach(wizard)

    # ------------------------------------------------------------------ #
    # Wiring
    # ------------------------------------------------------------------ #

    def attach(self, wizard):
        """Connect the draft actions of *wizard* (idempotent per wizard).

        The wizard re-emits the per-page button clicks as two signals, so one
        connection covers every page. Uniqueness is enforced by identity rather
        than ``Qt.UniqueConnection``: PySide6 silently drops a UniqueConnection
        to a Python bound method, which left the 保存草稿 / 打开草稿 buttons
        wired to nothing. Re-attaching the same wizard is a no-op; a
        replacement wizard gets its own fresh connection.
        """
        if wizard is self.wizard:
            return
        for signal, slot in (
            (wizard.save_draft_requested, self.save_draft),
            (wizard.open_draft_requested, self.open_draft),
        ):
            signal.connect(slot)
        self.wizard = wizard
        wizard.set_draft_guard(self._guard_leave)

    @staticmethod
    def _default_wizard_factory(demo_mode=False):
        # Imported lazily so this presenter does not import the view package at
        # module import time (and to keep the composition root in charge).
        from views.main_window import LawsuitWizard

        return LawsuitWizard(demo_mode=demo_mode)

    # ------------------------------------------------------------------ #
    # Save
    # ------------------------------------------------------------------ #

    def save_draft(self):
        """Run the full save flow; return ``True`` only after a durable write."""
        wizard = self.wizard
        toast_view.dismiss_scope(wizard, toast_view.DRAFT_CONFIRMATION_SCOPE)
        case_type = wizard.field("case_type")
        if not is_supported_case_type(case_type):
            dialogs.warning(
                self.wizard,
                self.SAVE_TITLE,
                "请先选择案件类型后再保存草稿。\n本次未写入任何文件。",
            )
            self._record_outcome("failed")
            return False

        if not self._confirm_sensitive_save():
            self._record_outcome("cancelled")
            return False

        path = self._ask_save_path()
        if not path:
            self._record_outcome("cancelled")
            return False
        if self._replacement_source and canonical_draft_path(path) == canonical_draft_path(self._replacement_source):
            dialogs.warning(self.wizard, self.SAVE_TITLE,
                            "不能覆盖正在打开的目标草稿。请选择其他保存位置，或取消此次打开操作。")
            self._record_outcome("failed")
            return False
        if os.path.exists(path) and not self._confirm_overwrite(path):
            self._record_outcome("cancelled")
            return False

        try:
            commit_pending_table_edits(wizard)
            document = validate_document(capture_draft(wizard, page_name(wizard)))
            save_draft(path, document, protector=self._protector)
        except DraftFileTooLargeError:
            dialogs.warning(
                self.wizard, "保存草稿失败",
                "草稿总内容超出允许的保存体积（原文档最多 512 KiB）。"
                "当前填写内容及已有文件均保留。请核对并减少不必要的长文本或记录后另存，"
                "无需删除原有草稿。",
            )
            self._record_outcome("failed")
            return False
        except DraftError as exc:
            dialogs.warning(
                self.wizard,
                "保存草稿失败",
                f"{exc}\n\n当前填写内容仍保留在程序中，本次未写入草稿文件。",
            )
            self._record_outcome("failed")
            return False
        except Exception:
            # Never surface a raw exception: it may embed field values.
            dialogs.warning(
                self.wizard,
                "保存草稿失败",
                "保存草稿时发生未预期的错误，本次未写入草稿文件。\n"
                "当前填写内容仍保留在程序中。",
            )
            self._record_outcome("failed")
            return False

        # The save already succeeded and nothing is pending, so the outcome is a
        # toast rather than a modal acknowledgement. The durable caveats live in
        # the confirmation the user just accepted; only what they need next (the
        # path, and that nothing is saved automatically) stays on screen.
        try:
            wizard.draft_session.checkpoint(wizard, path)
        except Exception:
            # The write succeeded; hidden content may still be unaccounted for.
            wizard.set_active_draft_path(path)
        state = wizard.refresh_draft_status()
        partial = state is None or bool(state.hidden_dirty)
        toast_view.show_toast(
            self.wizard,
            "草稿已保存",
            f"当前案由已加密保存到：\n{path}\n\n"
            + ("其他案由仍有未保存或待核对内容，请分别切换案由后保存。\n\n" if partial else "")
            + "仅同一 Windows 账户可打开；程序不会自动保存，请妥善保留该文件。",
            scope=toast_view.DRAFT_CONFIRMATION_SCOPE,
        )
        return True

    def _record_outcome(self, event):
        try:
            self.wizard.draft_session.record_event(self.wizard, event)
        except Exception:
            pass
        self.wizard.refresh_draft_status()

    def _confirm_sensitive_save(self):
        return dialogs.confirm(
            self.wizard,
            self.SAVE_TITLE,
            "草稿将包含当事人姓名、证件号码、联系方式、案件事实与证据等敏感信息，"
            "并以 Windows 当前用户加密的方式写入您选择的本地文件。\n\n"
            "加密只保护文件内容：使用同一 Windows 账户的其他程序仍可能读取；"
            "草稿也不能在更换账户或电脑后保证打开。\n\n"
            "草稿是可继续填写的中间文件，不是法院文书，也不是通用备份。\n\n"
            "是否继续保存草稿？",
            positive="保存",
        )

    def _confirm_overwrite(self, path):
        return dialogs.confirm(
            self.wizard,
            "覆盖草稿",
            "该位置已存在同名文件：\n"
            f"{path}\n\n"
            "覆盖后原有草稿将被替换。是否继续？",
            positive="继续覆盖",
        )

    def _default_file_path(self):
        """Suggest a neutral filename that never embeds a party name."""
        state = self.wizard.refresh_draft_status()
        if state is not None and state.selected_path:
            return state.selected_path
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M")
        return os.path.join(os.path.expanduser("~"), f"案件草稿_{stamp}{DRAFT_EXTENSION}")

    def _ask_save_path(self):
        path, _selected = QFileDialog.getSaveFileName(
            self.wizard,
            self.SAVE_TITLE,
            self._default_file_path(),
            DRAFT_FILE_FILTER,
            options=QFileDialog.Option.DontConfirmOverwrite,
        )
        if not path:
            return ""
        return self._with_extension(path)

    @staticmethod
    def _with_extension(path):
        if path.lower().endswith(DRAFT_EXTENSION):
            return path
        return path + DRAFT_EXTENSION

    # ------------------------------------------------------------------ #
    # Open
    # ------------------------------------------------------------------ #

    def open_draft(self):
        """Run the full open flow; the live session only changes on success."""
        toast_view.dismiss_scope(self.wizard, toast_view.DRAFT_CONFIRMATION_SCOPE)
        path = self._ask_open_path()
        if not path:
            return False

        try:
            document = load_draft(path, protector=self._protector)
        except DraftError as exc:
            dialogs.warning(
                self.wizard,
                "无法打开草稿",
                f"{exc}\n\n当前填写内容未做任何更改。",
            )
            return False
        except Exception:
            dialogs.warning(
                self.wizard,
                "无法打开草稿",
                "草稿文件无法读取或解析。\n当前填写内容未做任何更改。",
            )
            return False

        try:
            new_wizard, result = self._build_restored_wizard(document)
            new_wizard.draft_session.checkpoint(new_wizard, path, restored=True)
        except DraftError as exc:
            dialogs.warning(
                self.wizard,
                "无法打开草稿",
                f"{exc}\n\n当前填写内容未做任何更改。",
            )
            return False
        except Exception:
            dialogs.warning(
                self.wizard,
                "无法打开草稿",
                "草稿内容无法完整还原。\n当前填写内容未做任何更改。",
            )
            return False

        self._replacement_source = path
        try:
            if self._has_unsaved_session() and not self._confirm_replace_session():
                new_wizard.deleteLater()
                return False
        finally:
            self._replacement_source = None
        self._swap_wizard(new_wizard)
        self.wizard.refresh_draft_status()
        if self._restored_requires_attention(document, result):
            # A migration note or a calculation caveat has to be read, so those
            # restores keep the modal notice.
            dialogs.information(
                self.wizard,
                "草稿已打开",
                self._restored_message(document, result, path),
            )
        else:
            toast_view.show_toast(
                self.wizard,
                "草稿已打开",
                self._restored_toast_text(document),
                scope=toast_view.DRAFT_CONFIRMATION_SCOPE,
            )
        return True

    @staticmethod
    def _restored_requires_attention(document, result):
        """Whether the restore carries something the user must actually read."""
        if result.note:
            return True
        return bool(
            document.case_type == "contract"
            and document.fields.get("c_penalty_amount", "").strip()
        )

    @staticmethod
    def _restored_toast_text(document):
        label = CASE_TYPE_LABELS.get(document.case_type, "未知案由")
        return f"已从草稿恢复案件信息（{label}），请核对内容后继续填写。"

    def _ask_open_path(self):
        path, _selected = QFileDialog.getOpenFileName(
            self.wizard,
            self.OPEN_TITLE,
            os.path.expanduser("~"),
            DRAFT_FILE_FILTER,
        )
        return path or ""

    def _build_restored_wizard(self, document):
        """Build and restore an isolated replacement wizard.

        The live wizard is never touched here: if any step of the restoration
        fails, the exception propagates and the caller keeps the current
        session exactly as it was.
        """
        demo_mode = bool(getattr(self.wizard, "demo_mode", False))
        new_wizard = self._wizard_factory(demo_mode=demo_mode)
        try:
            # A wizard only accepts setCurrentId() once it has started.
            new_wizard.restart()
            result = apply_draft(new_wizard, document)
        except Exception:
            # Never retain a partially populated hidden window on failure.
            new_wizard.deleteLater()
            raise
        return new_wizard, result

    def _swap_wizard(self, new_wizard):
        """Adopt *new_wizard* and retire the previous one.

        The replacement is shown before the old window closes so the Qt event
        loop never observes zero visible windows; otherwise
        ``quitOnLastWindowClosed`` would terminate the application.
        """
        old_wizard = self.wizard
        self.presenter.rebind_view(new_wizard)
        self.attach(new_wizard)
        new_wizard.show()
        # The old session was explicitly replaced (the user already confirmed),
        # so retiring its window must not ask a second time.
        old_wizard.close_without_prompt()
        # close() only hides a QWizard. Defer ownership cleanup until the
        # originating button's signal has returned to the Qt event loop.
        old_wizard.deleteLater()

    def _has_unsaved_session(self):
        """Inspect persisted and retained content, failing closed if unavailable."""
        try:
            return self.wizard.draft_session.inspect(self.wizard).dirty
        except Exception:
            return True

    def _confirm_replace_session(self):
        return self._guard_leave("替换当前内容")

    def _guard_leave(self, title):
        state = self.wizard.refresh_draft_status()
        if state is not None and not state.dirty:
            return True
        text = "当前窗口有未保存或待核对的案件内容。请选择保存草稿、不保存并继续，或取消。"
        if state is None or state.hidden_dirty:
            text += "\n\n草稿只保存当前案由。其他案由的内容需要分别切换后保存。"
        choice = dialogs.unsaved_choice(self.wizard, title, text)
        if choice == "discard":
            return True
        if choice != "save":
            return False
        if state is not None and state.hidden_dirty and state.selected not in state.dirty_cases:
            dialogs.warning(self.wizard, title,
                            "当前案由没有待保存修改。请先切换到其他未保存案由逐个保存。")
            return False
        if not self.save_draft():
            return False
        state = self.wizard.refresh_draft_status()
        if state is None or state.dirty:
            dialogs.warning(self.wizard, title,
                            "仍有其他案由未保存或待核对内容，已保留当前窗口。请切换案由分别保存，或明确选择不保存并继续。")
            return False
        return True

    def _restored_message(self, document, result, path):
        label = CASE_TYPE_LABELS.get(document.case_type, "未知案由")
        lines = [
            f"已从草稿恢复案件信息（{label}）。",
            "",
            f"草稿文件：\n{path}",
        ]
        if result.note:
            lines.extend(["", result.note])
        if document.case_type == "contract" and document.fields.get("c_penalty_amount", "").strip():
            lines.extend([
                "",
                "提示：违约金金额按原样恢复，但草稿不保留辅助计算的校验记录。"
                "如需在文书中说明计算依据，请重新使用“辅助计算”按钮后再生成。",
            ])
        lines.extend(["", "请核对内容后继续填写。"])
        return "\n".join(lines)
