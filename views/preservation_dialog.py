# File: views/preservation_dialog.py
# Purpose: Structured configuration dialog for the optional litigation-stage
#          property preservation application (4th document).
# Encoding: UTF-8
"""Modal configuration dialog for optional litigation property preservation."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from models.calculations import CalculationError, format_money
from models.constants import (
    MAX_PRESERVATION_CLUES,
    PRESERVATION_CLUES_NETWORK,
    PRESERVATION_CLUES_SPECIFIC,
    PRESERVATION_CLUE_TEXT_LIMITS,
    PRESERVATION_CLUE_TYPES,
    PRESERVATION_CLUE_TYPE_LABELS,
    PRESERVATION_GUARANTEE_CASH,
    PRESERVATION_GUARANTEE_EXEMPTION,
    PRESERVATION_GUARANTEE_INSURANCE,
    PRESERVATION_GUARANTEE_LABELS,
    PRESERVATION_GUARANTEE_MODES,
    PRESERVATION_GUARANTEE_OWN_PROPERTY,
    PRESERVATION_GUARANTEE_THIRD_PARTY,
    PRESERVATION_TEXT_LIMITS,
)
from models.court_fee import PRESERVATION_FEE_DISCLAIMER, estimate_preservation_fee
from utils.preservation_security import (
    PreservationApplication,
    evaluate_preservation_eligibility,
)
from views import dialogs
from views.widgets import configure_lossless_input, checked_collection_records
from views.pages.common import _decimal_validator, _set_status
from views.theme import (
    DANGER_BUTTON,
    ERROR_LABEL,
    INFO_LABEL,
    PRIMARY_BUTTON,
    SECTION_BOX,
    SECONDARY_BUTTON,
    SPACING_MD,
    SPACING_SM,
    SUCCESS_LABEL,
    WARNING_LABEL,
)


def _respondent_checkbox(parent, number, name):
    """Wrap long names for the narrow dialog without turning '&' into a mnemonic."""
    box = QCheckBox(parent)
    caption = f"被申请人 {number}：{name}"
    box.setAccessibleName(caption)
    box.ensurePolished()
    metrics = box.fontMetrics()
    lines = [""]
    # QCheckBox does not word-wrap. Reserve space for its indicator, the
    # group margins and scrollbar in the 447-pixel high-DPI dialog.
    for char in caption:
        if metrics.horizontalAdvance(lines[-1] + char) > 300:
            lines.append("")
        lines[-1] += char
    box.setText("\n".join(lines).replace("&", "&&"))
    return box


class PreservationConfigDialog(QDialog):
    """Configure optional litigation-stage property preservation details."""

    def __init__(self, wizard, initial_data, parent=None):
        super().__init__(parent or wizard)
        from presenters.model_builder import build_case_model

        self._wizard = wizard
        self.setWindowTitle("配置《诉讼中财产保全申请书》")
        # The modal window prevents edits to the underlying case. Reuse one
        # snapshot while the user types, then discard it with the dialog.
        try:
            self._case_model = build_case_model(wizard) if wizard is not None else None
        except Exception:
            self._case_model = None

        initial = PreservationApplication.from_dict(initial_data).to_dict()
        # Refuse an invalid incoming collection before constructing a partial
        # configuration. A valid draft always fits the canonical limits.
        checked_collection_records(initial["clues"], MAX_PRESERVATION_CLUES,
                                   PRESERVATION_CLUE_TEXT_LIMITS, "财产线索")

        outer = QVBoxLayout(self)
        outer.setSpacing(SPACING_MD)

        intro = QLabel(
            "说明：本申请书仅随民事起诉状在立案或诉讼中向同一受诉人民法院同步提交，"
            "不含诉前财产保全与劳动仲裁前阶段。请按法院要求逐项核实填报。"
        )
        intro.setObjectName(INFO_LABEL)
        intro.setWordWrap(True)
        outer.addWidget(intro)

        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll_content = QWidget()
        form_root = QVBoxLayout(scroll_content)
        form_root.setSpacing(SPACING_MD)

        # 1. Amount & Art. 14(2) read-only fee reference
        amount_box = QGroupBox("一、请求保全金额（《民诉法》第105条）")
        amount_box.setObjectName(SECTION_BOX)
        amount_form = QFormLayout(amount_box)
        amount_form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        amount_form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)

        self.amount_edit = QLineEdit()
        configure_lossless_input(self.amount_edit, PRESERVATION_TEXT_LIMITS["amount"])
        self.amount_edit.setPlaceholderText("例如：50000（元，不得超出诉讼请求范围）")
        self.amount_edit.setAccessibleName("请求保全金额")
        _decimal_validator(self.amount_edit)
        self.amount_edit.setText(initial["amount"])
        amount_form.addRow("请求保全金额（元）*：", self.amount_edit)

        self.manual_claim_checkbox = QCheckBox("我已核对手填诉请，明确要求被告给付金钱")
        self.manual_claim_checkbox.setChecked(
            bool(self._case_model and self._case_model.preservation.manual_claim_confirmed)
        )
        self.manual_claim_note = QLabel(
            "仅有财产描述、交付或解除合同等非金钱诉求时，请勿勾选。"
            "此确认不随草稿保存，返回上一步后需重新核对。"
        )
        self.manual_claim_note.setWordWrap(True)
        self.manual_claim_note.setObjectName(INFO_LABEL)
        amount_form.addRow(self.manual_claim_checkbox)
        amount_form.addRow(self.manual_claim_note)

        self.fee_hint_label = QLabel("")
        self.fee_hint_label.setObjectName(INFO_LABEL)
        self.fee_hint_label.setWordWrap(True)
        self.fee_hint_label.setAccessibleName("保全申请费参考（只读）")
        amount_form.addRow(self.fee_hint_label)

        self.exceed_explanation_edit = QLineEdit()
        configure_lossless_input(self.exceed_explanation_edit, PRESERVATION_TEXT_LIMITS["exceed_explanation"])
        self.exceed_explanation_edit.setPlaceholderText("如暂计利息、违约金")
        self.exceed_explanation_edit.setAccessibleName("超出本金部分构成说明")
        self.exceed_explanation_edit.setText(initial["exceed_explanation"])
        amount_form.addRow("超额部分说明（如需）：", self.exceed_explanation_edit)
        form_root.addWidget(amount_box)

        # 2. Target defendants
        target_box = QGroupBox("二、被保全人（被申请人，至少勾选一名）")
        target_box.setObjectName(SECTION_BOX)
        target_layout = QVBoxLayout(target_box)
        target_layout.setSpacing(SPACING_SM)

        defendants = self._current_defendants()
        self.defendant_checkboxes = []
        selected_indices = set(initial["target_defendant_indices"])
        if not defendants:
            empty_label = QLabel("请先在“当事人信息”页填写至少一名被告。")
            empty_label.setObjectName(WARNING_LABEL)
            empty_label.setWordWrap(True)
            target_layout.addWidget(empty_label)
        else:
            for idx, record in enumerate(defendants):
                name = str(record.get("name", "") or "").strip() or f"被告 {idx + 1}"
                cb = _respondent_checkbox(target_box, idx + 1, name)
                cb.setChecked(idx in selected_indices)
                cb.toggled.connect(self._refresh_gate)
                target_layout.addWidget(cb)
                self.defendant_checkboxes.append(cb)
        form_root.addWidget(target_box)

        # 3. Guarantee mode
        guarantee_box = QGroupBox("三、担保方式（《保全规定》第5、9条）")
        guarantee_box.setObjectName(SECTION_BOX)
        guarantee_form = QFormLayout(guarantee_box)
        guarantee_form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        guarantee_form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)

        self.guarantee_combo = QComboBox()
        self.guarantee_combo.setAccessibleName("担保方式")
        self.guarantee_combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.guarantee_combo.setMinimumContentsLength(14)
        self.guarantee_combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.guarantee_combo.addItem("请选择担保方式（必填，不得留空）", None)
        for mode in PRESERVATION_GUARANTEE_MODES:
            self.guarantee_combo.addItem(PRESERVATION_GUARANTEE_LABELS[mode], mode)
        idx = self.guarantee_combo.findData(initial["guarantee_mode"])
        if idx >= 0:
            self.guarantee_combo.setCurrentIndex(idx)
        guarantee_form.addRow("担保方式*：", self.guarantee_combo)

        self.guarantee_provider_edit = QLineEdit()
        configure_lossless_input(self.guarantee_provider_edit, PRESERVATION_TEXT_LIMITS["guarantee_provider"])
        self.guarantee_provider_edit.setPlaceholderText("例如：XX财产保险股份有限公司（或第三方担保人名称）")
        self.guarantee_provider_edit.setAccessibleName("担保机构或担保人名称")
        self.guarantee_provider_edit.setText(initial["guarantee_provider"])
        guarantee_form.addRow("保险机构／担保方：", self.guarantee_provider_edit)

        self.guarantee_detail_edit = QPlainTextEdit()
        configure_lossless_input(self.guarantee_detail_edit, PRESERVATION_TEXT_LIMITS["guarantee_detail"])
        self.guarantee_detail_edit.setFixedHeight(68)
        self.guarantee_detail_edit.setPlaceholderText(
            "说明保单/保证金数额、自有房产/车辆或第三人担保情况（选填或按对应方式必填）"
        )
        self.guarantee_detail_edit.setAccessibleName("担保详情")
        self.guarantee_detail_edit.setPlainText(initial["guarantee_detail"])
        guarantee_form.addRow("担保具体说明：", self.guarantee_detail_edit)

        self.guarantee_hint_label = QLabel("")
        self.guarantee_hint_label.setObjectName(INFO_LABEL)
        self.guarantee_hint_label.setWordWrap(True)
        guarantee_form.addRow(self.guarantee_hint_label)
        form_root.addWidget(guarantee_box)

        # 4. Property clues dual-path
        clues_box = QGroupBox("四、被保全财产线索（《保全规定》第1、11条）")
        clues_box.setObjectName(SECTION_BOX)
        clues_layout = QVBoxLayout(clues_box)
        clues_layout.setSpacing(SPACING_SM)

        self.clues_mode_specific = QRadioButton("提供具体财产线索（如银行账户、房产、车辆）")
        self.clues_mode_network = QRadioButton(
            "无法提供线索，申请法院网络查控（第11条）"
        )
        clues_layout.addWidget(self.clues_mode_specific)
        clues_layout.addWidget(self.clues_mode_network)

        self.specific_clues_container = QWidget()
        specific_outer = QVBoxLayout(self.specific_clues_container)
        specific_outer.setContentsMargins(0, 4, 0, 0)
        specific_outer.setSpacing(SPACING_SM)

        self.clue_rows_layout = QVBoxLayout()
        self.clue_rows_layout.setSpacing(6)
        specific_outer.addLayout(self.clue_rows_layout)

        clue_btn_row = QHBoxLayout()
        self.add_clue_btn = QPushButton("+ 添加财产线索")
        self.add_clue_btn.setObjectName(SECONDARY_BUTTON)
        self.add_clue_btn.clicked.connect(lambda: self.add_clue_row())
        clue_btn_row.addWidget(self.add_clue_btn)
        clue_btn_row.addStretch(1)
        specific_outer.addLayout(clue_btn_row)
        clues_layout.addWidget(self.specific_clues_container)

        self.network_reason_container = QWidget()
        network_outer = QVBoxLayout(self.network_reason_container)
        network_outer.setContentsMargins(0, 4, 0, 0)
        network_outer.setSpacing(4)
        network_lbl = QLabel("无法提供具体财产线索的客观原因说明*：")
        self.network_inquiry_reason_edit = QPlainTextEdit()
        configure_lossless_input(self.network_inquiry_reason_edit, PRESERVATION_TEXT_LIMITS["network_inquiry_reason"])
        self.network_inquiry_reason_edit.setFixedHeight(68)
        self.network_inquiry_reason_edit.setPlaceholderText(
            "例如：申请人系普通个人/劳动者，仅掌握被申请人身份证号/住所地，客观上无从查知其银行开户行及名下房产车辆明细"
        )
        self.network_inquiry_reason_edit.setAccessibleName("网络执行查控原因说明")
        self.network_inquiry_reason_edit.setPlainText(initial["network_inquiry_reason"])
        network_outer.addWidget(network_lbl)
        network_outer.addWidget(self.network_inquiry_reason_edit)
        clues_layout.addWidget(self.network_reason_container)

        self._clue_row_widgets = []
        for row_data in initial["clues"]:
            self.add_clue_row(row_data)
        if initial["clues_mode"] == PRESERVATION_CLUES_SPECIFIC:
            self.clues_mode_specific.setChecked(True)
        elif initial["clues_mode"] == PRESERVATION_CLUES_NETWORK:
            self.clues_mode_network.setChecked(True)

        form_root.addWidget(clues_box)

        # 5. Urgency facts
        urgency_box = QGroupBox("五、保全必要性事实与理由")
        urgency_box.setObjectName(SECTION_BOX)
        urgency_layout = QVBoxLayout(urgency_box)
        urgency_layout.setSpacing(SPACING_SM)
        self.urgency_facts_edit = QPlainTextEdit()
        configure_lossless_input(self.urgency_facts_edit, PRESERVATION_TEXT_LIMITS["urgency_facts"])
        self.urgency_facts_edit.setFixedHeight(76)
        self.urgency_facts_edit.setPlaceholderText(
            "说明被申请人存在转移、隐匿财产、拒绝配合付款或债务数额较大可能导致将来判决难以执行的具体事实"
        )
        self.urgency_facts_edit.setAccessibleName("保全必要性事实与理由")
        self.urgency_facts_edit.setPlainText(initial["urgency_facts"])
        urgency_layout.addWidget(self.urgency_facts_edit)
        form_root.addWidget(urgency_box)

        # 6. Art. 108 error liability acknowledgment
        ack_box = QGroupBox("六、申请保全有错误的责任提示")
        ack_box.setObjectName(SECTION_BOX)
        ack_layout = QVBoxLayout(ack_box)
        ack_desc = QLabel(
            "依据《民事诉讼法》第108条：申请有错误的，申请人应当赔偿被申请人因保全所遭受的损失。"
        )
        ack_desc.setObjectName(WARNING_LABEL)
        ack_desc.setWordWrap(True)
        ack_layout.addWidget(ack_desc)
        self.error_liability_checkbox = QCheckBox(
            "我已阅读并知悉上述错误保全赔偿责任提示"
        )
        self.error_liability_checkbox.setAccessibleDescription(ack_desc.text())
        self.error_liability_checkbox.setChecked(bool(initial["error_liability_acknowledged"]))
        ack_layout.addWidget(self.error_liability_checkbox)
        form_root.addWidget(ack_box)

        # 7. Gate validation banner
        self.status_label = QLabel("")
        self.status_label.setObjectName(WARNING_LABEL)
        self.status_label.setWordWrap(True)
        form_root.addWidget(self.status_label)
        form_root.addStretch(1)

        self.scroll_area.setWidget(scroll_content)
        outer.addWidget(self.scroll_area, 1)

        # The reason a Save button is disabled must not scroll out of sight.
        # Keep ordinary (possibly long) legal notices in the form body.
        self.length_notice = QWidget()
        length_row = QHBoxLayout(self.length_notice)
        length_row.setContentsMargins(0, 0, 0, 0)
        self.length_status_label = QLabel("")
        self.length_status_label.setObjectName(ERROR_LABEL)
        self.length_status_label.setWordWrap(True)
        self.length_status_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.length_status_label.setAccessibleName("保全配置输入限制")
        self.length_focus_btn = QPushButton("定位问题")
        self.length_focus_btn.setObjectName(SECONDARY_BUTTON)
        self.length_focus_btn.clicked.connect(self._focus_length_problem)
        length_row.addWidget(self.length_status_label, 1)
        length_row.addWidget(self.length_focus_btn)
        outer.addWidget(self.length_notice)
        self.length_notice.hide()

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        self.cancel_btn = QPushButton("取消")
        self.cancel_btn.setObjectName(SECONDARY_BUTTON)
        self.cancel_btn.clicked.connect(self.reject)
        self.save_btn = QPushButton("确定保存")
        self.save_btn.setObjectName(PRIMARY_BUTTON)
        self.save_btn.clicked.connect(self.accept)
        btn_row.addWidget(self.cancel_btn)
        btn_row.addWidget(self.save_btn)
        outer.addLayout(btn_row)

        # Connect live signals
        self.amount_edit.textChanged.connect(self._refresh_fee_and_gate)
        self.manual_claim_checkbox.toggled.connect(self._refresh_gate)
        self.exceed_explanation_edit.textChanged.connect(self._refresh_gate)
        self.guarantee_combo.currentIndexChanged.connect(self._refresh_guarantee_mode)
        self.guarantee_provider_edit.textChanged.connect(self._refresh_gate)
        self.guarantee_detail_edit.textChanged.connect(self._refresh_gate)
        self.clues_mode_specific.toggled.connect(self._refresh_clues_mode)
        self.clues_mode_network.toggled.connect(self._refresh_clues_mode)
        self.network_inquiry_reason_edit.textChanged.connect(self._refresh_gate)
        self.urgency_facts_edit.textChanged.connect(self._refresh_gate)
        self.error_liability_checkbox.toggled.connect(self._refresh_gate)

        self._refresh_guarantee_mode()
        self._refresh_clues_mode()
        self._refresh_fee_and_gate()

        screen = self.screen() or QApplication.primaryScreen()
        available = screen.availableGeometry() if screen is not None else None
        if available is not None and available.isValid():
            self.resize(
                min(780, int(available.width() * 0.84)),
                min(680, int(available.height() * 0.86)),
            )
        else:
            self.resize(760, 640)

    def _current_defendants(self):
        if self._wizard is None or not hasattr(self._wizard, "party_page"):
            return []
        return list(self._wizard.party_page.get_party_data().get("defendants", []))

    def add_clue_row(self, row_data=None):
        """Append one specific-clue row (capped at MAX_PRESERVATION_CLUES)."""
        if len(self._clue_row_widgets) >= MAX_PRESERVATION_CLUES:
            return None
        row = row_data or {}
        row_widget = QWidget()
        row_layout = QHBoxLayout(row_widget)
        row_layout.setContentsMargins(0, 0, 0, 0)
        row_layout.setSpacing(6)

        type_combo = QComboBox()
        type_combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        type_combo.setMinimumContentsLength(10)
        type_combo.addItem("财产类别*", "")
        for c_type in PRESERVATION_CLUE_TYPES:
            type_combo.addItem(PRESERVATION_CLUE_TYPE_LABELS[c_type], c_type)
        idx = type_combo.findData(row.get("clue_type", ""))
        if idx >= 0:
            type_combo.setCurrentIndex(idx)

        ident_edit = QLineEdit()
        configure_lossless_input(ident_edit, PRESERVATION_CLUE_TEXT_LIMITS["identifier"])
        ident_edit.setPlaceholderText("明确识别信息*（开户行+账号、房产地址、车牌号等）")
        ident_edit.setText(str(row.get("identifier", "") or ""))

        detail_edit = QLineEdit()
        configure_lossless_input(detail_edit, PRESERVATION_CLUE_TEXT_LIMITS["detail"])
        detail_edit.setPlaceholderText("补充说明（选填，如估价或登记信息）")
        detail_edit.setText(str(row.get("detail", "") or ""))

        remove_btn = QPushButton("删除")
        remove_btn.setObjectName(DANGER_BUTTON)
        remove_btn.setAccessibleName("删除此条财产线索")

        entry = {
            "widget": row_widget,
            "clue_type": type_combo,
            "identifier": ident_edit,
            "detail": detail_edit,
        }

        def _remove():
            if entry in self._clue_row_widgets:
                if (type_combo.currentData() or ident_edit.text().strip() or detail_edit.text().strip()):
                    if not dialogs.confirm(
                        self, "删除财产线索", "确定删除这条已填写的财产线索吗？", positive="确认删除"
                    ):
                        return
                self._clue_row_widgets.remove(entry)
                self.clue_rows_layout.removeWidget(row_widget)
                row_widget.setParent(None)
                row_widget.deleteLater()
                self.add_clue_btn.setEnabled(len(self._clue_row_widgets) < MAX_PRESERVATION_CLUES)
                self._refresh_gate()

        remove_btn.clicked.connect(_remove)
        type_combo.currentIndexChanged.connect(self._refresh_gate)
        ident_edit.textChanged.connect(self._refresh_gate)
        detail_edit.textChanged.connect(self._refresh_gate)

        row_layout.addWidget(type_combo, 2)
        row_layout.addWidget(ident_edit, 3)
        row_layout.addWidget(detail_edit, 2)
        row_layout.addWidget(remove_btn)
        self._clue_row_widgets.append(entry)
        self.clue_rows_layout.addWidget(row_widget)
        # A row created after the dialog is shown was originally a hidden
        # standalone widget; make it visible relative to its owning section.
        # A hidden clue-mode section itself remains hidden.
        row_widget.show()
        self.add_clue_btn.setEnabled(len(self._clue_row_widgets) < MAX_PRESERVATION_CLUES)
        return entry

    def get_clue_rows(self) -> list:
        """Return the complete entered clue content, never a clipped prefix."""
        rows = []
        for entry in self._clue_row_widgets:
            rows.append({
                "clue_type": (entry["clue_type"].currentData() or ""),
                "identifier": entry["identifier"].text().strip(),
                "detail": entry["detail"].text().strip(),
            })
        return rows

    def get_data(self) -> dict:
        """Return full ``PRESERVATION_KEYS`` mapping (with ``enabled=True``)."""
        clues_mode = None
        if self.clues_mode_specific.isChecked():
            clues_mode = PRESERVATION_CLUES_SPECIFIC
        elif self.clues_mode_network.isChecked():
            clues_mode = PRESERVATION_CLUES_NETWORK

        return {
            "enabled": True,
            "amount": self.amount_edit.text().strip(),
            "exceed_explanation": self.exceed_explanation_edit.text().strip(),
            "guarantee_mode": self.guarantee_combo.currentData(),
            "guarantee_provider": self.guarantee_provider_edit.text().strip(),
            "guarantee_detail": self.guarantee_detail_edit.toPlainText().strip(),
            "clues_mode": clues_mode,
            "clues": self.get_clue_rows(),
            "network_inquiry_reason": self.network_inquiry_reason_edit.toPlainText().strip(),
            "target_defendant_indices": [
                idx for idx, cb in enumerate(self.defendant_checkboxes) if cb.isChecked()
            ],
            "urgency_facts": self.urgency_facts_edit.toPlainText().strip(),
            "error_liability_acknowledged": bool(self.error_liability_checkbox.isChecked()),
        }

    def _refresh_guarantee_mode(self):
        mode = self.guarantee_combo.currentData()
        if mode == PRESERVATION_GUARANTEE_INSURANCE:
            hint = "须填写出具保函的保险机构名称；申请书将载明拟通过保险保函提供担保。"
        elif mode == PRESERVATION_GUARANTEE_CASH:
            hint = "请在担保具体说明中写明拟缴保证金数额及按法院指定账户交纳。"
        elif mode == PRESERVATION_GUARANTEE_OWN_PROPERTY:
            hint = "请在担保具体说明中写明自有房产／存款／财产的权属及具体坐落或账号。"
        elif mode == PRESERVATION_GUARANTEE_THIRD_PARTY:
            hint = "请填写第三方担保人名称，并在担保具体说明中写明担保物或担保承诺函详情。"
        elif mode == PRESERVATION_GUARANTEE_EXEMPTION:
            hint = (
                "提示：《保全规定》第9条免担保一般仅适用于追索抚养费或劳动争议起诉等法定情形；"
                "申请书将附加“是否准予免除担保以贵院审查裁定为准，如要求补充担保将按期提供”保护句。"
            )
        else:
            hint = "提示：若尚未决定担保方式，请勿由系统代为默认，须由申请人明确勾选。"
        self.guarantee_hint_label.setText(hint)
        self._refresh_gate()

    def _refresh_clues_mode(self):
        specific = self.clues_mode_specific.isChecked()
        network = self.clues_mode_network.isChecked()
        self.specific_clues_container.setVisible(specific or (not network))
        self.network_reason_container.setVisible(network)
        self._refresh_gate()

    def _refresh_fee_and_gate(self):
        raw_amount = self.amount_edit.text().strip()
        if not raw_amount:
            self.fee_hint_label.setText(
                f"请输入保全金额以试算《诉讼费用交纳办法》第14条第2项保全申请费（封顶 5,000 元）。\n{PRESERVATION_FEE_DISCLAIMER}"
            )
        else:
            try:
                est = estimate_preservation_fee(raw_amount)
                cap_note = "（已达每件 5,000.00 元法定上限封顶）" if est.capped else ""
                self.fee_hint_label.setText(
                    f"参考保全申请费：{format_money(est.fee)} 元{cap_note}（{est.bracket_label}）。\n"
                    f"{PRESERVATION_FEE_DISCLAIMER}"
                )
            except CalculationError:
                self.fee_hint_label.setText("请输入大于 0 的有效保全金额数字。")
        self._refresh_gate()

    def _length_problem(self):
        """Return a safe reason and exact input, without shortening any value."""
        from models.text_contract import text_contract_error

        data = self.get_data()
        fields = {
            "amount": ("申请保全金额", self.amount_edit),
            "exceed_explanation": ("超额说明", self.exceed_explanation_edit),
            "guarantee_provider": ("担保提供方", self.guarantee_provider_edit),
            "guarantee_detail": ("担保说明", self.guarantee_detail_edit),
            "network_inquiry_reason": ("网络查询理由", self.network_inquiry_reason_edit),
            "urgency_facts": ("紧迫性事实", self.urgency_facts_edit),
        }

        def message(caption, reason, limit):
            if reason == "超出允许的长度上限。":
                return f"{caption}最多 {limit} 个字符；原文保留，请缩短后保存。"
            return f"{caption}{reason}原文保留，请修正后保存。"

        for key, limit in PRESERVATION_TEXT_LIMITS.items():
            reason = text_contract_error(data[key], limit)
            if reason:
                caption, widget = fields[key]
                return message(caption, reason, limit), widget
        if len(data["clues"]) > MAX_PRESERVATION_CLUES:
            return f"财产线索最多支持 {MAX_PRESERVATION_CLUES} 行，请核对。", self.clues_mode_specific
        for index, clue in enumerate(data["clues"]):
            for key, limit in PRESERVATION_CLUE_TEXT_LIMITS.items():
                reason = text_contract_error(clue[key], limit)
                if reason:
                    caption = {"identifier": "识别信息", "detail": "辅助说明", "clue_type": "类型"}[key]
                    label = f"财产线索第 {index + 1} 行{caption}"
                    return message(label, reason, limit), self._clue_row_widgets[index][key]
        return "", None

    def _length_issue(self):
        return self._length_problem()[0]

    def _focus_length_problem(self):
        _issue, widget = self._length_problem()
        if widget is None:
            return
        # A retained but hidden branch is never automatically selected.
        # Focus its selector instead, so the user can decide how to proceed.
        if not widget.isVisibleTo(self):
            if self.specific_clues_container.isAncestorOf(widget):
                widget = self.clues_mode_specific
            elif self.network_reason_container.isAncestorOf(widget):
                widget = self.clues_mode_network
        if widget.isVisibleTo(self):
            widget.setFocus()
            self.scroll_area.ensureWidgetVisible(widget)

    def accept(self):
        issue = self._length_issue()
        if issue:
            dialogs.warning(self, "保全配置超出长度限制", issue)
            return
        super().accept()

    def _refresh_gate(self):
        from presenters.model_builder import named_defendant_indices

        length_issue = self._length_issue()
        if hasattr(self, "save_btn"):
            self.save_btn.setEnabled(not length_issue)
            self.save_btn.setToolTip(length_issue)
            self.length_status_label.setText(length_issue)
            self.length_notice.setVisible(bool(length_issue))
        if length_issue:
            # The fixed footer is the sole text-capacity notice. Avoid showing
            # a duplicate or stale legal gate while current inputs cannot save.
            _set_status(self.status_label, "")
            return

        config = PreservationApplication.from_dict(self.get_data())
        config.target_defendant_indices = named_defendant_indices(
            self._current_defendants(), config.target_defendant_indices,
        )
        config.manual_claim_confirmed = self.manual_claim_checkbox.isChecked()
        try:
            eligibility = (
                evaluate_preservation_eligibility(self._case_model, config)
                if self._case_model is not None else None
            )
        except Exception:
            eligibility = None
        show_manual = bool(
            eligibility and (eligibility.needs_monetary_confirmation or config.manual_claim_confirmed)
        )
        self.manual_claim_checkbox.setVisible(show_manual)
        self.manual_claim_note.setVisible(show_manual)
        if eligibility is None:
            _set_status(self.status_label, "暂时无法读取案情，请返回核对填写内容后重新打开保全配置。")
            return

        if not eligibility.eligible:
            self.status_label.setObjectName(ERROR_LABEL)
            self.status_label.style().unpolish(self.status_label)
            self.status_label.style().polish(self.status_label)
            _set_status(self.status_label, eligibility.reason)
            return

        if eligibility.warnings:
            self.status_label.setObjectName(WARNING_LABEL)
            self.status_label.style().unpolish(self.status_label)
            self.status_label.style().polish(self.status_label)
            _set_status(self.status_label, "\n".join(eligibility.warnings))
            return

        self.status_label.setObjectName(SUCCESS_LABEL)
        self.status_label.style().unpolish(self.status_label)
        self.status_label.style().polish(self.status_label)
        _set_status(self.status_label, "已满足财产保全申请书导出校验要求，可点击“确定保存”后预览或导出。")


__all__ = ["PreservationConfigDialog"]
