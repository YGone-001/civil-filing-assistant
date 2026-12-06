# File: views/pages/export.py
# Purpose: Export page (document cards, output directory, text preview).
# Encoding: UTF-8
"""Export and preview: the document card strip, output-directory selection,
the read-only text preview (built from the shared ``build_case_model`` path)
and the result of the latest export. Labour cases show the arbitration
application before filing and the complaint afterwards."""

import os
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialog,
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)
from models.calculations import CalculationError, format_money
from models.court_fee import (
    COURT_FEE_DISCLAIMER,
    CourtFeeHint,
    build_court_fee_hint,
    estimate_property_case_fee,
)
from models.preservation import PreservationApplication, default_preservation_dict
from utils.preservation_security import evaluate_preservation_eligibility
from utils.preferences import (
    clear_preferred_output_dir,
    default_output_directory,
    resolve_initial_output_dir,
    save_preferred_output_dir,
)
from views.theme import (
    DOC_CARD,
    DOC_CARD_DESC,
    DOC_CARD_ICON,
    DOC_CARD_TITLE,
    ERROR_LABEL,
    INFO_LABEL,
    SECONDARY_BUTTON,
    SPACING_MD,
    SUCCESS_LABEL,
    WARNING_LABEL,
)
from views.pages.base import _TitledPage
from views.pages.common import _set_status, _wrap_in_scroll

class _PreviewDialog(QDialog):
    """A scrollable, read-only document-style preview of the complaint.

    The dialog renders an approximate page view, but it still states that the
    preview does not represent the final Word layout (fonts, tables, headers,
    page breaks). When ``html`` is omitted the plain ``text`` is shown, which
    keeps the dialog usable in tests and as a fallback.
    """

    def __init__(self, title, text, parent=None, html=None):
        super().__init__(parent)
        self.setWindowTitle(title)

        layout = QVBoxLayout(self)

        disclaimer = QLabel(
            "以下为文书式预览，字体和分页仅为近似效果，不代表最终 Word 排版"
            "（表格、页眉页脚、分页等以导出文件为准）。"
        )
        disclaimer.setObjectName(INFO_LABEL)
        disclaimer.setWordWrap(True)
        layout.addWidget(disclaimer)

        self.viewer = QTextBrowser()
        self.viewer.setReadOnly(True)
        self.viewer.setOpenExternalLinks(False)
        self.viewer.setAccessibleName("文书预览内容")
        self.viewer.setAccessibleDescription("按当前填写内容生成的文书近似预览")
        if html:
            self.viewer.setHtml(html)
        else:
            self.viewer.setPlainText(text)
        layout.addWidget(self.viewer)

        close_btn = QPushButton("关闭")
        close_btn.clicked.connect(self.accept)
        layout.addWidget(close_btn)

        # Cap the dialog to the available screen area so long previews stay
        # fully visible (including the close button) on small or high-DPI
        # displays instead of opening taller than the screen.
        screen = self.screen() or QApplication.primaryScreen()
        available = screen.availableGeometry() if screen is not None else None
        if available is not None and available.isValid():
            self.resize(
                min(760, int(available.width() * 0.8)),
                min(680, int(available.height() * 0.8)),
            )
        else:
            self.resize(720, 560)


class ExportPage(_TitledPage):
    def __init__(self):
        super().__init__()
        self.set_page_title("核对与导出")
        # Ensure it acts as the final page
        self.setFinalPage(True)

        # Default output directory: last chosen existing directory, or Desktop.
        self.output_dir = resolve_initial_output_dir()

        layout = QVBoxLayout()

        intro_row = QHBoxLayout()
        self.intro_label = QLabel("信息收集完毕，建议先预览完整起诉状，核对无误后再生成文书。")
        self.intro_label.setWordWrap(True)
        intro_row.addWidget(self.intro_label, 1)
        self.preview_btn = QPushButton("预览起诉状")
        self.preview_btn.setObjectName(SECONDARY_BUTTON)
        self.preview_btn.setAccessibleName("预览起诉状")
        self.preview_btn.clicked.connect(self.show_preview)
        intro_row.addWidget(self.preview_btn)
        layout.addLayout(intro_row)

        # --- Three document cards (horizontal strip) ----------------------
        doc_group = QGroupBox("将生成的文书")
        doc_outer = QVBoxLayout()
        doc_outer.setSpacing(SPACING_MD)
        doc_cards = QHBoxLayout()
        doc_cards.setSpacing(SPACING_MD)
        self._doc_cards = []
        for icon, title, desc in (
            ("诉", "民事起诉状", "当事人、请求与理由"),
            ("证", "证据清单", "证据与证明目的"),
            ("送", "送达地址确认书", "法院送达地址确认"),
        ):
            card = QWidget()
            card.setObjectName(DOC_CARD)
            card_layout = QHBoxLayout(card)
            card_layout.setSpacing(8)

            icon_label = QLabel(icon)
            icon_label.setObjectName(DOC_CARD_ICON)
            icon_label.setFixedSize(32, 32)
            icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            card_layout.addWidget(icon_label)

            text_layout = QVBoxLayout()
            text_layout.setSpacing(2)
            title_label = QLabel(title)
            title_label.setObjectName(DOC_CARD_TITLE)
            text_layout.addWidget(title_label)
            desc_label = QLabel(desc)
            desc_label.setObjectName(DOC_CARD_DESC)
            desc_label.setWordWrap(True)
            text_layout.addWidget(desc_label)
            card_layout.addLayout(text_layout)
            card_layout.addStretch()

            doc_cards.addWidget(card, 1)
            self._doc_cards.append((card, icon_label, title_label, desc_label))

        doc_outer.addLayout(doc_cards)

        # Optional 4th card on a second row so 880px width never overflows.
        self._preservation_card = self._build_doc_card(
            "保", "财产保全申请书", "诉讼中保全申请（可选）"
        )
        self._preservation_card.setVisible(False)
        doc_outer.addWidget(self._preservation_card)

        self.evidence_hint = QLabel()
        self.evidence_hint.setObjectName(INFO_LABEL)
        self.evidence_hint.setWordWrap(True)
        doc_outer.addWidget(self.evidence_hint)
        doc_note = QLabel("以上文书均为辅助生成的可编辑初稿，请人工核对后再行使用。")
        doc_note.setObjectName(INFO_LABEL)
        doc_note.setWordWrap(True)
        doc_outer.addWidget(doc_note)
        doc_group.setLayout(doc_outer)
        layout.addWidget(doc_group)

        # --- Optional 4th document: litigation property preservation -------
        self._preservation_data = default_preservation_dict()
        self.preservation_group = QGroupBox("可选第 4 文书：诉讼中《财产保全申请书》（默认关闭）")
        pres_layout = QVBoxLayout()
        pres_layout.setSpacing(6)

        pres_top_row = QHBoxLayout()
        self.preservation_checkbox = QCheckBox(
            "同时生成《财产保全申请书（诉讼中）》（可选，仅随民事起诉状同步提交）"
        )
        self.preservation_checkbox.toggled.connect(self._on_preservation_toggled)
        pres_top_row.addWidget(self.preservation_checkbox, 1)

        self.preservation_config_btn = QPushButton("配置保全信息…")
        self.preservation_config_btn.setObjectName(SECONDARY_BUTTON)
        self.preservation_config_btn.setAccessibleName("配置财产保全申请书")
        self.preservation_config_btn.clicked.connect(self.open_preservation_dialog)
        self.preservation_config_btn.setVisible(False)
        pres_top_row.addWidget(self.preservation_config_btn)

        self.preservation_preview_btn = QPushButton("预览财产保全申请书")
        self.preservation_preview_btn.setObjectName(SECONDARY_BUTTON)
        self.preservation_preview_btn.setAccessibleName("预览财产保全申请书")
        self.preservation_preview_btn.clicked.connect(self.show_preservation_preview)
        self.preservation_preview_btn.setVisible(False)
        pres_top_row.addWidget(self.preservation_preview_btn)
        pres_layout.addLayout(pres_top_row)

        self.preservation_status_label = QLabel("")
        self.preservation_status_label.setObjectName(INFO_LABEL)
        self.preservation_status_label.setWordWrap(True)
        self.preservation_status_label.setVisible(False)
        pres_layout.addWidget(self.preservation_status_label)

        self.preservation_group.setLayout(pres_layout)
        layout.addWidget(self.preservation_group)

        # --- Read-only court fee reference (never persisted or exported) --
        self.court_fee_group = QGroupBox("诉讼费参考（只读，不写入文书）")
        fee_layout = QVBoxLayout()
        fee_layout.setSpacing(6)

        self.court_fee_label = QLabel("")
        self.court_fee_label.setObjectName(INFO_LABEL)
        self.court_fee_label.setWordWrap(True)
        self.court_fee_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        fee_layout.addWidget(self.court_fee_label)

        self.court_fee_trial_row = QWidget()
        trial_outer = QVBoxLayout(self.court_fee_trial_row)
        trial_outer.setContentsMargins(0, 2, 0, 0)
        trial_outer.setSpacing(4)

        trial_input_row = QHBoxLayout()
        trial_input_row.setContentsMargins(0, 0, 0, 0)
        trial_input_row.setSpacing(8)
        trial_prompt = QLabel("自定义标的额试算（元）：")
        self.court_fee_custom_input = QLineEdit()
        self.court_fee_custom_input.setMaxLength(20)
        self.court_fee_custom_input.setPlaceholderText(
            "可输入含暂计利息后的总标的试算，不保存"
        )
        self.court_fee_custom_input.setAccessibleName("自定义标的额试算")
        self.court_fee_custom_input.setAccessibleDescription(
            "输入任意金额仅作财产案件受理费只读试算，不会写入草稿或 Word 文书"
        )
        self.court_fee_custom_input.textChanged.connect(self._update_custom_court_fee)
        trial_input_row.addWidget(trial_prompt)
        trial_input_row.addWidget(self.court_fee_custom_input, 1)
        trial_outer.addLayout(trial_input_row)

        self.court_fee_custom_result = QLabel("")
        self.court_fee_custom_result.setObjectName(INFO_LABEL)
        self.court_fee_custom_result.setWordWrap(True)
        self.court_fee_custom_result.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        self.court_fee_custom_result.setVisible(False)
        trial_outer.addWidget(self.court_fee_custom_result)
        fee_layout.addWidget(self.court_fee_trial_row)

        self.court_fee_disclaimer = QLabel(COURT_FEE_DISCLAIMER)
        self.court_fee_disclaimer.setWordWrap(True)
        fee_layout.addWidget(self.court_fee_disclaimer)

        self.court_fee_group.setLayout(fee_layout)
        layout.addWidget(self.court_fee_group)
        self._last_court_fee_hint = None

        # --- Output directory ---------------------------------------------
        dir_group = QGroupBox("保存位置")
        dir_layout = QVBoxLayout()
        self.dir_label = QLabel(self.output_dir)
        self.dir_label.setWordWrap(True)
        dir_layout.addWidget(self.dir_label)

        dir_btn_layout = QHBoxLayout()
        self.change_dir_btn = QPushButton("更改目录")
        self.change_dir_btn.setObjectName(SECONDARY_BUTTON)
        self.change_dir_btn.setAccessibleName("更改输出目录")
        self.change_dir_btn.clicked.connect(self.change_directory)
        dir_btn_layout.addWidget(self.change_dir_btn)

        self.open_dir_btn = QPushButton("打开输出目录")
        self.open_dir_btn.setObjectName(SECONDARY_BUTTON)
        self.open_dir_btn.setAccessibleName("打开输出目录")
        self.open_dir_btn.clicked.connect(self.open_output_directory)
        dir_btn_layout.addWidget(self.open_dir_btn)

        self.reset_dir_btn = QPushButton("恢复默认（桌面）")
        self.reset_dir_btn.setObjectName(SECONDARY_BUTTON)
        self.reset_dir_btn.setAccessibleName("恢复默认保存位置")
        self.reset_dir_btn.setAccessibleDescription("将导出目录恢复为当前用户桌面")
        self.reset_dir_btn.clicked.connect(self.reset_directory)
        dir_btn_layout.addWidget(self.reset_dir_btn)
        dir_btn_layout.addStretch()
        dir_btn_widget = QWidget()
        dir_btn_widget.setLayout(dir_btn_layout)
        dir_layout.addWidget(dir_btn_widget)

        dir_group.setLayout(dir_layout)
        layout.addWidget(dir_group)

        # --- Latest export result (hidden until a successful export) ------
        self.result_group = QGroupBox("本次生成结果")
        result_layout = QVBoxLayout()
        self.result_label = QLabel("")
        self.result_label.setObjectName(SUCCESS_LABEL)
        self.result_label.setWordWrap(True)
        self.result_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        result_layout.addWidget(self.result_label)

        result_btn_layout = QHBoxLayout()
        self.open_result_btn = QPushButton("打开本次生成的文件夹")
        self.open_result_btn.setObjectName(SECONDARY_BUTTON)
        self.open_result_btn.setAccessibleName("打开本次生成的文件夹")
        self.open_result_btn.clicked.connect(self.open_last_export_directory)
        result_btn_layout.addWidget(self.open_result_btn)
        result_btn_layout.addStretch()
        result_layout.addLayout(result_btn_layout)

        self.result_group.setLayout(result_layout)
        self.result_group.setVisible(False)
        layout.addWidget(self.result_group)

        self.last_export_dir = None

        self.setLayout(_wrap_in_scroll(layout))

    @staticmethod
    def _build_doc_card(icon, title, desc):
        card = QWidget()
        card.setObjectName(DOC_CARD)
        card_layout = QHBoxLayout(card)
        card_layout.setSpacing(8)

        icon_label = QLabel(icon)
        icon_label.setObjectName(DOC_CARD_ICON)
        icon_label.setFixedSize(32, 32)
        icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        card_layout.addWidget(icon_label)

        text_layout = QVBoxLayout()
        text_layout.setSpacing(2)
        title_label = QLabel(title)
        title_label.setObjectName(DOC_CARD_TITLE)
        text_layout.addWidget(title_label)
        desc_label = QLabel(desc)
        desc_label.setObjectName(DOC_CARD_DESC)
        desc_label.setWordWrap(True)
        text_layout.addWidget(desc_label)
        card_layout.addLayout(text_layout)
        card_layout.addStretch()
        return card

    # ------------------------------------------------------------------ #
    # Document set follows the labour procedural stage
    # ------------------------------------------------------------------ #

    def _arbitration_mode(self):
        """True when the labour case has not yet filed for arbitration."""
        wizard = self.wizard()
        if wizard is None or wizard.field("case_type") != "labor":
            return False
        from utils.labor_security import PROCEDURE_NOT_APPLIED

        return wizard.labor_claim_page.get_labor_procedure() == PROCEDURE_NOT_APPLIED

    def _configure_document_cards(self, arbitration_mode):
        specs = (
            ("仲", "劳动仲裁申请书", "申请人、仲裁请求与理由")
            if arbitration_mode
            else ("诉", "民事起诉状", "当事人、请求与理由")
        )
        for spec, (card, icon_label, title_label, desc_label) in zip(
            (specs,
             ("证", "证据清单", "证据与证明目的"),
             ("送", "送达地址确认书", "法院送达地址确认")),
            self._doc_cards,
        ):
            icon_label.setText(spec[0])
            title_label.setText(spec[1])
            desc_label.setText(spec[2])

        # The court-addressed form is not part of the arbitration set.
        self._doc_cards[2][0].setVisible(not arbitration_mode)
        if arbitration_mode:
            self.intro_label.setText(
                "信息收集完毕，建议先预览完整劳动仲裁申请书，核对无误后再生成文书。"
            )
            self.preview_btn.setText("预览仲裁申请书")
            self.preview_btn.setAccessibleName("预览劳动仲裁申请书")
        else:
            self.intro_label.setText(
                "信息收集完毕，建议先预览完整起诉状，核对无误后再生成文书。"
            )
            self.preview_btn.setText("预览起诉状")
            self.preview_btn.setAccessibleName("预览起诉状")

    def initializePage(self):
        arbitration_mode = self._arbitration_mode()
        self._configure_document_cards(arbitration_mode)
        wizard = self.wizard()
        messages = []
        if wizard is not None:
            if not wizard.evidence_page.get_exportable_evidence_items():
                messages.append("暂无可导出的证据。可返回上一步确认或添加证据，也可继续导出空白清单。")
            if arbitration_mode and wizard.party_page.third_party_widgets:
                messages.append("已填写的第三人信息会保留在草稿中，仅用于民事文书。")
        _set_status(self.evidence_hint, "\n".join(messages))
        self.refresh_court_fee_hint()
        self.refresh_preservation_ui()

    def _on_preservation_toggled(self, checked):
        self._preservation_data["enabled"] = bool(checked)
        self.refresh_preservation_ui()

    def get_preservation_data(self) -> dict:
        """Return a clean copy of the preservation config bounded by current defendants."""
        data = PreservationApplication.from_dict(self._preservation_data).to_dict()
        data["enabled"] = bool(self.preservation_checkbox.isChecked())
        wizard = self.wizard()
        if wizard is not None and hasattr(wizard, "party_page"):
            def_count = len(wizard.party_page.get_party_data().get("defendants", []))
            data["target_defendant_indices"] = [
                idx for idx in data["target_defendant_indices"] if 0 <= idx < def_count
            ]
        return data

    def set_preservation_data(self, data):
        """Restore preservation config from a draft without triggering dialogs."""
        normalized = PreservationApplication.from_dict(data).to_dict()
        self._preservation_data = normalized
        was_blocked = self.preservation_checkbox.blockSignals(True)
        try:
            self.preservation_checkbox.setChecked(bool(normalized["enabled"]))
        finally:
            self.preservation_checkbox.blockSignals(was_blocked)
        self.refresh_preservation_ui()

    def has_preservation_input(self) -> bool:
        """True when the user toggled or entered any preservation configuration."""
        return not PreservationApplication.from_dict(self.get_preservation_data()).is_default_empty()

    def refresh_preservation_ui(self):
        """Synchronize preservation card, action buttons and live gate status."""
        arbitration_mode = self._arbitration_mode()
        enabled = bool(self.preservation_checkbox.isChecked())
        self.preservation_checkbox.setEnabled(not arbitration_mode)
        self.preservation_config_btn.setVisible(enabled)
        self.preservation_preview_btn.setVisible(enabled)
        self.preservation_config_btn.setEnabled(enabled and not arbitration_mode)
        self.preservation_preview_btn.setEnabled(enabled and not arbitration_mode)
        self._preservation_card.setVisible(enabled and not arbitration_mode)

        if arbitration_mode:
            if enabled:
                self.preservation_status_label.setObjectName(WARNING_LABEL)
                _set_status(
                    self.preservation_status_label,
                    "当前处于“尚未申请劳动仲裁”阶段，仅导出劳动仲裁申请书与证据清单，暂不支持随附《诉讼中财产保全申请书》；"
                    "请取消勾选后导出，或待进法院起诉阶段再使用。",
                )
            else:
                _set_status(self.preservation_status_label, "")
            return

        if not enabled:
            _set_status(self.preservation_status_label, "")
            return

        wizard = self.wizard()
        if wizard is None:
            return
        try:
            from presenters.model_builder import build_case_model

            model = build_case_model(wizard)
            elig = evaluate_preservation_eligibility(model, self.get_preservation_data())
        except Exception:
            _set_status(self.preservation_status_label, "请点击“配置保全信息…”完善保全申请要素。")
            return

        if not elig.eligible:
            self.preservation_status_label.setObjectName(ERROR_LABEL)
            _set_status(self.preservation_status_label, f"待完善后方可导出保全申请书：{elig.reason}")
        elif elig.warnings:
            self.preservation_status_label.setObjectName(WARNING_LABEL)
            _set_status(
                self.preservation_status_label,
                "已就绪（附风险提示）：" + "；".join(elig.warnings),
            )
        else:
            self.preservation_status_label.setObjectName(SUCCESS_LABEL)
            data = self.get_preservation_data()
            _set_status(
                self.preservation_status_label,
                f"已配置诉讼中财产保全（请求金额：{data['amount']} 元），导出时将同步生成第 4 份文书。",
            )

    def open_preservation_dialog(self):
        """Open the structured preservation configuration modal."""
        from views.preservation_dialog import PreservationConfigDialog

        dialog = PreservationConfigDialog(self.wizard(), self.get_preservation_data(), self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self._preservation_data = dialog.get_data()
            was_blocked = self.preservation_checkbox.blockSignals(True)
            try:
                self.preservation_checkbox.setChecked(True)
            finally:
                self.preservation_checkbox.blockSignals(was_blocked)
            self.refresh_preservation_ui()
        dialog.deleteLater()

    def show_preservation_preview(self):
        """Show the read-only preview of the optional property preservation application."""
        from views import dialogs

        wizard = self.wizard()
        if wizard is None:
            return
        try:
            from presenters.model_builder import build_case_model
            from utils.document_preview import (
                build_preservation_html,
                build_preservation_text,
            )

            model = build_case_model(wizard)
            elig = evaluate_preservation_eligibility(model)
            if not elig.eligible:
                dialogs.warning(self, "财产保全预览不可用", elig.reason)
                return
            preview_text = build_preservation_text(model)
            preview_html = build_preservation_html(model)
        except Exception as exc:
            dialogs.warning(self, "预览不可用", f"暂时无法生成《财产保全申请书》预览：\n{exc}")
            return

        self._last_preservation_preview_text = preview_text
        self._last_preservation_preview_html = preview_html
        dialog = _PreviewDialog("财产保全申请书预览", preview_text, self, html=preview_html)
        dialog.exec()
        dialog.deleteLater()

    def refresh_court_fee_hint(self):
        """Recompute the read-only court fee reference from the active wizard."""
        self.court_fee_custom_input.clear()
        self.court_fee_custom_result.clear()
        self.court_fee_custom_result.setVisible(False)

        wizard = self.wizard()
        hint = None
        if wizard is not None:
            try:
                from presenters.model_builder import build_case_model

                model = build_case_model(wizard)
                hint = build_court_fee_hint(model)
            except Exception:
                hint = None

        if hint is None:
            hint = CourtFeeHint(
                mode="property_uncomputed",
                summary_text="暂未获取完整案情标的额，可在下方输入金额进行财产案件受理费只读试算。",
                allow_custom_trial=True,
            )

        self._last_court_fee_hint = hint
        self.court_fee_label.setText(hint.summary_text)
        self.court_fee_disclaimer.setText(hint.disclaimer)
        self.court_fee_trial_row.setVisible(hint.allow_custom_trial)

    def _update_custom_court_fee(self, text):
        cleaned = (text or "").strip()
        if not cleaned:
            self.court_fee_custom_result.clear()
            self.court_fee_custom_result.setVisible(False)
            return
        try:
            estimate = estimate_property_case_fee(cleaned)
        except CalculationError:
            self.court_fee_custom_result.setText(
                "请输入大于 0 的有效金额数字（仅作试算，不保存）。"
            )
            self.court_fee_custom_result.setVisible(True)
            return
        self.court_fee_custom_result.setText(
            f"试算参考（第 13 条第 1 项）：普通程序 {format_money(estimate.ordinary_fee)} 元"
            f" ｜ 简易程序减半 {format_money(estimate.simplified_fee)} 元"
            f"（{estimate.bracket_label}）"
        )
        self.court_fee_custom_result.setVisible(True)

    # ------------------------------------------------------------------ #
    # Output directory
    # ------------------------------------------------------------------ #

    def get_output_directory(self):
        """Return the currently configured output directory."""
        return self.output_dir

    def change_directory(self):
        """Let the user pick a different output directory via a file dialog."""
        new_dir = QFileDialog.getExistingDirectory(
            self,
            "选择保存目录",
            self.output_dir,
        )
        if new_dir:
            self.output_dir = new_dir
            self.dir_label.setText(new_dir)
            save_preferred_output_dir(new_dir)

    def reset_directory(self):
        """Reset output directory back to the user's Desktop and clear preference."""
        desktop_dir = default_output_directory()
        self.output_dir = desktop_dir
        self.dir_label.setText(desktop_dir)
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

    def open_last_export_directory(self):
        """Open the folder of the latest successful export."""
        if self.last_export_dir:
            self._open_folder(self.last_export_dir)

    def open_output_directory(self):
        """Open the configured output directory in the system file explorer."""
        self._open_folder(self.output_dir)

    @staticmethod
    def _open_folder(path):
        if not os.path.isdir(path):
            try:
                os.makedirs(path, exist_ok=True)
            except OSError:
                pass
        try:
            if os.name == "nt":
                os.startfile(path)  # type: ignore[attr-defined]
            else:
                import subprocess
                subprocess.Popen(["xdg-open", path])
        except Exception:
            pass

    # ------------------------------------------------------------------ #
    # Preview
    # ------------------------------------------------------------------ #

    def show_preview(self):
        """Show the complete complaint in a document-style preview dialog."""
        from views import dialogs
        from views.widgets import CASE_TYPE_LABELS

        wizard = self.wizard()
        case_type = wizard.field("case_type")
        label = (
            CASE_TYPE_LABELS.get(case_type, "未知案由")
            if isinstance(case_type, str) else "未知案由"
        )

        arbitration_mode = self._arbitration_mode()
        try:
            from presenters.model_builder import build_case_model

            model = build_case_model(wizard)
            if arbitration_mode:
                from utils.document_preview import (
                    build_arbitration_html,
                    build_arbitration_text,
                )

                preview_text = build_arbitration_text(model)
                preview_html = build_arbitration_html(model)
            else:
                from utils.document_preview import (
                    build_complaint_html,
                    build_complaint_text,
                )

                preview_text = build_complaint_text(model)
                preview_html = build_complaint_html(model)
        except Exception as exc:  # a preview failure must never crash the wizard
            dialogs.warning(self, "预览不可用", f"暂时无法生成“{label}”预览：\n{exc}")
            return

        # Stash the text so tests can inspect it without a modal dialog.
        self._last_preview_text = preview_text
        self._last_preview_html = preview_html

        dialog_title = "劳动仲裁申请书预览" if arbitration_mode else "民事起诉状预览"
        dialog = _PreviewDialog(dialog_title, preview_text, self, html=preview_html)
        dialog.exec()
        dialog.deleteLater()
