# File: presenters/main_presenter.py
# Purpose: Bridge between View (QWizard) and Model/Utils
# Encoding: UTF-8

from presenters.case_checks import case_notice, preservation_notice
from presenters.model_builder import (
    UnsupportedCaseTypeError,
    build_export_snapshot,
    is_supported_case_type,
)
from utils.doc_generator import DocumentGenerator
from utils.security_check import SecurityGuard
from utils.batch_manager import BatchExportManager, ExportCleanupIncompleteError, export_path_too_long
from views import dialogs


class MainPresenter:
    # The wizard stays open on every outcome so the user can correct or
    # regenerate documents without re-entering the case.
    FINISH_SUCCESS = "SUCCESS"
    FINISH_VALIDATION_FAILED = "VALIDATION_FAILED"
    FINISH_EXPORT_FAILED = "EXPORT_FAILED"

    def __init__(self, view):
        self.view = view
        self._export_in_progress = False
        self.view.set_finish_handler(self._on_finish_requested)

    def rebind_view(self, view):
        """Adopt a replacement wizard and re-register the Finish handler.

        Opening a draft builds and validates a new wizard instead of mutating
        the live one, so the presenter must follow the swap; otherwise the
        replacement's Finish button would export nothing (or the old, closed
        wizard would keep the handler).
        """
        self.view = view
        self.view.set_finish_handler(self._on_finish_requested)

    def _on_finish_requested(self):
        """Report whether the requested export completed successfully."""
        return self.attempt_finish() == self.FINISH_SUCCESS

    def attempt_finish(self):
        """Run validation and export; return one of the ``FINISH_*`` codes.

        A reentrant call while an export is already in progress is ignored, so a
        single Finish action can never trigger duplicate exports.
        """
        if self._export_in_progress:
            return self.FINISH_EXPORT_FAILED
        self._export_in_progress = True
        try:
            return self._perform_export()
        finally:
            self._export_in_progress = False

    def on_wizard_accepted(self):
        """Backwards-compatible entry point kept for existing callers and tests.

        The wizard's real Finish flow calls :meth:`attempt_finish` through the
        registered finish handler instead of relying on this method.
        """
        self.attempt_finish()

    def _perform_export(self):
        """Validate the input, build the model and export the selected documents.

        A failed export must never terminate the application: the wizard stays
        open so the user can correct the input and retry.
        """
        case_type = self.view.field("case_type")

        # Fail closed on unsupported case identifiers (including unhashable
        # values a frozenset membership test would choke on): no fallback
        # model, no document for a different category, no uncaught exception.
        if not is_supported_case_type(case_type):
            dialogs.warning(
                self.view,
                "案由无效",
                "当前案由选择无效，无法生成文书。\n"
                "请返回“选择案件类型”页面重新选择后再试；本次未导出任何文件。",
            )
            return self.FINISH_VALIDATION_FAILED

        # Never silently drop incomplete parties and then produce a document
        # that misrepresents the case; block export instead.
        if not self.view.party_page.parties_complete():
            dialogs.warning(
                self.view,
                "当事人信息不完整",
                "请至少添加一名原告和一名被告，并填写每张当事人卡片的姓名/名称。\n"
                "为避免生成与案情不符的文书，本次未导出任何文件。",
            )
            return self.FINISH_VALIDATION_FAILED

        try:
            model, choices = build_export_snapshot(self.view)
        except UnsupportedCaseTypeError:
            dialogs.warning(
                self.view,
                "案由无效",
                "当前案由选择无效，无法生成文书。\n"
                "请返回“选择案件类型”页面重新选择后再试；本次未导出任何文件。",
            )
            return self.FINISH_VALIDATION_FAILED

        if self._show_notice(case_notice(case_type, model, choices)):
            return self.FINISH_VALIDATION_FAILED
        if self._show_notice(preservation_notice(model)):
            return self.FINISH_VALIDATION_FAILED
        return self._write_documents(model)

    def _show_notice(self, notice):
        """Show one assessment and report whether generation must stop."""
        if notice is None:
            return False
        suffix = "\n本次未导出任何文件。" if notice.blocking else ""
        dialogs.warning(self.view, notice.title, notice.message + suffix)
        return notice.blocking

    def _write_documents(self, model):
        try:
            output_dir = self.view.export_page.get_output_directory()
            manager = BatchExportManager(DocumentGenerator())
            target_dir, files = manager.run_batch_export(
                model, output_dir, omit_party_names=self.view.export_page.omit_party_names.isChecked(),
            )
        except Exception as exc:
            # A failed export must not be reported as success, must not leave
            # the process, and must not echo case data from the exception.
            if isinstance(exc, ExportCleanupIncompleteError):
                guidance = (
                    "本次生成未完成，部分临时文书无法清理，可能仍包含个人信息。\n"
                    "请关闭占用文件的程序，在资源管理器中核对并妥善删除本次临时文件夹：\n"
                    f"{exc.staging_dir}\n"
                    "请勿将该文件夹内的文件作为完整初稿使用。"
                )
            elif isinstance(exc, PermissionError):
                guidance = "无法写入保存目录。请检查文件夹权限，或更换保存目录。"
            elif isinstance(exc, OSError) and export_path_too_long(exc):
                guidance = "保存路径过长。请在“保存位置”中选择层级较少、名称较短的目录。"
            elif isinstance(exc, OSError):
                guidance = "文件写入或校验失败。请检查保存位置和剩余磁盘空间，或更换保存目录。"
            else:
                guidance = "无法完成文书生成。请核对填写内容，尤其是从其他文档粘贴的文字。"
            dialogs.critical(
                self.view,
                "生成失败",
                f"{guidance}\n\n已保留当前填写内容，您可以重新点击“生成 Word 初稿”重试。",
            )
            return self.FINISH_EXPORT_FAILED

        # Read the document route before cleanup masks the labour status.
        if getattr(model, "is_arbitration_application", None) and model.is_arbitration_application():
            document_summary = "劳动仲裁申请书 / 证据清单"
        elif getattr(model, "preservation", None) is not None and model.preservation.enabled:
            document_summary = "起诉状 / 证据清单 / 送达地址确认书 / 财产保全申请书"
        else:
            document_summary = "起诉状 / 证据清单 / 送达地址确认书"

        # Best-effort in-process cleanup of sensitive model strings. Python
        # cannot guarantee that the underlying memory is irreversibly erased,
        # and this does not delete any file already written to disk.
        SecurityGuard.wipe_memory(model)

        self.view.export_page.show_export_result(target_dir, files)
        dialogs.information(
            self.view,
            "生成成功",
            f"文书已生成完成（{document_summary}）。\n\n"
            f"文件夹位置：\n{target_dir}\n\n"
            f"本次共生成 {len(files)} 份文件。窗口保持打开，可修改后再次生成。\n\n"
            "说明：程序仅对内存中的字段做了尽力清理，不会自动删除已生成的文件，"
            "请自行妥善保存或销毁。",
        )
        return self.FINISH_SUCCESS
