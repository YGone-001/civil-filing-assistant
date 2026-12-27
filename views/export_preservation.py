"""Per-case preservation settings, target identities and configuration dialog."""

from dataclasses import dataclass, field

from PySide6.QtCore import QSignalBlocker, QTimer, Signal
from PySide6.QtWidgets import QCheckBox, QDialog, QGroupBox, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from models.preservation import PreservationApplication, default_preservation_dict
from utils.preservation_security import evaluate_preservation_eligibility
from views.pages.common import _set_status
from views.theme import (
    ERROR_LABEL, HINT_LABEL, INFO_LABEL, SECONDARY_BUTTON,
    SPACING_MD, SPACING_SM, SUCCESS_LABEL, WARNING_LABEL,
)
from views.widgets import _repolish


@dataclass
class _CaseSettings:
    """Keep selections by party ID. Positions are valid only for the current card order."""

    data: dict = field(default_factory=default_preservation_dict)
    targets: tuple[str, ...] = ()

    def snapshot(self, defendant_ids):
        data = PreservationApplication.from_dict(self.data).to_dict()
        positions = {key: i for i, key in enumerate(defendant_ids)}
        data["target_defendant_indices"] = [positions[key] for key in self.targets if key in positions]
        return data

    def replace(self, data, defendant_ids):
        normalized = PreservationApplication.from_dict(data).to_dict()
        self.targets = tuple(
            defendant_ids[i] for i in normalized["target_defendant_indices"]
            if type(i) is int and 0 <= i < len(defendant_ids)
        )
        normalized["target_defendant_indices"] = []
        self.data = normalized


class PreservationPanel(QGroupBox):
    changed = Signal()
    configureRequested = Signal()
    previewRequested = Signal()

    def __init__(self):
        super().__init__("可选第 4 文书（默认关闭）")
        self._case = None
        self._settings = _CaseSettings()
        self._by_case = {None: self._settings}
        self.manual_claim_confirmed = False
        pres_layout = QVBoxLayout()
        pres_layout.setSpacing(SPACING_SM + 2)

        self.preservation_checkbox = QCheckBox("同时生成《财产保全申请书（诉讼中）》")
        scope_note = "可选，默认关闭，仅限随民事起诉状向同一受诉法院同步提交（不含诉前保全与劳动仲裁前阶段）"
        self.preservation_checkbox.setToolTip(scope_note)
        self.preservation_checkbox.setAccessibleDescription(scope_note)
        self.preservation_checkbox.toggled.connect(self._on_preservation_toggled)
        pres_layout.addWidget(self.preservation_checkbox)
        self.preservation_scope_note = QLabel(scope_note)
        self.preservation_scope_note.setObjectName(HINT_LABEL)
        self.preservation_scope_note.setWordWrap(True)
        pres_layout.addWidget(self.preservation_scope_note)

        pres_btn_row = QHBoxLayout()
        pres_btn_row.setSpacing(SPACING_MD)
        self.preservation_config_btn = QPushButton("配置保全信息…")
        self.preservation_config_btn.setObjectName(SECONDARY_BUTTON)
        self.preservation_config_btn.setAccessibleName("配置财产保全申请书")
        self.preservation_config_btn.clicked.connect(self.configureRequested)
        self.preservation_config_btn.setVisible(False)
        pres_btn_row.addWidget(self.preservation_config_btn)

        self.preservation_preview_btn = QPushButton("预览财产保全申请书")
        self.preservation_preview_btn.setObjectName(SECONDARY_BUTTON)
        self.preservation_preview_btn.setAccessibleName("预览财产保全申请书")
        self.preservation_preview_btn.clicked.connect(self.previewRequested)
        self.preservation_preview_btn.setVisible(False)
        pres_btn_row.addWidget(self.preservation_preview_btn)
        pres_btn_row.addStretch(1)
        pres_layout.addLayout(pres_btn_row)

        self.preservation_status_label = QLabel("")
        self.preservation_status_label.setObjectName(INFO_LABEL)
        self.preservation_status_label.setWordWrap(True)
        self.preservation_status_label.setVisible(False)
        pres_layout.addWidget(self.preservation_status_label)

        self.setLayout(pres_layout)

    def _on_preservation_toggled(self, checked):
        self._settings.data["enabled"] = checked
        self.manual_claim_confirmed = False
        self.changed.emit()

    def end_visit(self):
        self.manual_claim_confirmed = False
        _set_status(self.preservation_status_label, "")

    def select_case(self, case_type):
        if case_type == self._case:
            return False
        self._case = case_type
        self._settings = self._by_case.setdefault(case_type, _CaseSettings())
        self.manual_claim_confirmed = False
        self._sync_checkbox()
        return True

    def _sync_checkbox(self):
        with QSignalBlocker(self.preservation_checkbox):
            self.preservation_checkbox.setChecked(self._settings.data["enabled"])

    @property
    def enabled(self):
        return self.preservation_checkbox.isChecked()

    def get_data(self, defendant_ids):
        return self._settings.snapshot(defendant_ids)

    def snapshot_case(self, case_type, defendant_ids):
        """Inspect retained settings without switching or initializing a case."""
        settings = self._by_case.get(case_type)
        return settings.snapshot(defendant_ids) if settings is not None else default_preservation_dict()

    def set_data(self, data, defendant_ids, *, manual_claim_confirmed=False):
        self._settings.replace(data, defendant_ids)
        self.manual_claim_confirmed = manual_claim_confirmed
        self._sync_checkbox()
        self.changed.emit()

    def has_input(self, defendant_ids):
        current = set(defendant_ids)
        empty = default_preservation_dict()
        return any(
            settings.data != empty or current.intersection(settings.targets)
            for settings in self._by_case.values()
        )

    def open_dialog(self, wizard, defendant_ids, *, focus_targets=False):
        from views.preservation_dialog import PreservationConfigDialog

        dialog = PreservationConfigDialog(wizard, self.get_data(defendant_ids), self)
        try:
            if focus_targets and dialog.defendant_checkboxes:
                first = dialog.defendant_checkboxes[0]
                first.setFocus()
                QTimer.singleShot(0, dialog, lambda: dialog.scroll_area.ensureWidgetVisible(first))
            if dialog.exec() == QDialog.DialogCode.Accepted:
                self.set_data(
                    dialog.get_data(), defendant_ids,
                    manual_claim_confirmed=dialog.manual_claim_checkbox.isChecked(),
                )
        finally:
            dialog.deleteLater()

    def assess(self, model, arbitration_mode):
        if not self.enabled or arbitration_mode or model is None:
            return None
        try:
            return evaluate_preservation_eligibility(model)
        except Exception:
            # An unavailable check must leave the configuration reachable.
            return None

    def refresh(self, arbitration_mode, elig):
        enabled = self.enabled
        # A prior civil selection (including a restored draft) must be removable.
        # Once unchecked the arbitration route cannot turn it back on.
        self.preservation_checkbox.setEnabled(not arbitration_mode or enabled)
        show_pres_tab = enabled and not arbitration_mode
        self.preservation_config_btn.setVisible(show_pres_tab)
        self.preservation_preview_btn.setVisible(show_pres_tab)

        if arbitration_mode:
            if enabled:
                self._set_preservation_status(
                    WARNING_LABEL,
                    "当前处于“尚未申请劳动仲裁”阶段，仅导出劳动仲裁申请书与证据清单，暂不支持随附《诉讼中财产保全申请书》；"
                    "请取消勾选后导出，或待进法院起诉阶段再使用。",
                )
            else:
                _set_status(self.preservation_status_label, "")
            return

        if not enabled:
            _set_status(self.preservation_status_label, "")
            return

        if elig is None:
            self._set_preservation_status(ERROR_LABEL, "暂时无法核对保全信息，请返回检查填写内容后重试。")
        elif not elig.eligible:
            self._set_preservation_status(
                ERROR_LABEL, f"待完善后方可导出保全申请书：{elig.reason}"
            )
        elif elig.warnings:
            self._set_preservation_status(
                WARNING_LABEL, "已就绪（附风险提示）：" + "；".join(elig.warnings)
            )
        else:
            data = self._settings.data
            self._set_preservation_status(
                SUCCESS_LABEL,
                f"已配置诉讼中财产保全（请求金额：{data['amount']} 元），导出时将同步生成第 4 份文书。",
            )

    def _set_preservation_status(self, object_name, text):
        if self.preservation_status_label.objectName() != object_name:
            self.preservation_status_label.setObjectName(object_name)
            _repolish(self.preservation_status_label)
        _set_status(self.preservation_status_label, text)
