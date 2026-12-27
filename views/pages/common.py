# File: views/pages/common.py
# Purpose: Shared wizard-page form, status, validator and layout helpers.
# Encoding: UTF-8
"""Shared, reusable helpers for the wizard page modules.

One implementation each for status-label handling, message de-duplication,
input validators, accessibility naming and the two-column section/scroll
layout construction used by every claim page. Imported by the page modules
and re-exported through the ``views/wizard_pages.py`` compatibility facade.
"""

import html
import re

from PySide6.QtCore import QEvent, QPoint, QRegularExpression, Qt, QTimer
from PySide6.QtGui import QRegularExpressionValidator
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)
from drafts.schema import LONG_TEXT_LIMIT
from models.calculations import (
    CalculationError,
    DECIMAL_INPUT_TOKEN,
    MAX_MONETARY_OPERAND,
    format_money,
    parse_decimal,
)
from utils.evidence_library import (
    LAWYER_FEE_QUICK_CLAIM_PATTERN,
    is_lawyer_fee_quick_claim,
)
from views.theme import (
    COLOR_DANGER,
    ERROR_LABEL,
    INFO_LABEL,
    PRIMARY_BUTTON,
    REMINDER_LABEL,
    SECTION_BOX,
    SECONDARY_BUTTON,
    SPACING_LG,
    SPACING_MD,
    SPACING_SM,
)
from views.widgets import DateLineEdit, content_column

# The required-field marker. Labels that carry it are rendered with the marker in
# the danger tone, and the marker never leaks into an accessible name.
_REQUIRED_MARK = "*"

# Width tiers for format-driven inputs. A date or an amount never needs the full
# column, and capping them keeps a row of short fields visually even instead of
# stretching every input to the same edge.
_DATE_FIELD_MAX_WIDTH = 180
_SHORT_FIELD_MAX_WIDTH = 200

# A long placeholder carries guidance ("必填，人工核对确认后的…"), so the cap
# grows to fit it rather than clipping the hint — up to this limit.
_PLACEHOLDER_MAX_WIDTH = 320
#: Padding plus the trailing calendar action, i.e. width the text cannot use.
_FIELD_CHROME_WIDTH = 48


def _required_markup(text):
    """Return *text* as rich text with every required marker tinted."""
    parts = [html.escape(part) for part in text.split(_REQUIRED_MARK)]
    marker = f'<span style="color:{COLOR_DANGER}">{_REQUIRED_MARK}</span>'
    return marker.join(parts)


def required_label(text):
    """Build a form label, tinting its required marker when it has one.

    The original plain text is kept in the ``plainLabelText`` property so
    accessibility naming never has to parse markup.
    """
    label = QLabel(text)
    if _REQUIRED_MARK in text:
        label.setText(_required_markup(text))
        label.setProperty("plainLabelText", text)
    return label


def _with_marker(text, required):
    """Return *text* carrying exactly one required marker, or none."""
    base = text.replace(_REQUIRED_MARK, "")
    if not required:
        return base
    if ":" in base:
        return base.replace(":", f"{_REQUIRED_MARK}:", 1)
    return base + _REQUIRED_MARK


def set_label_text(label, text, required=False):
    """Replace a form label's text, keeping the required marker consistent.

    Used by pages whose wording depends on the selected branch: the marker is
    re-rendered with the new text and the plain text is stored, so accessibility
    naming never has to parse markup.
    """
    text = _with_marker(text, required)
    label.setText(_required_markup(text) if _REQUIRED_MARK in text else text)
    label.setProperty("plainLabelText", text)


def set_required(label, required, field=None):
    """Show or hide the required marker on an existing form label.

    When *field* is supplied, its accessible description is refreshed too:
    whether an input is announced as 必填 can depend on the selected branch
    just like the visible marker does.
    """
    plain = label.property("plainLabelText")
    if not isinstance(plain, str) or not plain:
        plain = label.text()
    set_label_text(label, plain, required)
    if field is not None:
        _set_label_field_accessibility(label, field)


def _apply_field_width_tier(field):
    """Cap format-driven inputs (dates, amounts, phone numbers) to a short width.

    The cap is a maximum, not a fixed width: a field whose placeholder needs more
    room keeps it, so guidance text is never clipped to make the row look tidy.
    """
    if isinstance(field, DateLineEdit):
        cap = _DATE_FIELD_MAX_WIDTH
    elif isinstance(field, QLineEdit):
        validator = field.validator()
        if not isinstance(validator, QRegularExpressionValidator):
            return
        pattern = validator.regularExpression().pattern()
        if pattern not in (_DECIMAL_INPUT_PATTERN.pattern(), _PHONE_INPUT_PATTERN.pattern()):
            return
        cap = _SHORT_FIELD_MAX_WIDTH
    else:
        return

    placeholder = field.placeholderText()
    if placeholder:
        needed = field.fontMetrics().horizontalAdvance(placeholder) + _FIELD_CHROME_WIDTH
        cap = max(cap, min(needed, _PLACEHOLDER_MAX_WIDTH))
    field.setMaximumWidth(cap)


def _set_status(label, text):
    """Set a status label's text and hide it when empty.

    Status labels carry background/border styling, so an empty string would
    otherwise render as a stray coloured box.
    """
    label.setText(text)
    label.setVisible(bool(text))


def _dedup_messages(messages):
    """Remove duplicate messages while preserving order and non-empty values."""
    seen = set()
    result = []
    for msg in messages:
        msg = msg.strip()
        if msg and msg not in seen:
            seen.add(msg)
            result.append(msg)
    return result

# Phone input accepts only digits and the common grouping/prefix characters so
# that obviously invalid text (letters, brackets, etc.) cannot be entered. The
# precise digit-count check happens in PartyPage.validate_parties() so that a
# legitimate landline or extension is not rejected outright.
_PHONE_INPUT_PATTERN = QRegularExpression(r"^[0-9+\-() ]{0,20}$")

# Amount / percentage inputs (元, %, 倍数等) accept a non-negative decimal with up
# to two fraction digits. Empty is allowed so optional fields can stay blank; the
# mandatory check is enforced separately by the ``*`` field marker. Letters and
# leading signs are rejected at the text-entry level.
_DECIMAL_INPUT_PATTERN = QRegularExpression(rf"^(?:{DECIMAL_INPUT_TOKEN})?$")


def _decimal_validator(line_edit):
    """Restrict ``line_edit`` to non-negative decimals (empty allowed)."""
    line_edit.setValidator(QRegularExpressionValidator(_DECIMAL_INPUT_PATTERN, line_edit))


def _set_label_field_accessibility(label, field, prefix=""):
    """Give a labelled text input an explicit, screen-reader-friendly name.

    Qt does not automatically expose a form label as an accessible name, so the
    label text (without its trailing colon) is copied onto the input, prefixed
    by the party number where applicable.  Shared by every form builder here so
    the convention cannot drift between the party cards and the case-fact grids.

    A required marker is dropped from the name (it is punctuation, not a name)
    and announced through the description instead, so the name stays stable for
    both screen readers and the tests that pin it.
    """
    if not isinstance(label, QLabel) or not isinstance(
        field, (QLineEdit, QTextEdit, QPlainTextEdit, QComboBox)
    ):
        return
    plain = label.property("plainLabelText")
    raw = plain if isinstance(plain, str) and plain else label.text()
    required = _REQUIRED_MARK in raw
    label_text = (
        raw.replace(_REQUIRED_MARK, "").replace(":", "").replace("：", "").strip()
    )
    if not label_text:
        return
    name = f"{prefix}{label_text}" if prefix else label_text
    field.setAccessibleName(name)
    field.setAccessibleDescription(f"填写{name}（必填）" if required else f"填写{name}")


def _set_form_accessibility(form, prefix=""):
    """Apply the labelled-input convention to every row of a ``QFormLayout``."""
    for row in range(form.rowCount()):
        label_item = form.itemAt(row, QFormLayout.ItemRole.LabelRole)
        field_item = form.itemAt(row, QFormLayout.ItemRole.FieldRole)
        if label_item is None or field_item is None:
            continue
        _set_label_field_accessibility(label_item.widget(), field_item.widget(), prefix)


def _set_page_form_accessibility(page):
    """Apply the labelled-input convention to every form on a wizard page."""
    for form in page.findChildren(QFormLayout):
        _set_form_accessibility(form)


class _TwoColumnForm:
    """A compact section form that pairs labelled fields two per row.

    It mirrors the ``QFormLayout.addRow`` call pattern used across the case-fact
    pages — ``addRow("标签:", 字段)``, ``addRow("", 说明标签)`` and
    ``addRow(部件)`` all work — but lays two consecutive labelled fields side by
    side so short inputs (dates, amounts, names) do not stretch edge to edge.
    Full-width rows (hints, warnings, button strips) still span the whole grid.

    ``QFormLayout`` cannot expose its label as Qt's accessible name, so this
    grid assigns the accessible name/description itself, using the same
    convention as :func:`_set_label_field_accessibility`.
    """

    _NAMEABLE = (QLineEdit, QTextEdit, QPlainTextEdit)

    def __init__(self, box):
        self.grid = QGridLayout(box)
        self._text_fields = []
        box._section_text_fields = self._text_fields
        self.grid.setContentsMargins(SPACING_MD, SPACING_SM, SPACING_MD, SPACING_MD)
        self.grid.setHorizontalSpacing(SPACING_LG)
        self.grid.setVerticalSpacing(SPACING_MD)
        self.grid.setColumnStretch(1, 1)
        self.grid.setColumnStretch(3, 1)
        self._row = 0
        self._slot = 0

    @staticmethod
    def _as_widget(obj):
        """Return *obj* as a widget, wrapping a bare layout in a container."""
        if isinstance(obj, QWidget):
            return obj
        holder = QWidget()
        holder.setLayout(obj)
        return holder

    def _add_field(self, label_text, field):
        column = self._slot * 2
        if isinstance(label_text, QLabel):
            # A caller-owned QLabel (e.g. a label whose text changes with the
            # selected procedure) is used verbatim instead of being wrapped.
            label = label_text
        else:
            label = required_label(label_text)
        label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.grid.addWidget(label, self._row, column)
        self.grid.addWidget(self._as_widget(field), self._row, column + 1)
        _apply_field_width_tier(field)
        if isinstance(field, self._NAMEABLE):
            _set_label_field_accessibility(label, field)
            self._text_fields.append((label, field))
        if self._slot == 1:
            self._row += 1
            self._slot = 0
        else:
            self._slot = 1

    def _add_full(self, widget):
        if self._slot == 1:
            self._row += 1
            self._slot = 0
        self.grid.addWidget(self._as_widget(widget), self._row, 0, 1, 4)
        _apply_field_width_tier(widget)
        self._row += 1

    def addFullRow(self, label_text, field):
        """Place *label_text* + *field* across all remaining columns of a new row."""
        if self._slot == 1:
            self._row += 1
            self._slot = 0
        if isinstance(label_text, QLabel):
            label = label_text
        else:
            label = required_label(label_text)
        label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.grid.addWidget(label, self._row, 0)
        self.grid.addWidget(self._as_widget(field), self._row, 1, 1, 3)
        _apply_field_width_tier(field)
        if isinstance(field, self._NAMEABLE):
            _set_label_field_accessibility(label, field)
            self._text_fields.append((label, field))
        self._row += 1

    def addRow(self, *args):
        """Add a row, accepting ``(label, field)``, ``("", widget)`` or ``(widget)``."""
        if len(args) == 1:
            self._add_full(args[0])
            return
        label_text, field = args
        if not label_text:
            self._add_full(field)
            return
        self._add_field(label_text, field)


def _section(root, title):
    """Append a titled group box to ``root`` and return its two-column form."""
    box = QGroupBox(title)
    box.setObjectName(SECTION_BOX)
    form = _TwoColumnForm(box)
    root.addWidget(box)
    return form


def add_facts_examples_button(page, form):
    """Append a left-aligned "范例参考" action row to *form*.

    The row opens the shared read-only exemplar dialog for the wizard's current
    case category. The button is never a registered wizard field, so drafts and
    page routing are unaffected by it.
    """
    from views.facts_examples_dialog import FactsExamplesDialog

    button = QPushButton("范例参考")
    button.setObjectName(SECONDARY_BUTTON)
    button.setAccessibleName("事实与理由范例参考")
    button.setAccessibleDescription("查看同类案由的事实与理由写作范例")
    button.clicked.connect(
        lambda: FactsExamplesDialog(page.field("case_type"), page).exec()
    )
    row = QWidget()
    row_layout = QHBoxLayout(row)
    row_layout.setContentsMargins(0, 0, 0, 0)
    row_layout.addWidget(button)
    row_layout.addStretch(1)
    form.addRow("", row)


# Explicit money-placeholder patterns in user-supplied supplement fields.
# Avoid matching ordinary underscores in evidence IDs or filenames (e.g.
# "证据_1", "attachment_01.pdf", "file_name_元.txt").
_AMOUNT_PLACEHOLDER_PATTERN = re.compile(
    r"(?:"
    r"(?:人民币|RMB|rmb|￥|¥)\s*(?:[Xx×＊*]{2,}|[_＿]{2,}|[□▢]{2,})"
    r"|"
    r"(?<![A-Za-z0-9_])(?:[Xx×＊*]{2,}|[_＿]{2,}|[□▢]{2,})\s*(?:万)?元(?![A-Za-z0-9_]|\.[A-Za-z0-9]{1,6}(?![A-Za-z0-9])|器件|素)"
    r"|"
    r"[\[【（(]\s*(?:金额|数额|待填|待补|填写金额|具体金额)\s*[\]】）)]\s*(?:万)?元"
    r")"
)


def find_amount_placeholders(text):
    """Return all unambiguous money-placeholder spans found in *text*."""
    if not text:
        return []
    return [match.group(0) for match in _AMOUNT_PLACEHOLDER_PATTERN.finditer(text)]


def has_amount_placeholder(text):
    """Return whether *text* contains an unambiguous money placeholder."""
    return bool(text and _AMOUNT_PLACEHOLDER_PATTERN.search(text))


_STRICT_AMOUNT_PATTERN = re.compile(r"^\d{1,12}(?:\.\d{1,2})?$")
_LAWYER_FEE_QUICK_CLAIM_PATTERN = LAWYER_FEE_QUICK_CLAIM_PATTERN


def validate_positive_money_amount(raw_text):
    """Validate a complete positive monetary amount with up to 2 decimal places."""
    text = "" if raw_text is None else str(raw_text).strip()
    if not text:
        return None, "请输入律师费金额。"
    if not _STRICT_AMOUNT_PATTERN.match(text):
        return None, "金额格式不正确，请输入正数（最多12位整数和2位小数）。"
    try:
        value = parse_decimal(text, "律师费金额")
    except CalculationError:
        return None, "金额格式不正确，请输入正数（最多12位整数和2位小数）。"
    if value is None or value <= 0:
        return None, "律师费金额必须大于 0。"
    if value > MAX_MONETARY_OPERAND:
        return None, "律师费金额超出支持范围（最多12位整数和2位小数）。"
    return format_money(value), ""


def format_lawyer_fee_claim(liable_party, formatted_amount, basis_text):
    """Format the single-line lawyer-fee claim inserted into ``extra_claims``."""
    return f"判令{liable_party}支付原告律师费人民币{formatted_amount}元（依据：{basis_text}）；"


def normalize_extra_claim_line(line):
    """Normalize trailing punctuation to match ``CaseTemplate._normalized_extra_claims``."""
    text = str(line or "").strip().rstrip("；;。")
    return f"{text}；" if text else ""


def plan_lawyer_fee_claim_update(existing_text, new_claim, *, max_length=LONG_TEXT_LIMIT):
    """Plan how *new_claim* should be merged into *existing_text* safely."""
    return _plan_quick_claim_update(existing_text, new_claim, is_lawyer_fee_quick_claim, max_length)


def _plan_quick_claim_update(existing_text, new_claim, matches_claim, max_length):
    existing = existing_text or ""
    lines = existing.splitlines()
    new_norm = normalize_extra_claim_line(new_claim)
    for line in lines:
        if normalize_extra_claim_line(line) == new_norm:
            return {"action": "duplicate", "text": existing, "matched_line": ""}

    for index, line in enumerate(lines):
        if matches_claim(line):
            updated_lines = list(lines)
            updated_lines[index] = new_claim
            replaced_text = "\n".join(updated_lines)
            if len(replaced_text) > max_length:
                return {"action": "too_long", "text": existing, "matched_line": line.strip()}
            return {"action": "replace", "text": replaced_text, "matched_line": line.strip()}

    if not existing.strip():
        appended_text = new_claim
    else:
        appended_text = f"{existing.rstrip(chr(10)).rstrip(chr(13))}\n{new_claim}"
    if len(appended_text) > max_length:
        return {"action": "too_long", "text": existing, "matched_line": ""}
    return {"action": "append", "text": appended_text, "matched_line": ""}


class LawyerFeeQuickDialog(QDialog):
    """Modal helper dialog for filling a single lawyer-fee claim into ``extra_claims``."""

    def __init__(self, case_type, defendant_names=None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("律师费快捷填写（试点）")
        self.setMinimumWidth(460)
        self.generated_claim = ""

        layout = QVBoxLayout(self)
        layout.setContentsMargins(SPACING_LG, SPACING_LG, SPACING_LG, SPACING_LG)
        layout.setSpacing(SPACING_MD)

        intro_text = (
            "将根据您确认的责任主体、金额和依据生成一条补充诉讼请求，写入“其他诉讼请求”。"
            "律师费是否支持以及具体金额由法院结合合同约定与实际情况认定。"
        )
        if case_type == "property":
            intro_text += "请先确认《物业服务合同》中确有律师费承担约定。"
        elif case_type == "rental":
            intro_text += "请先确认《房屋租赁合同》中确有律师费承担约定。"
        intro = QLabel(intro_text)
        intro.setObjectName(INFO_LABEL)
        intro.setWordWrap(True)
        self.intro_label = intro
        layout.addWidget(intro)

        form = QFormLayout()
        form.setSpacing(SPACING_MD)

        self.party_combo = QComboBox()
        names = [str(name or "").strip() for name in (defendant_names or [])]
        self.multi_defendant_hint = QLabel("")
        self.multi_defendant_hint.setObjectName(INFO_LABEL)
        self.multi_defendant_hint.setWordWrap(True)
        self.multi_defendant_hint.setVisible(False)
        strict_case = case_type in ("property", "rental")
        if len(names) >= 2:
            self.party_combo.addItem("请选择责任主体（无法明确请取消并手动填写）", "")
            for idx, name in enumerate(names, 1):
                if name:
                    value = name if name.startswith("被告") else f"被告{name}"
                    self.party_combo.addItem(f"被告：{name}", value)
                elif not strict_case:
                    self.party_combo.addItem(f"被告{idx}", f"被告{idx}")
            if not strict_case:
                self.party_combo.addItem("被告方（需自行核对各自承担方式）", "被告方")
            self.multi_defendant_hint.setText(
                "当前存在多名被告：如各被告承担方式尚未明确，可点击“取消”并在“其他诉讼请求”中自行填写。"
            )
            self.multi_defendant_hint.setVisible(True)
        else:
            self.party_combo.addItem("被告", "被告")

        self.amount_edit = QLineEdit()
        _decimal_validator(self.amount_edit)
        self.amount_edit.setPlaceholderText("单位：元，如 5000")

        self.basis_combo = QComboBox()
        if case_type == "loan":
            self.basis_combo.addItem("依据借款协议/借条约定", "借款协议约定")
        elif case_type == "property":
            self.basis_combo.addItem("依据物业服务合同约定", "物业服务合同约定")
        elif case_type == "rental":
            self.basis_combo.addItem("依据房屋租赁合同约定", "房屋租赁合同约定")
        else:
            self.basis_combo.addItem("依据双方买卖合同约定", "双方合同约定")
        self.basis_combo.addItem("其他具体依据（请下方填写）", "other")

        self.basis_detail_edit = QLineEdit()
        self.basis_detail_edit.setPlaceholderText(
            "请填写具体条款（如第八条）或其他依据" if strict_case
            else "选填具体条款（如合同第X条）；选择“其他具体依据”时必填"
        )
        self._requires_specific_basis = strict_case
        self._contract_keyword = (
            "物业服务合同" if case_type == "property"
            else ("租赁合同" if case_type == "rental" else "")
        )

        form.addRow("责任主体:", self.party_combo)
        form.addRow("主张金额(元):", self.amount_edit)
        form.addRow("主张依据:", self.basis_combo)
        form.addRow("具体依据说明:", self.basis_detail_edit)
        _set_form_accessibility(form)
        layout.addLayout(form)
        layout.addWidget(self.multi_defendant_hint)

        self.error_label = QLabel("")
        self.error_label.setObjectName(ERROR_LABEL)
        self.error_label.setWordWrap(True)
        self.error_label.setVisible(False)
        layout.addWidget(self.error_label)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        self.cancel_btn = QPushButton("取消")
        self.cancel_btn.setObjectName(SECONDARY_BUTTON)
        self.cancel_btn.clicked.connect(self.reject)
        self.submit_btn = QPushButton("填入请求")
        self.submit_btn.setObjectName(PRIMARY_BUTTON)
        self.submit_btn.setDefault(True)
        self.submit_btn.clicked.connect(self._on_submit)
        btn_row.addWidget(self.cancel_btn)
        btn_row.addWidget(self.submit_btn)
        layout.addLayout(btn_row)

        self.party_combo.currentIndexChanged.connect(lambda *_: _set_status(self.error_label, ""))
        self.basis_combo.currentIndexChanged.connect(lambda *_: _set_status(self.error_label, ""))
        self.amount_edit.textChanged.connect(lambda *_: _set_status(self.error_label, ""))
        self.basis_detail_edit.textChanged.connect(lambda *_: _set_status(self.error_label, ""))

    def _on_submit(self):
        party_data = self.party_combo.currentData()
        if not party_data:
            _set_status(
                self.error_label,
                "多被告情形请先明确责任主体；如无法明确承担方式，请点击“取消”并在“其他诉讼请求”框内自行填写。",
            )
            self.party_combo.setFocus()
            return

        formatted_amount, amount_error = validate_positive_money_amount(self.amount_edit.text())
        if amount_error:
            _set_status(self.error_label, amount_error)
            self.amount_edit.setFocus()
            return

        basis_kind = self.basis_combo.currentData()
        detail = self.basis_detail_edit.text().strip()
        if basis_kind == "other":
            if not detail:
                _set_status(self.error_label, "请填写具体的律师费主张依据。")
                self.basis_detail_edit.setFocus()
                return
            basis_text = detail
        elif self._requires_specific_basis:
            if not detail:
                _set_status(self.error_label, "请填写具体的律师费主张依据。")
                self.basis_detail_edit.setFocus()
                return
            basis_text = (
                detail
                if (self._contract_keyword and self._contract_keyword in detail)
                else f"{basis_kind}（{detail}）"
            )
        else:
            basis_text = detail or basis_kind

        self.generated_claim = format_lawyer_fee_claim(party_data, formatted_amount, basis_text)
        self.accept()


def apply_lawyer_fee_quick_claim(parent, claims_edit, claim_text):
    """Apply a generated lawyer-fee claim to *claims_edit* with dedup, confirm & bound checks."""
    return apply_supplement_quick_claim(parent, claims_edit, claim_text, is_lawyer_fee_quick_claim, "律师费")


def apply_supplement_quick_claim(parent, claims_edit, claim_text, matches_claim, label):
    """Insert or replace one type of generated supplement while preserving other lines."""
    from views import dialogs

    plan = _plan_quick_claim_update(
        claims_edit.toPlainText(), claim_text, matches_claim, LONG_TEXT_LIMIT,
    )
    action = plan["action"]
    if action == "duplicate":
        dialogs.information(parent, "提示", "补充请求中已存在相同条目，无需重复添加。")
        return False
    if action == "too_long":
        dialogs.warning(
            parent,
            "超出长度限制",
            f"写入后“其他诉讼请求”将超过草稿保存上限（{LONG_TEXT_LIMIT} 字），已保留原有内容。",
        )
        return False
    if action == "replace":
        if not dialogs.confirm(
            parent,
            f"替换已有{label}请求",
            f"检测到已有同类{label}请求：\n{plan['matched_line']}\n\n是否替换为新填写的内容？（其余手写请求将保留）",
            positive="替换该条",
            destructive=True,
        ):
            return False
    claims_edit.setPlainText(plan["text"])
    return True


def add_supplement_section(page, root, field_prefix, *, enable_lawyer_fee_quick_fill=False):
    """Append the optional user-supplied claim/fact section to a claim page.

    The section is deliberately separate from the structured inputs: generated
    claims and facts stay authoritative, while these two fields are appended
    verbatim (with claim lines numbered) for details the templates do not cover.
    """
    box = QGroupBox("补充内容（选填）")
    box.setObjectName(SECTION_BOX)
    layout = QVBoxLayout(box)
    layout.setContentsMargins(SPACING_MD, SPACING_SM, SPACING_MD, SPACING_MD)
    layout.setSpacing(SPACING_MD)

    claims_label = QLabel("其他诉讼请求（每行一项）:")
    claims_edit = QPlainTextEdit()
    claims_edit.setPlaceholderText(
        "如：判令被告支付律师费人民币XXX元（请自行核对是否属于本案审理范围）"
    )
    claims_edit.setMaximumHeight(88)
    claims_placeholder_hint = QLabel("")
    claims_placeholder_hint.setObjectName(REMINDER_LABEL)
    claims_placeholder_hint.setWordWrap(True)
    claims_placeholder_hint.setVisible(False)

    facts_label = QLabel("补充事实与理由:")
    facts_edit = QPlainTextEdit()
    facts_edit.setPlaceholderText("可补充结构化字段未覆盖的事实经过或说明。")
    facts_edit.setMaximumHeight(108)
    facts_placeholder_hint = QLabel("")
    facts_placeholder_hint.setObjectName(REMINDER_LABEL)
    facts_placeholder_hint.setWordWrap(True)
    facts_placeholder_hint.setVisible(False)

    def _refresh_claims_placeholder_hint():
        msg = (
            "提醒：检测到疑似未替换的金额占位符，请核对并替换为实际金额（不会阻止保存草稿或导出文书）。"
            if has_amount_placeholder(claims_edit.toPlainText())
            else ""
        )
        _set_status(claims_placeholder_hint, msg)

    def _refresh_facts_placeholder_hint():
        msg = (
            "提醒：补充事实与理由中检测到疑似未替换的金额占位符，请核对并替换为实际金额（不会阻止保存草稿或导出文书）。"
            if has_amount_placeholder(facts_edit.toPlainText())
            else ""
        )
        _set_status(facts_placeholder_hint, msg)

    claims_edit.textChanged.connect(_refresh_claims_placeholder_hint)
    facts_edit.textChanged.connect(_refresh_facts_placeholder_hint)

    hint_text = (
        "说明：补充内容将原样写入文书，不会替换上方按模板生成的请求和事实；"
        "请自行核对事实、金额与法律依据。"
    )
    if field_prefix != "l":
        hint_text += (
            "\n提示：如已向法院预交财产保全申请费，属法定诉讼费用"
            "（《诉讼费用交纳办法》第10、14、29条），可核对是否归入诉讼费用由败诉方负担，"
            "避免与末尾诉讼费请求重复主张；第三方保全担保／保险费须结合合同约定及实付凭证审慎核对。"
        )
    hint = QLabel(hint_text)
    hint.setObjectName(INFO_LABEL)
    hint.setWordWrap(True)

    layout.addWidget(claims_label)
    if enable_lawyer_fee_quick_fill:
        case_type = {"loan": "loan", "c": "contract", "p": "property", "r": "rental"}[field_prefix]
        quick_row = QHBoxLayout()
        quick_row.setContentsMargins(0, 0, 0, 0)
        lawyer_fee_btn = QPushButton("快捷填写：律师费")
        lawyer_fee_btn.setObjectName(SECONDARY_BUTTON)
        lawyer_fee_btn.setAccessibleName("快捷填写律师费诉讼请求")
        quick_row.addWidget(lawyer_fee_btn)
        quick_row.addStretch(1)
        quick_widget = QWidget()
        quick_widget.setLayout(quick_row)
        layout.addWidget(quick_widget)

        def _open_lawyer_fee_quick_fill():
            defendant_names = []
            wizard = page.wizard() if hasattr(page, "wizard") else None
            if wizard is not None and hasattr(wizard, "party_page"):
                party_data = wizard.party_page.get_party_data()
                defendant_names = [
                    str(item.get("name", "") or "").strip()
                    for item in party_data.get("defendants", [])
                ]
            dialog = LawyerFeeQuickDialog(case_type, defendant_names=defendant_names, parent=page)
            if dialog.exec() == QDialog.DialogCode.Accepted and dialog.generated_claim:
                apply_lawyer_fee_quick_claim(page, claims_edit, dialog.generated_claim)

        lawyer_fee_btn.clicked.connect(_open_lawyer_fee_quick_fill)
        page.lawyer_fee_quick_btn = lawyer_fee_btn
        page._open_lawyer_fee_quick_fill = _open_lawyer_fee_quick_fill

    layout.addWidget(claims_edit)
    layout.addWidget(claims_placeholder_hint)
    layout.addWidget(facts_label)
    layout.addWidget(facts_edit)
    layout.addWidget(facts_placeholder_hint)
    layout.addWidget(hint)
    root.addWidget(box)

    # Page attributes are what the draft adapter reads and writes; the wizard
    # fields keep the same values reachable through ``view.field``.
    page.extra_claims = claims_edit
    page.extra_facts = facts_edit
    page.extra_claims_placeholder_hint = claims_placeholder_hint
    page.extra_facts_placeholder_hint = facts_placeholder_hint
    page.supplement_hint = hint
    _set_label_field_accessibility(claims_label, claims_edit)
    _set_label_field_accessibility(facts_label, facts_edit)
    page.registerField(f"{field_prefix}_extra_claims", claims_edit, "plainText")
    page.registerField(f"{field_prefix}_extra_facts", facts_edit, "plainText")
    return claims_edit, facts_edit


def add_collapsible_reference_panel(
    root,
    *,
    group_title,
    expand_label,
    collapse_label,
    accessible_name,
    body_text,
):
    """Append a default-collapsed, page-only reference panel (never saved or exported)."""
    panel = QGroupBox(group_title)
    panel.setObjectName(SECTION_BOX)
    layout = QVBoxLayout(panel)
    layout.setContentsMargins(SPACING_MD, SPACING_SM, SPACING_MD, SPACING_MD)
    layout.setSpacing(SPACING_SM)

    header = QHBoxLayout()
    toggle = QPushButton(expand_label)
    toggle.setObjectName(SECONDARY_BUTTON)
    toggle.setCheckable(True)
    toggle.setChecked(False)
    toggle.setAccessibleName(accessible_name)
    header.addWidget(toggle)
    header.addStretch(1)
    layout.addLayout(header)

    body = QLabel(body_text)
    body.setObjectName(INFO_LABEL)
    body.setWordWrap(True)
    body.setVisible(False)
    layout.addWidget(body)

    def _on_toggled(checked):
        expanded = bool(checked)
        body.setVisible(expanded)
        toggle.setText(collapse_label if expanded else expand_label)

    toggle.toggled.connect(_on_toggled)
    root.addWidget(panel)
    return panel, toggle, body


class _ClaimSectionNavigation(QWidget):
    """Compact opt-in navigation for the top-level sections of a claim form.

    The progress count is deliberately limited to directly labelled, visible,
    editable asterisk-marked text inputs. It is an input-entry aid, not a
    substitute for the page's readiness/eligibility or document validation.
    """

    _REFRESH_EVENTS = {
        QEvent.Type.Show, QEvent.Type.Hide, QEvent.Type.ShowToParent,
        QEvent.Type.HideToParent, QEvent.Type.EnabledChange,
        QEvent.Type.DynamicPropertyChange, QEvent.Type.ReadOnlyChange,
    }

    def __init__(self, scroll, content, sections):
        super().__init__()
        self.setObjectName("claimSectionNavigation")
        self._scroll = scroll
        self._content = content
        self._sections = sections
        self._visible_sections = []
        self._text_fields = [pair for box in sections for pair in getattr(box, "_section_text_fields", ())]
        self._refresh_timer = QTimer(self)
        self._refresh_timer.setSingleShot(True)
        self._refresh_timer.timeout.connect(self.refresh)

        row = QHBoxLayout(self)
        row.setContentsMargins(SPACING_SM, 0, SPACING_SM, 0)
        row.setSpacing(SPACING_MD)
        title = QLabel("章节")
        self.section_combo = QComboBox()
        self.section_combo.setObjectName("claimSectionCombo")
        self.section_combo.setAccessibleName("页内章节定位")
        self.section_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.section_combo.setMinimumContentsLength(10)
        self.section_combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        title.setBuddy(self.section_combo)
        self.jump_btn = QPushButton("跳转")
        self.jump_btn.setObjectName(SECONDARY_BUTTON)
        self.jump_btn.setAutoDefault(False)
        self.jump_btn.setDefault(False)
        self.jump_btn.setAccessibleName("跳转至所选章节")
        self.progress_label = QLabel()
        self.progress_label.setObjectName("claimSectionProgress")
        explanation = "仅统计当前可见、带 * 且可编辑的直接文本输入项是否非空。不包含选择项、明细表或格式及业务校验，不代表已满足生成文书条件。"
        self.progress_label.setToolTip(explanation)
        self.progress_label.setAccessibleDescription(explanation)
        row.addWidget(title)
        row.addWidget(self.section_combo, 1)
        row.addWidget(self.jump_btn)
        row.addWidget(self.progress_label)

        self.section_combo.currentIndexChanged.connect(self._update_selected_description)
        self.jump_btn.clicked.connect(self.jump)
        self.jump_btn.installEventFilter(self)
        self.section_combo.installEventFilter(self)
        # Watch the actual widgets/labels, including dynamic branch markers.
        # Coalesce a branch change's many visibility events into one refresh.
        for box in sections:
            box.installEventFilter(self)
        for label, field in self._text_fields:
            label.installEventFilter(self)
            field.installEventFilter(self)
            field.textChanged.connect(self._schedule_refresh)
        content.installEventFilter(self)
        self.refresh()

    def eventFilter(self, watched, event):
        if (watched in (self.jump_btn, self.section_combo) and event.type() == QEvent.Type.KeyPress
                and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
                and not (watched is self.section_combo and self.section_combo.view().isVisible())):
            if not event.isAutoRepeat():
                self.jump()
            event.accept()
            return True
        if event.type() in self._REFRESH_EVENTS:
            self._schedule_refresh()
        return super().eventFilter(watched, event)

    def _schedule_refresh(self, *_):
        self._refresh_timer.start(0)

    def _update_selected_description(self, *_):
        self.section_combo.setToolTip(self.section_combo.currentText())

    def refresh(self):
        selected_index = self.section_combo.currentIndex()
        selected = self._visible_sections[selected_index] if 0 <= selected_index < len(self._visible_sections) else None
        visible = [box for box in self._sections if box.isVisibleTo(self._content)]
        if visible != self._visible_sections:
            self._visible_sections = visible
            self.section_combo.clear()
            self.section_combo.addItems([box.title() for box in visible])
            if selected in visible:
                self.section_combo.setCurrentIndex(visible.index(selected))
        self.jump_btn.setEnabled(bool(visible))
        self.section_combo.setEnabled(bool(visible))
        self._update_selected_description()

        total = filled = 0
        for label, field in self._text_fields:
            plain = label.property("plainLabelText")
            raw = plain if isinstance(plain, str) else label.text()
            if (_REQUIRED_MARK not in raw or not label.isVisibleTo(self._content)
                    or not field.isVisibleTo(self._content) or not field.isEnabled() or field.isReadOnly()):
                continue
            total += 1
            value = field.text() if isinstance(field, QLineEdit) else field.toPlainText()
            filled += bool(value.strip())
        self.progress_label.setText(f"当前必填文本：已填 {filled}/{total}（不代表通过）")

    def jump(self):
        # Recheck visibility in case a branch was switched just before the click.
        self.refresh()
        index = self.section_combo.currentIndex()
        if not 0 <= index < len(self._visible_sections):
            return
        section = self._visible_sections[index]
        # Put keyboard users into the chosen section instead of leaving focus
        # on the top-of-page toolbar. This only focuses, never edits a field.
        for field in section.findChildren(QWidget):
            if (field.isVisibleTo(section) and field.isEnabled()
                    and field.focusPolicy() & Qt.FocusPolicy.TabFocus):
                field.setFocus(Qt.FocusReason.OtherFocusReason)
                break
        # Anchor the section heading, not the center of a potentially tall box.
        y = section.mapTo(self._content, QPoint()).y()
        self._scroll.verticalScrollBar().setValue(y)


def _wrap_in_scroll(root_layout, *, section_navigation=False):
    """Wrap *root_layout* in a resizable QScrollArea inside the content column.

    Only claim pages opt into the shared compact chapter navigation. Other
    scrollable pages retain the original layout and behaviour.
    """
    sections = [root_layout.itemAt(i).widget() for i in range(root_layout.count())]
    sections = [box for box in sections if isinstance(box, QGroupBox) and box.title()]
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QScrollArea.Shape.NoFrame)
    # Keep sections at natural height; do not enlarge the last section.
    root_layout.addStretch(1)
    content = QWidget()
    content.setLayout(root_layout)
    scroll.setWidget(content)

    column = QVBoxLayout()
    column.setContentsMargins(0, 0, 0, 0)
    if section_navigation and sections:
        column.setSpacing(SPACING_SM)
        column.addWidget(_ClaimSectionNavigation(scroll, content, sections))
    column.addWidget(scroll, 1)
    return content_column(column)
