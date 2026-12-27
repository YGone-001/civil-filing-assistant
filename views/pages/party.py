# File: views/pages/party.py
# Purpose: Dynamic plaintiff/defendant management page.
# Encoding: UTF-8
"""Dynamic party cards (add/delete/renumber, person/company toggle,
progressive validation and accessible naming) backing the party page."""

import re
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QRegularExpressionValidator
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)
from drafts.party_links import new_party_id
from drafts.schema import MAX_PARTIES_PER_SIDE, PARTY_TEXT_LIMITS, _AGENT_TEXT_LIMITS
from models.case_model import (
    AGENT_TYPES,
    AGENT_AUTHORITY_LIMIT,
    OPTIONAL_PARTY_FIELDS,
    SERVICE_ADDRESS_SOURCE_LABELS,
    SERVICE_ADDRESS_SOURCES,
)
from models.validation import DateStatus, parse_full_date
from views import dialogs
from views.draft_io import PARTY_CREDIT_CODE_INPUT_LIMIT
from views.theme import (
    DANGER_BUTTON,
    ERROR_LABEL,
    INLINE_LINK_BTN,
    PARTY_CARD,
    PARTY_COLLAPSE_BTN,
    PARTY_SUBDIVIDER,
    PARTY_SUMMARY_LABEL,
    REMINDER_LABEL,
    SECONDARY_BUTTON,
    SECTION_LABEL,
    SEGMENT_BUTTON,
    SEGMENT_CONTAINER,
    SPACING_LG,
    SPACING_MD,
)
from views.widgets import DateLineEdit, _repolish, content_column, configure_lossless_input
from views.pages.base import _TitledPage
from views.pages.common import (
    _PHONE_INPUT_PATTERN,
    _apply_field_width_tier,
    _dedup_messages,
    _set_label_field_accessibility,
    _set_status,
    required_label,
)

#: Ethnicity options for the natural-person party cards (56 recognised groups
#: plus a free-text "其他" companion), mirroring the historical generator.
ETHNICITY_OTHER = "其他"
ETHNICITY_OPTIONS = (
    "汉", "蒙古", "回", "藏", "维吾尔", "苗", "彝", "壮", "布依", "朝鲜",
    "满", "侗", "瑶", "白", "土家", "哈尼", "哈萨克", "傣", "黎", "傈僳",
    "佤", "畲", "高山", "拉祜", "水", "东乡", "纳西", "景颇", "柯尔克孜",
    "土", "达斡尔", "仫佬", "羌", "布朗", "撒拉", "毛南", "仡佬", "锡伯",
    "阿昌", "普米", "塔吉克", "怒", "乌孜别克", "俄罗斯", "鄂温克", "德昂",
    "保安", "裕固", "京", "塔塔尔", "独龙", "鄂伦春", "赫哲", "门巴",
    "珞巴", "基诺", ETHNICITY_OTHER,
)

class PartyPage(_TitledPage):
    defendantsChanged = Signal()
    plaintiffMembershipChanged = Signal()
    ROLE_LABELS = ("原告", "被告", "第三人")

    def __init__(self):
        super().__init__()
        self.set_page_title("填写当事人信息")

        main_layout = QVBoxLayout()

        # Live validation / guidance message for the party list.
        self.msg_label = QLabel("")
        self.msg_label.setTextFormat(Qt.TextFormat.PlainText)
        self.msg_label.setObjectName(ERROR_LABEL)
        self.msg_label.setWordWrap(True)
        self.msg_label.setVisible(False)
        # Role navigation remains visible while individual cards scroll.
        role_row = QHBoxLayout()
        self.role_buttons = []
        self._reveal_serial = 0
        for index, role in enumerate(self.ROLE_LABELS):
            button = QPushButton(role)
            button.setObjectName(SECONDARY_BUTTON)
            button.clicked.connect(lambda _checked=False, i=index: self.jump_to_role(i))
            role_row.addWidget(button, 1)
            self.role_buttons.append(button)
        self.error_jump_btn = QPushButton("定位必填缺项")
        self.error_jump_btn.setObjectName(SECONDARY_BUTTON)
        self.error_jump_btn.setAccessibleDescription("展开并聚焦首个未填写的必填姓名或名称")
        self.error_jump_btn.clicked.connect(self.focus_first_invalid)
        self.error_jump_btn.hide()
        role_row.addWidget(self.error_jump_btn)
        main_layout.addLayout(role_row)

        # Setup Scroll Area for dynamic lists
        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll_widget = QWidget()
        self.scroll_layout = QVBoxLayout(self.scroll_widget)
        # Full validation detail scrolls with the form instead of taking the
        # entire viewport when many cards have missing names.
        self.scroll_layout.addWidget(self.msg_label)

        # Containers for dynamic fields
        self.plaintiff_widgets = []
        self.defendant_widgets = []
        self.third_party_widgets = []

        # Store credit_code_edit and legal_rep_edit as instance variables
        self.credit_code_edit = None
        self.legal_rep_edit = None

        # Store current case type
        self.current_case_type = None

        # Flag to prevent multiple initialization
        self.is_initialized = False

        # Progressive validation: nothing is flagged until the user interacts
        # (leaves a field or clicks Next); reset on each fresh entry.
        self._touched = False

        # Plaintiff section heading + quick profile shortcut
        plaintiff_header = QHBoxLayout()
        plaintiff_header.setContentsMargins(0, 0, 0, 0)
        self.plaintiff_section_label = QLabel("原告")
        self.plaintiff_section_label.setObjectName(SECTION_LABEL)
        plaintiff_header.addWidget(self.plaintiff_section_label)
        plaintiff_header.addStretch(1)
        self.plaintiff_profile_btn = QPushButton("从常用档案填入…")
        self.plaintiff_profile_btn.setObjectName(INLINE_LINK_BTN)
        self.plaintiff_profile_btn.setAccessibleName("从常用档案填入原告")
        self.plaintiff_profile_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.plaintiff_profile_btn.clicked.connect(
            lambda: self._open_profiles_dialog(initial_tab="party", target_side="plaintiff")
        )
        plaintiff_header.addWidget(self.plaintiff_profile_btn)
        self.scroll_layout.addLayout(plaintiff_header)

        # Add Plaintiff Button (kept to its content width instead of stretching
        # full width, so it reads as an inline action rather than a panel).
        self.add_p_btn = QPushButton("添加原告")
        self.add_p_btn.setObjectName(SECONDARY_BUTTON)
        self.add_p_btn.setAccessibleName("添加原告")
        self.add_p_btn.setAccessibleDescription("添加一名原告当事人卡片")
        self.add_p_btn.clicked.connect(lambda: self.add_party_ui(0))
        self._add_p_row = self._button_row(self.add_p_btn)
        self.scroll_layout.addWidget(self._add_p_row)

        # Defendant section heading + quick profile shortcut
        defendant_header = QHBoxLayout()
        defendant_header.setContentsMargins(0, 0, 0, 0)
        self.defendant_section_label = QLabel("被告")
        self.defendant_section_label.setObjectName(SECTION_LABEL)
        defendant_header.addWidget(self.defendant_section_label)
        defendant_header.addStretch(1)
        self.defendant_profile_btn = QPushButton("从常用档案填入…")
        self.defendant_profile_btn.setObjectName(INLINE_LINK_BTN)
        self.defendant_profile_btn.setAccessibleName("从常用档案填入被告")
        self.defendant_profile_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.defendant_profile_btn.clicked.connect(
            lambda: self._open_profiles_dialog(initial_tab="party", target_side="defendant")
        )
        defendant_header.addWidget(self.defendant_profile_btn)
        self.scroll_layout.addLayout(defendant_header)

        # Add Defendant Button
        self.add_d_btn = QPushButton("添加被告")
        self.add_d_btn.setObjectName(SECONDARY_BUTTON)
        self.add_d_btn.setAccessibleName("添加被告")
        self.add_d_btn.setAccessibleDescription("添加一名被告当事人卡片")
        self.add_d_btn.clicked.connect(lambda: self.add_party_ui(1))
        self._add_d_row = self._button_row(self.add_d_btn)
        self.scroll_layout.addWidget(self._add_d_row)

        third_party_label = QLabel("第三人（可选，用于民事起诉状和送达地址确认书）")
        self.third_party_section_label = third_party_label
        third_party_label.setObjectName(SECTION_LABEL)
        third_party_label.setWordWrap(True)
        self.scroll_layout.addWidget(third_party_label)
        self.add_third_btn = QPushButton("添加第三人")
        self.add_third_btn.setObjectName(SECONDARY_BUTTON)
        self.add_third_btn.setAccessibleDescription("填写拟申请法院追加参加诉讼的第三人")
        self.add_third_btn.setToolTip("拟申请法院追加参加诉讼的第三人")
        self.add_third_btn.clicked.connect(lambda: self.add_party_ui(2))
        self._add_third_row = self._button_row(self.add_third_btn)
        self.scroll_layout.addWidget(self._add_third_row)
        for kind in range(3):
            self._sync_party_add_button(kind)

        self._build_agent_section()

        self.scroll_layout.addStretch()
        self.scroll_area.setWidget(self.scroll_widget)
        main_layout.addWidget(self.scroll_area)

        self.setLayout(content_column(main_layout))
        self._refresh_role_navigation()

    def _refresh_role_navigation(self):
        for index, (role, button) in enumerate(zip(self.ROLE_LABELS, self.role_buttons)):
            cards = self.party_widgets(index)
            named = sum(bool(card["name"].text().strip()) for card in cards)
            if not cards:
                status = "可选" if index == 2 else "需添加"
            else:
                # Show precisely what this count measures. Other review and
                # legal requirements are checked by the existing case pages.
                status = f"姓名/名称 {named}/{len(cards)}"
            caption = f"{role} {len(cards)}人  ·  {status}"
            button.setText(caption)
            button.setAccessibleName(f"跳转到{caption}")
            button.setAccessibleDescription("定位此类当事人卡片")

    def jump_to_role(self, party_type):
        """Scroll the requested role heading into view and focus its first card."""
        headings = (self.plaintiff_section_label, self.defendant_section_label,
                    self.third_party_section_label)
        cards = self.party_widgets(party_type)
        if cards:
            first = cards[0]
            target = first["collapse_btn"] if first["collapsed"] else first["name"]
        else:
            target = (self.add_p_btn, self.add_d_btn, self.add_third_btn)[party_type]
        heading = headings[party_type]
        self._reveal_serial += 1
        serial = self._reveal_serial
        target.setFocus()
        def reveal():
            if serial == self._reveal_serial:
                y = heading.mapTo(self.scroll_widget, heading.rect().topLeft()).y()
                self.scroll_area.verticalScrollBar().setValue(y)
        self.scroll_layout.activate()
        reveal()
        QTimer.singleShot(0, self, reveal)

    def _open_profiles_dialog(self, initial_tab=None, target_side=None):
        """Open the shared DPAPI profile manager from the party page."""
        wizard = self.wizard()
        if wizard is not None and hasattr(wizard, "_show_profiles"):
            wizard._show_profiles(initial_tab=initial_tab, target_side=target_side)

    def initializePage(self):
        """Create the first cards once; later visits keep every entered party.

        Parties do not depend on the case category, so switching the category
        and coming back must never discard them. Only the property-specific
        defendant address hint follows the current category.
        """
        case_type = self.field("case_type")
        self.current_case_type = case_type
        self._update_case_hints()

        if self.is_initialized:
            return
        self.is_initialized = True

        # Fresh entry: hide any previously shown errors until interaction.
        self._touched = False

        # Initialize with at least 1 plaintiff and 1 defendant
        self.add_party_ui(0)
        self.add_party_ui(1)
        self._rebuild_party_tab_order()

    def _update_case_hints(self):
        """Show the moved-defendant address hint only for property cases."""
        show = self.current_case_type == "property"
        for widget in self.defendant_widgets:
            widget["addr_hint"].setVisible(show)

    def _build_agent_section(self):
        """Build the optional litigation-agent section below the party lists.

        The section stays hidden until the user asks for it; ``get_agent_data``
        reports ``None`` while it is closed so a never-opened section is
        indistinguishable from "no agent" in the draft payload.
        """
        agent_header = QHBoxLayout()
        agent_header.setContentsMargins(0, 0, 0, 0)
        self.agent_section_label = QLabel("诉讼代理人（可选）")
        self.agent_section_label.setObjectName(SECTION_LABEL)
        agent_header.addWidget(self.agent_section_label)
        agent_header.addStretch(1)
        self.agent_profile_btn = QPushButton("从常用档案填入…")
        self.agent_profile_btn.setObjectName(INLINE_LINK_BTN)
        self.agent_profile_btn.setAccessibleName("从常用档案填入诉讼代理人")
        self.agent_profile_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.agent_profile_btn.clicked.connect(
            lambda: self._open_profiles_dialog(initial_tab="agent")
        )
        agent_header.addWidget(self.agent_profile_btn)
        self.scroll_layout.addLayout(agent_header)

        self.agent_toggle_btn = QPushButton("添加代理人")
        self.agent_toggle_btn.setObjectName(SECONDARY_BUTTON)
        self.agent_toggle_btn.setAccessibleName("添加代理人")
        self.agent_toggle_btn.setAccessibleDescription("添加或移除诉讼代理人信息")
        self.agent_toggle_btn.clicked.connect(self._toggle_agent_section)
        self._agent_toggle_row = self._button_row(self.agent_toggle_btn)
        self.scroll_layout.addWidget(self._agent_toggle_row)

        self.agent_frame = QGroupBox("诉讼代理人")
        agent_grid = QGridLayout(self.agent_frame)
        agent_grid.setHorizontalSpacing(SPACING_LG)
        agent_grid.setVerticalSpacing(SPACING_MD)
        agent_grid.setColumnStretch(1, 1)
        agent_grid.setColumnStretch(3, 1)

        agent_name_label = QLabel("姓名:")
        self.agent_type_label = QLabel("代理类型:")
        self.agent_org_label = QLabel("所在单位/律师事务所:")
        agent_phone_label = QLabel("电话:")
        agent_authority_label = QLabel("代理权限:")
        for label in (agent_name_label, self.agent_type_label,
                      self.agent_org_label, agent_phone_label, agent_authority_label):
            label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        self.agent_name_edit = QLineEdit()
        self.agent_type_combo = QComboBox()
        self.agent_type_combo.addItem("")
        for role in AGENT_TYPES:
            self.agent_type_combo.addItem(role)
        self.agent_org_edit = QLineEdit()
        self.agent_phone_edit = QLineEdit()
        self.agent_phone_edit.setValidator(QRegularExpressionValidator(_PHONE_INPUT_PATTERN))
        self.agent_authority_edit = QLineEdit()
        configure_lossless_input(self.agent_authority_edit, AGENT_AUTHORITY_LIMIT)
        self.agent_authority_edit.setPlaceholderText("按委托文件填写，可留空")

        agent_grid.addWidget(agent_name_label, 0, 0)
        agent_grid.addWidget(self.agent_name_edit, 0, 1)
        agent_grid.addWidget(self.agent_type_label, 0, 2)
        agent_grid.addWidget(self.agent_type_combo, 0, 3)
        agent_grid.addWidget(self.agent_org_label, 1, 0)
        agent_grid.addWidget(self.agent_org_edit, 1, 1)
        agent_grid.addWidget(agent_phone_label, 1, 2)
        agent_grid.addWidget(self.agent_phone_edit, 1, 3)
        agent_grid.addWidget(agent_authority_label, 2, 0)
        agent_grid.addWidget(self.agent_authority_edit, 2, 1, 1, 3)

        self.agent_frame.setVisible(False)
        self.scroll_layout.addWidget(self.agent_frame)

        for edit in (self.agent_name_edit, self.agent_org_edit, self.agent_phone_edit):
            edit.textChanged.connect(lambda _text: self._refresh_validation_message())

        # Explicit open/closed state: ``isVisible()`` also reports False while
        # the page itself is not yet on screen, so it cannot carry this state.
        self._agent_section_open = False
        self._agent_widgets = {
            "name": self.agent_name_edit,
            "type": self.agent_type_combo,
            "org": self.agent_org_edit,
            "phone": self.agent_phone_edit,
            "authority": self.agent_authority_edit,
        }
        for key, field in self._agent_widgets.items():
            if isinstance(field, QLineEdit):
                configure_lossless_input(field, _AGENT_TEXT_LIMITS[key])
        self._agent_name_fields = [
            (agent_name_label, self.agent_name_edit),
            (self.agent_type_label, self.agent_type_combo),
            (self.agent_org_label, self.agent_org_edit),
            (agent_phone_label, self.agent_phone_edit),
            (agent_authority_label, self.agent_authority_edit),
        ]
        self._apply_field_names(self._agent_name_fields, "诉讼代理人")

    def _toggle_agent_section(self):
        """Open or close the agent section; closing also clears its fields."""
        if self._agent_section_open and any(self.get_agent_data().values()):
            if not dialogs.confirm(
                self, "移除代理人", "移除后将清空本案中已填写的代理人信息。是否继续？",
                positive="确认移除",
            ):
                return
        self._agent_section_open = not self._agent_section_open
        self.agent_frame.setVisible(self._agent_section_open)
        self.agent_toggle_btn.setText("移除代理人" if self._agent_section_open else "添加代理人")
        self.agent_toggle_btn.setAccessibleName(self.agent_toggle_btn.text())
        if not self._agent_section_open:
            self.agent_name_edit.clear()
            self.agent_type_combo.setCurrentIndex(0)
            self.agent_org_edit.clear()
            self.agent_phone_edit.clear()
            self.agent_authority_edit.clear()
        self._rebuild_party_tab_order()
        self._refresh_validation_message()

    def get_agent_data(self):
        """Return the agent record, or ``None`` while the section is closed."""
        if not self._agent_section_open:
            return None

        def combo_text(combo):
            return (combo.currentText() or "").strip()

        return {
            "name": self._widget_text(self.agent_name_edit).strip(),
            "type": combo_text(self.agent_type_combo),
            "org": self._widget_text(self.agent_org_edit).strip(),
            "phone": self._widget_text(self.agent_phone_edit).strip(),
            "authority": self.agent_authority_edit.text().strip(),
        }

    def set_agent_data(self, data):
        """Fill the agent section from a draft record and open it."""
        self.agent_name_edit.setText((data.get("name") or "").strip())
        role = (data.get("type") or "").strip()
        index = self.agent_type_combo.findText(role)
        self.agent_type_combo.setCurrentIndex(index if index >= 0 else 0)
        self.agent_org_edit.setText((data.get("org") or "").strip())
        self.agent_phone_edit.setText((data.get("phone") or "").strip())
        self.agent_authority_edit.setText((data.get("authority") or "").strip())
        if not self._agent_section_open:
            self._toggle_agent_section()

    @staticmethod
    def _button_row(button):
        """Wrap *button* in a left-aligned row so it keeps its content width."""
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(button)
        layout.addStretch(1)
        return row

    @staticmethod
    def _apply_field_names(name_fields, prefix):
        """(Re)apply numbered accessible names to a card's labelled inputs."""
        for label, field in name_fields:
            _set_label_field_accessibility(label, field, prefix)

    def party_widgets(self, party_type):
        return (self.plaintiff_widgets, self.defendant_widgets, self.third_party_widgets)[party_type]

    def _sync_party_add_button(self, party_type):
        button = (self.add_p_btn, self.add_d_btn, self.add_third_btn)[party_type]
        role = self.ROLE_LABELS[party_type]
        full = len(self.party_widgets(party_type)) >= MAX_PARTIES_PER_SIDE
        description = (
            f"{role}已达到草稿保存上限（{MAX_PARTIES_PER_SIDE}名）"
            if full else f"添加一名{role}（最多{MAX_PARTIES_PER_SIDE}名）"
        )
        button.setEnabled(not full)
        button.setText(description if full else f"添加{role}")
        button.setAccessibleName(button.text())
        button.setAccessibleDescription(description)
        button.setToolTip(description)

    def add_party_ui(self, party_type):
        kind = self.ROLE_LABELS[party_type]
        cards = self.party_widgets(party_type)
        if len(cards) >= MAX_PARTIES_PER_SIDE:
            self._sync_party_add_button(party_type)
            return
        number = len(cards) + 1

        group = QGroupBox(f"{kind}{number}")
        # PARTY_CARD gives the card its rounded, primary-accented treatment in
        # the global stylesheet without changing any behaviour.
        group.setObjectName(PARTY_CARD)
        group_layout = QVBoxLayout(group)
        group_layout.setSpacing(SPACING_MD)

        name_edit = QLineEdit()
        id_edit = QLineEdit()
        configure_lossless_input(id_edit, PARTY_TEXT_LIMITS["id_number"])
        addr_edit = QLineEdit()
        phone_edit = QLineEdit()

        # Hidden backing checkbox preserves every existing test & draft contract,
        # while the segmented toggle below gives users an immediate two-state switch.
        is_company_check = QCheckBox("该当事人为单位/企业（非自然人）")
        is_company_check.setChecked(False)
        is_company_check.setVisible(False)

        segment = QWidget()
        segment.setObjectName(SEGMENT_CONTAINER)
        seg_layout = QHBoxLayout(segment)
        seg_layout.setContentsMargins(2, 2, 2, 2)
        seg_layout.setSpacing(2)

        person_btn = QPushButton("自然人")
        person_btn.setObjectName(SEGMENT_BUTTON)
        person_btn.setCheckable(True)
        person_btn.setProperty("segActive", "true")
        person_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        person_btn.setAccessibleName(f"{kind}{number}主体类型：自然人")

        company_btn = QPushButton("单位/企业")
        company_btn.setObjectName(SEGMENT_BUTTON)
        company_btn.setCheckable(True)
        company_btn.setProperty("segActive", "false")
        company_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        company_btn.setAccessibleName(f"{kind}{number}主体类型：单位/企业")

        seg_layout.addWidget(person_btn)
        seg_layout.addWidget(company_btn)
        # Checkable + auto-exclusive turns the active subject type into a real
        # checked state for assistive technology (not just a colour change).
        person_btn.setAutoExclusive(True)
        company_btn.setAutoExclusive(True)
        person_btn.setChecked(True)

        # Company-specific widgets are always created so that a corporate party
        # works for every case type and the extraction code never touches a
        # ``None`` widget. They stay hidden until the toggle is switched.
        credit_code_edit = QLineEdit()
        credit_code_edit.setPlaceholderText("统一社会信用代码")
        configure_lossless_input(credit_code_edit, PARTY_TEXT_LIMITS["credit_code"], utf16_limit=PARTY_CREDIT_CODE_INPUT_LIMIT)
        credit_code_edit.setVisible(False)

        legal_rep_edit = QLineEdit()
        legal_rep_edit.setPlaceholderText("法定代表人姓名")
        legal_rep_edit.setVisible(False)

        collapse_btn = QPushButton("收起")
        collapse_btn.setObjectName(PARTY_COLLAPSE_BTN)
        collapse_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        collapse_btn.setAccessibleName(f"收起或展开{kind}{number}卡片")

        # Per-card delete action, pinned to the card's top-right corner so it is
        # no longer a full-width click target sitting next to the input fields.
        delete_btn = QPushButton("删除")
        delete_btn.setObjectName(DANGER_BUTTON)
        delete_btn.setAccessibleName(f"删除{kind}卡片")

        header = QHBoxLayout()
        header.addWidget(segment)
        header.addWidget(is_company_check)
        header.addStretch(1)
        header.addWidget(collapse_btn)
        header.addWidget(delete_btn)
        group_layout.addLayout(header)

        summary_label = QLabel("")
        summary_label.setTextFormat(Qt.TextFormat.PlainText)
        summary_label.setObjectName(PARTY_SUMMARY_LABEL)
        summary_label.setWordWrap(True)
        summary_label.setVisible(False)
        group_layout.addWidget(summary_label)

        body_widget = QWidget()
        body_layout = QVBoxLayout(body_widget)
        body_layout.setContentsMargins(0, 0, 0, 0)
        body_layout.setSpacing(SPACING_MD)
        group_layout.addWidget(body_widget)

        # Two-column field grid: the identity and contact pairs each share a row
        # so the card stays compact instead of stacking six single-column rows.
        # 姓名/名称 is the one field PartyPage.validate_parties() blocks on, so it
        # is the only one carrying the required marker.
        name_label = required_label("姓名/名称*:")
        id_label = QLabel("证件号码:")
        credit_code_label = QLabel("统一社会信用代码:")
        legal_rep_label = QLabel("法定代表人:")
        addr_label = QLabel("住址/住所地:")
        phone_label = QLabel("电话:")
        gender_label = QLabel("性别:")
        birth_label = QLabel("出生日期:")
        ethnicity_label = QLabel("民族:")
        ethnicity_other_label = QLabel("其他民族:")
        occupation_label = QLabel("职业:")
        source_label = QLabel("送达地址来源:")
        for label in (name_label, id_label, credit_code_label, legal_rep_label,
                      addr_label, phone_label, gender_label, birth_label,
                      ethnicity_label, ethnicity_other_label, occupation_label,
                      source_label):
            label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        grid = QGridLayout()
        grid.setHorizontalSpacing(SPACING_LG)
        grid.setVerticalSpacing(SPACING_MD)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(3, 1)

        # Natural-person detail widgets follow the historical generator's card:
        # they collapse with the rest of the personal fields in company mode.
        gender_combo = QComboBox()
        gender_combo.addItem("")
        gender_combo.addItem("男")
        gender_combo.addItem("女")
        birth_edit = DateLineEdit(restrict_future=True)
        birth_edit.setPlaceholderText("格式 YYYY-MM-DD")
        ethnicity_combo = QComboBox()
        # No personal fact may be inferred from the first entry in a list.
        ethnicity_combo.addItem("")
        for option in ETHNICITY_OPTIONS:
            ethnicity_combo.addItem(option)
        ethnicity_other_edit = QLineEdit()
        ethnicity_other_edit.setPlaceholderText("请输入民族名称")
        occupation_edit = QLineEdit()
        source_combo = QComboBox()
        for value in SERVICE_ADDRESS_SOURCES:
            source_combo.addItem(SERVICE_ADDRESS_SOURCE_LABELS[value], value)
        source_combo.setCurrentIndex(source_combo.findData("unconfirmed"))
        source_combo.setToolTip(
            "选择送达地址的来源；他人提供线索不等于当事人确认。修改地址后需要重新确认来源。"
        )
        addr_edit.textEdited.connect(
            lambda _text: source_combo.setCurrentIndex(source_combo.findData("unconfirmed"))
        )

        # Personal mode: 姓名 | 身份证号, then 住址 | 电话, then the detail rows.
        grid.addWidget(name_label, 0, 0)
        grid.addWidget(name_edit, 0, 1)
        grid.addWidget(id_label, 0, 2)
        grid.addWidget(id_edit, 0, 3)
        grid.addWidget(addr_label, 1, 0)
        grid.addWidget(addr_edit, 1, 1)
        grid.addWidget(phone_label, 1, 2)
        grid.addWidget(phone_edit, 1, 3)
        grid.addWidget(gender_label, 2, 0)
        grid.addWidget(gender_combo, 2, 1)
        grid.addWidget(birth_label, 2, 2)
        grid.addWidget(birth_edit, 2, 3)
        grid.addWidget(ethnicity_label, 3, 0)
        grid.addWidget(ethnicity_combo, 3, 1)
        grid.addWidget(occupation_label, 3, 2)
        grid.addWidget(occupation_edit, 3, 3)
        grid.addWidget(ethnicity_other_label, 4, 0)
        grid.addWidget(ethnicity_other_edit, 4, 1)
        # Company mode adds a row that collapses while every cell is hidden.
        grid.addWidget(credit_code_label, 5, 0)
        grid.addWidget(credit_code_edit, 5, 1)
        grid.addWidget(legal_rep_label, 5, 2)
        grid.addWidget(legal_rep_edit, 5, 3)
        grid.addWidget(source_label, 6, 0)
        grid.addWidget(source_combo, 6, 1)

        body_layout.addLayout(grid)

        optional_toggle_btn = QPushButton("展开补充信息（选填）")
        optional_toggle_btn.setObjectName(INLINE_LINK_BTN)
        optional_toggle_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        optional_toggle_btn.setAccessibleName(f"展开或收起{kind}{number}补充信息")
        grid.addWidget(optional_toggle_btn, 6, 2, 1, 2, alignment=Qt.AlignmentFlag.AlignLeft)

        optional_container = QWidget()
        optional_grid = QGridLayout(optional_container)
        optional_grid.setContentsMargins(0, 4, 0, 0)
        optional_grid.setHorizontalSpacing(SPACING_LG)
        optional_grid.setVerticalSpacing(SPACING_MD)
        optional_grid.setColumnStretch(1, 1)
        optional_grid.setColumnStretch(3, 1)

        optional_edits = {}
        optional_fields = []
        for index, (key, (caption, limit, company_only)) in enumerate(OPTIONAL_PARTY_FIELDS.items()):
            label = QLabel(f"{caption}:")
            label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            edit = QLineEdit()
            configure_lossless_input(edit, limit)
            row, column = index // 2, 2 * (index % 2)
            optional_grid.addWidget(label, row, column)
            optional_grid.addWidget(edit, row, column + 1)
            optional_edits[key] = edit
            optional_fields.append((label, edit, company_only))

        optional_container.setVisible(False)
        body_layout.addWidget(optional_container)

        phone_validator = QRegularExpressionValidator(_PHONE_INPUT_PATTERN)
        phone_edit.setValidator(phone_validator)

        # Format-driven inputs keep a short width so a row of short fields stays
        # visually even instead of stretching every input to the card edge.
        for short_field in (phone_edit, birth_edit):
            _apply_field_width_tier(short_field)

        # Defendant cards carry the property-case address hint; its visibility
        # follows the current category so a category switch keeps the card.
        addr_hint = None
        if party_type == 1:
            addr_hint = QLabel("提示：若被告搬家，请填写现居住满一年的地址，以便法院送达。")
            addr_hint.setObjectName(REMINDER_LABEL)
            addr_hint.setWordWrap(True)
            addr_hint.setVisible(self.field("case_type") == "property")
            body_layout.addWidget(addr_hint)

        # 个人/企业 toggle. Toggling swaps the personal ID field for the company
        # credit-code / legal-representative fields; each caption travels with
        # its field so no dangling identity label is ever left behind. The
        # natural-person detail fields collapse together with the identity row.
        personal_fields = (
            gender_label, gender_combo,
            birth_label, birth_edit,
            ethnicity_label, ethnicity_combo,
            ethnicity_other_label, ethnicity_other_edit,
            occupation_label, occupation_edit,
        )
        is_company_check.toggled.connect(
            lambda checked: self._toggle_company_fields(
                checked,
                id_edit,
                credit_code_edit,
                legal_rep_edit,
                id_label,
                credit_code_label,
                legal_rep_label,
                personal_fields,
                card=widget,
            )
        )
        # The company/natural-person form is case-relevant beyond this page
        # (the labour complaint is an employee-side template), so the change
        # must reach the wizard's page-completeness listeners immediately.
        is_company_check.toggled.connect(lambda *_: self.completeChanged.emit())

        # The free-text companion only matters when the combo says "其他" and
        # the card is in natural-person mode.
        def refresh_ethnicity_other_visibility():
            self._update_ethnicity_other_visibility(widget)

        ethnicity_combo.currentTextChanged.connect(lambda _text: refresh_ethnicity_other_visibility())
        ethnicity_combo.currentTextChanged.connect(lambda _text: self._refresh_validation_message())
        gender_combo.currentTextChanged.connect(lambda _text: self._refresh_validation_message())

        name_fields = [
            (name_label, name_edit),
            (id_label, id_edit),
            (gender_label, gender_combo),
            (birth_label, birth_edit),
            (ethnicity_label, ethnicity_combo),
            (ethnicity_other_label, ethnicity_other_edit),
            (occupation_label, occupation_edit),
            (credit_code_label, credit_code_edit),
            (legal_rep_label, legal_rep_edit),
            (addr_label, addr_edit),
            (phone_label, phone_edit),
            (source_label, source_combo),
        ]
        name_fields.extend((label, edit) for label, edit, _ in optional_fields)

        widget = {
            "party_id": new_party_id(),
            "group": group,
            "body": body_widget,
            "summary_label": summary_label,
            "collapse_btn": collapse_btn,
            "person_btn": person_btn,
            "company_btn": company_btn,
            "name": name_edit,
            "id": id_edit,
            "addr": addr_edit,
            "phone": phone_edit,
            "is_company": is_company_check,
            "credit_code": credit_code_edit,
            "legal_rep": legal_rep_edit,
            "gender": gender_combo,
            "birth": birth_edit,
            "ethnicity": ethnicity_combo,
            "ethnicity_other": ethnicity_other_edit,
            "occupation": occupation_edit,
            "service_address_source": source_combo,
            "id_label": id_label,
            "credit_code_label": credit_code_label,
            "legal_rep_label": legal_rep_label,
            "ethnicity_other_label": ethnicity_other_label,
            "delete_btn": delete_btn,
            "name_fields": name_fields,
            "personal_detail_fields": personal_fields,
            "addr_hint": addr_hint,
            "optional_fields": optional_fields,
            "optional_toggle_btn": optional_toggle_btn,
            "optional_container": optional_container,
            "optional_expanded": False,
            "collapsed": False,
            **optional_edits,
        }
        for widget_key, schema_key in (
            ("name", "name"), ("addr", "address"), ("phone", "phone"),
            ("legal_rep", "legal_representative"), ("birth", "birth_date"),
            ("ethnicity_other", "ethnicity_other"), ("occupation", "occupation"),
        ):
            configure_lossless_input(widget[widget_key], PARTY_TEXT_LIMITS[schema_key])
        person_btn.clicked.connect(lambda _=False, cb=is_company_check: cb.setChecked(False))
        company_btn.clicked.connect(lambda _=False, cb=is_company_check: cb.setChecked(True))
        is_company_check.toggled.connect(
            lambda checked, w=widget: self._sync_party_segment_buttons(w, checked)
        )
        collapse_btn.clicked.connect(lambda _=False, w=widget: self._toggle_party_collapse(w))
        optional_toggle_btn.clicked.connect(
            lambda _=False, w=widget: self._set_optional_expanded(w, not w["optional_expanded"])
        )
        for detail in (gender_combo, ethnicity_combo):
            detail.currentTextChanged.connect(
                lambda value, w=widget: self._set_optional_expanded(w, True)
                if value.strip() and not w["is_company"].isChecked() else None
            )
        for opt_edit in (*optional_edits.values(), birth_edit, ethnicity_other_edit, occupation_edit):
            opt_edit.textChanged.connect(
                lambda text, w=widget: self._set_optional_expanded(w, True)
                if text.strip() and not w["optional_expanded"]
                else None
            )
        name_edit.textChanged.connect(lambda _t, w=widget: self._update_party_summary(w))
        phone_edit.textChanged.connect(lambda _t, w=widget: self._update_party_summary(w))
        is_company_check.toggled.connect(lambda _c, w=widget: self._update_party_summary(w))
        delete_btn.clicked.connect(lambda _=False: self._confirm_remove_party(party_type, widget))

        # Insert the card above its side's add button.
        add_row = (self._add_p_row, self._add_d_row, self._add_third_row)[party_type]
        self.scroll_layout.insertWidget(self.scroll_layout.indexOf(add_row), group)
        cards.append(widget)
        self._sync_party_add_button(party_type)
        if party_type == 0:
            self.plaintiffMembershipChanged.emit()

        # Apply the initial natural-person state to both fields and labels.
        self._toggle_company_fields(
            False,
            id_edit,
            credit_code_edit,
            legal_rep_edit,
            id_label,
            credit_code_label,
            legal_rep_label,
            personal_fields,
            card=widget,
        )
        self._apply_field_names(name_fields, f"{kind}{number}")

        # Keep the live guidance and the wizard "Next" button state in sync, and
        # mark the page as touched when the user leaves a field.
        for w in (name_edit, phone_edit, credit_code_edit, legal_rep_edit,
                  birth_edit, ethnicity_other_edit, occupation_edit):
            w.textChanged.connect(lambda _text: self._refresh_validation_message())
            w.editingFinished.connect(self._on_field_edited)

        self._refresh_validation_message()
        self._rebuild_party_tab_order()
        if party_type == 1:
            name_edit.textChanged.connect(lambda _: self.defendantsChanged.emit())
            self.defendantsChanged.emit()

    @staticmethod
    def _update_ethnicity_other_visibility(widget):
        """Show the free-text ethnicity companion only for "其他" natural persons."""
        show = (
            widget["ethnicity"].currentText() == ETHNICITY_OTHER
            and not widget["is_company"].isChecked()
            and widget["optional_expanded"]
        )
        widget["ethnicity_other"].setVisible(show)
        widget["ethnicity_other_label"].setVisible(show)

    def _toggle_company_fields(
        self,
        checked,
        id_edit,
        credit_code_edit,
        legal_rep_edit,
        id_label,
        credit_code_label,
        legal_rep_label,
        personal_fields=(),
        card=None,
    ):
        if id_edit is not None:
            id_edit.setVisible(not checked)
        if id_label is not None:
            id_label.setVisible(not checked)
        if credit_code_edit is not None:
            credit_code_edit.setVisible(checked)
        if credit_code_label is not None:
            credit_code_label.setVisible(checked)
        if legal_rep_edit is not None:
            legal_rep_edit.setVisible(checked)
        if legal_rep_label is not None:
            legal_rep_label.setVisible(checked)
        for field_widget in personal_fields:
            field_widget.setVisible(not checked and (card is None or card["optional_expanded"]))
        if card is not None:
            for label, field, company_only in card["optional_fields"]:
                label.setVisible(checked == company_only)
                field.setVisible(checked == company_only)
            self._update_ethnicity_other_visibility(card)
        self._refresh_validation_message()

    @staticmethod
    def _sync_party_segment_buttons(widget, is_company):
        person_prop = "false" if is_company else "true"
        company_prop = "true" if is_company else "false"
        for button, prop, active in (
            (widget["person_btn"], person_prop, not is_company),
            (widget["company_btn"], company_prop, bool(is_company)),
        ):
            if button.isChecked() != active:
                button.setChecked(active)
            if button.property("segActive") != prop:
                button.setProperty("segActive", prop)
                _repolish(button)

    @staticmethod
    def _update_party_summary(widget):
        name = widget["name"].text().strip() or "（未填写姓名/名称）"
        kind = "单位/企业" if widget["is_company"].isChecked() else "自然人"
        phone = widget["phone"].text().strip()
        parts = [name, kind]
        if phone:
            parts.append(f"电话 {phone}")
        widget["summary_label"].setText(" · ".join(parts))

    def _toggle_party_collapse(self, widget):
        self._set_party_collapsed(widget, not widget["collapsed"])

    def _set_party_collapsed(self, widget, collapsed):
        collapsed = bool(collapsed)
        widget["collapsed"] = collapsed
        self._update_party_summary(widget)
        widget["body"].setVisible(not collapsed)
        widget["summary_label"].setVisible(collapsed)
        widget["collapse_btn"].setText("展开" if collapsed else "收起")

    def _set_optional_expanded(self, widget, expanded):
        expanded = bool(expanded)
        widget["optional_expanded"] = expanded
        widget["optional_container"].setVisible(expanded)
        for field in widget["personal_detail_fields"]:
            field.setVisible(expanded and not widget["is_company"].isChecked())
        self._update_ethnicity_other_visibility(widget)
        widget["optional_toggle_btn"].setText(
            "收起补充信息（选填）" if expanded else "展开补充信息（选填）"
        )

    def _renumber_parties(self):
        """Keep card numbers contiguous after additions/removals."""
        for kind, idx, card in self._iter_parties():
            card["group"].setTitle(f"{kind}{idx}")
            self._apply_field_names(card["name_fields"], f"{kind}{idx}")
            card["person_btn"].setAccessibleName(f"{kind}{idx}主体类型：自然人")
            card["company_btn"].setAccessibleName(f"{kind}{idx}主体类型：单位/企业")
            card["collapse_btn"].setAccessibleName(f"收起或展开{kind}{idx}卡片")
            card["optional_toggle_btn"].setAccessibleName(f"展开或收起{kind}{idx}补充信息")

    def _rebuild_party_tab_order(self):
        """Keep keyboard traversal aligned with the visible party-card order."""
        sequence = [*self.role_buttons, self.error_jump_btn]
        for party_type, add_button in enumerate((self.add_p_btn, self.add_d_btn, self.add_third_btn)):
            for card in self.party_widgets(party_type):
                # Keep the always-visible identity/contact fields contiguous;
                # the explicit expand button gives keyboard users access to
                # optional details before proceeding to the next card.
                fields = [card[key] for key in ("name", "id", "credit_code", "legal_rep",
                                                "addr", "phone", "service_address_source")]
                sequence.extend(fields)
                sequence.extend((
                    card["person_btn"],
                    card["company_btn"],
                    card["collapse_btn"],
                    card["delete_btn"],
                    card["optional_toggle_btn"],
                ))
                sequence.extend(field for _, field in card["name_fields"] if field not in fields)
            sequence.append(add_button)
        sequence.append(self.agent_toggle_btn)
        sequence.extend(self._agent_widgets.values())
        for previous, following in zip(sequence, sequence[1:]):
            QWidget.setTabOrder(previous, following)

    def _confirm_remove_party(self, party_type, widget):
        label = widget["group"].title()
        message = f"删除后将清空{label}卡片中填写的信息。"
        if party_type == 1:
            message += "与该卡片关联的保证人信息、租赁义务和保全对象选择也会移除。"
        if dialogs.confirm(self, "删除当事人", message + "是否继续？", positive="确认删除"):
            self._remove_party(party_type, widget)

    def _remove_party(self, party_type, widget):
        widgets = self.party_widgets(party_type)
        try:
            index = widgets.index(widget)
        except ValueError:
            return
        widgets.pop(index)
        self._sync_party_add_button(party_type)
        if party_type == 0:
            self.plaintiffMembershipChanged.emit()
        widget["group"].deleteLater()
        self._renumber_parties()
        self._rebuild_party_tab_order()
        self._refresh_validation_message()
        if party_type == 1:
            self.defendantsChanged.emit()

    def remove_party_ui(self, party_type, index):
        """Remove the party card at ``index`` (0-based) for tests and scripts."""
        widgets = self.party_widgets(party_type)
        if 0 <= index < len(widgets):
            self._remove_party(party_type, widgets[index])

    @staticmethod
    def _widget_text(widget):
        """Safely read a widget's text, returning ``""`` for missing widgets."""
        return widget.text() if widget is not None else ""

    def _iter_parties(self):
        """Yield ``(kind, index, widgets)`` for every party card."""
        for party_type, kind in enumerate(self.ROLE_LABELS):
            for idx, card in enumerate(self.party_widgets(party_type), 1):
                yield kind, idx, card

    def _has_named_party(self, widgets):
        return any(self._widget_text(w["name"]).strip() for w in widgets)

    def isComplete(self):
        """Require at least one named plaintiff and one named defendant.

        ``validatePage`` additionally blocks an explicitly added empty card,
        preventing the model builder from silently skipping that party.
        """
        return (
            self._has_named_party(self.plaintiff_widgets)
            and self._has_named_party(self.defendant_widgets)
        )

    def validate_parties(self):
        """Return a list of human-readable party-input issues.

        Each empty party card yields exactly one "不能为空" message (no
        side-level duplicate), so the summary is de-duplicated. Softer format
        warnings (phone length or unified social credit code) follow and only
        advise — they never block generation.
        """
        issues = []

        # A side-level message only when a side has no card left at all (e.g.
        # every card was deleted). Otherwise per-card messages below cover it,
        # so a normal blank card never produces a duplicated side-level warning.
        if not self.plaintiff_widgets:
            issues.append("请至少填写一名原告的姓名/名称。")
        if not self.defendant_widgets:
            issues.append("请至少填写一名被告的姓名/名称。")

        for kind, idx, w in self._iter_parties():
            name = self._widget_text(w["name"]).strip()
            if not name:
                issues.append(f"{kind}{idx}的姓名/名称不能为空。")
                continue

            phone = self._widget_text(w["phone"]).strip()
            if phone:
                digits = re.sub(r"\D", "", phone)
                if not 7 <= len(digits) <= 15:
                    issues.append(f"{kind}{idx}“{name}”的电话号码位数可能不正确，建议核对（仅提示，不阻止生成）。")

            if w["is_company"].isChecked():
                code = self._widget_text(w["credit_code"]).strip()
                if code and not re.fullmatch(r"[0-9A-HJ-NPQRTUWXY]{18}", code):
                    issues.append(f"{kind}{idx}“{name}”的统一社会信用代码格式可能不正确，建议核对（仅提示，不阻止生成）。")
                continue

            birth = self._widget_text(w["birth"]).strip()
            if birth and parse_full_date(birth).status in (
                DateStatus.INVALID_FORMAT,
                DateStatus.INVALID_CALENDAR_DATE,
                DateStatus.OUT_OF_SUPPORTED_RANGE,
            ):
                issues.append(f"{kind}{idx}“{name}”的出生日期格式可能不正确，建议按 YYYY-MM-DD 填写（仅提示，不阻止生成）。")

            if w["ethnicity"].currentText() == ETHNICITY_OTHER and not self._widget_text(w["ethnicity_other"]).strip():
                issues.append(f"{kind}{idx}“{name}”选择了“其他”民族但未填写具体名称（仅提示，不阻止生成）。")

        return issues

    def _refresh_validation_message(self):
        # Progressive validation: nothing is shown until the page is touched.
        issues = _dedup_messages(self.validate_parties()) if self._touched else []
        style = REMINDER_LABEL if issues and self.parties_complete() else ERROR_LABEL
        if self.msg_label.objectName() != style:
            self.msg_label.setObjectName(style)
            _repolish(self.msg_label)
        _set_status(self.msg_label, "\n".join(issues))
        self._refresh_role_navigation()
        self.error_jump_btn.setVisible(bool(issues) and not self.parties_complete())
        # Notify the wizard so the "Next" button reflects the current state.
        self.completeChanged.emit()

    def _on_field_edited(self):
        """Mark the page touched when a field loses focus, then refresh errors."""
        self._touched = True
        self._refresh_validation_message()

    def _first_invalid_name_widget(self):
        """Return the first empty name field (the one that blocks the page)."""
        for _, _, w in self._iter_parties():
            if not self._widget_text(w["name"]).strip():
                return w["name"]
        return None

    def _has_missing_party_name(self):
        """Return whether any existing party card lacks its required name."""
        return self._first_invalid_name_widget() is not None

    def parties_complete(self):
        return self.isComplete() and not self._has_missing_party_name()

    def focus_first_invalid(self):
        """Move focus to the first blocking field; return whether it existed."""
        for _kind, _idx, card in self._iter_parties():
            if self._widget_text(card["name"]).strip():
                continue
            # A collapsed card hides its fields; focusing a hidden input leaves
            # keyboard users with an invisible caret and no visible target.
            if card["collapsed"]:
                self._set_party_collapsed(card, False)
            field = card["name"]
            self._reveal_serial += 1
            serial = self._reveal_serial
            field.setFocus()
            def reveal():
                if serial != self._reveal_serial or not any(
                    existing is card for _, _, existing in self._iter_parties()
                ):
                    return
                # Position by the actual field rectangle, rather than Qt's
                # focus-dependent caret target, after the card has expanded.
                # Keep the numbered card header and the missing name together.
                group = card["group"]
                y = group.mapTo(self.scroll_widget, group.rect().topLeft()).y()
                bar = self.scroll_area.verticalScrollBar()
                bar.setValue(y - 4)
            self.scroll_layout.activate()
            reveal()
            QTimer.singleShot(0, self, reveal)
            return True
        # If a required role has no cards, the actionable target is Add.
        for index in (0, 1):
            if not self.party_widgets(index):
                self.jump_to_role(index)
                return True
        return False

    def validatePage(self):
        """Run on Next: reveal errors, focus the first invalid field, and block
        navigation while the page is incomplete."""
        self._touched = True
        self._refresh_validation_message()
        self.focus_first_invalid()
        # ``isComplete`` keeps the standard QWizard button state responsive
        # once each side has a named party. A deliberately added but blank
        # extra card must still block the transition here; otherwise the model
        # builder would silently skip it during export.
        return self.parties_complete()

    def get_party_data(self):
        """Extract all party data to pass to presenter.

        Company-specific widgets are always present, but extraction is written
        defensively so that an absent widget can never raise. ``ethnicity``
        keeps the raw combo selection (which may literally be "其他"); the
        presenter resolves it against ``ethnicity_other`` so the draft can
        restore the combo state verbatim.
        """
        def build(widgets):
            result = []
            for w in widgets:
                result.append({
                    "name": self._widget_text(w["name"]),
                    "id_number": self._widget_text(w["id"]),
                    "address": self._widget_text(w["addr"]),
                    "phone": self._widget_text(w["phone"]),
                    "is_company": w["is_company"].isChecked(),
                    "credit_code": self._widget_text(w["credit_code"]),
                    "legal_representative": self._widget_text(w["legal_rep"]),
                    "gender": w["gender"].currentText().strip(),
                    "birth_date": self._widget_text(w["birth"]).strip(),
                    "ethnicity": w["ethnicity"].currentText().strip(),
                    "ethnicity_other": self._widget_text(w["ethnicity_other"]).strip(),
                    "occupation": self._widget_text(w["occupation"]).strip(),
                    "service_address_source": (
                        w["service_address_source"].currentData() or "unconfirmed"
                    ),
                    **{key: w[key].text().strip() for key in OPTIONAL_PARTY_FIELDS},
                })
            return result

        return {
            "plaintiffs": build(self.plaintiff_widgets),
            "defendants": build(self.defendant_widgets),
            "third_parties": build(self.third_party_widgets),
        }
