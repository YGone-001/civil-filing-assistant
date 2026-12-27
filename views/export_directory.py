"""Output preferences, path handling and the most recent successful export."""

import math
import os

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QTextOption
from PySide6.QtWidgets import (
    QCheckBox, QFileDialog, QFrame, QGroupBox, QHBoxLayout, QLabel,
    QPushButton, QTextEdit, QVBoxLayout,
)

from presenters.export_state import export_context

from utils.preferences import (
    clear_preferred_output_dir,
    default_output_directory,
    resolve_initial_output_dir,
    save_preferred_output_dir,
)
from views.theme import (
    ERROR_LABEL, HINT_LABEL, REFERENCE_LABEL, SECONDARY_BUTTON, SPACING_MD, SPACING_SM, SUCCESS_LABEL,
)


class _WrappingOutputText(QTextEdit):
    """Keep long file paths selectable and intact, including unbroken names."""

    def __init__(self, name, style):
        super().__init__()
        self.setObjectName(style)
        self.setAccessibleName(name)
        self.setReadOnly(True)
        self.setTabChangesFocus(True)
        self.setAcceptRichText(False)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setWordWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        self.document().setDocumentMargin(0)
        self.document().documentLayout().documentSizeChanged.connect(self._fit_height)

    def _fit_height(self, size):
        # The surrounding pane owns the scrollbar. Add the actual style
        # padding/borders so neither the last line nor the path gets clipped.
        padding = self.height() - self.viewport().height()
        self.setFixedHeight(math.ceil(size.height()) + padding)

    def setText(self, text):
        self.setPlainText(text)

    def text(self):
        return self.toPlainText()


class ExportDirectoryPanel(QGroupBox):
    """Manage the destination independently of the active case and its results."""

    resultReady = Signal()
    stateChanged = Signal(str)

    def __init__(self):
        super().__init__("保存位置")
        self.last_export_dir = None
        self._current_context = None
        self._success_context = None
        self._last_files = ()
        self._failure = None
        self._residual_paths = []
        self._active_residual_path = None
        self._state_summary = ""
        dir_layout = QVBoxLayout()
        dir_layout.setSpacing(SPACING_SM + 2)
        self.dir_label = _WrappingOutputText("当前保存目录", REFERENCE_LABEL)
        self.output_dir = resolve_initial_output_dir()
        dir_layout.addWidget(self.dir_label)
        self.omit_party_names = QCheckBox("新建文件夹和文件名不含当事人姓名或名称")
        dir_layout.addWidget(self.omit_party_names)
        privacy_hint = QLabel("只影响新生成的名称。保存位置和文书正文仍可能包含个人信息。")
        privacy_hint.setObjectName(HINT_LABEL)
        privacy_hint.setWordWrap(True)
        dir_layout.addWidget(privacy_hint)

        self.plan_label = QLabel()
        self.plan_label.setObjectName(REFERENCE_LABEL)
        self.plan_label.setAccessibleName("本次拟生成文书及文件命名")
        self.plan_label.setWordWrap(True)
        dir_layout.addWidget(self.plan_label)
        self.current_status = QLabel()
        self.current_status.setAccessibleName("当前填写的生成状态")
        self.current_status.setWordWrap(True)
        self.current_status.setTextFormat(Qt.TextFormat.PlainText)
        dir_layout.addWidget(self.current_status)

        self.failure_label = _WrappingOutputText("最近一次失败说明及可能残留位置", REFERENCE_LABEL)
        dir_layout.addWidget(self.failure_label)
        self.failure_label.hide()
        self.residual_label = _WrappingOutputText("前次可能残留文件夹，仍需自行核对", REFERENCE_LABEL)
        dir_layout.addWidget(self.residual_label)
        self.residual_label.hide()
        self.ack_residual_btn = QPushButton("已核对处理（仅清除提示）")
        self.ack_residual_btn.setObjectName(SECONDARY_BUTTON)
        self.ack_residual_btn.setAutoDefault(False)
        self.ack_residual_btn.setDefault(False)
        self.ack_residual_btn.setAccessibleDescription("只隐藏上列残留提醒，不删除文件")
        self.ack_residual_btn.clicked.connect(self._acknowledge_residuals)
        dir_layout.addWidget(self.ack_residual_btn)
        self.ack_residual_btn.hide()
        self.omit_party_names.toggled.connect(self._options_changed)

        dir_btn_row1 = QHBoxLayout()
        dir_btn_row1.setSpacing(SPACING_MD)
        self.change_dir_btn = QPushButton("更改目录")
        self.change_dir_btn.setObjectName(SECONDARY_BUTTON)
        self.change_dir_btn.setAccessibleName("更改输出目录")
        self.change_dir_btn.clicked.connect(self.change_directory)
        dir_btn_row1.addWidget(self.change_dir_btn)

        self.open_dir_btn = QPushButton("打开输出目录")
        self.open_dir_btn.setObjectName(SECONDARY_BUTTON)
        self.open_dir_btn.setAccessibleName("打开输出目录")
        self.open_dir_btn.clicked.connect(self.open_output_directory)
        dir_btn_row1.addWidget(self.open_dir_btn)

        self.reset_dir_btn = QPushButton("恢复默认（桌面）")
        self.reset_dir_btn.setObjectName(SECONDARY_BUTTON)
        self.reset_dir_btn.setAccessibleName("恢复默认保存位置")
        self.reset_dir_btn.setAccessibleDescription("将导出目录恢复为当前用户桌面")
        self.reset_dir_btn.clicked.connect(self.reset_directory)
        dir_btn_row1.addStretch(1)
        dir_layout.addLayout(dir_btn_row1)

        dir_btn_row2 = QHBoxLayout()
        dir_btn_row2.addWidget(self.reset_dir_btn)
        dir_btn_row2.addStretch(1)
        dir_layout.addLayout(dir_btn_row2)

        self.setLayout(dir_layout)

        # --- Latest export result (hidden until a successful export) ------
        self.result_group = QGroupBox("最近一次成功生成的文件")
        result_layout = QVBoxLayout()
        self.result_label = _WrappingOutputText("最近生成的文件名与保存位置", REFERENCE_LABEL)
        result_layout.addWidget(self.result_label)

        result_btn_layout = QHBoxLayout()
        self.open_result_btn = QPushButton("打开本次生成的文件夹")
        self.open_result_btn.setObjectName(SECONDARY_BUTTON)
        self.open_result_btn.setAccessibleName("打开本次生成的文件夹")
        self.open_result_btn.clicked.connect(self.open_last_export_directory)
        result_btn_layout.addWidget(self.open_result_btn)
        result_btn_layout.addStretch(1)
        result_layout.addLayout(result_btn_layout)

        self.result_group.setLayout(result_layout)
        self.result_group.setVisible(False)
        self._refresh_state()

    @property
    def output_dir(self):
        return self._output_dir

    @output_dir.setter
    def output_dir(self, path):
        self._output_dir = os.fspath(path)
        self.dir_label.setText(self._output_dir)
        if hasattr(self, "result_group"):
            self._options_changed()

    def context_for(self, model, choices=None):
        """Capture content and options using the actual export snapshot."""
        return export_context(model, choices, self.output_dir, self.omit_party_names.isChecked())

    def sync_context(self, model, choices=None):
        """Refresh current-content identity when returning from an earlier step."""
        self._current_context = self.context_for(model, choices)
        self._refresh_state()
        return self._current_context

    def _options_changed(self, *_args):
        if self._current_context is not None:
            self._current_context = self._current_context.with_options(
                self.output_dir, self.omit_party_names.isChecked(),
            )
        self._refresh_state()

    @staticmethod
    def _set_style(widget, style):
        if widget.objectName() != style:
            widget.setObjectName(style)
            widget.style().unpolish(widget)
            widget.style().polish(widget)
            if isinstance(widget, _WrappingOutputText):
                # A dynamically changed QSS selector may repaint a QTextEdit
                # border without recalculating its viewport padding. Use the
                # document margin for this one result box instead, so wrapping
                # and fitted height account for the actual inset on both styles.
                widget.setStyleSheet("QTextEdit { padding: 0px; }")
                widget.document().setDocumentMargin(12 if style == SUCCESS_LABEL else 0)
                widget._fit_height(widget.document().size())
                QTimer.singleShot(0, widget, lambda: widget._fit_height(widget.document().size()))

    @property
    def state_summary(self):
        return self._state_summary

    def _prior_residuals(self):
        return [path for path in self._residual_paths if path != self._active_residual_path]

    def _acknowledge_residuals(self):
        # Only remove the notes that are shown; never inspect or delete files.
        visible = set(self._prior_residuals())
        self._residual_paths = [path for path in self._residual_paths if path not in visible]
        self._refresh_state()

    def _refresh_state(self):
        current = self._current_context
        documents = current.documents if current else ()
        proposed = (
            f"本次拟生成 {len(documents)} 份 Word 初稿：{'、'.join(documents)}"
            if documents else "当前尚未核对生成清单。"
        )
        naming = (
            "命名：匿名（仅新文件夹和文件名不含当事人名称）"
            if self.omit_party_names.isChecked() else "命名：通常包含当事人名称"
        )
        self.plan_label.setText(
            f"{proposed}\n{naming}。实际名称以生成结果为准，重名及路径长度会影响最终名称。"
        )
        matches = (
            current is not None and current.digest is not None
            and current == self._success_context and self._failure is None
        )
        if self._failure is not None:
            summary = "最近一次生成未成功"
            self.current_status.setText("当前填写尚未生成；最近一次生成未成功。")
            self._set_style(self.current_status, ERROR_LABEL)
            self.failure_label.setText(self._failure)
            self.failure_label.show()
        elif matches:
            summary = "当前填写与最近成功一致"
            self.current_status.setText("当前填写与最近一次成功生成的内容及选项一致。")
            self._set_style(self.current_status, SUCCESS_LABEL)
            self.failure_label.hide()
        else:
            summary = "当前填写尚未生成"
            self.current_status.setText(
                "当前填写尚未生成；下方为历史结果。" if self.last_export_dir
                else "当前填写尚未生成。"
            )
            self._set_style(self.current_status, REFERENCE_LABEL)
            self.failure_label.hide()
        prior = self._prior_residuals()
        if prior:
            self.residual_label.setText(
                "前次生成可能仍有临时文书残留，未自动核对或删除。请关闭占用程序后自行核对妥善处理；"
                "勿将这些临时文件作为完整初稿提交。\n" + "\n".join(prior)
            )
            self.residual_label.show()
            self.ack_residual_btn.show()
        else:
            self.residual_label.clear()
            self.residual_label.hide()
            self.ack_residual_btn.hide()
        if self._residual_paths:
            summary += "；临时残留待核对"
        if summary != self._state_summary:
            self._state_summary = summary
            self.stateChanged.emit(summary)
        button_text = (
            "打开本次生成的文件夹" if matches or not self.last_export_dir
            else "打开最近一次成功生成的文件夹"
        )
        self.open_result_btn.setText(button_text)
        self.open_result_btn.setAccessibleName(button_text)
        if self.last_export_dir:
            status = (
                "与当前填写及保存选项一致。" if matches else
                "历史文件：不代表当前填写或本次导出成功。"
            )
            file_count = (
                f"已生成 {len(self._last_files)} 份文件：" if matches else
                f"上次成功生成 {len(self._last_files)} 份历史文件（非本次）："
            )
            self.result_label.setText(
                f"{status}\n{file_count}\n"
                + "\n".join(self._last_files) + f"\n文件夹：{self.last_export_dir}\n"
                "再次生成将另存为新文件夹，不覆盖此处文件。"
            )
            self._set_style(self.result_label, SUCCESS_LABEL if matches else REFERENCE_LABEL)
            self.result_group.show()

    def clear_result(self):
        """A new case must not display the previous case's export history."""
        self._current_context = None
        self._success_context = None
        self._last_files = ()
        self._failure = None
        self._residual_paths.clear()
        self._active_residual_path = None
        self.result_group.hide()
        self.result_label.clear()
        self.failure_label.clear()
        self.last_export_dir = None
        self._refresh_state()

    def change_directory(self):
        """Let the user pick a different output directory via a file dialog."""
        new_dir = QFileDialog.getExistingDirectory(
            self,
            "选择保存目录",
            self.output_dir,
        )
        if new_dir:
            self.output_dir = new_dir
            save_preferred_output_dir(new_dir)

    def reset_directory(self):
        """Reset output directory back to the user's Desktop and clear preference."""
        desktop_dir = default_output_directory()
        self.output_dir = desktop_dir
        clear_preferred_output_dir()

    def show_export_result(self, target_dir, files, *, context=None):
        """Publish only this successful transaction; never infer success from a preview."""
        self.last_export_dir = os.fspath(target_dir)
        self._last_files = tuple(os.path.basename(path) for path in files)
        self._success_context = context
        self._failure = None
        self._active_residual_path = None
        self.failure_label.clear()
        self._refresh_state()
        QTimer.singleShot(0, self, self._reveal_result)

    def show_export_failure(self, guidance, *, context=None, residual_path=None):
        """Show actionable failure without altering or deleting any prior results."""
        if context is not None:
            self._current_context = context
        self._failure = guidance
        self._active_residual_path = os.fspath(residual_path) if residual_path else None
        if self._active_residual_path and self._active_residual_path not in self._residual_paths:
            self._residual_paths.append(self._active_residual_path)
        if residual_path and os.fspath(residual_path) not in self._failure:
            self._failure += f"\n可能残留的临时文件夹：{residual_path}\n请勿作为完整初稿提交。"
        self._refresh_state()
        QTimer.singleShot(0, self, self._reveal_result)

    def _reveal_result(self):
        if self.result_group.isVisible() or self.failure_label.isVisible():
            self.resultReady.emit()

    def open_last_export_directory(self):
        """Open the folder of the latest successful export."""
        if self.last_export_dir:
            self._open_folder(self.last_export_dir, create=False)

    def open_output_directory(self):
        """Open the configured output directory in the system file explorer."""
        self._open_folder(self.output_dir, create=True)

    def _open_folder(self, path, *, create):
        from views import dialogs

        try:
            if create:
                os.makedirs(path, exist_ok=True)
            elif not os.path.isdir(path):
                dialogs.warning(self, "找不到生成结果", "文件夹可能已移动、删除或暂时无法访问，请核对上次生成的位置。")
                return
            if os.name == "nt":
                os.startfile(path)  # type: ignore[attr-defined]
            else:
                import subprocess
                subprocess.Popen(["xdg-open", path])
        except (OSError, ValueError):
            dialogs.warning(self, "无法打开文件夹", "请检查文件夹位置和访问权限，或在资源管理器中打开该路径。")
