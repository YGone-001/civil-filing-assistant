# File: views/theme.py
# Purpose: Centralized visual theme (colors, spacing, typography, QSS, proxy style)
# Encoding: UTF-8
"""Single source of truth for the application's look and feel.

Pages must not sprinkle inline colours or font sizes. Instead they set a
semantic ``objectName`` on their widgets (e.g. ``WARNING_LABEL``) and this
module's global stylesheet provides the visual treatment. This keeps the palette
cohesive, restrained and accessible across every wizard page.

Design language ("卷宗青墨"): deep slate-teal ink over cool paper-desk neutrals,
with a restrained seal-red accent (<2%), clear typographic hierarchy, and
crisp custom checkbox/calendar controls.
"""

from PySide6.QtCore import QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QApplication, QProxyStyle, QStyle

# --------------------------------------------------------------------------- #
# Semantic color tokens (low-saturation, single ink + restrained seal accent)
# --------------------------------------------------------------------------- #

COLOR_PRIMARY = "#164E63"          # main buttons, active step, links
COLOR_PRIMARY_HOVER = "#0F3A4A"
COLOR_PRIMARY_HOVER_SOFT = "#1B5E75"  # gentle hover lift for solid buttons
COLOR_PRIMARY_SOFT = "#E7F1F5"     # primary-tinted surface
COLOR_SECONDARY_BG = "#EDF1F5"     # secondary buttons / muted surfaces
COLOR_SECONDARY_BORDER = "#C5D0DC"

COLOR_DANGER = "#B42318"           # destructive actions, errors
COLOR_DANGER_HOVER = "#8E1C13"
COLOR_WARNING = "#9A5B04"          # reminders / cautions
COLOR_WARNING_BG = "#FBF4E4"
COLOR_REMINDER = "#5B4689"         # non-blocking action reminders
COLOR_REMINDER_BG = "#F1EEF8"
COLOR_ERROR = "#B42318"
COLOR_ERROR_BG = "#FBECEB"
COLOR_SUCCESS = "#266D45"
COLOR_SUCCESS_BG = "#EAF5EE"
COLOR_INFO = "#164E63"
COLOR_INFO_BG = "#E7F1F5"

COLOR_TEXT = "#111827"             # primary ink text
COLOR_TEXT_SECONDARY = "#4B5563"   # secondary text / toolbar actions
COLOR_TEXT_MUTED = "#5B6B7A"       # captions / subtle hints (>= 4.5:1 on the page surface)
COLOR_BORDER = "#D8E0E8"           # cards, chips and other structural edges
COLOR_DIVIDER = "#E6ECF1"
COLOR_BACKGROUND = "#F2F4F7"       # cool desk surface
COLOR_SURFACE_SUBTLE = "#F8FAFC"   # inset surface
COLOR_SUGGESTED_ROW_BG = "#F3F7FB"
COLOR_WHITE = "#FFFFFF"

# Keyboard focus ring: a 2px primary outline applied consistently to inputs,
# buttons and selectable cards so keyboard users never lose their place.
COLOR_FOCUS = COLOR_PRIMARY
FOCUS_BORDER_WIDTH = 2

# --------------------------------------------------------------------------- #
# Typography / spacing / radius tokens
# --------------------------------------------------------------------------- #

FONT_FAMILY = (
    '"Microsoft YaHei UI", "Microsoft YaHei", "PingFang SC", '
    '"Noto Sans CJK SC", "Source Han Sans SC", sans-serif'
)

FONT_SIZE_HERO = 24
FONT_SIZE_TITLE = 21
FONT_SIZE_SUBTITLE = 15
FONT_SIZE_BODY = 14
FONT_SIZE_CAPTION = 12

SPACING_XS = 2
SPACING_SM = 4
SPACING_MD = 8
SPACING_LG = 16
SPACING_XL = 24

RADIUS_SM = 6
RADIUS_MD = 10
RADIUS_LG = 14

# Layout: every page's content lives in a centered column capped at this width;
# the split-pane export workbench uses a slightly wider cap on large monitors.
CONTENT_MAX_WIDTH = 1040
EXPORT_MAX_WIDTH = 1240

# --------------------------------------------------------------------------- #
# Semantic objectName identifiers (used by APP_STYLESHEET)
# --------------------------------------------------------------------------- #

PRIMARY_BUTTON = "primaryButton"
SECONDARY_BUTTON = "secondaryButton"
DANGER_BUTTON = "dangerButton"

INFO_LABEL = "infoLabel"
REMINDER_LABEL = "reminderLabel"
WARNING_LABEL = "warningLabel"
ERROR_LABEL = "errorLabel"
SUCCESS_LABEL = "successLabel"
HINT_LABEL = "hintLabel"
REFERENCE_LABEL = "referenceLabel"

TOAST = "toastWidget"
TOAST_TITLE = "toastTitle"
TOAST_BODY = "toastBody"

DEMO_BADGE = "demoBadge"
STEP_INDICATOR = "stepIndicator"
STEP_CHIP = "stepChip"
STEP_CONNECTOR = "stepConnector"
CASE_CONTEXT_LABEL = "caseContextLabel"
HEADER_DIVIDER = "headerDivider"
TITLE_HEADER_ROW = "titleHeaderRow"

HERO_CARD = "heroCard"
HERO_LEAD = "heroLead"
TRUST_STRIP = "trustStrip"
QUICK_CASE_CHIP = "quickCaseChip"

DOC_CARD = "docCard"
DOC_CARD_ICON = "docCardIcon"
DOC_CARD_TITLE = "docCardTitle"
DOC_CARD_DESC = "docCardDesc"
CASE_CARD = "caseCard"
CASE_CARD_SELECTED = "caseCardSelected"
CASE_CARD_BADGE = "caseCardBadge"
CASE_CARD_TITLE = "caseCardTitle"
CASE_CARD_DESC = "caseCardDesc"
CASE_CARD_META = "caseCardMeta"
CASE_GROUP_HEADER = "caseGroupHeader"

PARTY_CARD = "partyCard"
SEGMENT_CONTAINER = "segmentContainer"
SEGMENT_BUTTON = "segmentButton"
PARTY_COLLAPSE_BTN = "partyCollapseBtn"
PARTY_SUMMARY_LABEL = "partySummaryLabel"
PARTY_SUBDIVIDER = "partySubdivider"
INLINE_LINK_BTN = "inlineLinkBtn"

PREVIEW_PANE = "previewPane"
PREVIEW_TAB_BTN = "previewTabBtn"
PREVIEW_BROWSER = "previewBrowser"
EXPORT_DOC_ROW = "exportDocRow"

PAGE_LEAD = "pageLead"
SECTION_LABEL = "sectionLabel"
SECTION_BOX = "sectionBox"
PAGE_CONTENT_COLUMN = "pageContentColumn"
PAGE_TITLE_LABEL = "pageTitleLabel"
DRAFT_ACTION_BAR = "draftActionBar"


# --------------------------------------------------------------------------- #
# Custom proxy style (crisp anti-aliased checkbox checkmark)
# --------------------------------------------------------------------------- #


class DossierProxyStyle(QProxyStyle):
    """Wrap Fusion to paint crisp, theme-coloured checkmarks inside QCheckBox."""

    def __init__(self, base="Fusion"):
        super().__init__(base)

    def pixelMetric(self, metric, option=None, widget=None):
        # The radio indicator used to be sized by its stylesheet rule (16px +
        # 2px border). QRadioButton is now custom-painted like the checkbox, so
        # keep the same 18px outer footprint from the base style metrics.
        if metric in (
            QStyle.PixelMetric.PM_ExclusiveIndicatorWidth,
            QStyle.PixelMetric.PM_ExclusiveIndicatorHeight,
        ):
            return 18
        return super().pixelMetric(metric, option, widget)

    def drawPrimitive(self, element, option, painter, widget=None):
        if element == QStyle.PrimitiveElement.PE_IndicatorCheckBox:
            self._draw_checkbox_indicator(option, painter)
            return
        if element == QStyle.PrimitiveElement.PE_IndicatorRadioButton:
            self._draw_radio_indicator(option, painter)
            return
        super().drawPrimitive(element, option, painter, widget)

    @staticmethod
    def _draw_radio_indicator(option, painter):
        """Paint the radio indicator so its keyboard focus ring matches checkboxes."""
        rect = option.rect
        size = min(18, rect.width(), rect.height())
        box = QRect(
            rect.x() + (rect.width() - size) // 2,
            rect.y() + (rect.height() - size) // 2,
            size,
            size,
        )
        enabled = bool(option.state & QStyle.StateFlag.State_Enabled)
        checked = bool(option.state & QStyle.StateFlag.State_On)
        hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)
        focused = bool(option.state & QStyle.StateFlag.State_HasFocus)

        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        if not enabled:
            border = QColor(COLOR_BORDER)
            fill = QColor(COLOR_SECONDARY_BG)
            dot = QColor(COLOR_TEXT_MUTED)
        else:
            border = QColor(COLOR_PRIMARY if checked or hovered else COLOR_SECONDARY_BORDER)
            fill = QColor(COLOR_WHITE)
            dot = QColor(COLOR_PRIMARY)

        painter.setBrush(fill)
        painter.setPen(QPen(border, 1.2))
        painter.drawEllipse(QRectF(box.adjusted(1, 1, -1, -1)))

        if checked:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(dot)
            painter.drawEllipse(QRectF(box.adjusted(5, 5, -5, -5)))

        if focused:
            focus_pen = QPen(QColor(COLOR_FOCUS), FOCUS_BORDER_WIDTH)
            painter.setPen(focus_pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(QRectF(box).adjusted(-2, -2, 2, 2))

        painter.restore()

    @staticmethod
    def _draw_checkbox_indicator(option, painter):
        rect = option.rect
        size = min(16, rect.width(), rect.height())
        box = QRect(
            rect.x() + (rect.width() - size) // 2,
            rect.y() + (rect.height() - size) // 2,
            size,
            size,
        )
        enabled = bool(option.state & QStyle.StateFlag.State_Enabled)
        checked = bool(option.state & QStyle.StateFlag.State_On)
        indeterminate = bool(option.state & QStyle.StateFlag.State_NoChange)
        hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)
        focused = bool(option.state & QStyle.StateFlag.State_HasFocus)

        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        if checked or indeterminate:
            if not enabled:
                fill = QColor(COLOR_SECONDARY_BG)
                border = QColor(COLOR_BORDER)
                tick = QColor(COLOR_TEXT_MUTED)
            else:
                fill = QColor(COLOR_PRIMARY_HOVER_SOFT if hovered else COLOR_PRIMARY)
                border = fill
                tick = QColor(COLOR_WHITE)
        else:
            fill = QColor(COLOR_SECONDARY_BG if not enabled else COLOR_WHITE)
            if not enabled:
                border = QColor(COLOR_BORDER)
            elif hovered:
                border = QColor(COLOR_PRIMARY)
            else:
                border = QColor(COLOR_SECONDARY_BORDER)
            tick = None

        painter.setBrush(fill)
        painter.setPen(QPen(border, 1.2))
        painter.drawRoundedRect(box.adjusted(1, 1, -1, -1), 4, 4)

        if tick is not None:
            pen = QPen(tick, 1.8)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            if indeterminate:
                y = box.center().y() + 0.5
                painter.drawLine(QPointF(box.left() + 4.0, y), QPointF(box.right() - 4.0, y))
            else:
                path = QPainterPath()
                path.moveTo(box.left() + 4.0, box.top() + 8.3)
                path.lineTo(box.left() + 6.9, box.top() + 11.2)
                path.lineTo(box.left() + 12.2, box.top() + 5.0)
                painter.drawPath(path)

        if focused:
            # The indicator is custom-painted, so the base style's focus cue is
            # not available; draw the same 2px ring the inputs and buttons use.
            focus_pen = QPen(QColor(COLOR_FOCUS), FOCUS_BORDER_WIDTH)
            focus_pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            painter.setPen(focus_pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(box.adjusted(-2, -2, 2, 2), 5, 5)

        painter.restore()


# --------------------------------------------------------------------------- #
# Global stylesheet
# --------------------------------------------------------------------------- #

APP_STYLESHEET = f"""
QWidget {{
    color: {COLOR_TEXT};
    font-family: {FONT_FAMILY};
    font-size: {FONT_SIZE_BODY}px;
}}

QWidget#wizardBody {{
    background-color: {COLOR_BACKGROUND};
}}

/* ---- Transparent scroll areas blend cleanly with page canvas ---- */
QScrollArea {{
    background: transparent;
    border: none;
}}

QScrollArea > QWidget > QWidget {{
    background: transparent;
}}

/* ---- Wizard header (title / subtitle) ---- */
QWizard {{
    background-color: {COLOR_BACKGROUND};
}}

QWizard QLabel#qt_wizard_title {{
    font-size: {FONT_SIZE_TITLE}px;
    font-weight: 700;
    color: {COLOR_TEXT};
}}

QWizard QLabel#qt_wizard_subtitle {{
    font-size: {FONT_SIZE_CAPTION}px;
    color: {COLOR_TEXT_MUTED};
}}

/* ---- In-column page heading ----------------------------------------------
   Qt's ModernStyle draws the page title in a full-width banner that cannot be
   inset to match the centered content column, so the banner is suppressed and
   the heading is rendered inside the column instead. */
QLabel#{PAGE_TITLE_LABEL} {{
    font-size: {FONT_SIZE_TITLE}px;
    font-weight: 700;
    color: {COLOR_TEXT};
}}

QWidget#{HEADER_DIVIDER} {{
    background-color: {COLOR_DIVIDER};
    border: none;
    max-height: 1px;
    min-height: 1px;
}}

/* ---- Top utility bar (ghost buttons in header row) ---- */
QWidget#{DRAFT_ACTION_BAR} QPushButton#{SECONDARY_BUTTON} {{
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: {RADIUS_SM}px;
    padding: 4px 10px;
    min-height: 20px;
    font-size: 13px;
    color: {COLOR_TEXT_SECONDARY};
}}

QWidget#{DRAFT_ACTION_BAR} QPushButton#{SECONDARY_BUTTON}:hover {{
    background-color: {COLOR_PRIMARY_SOFT};
    border-color: transparent;
    color: {COLOR_PRIMARY};
}}

QWidget#{DRAFT_ACTION_BAR} QPushButton#{SECONDARY_BUTTON}:focus {{
    border: {FOCUS_BORDER_WIDTH}px solid {COLOR_FOCUS};
    padding: 3px 9px;
}}

/* ---- Base input controls ---- */
QLineEdit, QComboBox, QTextEdit, QPlainTextEdit, QTableWidget {{
    border: 1px solid {COLOR_BORDER};
    border-radius: {RADIUS_SM}px;
    padding: 7px {SPACING_MD}px;
    background-color: {COLOR_WHITE};
    selection-background-color: {COLOR_PRIMARY};
    selection-color: {COLOR_WHITE};
    color: {COLOR_TEXT};
}}

QLineEdit:hover, QComboBox:hover, QTextEdit:hover, QPlainTextEdit:hover,
QTableWidget:hover {{
    border-color: {COLOR_SECONDARY_BORDER};
}}

QLineEdit:focus, QComboBox:focus, QTextEdit:focus, QPlainTextEdit:focus,
QTableWidget:focus {{
    border: {FOCUS_BORDER_WIDTH}px solid {COLOR_FOCUS};
    background-color: {COLOR_WHITE};
    padding: 6px {SPACING_MD - 1}px;
}}

QLineEdit:disabled, QComboBox:disabled, QTextEdit:disabled, QPlainTextEdit:disabled {{
    color: {COLOR_TEXT_MUTED};
    background-color: {COLOR_SECONDARY_BG};
}}

/* Reserve a comfortable drop-down target. Defining a border/background here
   makes Qt style the subcontrol itself and suppresses the native Fusion arrow.
   Keep the platform arrow so users can distinguish a choice from free entry. */
QComboBox::drop-down {{
    width: {SPACING_XL}px;
}}

QComboBox QAbstractItemView {{
    border: 1px solid {COLOR_BORDER};
    border-radius: {RADIUS_SM}px;
    background-color: {COLOR_WHITE};
    selection-background-color: {COLOR_PRIMARY_SOFT};
    selection-color: {COLOR_TEXT};
    outline: none;
}}

/* ---- Calendar popup skin ---- */
QCalendarWidget {{
    background-color: {COLOR_WHITE};
    border: 1px solid {COLOR_BORDER};
}}

QCalendarWidget QWidget#qt_calendar_navigationbar {{
    background-color: {COLOR_PRIMARY};
    padding: 4px;
}}

QCalendarWidget QToolButton {{
    color: {COLOR_WHITE};
    background-color: transparent;
    border: none;
    border-radius: 4px;
    padding: 4px 6px;
    font-weight: 600;
}}

QCalendarWidget QToolButton:hover {{
    background-color: {COLOR_PRIMARY_HOVER_SOFT};
}}

QCalendarWidget QSpinBox {{
    color: {COLOR_WHITE};
    background-color: {COLOR_PRIMARY_HOVER};
    border: none;
    border-radius: 4px;
    padding: 2px 4px;
}}

QCalendarWidget QAbstractItemView:enabled {{
    background-color: {COLOR_WHITE};
    color: {COLOR_TEXT};
    selection-background-color: {COLOR_PRIMARY};
    selection-color: {COLOR_WHITE};
}}

/* ---- Checkboxes / radio buttons ---- */
QCheckBox, QRadioButton {{
    spacing: {SPACING_MD}px;
    color: {COLOR_TEXT};
}}

/* QRadioButton's indicator is custom-painted by DossierProxyStyle (like the
   checkbox) so the base style cannot draw over it and the keyboard focus ring
   can be shared with the other controls. */

/* ---- Group boxes ---- */
QGroupBox {{
    border: 1px solid {COLOR_BORDER};
    border-radius: {RADIUS_MD}px;
    margin-top: 14px;
    padding: {SPACING_LG}px 12px 12px 12px;
    background-color: {COLOR_WHITE};
    font-weight: 600;
}}

QGroupBox::title {{
    subcontrol-origin: margin;
    left: 14px;
    padding: 0 6px;
    color: {COLOR_TEXT};
    font-size: {FONT_SIZE_SUBTITLE}px;
}}

/* Numbered form sections keep a crisp primary accent on their headings. */
QGroupBox#{SECTION_BOX}::title {{
    color: {COLOR_PRIMARY};
    font-weight: 700;
    font-size: {FONT_SIZE_SUBTITLE}px;
}}

/* ---- Buttons: default (secondary) / primary / danger ---- */
QPushButton {{
    border: 1px solid {COLOR_SECONDARY_BORDER};
    border-radius: {RADIUS_SM}px;
    padding: 7px {SPACING_LG}px;
    min-height: 20px;
    background-color: {COLOR_WHITE};
    color: {COLOR_TEXT};
}}

QPushButton:hover {{
    border-color: {COLOR_PRIMARY};
    background-color: {COLOR_PRIMARY_SOFT};
}}

QPushButton:focus {{
    border: {FOCUS_BORDER_WIDTH}px solid {COLOR_FOCUS};
    padding: 6px {SPACING_LG - 1}px;
}}

QPushButton:pressed {{
    background-color: {COLOR_SECONDARY_BG};
}}

QPushButton:disabled {{
    color: {COLOR_TEXT_MUTED};
    background-color: {COLOR_SECONDARY_BG};
    border-color: {COLOR_BORDER};
}}

QPushButton#{PRIMARY_BUTTON} {{
    background-color: {COLOR_PRIMARY};
    border: 1px solid {COLOR_PRIMARY};
    color: {COLOR_WHITE};
    font-weight: 600;
    padding: 7px {SPACING_XL}px;
}}

QPushButton#{PRIMARY_BUTTON}:hover {{
    background-color: {COLOR_PRIMARY_HOVER_SOFT};
    border-color: {COLOR_PRIMARY_HOVER_SOFT};
}}

QPushButton#{PRIMARY_BUTTON}:pressed {{
    background-color: {COLOR_PRIMARY_HOVER};
    border-color: {COLOR_PRIMARY_HOVER};
}}

QPushButton#{PRIMARY_BUTTON}:focus {{
    border: {FOCUS_BORDER_WIDTH}px solid {COLOR_FOCUS};
    padding: 6px {SPACING_XL - 1}px;
}}

QPushButton#{PRIMARY_BUTTON}:disabled {{
    background-color: {COLOR_SECONDARY_BG};
    border-color: {COLOR_BORDER};
    color: {COLOR_TEXT_MUTED};
}}

QPushButton#{DANGER_BUTTON} {{
    background-color: {COLOR_WHITE};
    border: 1px solid {COLOR_DANGER};
    color: {COLOR_DANGER};
}}

QPushButton#{DANGER_BUTTON}:hover {{
    background-color: {COLOR_ERROR_BG};
    border-color: {COLOR_DANGER};
}}

QPushButton#{DANGER_BUTTON}:pressed {{
    background-color: {COLOR_DANGER};
    color: {COLOR_WHITE};
}}

QPushButton#{DANGER_BUTTON}:disabled {{
    background-color: {COLOR_SECONDARY_BG};
    border-color: {COLOR_BORDER};
    color: {COLOR_TEXT_MUTED};
}}

/* ---- Inline link / collapse utility buttons ---- */
QPushButton#{INLINE_LINK_BTN}, QPushButton#{PARTY_COLLAPSE_BTN} {{
    background-color: transparent;
    border: 1px solid {COLOR_BORDER};
    border-radius: {RADIUS_SM}px;
    padding: 3px 10px;
    min-height: 18px;
    font-size: {FONT_SIZE_CAPTION}px;
    color: {COLOR_PRIMARY};
}}

QPushButton#{INLINE_LINK_BTN}:hover, QPushButton#{PARTY_COLLAPSE_BTN}:hover {{
    background-color: {COLOR_PRIMARY_SOFT};
    border-color: {COLOR_PRIMARY};
}}

QPushButton#{INLINE_LINK_BTN}:focus, QPushButton#{PARTY_COLLAPSE_BTN}:focus {{
    border: {FOCUS_BORDER_WIDTH}px solid {COLOR_FOCUS};
    padding: 2px 9px;
}}

/* ---- Status labels (calm info/reminder vs sharp warning/error) ---- */
QLabel#{INFO_LABEL}, QLabel#{REMINDER_LABEL}, QLabel#{WARNING_LABEL},
QLabel#{ERROR_LABEL}, QLabel#{SUCCESS_LABEL}, QTextEdit#{SUCCESS_LABEL} {{
    border-radius: {RADIUS_SM}px;
    padding: {SPACING_MD}px 14px;
}}

QLabel#{INFO_LABEL} {{
    color: {COLOR_INFO};
    background-color: {COLOR_INFO_BG};
    border: 1px solid {COLOR_BORDER};
    border-left: 3px solid {COLOR_INFO};
}}

QLabel#{REMINDER_LABEL} {{
    color: {COLOR_REMINDER};
    background-color: {COLOR_REMINDER_BG};
    border: 1px solid {COLOR_BORDER};
    border-left: 3px solid {COLOR_REMINDER};
}}

QLabel#{WARNING_LABEL} {{
    color: {COLOR_WARNING};
    background-color: {COLOR_WARNING_BG};
    border: 1px solid #EBD39E;
    border-left: 4px solid {COLOR_WARNING};
}}

QLabel#{ERROR_LABEL} {{
    color: {COLOR_ERROR};
    background-color: {COLOR_ERROR_BG};
    border: 1px solid #EBC1BD;
    border-left: 4px solid {COLOR_ERROR};
}}

QLabel#{SUCCESS_LABEL}, QTextEdit#{SUCCESS_LABEL} {{
    color: {COLOR_SUCCESS};
    background-color: {COLOR_SUCCESS_BG};
    border: 1px solid #BEE0CB;
    border-left: 4px solid {COLOR_SUCCESS};
}}

/* Borderless helper hint (avoids callout fatigue for routine guidance). */
QLabel#{HINT_LABEL} {{
    color: {COLOR_TEXT_MUTED};
    font-size: 13px;
    background: transparent;
    border: none;
    padding: 2px 0;
}}

/* Reference content that already sits inside its own group box: readable
   secondary text without a second filled panel around it. */
QLabel#{REFERENCE_LABEL}, QTextEdit#{REFERENCE_LABEL} {{
    color: {COLOR_TEXT_SECONDARY};
    background: transparent;
    border: none;
    padding: 0;
}}

/* ---- Transient toast (non-blocking confirmation) ---- */
QWidget#{TOAST} {{
    background-color: {COLOR_TEXT};
    border-radius: {RADIUS_MD}px;
}}

QLabel#{TOAST_TITLE} {{
    color: {COLOR_WHITE};
    font-size: {FONT_SIZE_BODY}px;
    font-weight: 600;
}}

QLabel#{TOAST_BODY} {{
    color: {COLOR_SECONDARY_BG};
    font-size: 13px;
}}

/* ---- Demo-mode badge ---- */
QLabel#{DEMO_BADGE} {{
    color: {COLOR_WARNING};
    background-color: {COLOR_WARNING_BG};
    border: 1px solid {COLOR_WARNING};
    border-radius: {RADIUS_SM}px;
    padding: {SPACING_SM}px {SPACING_MD}px;
    font-weight: 600;
    font-size: {FONT_SIZE_CAPTION}px;
}}

/* ---- Step indicator ---- */
QWidget#{STEP_INDICATOR} {{
    background: transparent;
}}

QLabel#{STEP_CHIP} {{
    color: {COLOR_TEXT_MUTED};
    border: 1px solid {COLOR_BORDER};
    border-radius: {RADIUS_LG}px;
    padding: 3px 12px;
    background-color: {COLOR_WHITE};
    font-size: 13px;
}}

QLabel#{STEP_CHIP}[stepState="current"] {{
    color: {COLOR_WHITE};
    background-color: {COLOR_PRIMARY};
    border-color: {COLOR_PRIMARY};
    font-weight: 600;
}}

QLabel#{STEP_CHIP}[stepState="done"] {{
    color: {COLOR_INFO};
    border-color: {COLOR_BORDER};
    background-color: {COLOR_PRIMARY_SOFT};
}}

/* A completed step is a back-navigation target: hover and keyboard focus have
   to say so, otherwise the chip still reads as a passive label. */
QLabel#{STEP_CHIP}[stepState="done"]:hover {{
    border-color: {COLOR_PRIMARY};
}}

QLabel#{STEP_CHIP}:focus {{
    border: {FOCUS_BORDER_WIDTH}px solid {COLOR_FOCUS};
    padding: 2px 11px;
}}

QLabel#{STEP_CONNECTOR} {{
    background-color: {COLOR_BORDER};
    border: none;
    border-radius: 1px;
}}

QLabel#{STEP_CONNECTOR}[stepState="done"] {{
    background-color: {COLOR_PRIMARY};
}}

QLabel#{CASE_CONTEXT_LABEL} {{
    color: {COLOR_PRIMARY};
    background-color: {COLOR_PRIMARY_SOFT};
    border: 1px solid {COLOR_BORDER};
    border-radius: {RADIUS_LG}px;
    font-size: {FONT_SIZE_CAPTION}px;
    font-weight: 600;
    padding: 3px 10px;
}}

/* ---- Welcome hero & quick entry ---- */
QWidget#{HERO_CARD} {{
    background: transparent;
}}

QLabel#{HERO_LEAD} {{
    font-size: {FONT_SIZE_SUBTITLE}px;
    color: {COLOR_TEXT_SECONDARY};
}}

QLabel#{TRUST_STRIP} {{
    color: {COLOR_TEXT_SECONDARY};
    background-color: {COLOR_SURFACE_SUBTLE};
    border: 1px solid {COLOR_BORDER};
    border-left: 3px solid {COLOR_PRIMARY};
    border-radius: {RADIUS_SM}px;
    padding: {SPACING_MD}px 12px;
    font-size: 13px;
}}

QPushButton#{QUICK_CASE_CHIP} {{
    text-align: left;
    background-color: {COLOR_WHITE};
    border: 1px solid {COLOR_BORDER};
    border-radius: {RADIUS_SM}px;
    padding: 6px 10px;
    min-height: 22px;
    font-size: 13px;
    color: {COLOR_TEXT};
}}

QPushButton#{QUICK_CASE_CHIP}:hover {{
    border-color: {COLOR_PRIMARY};
    background-color: {COLOR_PRIMARY_SOFT};
    color: {COLOR_PRIMARY};
}}

QPushButton#{QUICK_CASE_CHIP}:focus {{
    border: {FOCUS_BORDER_WIDTH}px solid {COLOR_FOCUS};
    padding: 5px 9px;
}}

/* ---- Document cards ---- */
QWidget#{DOC_CARD} {{
    background-color: {COLOR_WHITE};
    border: 1px solid {COLOR_BORDER};
    border-left: 3px solid {COLOR_PRIMARY};
    border-radius: {RADIUS_MD}px;
    padding: {SPACING_MD}px;
}}

QWidget#{DOC_CARD}[tabActive="false"] {{
    border-left-color: {COLOR_BORDER};
}}

QWidget#{DOC_CARD}[tabActive="true"], QWidget#{DOC_CARD}[tabActive="false"]:hover {{
    background-color: {COLOR_PRIMARY_SOFT};
    border-color: {COLOR_PRIMARY};
}}

QWidget#{DOC_CARD}[tabActive]:focus {{
    border: {FOCUS_BORDER_WIDTH}px solid {COLOR_FOCUS};
}}

QLabel#{DOC_CARD_ICON} {{
    font-size: {FONT_SIZE_SUBTITLE}px;
    font-weight: 700;
    color: {COLOR_PRIMARY};
    background-color: {COLOR_PRIMARY_SOFT};
    border-radius: {RADIUS_SM}px;
}}

QLabel#{DOC_CARD_TITLE} {{
    font-weight: 600;
    color: {COLOR_TEXT};
}}

QLabel#{DOC_CARD_DESC} {{
    color: {COLOR_TEXT_MUTED};
    font-size: {FONT_SIZE_CAPTION}px;
}}

/* ---- Page lead (intro subtitle) ---- */
QLabel#{PAGE_LEAD} {{
    font-size: {FONT_SIZE_BODY}px;
    color: {COLOR_TEXT_SECONDARY};
}}

/* ---- Section heading (party/group labels) ---- */
QLabel#{SECTION_LABEL} {{
    font-size: {FONT_SIZE_SUBTITLE}px;
    font-weight: 700;
    color: {COLOR_PRIMARY};
}}

QLabel#{CASE_GROUP_HEADER} {{
    font-size: 13px;
    font-weight: 700;
    color: {COLOR_TEXT_SECONDARY};
    padding: 4px 2px 0 2px;
}}

/* ---- Case selection cards ----
   Hover, keyboard focus and selection are deliberately distinct: hover only
   tints the left accent, keyboard focus draws the 2px focus ring, and the
   selected card combines a 2px primary border, a tinted surface and a bold
   title so selection never relies on colour alone. */
QPushButton#{CASE_CARD} {{
    text-align: left;
    background-color: {COLOR_WHITE};
    border: 1px solid {COLOR_BORDER};
    border-left: 3px solid {COLOR_BORDER};
    border-radius: {RADIUS_MD}px;
    padding: {SPACING_MD}px {SPACING_LG}px;
    min-height: 44px;
    color: {COLOR_TEXT};
}}

QPushButton#{CASE_CARD}:hover {{
    background-color: {COLOR_WHITE};
    border: 1px solid {COLOR_PRIMARY};
    border-left: 4px solid {COLOR_PRIMARY};
    padding: {SPACING_MD}px {SPACING_LG - 1}px;
}}

QPushButton#{CASE_CARD}:focus {{
    border: {FOCUS_BORDER_WIDTH}px solid {COLOR_FOCUS};
    background-color: {COLOR_WHITE};
    padding: {SPACING_MD - 1}px {SPACING_LG - 1}px;
}}

QPushButton#{CASE_CARD}[caseCardSelected="true"] {{
    border: {FOCUS_BORDER_WIDTH}px solid {COLOR_PRIMARY};
    background-color: {COLOR_PRIMARY_SOFT};
    padding: {SPACING_MD - 1}px {SPACING_LG - 1}px;
    font-weight: 600;
}}

QPushButton#{CASE_CARD}[caseCardSelected="true"]:focus {{
    border: {FOCUS_BORDER_WIDTH}px solid {COLOR_PRIMARY_HOVER};
}}

QLabel#{CASE_CARD_BADGE} {{
    background-color: {COLOR_SECONDARY_BG};
    border: 1px solid {COLOR_BORDER};
    border-radius: {RADIUS_SM}px;
    color: {COLOR_TEXT_MUTED};
    font-size: {FONT_SIZE_SUBTITLE}px;
    font-weight: 700;
}}

QPushButton#{CASE_CARD}[caseCardSelected="true"] QLabel#{CASE_CARD_BADGE} {{
    background-color: {COLOR_PRIMARY};
    border-color: {COLOR_PRIMARY};
    color: {COLOR_WHITE};
}}

QPushButton#{CASE_CARD}[caseCardSelected="true"] QLabel#{CASE_CARD_TITLE} {{
    font-weight: 700;
    color: {COLOR_PRIMARY};
}}

QLabel#{CASE_CARD_TITLE} {{
    font-weight: 600;
    color: {COLOR_TEXT};
}}

QLabel#{CASE_CARD_DESC} {{
    color: {COLOR_TEXT_MUTED};
    font-size: {FONT_SIZE_CAPTION}px;
}}

QLabel#{CASE_CARD_META} {{
    color: {COLOR_TEXT_MUTED};
    background-color: {COLOR_SURFACE_SUBTLE};
    border: 1px solid {COLOR_DIVIDER};
    border-radius: 4px;
    padding: 1px 6px;
    font-size: 11px;
}}

QPushButton#{CASE_CARD}[caseCardSelected="true"] QLabel#{CASE_CARD_META} {{
    color: {COLOR_PRIMARY};
    background-color: {COLOR_WHITE};
    border-color: {COLOR_SECONDARY_BORDER};
}}

/* ---- Dynamic party cards (plaintiff/defendant group boxes) ---- */
QGroupBox#{PARTY_CARD} {{
    border: 1px solid {COLOR_BORDER};
    border-left: 3px solid {COLOR_PRIMARY};
    border-radius: {RADIUS_MD}px;
    margin-top: {SPACING_LG}px;
    padding: {SPACING_LG}px 12px 12px 12px;
    background-color: {COLOR_WHITE};
    font-weight: 600;
}}

QGroupBox#{PARTY_CARD}::title {{
    subcontrol-origin: margin;
    left: {SPACING_LG}px;
    padding: 0 {SPACING_SM}px;
    color: {COLOR_PRIMARY};
    font-weight: 700;
    font-size: {FONT_SIZE_SUBTITLE}px;
}}

QWidget#{SEGMENT_CONTAINER} {{
    background-color: {COLOR_SECONDARY_BG};
    border: 1px solid {COLOR_BORDER};
    border-radius: {RADIUS_SM}px;
}}

QPushButton#{SEGMENT_BUTTON} {{
    background-color: transparent;
    border: none;
    border-radius: 4px;
    padding: 4px 12px;
    min-height: 18px;
    font-size: 13px;
    color: {COLOR_TEXT_SECONDARY};
}}

QPushButton#{SEGMENT_BUTTON}:hover {{
    background-color: {COLOR_WHITE};
    color: {COLOR_TEXT};
}}

QPushButton#{SEGMENT_BUTTON}[segActive="true"] {{
    background-color: {COLOR_PRIMARY};
    color: {COLOR_WHITE};
    font-weight: 600;
}}

QPushButton#{SEGMENT_BUTTON}:focus {{
    border: {FOCUS_BORDER_WIDTH}px solid {COLOR_FOCUS};
    padding: 2px 10px;
}}

QLabel#{PARTY_SUMMARY_LABEL} {{
    color: {COLOR_TEXT_SECONDARY};
    background-color: {COLOR_SURFACE_SUBTLE};
    border: 1px solid {COLOR_DIVIDER};
    border-radius: {RADIUS_SM}px;
    padding: 6px 10px;
    font-size: 13px;
}}

QLabel#{PARTY_SUBDIVIDER} {{
    color: {COLOR_TEXT_MUTED};
    font-size: {FONT_SIZE_CAPTION}px;
    font-weight: 600;
    border-top: 1px solid {COLOR_DIVIDER};
    padding-top: 8px;
    margin-top: 4px;
}}

/* ---- Split-pane live document preview ---- */
QWidget#{PREVIEW_PANE} {{
    background-color: {COLOR_WHITE};
    border: 1px solid {COLOR_BORDER};
    border-radius: {RADIUS_MD}px;
}}

QPushButton#{PREVIEW_TAB_BTN} {{
    background-color: {COLOR_SECONDARY_BG};
    border: 1px solid {COLOR_BORDER};
    border-radius: {RADIUS_SM}px;
    padding: 5px 8px;
    min-height: 18px;
    font-size: 13px;
    color: {COLOR_TEXT_SECONDARY};
}}

QPushButton#{PREVIEW_TAB_BTN}:hover {{
    background-color: {COLOR_PRIMARY_SOFT};
    border-color: {COLOR_PRIMARY};
    color: {COLOR_PRIMARY};
}}

QPushButton#{PREVIEW_TAB_BTN}[tabActive="true"] {{
    background-color: {COLOR_PRIMARY};
    border-color: {COLOR_PRIMARY};
    color: {COLOR_WHITE};
    font-weight: 600;
}}

QPushButton#{PREVIEW_TAB_BTN}:focus {{
    border: {FOCUS_BORDER_WIDTH}px solid {COLOR_FOCUS};
    padding: 4px 7px;
}}

QTextBrowser#{PREVIEW_BROWSER} {{
    border: 1px solid {COLOR_BORDER};
    border-radius: {RADIUS_SM}px;
    background-color: {COLOR_WHITE};
    padding: 6px 12px;
}}

QSplitter::handle {{
    background-color: transparent;
}}

QSplitter::handle:horizontal {{
    width: 8px;
    margin: 6px 2px;
    border-left: 1px solid {COLOR_DIVIDER};
    border-right: 1px solid {COLOR_DIVIDER};
}}

QSplitter::handle:hover {{
    background-color: {COLOR_PRIMARY_SOFT};
    border-color: {COLOR_PRIMARY};
}}

/* ---- Dialogs, tabs and lists (shared secondary windows) ---- */
QDialog {{
    background-color: {COLOR_BACKGROUND};
}}

QTabWidget::pane {{
    border: 1px solid {COLOR_BORDER};
    border-radius: {RADIUS_MD}px;
    background-color: {COLOR_WHITE};
    padding: {SPACING_MD}px;
    top: -1px;
}}

QTabBar::tab {{
    background-color: {COLOR_SECONDARY_BG};
    border: 1px solid {COLOR_BORDER};
    border-bottom: none;
    border-top-left-radius: {RADIUS_SM}px;
    border-top-right-radius: {RADIUS_SM}px;
    padding: 7px 16px;
    margin-right: 4px;
    color: {COLOR_TEXT_SECONDARY};
}}

QTabBar::tab:hover {{
    background-color: {COLOR_PRIMARY_SOFT};
    color: {COLOR_PRIMARY};
}}

QTabBar::tab:selected {{
    background-color: {COLOR_WHITE};
    border-color: {COLOR_BORDER};
    color: {COLOR_PRIMARY};
    font-weight: 600;
}}

QListWidget {{
    border: 1px solid {COLOR_BORDER};
    border-radius: {RADIUS_SM}px;
    background-color: {COLOR_WHITE};
    padding: 4px;
    outline: none;
}}

QListWidget:focus {{
    border: {FOCUS_BORDER_WIDTH}px solid {COLOR_FOCUS};
    padding: 3px;
}}

QListWidget::item {{
    padding: 6px 10px;
    border-radius: 4px;
    color: {COLOR_TEXT};
}}

QListWidget::item:hover {{
    background-color: {COLOR_SURFACE_SUBTLE};
}}

QListWidget::item:selected {{
    background-color: {COLOR_PRIMARY_SOFT};
    color: {COLOR_PRIMARY};
    font-weight: 600;
}}

/* ---- Tables ---- */
QTableWidget {{
    gridline-color: {COLOR_DIVIDER};
    alternate-background-color: {COLOR_SURFACE_SUBTLE};
}}

QTableWidget::item {{
    padding: {SPACING_SM}px {SPACING_MD}px;
}}

QHeaderView::section {{
    background-color: {COLOR_SECONDARY_BG};
    border: none;
    border-bottom: 1px solid {COLOR_BORDER};
    padding: {SPACING_SM}px {SPACING_MD}px;
    color: {COLOR_TEXT};
    font-weight: 600;
}}

QTableWidget::item:selected {{
    background-color: {COLOR_PRIMARY_SOFT};
    color: {COLOR_TEXT};
}}

/* ---- Scrollbars ---- */
QScrollBar:vertical {{
    background: transparent;
    width: 10px;
    margin: {SPACING_XS}px;
}}

QScrollBar::handle:vertical {{
    background: {COLOR_SECONDARY_BORDER};
    border-radius: 5px;
    min-height: 30px;
}}

QScrollBar::handle:vertical:hover {{
    background: {COLOR_TEXT_MUTED};
}}

QScrollBar:horizontal {{
    background: transparent;
    height: 10px;
    margin: {SPACING_XS}px;
}}

QScrollBar::handle:horizontal {{
    background: {COLOR_SECONDARY_BORDER};
    border-radius: 5px;
    min-width: 30px;
}}

QScrollBar::handle:horizontal:hover {{
    background: {COLOR_TEXT_MUTED};
}}

QScrollBar::add-line, QScrollBar::sub-line {{
    width: 0;
    height: 0;
    background: transparent;
}}

QScrollBar::add-page, QScrollBar::sub-page {{
    background: transparent;
}}

/* ---- Tooltips ---- */
QToolTip {{
    background-color: {COLOR_TEXT};
    color: {COLOR_WHITE};
    border: none;
    border-radius: {RADIUS_SM}px;
    padding: {SPACING_SM}px {SPACING_MD}px;
}}
"""


def install_proxy_style(app):
    """Install ``DossierProxyStyle`` once per ``QApplication`` instance.

    Replacing an application's ``QStyle`` after widgets already exist can leave
    native/offscreen widgets referencing the destroyed style object, so this
    guards against redundant ``app.setStyle(...)`` calls.
    """
    if not isinstance(app, QApplication):
        raise TypeError("install_proxy_style expects a QApplication instance")
    if getattr(app, "_dossier_proxy_installed", False):
        return
    style = DossierProxyStyle("Fusion")
    app._dossier_proxy_style = style
    app.setStyle(style)
    app._dossier_proxy_installed = True


def apply_theme(app):
    """Apply the proxy style, font stack and global stylesheet to ``QApplication``."""
    if not isinstance(app, QApplication):
        raise TypeError("apply_theme expects a QApplication instance")

    install_proxy_style(app)
    font = QFont()
    font.setFamilies(
        ["Microsoft YaHei UI", "Microsoft YaHei", "PingFang SC",
         "Noto Sans CJK SC", "Source Han Sans SC"]
    )
    app.setFont(font)
    app.setStyleSheet(APP_STYLESHEET)
