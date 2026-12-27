# File: views/main_window.py
# Purpose: Main application window integrating the Wizard
# Encoding: UTF-8

import os

from PySide6.QtCore import QSize, Qt, Signal, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
    QWizard,
)

from presenters.model_builder import is_supported_case_type
from views import dialogs
from views import toast as toast_view
from views.draft_io import DraftSession, has_meaningful_session
from views.theme import (
    HEADER_DIVIDER,
    HINT_LABEL,
    PAGE_CONTENT_COLUMN,
    PRIMARY_BUTTON,
    SECONDARY_BUTTON,
    TITLE_HEADER_ROW,
)
from views.widgets import CASE_TYPE_LABELS, DraftActionBar, StepIndicator, page_title
from views.wizard_pages import (
    WelcomePage,
    CaseSelectionPage,
    PartyPage,
    LoanClaimPage,
    ContractClaimPage,
    RentalClaimPage,
    PropertyClaimPage,
    LaborClaimPage,
    DivorceClaimPage,
    ChildSupportClaimPage,
    LaborServiceClaimPage,
    EvidencePage,
    ExportPage,
)


def _wizard_window_sizes(available):
    """Return logical client sizes, allowing room for native frame decorations."""
    minimum_width, minimum_height = 960, 620
    default_width, default_height = 1180, 800
    if available is not None and available.isValid():
        # At 200% a 1920x1080 desktop has only about 960x520 logical
        # work-area pixels. Reserve window decorations before sizing the
        # client area; keep practical layout floors for still smaller screens.
        minimum_width = min(minimum_width, max(900, available.width() - 16))
        minimum_height = min(minimum_height, max(420, available.height() - 48))
        default_width = max(minimum_width, min(default_width, int(available.width() * 0.92)))
        default_height = max(minimum_height, min(default_height, int(available.height() * 0.9)))
    return QSize(default_width, default_height), QSize(minimum_width, minimum_height)

class LawsuitWizard(QWizard):
    BASE_WINDOW_TITLE = "民事立案文书助手"

    #: Emitted when the user clicks 保存草稿 on any page's action bar.
    save_draft_requested = Signal()
    #: Emitted when the user clicks 打开草稿 on any page's action bar.
    open_draft_requested = Signal()

    def __init__(self, demo_mode=False, demo_loan_repayment=False, demo_labor_status=None):
        super().__init__()
        self.setObjectName("wizardBody")
        self._active_draft_path = None
        self._last_draft_status = ""
        self._last_draft_observation = None
        self.setWindowTitle(self.BASE_WINDOW_TITLE)
        self.setWindowFlags(
            (self.windowFlags() & ~Qt.WindowType.WindowContextHelpButtonHint)
            | Qt.WindowType.WindowSystemMenuHint
            | Qt.WindowType.WindowMinimizeButtonHint
            | Qt.WindowType.WindowMaximizeButtonHint
            | Qt.WindowType.WindowCloseButtonHint
        )
        self._window_controls_synced = False
        # A ~5:4 form-oriented ratio: wide enough for two-column form pages and
        # the case-selection list, tall enough to keep claim/fact pages readable
        # with minimal scrolling.
        # Responsive default geometry: fit comfortably on 1366x768 laptops
        # (taskbar and title bar leave roughly 1366x700 usable) and grow on
        # larger displays instead of opening taller than the screen. Pages
        # scroll vertically, so a smaller window stays fully usable.
        screen = self.screen() or QApplication.primaryScreen()
        available = screen.availableGeometry() if screen is not None else None
        default_size, minimum_size = _wizard_window_sizes(available)
        self.setMinimumSize(minimum_size)
        self.resize(default_size)
        self.setWizardStyle(QWizard.ModernStyle)

        # Replace the stock English navigation labels with Chinese text. The
        # Export page's primary action is phrased around the three Word drafts.
        # QWizard's built-in navigation buttons ignore application QSS on
        # Windows, so each built-in role is replaced with an ordinary styled
        # QPushButton (theme objectNames); setButton() re-wires the built-in
        # behaviour for these roles (Back/Next/Finish/Cancel).
        for role, text, object_name in (
            (QWizard.BackButton, "上一步", SECONDARY_BUTTON),
            (QWizard.NextButton, "下一步", PRIMARY_BUTTON),
            (QWizard.FinishButton, "生成 Word 初稿", PRIMARY_BUTTON),
            (QWizard.CancelButton, "退出", SECONDARY_BUTTON),
        ):
            button = QPushButton(text)
            button.setObjectName(object_name)
            self.setButton(role, button)

        # 退出 is an explicit secondary action in the bottom navigation; the
        # QWizard CancelButton role still routes through reject(), so the
        # discard confirmation is kept for 退出, Esc and the window close.
        exit_button = self.button(QWizard.CancelButton)
        if exit_button is not None:
            exit_button.setAccessibleName("退出向导")
            exit_button.setAccessibleDescription("退出前会确认是否放弃当前填写的案件信息")
            exit_button.setToolTip("退出向导（会确认是否放弃当前填写内容）")

        # Qt's QWizard creates an internal, unnamed 32x32 QAbstractButton at the
        # top-left of the header area. On Windows it renders as a stray "back"
        # arrow overlapping the page title, and it has no function here because
        # navigation is provided by the standard Back/Next bar. Hide it (and
        # keep it hidden across page changes) without touching the real
        # navigation buttons, which are not direct children of the wizard.
        for child in self.children():
            if isinstance(child, QAbstractButton) and not child.text() and not child.objectName():
                child.hide()
        self.currentIdChanged.connect(self._hide_internal_wizard_buttons)

        # Define Page IDs
        self.PAGE_WELCOME = 0
        self.PAGE_CASE_SELECTION = 1
        self.PAGE_PARTY = 2
        self.PAGE_LOAN_CLAIM = 3
        self.PAGE_CONTRACT_CLAIM = 4
        self.PAGE_RENTAL_CLAIM = 5
        self.PAGE_PROPERTY_CLAIM = 6
        self.PAGE_LABOR_CLAIM = 7
        self.PAGE_DIVORCE_CLAIM = 8
        self.PAGE_EVIDENCE = 9
        self.PAGE_EXPORT = 10
        self.PAGE_CHILD_SUPPORT_CLAIM = 11
        self.PAGE_LABOR_SERVICE_CLAIM = 12

        # Add pages
        self.welcome_page = WelcomePage()
        self.case_selection_page = CaseSelectionPage()
        self.party_page = PartyPage()
        self.loan_claim_page = LoanClaimPage()
        self.contract_claim_page = ContractClaimPage()
        self.rental_claim_page = RentalClaimPage()
        self.property_claim_page = PropertyClaimPage()
        self.labor_claim_page = LaborClaimPage()
        self.divorce_claim_page = DivorceClaimPage()
        self.child_support_claim_page = ChildSupportClaimPage()
        self.labor_service_claim_page = LaborServiceClaimPage()
        self.evidence_page = EvidencePage()
        self.export_page = ExportPage()

        self.setPage(self.PAGE_WELCOME, self.welcome_page)
        self.setPage(self.PAGE_CASE_SELECTION, self.case_selection_page)
        self.setPage(self.PAGE_PARTY, self.party_page)
        self.setPage(self.PAGE_LOAN_CLAIM, self.loan_claim_page)
        self.setPage(self.PAGE_CONTRACT_CLAIM, self.contract_claim_page)
        self.setPage(self.PAGE_RENTAL_CLAIM, self.rental_claim_page)
        self.party_page.defendantsChanged.connect(self.rental_claim_page.sync_obligation_rows)
        self.setPage(self.PAGE_PROPERTY_CLAIM, self.property_claim_page)
        self.setPage(self.PAGE_LABOR_CLAIM, self.labor_claim_page)
        self.setPage(self.PAGE_DIVORCE_CLAIM, self.divorce_claim_page)
        self.setPage(self.PAGE_CHILD_SUPPORT_CLAIM, self.child_support_claim_page)
        self.party_page.plaintiffMembershipChanged.connect(
            self.child_support_claim_page.invalidate_representative_confirmation
        )
        self.setPage(self.PAGE_LABOR_SERVICE_CLAIM, self.labor_service_claim_page)
        self.setPage(self.PAGE_EVIDENCE, self.evidence_page)
        self.setPage(self.PAGE_EXPORT, self.export_page)
        self.case_selection_page.case_combo.currentIndexChanged.connect(self._sync_export_case)
        self._sync_export_case()

        # The five-step indicator maps every wizard page to its step. The
        # welcome page is a landing page and therefore shows no indicator.
        self.STEP_OF_PAGE = {
            self.PAGE_CASE_SELECTION: 1,
            self.PAGE_PARTY: 2,
            self.PAGE_LOAN_CLAIM: 3,
            self.PAGE_CONTRACT_CLAIM: 3,
            self.PAGE_RENTAL_CLAIM: 3,
            self.PAGE_PROPERTY_CLAIM: 3,
            self.PAGE_LABOR_CLAIM: 3,
            self.PAGE_DIVORCE_CLAIM: 3,
            self.PAGE_CHILD_SUPPORT_CLAIM: 3,
            self.PAGE_LABOR_SERVICE_CLAIM: 3,
            self.PAGE_EVIDENCE: 4,
            self.PAGE_EXPORT: 5,
        }
        self._step_indicators = []
        for page_id, page in (
            (self.PAGE_CASE_SELECTION, self.case_selection_page),
            (self.PAGE_PARTY, self.party_page),
            (self.PAGE_LOAN_CLAIM, self.loan_claim_page),
            (self.PAGE_CONTRACT_CLAIM, self.contract_claim_page),
            (self.PAGE_RENTAL_CLAIM, self.rental_claim_page),
            (self.PAGE_PROPERTY_CLAIM, self.property_claim_page),
            (self.PAGE_LABOR_CLAIM, self.labor_claim_page),
            (self.PAGE_DIVORCE_CLAIM, self.divorce_claim_page),
            (self.PAGE_CHILD_SUPPORT_CLAIM, self.child_support_claim_page),
            (self.PAGE_LABOR_SERVICE_CLAIM, self.labor_service_claim_page),
            (self.PAGE_EVIDENCE, self.evidence_page),
            (self.PAGE_EXPORT, self.export_page),
        ):
            self._attach_step_indicator(page, self.STEP_OF_PAGE[page_id])

        # Build the unified top chrome inside each page's centered content column:
        # StepIndicator (on non-welcome pages) -> Title + DraftActionBar row ->
        # 1px divider -> page body. Moving the utility actions to the top row
        # keeps the bottom navigation bar solely focused on Back/Next/Finish.
        self._draft_bars = []
        self._draft_status_labels = []
        for page in (
            self.welcome_page,
            self.case_selection_page,
            self.party_page,
            self.loan_claim_page,
            self.contract_claim_page,
            self.rental_claim_page,
            self.property_claim_page,
            self.labor_claim_page,
            self.divorce_claim_page,
            self.child_support_claim_page,
            self.labor_service_claim_page,
            self.evidence_page,
            self.export_page,
        ):
            self._attach_top_header(page)

        self.currentIdChanged.connect(self._update_step_indicators)
        self.currentIdChanged.connect(self._sync_export_finish)
        self.export_page.review_state_changed.connect(self._sync_export_finish)
        self.case_selection_page.case_combo.currentIndexChanged.connect(
            self._update_step_indicators
        )
        # Completed steps in the strip are back-navigation targets.
        for indicator in self._step_indicators:
            indicator.step_clicked.connect(self._jump_to_step)

        # Welcome page quick-entry actions
        self.welcome_page.start_requested.connect(self.next)
        self.welcome_page.open_draft_requested.connect(self.open_draft_requested.emit)
        self.welcome_page.quick_case_selected.connect(self._start_with_case_type)

        # Set start page
        self.setStartId(self.PAGE_WELCOME)

        # The presenter registers the Finish handler that runs the export.
        self.finish_handler = None
        self._discard_confirmed = False

        # Demo-mode plumbing: test-data entry points are hidden in production
        # and only exposed by an explicit --demo launch argument.
        self.demo_mode = bool(demo_mode)
        self.demo_loan_repayment = bool(demo_mode and demo_loan_repayment)
        self.demo_labor_status = demo_labor_status if demo_mode else None
        self.welcome_page.set_demo_mode(self.demo_mode)
        self.property_claim_page.set_demo_mode(self.demo_mode)

        # Connect the (demo-only) welcome-page fill button to the guarded path.
        self.welcome_page.fill_btn.clicked.connect(self._demo_fill)
        self.property_claim_page.fill_btn.clicked.connect(self._demo_fill)

        self._save_shortcut = QShortcut(QKeySequence.StandardKey.Save, self)
        self._save_shortcut.activated.connect(self.save_draft_requested.emit)
        self._open_shortcut = QShortcut(QKeySequence.StandardKey.Open, self)
        self._open_shortcut.activated.connect(self.open_draft_requested.emit)
        self._help_shortcut = QShortcut(QKeySequence(Qt.Key.Key_F1), self)
        self._help_shortcut.activated.connect(self._show_help)

        self._update_step_indicators()
        self.draft_session = DraftSession(self)
        self._draft_guard = None
        self._draft_status_timer = QTimer(self)
        self._draft_status_timer.setInterval(400)
        self._draft_status_timer.timeout.connect(self.refresh_draft_status)

    def set_draft_guard(self, handler):
        self._draft_guard = handler

    def refresh_draft_status(self):
        """Display an observation of actual content, not the last button click."""
        try:
            state = self.draft_session.inspect(self)
        except Exception:
            self._last_draft_observation = None
            toast_view.dismiss_scope(self, toast_view.DRAFT_CONFIRMATION_SCOPE)
            self.set_draft_status("当前草稿状态暂无法核对，请先保存或检查填写内容。")
            return None
        if state != self._last_draft_observation:
            # A prior success is no longer confirmation of the current content
            # or route. Retire it before displaying the new persistent status.
            toast_view.dismiss_scope(self, toast_view.DRAFT_CONFIRMATION_SCOPE)
            self._last_draft_observation = state
        if state.selected_path != self._active_draft_path:
            self.set_active_draft_path(state.selected_path)
        if state.state == "failed":
            text = "保存草稿失败；当前填写内容仍保留。"
        elif state.state == "cancelled":
            text = "已取消保存草稿；当前填写内容仍保留。"
        elif state.selected in state.dirty_cases:
            text = "当前案由有未保存内容。"
        elif state.selected_path:
            label = "已打开草稿" if state.state == "restored" else "草稿已保存"
            text = f"{label}：{state.selected_path}"
        elif state.shared_without_case:
            text = "当前填写内容未保存，请先选择案由。"
        elif state.selected:
            text = "新草稿（未保存）"
        else:
            text = ""
        if state.hidden_dirty:
            if state.selected_path and state.selected not in state.dirty_cases and state.state not in ("failed", "cancelled"):
                text = "当前案由已保存，其他案由仍有未保存内容"
            else:
                text = (text + " " if text else "") + "其他案由仍有未保存内容。"
        self.set_draft_status(text)
        return state

    def set_active_draft_path(self, path):
        """Show the active draft filename in the window title when known."""
        cleaned = str(path or "").strip()
        self._active_draft_path = cleaned or None
        if self._active_draft_path:
            self.setWindowTitle(
                f"{self.BASE_WINDOW_TITLE} — {os.path.basename(self._active_draft_path)}"
            )
        else:
            self.setWindowTitle(self.BASE_WINDOW_TITLE)

    def set_draft_status(self, text):
        """Keep the latest save/open result readable after its toast has gone.

        In-memory only: the text is the file path the user just chose, shown
        under the page title on every page until the next save/open replaces it.
        """
        cleaned = str(text or "").strip()
        if cleaned == self._last_draft_status:
            return
        self._last_draft_status = cleaned
        for label in self._draft_status_labels:
            label.setText(cleaned)
            label.setVisible(bool(cleaned))

    # ------------------------------------------------------------------ #
    # Step indicator
    # ------------------------------------------------------------------ #

    def _claim_page_id(self, case_type):
        """Return the claim page for *case_type* (the single routing table)."""
        return {
            "contract": self.PAGE_CONTRACT_CLAIM,
            "rental": self.PAGE_RENTAL_CLAIM,
            "property": self.PAGE_PROPERTY_CLAIM,
            "labor": self.PAGE_LABOR_CLAIM,
            "divorce": self.PAGE_DIVORCE_CLAIM,
            "child_support": self.PAGE_CHILD_SUPPORT_CLAIM,
            "labor_service": self.PAGE_LABOR_SERVICE_CLAIM,
        }.get(case_type, self.PAGE_LOAN_CLAIM)

    def _jump_to_step(self, step):
        """Navigate back to an already-completed step; never forward.

        Only steps before the current one are offered by the strip, so this can
        not be used to skip a page's own validation. ``cleanupPage()`` keeps
        entered data, which is what makes the jump safe in both directions.
        """
        current_step = self.STEP_OF_PAGE.get(self.currentId(), 0)
        if step < 1 or step >= current_step:
            return
        if step == 3:
            case_type = self.field("case_type")
            if not is_supported_case_type(case_type):
                return
            target = self._claim_page_id(case_type)
        else:
            target = {
                1: self.PAGE_CASE_SELECTION,
                2: self.PAGE_PARTY,
                4: self.PAGE_EVIDENCE,
                5: self.PAGE_EXPORT,
            }[step]
        # Qt's setCurrentId() only pops one entry for a backward jump, and
        # page IDs are not ordered by step. Unwind the actual visited route
        # so Next can visit every intermediate page again.
        history = self.visitedIds()
        if target in history:
            for _ in range(len(history) - history.index(target) - 1):
                self.back()

    def _attach_step_indicator(self, page, step):
        indicator = StepIndicator()
        # Prefer the page's centered content column so the step strip shares the
        # same left edge as the form; fall back to the raw page layout.
        holder = page.findChild(QWidget, PAGE_CONTENT_COLUMN)
        layout = holder.layout() if holder is not None else page.layout()
        if isinstance(layout, QFormLayout):
            layout.insertRow(0, indicator)
        elif isinstance(layout, QVBoxLayout):
            layout.insertWidget(0, indicator)
        else:
            return None
        self._step_indicators.append(indicator)
        return indicator

    def _attach_top_header(self, page):
        """Place the page title + DraftActionBar row and divider at the top of the column.

        On non-welcome pages, ``_attach_step_indicator`` already inserted the
        step strip at index 0, so the title row lands at index 1 right below it,
        the (initially hidden) persistent status line at index 2, and the 1px
        divider after it. On the welcome page the same sequence starts at 0.
        """
        holder = page.findChild(QWidget, PAGE_CONTENT_COLUMN)
        layout = holder.layout() if holder is not None else page.layout()
        if not isinstance(layout, (QVBoxLayout, QFormLayout)):
            return None

        title_row = QWidget()
        title_row.setObjectName(TITLE_HEADER_ROW)
        row_layout = QHBoxLayout(title_row)
        row_layout.setContentsMargins(0, 2, 0, 2)
        row_layout.setSpacing(12)

        heading = page_title(page.title())
        row_layout.addWidget(heading)
        row_layout.addStretch(1)

        bar = DraftActionBar()
        bar.save_button.clicked.connect(self.save_draft_requested.emit)
        bar.open_button.clicked.connect(self.open_draft_requested.emit)
        bar.profiles_requested.connect(self._show_profiles)
        bar.help_requested.connect(self._show_help)
        row_layout.addWidget(bar)
        self._draft_bars.append((page, bar))

        divider = QWidget()
        divider.setObjectName(HEADER_DIVIDER)
        divider.setFixedHeight(1)

        # Persistent last-result line: a toast may disappear before the user
        # has read the saved path, so the same outcome stays available here.
        status_label = QLabel("")
        status_label.setObjectName(HINT_LABEL)
        status_label.setWordWrap(True)
        status_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        status_label.setAccessibleName("草稿保存状态")
        status_label.setVisible(bool(self._last_draft_status))
        status_label.setText(self._last_draft_status)
        self._draft_status_labels.append(status_label)

        has_indicator = page is not self.welcome_page and layout.count() > 0
        insert_at = 1 if has_indicator else 0

        if isinstance(layout, QFormLayout):
            layout.insertRow(insert_at, title_row)
            layout.insertRow(insert_at + 1, status_label)
            layout.insertRow(insert_at + 2, divider)
        else:
            layout.insertWidget(insert_at, title_row)
            layout.insertWidget(insert_at + 1, status_label)
            layout.insertWidget(insert_at + 2, divider)
        return bar

    def _sync_export_case(self):
        case_type = self.case_selection_page.case_combo.currentData()
        if is_supported_case_type(case_type):
            self.export_page.select_case_type(case_type)

    def _start_with_case_type(self, case_type):
        """Select *case_type* on CaseSelectionPage and advance from WelcomePage."""
        idx = self.case_selection_page.case_combo.findData(case_type)
        if idx >= 0:
            self.case_selection_page.case_combo.setCurrentIndex(idx)
        if self.currentId() == self.PAGE_WELCOME:
            self.next()

    def _show_profiles(self, initial_tab=None, target_side=None):
        """Open the local DPAPI-encrypted reusable profile manager dialog."""
        from views.profile_dialog import ProfileManagerDialog

        dialog = ProfileManagerDialog(
            self,
            self,
            profiles_path=getattr(self, "_profiles_path", None),
            initial_tab=initial_tab,
            target_side=target_side,
        )
        dialog.exec()

    def _show_help(self):
        """Open the shared usage guide from any wizard page."""
        from views.help_dialog import HelpDialog

        dialog = HelpDialog(self)
        dialog.exec()
        dialog.deleteLater()

    def _current_draft_bar(self):
        """Return the draft action bar of the page currently shown."""
        current = self.currentPage()
        for page, bar in self._draft_bars:
            if page is current:
                return bar
        return self._draft_bars[0][1] if self._draft_bars else None

    @property
    def save_draft_button(self):
        """The 保存草稿 button on the current page."""
        bar = self._current_draft_bar()
        return bar.save_button if bar is not None else None

    @property
    def open_draft_button(self):
        """The 打开草稿 button on the current page."""
        bar = self._current_draft_bar()
        return bar.open_button if bar is not None else None

    def _update_step_indicators(self, *_):
        current = self.currentId()
        step = self.STEP_OF_PAGE.get(current, 0)
        case_type = self.field("case_type")
        # Guard against non-string/unhashable field values: this slot runs on
        # every currentIdChanged and must never raise inside the Qt callback.
        case_label = CASE_TYPE_LABELS.get(case_type, "") if is_supported_case_type(case_type) else ""
        for indicator in self._step_indicators:
            indicator.set_current(step)
            indicator.set_case_label(case_label)

        # The welcome page's single primary action is the hero 开始填写案件
        # button. Hide the duplicate bottom 下一步 there and restore it as soon
        # as the wizard reaches the case-selection step.
        next_button = self.button(QWizard.NextButton)
        if next_button is not None:
            next_button.setVisible(current != self.PAGE_WELCOME)

    # ------------------------------------------------------------------ #
    # Qt wizard plumbing
    # ------------------------------------------------------------------ #

    def _hide_internal_wizard_buttons(self, *_):
        """Keep Qt's internal header button hidden across page changes."""
        for child in self.children():
            if isinstance(child, QAbstractButton) and not child.text() and not child.objectName():
                child.hide()

    def input_limit_notice(self, *, target=None, settle=False):
        """Check selected raw values. Only explicit navigation/export settles editing."""
        from presenters.case_checks import unavailable_case_notice
        from views.draft_io import commit_pending_table_edits
        from views.input_contract_check import first_input_limit_notice

        try:
            if settle:
                commit_pending_table_edits(self)
            return first_input_limit_notice(self, target=target)
        except Exception:
            # Unexpected shape/adapter errors never open the generation path.
            return unavailable_case_notice()

    def validateCurrentPage(self):
        if not super().validateCurrentPage():
            return False
        current = self.currentId()
        step = self.STEP_OF_PAGE.get(current)
        target = {2: "party", 3: "claim", 4: "evidence"}.get(step)
        # Welcome, case selection and Finish retain their own existing behavior.
        if target is None:
            return True
        notice = self.input_limit_notice(target=target, settle=True)
        if notice is None and target == "claim":
            from models.input_contract import first_case_input_issue
            from presenters.case_checks import ExportNotice, unavailable_case_notice
            from presenters.model_builder import build_export_snapshot

            try:
                case_type = self.field("case_type")
                model, choices = build_export_snapshot(self)
                issue = first_case_input_issue(case_type, model, choices)
                if issue is not None:
                    notice = ExportNotice("输入内容需核对", issue.message, target=issue.target,
                                          focus_key=issue.focus_key)
            except Exception:
                notice = unavailable_case_notice()
        if notice is None:
            return True
        # Reopening an incomplete historical draft can stop at the affected step.
        # Do not pop a modal warning inside the isolated route reconstruction.
        if not getattr(self, "_restoring_draft_route", False):
            dialogs.warning(self, notice.title, notice.message)
            from views.input_contract_check import focus_input_limit
            if not focus_input_limit(self, notice.focus_key) and target == "claim":
                self.export_page._claim_focus(self.currentPage(), notice.focus_key)
        return False

    def nextId(self):
        current = self.currentId()
        if current == self.PAGE_WELCOME:
            return self.PAGE_CASE_SELECTION

        elif current == self.PAGE_CASE_SELECTION:
            return self.PAGE_PARTY

        elif current == self.PAGE_PARTY:
            case_type = self.field("case_type")
            if not is_supported_case_type(case_type):
                # Fail closed: an unknown (or unhashable) identifier must never
                # fall through to the loan claim page; send the user back to
                # the case selection page so they can pick a supported
                # category again.
                return self.PAGE_CASE_SELECTION
            return self._claim_page_id(case_type)

        elif current in (
            self.PAGE_LOAN_CLAIM,
            self.PAGE_CONTRACT_CLAIM,
            self.PAGE_RENTAL_CLAIM,
            self.PAGE_PROPERTY_CLAIM,
            self.PAGE_LABOR_CLAIM,
            self.PAGE_DIVORCE_CLAIM,
            self.PAGE_CHILD_SUPPORT_CLAIM,
            self.PAGE_LABOR_SERVICE_CLAIM,
        ):
            return self.PAGE_EVIDENCE

        elif current == self.PAGE_EVIDENCE:
            return self.PAGE_EXPORT

        elif current == self.PAGE_EXPORT:
            return -1

        return super().nextId()

    def showEvent(self, event):
        super().showEvent(event)
        self._ensure_window_controls()
        if hasattr(self, "_draft_status_timer"):
            self.refresh_draft_status()
            self._draft_status_timer.start()

    def hideEvent(self, event):
        if hasattr(self, "_draft_status_timer"):
            self._draft_status_timer.stop()
        super().hideEvent(event)

    def _ensure_window_controls(self):
        # QWizard caps maximumSize to (524287, 524287) during show(), which
        # causes Qt's Windows QPA backend to drop WS_MAXIMIZEBOX on the native
        # frame. Restore unconstrained bounds and re-sync the native handle.
        unbounded = QSize(16777215, 16777215)
        self.setMaximumSize(unbounded)
        handle = self.windowHandle()
        if handle is not None:
            handle.setMaximumSize(unbounded)
            if not self._window_controls_synced:
                handle.setFlag(Qt.WindowType.WindowMaximizeButtonHint, False)
                handle.setFlag(Qt.WindowType.WindowMaximizeButtonHint, True)
                self._window_controls_synced = True

    def set_finish_handler(self, handler):
        """Register the pre-accept export step supplied by the presenter."""
        self.finish_handler = handler

    def keyPressEvent(self, event):
        # On the export page, Return from a non-action control must never
        # reach QDialog's implicit default Finish action. Child controls
        # receive the event first, so native editing and modal dialogs retain
        # their normal keyboard behavior.
        if self.currentPage() is self.export_page and event.key() in (
            Qt.Key.Key_Return, Qt.Key.Key_Enter,
        ):
            focus = self.focusWidget()
            event.accept()
            # A focused push button that did not consume Return itself is
            # still an intentional action, unlike a fee edit or preview.
            if isinstance(focus, QPushButton) and focus.isVisible() and focus.isEnabled():
                if not event.isAutoRepeat():
                    focus.click()
            return
        super().keyPressEvent(event)

    def _sync_export_finish(self, *_):
        button = self.button(QWizard.FinishButton)
        blocked = self.currentPage() is self.export_page and self.export_page.first_blocking_review is not None
        style = SECONDARY_BUTTON if blocked else PRIMARY_BUTTON
        button.setText("先处理必需问题" if blocked else "生成 Word 初稿")
        if button.objectName() != style:
            button.setObjectName(style)
            button.style().unpolish(button)
            button.style().polish(button)

    def accept(self):
        """Run the export from the real Finish button without closing the window.

        A successful export leaves the user on the export page with the result
        shown, so they can open the folder, correct a detail and regenerate; a
        failed export keeps every input for correction and retry. Only 退出 or
        closing the window ends the session.
        """
        if self.currentPage() is self.export_page and self.export_page.focus_blocking_review():
            return
        handler = getattr(self, "finish_handler", None)
        if callable(handler):
            handler()
            return
        super().accept()

    def reject(self):
        """退出, Esc and the window's close button: confirm before discarding input.

        ``QDialog.closeEvent`` routes the title-bar close through here as well,
        so one check covers every way a user can end the session. Drafts are
        manual-only, which is why losing typed input must never be silent.
        """
        if self._discard_confirmed or self._confirm_discard():
            if hasattr(self, "_draft_status_timer"):
                self._draft_status_timer.stop()
            super().reject()

    def close_without_prompt(self):
        """Close after the session was handed over (e.g. replaced by a restored draft)."""
        self._discard_confirmed = True
        return self.close()

    def _confirm_discard(self):
        if self._draft_guard is not None:
            return self._draft_guard("退出确认")
        try:
            meaningful = has_meaningful_session(self)
        except Exception:
            meaningful = True
        if not meaningful:
            return True
        return dialogs.confirm(
            self,
            "退出确认",
            "退出后，当前窗口中填写的案件信息将不会保留"
            "（已保存的草稿和已生成的 Word 文件不受影响）。\n\n"
            "如需稍后继续填写，请选择“取消”，然后点击“保存草稿”。\n\n"
            "确定退出吗？",
            positive="确认退出",
        )

    # ------------------------------------------------------------------ #
    # Demo / test-data filling
    # ------------------------------------------------------------------ #

    def _has_entered_data(self):
        """Return whether the wizard holds user input worth warning about.

        Shares one contract with the draft replacement guard
        (:func:`views.draft_io.has_meaningful_session`) so the two cannot drift
        apart about what "the user typed something" means - including party
        fields without a name, factual confirmations and evidence edits.
        """
        return has_meaningful_session(self)

    def _demo_fill(self):
        """Guard the test-data entry behind a confirmation before overwriting."""
        if self._has_entered_data():
            if not dialogs.confirm(
                self,
                "覆盖确认",
                "检测到已填写的案件信息。是否用演示数据覆盖当前内容？",
                positive="确认覆盖",
            ):
                return
        # Ensure a case type is selected so the fill covers a complete branch.
        if not self.field("case_type"):
            self.case_selection_page.case_combo.setCurrentIndex(0)
        self.fill_template_data()

    def fill_template_data(self, notify=True):
        """Auto-fill data for testing purposes"""
        # A demo scenario owns its case type; otherwise the currently selected
        # category is used unchanged.
        if self.demo_labor_status:
            index = self.case_selection_page.case_combo.findData("labor")
            if index >= 0:
                self.case_selection_page.case_combo.setCurrentIndex(index)
        elif self.demo_loan_repayment:
            index = self.case_selection_page.case_combo.findData("loan")
            if index >= 0:
                self.case_selection_page.case_combo.setCurrentIndex(index)

        # Get current case type
        case_type = self.field("case_type")

        # Page 1: Party Info
        if self.party_page.plaintiff_widgets:
            self.party_page.plaintiff_widgets[0]["name"].setText("张三")
            self.party_page.plaintiff_widgets[0]["id"].setText("示例证件号-原告")
            self.party_page.plaintiff_widgets[0]["addr"].setText("北京市朝阳区某某路1号")
            self.party_page.plaintiff_widgets[0]["phone"].setText("示例电话-原告")

        if self.party_page.defendant_widgets:
            self.party_page.defendant_widgets[0]["name"].setText("李四")
            self.party_page.defendant_widgets[0]["id"].setText("示例证件号-被告")
            self.party_page.defendant_widgets[0]["addr"].setText("上海市徐汇区某某街2号")
            self.party_page.defendant_widgets[0]["phone"].setText("示例电话-被告")

        # Page 2: Claim Info - Fill based on case type
        if case_type == "loan":
            if self.demo_loan_repayment:
                self.loan_claim_page.repayment_yes.setChecked(True)
                self.loan_claim_page.set_repayment_rows([
                    {
                        "date": "2024-01-10",
                        "amount": "10000",
                        "method": "银行转账",
                        "note": "第一笔",
                    },
                    {
                        "date": "2024-03-15",
                        "amount": "5000",
                        "method": "微信",
                        "note": "第二笔",
                    },
                ])
                self.loan_claim_page.remaining_principal.setText("35000")
            else:
                self.loan_claim_page.repayment_no.setChecked(True)
            self.loan_claim_page.loan_date.setText("2023年1月1日")
            self.loan_claim_page.loan_reason.setText("资金周转")
            self.loan_claim_page.principal.setText("50000")
            self.loan_claim_page.payment_method.setText("银行转账")
            self.loan_claim_page.rate.setText("14.6")
            self.loan_claim_page.start_date.setText("2023-05-01")
            self.loan_claim_page.iou_yes.setChecked(True)
            self.loan_claim_page.demand_date.setText("2023年10月至12月")
            self.loan_claim_page.demand_method.setText("微信及电话")
            self.loan_claim_page.court_name.setText("上海市徐汇区人民法院")

        elif case_type == "contract":
            self.contract_claim_page.set_contract_role("seller")
            self.contract_claim_page.contract_date.setText("2023年1月1日")
            self.contract_claim_page.contract_name.setText("产品购销合同")
            self.contract_claim_page.product_name.setText("10台联想电脑")
            self.contract_claim_page.total_amount.setText("50000")
            self.contract_claim_page.delivery_date.setText("2023年2月1日")
            self.contract_claim_page.del_yes.setChecked(True)
            self.contract_claim_page.sign_yes.setChecked(True)
            self.contract_claim_page.unpaid_amount.setText("30000")
            self.contract_claim_page.penalty_amount.setText("5000")
            self.contract_claim_page.overdue_start.setText("2023-03-01")
            self.contract_claim_page.overdue_end.setText("")
            self.contract_claim_page.court_name.setText("上海市徐汇区人民法院")

        elif case_type == "property":
            # The property page owns its own demo setter; reuse it so the two
            # entry points cannot drift apart. Confirmation already happened in
            # _demo_fill(), so fill silently here.
            self.property_claim_page.fill_test_data(notify=False)

        elif case_type == "labor":
            from utils.labor_security import (
                PROCEDURE_NON_FINAL_AWARD,
                ROLE_EMPLOYEE,
            )

            page = self.labor_claim_page
            status = self.demo_labor_status or PROCEDURE_NON_FINAL_AWARD
            page.procedure_combo.setCurrentIndex(
                page.procedure_combo.findData(status)
            )
            page._role_buttons[ROLE_EMPLOYEE].setChecked(True)
            page.arb_commission.setText("北京市朝阳区劳动人事争议仲裁委员会")
            page.arb_case_no.setText("示例仲裁案号-001")
            page.arb_receipt_date.setText(
                "2024-06-01" if status == PROCEDURE_NON_FINAL_AWARD else ""
            )
            page.emp_join_date.setText("2023-01-15")
            page.job_title.setText("软件工程师")
            page.monthly_salary.setText("8000")
            page.unpaid_months.setText("2023年12月至2024年2月")
            page.emp_term_date.setText("2024-03-20")
            page.overtime_hours.setText("40")
            page.overtime_pay.setText("3500")
            page.no_contract_no.setChecked(True)
            page.social_sec_info.setText("未按实际工资基数缴纳")
            page.court_name.setText("北京市朝阳区人民法院")

        elif case_type == "divorce":
            self.divorce_claim_page.marriage_date.setText("2018-05-20")
            self.divorce_claim_page.child_name.setText("张三")
            self.divorce_claim_page.child_birthday.setText("2020-01-01")
            self.divorce_claim_page.custody_preference.setText("由原告抚养")
            self.divorce_claim_page.support_monthly.setText("3000")
            self.divorce_claim_page.divorce_reason.setText("感情不和")
            self.divorce_claim_page.asset_description.setText("房产归原告，车辆归被告")
            self.divorce_claim_page.court_name.setText("北京市朝阳区人民法院")

        elif case_type == "child_support":
            from utils.child_support_security import (
                CAPACITY_MINOR,
                CLAIM_MODE_ARREARS,
                ENFORCEMENT_DIVORCE_AGREEMENT,
            )

            if self.party_page.plaintiff_widgets:
                self.party_page.plaintiff_widgets[0]["birth"].setText("2019-06-01")
            page = self.child_support_claim_page
            page.set_claim_mode(CLAIM_MODE_ARREARS)
            page.set_plaintiff_capacity(CAPACITY_MINOR)
            page.divorce_reg_yes.setChecked(True)
            page.divorce_reg_date.setText("2023-10-15")
            page.agreement_date.setText("2023-10-15")
            page.enforcement_basis_combo.setCurrentIndex(
                page.enforcement_basis_combo.findData(ENFORCEMENT_DIVORCE_AGREEMENT)
            )
            page.set_statutory_rep_data([
                {
                    "name": "李某甲（演示）",
                    "relation": "母亲",
                    "qualification_basis": "离婚协议约定由其直接抚养",
                    "id_number": "示例证件号-法定代理人",
                    "phone": "示例电话-法定代理人",
                    "address": "北京市朝阳区某某路1号",
                    "service_address_source": "party_confirmed",
                    "confirmed": True,
                }
            ])
            page.agreed_payment_rule.setPlainText("被告每月20日前支付抚养费人民币2000元，至子女年满18周岁止。")
            page.arrears_period.setText("2024年1月至2025年10月")
            page.confirmed_balance.setText("44000")
            page.court_name.setText("北京市朝阳区人民法院")

        # Page 3: Evidence (cleared through the page's own state tracking so a
        # demo fill counts as an explicit clear, not a "reload suggestions" cue).
        self.evidence_page.clear_all_rows()

        if notify:
            dialogs.information(self, "提示", "测试数据已自动填入！您可以直接点击下一步查看并生成文档。")
