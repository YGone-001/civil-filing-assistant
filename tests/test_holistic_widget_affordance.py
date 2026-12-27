"""Regressions for native theme affordances and wrapped case cards."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QAccessible, QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QComboBox, QLabel, QPushButton, QStyle, QStyleOptionComboBox, QVBoxLayout,
    QWidget,
)

from helpers import make_wizard
from views import theme


def _visible_arrow_pixels(combo):
    opt = QStyleOptionComboBox()
    combo.initStyleOption(opt)
    arrow = combo.style().subControlRect(
        QStyle.ComplexControl.CC_ComboBox, opt,
        QStyle.SubControl.SC_ComboBoxArrow, combo,
    )
    image = combo.grab().toImage()
    dpr = image.devicePixelRatio()
    x0 = max(0, round(arrow.left() * dpr) + 4)
    x1 = min(image.width(), round((arrow.right() + 1) * dpr) - 4)
    y = round(arrow.center().y() * dpr)
    # Exclude borders, so a blank triangle region cannot pass due to chrome.
    return sum(
        max(c.red(), c.green(), c.blue()) < 160
        for x in range(x0, x1)
        for row in range(max(0, y - 4), min(image.height(), y + 5))
        for c in (image.pixelColor(x, row),)
    ), arrow


def test_real_combo_arrow_drawn_and_keyboard_mouse_choices(qapp):
    previous = qapp.styleSheet()
    host = QWidget()
    host.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
    layout = QVBoxLayout(host)
    combos = []
    try:
        theme.apply_theme(qapp)
        for editable in (False, True):
            combo = QComboBox()
            combo.setEditable(editable)
            combo.addItems(["Option 1", "Option 2"])
            layout.addWidget(combo)
            combos.append(combo)
        host.resize(440, 160)
        host.show()
        qapp.processEvents()
        for combo in combos:
            pixels, arrow = _visible_arrow_pixels(combo)
            assert pixels >= 5, "drop-down has no visible arrow"
            QTest.mouseClick(combo, Qt.MouseButton.LeftButton, pos=arrow.center())
            qapp.processEvents()
            assert combo.view().isVisible()
            combo.hidePopup()
            combo.setFocus()
            combo.setCurrentIndex(0)
            QTest.keyClick(combo, Qt.Key.Key_Down)
            assert combo.currentIndex() == 1
    finally:
        host.hide()
        host.deleteLater()
        qapp.setStyleSheet(previous)


def test_disabled_danger_button_uses_disabled_palette(qapp):
    previous = qapp.styleSheet()
    button = QPushButton("Delete")
    button.setObjectName(theme.DANGER_BUTTON)
    button.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
    try:
        theme.apply_theme(qapp)
        button.resize(160, 36)
        button.setEnabled(False)
        button.show()
        qapp.processEvents()
        img = button.grab().toImage()
        assert img.pixelColor(round(10 * img.devicePixelRatio()), img.height() // 2) == QColor(
            theme.COLOR_SECONDARY_BG
        )
    finally:
        button.hide()
        button.deleteLater()
        qapp.setStyleSheet(previous)


def test_case_cards_fit_wrapped_text_and_report_current_selection(qapp):
    previous = qapp.styleSheet()
    wizard = None
    try:
        theme.apply_theme(qapp)
        wizard, _ = make_wizard()
        wizard.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
        wizard.show()
        wizard.setCurrentId(wizard.PAGE_CASE_SELECTION)
        wizard.setMinimumSize(0, 0)
        page = wizard.case_selection_page
        for width, height in ((944, 472), (1180, 800), (944, 472)):
            wizard.resize(width, height)
            qapp.processEvents()
            for key, card in page._case_cards:
                desc = card.findChild(QLabel, theme.CASE_CARD_DESC)
                assert desc.width() > 0 and desc.height() >= desc.heightForWidth(desc.width()), key
                assert card.accessibleDescription().startswith(page.CASE_DESCRIPTIONS[key])
                assert QAccessible.queryAccessibleInterface(card).state().checkable
        cards = dict(page._case_cards)
        assert cards["loan"].isChecked()
        cards["contract"].setFocus()
        QTest.keyClick(cards["contract"], Qt.Key.Key_Space)
        assert wizard.field("case_type") == "contract"
        assert [key for key, card in page._case_cards if card.isChecked()] == ["contract"]
        # Activate selected card again: selected state must not disappear.
        QTest.keyClick(cards["contract"], Qt.Key.Key_Space)
        assert QAccessible.queryAccessibleInterface(cards["contract"]).state().checked
        # Draft/programmatic selection still updates the visual state.
        page.case_combo.setCurrentIndex(page.case_combo.findData("rental"))
        assert [key for key, card in page._case_cards if card.isChecked()] == ["rental"]
    finally:
        if wizard is not None:
            wizard.hide()
            wizard.deleteLater()
        qapp.setStyleSheet(previous)
