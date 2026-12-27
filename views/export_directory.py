"""Output preferences, path handling and the most recent successful export."""

import math
import os

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QTextOption
from PySide6.QtWidgets import (
    QCheckBox, QFileDialog, QFrame, QGroupBox, QHBoxLayout, QLabel,
    QPushButton, QTextEdit, QVBoxLayout,
)

from utils.preferences import (
    clear_preferred_output_dir,
    default_output_directory,
    resolve_initial_output_dir,
    save_preferred_output_dir,
)
from views.theme import (
    HINT_LABEL, REFERENCE_LABEL, SECONDARY_BUTTON, SPACING_MD, SPACING_SM, SUCCESS_LABEL,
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

    def __init__(self):
        super().__init__("保存位置")
        self.last_export_dir = None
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
        self.result_label = _WrappingOutputText("最近生成的文件名与保存位置", SUCCESS_LABEL)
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

    @property
    def output_dir(self):
        return self._output_dir

    @output_dir.setter
    def output_dir(self, path):
        self._output_dir = os.fspath(path)
        self.dir_label.setText(self._output_dir)

    def clear_result(self):
        self.result_group.hide()
        self.result_label.clear()
        self.last_export_dir = None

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

    def show_export_result(self, target_dir, files):
        """Show where the latest successful export was written."""
        self.last_export_dir = target_dir
        file_lines = "\n".join(os.path.basename(path) for path in files)
        self.result_label.setText(
            f"已生成 {len(files)} 份文件：\n{file_lines}\n"
            f"文件夹：{target_dir}\n"
            "如需修改，可返回前面的步骤调整后再次生成；新结果另存为新文件夹，不覆盖本次文件。"
        )
        self.result_group.setVisible(True)
        # Let the containing scroll area update its range first.
        QTimer.singleShot(0, self, self._reveal_result)

    def _reveal_result(self):
        if self.result_group.isVisible():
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
