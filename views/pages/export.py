"""Coordinate the final wizard page. Each refresh uses one short-lived case snapshot."""

from dataclasses import dataclass

from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtWidgets import QFrame, QLabel, QScrollArea, QSplitter, QVBoxLayout, QWidget

from models.base import CaseTemplate
from models.preservation import PreservationEligibility
from presenters.case_checks import ExportNotice, case_notice, incomplete_parties_notice, preservation_notice, unavailable_case_notice, unsupported_case_notice
from presenters.export_review import ReviewItem, export_review_items
from views.export_directory import ExportDirectoryPanel
from views.export_documents import DocumentCards
from views.export_fees import CourtFeePanel
from views.export_preservation import PreservationPanel
from views.export_preview import ExportPreviewPane, _PreviewDialog  # re-export for wizard_pages
from views.export_review import ExportReviewPanel
from views.pages.base import _TitledPage
from views.pages.common import _ClaimSectionNavigation, _set_status
from views.theme import ERROR_LABEL, EXPORT_MAX_WIDTH, HINT_LABEL, SPACING_MD, SPACING_SM
from views.widgets import content_column


@dataclass(frozen=True)
class _Snapshot:
    model: CaseTemplate | None
    arbitration: bool
    eligibility: PreservationEligibility | None
    pending_evidence: int
    choices: dict | None = None
    case_assessment: ExportNotice | None = None
    preservation_assessment: ExportNotice | None = None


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
    review_state_changed = Signal()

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
        outer.setSpacing(SPACING_SM)
        self.review_summary = QLabel()
        self.review_summary.setObjectName(HINT_LABEL)
        self.review_summary.setTextFormat(Qt.TextFormat.PlainText)
        self.review_summary.setWordWrap(True)
        self.review_summary.setAccessibleDescription("显示本次已发现的首项案情问题、独立保全检查及普通提醒；不表示所有待修改内容均已枚举，生成时仍会再次校验。")
        self.review_summary.setToolTip(self.review_summary.accessibleDescription())
        outer.addWidget(self.review_summary)
        self._review_items = ()
        self.directory.stateChanged.connect(self._render_review_summary)
        self._set_review_items([self._unavailable_item()])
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

    @classmethod
    def _unavailable_item(cls):
        notice = unavailable_case_notice()
        return ReviewItem(notice.target, notice.message, "返回案情", True)

    def _snapshot(self):
        from presenters.model_builder import build_export_snapshot, is_supported_case_type

        arbitration = self._arbitration_mode()
        wizard = self.wizard()
        precheck = None
        try:
            case_type = wizard.field("case_type")
            if not is_supported_case_type(case_type):
                return _Snapshot(None, arbitration, None, 0, case_assessment=unsupported_case_notice())
            if not wizard.party_page.parties_complete():
                precheck = incomplete_parties_notice()
            limit_notice = wizard.input_limit_notice()
            if limit_notice is not None:
                return _Snapshot(None, arbitration, None, 0,
                                 case_assessment=precheck or limit_notice)
            model, choices = build_export_snapshot(wizard)
            pending = len(wizard.evidence_page.pending_suggestion_rows())
        except Exception:
            return _Snapshot(None, arbitration, None, 0, case_assessment=precheck or unavailable_case_notice())
        try:
            assessment = precheck or case_notice(case_type, model, choices)
        except Exception:
            assessment = unavailable_case_notice()
        # Assess preservation independently, even if the case gate blocks. The
        # actual final notice uses precisely the same evaluator outcome.
        eligibility = self.preservation_group.assess(model, False)
        if self.preservation_group.enabled and eligibility is None:
            protection = ExportNotice("暂无法核对", "暂无法核对保全信息，请检查配置。", target="configure")
        else:
            protection = preservation_notice(model, eligibility=eligibility)
        return _Snapshot(model, arbitration, eligibility, pending, choices, assessment, protection)

    @property
    def first_blocking_review(self):
        return next((item for item in self._review_items if item.blocking), None)

    def _set_review_items(self, items):
        self._review_items = tuple(items)
        blocking = sum(item.blocking for item in items)
        self._render_review_summary()
        style = ERROR_LABEL if blocking else HINT_LABEL
        if self.review_summary.objectName() != style:
            self.review_summary.setObjectName(style)
            self.review_summary.style().unpolish(self.review_summary)
            self.review_summary.style().polish(self.review_summary)
        self.review_panel.set_items(items)
        self.review_state_changed.emit()

    def _render_review_summary(self, *_):
        blocking = sum(item.blocking for item in self._review_items)
        ordinary = len(self._review_items) - blocking
        self.review_summary.setText(f"已发现：阻止生成 {blocking} 项  |  普通提醒 {ordinary} 项  |  {self.directory.state_summary}")

    def focus_blocking_review(self):
        item = self.first_blocking_review
        if item is not None:
            self._review_target(item)
            return True
        return False

    def initializePage(self):
        self.preservation_group.manual_claim_confirmed = False
        snapshot = self._snapshot()
        self.court_fee_group.refresh(snapshot.model)
        self.refresh_inline_preview(snapshot)
        self.workbench_splitter.widget(0).verticalScrollBar().setValue(0)

    def cleanupPage(self):
        self.preservation_group.end_visit()
        self.preview.clear()
        self._set_review_items([])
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
        self._set_review_items(export_review_items(
            snapshot.model, pending_count=snapshot.pending_evidence,
            case_assessment=snapshot.case_assessment, preservation_assessment=snapshot.preservation_assessment,
        ))
        self.directory.sync_context(snapshot.model, snapshot.choices)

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

    @staticmethod
    def _sync_claim_section(page, widget):
        nav = page.findChild(_ClaimSectionNavigation)
        if nav is None or widget is None:
            return
        nav.refresh()
        for index, section in enumerate(nav._visible_sections):
            if section is widget or section.isAncestorOf(widget):
                # Only synchronize the chapter selector; its explicit Jump
                # action is not invoked and neither focus nor input is changed.
                nav.section_combo.setCurrentIndex(index)
                break

    @staticmethod
    def _claim_focus(page, key):
        resolver = getattr(page, "_widget_for_focus_key", None)
        if callable(resolver):
            try:
                widget = resolver(key)
            except (KeyError, IndexError, ValueError):
                widget = None
        else:
            aliases = {
                "adult_hs_enrolled": "adult_hs_unknown", "adult_independent": "adult_indep_unknown",
            }
            if key == "increase_grounds":
                widget = next(iter(getattr(page, "_increase_ground_checks", {}).values()), None)
            else:
                widget = getattr(page, aliases.get(key, key), None) if key else None
        if widget is None and key:
            # Technical input notices use the registered widget attribute.
            widget = getattr(page, key, None)
        if isinstance(widget, QWidget) and widget.isVisibleTo(page) and widget.isEnabled():
            widget.setFocus()
            ExportPage._sync_claim_section(page, widget)
            parent = widget.parentWidget()
            while parent is not None and parent is not page:
                if isinstance(parent, QScrollArea):
                    parent.ensureWidgetVisible(widget)
                    break
                parent = parent.parentWidget()
        else:
            # An evaluator without a field key identifies a page, not a guessed
            # field. The chapter control supplies a truthful page-level target.
            nav = page.findChild(_ClaimSectionNavigation)
            if nav is not None:
                nav.section_combo.setFocus()

    def _review_target(self, item):
        wizard = self.wizard()
        if wizard is None:
            return
        target = item.target if isinstance(item, ReviewItem) else item
        focus_key = item.focus_key if isinstance(item, ReviewItem) else ""
        from views.input_contract_check import focus_input_limit

        if focus_key.startswith(("party:", "agent:")):
            # Pure model checks use the same role/card coordinates.
            focus_key = "limit:" + focus_key
        if focus_key.startswith("evidence:"):
            # Rendered evidence omits default suggestions; map the exported
            # ordinal to the actual editable row, never to a pending suggestion.
            parts = focus_key.split(":")
            rows = wizard.evidence_page.snapshot_evidence(wizard.field("case_type"))["rows"]
            positions = [i for i, row in enumerate(rows)
                         if not row["suggested"] and row["name"].strip()]
            ordinal = int(parts[1])
            if ordinal < len(positions):
                focus_key = f"limit:evidence:{positions[ordinal]}:{1 if parts[2] in ('target', 'note') else 0}"
        if focus_input_limit(wizard, focus_key):
            return
        if target == "disable":
            self.preservation_checkbox.setFocus()
            self.workbench_splitter.widget(0).ensureWidgetVisible(self.preservation_checkbox)
        elif target in ("targets", "configure"):
            self.open_preservation_dialog(focus_targets=target == "targets")
        elif target == "case":
            wizard._jump_to_step(1)
            if wizard.currentPage() is wizard.case_selection_page:
                selection = wizard.case_selection_page
                cards = [card for _, card in selection._case_cards if card.isVisible() and card.isEnabled()]
                card = next((card for card in cards if card.isChecked()), cards[0] if cards else None)
                if card is not None:
                    card.setFocus()
                    selection.case_scroll.ensureWidgetVisible(card)
        elif target in ("party", "party_plaintiff"):
            wizard._jump_to_step(2)
            if wizard.currentPage() is wizard.party_page:
                if target == "party_plaintiff":
                    wizard.party_page.jump_to_role(0)
                else:
                    wizard.party_page.focus_first_invalid()
        elif target == "evidence":
            wizard._jump_to_step(4)
            page = wizard.evidence_page
            if wizard.currentPage() is page:
                rows = page.pending_suggestion_rows()
                if rows:
                    page.table.setCurrentCell(rows[0], 0)
                    page.table.selectRow(rows[0])
                page.table.setFocus()
        elif target in ("property", "wages", "claim"):
            wizard._jump_to_step(3)
            page = wizard.currentPage()
            if page is self:
                return
            if target == "property":
                wizard.property_claim_page.focus_review_field()
                self._sync_claim_section(page, wizard.focusWidget())
            elif target == "wages":
                wizard.labor_claim_page.unpaid_months.setFocus()
                self._sync_claim_section(page, wizard.labor_claim_page.unpaid_months)
            else:
                self._claim_focus(page, focus_key)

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
        failure = getattr(self.directory, "failure_label", None)
        target = failure if failure is not None and failure.isVisible() else self.open_result_btn
        self.workbench_splitter.widget(0).ensureWidgetVisible(target)

    def open_last_export_directory(self):
        self.directory.open_last_export_directory()

    def open_output_directory(self):
        self.directory.open_output_directory()
