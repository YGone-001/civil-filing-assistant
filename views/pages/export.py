"""Coordinate the final wizard page. Each refresh uses one short-lived case snapshot."""

from dataclasses import dataclass

from PySide6.QtCore import QEvent, Qt
from PySide6.QtWidgets import QFrame, QScrollArea, QSplitter, QVBoxLayout, QWidget

from models.base import CaseTemplate
from models.preservation import PreservationEligibility
from presenters.export_review import export_review_items
from views.export_directory import ExportDirectoryPanel
from views.export_documents import DocumentCards
from views.export_fees import CourtFeePanel
from views.export_preservation import PreservationPanel
from views.export_preview import ExportPreviewPane, _PreviewDialog  # re-export for wizard_pages
from views.export_review import ExportReviewPanel
from views.pages.base import _TitledPage
from views.pages.common import _set_status
from views.theme import EXPORT_MAX_WIDTH, SPACING_MD
from views.widgets import content_column


@dataclass(frozen=True)
class _Snapshot:
    model: CaseTemplate | None
    arbitration: bool
    eligibility: PreservationEligibility | None
    pending_evidence: int


class _ExportPanelScrollArea(QScrollArea):
    """Reserve the content minimum plus the vertical scrollbar in the splitter."""

    def minimumSizeHint(self):
        hint = super().minimumSizeHint()
        content = self.widget()
        if content is not None:
            width = (content.minimumSizeHint().width()
                     + self.verticalScrollBar().sizeHint().width()
                     + 2 * self.frameWidth())
            hint.setWidth(max(340, width, hint.width()))
        return hint

    def eventFilter(self, watched, event):
        if watched is self.widget() and event.type() == QEvent.Type.LayoutRequest:
            # Optional panels change the content minimum as they are revealed.
            self.updateGeometry()
        return super().eventFilter(watched, event)


class ExportPage(_TitledPage):
    def __init__(self):
        super().__init__()
        self.set_page_title("核对与导出")
        self.setFinalPage(True)

        self.workbench_splitter = QSplitter(Qt.Orientation.Horizontal)
        self.workbench_splitter.setChildrenCollapsible(False)
        self.workbench_splitter.setHandleWidth(8)

        left_scroll = _ExportPanelScrollArea()
        left_scroll.setWidgetResizable(True)
        left_scroll.setFrameShape(QFrame.Shape.NoFrame)

        left_content = QWidget()
        layout = QVBoxLayout(left_content)
        layout.setContentsMargins(0, 0, 4, 0)
        layout.setSpacing(SPACING_MD)

        self.review_panel = ExportReviewPanel()
        self.review_panel.requested.connect(self._review_target)
        layout.addWidget(self.review_panel)

        self.documents = DocumentCards()
        self.documents.requested.connect(self._switch_preview_tab)
        layout.addWidget(self.documents)

        self.preservation_group = PreservationPanel()
        self.preservation_group.changed.connect(self.refresh_inline_preview)
        self.preservation_group.configureRequested.connect(self.open_preservation_dialog)
        self.preservation_group.previewRequested.connect(self.show_preservation_preview)
        layout.addWidget(self.preservation_group)

        self.court_fee_group = CourtFeePanel()
        layout.addWidget(self.court_fee_group)

        self.directory = ExportDirectoryPanel()
        self.directory.resultReady.connect(self._reveal_export_result)
        layout.addWidget(self.directory)
        layout.addWidget(self.directory.result_group)
        layout.addStretch(1)
        left_scroll.setWidget(left_content)

        self.preview = ExportPreviewPane(self.documents)
        self.preview.tabRequested.connect(self._switch_preview_tab)
        self.preview.enlargeRequested.connect(self.show_preview)
        self.workbench_splitter.addWidget(left_scroll)
        self.workbench_splitter.addWidget(self.preview)
        self.workbench_splitter.setStretchFactor(0, 46)
        self.workbench_splitter.setStretchFactor(1, 54)
        self.workbench_splitter.setSizes([480, 560])

        outer = QVBoxLayout()
        outer.setContentsMargins(0, 4, 0, 0)
        outer.addWidget(self.workbench_splitter, 1)
        self.setLayout(content_column(outer, max_width=EXPORT_MAX_WIDTH))
        self._bind_controls()

    def _bind_controls(self):
        """Keep the existing widget handles for the wizard, UI tools and keyboard tests."""
        self._doc_cards = self.documents._doc_cards
        self._preservation_card = self.documents._preservation_card
        self.evidence_hint = self.documents.evidence_hint
        self._preview_tabs = self.preview._preview_tabs
        self.preview_main_tab = self.preview.preview_main_tab
        self.preview_pres_tab = self.preview.preview_pres_tab
        self.intro_label = self.preview.intro_label
        self.inline_preview = self.preview.inline_preview
        self.preview_btn = self.preview.preview_btn
        self.preservation_checkbox = self.preservation_group.preservation_checkbox
        self.preservation_scope_note = self.preservation_group.preservation_scope_note
        self.preservation_status_label = self.preservation_group.preservation_status_label
        self.preservation_config_btn = self.preservation_group.preservation_config_btn
        self.preservation_preview_btn = self.preservation_group.preservation_preview_btn
        self.court_fee_label = self.court_fee_group.court_fee_label
        self.court_fee_disclaimer = self.court_fee_group.court_fee_disclaimer
        self.court_fee_trial_row = self.court_fee_group.court_fee_trial_row
        self.court_fee_custom_input = self.court_fee_group.court_fee_custom_input
        self.court_fee_custom_result = self.court_fee_group.court_fee_custom_result
        self.dir_label = self.directory.dir_label
        self.omit_party_names = self.directory.omit_party_names
        self.change_dir_btn = self.directory.change_dir_btn
        self.open_dir_btn = self.directory.open_dir_btn
        self.reset_dir_btn = self.directory.reset_dir_btn
        self.result_group = self.directory.result_group
        self.result_label = self.directory.result_label
        self.open_result_btn = self.directory.open_result_btn

    def _arbitration_mode(self):
        """True when the labour case has not yet filed for arbitration."""
        wizard = self.wizard()
        if wizard is None or wizard.field("case_type") != "labor":
            return False
        from utils.labor_security import PROCEDURE_NOT_APPLIED

        return wizard.labor_claim_page.get_labor_procedure() == PROCEDURE_NOT_APPLIED

    def _snapshot(self):
        from presenters.model_builder import build_case_model

        arbitration = self._arbitration_mode()
        wizard = self.wizard()
        try:
            model = build_case_model(wizard)
            # Only a validated case can be used to look up cached evidence.
            pending = len(wizard.evidence_page.pending_suggestion_rows())
        except Exception:
            # All panels see the same failure. Retry only on the next user action.
            return _Snapshot(None, arbitration, None, 0)
        return _Snapshot(model, arbitration, self.preservation_group.assess(model, arbitration), pending)

    def initializePage(self):
        self.preservation_group.manual_claim_confirmed = False
        snapshot = self._snapshot()
        self.court_fee_group.refresh(snapshot.model)
        self.refresh_inline_preview(snapshot)
        self.workbench_splitter.widget(0).verticalScrollBar().setValue(0)

    def cleanupPage(self):
        self.preservation_group.end_visit()
        self.preview.clear()
        self.review_panel.set_items([])
        self.court_fee_group.clear()
        _set_status(self.evidence_hint, "")

    def select_case_type(self, case_type):
        if self.preservation_group.select_case(case_type):
            self.cleanupPage()
            self.preview.active_tab = "main"
            self.directory.clear_result()

    def _defendant_keys(self):
        wizard = self.wizard()
        if wizard is None:
            return []
        return [card["party_id"] for card in wizard.party_page.defendant_widgets]

    @property
    def manual_claim_confirmed(self):
        return self.preservation_group.manual_claim_confirmed

    def get_preservation_data(self):
        return self.preservation_group.get_data(self._defendant_keys())

    def snapshot_case_preservation(self, case_type):
        return self.preservation_group.snapshot_case(case_type, self._defendant_keys())

    def set_preservation_data(self, data, *, manual_claim_confirmed=False):
        self.preservation_group.set_data(
            data, self._defendant_keys(), manual_claim_confirmed=manual_claim_confirmed,
        )

    def has_preservation_input(self):
        return self.preservation_group.has_input(self._defendant_keys())

    def open_preservation_dialog(self, *, focus_targets=False):
        self.preservation_group.open_dialog(
            self.wizard(), self._defendant_keys(), focus_targets=focus_targets,
        )

    def _sync_review(self, snapshot):
        """Update the available documents and all preservation messages together."""
        enabled = self.preservation_group.enabled
        self.preservation_group.refresh(snapshot.arbitration, snapshot.eligibility)
        self.preview.configure(snapshot.arbitration, enabled)
        messages = []
        if snapshot.model is not None:
            if not snapshot.model.evidences:
                messages.append("暂无可导出的证据。可返回上一步确认或添加证据，也可继续导出空白清单。")
            if snapshot.arbitration and self.wizard().party_page.third_party_widgets:
                messages.append("已填写的第三人信息会保留在草稿中，仅用于民事文书。")
        _set_status(self.evidence_hint, "\n".join(messages))
        self.review_panel.set_items(export_review_items(
            snapshot.model, pending_count=snapshot.pending_evidence,
            preservation_enabled=enabled, arbitration=snapshot.arbitration,
            eligibility=snapshot.eligibility,
        ))

    def _switch_preview_tab(self, tab):
        self.refresh_inline_preview(tab=tab)

    def refresh_inline_preview(self, snapshot=None, *, tab=None):
        snapshot = snapshot or self._snapshot()
        self._sync_review(snapshot)
        if tab is not None:
            self.preview.select(tab)
        self.preview.render(snapshot.model, snapshot.eligibility)

    def _show_full_preview(self, tab=None):
        if self.wizard() is None:
            return
        snapshot = self._snapshot()
        self._sync_review(snapshot)
        self.preview.render(
            snapshot.model, snapshot.eligibility, enlarge_tab=tab or self.preview.active_tab,
        )

    def show_preview(self):
        self._show_full_preview()

    def show_preservation_preview(self):
        self._show_full_preview("preservation")

    @property
    def _active_preview_tab(self):
        return self.preview.active_tab

    @property
    def _last_preview_text(self):
        return self.preview.last_text

    @property
    def _last_preview_html(self):
        return self.preview.last_html

    def _review_target(self, target):
        wizard = self.wizard()
        if target == "disable":
            self.preservation_checkbox.setFocus()
            self.workbench_splitter.widget(0).ensureWidgetVisible(self.preservation_checkbox)
        elif target in ("targets", "configure"):
            self.open_preservation_dialog(focus_targets=target == "targets")
        elif target == "evidence":
            wizard._jump_to_step(4)
            page = wizard.evidence_page
            rows = page.pending_suggestion_rows()
            if rows:
                page.table.setCurrentCell(rows[0], 0)
                page.table.selectRow(rows[0])
            page.table.setFocus()
        elif target in ("property", "wages"):
            wizard._jump_to_step(3)
            if target == "property":
                wizard.property_claim_page.focus_review_field()
            else:
                wizard.labor_claim_page.unpaid_months.setFocus()

    @property
    def output_dir(self):
        return self.directory.output_dir

    @output_dir.setter
    def output_dir(self, path):
        self.directory.output_dir = path

    @property
    def last_export_dir(self):
        return self.directory.last_export_dir

    @last_export_dir.setter
    def last_export_dir(self, path):
        self.directory.last_export_dir = path

    def get_output_directory(self):
        return self.directory.output_dir

    def change_directory(self):
        self.directory.change_directory()

    def reset_directory(self):
        self.directory.reset_directory()

    def show_export_result(self, target_dir, files):
        self.directory.show_export_result(target_dir, files)

    def _reveal_export_result(self):
        self.workbench_splitter.widget(0).ensureWidgetVisible(self.open_result_btn)

    def open_last_export_directory(self):
        self.directory.open_last_export_directory()

    def open_output_directory(self):
        self.directory.open_output_directory()
