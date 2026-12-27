# File: views/pages/evidence.py
# Purpose: Evidence table page (per-category suggestions and state machine).
# Encoding: UTF-8
"""Evidence management: per-category suggestion loading, stashed rows across
category switches, the four-state per-case evidence state machine and item
data based suggested-row markers."""

from html import escape

from PySide6.QtCore import QItemSelectionModel, QSignalBlocker, Qt
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QAbstractItemDelegate,
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QPlainTextEdit,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)
from drafts.schema import MAX_EVIDENCE_ROWS, EVIDENCE_TEXT_LIMITS
from views.theme import (
    COLOR_SUGGESTED_ROW_BG,
    DANGER_BUTTON,
    HINT_LABEL,
    INFO_LABEL,
    SECTION_BOX,
    SECONDARY_BUTTON,
    SPACING_MD,
    SPACING_SM,
)
from views.pages.common import _wrap_in_scroll
from views.pages.base import _TitledPage
from views.widgets import configure_lossless_table, collection_has_capacity, checked_collection_records

class EvidencePage(_TitledPage):
    # A faint background tint for rows loaded from EvidenceLibrary so the user
    # can tell suggested evidence apart from rows they added themselves.  The
    # tint is purely visual — get_evidence_items() returns the same structure.
    _SUGGESTED_TINT = QBrush(QColor(COLOR_SUGGESTED_ROW_BG))

    def __init__(self):
        super().__init__()
        self.set_page_title("证据清单（选填）")

        layout = QVBoxLayout()
        layout.setSpacing(4)
        self.desc_label = QLabel("请列出您准备提交的证据。")
        layout.addWidget(self.desc_label)

        self.edit_hint = QLabel("双击或按 F2 编辑；Ctrl 多选、Shift 连选。选中一行可查看完整内容。")
        self.edit_hint.setObjectName(INFO_LABEL)
        self.edit_hint.setWordWrap(True)
        layout.addWidget(self.edit_hint)

        self.confirm_hint = QLabel(
            "系统建议不代表本人确有该证据，修改文字也不会确认。"
            "本人确有并选择列入才可确认或自行添加；撤销确认保留原文。"
        )
        self.confirm_hint.setObjectName(HINT_LABEL)
        self.confirm_hint.setWordWrap(True)
        layout.addWidget(self.confirm_hint)

        btn_layout = QHBoxLayout()
        self.add_row_btn = QPushButton("添加本人证据（列入）")
        self.add_row_btn.setObjectName(SECONDARY_BUTTON)
        self.add_row_btn.setAccessibleName("添加本人证据行")
        self.add_row_btn.setToolTip("仅添加本人确有且选择列入证据清单的证据；空行不列入。")
        self.add_row_btn.clicked.connect(self._on_add_blank_row)
        self.remove_row_btn = QPushButton("删除选中行")
        self.remove_row_btn.setObjectName(DANGER_BUTTON)
        self.remove_row_btn.setAccessibleName("删除选中的证据行")
        self.remove_row_btn.clicked.connect(self.remove_selected_rows)
        self.move_up_btn = QPushButton("上移")
        self.move_up_btn.setObjectName(SECONDARY_BUTTON)
        self.move_up_btn.setAccessibleName("上移选中证据行")
        self.move_up_btn.clicked.connect(lambda: self.move_selected_row(-1))
        self.move_down_btn = QPushButton("下移")
        self.move_down_btn.setObjectName(SECONDARY_BUTTON)
        self.move_down_btn.setAccessibleName("下移选中证据行")
        self.move_down_btn.clicked.connect(lambda: self.move_selected_row(1))
        self.confirm_selected_btn = QPushButton("确认选中列入")
        self.confirm_selected_btn.setObjectName(SECONDARY_BUTTON)
        self.confirm_selected_btn.setAccessibleName("确认所选证据列入清单")
        self.confirm_selected_btn.setToolTip("仅确认所选待确认行，须明确本人确有并选择列入清单。")
        self.confirm_selected_btn.clicked.connect(self.confirm_selected_suggestions)
        self.confirm_suggested_btn = QPushButton("确认全部列入")
        self.confirm_suggested_btn.setObjectName(SECONDARY_BUTTON)
        self.confirm_suggested_btn.setAccessibleName("确认所有待确认非空证据列入清单")
        self.confirm_suggested_btn.setAccessibleDescription(
            "确认所有待确认的非空行，包括未选中行；撤销确认的行也在此范围"
        )
        self.confirm_suggested_btn.clicked.connect(self.confirm_all_suggestions)
        btn_layout.addWidget(self.add_row_btn)
        btn_layout.addWidget(self.remove_row_btn)
        btn_layout.addWidget(self.move_up_btn)
        btn_layout.addWidget(self.move_down_btn)
        self.read_row_btn = QPushButton("查看全文")
        self.read_row_btn.setObjectName(SECONDARY_BUTTON)
        self.read_row_btn.setAccessibleName("查看选中证据的完整内容")
        self.read_row_btn.clicked.connect(self.show_selected_row)
        btn_layout.addWidget(self.read_row_btn)
        btn_layout.addStretch(1)
        layout.addLayout(btn_layout)

        decision_row = QHBoxLayout()
        self.revoke_confirmation_btn = QPushButton("撤销选中确认")
        self.revoke_confirmation_btn.setObjectName(SECONDARY_BUTTON)
        self.revoke_confirmation_btn.setAccessibleDescription(
            "保留所选行的内容与顺序，恢复为待确认并从导出清单排除"
        )
        self.revoke_confirmation_btn.clicked.connect(self.revoke_selected_confirmation)
        decision_row.addWidget(self.confirm_selected_btn)
        decision_row.addWidget(self.confirm_suggested_btn)
        decision_row.addWidget(self.revoke_confirmation_btn)
        decision_row.addStretch(1)
        layout.addLayout(decision_row)

        self.summary_label = QLabel("")
        self.summary_label.setObjectName(HINT_LABEL)
        self.summary_label.setWordWrap(True)
        self.summary_label.setAccessibleName("证据清单摘要")
        layout.addWidget(self.summary_label)

        self.linked_candidates_box = QGroupBox("关联证据候选（按补充诉讼请求提示）")
        self.linked_candidates_box.setObjectName(SECTION_BOX)
        linked_layout = QVBoxLayout(self.linked_candidates_box)
        linked_layout.setContentsMargins(SPACING_MD, SPACING_SM, SPACING_MD, SPACING_MD)
        linked_layout.setSpacing(SPACING_SM)

        self.linked_candidates_hint = QLabel(
            "系统根据已填写的补充请求提示可能相关的证据。仅勾选本人确有并选择列入的证据，"
            "随后确认添加；勾选本身不会写入清单。"
        )
        self.linked_candidates_hint.setObjectName(HINT_LABEL)
        self.linked_candidates_hint.setWordWrap(True)
        linked_layout.addWidget(self.linked_candidates_hint)

        self._linked_candidate_layout = QVBoxLayout()
        self._linked_candidate_layout.setSpacing(SPACING_SM)
        linked_layout.addLayout(self._linked_candidate_layout)

        linked_btn_row = QHBoxLayout()
        self.add_linked_btn = QPushButton("确认并添加选中关联证据")
        self.add_linked_btn.setObjectName(SECONDARY_BUTTON)
        self.add_linked_btn.setAccessibleName("确认并添加选中的关联证据")
        self.add_linked_btn.clicked.connect(self.add_selected_linked_candidates)
        linked_btn_row.addWidget(self.add_linked_btn)
        linked_btn_row.addStretch(1)
        linked_layout.addLayout(linked_btn_row)

        self._linked_candidate_checks = []
        self.linked_candidates_box.setVisible(False)
        layout.addWidget(self.linked_candidates_box)

        self.table = QTableWidget(0, 2)
        configure_lossless_table(self.table, list(EVIDENCE_TEXT_LIMITS.values()))
        self.table.setHorizontalHeaderLabels(["证据名称", "证明目的"])
        self.table.horizontalHeaderItem(1).setToolTip("证明目的仅是拟证明的内容，不代表事实已证实或已获采信。")
        # Comfortable row density and zebra striping keep multi-row evidence
        # lists scannable; both are presentation-only.
        self.table.verticalHeader().setDefaultSectionSize(34)
        self.table.setAlternatingRowColors(True)
        self.table.setAccessibleName("证据清单表格")
        self.table.setAccessibleDescription("可编辑表格，双击或按 F2 编辑；待确认行不列入，已确认行列入。选中一行可查看全文。证明目的仅是拟证明内容，不代表事实已证实或已获采信。")
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QTableWidget.EditTrigger.DoubleClicked | QTableWidget.EditTrigger.SelectedClicked | QTableWidget.EditTrigger.EditKeyPressed)
        # The table follows its row count instead of stretching to the bottom of
        # the page, so a three-row list no longer floats above a large empty
        # panel; leftover page height stays empty below the summary.
        self.table.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        layout.addWidget(self.table)

        # Derived from item flags, never from row positions or a second counter.
        self._suggested_count = 0

        # Per-category evidence state.  Rows are stashed when the user switches
        # category and restored verbatim when they switch back, all in memory:
        #   NOT_INITIALIZED              -> the category was never shown
        #   INITIALIZED_WITH_SUGGESTIONS -> only library suggestions are present
        #   USER_MODIFIED                -> the user kept/edited/added rows
        #   USER_EXPLICITLY_CLEARED      -> the user deleted every row
        self.NOT_INITIALIZED = "NOT_INITIALIZED"
        self.INITIALIZED_WITH_SUGGESTIONS = "INITIALIZED_WITH_SUGGESTIONS"
        self.USER_MODIFIED = "USER_MODIFIED"
        self.USER_EXPLICITLY_CLEARED = "USER_EXPLICITLY_CLEARED"
        self._loaded_case_type = None
        self._stashed_rows = {}
        self._stashed_states = {}
        self._case_state = {}
        self._loading_rows = False
        self.table.itemChanged.connect(self._on_item_changed)

        # Every row mutation (insert, remove, bulk reset, item edit, suggestion
        # confirmation) refreshes the table height and the summary, so no
        # mutation path has to remember to do it.
        model = self.table.model()
        model.rowsInserted.connect(self._sync_table_metrics)
        model.rowsRemoved.connect(self._sync_table_metrics)
        model.modelReset.connect(self._sync_table_metrics)
        self.table.itemChanged.connect(self._sync_table_metrics)
        self.table.itemSelectionChanged.connect(self._sync_row_action_buttons)
        self._sync_table_metrics()

        self.setLayout(_wrap_in_scroll(layout))

    def _settle_active_editor(self):
        """Commit and close the actual Qt delegate before an explicit row action.

        Observation (draft fingerprint/preview/counts) never calls this method.
        Closing the editor before reordering prevents its old index from
        subsequently writing onto a different row.
        """
        from drafts.errors import DraftValidationError
        from views import dialogs
        from views.draft_io import active_table_editor

        try:
            active = active_table_editor(self.table)
        except DraftValidationError:
            dialogs.warning(self, "请先完成编辑", "请先完成当前证据单元格的编辑，再执行此操作。")
            return False
        if active is None:
            return True
        editor, item = active
        value = editor.text()
        self.table.commitData(editor)
        if item.text() != value:
            from views import dialogs
            dialogs.warning(self, "请先完成编辑", "证据单元格尚未完成保存，请核对输入。")
            return False
        self.table.closeEditor(editor, QAbstractItemDelegate.EndEditHint.NoHint)
        return True

    def _selected_case(self):
        wizard = self.wizard()
        return wizard.field("case_type") if wizard is not None else self._loaded_case_type

    def _activate_selected_case(self, *, suggest_if_new=True):
        """Switch before writes. A selection in the previous table is never transferable."""
        if self._loading_rows:
            return False
        case_type = self._selected_case()
        if case_type == self._loaded_case_type:
            return False
        if not self._settle_active_editor():
            return True
        previous = self._loaded_case_type
        if previous is not None:
            self._stashed_rows[previous] = self._collect_rows()
            self._stashed_states[previous] = self._case_state.get(previous, self.NOT_INITIALIZED)
        self._load_case_evidence(case_type, suggest_if_new=suggest_if_new)
        self.refresh_linked_candidates(case_type)
        return True

    def initializePage(self):
        super().initializePage()
        try:
            if not self._activate_selected_case():
                case_type = self._loaded_case_type
                # Same-category re-entry (e.g. Back then Next): keep user edits
                # and deliberate clears intact. Only refresh untouched library
                # suggestions when case inputs toggle conditional suggestions.
                if self._case_state.get(case_type) == self.INITIALIZED_WITH_SUGGESTIONS:
                    current = self._collect_rows()
                    expected = self._default_evidence_for_case(case_type)
                    if all(suggested for _, _, suggested in current) and (
                        [(name, target) for name, target, _ in current] != expected
                    ):
                        self._reload_suggested_rows(case_type, expected)
                self.refresh_linked_candidates(case_type)
        except Exception:
            return

    def _include_divorce_child_support_evidence(self):
        """Return True when the divorce form identifies a child and positive support."""
        wizard = self.wizard()
        if wizard is None:
            return False
        child_name = str(wizard.field("d_child_name") or "").strip()
        support_text = str(wizard.field("d_support_monthly") or "").strip()
        if not child_name or not support_text:
            return False
        from models.calculations import CalculationError, parse_decimal

        try:
            return parse_decimal(support_text, "月抚养费金额") > 0
        except CalculationError:
            return False

    def _default_evidence_for_case(self, case_type):
        from utils.child_support_security import (
            CAPACITY_ADULT_HIGH_SCHOOL,
            CLAIM_MODE_ARREARS,
        )
        from utils.evidence_library import EvidenceLibrary

        if case_type == "loan":
            from utils.loan_security import (
                LOAN_DISBURSEMENT_MULTIPLE,
                LOAN_GUARANTOR_PRESENT,
            )

            wizard = self.wizard()
            page = getattr(wizard, "loan_claim_page", None) if wizard is not None else None
            multi = (
                page is not None
                and page.get_disbursement_mode() == LOAN_DISBURSEMENT_MULTIPLE
            )
            has_guarantor = (
                page is not None
                and page.get_guarantor_mode() == LOAN_GUARANTOR_PRESENT
                and any(row.get("is_guarantor") for row in page.get_guarantor_rows())
            )
            return EvidenceLibrary.get_default_evidence(
                case_type,
                loan_multi_disbursement=multi,
                loan_has_guarantor=has_guarantor,
            )
        if case_type == "divorce":
            return EvidenceLibrary.get_default_evidence(
                case_type,
                include_child_support=self._include_divorce_child_support_evidence(),
            )
        if case_type == "contract":
            wizard = self.wizard()
            page = getattr(wizard, "contract_claim_page", None) if wizard is not None else None
            role = (page.get_contract_role() if page is not None else None) or "seller"
            return EvidenceLibrary.get_default_evidence(case_type, contract_role=role)
        if case_type == "rental":
            wizard = self.wizard()
            page = getattr(wizard, "rental_claim_page", None) if wizard is not None else None
            role = (page.get_rental_role() if page is not None else None) or "lessor"
            return EvidenceLibrary.get_default_evidence(case_type, rental_role=role)
        if case_type == "labor":
            wizard = self.wizard()
            page = getattr(wizard, "labor_claim_page", None) if wizard is not None else None
            term_claim = page.get_termination_claim() if page is not None else None
            no_contract = (page.get_has_no_contract() is True) if page is not None else False
            annual_leave = (page.get_has_unpaid_annual_leave() is True) if page is not None else False
            return EvidenceLibrary.get_default_evidence(
                case_type,
                labor_termination_claim=term_claim,
                labor_no_contract=no_contract,
                labor_annual_leave=annual_leave,
            )
        if case_type == "child_support":
            wizard = self.wizard()
            page = getattr(wizard, "child_support_claim_page", None) if wizard is not None else None
            mode = (page.get_claim_mode() if page is not None else None) or CLAIM_MODE_ARREARS
            adult_hs = (
                page is not None
                and page.get_plaintiff_capacity() == CAPACITY_ADULT_HIGH_SCHOOL
            )
            return EvidenceLibrary.get_default_evidence(
                case_type,
                child_support_mode=mode,
                child_support_adult_hs=adult_hs,
            )
        return EvidenceLibrary.get_default_evidence(case_type)

    def _reload_suggested_rows(self, case_type, suggestions):
        """Replace untouched suggestion rows for *case_type* without stashing."""
        self._loading_rows = True
        try:
            self.table.setRowCount(0)
            for name, target in suggestions:
                self.add_row(name, target, suggested=True, auto_edit=False)
            self._case_state[case_type] = (
                self.INITIALIZED_WITH_SUGGESTIONS
                if self.table.rowCount()
                else self.NOT_INITIALIZED
            )
        finally:
            self._loading_rows = False
            self._sync_table_metrics()

    def _set_case_description(self, case_type):
        if case_type == "contract":
            self.desc_label.setText("买卖合同纠纷常见证据（可按需修改/增删）：")
        elif case_type == "loan":
            self.desc_label.setText("民间借贷纠纷常见证据（可按需修改/增删）：")
        elif case_type == "property":
            self.desc_label.setText("物业服务合同纠纷常见证据（可按需修改/增删）：")
        elif case_type == "labor":
            self.desc_label.setText("劳动报酬/工资追索常见证据（可按需修改/增删）：")
        elif case_type == "divorce":
            self.desc_label.setText("离婚纠纷常见证据（可按需修改/增删）：")
        elif case_type == "child_support":
            self.desc_label.setText("抚养费纠纷常见证据（可按需修改/增删）：")
        else:
            self.desc_label.setText("常见证据（可按需修改/增删）：")

    def _load_case_evidence(self, case_type, *, suggest_if_new=True):
        """(Re)load the evidence table for *case_type*.

        Previously stashed rows for the category are restored verbatim
        (including their suggested/user markers); on first visit the category's
        library suggestions are loaded. A direct add or clear before page
        entry starts with an empty table for a previously unseen category.
        """
        self._loading_rows = True
        try:
            self._loaded_case_type = case_type
            self.table.setRowCount(0)
            self._set_case_description(case_type)
            stashed = self._stashed_rows.pop(case_type, None)
            saved_state = self._stashed_states.pop(case_type, None)
            if stashed is not None:
                if saved_state is None:
                    saved_state = self._case_state.get(
                        case_type,
                        self.USER_EXPLICITLY_CLEARED if not stashed else self.USER_MODIFIED,
                    )
                if saved_state == self.INITIALIZED_WITH_SUGGESTIONS:
                    for name, target in self._default_evidence_for_case(case_type):
                        self.add_row(name, target, suggested=True, auto_edit=False)
                    self._case_state[case_type] = (
                        self.INITIALIZED_WITH_SUGGESTIONS
                        if self.table.rowCount()
                        else self.NOT_INITIALIZED
                    )
                    return
                for name, target, suggested in stashed:
                    self.add_row(name, target, suggested=suggested, auto_edit=False)
                self._case_state[case_type] = saved_state
                return
            if suggest_if_new:
                for name, target in self._default_evidence_for_case(case_type):
                    self.add_row(name, target, suggested=True, auto_edit=False)
            self._case_state[case_type] = (
                self.INITIALIZED_WITH_SUGGESTIONS if self.table.rowCount() else self.NOT_INITIALIZED
            )
        finally:
            self._loading_rows = False
            self._sync_table_metrics()

    def _is_suggested_row(self, row):
        item = self.table.item(row, 0)
        return bool(item is not None and item.data(Qt.ItemDataRole.UserRole))

    # Rows beyond this count scroll inside the table instead of pushing the
    # summary and the page's lower edge out of view.
    _TABLE_MAX_HEIGHT = 420

    def _sync_table_metrics(self, *_):
        """Size the table to its rows and refresh the confirmation summary.

        Only user-confirmed rows are exported, so the summary states both counts
        rather than a bare row total: a list of untouched suggestions otherwise
        looks complete while exporting nothing.
        """
        if self._loading_rows:
            return
        rows = self.table.rowCount()
        header = self.table.horizontalHeader().sizeHint().height()
        row_height = self.table.verticalHeader().defaultSectionSize()
        frame = 2 * self.table.frameWidth()
        wanted = header + max(rows, 1) * row_height + frame + 2
        # Keep at least several rows readable. On a short screen the outer
        # page scrolls rather than squeezing the table or linked candidates.
        self.table.setMinimumHeight(min(wanted, 180))
        self.table.setMaximumHeight(min(wanted, self._TABLE_MAX_HEIGHT))

        # The display can elide long cells. Hover exposes the full value,
        # and keyboard editing still uses the unchanged item text. Updating
        # tooltip roles must not turn a suggested row into a user edit.
        with QSignalBlocker(self.table):
            for row in range(rows):
                for column in range(self.table.columnCount()):
                    item = self.table.item(row, column)
                    if item is not None:
                        full_text = escape(item.text()).replace("\n", "<br>")
                        item.setToolTip(f"<qt>{full_text}</qt>" if full_text else "")

        # "Confirmed" must mean "will be written into the evidence list", so use
        # the same non-empty, non-suggestion filter as the exporter. A freshly
        # added blank row or a cleared confirmed row is not exportable yet.
        confirmed = pending = 0
        for row in range(rows):
            if self._is_suggested_row(row):
                pending += 1
                state = "待确认 · 不列入"
            elif self._row_content(row):
                confirmed += 1
                state = "已确认 · 列入"
            else:
                state = "空白"
            caption = f"{row + 1} · {state}"
            header_item = self.table.verticalHeaderItem(row)
            if header_item is None:
                self.table.setVerticalHeaderItem(row, QTableWidgetItem(caption))
            elif header_item.text() != caption:
                header_item.setText(caption)
        self._suggested_count = pending
        if rows == 0:
            text = (
                "当前清单为空；可点击“添加本人证据”自行录入，"
                f"没有需要提交的证据也可继续下一步（最多 {MAX_EVIDENCE_ROWS} 行）。"
            )
        else:
            text = (
                f"共 {rows} 行：已确认 {confirmed} 项（将写入证据清单），"
                f"待确认 {pending} 项（不列入），空白 {rows - confirmed - pending} 行；最多 {MAX_EVIDENCE_ROWS} 行。"
            )
        self.summary_label.setText(text)
        self._sync_row_action_buttons()

    def _sync_row_action_buttons(self):
        selection = self.table.selectionModel()
        selected_rows = sorted({idx.row() for idx in selection.selectedRows()}) if selection else []
        row_count = self.table.rowCount()
        single_row = selected_rows[0] if len(selected_rows) == 1 else -1
        self.remove_row_btn.setEnabled(bool(selected_rows))
        self.move_up_btn.setEnabled(single_row > 0)
        self.move_down_btn.setEnabled(0 <= single_row < row_count - 1)
        self.confirm_selected_btn.setEnabled(any(self._is_suggested_row(row) and self._row_content(row) for row in selected_rows))
        self.confirm_suggested_btn.setEnabled(any(self._is_suggested_row(row) and self._row_content(row) for row in range(row_count)))
        self.revoke_confirmation_btn.setEnabled(any(not self._is_suggested_row(row) and self._row_content(row) for row in selected_rows))
        self.read_row_btn.setEnabled(single_row >= 0)

    def move_selected_row(self, delta):
        """Move the single selected evidence row up (``-1``) or down (``+1``)."""
        if not self._settle_active_editor():
            return False
        if self._activate_selected_case():
            return False
        selection = self.table.selectionModel()
        selected_rows = sorted({idx.row() for idx in selection.selectedRows()}) if selection else []
        if len(selected_rows) != 1:
            return False
        row = selected_rows[0]
        target = row + int(delta)
        if not (0 <= target < self.table.rowCount()):
            return False

        self._loading_rows = True
        try:
            for col in range(self.table.columnCount()):
                src_item = self.table.item(row, col)
                dst_item = self.table.item(target, col)
                src_text = src_item.text() if src_item else ""
                dst_text = dst_item.text() if dst_item else ""
                src_role = src_item.data(Qt.ItemDataRole.UserRole) if src_item else None
                dst_role = dst_item.data(Qt.ItemDataRole.UserRole) if dst_item else None
                src_bg = src_item.data(Qt.ItemDataRole.BackgroundRole) if src_item else None
                dst_bg = dst_item.data(Qt.ItemDataRole.BackgroundRole) if dst_item else None

                if src_item is None:
                    src_item = QTableWidgetItem()
                    self.table.setItem(row, col, src_item)
                if dst_item is None:
                    dst_item = QTableWidgetItem()
                    self.table.setItem(target, col, dst_item)

                src_item.setText(dst_text)
                src_item.setData(Qt.ItemDataRole.UserRole, dst_role)
                src_item.setData(Qt.ItemDataRole.BackgroundRole, dst_bg)

                dst_item.setText(src_text)
                dst_item.setData(Qt.ItemDataRole.UserRole, src_role)
                dst_item.setData(Qt.ItemDataRole.BackgroundRole, src_bg)
        finally:
            self._loading_rows = False

        # A move keeps exactly the moved row selected. QTableWidget.selectRow()
        # uses the ambient Ctrl/Shift selection command in ExtendedSelection,
        # so it can accidentally select the row we just swapped out as well.
        flags = QItemSelectionModel.SelectionFlag
        selection.setCurrentIndex(self.table.model().index(target, 0), flags.ClearAndSelect | flags.Rows)
        self._refresh_state_after_edit()
        self._sync_table_metrics()
        return True

    def _confirm_row(self, row):
        """Promote one suggested row to user-confirmed evidence."""
        if not self._is_suggested_row(row):
            return
        for column in (0, 1):
            item = self.table.item(row, column)
            if item is not None:
                item.setData(Qt.ItemDataRole.UserRole, None)
                item.setData(Qt.ItemDataRole.BackgroundRole, None)

    def _confirm_suggestions(self, rows, *, all_rows=False):
        from views import dialogs
        if not self._settle_active_editor():
            return None
        if self._activate_selected_case():
            return
        pending = [row for row in rows if self._is_suggested_row(row) and self._row_content(row)]
        if not pending:
            return
        case_type = self._loaded_case_type
        before = self._collect_rows()
        scope = "全部待确认的非空行（包括未选中行）" if all_rows else "选中的待确认非空行"
        if not dialogs.confirm(
            self, "确认列入证据清单",
            f"您即将确认{scope}共 {len(pending)} 项。请仅在本人确有这些证据，并选择将其列入清单时确认。系统建议并不代表证据真实存在。",
            positive="本人确有并列入",
        ):
            return
        if self._selected_case() != case_type or self._loaded_case_type != case_type or self._collect_rows() != before:
            return
        # Updating each item role emits itemChanged. Recompute the summary
        # and linked candidates once, after the entire selection is settled.
        with QSignalBlocker(self.table):
            for row in pending:
                self._confirm_row(row)
        self._refresh_state_after_edit()
        self._sync_table_metrics()

    def confirm_selected_suggestions(self):
        """Confirm just the selected suggestions, keeping the table order."""
        self._confirm_suggestions(idx.row() for idx in self.table.selectionModel().selectedRows())

    def confirm_all_suggestions(self):
        """Promote every suggested row so it is included in the export."""
        self._confirm_suggestions(range(self.table.rowCount()), all_rows=True)

    def revoke_selected_confirmation(self):
        """Exclude selected included rows without deleting or reordering content."""
        if not self._settle_active_editor():
            return None
        if self._activate_selected_case():
            return
        rows = [idx.row() for idx in self.table.selectionModel().selectedRows()
                if not self._is_suggested_row(idx.row()) and self._row_content(idx.row())]
        if not rows:
            return
        with QSignalBlocker(self.table):
            for row in rows:
                for col in range(self.table.columnCount()):
                    item = self.table.item(row, col)
                    if item is not None:
                        item.setData(Qt.ItemDataRole.UserRole, True)
                        item.setBackground(self._SUGGESTED_TINT)
        self._refresh_state_after_edit()
        self._sync_table_metrics()

    def show_selected_row(self):
        """Keyboard-accessible full-text reader; never changes the table."""
        if not self._settle_active_editor():
            return None
        if self._activate_selected_case():
            return
        rows = self.table.selectionModel().selectedRows()
        if len(rows) != 1:
            return
        row = rows[0].row()
        name, purpose, pending = self._collect_rows()[row]
        box = QDialog(self)
        box.setWindowTitle(f"第 {row + 1} 行 · " + ("待确认（不列入）" if pending else "证据全文"))
        layout = QVBoxLayout(box)
        reader = QPlainTextEdit(box)
        reader.setReadOnly(True)
        reader.setAccessibleName("证据名称及证明目的全文")
        reader.setPlainText(f"证据名称：\n{name}\n\n证明目的：\n{purpose}")
        layout.addWidget(reader)
        close = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close.button(QDialogButtonBox.StandardButton.Close).setText("关闭")
        close.rejected.connect(box.reject)
        layout.addWidget(close)
        available = box.screen().availableGeometry()
        box.resize(min(720, int(available.width() * 0.85)), min(420, int(available.height() * 0.75)))
        try:
            box.exec()
        finally:
            box.deleteLater()

    def _collect_rows(self):
        """Snapshot the table as ``(name, target, suggested)`` tuples."""
        rows = []
        for r in range(self.table.rowCount()):
            name_item = self.table.item(r, 0)
            target_item = self.table.item(r, 1)
            name = name_item.text() if name_item else ""
            target = target_item.text() if target_item else ""
            rows.append((name, target, self._is_suggested_row(r)))
        return rows

    def _on_item_changed(self, *_):
        if self._loading_rows:
            return
        self._refresh_state_after_edit()

    def _refresh_state_after_edit(self):
        """Record user interaction with the current category's evidence list."""
        if self._loaded_case_type is None:
            return
        if self.table.rowCount() == 0:
            self._case_state[self._loaded_case_type] = self.USER_EXPLICITLY_CLEARED
        else:
            self._case_state[self._loaded_case_type] = self.USER_MODIFIED
        self._sync_linked_candidate_states()

    def get_case_state(self, case_type=None):
        """Return the recorded evidence state for a category (tests/introspection)."""
        return self._case_state.get(case_type or self._selected_case())

    def clear_all_rows(self):
        """Remove every row (new-case/demo entry) and record the cleared state."""
        if not self._settle_active_editor():
            return
        self._activate_selected_case(suggest_if_new=False)
        if self._selected_case() != self._loaded_case_type:
            return
        self.table.setRowCount(0)
        if self._loaded_case_type is not None:
            self._case_state[self._loaded_case_type] = self.USER_EXPLICITLY_CLEARED
        self._sync_linked_candidate_states()

    def _on_add_blank_row(self):
        """Add an empty row from the UI button while respecting the draft row limit."""
        from views import dialogs

        if not self._settle_active_editor():
            return
        self._activate_selected_case(suggest_if_new=False)
        if self._selected_case() != self._loaded_case_type:
            return
        if self.table.rowCount() >= MAX_EVIDENCE_ROWS:
            dialogs.warning(
                self,
                "证据行数已达上限",
                f"证据清单最多保存 {MAX_EVIDENCE_ROWS} 行，当前已达上限，无法继续添加。",
            )
            return
        self.add_row()

    _EXTRA_CLAIMS_FIELD_BY_CASE = {
        "loan": "loan_extra_claims",
        "contract": "c_extra_claims",
        "property": "p_extra_claims",
        "labor": "l_extra_claims",
        "divorce": "d_extra_claims",
        "rental": "r_extra_claims",
        "child_support": "cs_extra_claims",
    }

    def _extra_claims_for_case(self, case_type):
        wizard = self.wizard()
        field_name = self._EXTRA_CLAIMS_FIELD_BY_CASE.get(case_type)
        if wizard is None or not field_name:
            return ""
        return str(wizard.field(field_name) or "")

    def _existing_evidence_names(self):
        return {name.strip() for name, _, _ in self._collect_rows() if name.strip()}

    def _sync_linked_candidate_states(self):
        if not self._linked_candidate_checks:
            return
        existing_names = self._existing_evidence_names()
        for checkbox, name, target in self._linked_candidate_checks:
            if name.strip() in existing_names:
                checkbox.setText(f"{name}（已在清单中） — {target}")
                checkbox.setChecked(False)
                checkbox.setEnabled(False)
            else:
                checkbox.setText(f"{name} — {target}")
                checkbox.setEnabled(True)

    def refresh_linked_candidates(self, case_type=None):
        """Recompute linked evidence candidates for *case_type* and its extra claims."""
        from utils.evidence_library import EvidenceLibrary

        resolved_case_type = case_type or self._loaded_case_type
        if not resolved_case_type and self.wizard() is not None:
            resolved_case_type = self.wizard().field("case_type")

        while self._linked_candidate_layout.count():
            item = self._linked_candidate_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._linked_candidate_checks = []

        candidates = EvidenceLibrary.get_linked_evidence_candidates(
            resolved_case_type, self._extra_claims_for_case(resolved_case_type)
        )
        if not candidates:
            self.linked_candidates_box.setVisible(False)
            return

        for name, target in candidates:
            checkbox = QCheckBox(f"{name} — {target}")
            checkbox.setAccessibleName(f"关联候选证据：{name}")
            self._linked_candidate_layout.addWidget(checkbox)
            self._linked_candidate_checks.append((checkbox, name, target))

        self._sync_linked_candidate_states()
        self.linked_candidates_box.setVisible(True)

    def add_selected_linked_candidates(self):
        """Add checked linked-evidence candidates as confirmed rows within the row limit."""
        from views import dialogs

        if not self._settle_active_editor():
            return 0
        if self._activate_selected_case():
            return 0
        selected = [
            (name, target)
            for checkbox, name, target in self._linked_candidate_checks
            if checkbox.isEnabled() and checkbox.isChecked()
        ]
        if not selected:
            dialogs.information(self, "提示", "请先勾选需要添加的关联证据。")
            return 0

        existing_names = self._existing_evidence_names()
        unique_selected = []
        seen = set(existing_names)
        for name, target in selected:
            clean_name = name.strip()
            if clean_name in seen:
                continue
            seen.add(clean_name)
            unique_selected.append((name, target))

        if not unique_selected:
            self._sync_linked_candidate_states()
            dialogs.information(self, "提示", "所选关联证据已在清单中，无需重复添加。")
            return 0

        remaining = MAX_EVIDENCE_ROWS - self.table.rowCount()
        if remaining <= 0:
            dialogs.warning(
                self,
                "证据行数已达上限",
                f"证据清单最多保存 {MAX_EVIDENCE_ROWS} 行，当前已达上限，无法继续添加。",
            )
            return 0

        to_add = unique_selected[:remaining]
        before = self._collect_rows()
        case_type = self._loaded_case_type
        if not dialogs.confirm(
            self, "确认列入关联证据",
            f"将添加并确认 {len(to_add)} 项选中的关联证据。只有本人确有这些证据，且选择列入清单，才可确认；系统提示不代表证据存在。",
            positive="本人确有并列入",
        ):
            return 0
        if self._selected_case() != case_type or self._loaded_case_type != case_type or self._collect_rows() != before:
            return 0
        for name, target in to_add:
            self.add_row(name, target, suggested=False, auto_edit=False)
        self._sync_linked_candidate_states()

        if len(unique_selected) > remaining:
            dialogs.warning(
                self,
                "部分未添加",
                f"证据清单最多保存 {MAX_EVIDENCE_ROWS} 行，已添加 {remaining} 行，其余候选因达到上限未添加。",
            )
        return len(to_add)

    def add_row(self, name="", target="", suggested=False, auto_edit=True):
        """Append a row and optionally start editing the first cell.

        ``suggested=True`` tints the row (and flags it as suggested via item
        data, so the marker survives arbitrary deletions) so the user can
        distinguish EvidenceLibrary defaults from rows they added.
        ``auto_edit=True`` puts the cursor straight into the first cell so the
        user can type without a second click.
        """
        if not self._loading_rows and not self._settle_active_editor():
            return
        self._activate_selected_case(suggest_if_new=False)
        if not self._loading_rows and self._selected_case() != self._loaded_case_type:
            return
        if not self._loading_rows and not collection_has_capacity(
            self, self.table.rowCount(), MAX_EVIDENCE_ROWS, "证据清单"
        ):
            return
        row = self.table.rowCount()
        self.table.insertRow(row)
        name_item = QTableWidgetItem(str(name))
        target_item = QTableWidgetItem(str(target))
        if suggested:
            name_item.setData(Qt.ItemDataRole.UserRole, True)
            name_item.setBackground(self._SUGGESTED_TINT)
            target_item.setBackground(self._SUGGESTED_TINT)
        self.table.setItem(row, 0, name_item)
        self.table.setItem(row, 1, target_item)
        if auto_edit and not suggested:
            self.table.setCurrentItem(name_item)
            self.table.editItem(name_item)
        if not self._loading_rows:
            self._refresh_state_after_edit()

    def remove_selected_rows(self):
        """Remove selected rows, confirming only when content would be lost."""
        from views import dialogs

        if not self._settle_active_editor():
            return None
        if self._activate_selected_case():
            return
        rows = sorted({idx.row() for idx in self.table.selectionModel().selectedRows()}, reverse=True)
        if not rows:
            return

        has_content = False
        for r in rows:
            for c in range(self.table.columnCount()):
                item = self.table.item(r, c)
                if item and item.text().strip():
                    has_content = True
                    break
            if has_content:
                break

        if has_content:
            if not dialogs.confirm(
                self,
                "确认删除",
                f"将删除 {len(rows)} 行证据，确定吗？",
                positive="确认删除",
            ):
                return

        self._loading_rows = True
        try:
            for row in rows:
                self.table.removeRow(row)
        finally:
            self._loading_rows = False
            self._sync_table_metrics()
        self._refresh_state_after_edit()

    def _row_content(self, row):
        name = self.table.item(row, 0)
        target = self.table.item(row, 1)
        pair = (name.text().strip() if name else "", target.text().strip() if target else "")
        return pair if any(pair) else None

    def _rows_for_case(self, case_type):
        """Read the requested case without changing the visible table or its cache."""
        if case_type == self._loaded_case_type:
            return self._collect_rows()
        return self._stashed_rows.get(case_type, ())

    def _selected_items(self, *, include_suggestions):
        items = []
        for name, target, suggested in self._rows_for_case(self._selected_case()):
            if suggested and not include_suggestions:
                continue
            pair = name.strip(), target.strip()
            if any(pair):
                items.append(pair)
        return items

    def pending_suggestion_rows(self):
        """Return current case row indices without loading another case's table."""
        return [
            index for index, (_, _, suggested) in enumerate(self._rows_for_case(self._selected_case()))
            if suggested
        ]

    def get_evidence_items(self):
        """Return nonempty rows for the selected case, including suggestions."""
        return self._selected_items(include_suggestions=True)

    def get_exportable_evidence_items(self):
        """Return confirmed evidence for the selected case, even before page entry."""
        return self._selected_items(include_suggestions=False)

    # ------------------------------------------------------------------ #
    # Draft snapshot / restore
    # ------------------------------------------------------------------ #

    def has_user_evidence(self):
        """Read-only: does any category hold user-modified evidence state?

        Every mutation path (``add_row``, ``remove_selected_rows``,
        ``itemChanged``) already records ``USER_MODIFIED`` or
        ``USER_EXPLICITLY_CLEARED`` for the category it happened in, and the
        record survives a category switch. Reading those records answers "has
        the user touched evidence at all?" without loading, initialising or
        re-stashing anything - a plain library-suggestion page stays
        ``INITIALIZED_WITH_SUGGESTIONS`` and is not user input.

        Deliberately does not consult ``_stashed_rows``: rows are only stashed
        when a category is left, and the state they belong to was recorded when
        they were edited.
        """
        for state in self._case_state.values():
            if state in (self.USER_MODIFIED, self.USER_EXPLICITLY_CLEARED):
                return True
        return False

    def snapshot_evidence(self, case_type):
        """Return the ``{state, rows}`` record to persist for *case_type*.

        The state label is persisted alongside the rows because "no rows" is
        ambiguous on its own: a deliberately emptied list, an untouched page
        and a page that still holds its library suggestions all render as an
        empty table in some situations but must be restored differently.

        When the user switches back to a category that already has cached
        evidence without revisiting this page before saving, the snapshot reads
        that category's stashed rows and state. Unvisited categories still
        report ``NOT_INITIALIZED`` so rows never leak across categories.
        """
        raw_rows = self._rows_for_case(case_type)
        if self._loaded_case_type == case_type:
            state = self._case_state.get(case_type, self.NOT_INITIALIZED)
        elif case_type in self._stashed_rows:
            state = self._stashed_states.get(
                case_type, self._case_state.get(case_type, self.NOT_INITIALIZED)
            )
        else:
            return {"state": self.NOT_INITIALIZED, "rows": []}
        rows = [
            {"name": name, "target": target, "suggested": suggested}
            for name, target, suggested in raw_rows
        ]
        return {
            "state": state,
            "rows": rows,
        }

    def restore_evidence(self, case_type, state, rows):
        """Replace the table with a restored snapshot.

        This is the inverse of :meth:`snapshot_evidence` and deliberately does
        *not* go through :meth:`initializePage`: a restored empty list must stay
        empty instead of being repopulated with library suggestions. Recording
        ``_loaded_case_type`` makes the next ``initializePage()`` a no-op for
        the restored category, exactly like a same-category re-entry.

        The one exception is the "never opened" state: a page the user never
        visited is left unloaded, so opening it for the first time still shows
        that category's suggestions, exactly as in a fresh session.
        """
        rows = checked_collection_records(rows, MAX_EVIDENCE_ROWS, EVIDENCE_TEXT_LIMITS, "证据清单")
        from drafts.errors import DraftValidationError
        if state not in (self.NOT_INITIALIZED, self.INITIALIZED_WITH_SUGGESTIONS,
                         self.USER_MODIFIED, self.USER_EXPLICITLY_CLEARED):
            raise DraftValidationError("证据状态不正确，原有数据未更改。")
        if rows and state in (self.NOT_INITIALIZED, self.USER_EXPLICITLY_CLEARED):
            raise DraftValidationError("证据状态与行内容矛盾，原有数据未更改。")
        if any(set(row) != {"name", "target", "suggested"}
               or not isinstance(row["name"], str) or not isinstance(row["target"], str)
               or not isinstance(row["suggested"], bool) for row in rows):
            raise DraftValidationError("证据记录字段不正确，原有数据未更改。")
        self._loading_rows = True
        try:
            self._stashed_rows = {}
            self._stashed_states = {}
            self.table.setRowCount(0)
            self._set_case_description(case_type)
            if state == self.NOT_INITIALIZED and not rows:
                self._loaded_case_type = None
                self._case_state.pop(case_type, None)
                return
            self._loaded_case_type = case_type
            for row in rows:
                self.add_row(
                    row["name"], row["target"], suggested=row["suggested"], auto_edit=False
                )
            self._case_state[case_type] = state
        finally:
            self._loading_rows = False
            self._sync_table_metrics()
            self.refresh_linked_candidates(case_type)
