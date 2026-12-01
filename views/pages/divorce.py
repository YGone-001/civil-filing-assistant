# File: views/pages/divorce.py
# Purpose: Divorce/custody claim page (child-related conditional requirements).
# Encoding: UTF-8
"""Divorce, custody and property-division claim page; child-related details
require an identified child (conditional validation with focus recovery)."""

import re
from datetime import date

from PySide6.QtWidgets import (
    QComboBox, QDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout,
)
from models.validation import DateStatus, parse_full_date
from views import dialogs
from views.theme import INFO_LABEL, PRIMARY_BUTTON, SECONDARY_BUTTON, SPACING_LG, SPACING_MD, WARNING_LABEL
from views.pages.base import _TitledPage
from views.pages.common import (
    _decimal_validator,
    _section,
    _set_form_accessibility,
    _set_page_form_accessibility,
    _set_status,
    _wrap_in_scroll,
    add_facts_examples_button,
    add_supplement_section,
    apply_supplement_quick_claim,
)
from views.widgets import DateLineEdit


_VISITATION_CLAIM = re.compile(
    r"请求确定离婚后由(?:原告|被告)探望子女[^\n]+，由(?:原告|被告)予以协助"
    r"（探望时间及频次为[^\n]+，交接安排为[^\n]+）[；;。]?"
)


class VisitationQuickDialog(QDialog):
    """Collect a user's proposed visitation arrangement for the existing claim field."""

    def __init__(self, child_name, parent=None, *, custody_preference=""):
        super().__init__(parent)
        self.setWindowTitle("填写探望安排")
        self.setMinimumWidth(460)
        self.child_name = child_name
        self.generated_claim = ""
        layout = QVBoxLayout(self)
        layout.setContentsMargins(SPACING_LG, SPACING_LG, SPACING_LG, SPACING_LG)
        layout.setSpacing(SPACING_MD)
        intro = QLabel(
            "请按您希望提出的安排填写，最终探望方式和时间由双方协议或法院确定。"
            "依据《民法典》第一千零八十六条，探望权由不直接抚养子女的一方行使，"
            "请核对所选探望人与上方抚养权诉求保持一致。"
        )
        intro.setObjectName(INFO_LABEL)
        intro.setWordWrap(True)
        self.intro_label = intro
        layout.addWidget(intro)

        custody_text = str(custody_preference or "").strip()
        self.custody_hint = QLabel("")
        self.custody_hint.setObjectName(INFO_LABEL)
        self.custody_hint.setWordWrap(True)
        if custody_text:
            self.custody_hint.setText(
                f"当前已填写的抚养权诉求：{custody_text}（请核对探望人是否为不直接抚养一方）。"
            )
        else:
            self.custody_hint.hide()
        layout.addWidget(self.custody_hint)

        form = QFormLayout()
        form.setSpacing(SPACING_MD)
        self.visitor = QComboBox()
        self.visitor.addItem("请选择探望人及协助方", None)
        self.visitor.addItem("原告探望，由被告协助", ("原告", "被告"))
        self.visitor.addItem("被告探望，由原告协助", ("被告", "原告"))
        self.schedule = QLineEdit()
        self.schedule.setMaxLength(160)
        self.schedule.setPlaceholderText("如每月第一周周六 10:00 至 16:00")
        self.handoff = QLineEdit()
        self.handoff.setMaxLength(160)
        self.handoff.setPlaceholderText("如双方在约定地点交接")
        form.addRow("探望人及协助方", self.visitor)
        form.addRow("探望时间及频次", self.schedule)
        form.addRow("交接安排", self.handoff)
        _set_form_accessibility(form)
        layout.addLayout(form)
        self.issue = QLabel()
        self.issue.setObjectName(WARNING_LABEL)
        self.issue.setWordWrap(True)
        self.issue.hide()
        layout.addWidget(self.issue)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel = QPushButton("取消")
        cancel.setObjectName(SECONDARY_BUTTON)
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)
        self.submit = QPushButton("填入请求")
        self.submit.setObjectName(PRIMARY_BUTTON)
        self.submit.setDefault(True)
        self.submit.clicked.connect(self._submit)
        buttons.addWidget(self.submit)
        layout.addLayout(buttons)

        self.visitor.currentIndexChanged.connect(lambda *_: _set_status(self.issue, ""))
        self.schedule.textChanged.connect(lambda *_: _set_status(self.issue, ""))
        self.handoff.textChanged.connect(lambda *_: _set_status(self.issue, ""))

    def _submit(self):
        parties = self.visitor.currentData()
        schedule = " ".join(self.schedule.text().split())
        handoff = " ".join(self.handoff.text().split())
        if not (parties and schedule and handoff):
            _set_status(self.issue, "请选择探望人及协助方，并填写探望时间、频次和交接安排。")
            return
        visitor, helper = parties
        self.generated_claim = (
            f"请求确定离婚后由{visitor}探望子女{self.child_name}，由{helper}予以协助"
            f"（探望时间及频次为{schedule}，交接安排为{handoff}）；"
        )
        self.accept()


class DivorceClaimPage(_TitledPage):
    def __init__(self):
        super().__init__()
        self.set_page_title("填写案情与请求（离婚析产／抚养费纠纷）")

        root = QVBoxLayout()

        # --- 一、婚姻与离婚原因 ---------------------------------------------
        marriage = _section(root, "一、婚姻与离婚原因")

        self.marriage_date = DateLineEdit(restrict_future=True)
        self.marriage_date.setPlaceholderText("格式 YYYY-MM-DD，如 2018-05-20")

        self.divorce_reason = QLineEdit()
        self.divorce_reason.setPlaceholderText("如: 感情不和/长期分居")

        self.separation_start_date = DateLineEdit(restrict_future=True)
        self.separation_start_date.setPlaceholderText("格式 YYYY-MM-DD，如 2022-01-01")

        marriage.addRow("登记结婚日期:", self.marriage_date)
        marriage.addRow("离婚原因:", self.divorce_reason)
        marriage.addRow("分居起始日期:", self.separation_start_date)
        add_facts_examples_button(self, marriage)

        # --- 二、子女与抚养（无子女可留空） ---------------------------------
        child = _section(root, "二、子女与抚养（无子女可留空）")

        self.child_name = QLineEdit()
        self.child_name.setPlaceholderText("如: 张三")

        self.child_birthday = DateLineEdit(restrict_future=True)
        self.child_birthday.setPlaceholderText("格式 YYYY-MM-DD，如 2020-01-01")

        self.custody_preference = QLineEdit()
        self.custody_preference.setPlaceholderText("如: 由原告抚养")

        self.support_monthly = QLineEdit()
        _decimal_validator(self.support_monthly)
        self.support_monthly.setPlaceholderText("如: 3000")

        # Persistent guidance clarifying the conditional relationship: a
        # childless divorce may leave every child-related field blank, but any
        # one of them requires the child's name to identify the child.
        self.child_help = QLabel(
            "无子女的离婚可不填本组任何字段；若填写出生日期、抚养权或抚养费，"
            "需同时填写子女姓名。"
        )
        self.child_help.setObjectName(INFO_LABEL)
        self.child_help.setWordWrap(True)

        # On-page explanation for the conditional child-information requirement.
        self.cond_hint = QLabel("")
        self.cond_hint.setObjectName(WARNING_LABEL)
        self.cond_hint.setWordWrap(True)
        self.cond_hint.setVisible(False)

        child.addRow("子女姓名:", self.child_name)
        child.addRow("子女出生日期:", self.child_birthday)
        child.addRow("抚养权诉求:", self.custody_preference)
        child.addRow("月抚养费金额(元):", self.support_monthly)
        child.addRow("", self.child_help)
        child.addRow("", self.cond_hint)
        self.visitation_quick_btn = QPushButton("快捷填写：探望安排")
        self.visitation_quick_btn.setObjectName(SECONDARY_BUTTON)
        self.visitation_quick_btn.setAccessibleName("快捷填写离婚后的探望安排")
        self.visitation_quick_btn.hide()
        self.visitation_quick_btn.clicked.connect(self._open_visitation_quick_fill)
        child.addRow(self.visitation_quick_btn)
        self.visitation_hint = QLabel("")
        self.visitation_hint.setObjectName(INFO_LABEL)
        self.visitation_hint.setWordWrap(True)
        self.visitation_hint.hide()
        child.addRow("", self.visitation_hint)

        # --- 三、财产分割 ---------------------------------------------------
        asset = _section(root, "三、财产分割")

        self.asset_description = QLineEdit()
        self.asset_description.setPlaceholderText("如: 房产归原告，车辆归被告")

        asset.addRow("财产分割方案:", self.asset_description)

        add_supplement_section(self, root, "d")

        # --- 四、建议管辖法院 -----------------------------------------------
        court = _section(root, "四、建议管辖法院")

        self.court_name = QLineEdit()
        self.court_name.setPlaceholderText("如: 北京市朝阳区人民法院")

        court.addRow("建议管辖法院:", self.court_name)

        self.setLayout(_wrap_in_scroll(root))
        _set_page_form_accessibility(self)

        self.registerField("d_marriage_date*", self.marriage_date)
        # Child information is optional: a childless divorce must be reachable.
        # Child-related fields are only consistent together, which is enforced
        # by isComplete() below, so they are registered without "*".
        self.registerField("d_child_name", self.child_name)
        self.registerField("d_child_birthday", self.child_birthday)
        self.registerField("d_custody_preference", self.custody_preference)
        self.registerField("d_support_monthly", self.support_monthly)
        self.registerField("d_divorce_reason", self.divorce_reason)
        self.registerField("d_separation_start_date", self.separation_start_date)
        self.registerField("d_asset_description", self.asset_description)
        self.registerField("d_court_name*", self.court_name)

        # Keep the Next-button state in sync with the conditional requirement.
        for widget in (self.child_name, self.child_birthday, self.custody_preference,
                       self.support_monthly):
            widget.textChanged.connect(lambda *_: self._refresh_conditional())

    def _conditional_issue(self):
        """Child-related details require an identified child."""
        if self.child_name.text().strip():
            return ""
        orphans = []
        if self.child_birthday.text().strip():
            orphans.append("子女出生日期")
        if self.custody_preference.text().strip():
            orphans.append("抚养权诉求")
        if self.support_monthly.text().strip():
            orphans.append("月抚养费金额")
        if orphans:
            return ("已填写" + "、".join(orphans)
                    + "，请同时填写“子女姓名”，或清空上述子女相关字段"
                      "（无子女的离婚可以不填）。")
        return ""

    def _refresh_conditional(self):
        _set_status(self.cond_hint, self._conditional_issue())
        minor_name = self._identified_minor()
        self.visitation_quick_btn.setVisible(bool(minor_name))
        hint_msg = ""
        if self.child_name.text().strip() and not minor_name:
            if parse_full_date(self.child_birthday.text()).status != DateStatus.VALID:
                hint_msg = (
                    "如需快捷填写离婚后的探望安排，请先填写有效的未成年子女出生日期；"
                    "多子女情形可在“其他诉讼请求”中自行填写。"
                )
        _set_status(self.visitation_hint, hint_msg)
        self.completeChanged.emit()

    def _identified_minor(self):
        child_name = self.child_name.text().strip()
        if not child_name:
            return ""
        parsed = parse_full_date(self.child_birthday.text())
        if parsed.status != DateStatus.VALID or parsed.value is None:
            return ""
        birthday = parsed.value
        today = date.today()
        age = today.year - birthday.year - ((today.month, today.day) < (birthday.month, birthday.day))
        return child_name if birthday <= today and age < 18 else ""

    def _open_visitation_quick_fill(self):
        child_name = self._identified_minor()
        if not child_name:
            return
        wizard = self.wizard()
        party_data = wizard.party_page.get_party_data() if wizard is not None else {}
        sides = (party_data.get("plaintiffs", ()), party_data.get("defendants", ()))
        if any(len(side) != 1 or side[0]["is_company"] for side in sides):
            dialogs.information(self, "探望安排", "请在“其他诉讼请求”中自行明确探望人和协助方。")
            return
        dialog = VisitationQuickDialog(
            child_name, self, custody_preference=self.custody_preference.text().strip(),
        )
        if dialog.exec() == QDialog.DialogCode.Accepted:
            apply_supplement_quick_claim(
                self, self.extra_claims, dialog.generated_claim, _VISITATION_CLAIM.fullmatch, "探望安排",
            )

    def isComplete(self):
        if not super().isComplete():
            return False
        return not self._conditional_issue()

    def validatePage(self):
        issue = self._conditional_issue()
        if issue:
            _set_status(self.cond_hint, issue)
            self.child_name.setFocus()
            return False
        return True
