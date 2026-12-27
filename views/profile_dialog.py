# File: views/profile_dialog.py
# Purpose: Local DPAPI-encrypted reusable profile manager dialog.
# Encoding: UTF-8
"""In-app dialog for managing local DPAPI-encrypted reusable profiles.

Users explicitly save frequent party cards, litigation agents, and court names
from the current wizard session and apply them back into any wizard session.
Nothing is ever saved silently, transmitted online, or deleted on uninstall.
"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from drafts.errors import DraftError, DraftValidationError
from drafts.profiles import (
    MAX_PARTY_PROFILES,
    PROFILE_LABEL_LIMIT,
    COURT_NAME_LIMIT,
    ProfileStore,
    add_agent_profile,
    add_court_profile,
    add_party_profile,
    delete_all_profiles,
    load_profiles,
    remove_profile,
    save_profiles,
)
from drafts.party_links import new_party_id
from drafts.schema import MAX_PARTIES_PER_SIDE
from presenters.model_builder import is_supported_case_type
from views import dialogs
from views.draft_io import (
    claim_page, fill_party_card, validate_party_record_for_ui,
    validate_agent_record_for_ui, validate_widget_text_for_ui,
)
from views.theme import (
    DANGER_BUTTON,
    ERROR_LABEL,
    INFO_LABEL,
    PRIMARY_BUTTON,
    SECONDARY_BUTTON,
    SECTION_LABEL,
    SPACING_MD,
    SPACING_SM,
    SUCCESS_LABEL,
)
from views.widgets import _repolish, configure_lossless_input

_PARTY_TARGET_ID_ROLE = Qt.ItemDataRole.UserRole.value + 1

_PRIVACY_BANNER_TEXT = (
    "常用信息档案仅使用当前 Windows 账户的本地 DPAPI 加密保存于本机，"
    "不联网、不同步云端。系统不会自动保存，仅在您主动点击存入时写入；"
    "卸载软件不会自动删除您的常用档案。"
)


def _format_party_summary(record: dict) -> str:
    """Build a concise summary of a saved party profile for display in the dialog."""
    lines = [f"姓名/名称：{record['name']}"]
    if record["is_company"]:
        lines.append("主体类型：单位/企业")
        if record["credit_code"]:
            lines.append(f"统一社会信用代码：{record['credit_code']}")
        if record["legal_representative"]:
            lines.append(f"法定代表人：{record['legal_representative']}")
    else:
        lines.append("主体类型：自然人")
        if record["id_number"]:
            lines.append(f"证件号码：{record['id_number']}")
        details = []
        if record["gender"]:
            details.append(record["gender"])
        if record["birth_date"]:
            details.append(f"出生 {record['birth_date']}")
        ethnicity = record["ethnicity_other"] if record["ethnicity"] == "其他" else record["ethnicity"]
        if ethnicity:
            details.append(ethnicity)
        if record["occupation"]:
            details.append(record["occupation"])
        if details:
            lines.append(f"自然人信息：{' · '.join(details)}")
    if record["address"]:
        lines.append(f"住址/住所地：{record['address']}")
    if record["phone"]:
        lines.append(f"联系电话：{record['phone']}")
    return "\n".join(lines)


def _format_agent_summary(record: dict) -> str:
    """Build a concise summary of a saved litigation agent profile."""
    lines = [f"姓名：{record['name']}"]
    if record["type"]:
        lines.append(f"代理类型：{record['type']}")
    if record["org"]:
        lines.append(f"所在单位/律师事务所：{record['org']}")
    if record["phone"]:
        lines.append(f"联系电话：{record['phone']}")
    if record["authority"]:
        lines.append(f"代理权限：{record['authority']}")
    return "\n".join(lines)


class ProfileManagerDialog(QDialog):
    """Tabbed dialog for saving, applying, and clearing local encrypted profiles."""

    TITLE = "常用信息档案（本机加密）"

    _TAB_INDEX_BY_KEY = {"party": 0, "agent": 1, "court": 2}
    _SIDE_KIND_BY_KEY = {"plaintiff": 0, "defendant": 1, "third_party": 2}

    def __init__(
        self,
        wizard,
        parent=None,
        *,
        profiles_path=None,
        protector=None,
        initial_tab=None,
        target_side=None,
    ):
        super().__init__(parent)
        self.setWindowTitle(self.TITLE)
        self._wizard = wizard
        self._path = profiles_path
        self._protector = protector
        self._store = ProfileStore.empty()
        self._load_corrupted = False

        root = QVBoxLayout(self)
        root.setSpacing(SPACING_MD)

        self.privacy_banner = QLabel(_PRIVACY_BANNER_TEXT)
        self.privacy_banner.setObjectName(INFO_LABEL)
        self.privacy_banner.setWordWrap(True)
        root.addWidget(self.privacy_banner)

        self.status_banner = QLabel("")
        self.status_banner.setObjectName(INFO_LABEL)
        self.status_banner.setWordWrap(True)
        self.status_banner.setVisible(False)
        root.addWidget(self.status_banner)

        self.tabs = QTabWidget()
        self.tabs.setAccessibleName("常用信息档案分类")
        root.addWidget(self.tabs, 1)

        self._build_party_tab()
        self._build_agent_tab()
        self._build_court_tab()

        footer = QHBoxLayout()
        footer.setSpacing(SPACING_MD)
        self.delete_all_btn = QPushButton("删除全部档案")
        self.delete_all_btn.setObjectName(DANGER_BUTTON)
        self.delete_all_btn.setAccessibleName("删除全部档案")
        self.delete_all_btn.setAccessibleDescription(
            "从本机永久删除所有已加密保存的常用当事人、委托代理人和常用法院档案"
        )
        self.delete_all_btn.clicked.connect(self._on_delete_all_clicked)

        self.close_btn = QPushButton("关闭")
        self.close_btn.setObjectName(SECONDARY_BUTTON)
        self.close_btn.setAccessibleName("关闭常用档案")
        self.close_btn.clicked.connect(self.accept)

        footer.addWidget(self.delete_all_btn)
        footer.addStretch(1)
        footer.addWidget(self.close_btn)
        root.addLayout(footer)

        screen = self.screen() or QApplication.primaryScreen()
        available = screen.availableGeometry() if screen is not None else None
        if available is not None and available.isValid():
            self.resize(
                min(820, int(available.width() * 0.82)),
                min(640, int(available.height() * 0.82)),
            )
        else:
            self.resize(780, 600)

        self._load_store()
        self._refresh_all_views()
        self._apply_initial_context(initial_tab=initial_tab, target_side=target_side)

    def _apply_initial_context(self, initial_tab=None, target_side=None):
        tab_index = self._TAB_INDEX_BY_KEY.get(initial_tab)
        if tab_index is not None and 0 <= tab_index < self.tabs.count():
            self.tabs.setCurrentIndex(tab_index)

        target_kind = self._SIDE_KIND_BY_KEY.get(target_side)
        if target_kind is not None:
            fallback_idx = None
            for i in range(self.party_target_combo.count()):
                data = self.party_target_combo.itemData(i)
                if isinstance(data, dict) and data.get("kind") == target_kind:
                    if data.get("mode") == "replace":
                        self.party_target_combo.setCurrentIndex(i)
                        break
                    if fallback_idx is None:
                        fallback_idx = i
            else:
                if fallback_idx is not None:
                    self.party_target_combo.setCurrentIndex(fallback_idx)

    # ------------------------------------------------------------------ #
    # Tab builders
    # ------------------------------------------------------------------ #

    def _build_party_tab(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setSpacing(SPACING_MD)

        save_title = QLabel("从当前向导存入常用当事人")
        save_title.setObjectName(SECTION_LABEL)
        layout.addWidget(save_title)

        save_row = QHBoxLayout()
        save_row.setSpacing(SPACING_SM)
        self.party_source_combo = QComboBox()
        self.party_source_combo.setAccessibleName("选择当前向导中的当事人")
        self.party_label_edit = QLineEdit()
        self.party_label_edit.setPlaceholderText("档案别名（可选，默认使用姓名/名称）")
        configure_lossless_input(self.party_label_edit, PROFILE_LABEL_LIMIT)
        self.save_party_btn = QPushButton("存入常用当事人")
        self.save_party_btn.setObjectName(PRIMARY_BUTTON)
        self.save_party_btn.clicked.connect(lambda: self.save_selected_party(notify=True))
        save_row.addWidget(self.party_source_combo, 2)
        save_row.addWidget(self.party_label_edit, 2)
        save_row.addWidget(self.save_party_btn)
        layout.addLayout(save_row)

        saved_title = QLabel("已保存的常用当事人")
        saved_title.setObjectName(SECTION_LABEL)
        layout.addWidget(saved_title)

        body = QHBoxLayout()
        body.setSpacing(SPACING_MD)
        self.party_list = QListWidget()
        self.party_list.setAccessibleName("常用当事人列表")
        self.party_list.currentRowChanged.connect(self._update_party_detail)

        right = QVBoxLayout()
        right.setSpacing(SPACING_SM)
        self.party_detail_label = QLabel("暂无已保存的常用当事人。")
        self.party_detail_label.setWordWrap(True)
        self.party_detail_label.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        right.addWidget(self.party_detail_label, 1)

        body.addWidget(self.party_list, 2)
        body.addLayout(right, 3)
        layout.addLayout(body, 1)

        apply_row = QHBoxLayout()
        apply_row.setSpacing(SPACING_SM)
        self.party_target_combo = QComboBox()
        self.party_target_combo.setAccessibleName("选择填入目标卡片")
        self.apply_party_btn = QPushButton("填入当前向导")
        self.apply_party_btn.setObjectName(PRIMARY_BUTTON)
        self.apply_party_btn.clicked.connect(lambda: self.apply_selected_party(notify=True))
        self.delete_party_btn = QPushButton("删除选中")
        self.delete_party_btn.setObjectName(DANGER_BUTTON)
        self.delete_party_btn.clicked.connect(self._on_delete_party_clicked)
        apply_row.addWidget(self.party_target_combo, 2)
        apply_row.addWidget(self.apply_party_btn)
        apply_row.addWidget(self.delete_party_btn)
        layout.addLayout(apply_row)

        self.tabs.addTab(tab, "常用当事人")

    def _build_agent_tab(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setSpacing(SPACING_MD)

        save_title = QLabel("从当前向导存入常用委托代理人")
        save_title.setObjectName(SECTION_LABEL)
        layout.addWidget(save_title)

        save_row = QHBoxLayout()
        save_row.setSpacing(SPACING_SM)
        self.agent_label_edit = QLineEdit()
        self.agent_label_edit.setPlaceholderText("档案别名（可选，默认使用代理人姓名）")
        configure_lossless_input(self.agent_label_edit, PROFILE_LABEL_LIMIT)
        self.save_agent_btn = QPushButton("存入当前代理人")
        self.save_agent_btn.setObjectName(PRIMARY_BUTTON)
        self.save_agent_btn.clicked.connect(lambda: self.save_current_agent(notify=True))
        save_row.addWidget(self.agent_label_edit, 1)
        save_row.addWidget(self.save_agent_btn)
        layout.addLayout(save_row)

        saved_title = QLabel("已保存的常用委托代理人")
        saved_title.setObjectName(SECTION_LABEL)
        layout.addWidget(saved_title)

        body = QHBoxLayout()
        body.setSpacing(SPACING_MD)
        self.agent_list = QListWidget()
        self.agent_list.setAccessibleName("常用委托代理人列表")
        self.agent_list.currentRowChanged.connect(self._update_agent_detail)

        right = QVBoxLayout()
        right.setSpacing(SPACING_SM)
        self.agent_detail_label = QLabel("暂无已保存的常用委托代理人。")
        self.agent_detail_label.setWordWrap(True)
        self.agent_detail_label.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        right.addWidget(self.agent_detail_label, 1)

        body.addWidget(self.agent_list, 2)
        body.addLayout(right, 3)
        layout.addLayout(body, 1)

        apply_row = QHBoxLayout()
        apply_row.setSpacing(SPACING_SM)
        self.apply_agent_btn = QPushButton("填入委托代理人")
        self.apply_agent_btn.setObjectName(PRIMARY_BUTTON)
        self.apply_agent_btn.clicked.connect(lambda: self.apply_selected_agent(notify=True))
        self.delete_agent_btn = QPushButton("删除选中")
        self.delete_agent_btn.setObjectName(DANGER_BUTTON)
        self.delete_agent_btn.clicked.connect(self._on_delete_agent_clicked)
        apply_row.addStretch(1)
        apply_row.addWidget(self.apply_agent_btn)
        apply_row.addWidget(self.delete_agent_btn)
        layout.addLayout(apply_row)

        self.tabs.addTab(tab, "常用委托代理人")

    def _build_court_tab(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setSpacing(SPACING_MD)

        save_title = QLabel("保存常用法院名称")
        save_title.setObjectName(SECTION_LABEL)
        layout.addWidget(save_title)

        save_row = QHBoxLayout()
        save_row.setSpacing(SPACING_SM)
        self.court_input = QLineEdit()
        self.court_input.setPlaceholderText("输入或从当前案情页带入法院全称（如：北京市海淀区人民法院）")
        configure_lossless_input(self.court_input, COURT_NAME_LIMIT)
        self.save_court_btn = QPushButton("保存为常用法院")
        self.save_court_btn.setObjectName(PRIMARY_BUTTON)
        self.save_court_btn.clicked.connect(lambda: self.save_court_text(notify=True))
        save_row.addWidget(self.court_input, 1)
        save_row.addWidget(self.save_court_btn)
        layout.addLayout(save_row)

        saved_title = QLabel("已保存的常用法院")
        saved_title.setObjectName(SECTION_LABEL)
        layout.addWidget(saved_title)

        self.court_list = QListWidget()
        self.court_list.setAccessibleName("常用法院列表")
        self.court_list.currentRowChanged.connect(lambda _row: self._update_action_states())
        layout.addWidget(self.court_list, 1)

        apply_row = QHBoxLayout()
        apply_row.setSpacing(SPACING_SM)
        self.apply_court_btn = QPushButton("填入当前案情页受诉法院")
        self.apply_court_btn.setObjectName(PRIMARY_BUTTON)
        self.apply_court_btn.clicked.connect(lambda: self.apply_selected_court(notify=True))
        self.delete_court_btn = QPushButton("删除选中")
        self.delete_court_btn.setObjectName(DANGER_BUTTON)
        self.delete_court_btn.clicked.connect(self._on_delete_court_clicked)
        apply_row.addStretch(1)
        apply_row.addWidget(self.apply_court_btn)
        apply_row.addWidget(self.delete_court_btn)
        layout.addLayout(apply_row)

        self.tabs.addTab(tab, "常用法院")

    # ------------------------------------------------------------------ #
    # State loading & UI refresh
    # ------------------------------------------------------------------ #

    def _set_status(self, message: str, object_name: str = INFO_LABEL):
        self.status_banner.setObjectName(object_name)
        _repolish(self.status_banner)
        self.status_banner.setText(message)
        self.status_banner.setVisible(bool(message))

    def _load_store(self):
        try:
            self._store = load_profiles(self._path, protector=self._protector)
            self._load_corrupted = False
            self._set_status("")
        except DraftError as exc:
            self._store = ProfileStore.empty()
            self._load_corrupted = True
            self._set_status(
                f"无法读取现有常用档案文件：{exc}\n"
                "为防止误覆盖原有数据，已暂时锁定新增与修改操作；"
                "如需重新开始，可点击左下角“删除全部档案”。",
                ERROR_LABEL,
            )

    def _persist_store(self, updated_store: ProfileStore) -> bool:
        try:
            save_profiles(updated_store, path=self._path, protector=self._protector)
        except DraftError as exc:
            self._set_status(f"保存常用档案失败：{exc}", ERROR_LABEL)
            return False
        self._store = updated_store
        self._load_corrupted = False
        return True

    def _refresh_all_views(self):
        self._refresh_party_sources_and_targets()
        self._refresh_party_list()
        self._refresh_agent_list()
        self._refresh_court_list()
        self._prefill_court_input()
        self._update_action_states()

    def _refresh_party_sources_and_targets(self):
        self.party_source_combo.clear()
        self.party_target_combo.clear()

        data = self._wizard.party_page.get_party_data()
        initialized = self._wizard.party_page.is_initialized
        side_defs = (
            ("plaintiffs", 0, "原告"),
            ("defendants", 1, "被告"),
            ("third_parties", 2, "第三人"),
        )
        for key, kind, label in side_defs:
            records = data[key]
            if not initialized and kind in (0, 1) and not records:
                self.party_target_combo.addItem(
                    f"填入{label}1（默认卡片）",
                    {"mode": "replace", "kind": kind, "index": 0},
                )
            for index, record in enumerate(records):
                name = (record.get("name") or "").strip()
                if name:
                    self.party_source_combo.addItem(
                        f"{label}{index + 1}：{name}",
                        {"record": record, "default_label": name},
                    )
                display_name = name or "未填写"
                self.party_target_combo.addItem(
                    f"覆盖{label}{index + 1}（{display_name}）",
                    {"mode": "replace", "kind": kind, "index": index},
                )
                self.party_target_combo.setItemData(
                    self.party_target_combo.count() - 1,
                    self._wizard.party_page.party_widgets(kind)[index]["party_id"],
                    _PARTY_TARGET_ID_ROLE,
                )

        if self.party_source_combo.count() == 0:
            self.party_source_combo.addItem("当前向导暂无已填写姓名的当事人", None)

        for _key, kind, label in side_defs:
            self.party_target_combo.addItem(
                f"新增{label}卡片并填入",
                {"mode": "append", "kind": kind},
            )

    def _refresh_party_list(self):
        self.party_list.clear()
        for entry in self._store.parties:
            kind_text = "单位" if entry["record"]["is_company"] else "个人"
            item = QListWidgetItem(f"{entry['label']}（{kind_text} · {entry['record']['name']}）")
            item.setData(Qt.ItemDataRole.UserRole, entry["id"])
            self.party_list.addItem(item)
        if self.party_list.count() > 0:
            self.party_list.setCurrentRow(0)
        self._update_party_detail(self.party_list.currentRow())

    def _refresh_agent_list(self):
        self.agent_list.clear()
        for entry in self._store.agents:
            role = entry["record"]["type"] or "未指定类型"
            item = QListWidgetItem(f"{entry['label']}（{role} · {entry['record']['name']}）")
            item.setData(Qt.ItemDataRole.UserRole, entry["id"])
            self.agent_list.addItem(item)
        if self.agent_list.count() > 0:
            self.agent_list.setCurrentRow(0)
        self._update_agent_detail(self.agent_list.currentRow())

    def _refresh_court_list(self):
        self.court_list.clear()
        for entry in self._store.courts:
            item = QListWidgetItem(entry["name"])
            item.setData(Qt.ItemDataRole.UserRole, entry["id"])
            self.court_list.addItem(item)
        if self.court_list.count() > 0:
            self.court_list.setCurrentRow(0)

    def _prefill_court_input(self):
        if self.court_input.text().strip():
            return
        case_type = self._wizard.field("case_type")
        if is_supported_case_type(case_type):
            court_name = claim_page(self._wizard, case_type).court_name.text().strip()
            if court_name:
                self.court_input.setText(court_name)

    def _update_party_detail(self, row: int):
        if 0 <= row < len(self._store.parties):
            entry = self._store.parties[row]
            self.party_detail_label.setText(
                f"档案别名：{entry['label']}\n{_format_party_summary(entry['record'])}"
            )
        else:
            self.party_detail_label.setText("暂无已保存的常用当事人。")
        self._update_action_states()

    def _update_agent_detail(self, row: int):
        if 0 <= row < len(self._store.agents):
            entry = self._store.agents[row]
            self.agent_detail_label.setText(
                f"档案别名：{entry['label']}\n{_format_agent_summary(entry['record'])}"
            )
        else:
            self.agent_detail_label.setText("暂无已保存的常用委托代理人。")
        self._update_action_states()

    def _update_action_states(self):
        locked = self._load_corrupted
        has_party_source = self.party_source_combo.currentData() is not None
        has_party_sel = 0 <= self.party_list.currentRow() < len(self._store.parties)
        has_agent_sel = 0 <= self.agent_list.currentRow() < len(self._store.agents)
        has_court_sel = 0 <= self.court_list.currentRow() < len(self._store.courts)

        self.save_party_btn.setEnabled((not locked) and has_party_source)
        self.apply_party_btn.setEnabled((not locked) and has_party_sel)
        self.delete_party_btn.setEnabled((not locked) and has_party_sel)

        self.save_agent_btn.setEnabled(not locked)
        self.apply_agent_btn.setEnabled((not locked) and has_agent_sel)
        self.delete_agent_btn.setEnabled((not locked) and has_agent_sel)

        self.save_court_btn.setEnabled(not locked)
        self.apply_court_btn.setEnabled((not locked) and has_court_sel)
        self.delete_court_btn.setEnabled((not locked) and has_court_sel)

    # ------------------------------------------------------------------ #
    # Actions (callable cleanly from UI and automated tests)
    # ------------------------------------------------------------------ #

    def save_selected_party(self, *, notify: bool = False) -> bool:
        """Save the currently chosen wizard party card into encrypted storage."""
        if self._load_corrupted:
            return False
        payload = self.party_source_combo.currentData()
        if not payload:
            msg = "请先在“当事人”步骤填写至少一名当事人的姓名或名称。"
            self._set_status(msg, INFO_LABEL)
            if notify:
                dialogs.information(self, self.TITLE, msg)
            return False
        try:
            updated = add_party_profile(
                self._store,
                payload["record"],
                label=self.party_label_edit.text(),
            )
        except DraftError as exc:
            self._set_status(str(exc), ERROR_LABEL)
            if notify:
                dialogs.warning(self, self.TITLE, str(exc))
            return False
        if not self._persist_store(updated):
            return False
        self.party_label_edit.clear()
        self._refresh_party_list()
        self.party_list.setCurrentRow(len(self._store.parties) - 1)
        msg = "已加密保存至本机常用当事人档案。"
        self._set_status(msg, SUCCESS_LABEL)
        if notify:
            dialogs.information(self, self.TITLE, msg)
        return True

    def _confirm_party_replacement(self, kind, index, current):
        populated = any(v for k, v in current.items() if k != "service_address_source")
        populated |= current["service_address_source"] != "unconfirmed"
        message = "替换将覆盖此卡片中的当事人信息。"
        if kind == 1:
            loan = self._wizard.loan_claim_page.get_guarantor_rows(for_draft=True)
            rental = self._wizard.rental_claim_page.get_obligation_rows(for_draft=True)
            populated |= any(loan[index].values()) or any(rental[index].values())
            populated |= self._wizard.export_page.has_preservation_input()
            message += "该被告关联的保证人、租赁义务和保全选择将移除。"
        elif kind == 0:
            populated |= self._wizard.child_support_claim_page.rep_confirmed.isChecked()
            message += "涉及法定代理人的，请重新确认代理资格。"
        return not populated or dialogs.confirm(
            self, "替换当事人", message + "是否继续？", positive="确认替换",
        )

    def apply_selected_party(self, *, notify: bool = False) -> bool:
        """Apply the selected party profile into the chosen wizard party card."""
        row = self.party_list.currentRow()
        if not (0 <= row < len(self._store.parties)):
            return False
        target = self.party_target_combo.currentData()
        if not target:
            return False

        record = self._store.parties[row]["record"]
        party_page = self._wizard.party_page
        kind = target.get("kind")
        mode = target.get("mode")
        index = target.get("index")
        if type(kind) is not int or kind not in (0, 1, 2) or mode not in ("append", "replace"):
            return False
        cards = party_page.party_widgets(kind)
        # The combo's display index is never an identity. Verify the stable
        # ID selected when the dialog populated its target list, before any
        # overwrite, association invalidation or creation of a new card.
        target_id = self.party_target_combo.currentData(_PARTY_TARGET_ID_ROLE)
        default_target = (
            not party_page.is_initialized and kind in (0, 1)
            and not cards and index == 0 and target_id is None
        )
        try:
            if mode == "replace" and not default_target:
                if (type(index) is not int or not 0 <= index < len(cards)
                        or target_id != cards[index]["party_id"]):
                    raise DraftValidationError("所选当事人卡片已变化，请重新选择填入目标；原有内容未更改。")
                validate_party_record_for_ui(record, cards[index])
            else:
                validate_party_record_for_ui(record)
        except DraftError as exc:
            self._set_status(str(exc), ERROR_LABEL)
            if notify:
                dialogs.warning(self, self.TITLE, str(exc))
            return False

        if not party_page.is_initialized:
            party_page.initializePage()

        cards = party_page.party_widgets(kind)
        if mode == "append":
            if len(cards) >= MAX_PARTIES_PER_SIDE:
                msg = f"该侧当事人数量已达到上限（最多 {MAX_PARTIES_PER_SIDE} 名）。"
                self._set_status(msg, ERROR_LABEL)
                if notify:
                    dialogs.warning(self, self.TITLE, msg)
                return False
            party_page.add_party_ui(kind)
            widget = party_page.party_widgets(kind)[-1]
        else:
            if not (0 <= index < len(cards)):
                return False
            widget = cards[index]
            side = ("plaintiffs", "defendants", "third_parties")[kind]
            current = party_page.get_party_data()[side][index]
            if current != record:
                if not self._confirm_party_replacement(kind, index, current):
                    return False
                # Recheck after the modal; the prior identity and visible
                # record must still be the one the user approved replacing.
                if (index >= len(cards) or cards[index] is not widget
                        or party_page.get_party_data()[side][index] != current
                        or (target_id is not None and widget["party_id"] != target_id)):
                    self._set_status("当事人卡片已变化，请重新选择填入目标。", ERROR_LABEL)
                    return False
                # An explicit replacement must not inherit old obligations.
                widget["party_id"] = new_party_id()
                if kind == 0:
                    party_page.plaintiffMembershipChanged.emit()
                elif kind == 1:
                    self._wizard.loan_claim_page.sync_guarantor_rows()
        fill_party_card(widget, record)
        party_page._renumber_parties()
        party_page._rebuild_party_tab_order()
        party_page._refresh_validation_message()
        if kind == 1:
            party_page.defendantsChanged.emit()

        self._refresh_party_sources_and_targets()
        msg = f"已将常用当事人“{self._store.parties[row]['label']}”填入当前向导。"
        self._set_status(msg, SUCCESS_LABEL)
        if notify:
            dialogs.information(self, self.TITLE, msg)
        return True

    def save_current_agent(self, *, notify: bool = False) -> bool:
        """Save the current wizard litigation agent into encrypted storage."""
        if self._load_corrupted:
            return False
        agent = self._wizard.party_page.get_agent_data()
        if agent is None or not (agent.get("name") or "").strip():
            msg = "请先在“当事人”页面点击“添加代理人”并填写代理人姓名后再存入。"
            self._set_status(msg, INFO_LABEL)
            if notify:
                dialogs.information(self, self.TITLE, msg)
            return False
        try:
            updated = add_agent_profile(
                self._store,
                agent,
                label=self.agent_label_edit.text(),
            )
        except DraftError as exc:
            self._set_status(str(exc), ERROR_LABEL)
            if notify:
                dialogs.warning(self, self.TITLE, str(exc))
            return False
        if not self._persist_store(updated):
            return False
        self.agent_label_edit.clear()
        self._refresh_agent_list()
        self.agent_list.setCurrentRow(len(self._store.agents) - 1)
        msg = "已加密保存至本机常用委托代理人档案。"
        self._set_status(msg, SUCCESS_LABEL)
        if notify:
            dialogs.information(self, self.TITLE, msg)
        return True

    def apply_selected_agent(self, *, notify: bool = False) -> bool:
        """Apply the selected litigation agent profile into the wizard."""
        row = self.agent_list.currentRow()
        if not (0 <= row < len(self._store.agents)):
            return False
        party_page = self._wizard.party_page
        entry = self._store.agents[row]
        try:
            validate_agent_record_for_ui(party_page, entry["record"])
        except DraftError as exc:
            self._set_status(str(exc), ERROR_LABEL)
            if notify:
                dialogs.warning(self, self.TITLE, str(exc))
            return False
        if not party_page.is_initialized:
            party_page.initializePage()
        party_page.set_agent_data(entry["record"])
        party_page._refresh_validation_message()
        msg = f"已将常用委托代理人“{entry['label']}”填入当前向导。"
        self._set_status(msg, SUCCESS_LABEL)
        if notify:
            dialogs.information(self, self.TITLE, msg)
        return True

    def save_court_text(self, *, notify: bool = False) -> bool:
        """Save the court name entered in the court input box."""
        if self._load_corrupted:
            return False
        text = self.court_input.text().strip()
        if not text:
            msg = "请输入需要保存的法院全称。"
            self._set_status(msg, INFO_LABEL)
            if notify:
                dialogs.information(self, self.TITLE, msg)
            return False
        try:
            updated = add_court_profile(self._store, text)
        except DraftError as exc:
            self._set_status(str(exc), ERROR_LABEL)
            if notify:
                dialogs.warning(self, self.TITLE, str(exc))
            return False
        if not self._persist_store(updated):
            return False
        self.court_input.clear()
        self._refresh_court_list()
        self.court_list.setCurrentRow(len(self._store.courts) - 1)
        msg = f"已将“{text}”加密保存为常用法院。"
        self._set_status(msg, SUCCESS_LABEL)
        if notify:
            dialogs.information(self, self.TITLE, msg)
        return True

    def apply_selected_court(self, *, notify: bool = False) -> bool:
        """Fill the active claim page's ``court_name`` from the selected court."""
        row = self.court_list.currentRow()
        if not (0 <= row < len(self._store.courts)):
            return False
        case_type = self._wizard.field("case_type")
        if not is_supported_case_type(case_type):
            msg = "请先选择案由，再将常用法院填入对应案情页。"
            self._set_status(msg, INFO_LABEL)
            if notify:
                dialogs.information(self, self.TITLE, msg)
            return False
        court_name = self._store.courts[row]["name"]
        widget = claim_page(self._wizard, case_type).court_name
        try:
            validate_widget_text_for_ui(widget, court_name, "受诉法院")
        except DraftError as exc:
            self._set_status(str(exc), ERROR_LABEL)
            if notify:
                dialogs.warning(self, self.TITLE, str(exc))
            return False
        widget.setText(court_name)
        msg = f"已将“{court_name}”填入当前案情页受诉法院。"
        self._set_status(msg, SUCCESS_LABEL)
        if notify:
            dialogs.information(self, self.TITLE, msg)
        return True

    def _remove_selected_entry(self, category: str, list_widget: QListWidget, entries: tuple, kind_label: str) -> bool:
        row = list_widget.currentRow()
        if not (0 <= row < len(entries)):
            return False
        confirmed = dialogs.confirm(
            self,
            "删除常用档案",
            f"确定从本机删除选中的{kind_label}档案吗？",
            positive="删除",
            destructive=True,
        )
        if not confirmed:
            return False
        updated = remove_profile(self._store, category, entries[row]["id"])
        if not self._persist_store(updated):
            return False
        self._refresh_all_views()
        self._set_status(f"已删除选中的{kind_label}档案。", INFO_LABEL)
        return True

    def _on_delete_party_clicked(self):
        self._remove_selected_entry("parties", self.party_list, self._store.parties, "常用当事人")

    def _on_delete_agent_clicked(self):
        self._remove_selected_entry("agents", self.agent_list, self._store.agents, "常用委托代理人")

    def _on_delete_court_clicked(self):
        self._remove_selected_entry("courts", self.court_list, self._store.courts, "常用法院")

    def delete_all_confirmed(self, *, notify: bool = False) -> bool:
        """Delete the entire local encrypted profile file without prompting."""
        try:
            delete_all_profiles(self._path)
        except DraftError as exc:
            self._set_status(f"删除全部档案失败：{exc}", ERROR_LABEL)
            if notify:
                dialogs.warning(self, self.TITLE, str(exc))
            return False
        self._store = ProfileStore.empty()
        self._load_corrupted = False
        self._refresh_all_views()
        msg = "已删除本机全部常用档案。"
        self._set_status(msg, INFO_LABEL)
        if notify:
            dialogs.information(self, self.TITLE, msg)
        return True

    def _on_delete_all_clicked(self):
        confirmed = dialogs.confirm(
            self,
            "删除全部常用档案",
            "确定永久删除本机保存的所有常用当事人、委托代理人和常用法院档案吗？",
            positive="删除全部",
            destructive=True,
            informative="该操作会直接删除本地加密档案文件，且不可撤销；正在填写中的向导内容不会被清空。",
        )
        if not confirmed:
            return
        self.delete_all_confirmed(notify=True)
