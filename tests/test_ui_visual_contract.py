# File: tests/test_ui_visual_contract.py
# Purpose: Visual-contract tests for the redesigned theme (P3B-02 / P3B-13).
# Encoding: UTF-8
"""Assertions over the design-token system and the rendered pages.

These are deliberately non-pixel tests: they assert the presence and
coherence of the stylesheet contract (focus rings, distinct hover/selected
card states, party-card styling) and that every page actually renders
offscreen, rather than comparing screenshots.
"""

import re
from pathlib import Path

import pytest

from presenters.model_builder import SUPPORTED_CASE_TYPES
from views.help_dialog import HELP_HTML
from views.theme import (
    APP_STYLESHEET,
    CASE_CARD,
    CASE_CARD_SELECTED,
    COLOR_FOCUS,
    PARTY_CARD,
    PRIMARY_BUTTON,
)

from helpers import CASE_TYPES, fill_case_facts, make_wizard, prepare_case, select_case


def test_capture_variants_include_real_states_and_narrow_native_previews(monkeypatch):
    """A declared variant must never silently produce an empty review."""
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "tools"))
    import ui_capture
    import ui_states

    for variant in ui_capture.VARIANTS:
        assert ui_states.select(variant), variant
    native_min = set(ui_states.select("native-min"))
    assert {"evidence-selection-confirmed", "export-evidence-preview", "export-address-preview"} <= native_min
    assert native_min <= set(ui_states.select("native")) & set(ui_states.select("min"))


def test_focus_ring_contract_is_defined_for_critical_inputs():
    """Keyboard focus must draw a 2px primary ring on inputs and buttons."""
    assert "QLineEdit:focus, QComboBox:focus, QTextEdit:focus, QPlainTextEdit:focus" in APP_STYLESHEET
    assert f"border: 2px solid {COLOR_FOCUS}" in APP_STYLESHEET
    # Buttons and case cards carry the same ring.
    assert "QPushButton:focus" in APP_STYLESHEET
    assert f"QPushButton#{CASE_CARD}:focus" in APP_STYLESHEET


def test_case_card_states_are_visually_distinct():
    """Hover tints only the accent; selection combines a 2px border, a tinted
    surface and a bold title (never colour alone)."""
    hover_at = APP_STYLESHEET.find(f"QPushButton#{CASE_CARD}:hover")
    selected_at = APP_STYLESHEET.find(f"QPushButton#{CASE_CARD}[{CASE_CARD_SELECTED}=\"true\"]")
    assert hover_at != -1 and selected_at != -1
    hover_block = APP_STYLESHEET[hover_at:selected_at]
    selected_block = APP_STYLESHEET[selected_at:selected_at + 600]

    assert "font-weight" not in hover_block, "hover must not look selected"
    assert "font-weight" in selected_block
    assert f"border: 2px solid" in selected_block
    # The selected title turns bold and primary via the descendant rule.
    assert f"QPushButton#{CASE_CARD}[{CASE_CARD_SELECTED}=\"true\"] QLabel#caseCardTitle" in APP_STYLESHEET


def test_party_card_styling_rule_exists():
    assert f"QGroupBox#{PARTY_CARD}" in APP_STYLESHEET
    assert f"QGroupBox#{PARTY_CARD}::title" in APP_STYLESHEET


def test_theme_tokens_are_coherent_no_role_duplicates():
    """The five status backgrounds must stay distinct roles, and the focus
    token must be defined rather than duplicated ad hoc in QSS strings."""
    from views import theme

    status_bgs = {
        "info": theme.COLOR_INFO_BG,
        "reminder": theme.COLOR_REMINDER_BG,
        "warning": theme.COLOR_WARNING_BG,
        "error": theme.COLOR_ERROR_BG,
        "success": theme.COLOR_SUCCESS_BG,
    }
    assert len(set(status_bgs.values())) == len(status_bgs)
    assert theme.COLOR_FOCUS == theme.COLOR_PRIMARY
    assert theme.FOCUS_BORDER_WIDTH == 2


def test_welcome_page_communicates_capabilities_and_hides_demo(qapp):
    wizard, _ = make_wizard()
    page = wizard.welcome_page
    labels = " ".join(child.text() for child in page.findChildren(type(page.demo_badge)))
    assert "八类常见案由" in labels
    assert "抚养费纠纷" in labels
    assert "劳务合同纠纷" in labels
    assert "六类" not in labels
    # Demo controls stay hidden in production mode.
    assert page.fill_btn.isHidden()
    assert page.demo_badge.isHidden()


def test_supported_case_type_count_consistent_across_welcome_help_wizard_and_readme(qapp):
    assert len(SUPPORTED_CASE_TYPES) == 8
    wizard, _ = make_wizard()

    welcome_text = wizard.welcome_page.capability_label.text()
    assert "八类常见案由" in welcome_text
    assert "六类" not in welcome_text

    expected_names = (
        "民间借贷",
        "买卖合同",
        "物业服务",
        "劳动报酬",
        "离婚",
        "租赁合同",
        "抚养费纠纷",
        "劳务合同纠纷",
    )
    for name in expected_names:
        assert name in welcome_text, name

    assert "八类案由" in HELP_HTML
    assert "抚养费纠纷" in HELP_HTML
    assert "劳务合同纠纷" in HELP_HTML

    assert wizard.case_selection_page.case_combo.count() == len(SUPPORTED_CASE_TYPES)

    readme_text = (Path(__file__).resolve().parents[1] / "README.md").read_text(encoding="utf-8")
    matrix_match = re.search(
        r"### 支持的案由与文书\s+(.*?)(?:\n\n|\Z)",
        readme_text,
        re.DOTALL,
    )
    assert matrix_match is not None
    matrix_lines = [
        line for line in matrix_match.group(1).splitlines()
        if line.startswith("| ") and not line.startswith("| 案由") and not line.startswith("| ---")
    ]
    assert len(matrix_lines) == len(SUPPORTED_CASE_TYPES)
    for name in expected_names:
        assert name in matrix_match.group(1), name


def test_evidence_table_presentation_settings(qapp):
    wizard, _ = make_wizard()
    select_case(wizard, "loan")
    wizard.evidence_page.initializePage()
    table = wizard.evidence_page.table
    assert table.verticalHeader().defaultSectionSize() == 34
    assert table.alternatingRowColors() is True


@pytest.mark.parametrize("case_type", CASE_TYPES)
def test_every_page_renders_offscreen(qapp, case_type):
    """Each claim page must produce a non-trivial render (no blank page)."""
    wizard, _ = make_wizard()
    prepare_case(wizard, case_type)
    page = getattr(wizard, {
        "loan": "loan_claim_page", "contract": "contract_claim_page",
        "property": "property_claim_page", "labor": "labor_claim_page",
        "divorce": "divorce_claim_page", "rental": "rental_claim_page",
        "child_support": "child_support_claim_page",
        "labor_service": "labor_service_claim_page",
    }[case_type])
    pixmap = page.grab()
    assert not pixmap.isNull()
    assert pixmap.width() >= 200 and pixmap.height() >= 200


def test_wizard_window_renders_styled(qapp):
    wizard, _ = make_wizard()
    prepare_case(wizard, "loan")
    wizard.show()
    qapp.processEvents()
    pixmap = wizard.grab()
    assert not pixmap.isNull()
    assert pixmap.width() >= 400


def test_case_card_selection_updates_child_label_styles(qapp):
    from PySide6.QtGui import QColor
    from PySide6.QtWidgets import QLabel

    from views import theme

    prev_sheet = qapp.styleSheet()
    wizard = None
    try:
        theme.apply_theme(qapp)
        wizard, _ = make_wizard()
        wizard.resize(wizard.minimumSize())
        wizard.show()
        wizard.setCurrentId(wizard.PAGE_CASE_SELECTION)
        qapp.processEvents()

        page = wizard.case_selection_page
        assert "退押金" in page.CASE_DESCRIPTIONS["rental"]
        assert "1–5名" in page.CASE_DESCRIPTIONS["child_support"]
        assert "调增抚养费" in page.CASE_DESCRIPTIONS["child_support"]

        cards = dict(page._case_cards)
        loan_card = cards["loan"]
        divorce_card = cards["divorce"]
        assert loan_card.property(theme.CASE_CARD_SELECTED) == "true"

        divorce_card.click()
        qapp.processEvents()

        assert loan_card.property(theme.CASE_CARD_SELECTED) == "false"
        assert divorce_card.property(theme.CASE_CARD_SELECTED) == "true"

        loan_badge = loan_card.findChild(QLabel, theme.CASE_CARD_BADGE)
        divorce_badge = divorce_card.findChild(QLabel, theme.CASE_CARD_BADGE)
        assert loan_badge is not None and divorce_badge is not None

        loan_px = loan_badge.grab().toImage().pixelColor(3, 3)
        divorce_px = divorce_badge.grab().toImage().pixelColor(3, 3)
        assert divorce_px == QColor(theme.COLOR_PRIMARY)
        assert loan_px == QColor(theme.COLOR_SECONDARY_BG)
    finally:
        if wizard is not None:
            wizard.hide()
            wizard.deleteLater()
        qapp.setStyleSheet(prev_sheet)


def test_dossier_proxy_style_and_hint_label_contract(qapp):
    from PySide6.QtCore import QRect
    from PySide6.QtGui import QColor, QPainter, QPixmap
    from PySide6.QtWidgets import QStyle, QStyleOptionButton
    from views import theme

    prev_sheet = qapp.styleSheet()
    try:
        theme.apply_theme(qapp)
        proxy = getattr(qapp, "_dossier_proxy_style", None)
        assert isinstance(proxy, theme.DossierProxyStyle)

        pixmap = QPixmap(20, 20)
        pixmap.fill(QColor(theme.COLOR_WHITE))
        option = QStyleOptionButton()
        option.rect = QRect(2, 2, 16, 16)
        option.state = QStyle.StateFlag.State_Enabled | QStyle.StateFlag.State_On
        painter = QPainter(pixmap)
        proxy.drawPrimitive(QStyle.PrimitiveElement.PE_IndicatorCheckBox, option, painter)
        painter.end()

        img = pixmap.toImage()
        # Filled background uses COLOR_PRIMARY and checkmark paints crisp white stroke inside the box
        colors = {img.pixelColor(x, y).name().upper() for x in range(4, 16) for y in range(4, 16)}
        assert theme.COLOR_PRIMARY.upper() in colors
        assert theme.COLOR_WHITE.upper() in colors
        assert f"QLabel#{theme.HINT_LABEL}" in APP_STYLESHEET
        assert f"QWidget#{theme.PREVIEW_PANE}" in APP_STYLESHEET
    finally:
        qapp.setStyleSheet(prev_sheet)


def test_top_header_hosts_draft_action_bar_and_welcome_quick_actions(qapp):
    from PySide6.QtWidgets import QWidget
    from views import theme

    wizard, _ = make_wizard()
    try:
        for page, bar in wizard._draft_bars:
            header_row = page.findChild(QWidget, theme.TITLE_HEADER_ROW)
            assert header_row is not None
            assert header_row.isAncestorOf(bar)

        wizard.show()
        qapp.processEvents()
        assert wizard.currentId() == wizard.PAGE_WELCOME

        # Quick-case button selects that case and advances to Step 1
        rental_quick = dict(wizard.welcome_page._quick_case_buttons)["rental"]
        rental_quick.click()
        qapp.processEvents()
        assert wizard.currentId() == wizard.PAGE_CASE_SELECTION
        assert wizard.field("case_type") == "rental"
    finally:
        wizard.hide()
        wizard.deleteLater()


def test_case_selection_cards_have_meta_tags_and_group_headers(qapp):
    from PySide6.QtWidgets import QLabel
    from views import theme

    wizard, _ = make_wizard()
    page = wizard.case_selection_page
    headers = page.findChildren(QLabel, theme.CASE_GROUP_HEADER)
    assert [h.text() for h in headers] == [
        "债权与合同纠纷",
        "劳动与劳务纠纷",
        "婚姻与家庭纠纷",
    ]
    assert len(page._case_cards) == 8
    for _key, card in page._case_cards:
        meta = card.findChild(QLabel, theme.CASE_CARD_META)
        assert meta is not None and meta.text()


def test_party_card_segmented_toggle_and_collapse_contract(qapp):
    from helpers import set_parties

    wizard, _ = make_wizard()
    try:
        wizard.show()
        select_case(wizard, "loan")
        set_parties(wizard)
        wizard.setCurrentId(wizard.PAGE_PARTY)
        qapp.processEvents()

        card = wizard.party_page.plaintiff_widgets[0]
        assert card["person_btn"].property("segActive") == "true"
        assert card["company_btn"].property("segActive") == "false"
        assert card["person_btn"].isCheckable() and card["person_btn"].isChecked()
        assert card["company_btn"].isCheckable() and not card["company_btn"].isChecked()

        card["company_btn"].click()
        qapp.processEvents()
        assert card["is_company"].isChecked() is True
        assert card["company_btn"].property("segActive") == "true"
        assert card["person_btn"].property("segActive") == "false"
        assert card["company_btn"].isChecked() is True
        assert card["person_btn"].isChecked() is False

        card["person_btn"].click()
        qapp.processEvents()
        assert card["is_company"].isChecked() is False
        assert card["person_btn"].isChecked() is True
        assert card["company_btn"].isChecked() is False

        assert card["body"].isVisible() is True
        assert card["summary_label"].isVisible() is False
        card["collapse_btn"].click()
        qapp.processEvents()
        assert card["body"].isVisible() is False
        assert card["summary_label"].isVisible() is True
        assert card["collapse_btn"].text() == "展开"
        card["collapse_btn"].click()
        qapp.processEvents()
        assert card["body"].isVisible() is True
        assert card["collapse_btn"].text() == "收起"
    finally:
        wizard.hide()
        wizard.deleteLater()


def test_collapsed_invalid_party_card_expands_on_validation(qapp):
    """Validation must not leave keyboard focus on a hidden name field."""
    from helpers import set_parties

    wizard, _ = make_wizard()
    try:
        wizard.show()
        select_case(wizard, "loan")
        set_parties(wizard)
        wizard.setCurrentId(wizard.PAGE_PARTY)
        qapp.processEvents()

        page = wizard.party_page
        card = page.plaintiff_widgets[0]
        card["name"].setText("")
        card["collapse_btn"].click()
        qapp.processEvents()
        assert card["collapsed"] is True
        assert card["body"].isVisible() is False

        assert page.validatePage() is False
        qapp.processEvents()
        assert card["collapsed"] is False
        assert card["body"].isVisible() is True
        assert card["summary_label"].isVisible() is False
        assert card["collapse_btn"].text() == "收起"
        assert card["name"].hasFocus() is True
    finally:
        wizard.hide()
        wizard.deleteLater()


def test_export_split_pane_live_preview_and_tabs(qapp):
    from PySide6.QtWidgets import QScrollArea
    from models.constants import PRESERVATION_GUARANTEE_INSURANCE
    from models.preservation import default_preservation_dict
    from utils.preservation_security import PRESERVATION_CLUES_NETWORK

    wizard, _ = make_wizard()
    try:
        wizard.resize(wizard.minimumSize())
        wizard.show()
        prepare_case(wizard, "loan")
        wizard.setCurrentId(wizard.PAGE_EXPORT)
        qapp.processEvents()

        export_page = wizard.export_page
        assert "民 事 起 诉 状" in export_page.inline_preview.toPlainText()
        assert export_page.preview_main_tab.property("tabActive") == "true"
        assert export_page.preview_pres_tab.isVisible() is False

        pres_data = default_preservation_dict()
        pres_data.update({
            "enabled": True,
            "amount": "50000",
            "target_defendant_indices": [0],
            "guarantee_mode": PRESERVATION_GUARANTEE_INSURANCE,
            "guarantee_provider": "示例财产保险有限公司（测试）",
            "guarantee_detail": "已申请诉讼财产保全责任保险保单保函",
            "clues_mode": PRESERVATION_CLUES_NETWORK,
            "network_inquiry_reason": "仅掌握被告身份证号，申请法院网络查控银行账户及财产。",
            "urgency_facts": "被申请人存在转移名下资金风险，需及时采取保全措施。",
            "error_liability_acknowledged": True,
        })
        export_page.set_preservation_data(pres_data)
        qapp.processEvents()

        assert export_page.preview_pres_tab.isVisible() is True
        export_page.preview_pres_tab.click()
        qapp.processEvents()
        assert export_page.preview_pres_tab.property("tabActive") == "true"
        assert "财 产 保 全 申 请 书" in export_page.inline_preview.toPlainText()

        for area in export_page.findChildren(QScrollArea):
            assert area.horizontalScrollBar().maximum() == 0
    finally:
        wizard.hide()
        wizard.deleteLater()


def test_export_splitter_and_clickable_doc_cards(qapp):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QSplitter
    from models.constants import PRESERVATION_GUARANTEE_INSURANCE
    from models.preservation import default_preservation_dict
    from utils.preservation_security import PRESERVATION_CLUES_NETWORK

    wizard, _ = make_wizard()
    try:
        wizard.resize(wizard.minimumSize())
        wizard.show()
        prepare_case(wizard, "loan")
        wizard.setCurrentId(wizard.PAGE_EXPORT)
        qapp.processEvents()

        export_page = wizard.export_page
        assert isinstance(export_page.workbench_splitter, QSplitter)
        assert export_page.workbench_splitter.childrenCollapsible() is False

        pres_data = default_preservation_dict()
        pres_data.update({
            "enabled": True,
            "amount": "50000",
            "target_defendant_indices": [0],
            "guarantee_mode": PRESERVATION_GUARANTEE_INSURANCE,
            "guarantee_provider": "示例财产保险有限公司（测试）",
            "guarantee_detail": "已申请诉讼财产保全责任保险保单保函",
            "clues_mode": PRESERVATION_CLUES_NETWORK,
            "network_inquiry_reason": "仅掌握被告身份证号，申请法院网络查控银行账户及财产。",
            "urgency_facts": "被申请人存在转移名下资金风险，需及时采取保全措施。",
            "error_liability_acknowledged": True,
        })
        export_page.set_preservation_data(pres_data)
        qapp.processEvents()

        assert export_page._active_preview_tab == "main"
        QTest.mouseClick(export_page._preservation_card, Qt.MouseButton.LeftButton)
        qapp.processEvents()
        assert export_page._active_preview_tab == "preservation"

        QTest.mouseClick(export_page._doc_cards[0][0], Qt.MouseButton.LeftButton)
        qapp.processEvents()
        assert export_page._active_preview_tab == "main"
    finally:
        wizard.hide()
        wizard.deleteLater()


def test_party_optional_section_collapse_and_profile_context(qapp, tmp_path):
    from helpers import set_parties
    from views.profile_dialog import ProfileManagerDialog

    wizard, _ = make_wizard()
    try:
        wizard.show()
        select_case(wizard, "loan")
        set_parties(wizard)
        wizard.setCurrentId(wizard.PAGE_PARTY)
        qapp.processEvents()

        card = wizard.party_page.plaintiff_widgets[0]
        assert card["optional_expanded"] is False
        assert card["optional_container"].isVisible() is False
        assert "展开补充信息" in card["optional_toggle_btn"].text()

        card["optional_toggle_btn"].click()
        qapp.processEvents()
        assert card["optional_expanded"] is True
        assert card["optional_container"].isVisible() is True
        assert "收起补充信息" in card["optional_toggle_btn"].text()

        card["optional_toggle_btn"].click()
        qapp.processEvents()
        assert card["optional_container"].isVisible() is False

        # Populating an optional field automatically expands the section.
        card["workplace"].setText("示例单位（测试）")
        qapp.processEvents()
        assert card["optional_expanded"] is True
        assert card["optional_container"].isVisible() is True

        # Contextual profile dialog opens directly on the requested tab / side.
        profiles_path = tmp_path / "profiles.cfprofiles"
        agent_dlg = ProfileManagerDialog(
            wizard, profiles_path=profiles_path, initial_tab="agent"
        )
        assert agent_dlg.tabs.currentIndex() == 1
        agent_dlg.deleteLater()

        def_dlg = ProfileManagerDialog(
            wizard,
            profiles_path=profiles_path,
            initial_tab="party",
            target_side="defendant",
        )
        assert def_dlg.tabs.currentIndex() == 0
        target_data = def_dlg.party_target_combo.currentData()
        assert isinstance(target_data, dict) and target_data.get("kind") == 1
        def_dlg.deleteLater()
    finally:
        wizard.hide()
        wizard.deleteLater()


def test_dialog_tab_list_splitter_styles_and_copy_updates(qapp):
    for selector in (
        "QDialog {",
        "QTabWidget::pane {",
        "QTabBar::tab {",
        "QListWidget {",
        "QListWidget::item {",
        "QSplitter::handle {",
    ):
        assert selector in APP_STYLESHEET, selector

    assert "可在各页顶部使用“常用档案”" in HELP_HTML
    assert "可在各页底部使用“常用档案”" not in HELP_HTML

    wizard, _ = make_wizard()
    try:
        assert "5 步完成" in wizard.welcome_page.flow_hint.text()
    finally:
        wizard.deleteLater()


def test_evidence_row_reorder_and_button_states(qapp):
    wizard, _ = make_wizard()
    try:
        select_case(wizard, "loan")
        ev = wizard.evidence_page
        ev.initializePage()
        assert ev.table.rowCount() >= 2
        ev.table.clearSelection()
        ev._sync_row_action_buttons()
        assert ev.remove_row_btn.isEnabled() is False
        assert ev.move_up_btn.isEnabled() is False
        assert ev.move_down_btn.isEnabled() is False
        assert ev.confirm_suggested_btn.isEnabled() is True

        first_before = ev.table.item(0, 0).text()
        second_before = ev.table.item(1, 0).text()
        ev.table.selectRow(0)
        qapp.processEvents()
        assert ev.remove_row_btn.isEnabled() is True
        assert ev.move_up_btn.isEnabled() is False
        assert ev.move_down_btn.isEnabled() is True

        assert ev.move_selected_row(1) is True
        assert ev.table.item(0, 0).text() == second_before
        assert ev.table.item(1, 0).text() == first_before
        assert ev.table.currentRow() == 1
        assert ev._is_suggested_row(0) is True
        assert ev._is_suggested_row(1) is True
        assert ev.move_up_btn.isEnabled() is True
    finally:
        wizard.deleteLater()


def test_toast_dedup_shortcuts_and_active_draft_title(qapp):
    from views.toast import Toast

    wizard, _ = make_wizard()
    try:
        wizard.resize(1000, 700)
        wizard.show()
        qapp.processEvents()

        t1 = Toast(wizard, "第一次提示", "内容一", duration_ms=0)
        t1.show_at_bottom_center()
        t2 = Toast(wizard, "第二次提示", "内容二", duration_ms=0)
        t2.show_at_bottom_center()
        qapp.processEvents()
        assert t1 is not t2
        assert t1.isVisible() is False
        assert t2.isVisible() is True

        x_before = t2.x()
        wizard.resize(1160, 720)
        qapp.processEvents()
        assert t2.x() > x_before
        assert wizard.findChildren(Toast)

        assert wizard._save_shortcut.key().toString()
        assert wizard._open_shortcut.key().toString()
        assert wizard._help_shortcut.key().toString() == "F1"

        assert wizard.windowTitle() == wizard.BASE_WINDOW_TITLE
        wizard.set_active_draft_path(r"C:\tmp\示例草稿.cfdraft")
        assert wizard.windowTitle() == f"{wizard.BASE_WINDOW_TITLE} — 示例草稿.cfdraft"
        wizard.set_active_draft_path("")
        assert wizard.windowTitle() == wizard.BASE_WINDOW_TITLE
    finally:
        wizard.hide()
        wizard.deleteLater()


def test_toast_pauses_on_focus_and_escape_dismisses(qapp, monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from views import toast as toast_view

    announced = []
    monkeypatch.setattr(
        toast_view,
        "announce_accessible",
        lambda widget, message: announced.append(message) or True,
    )
    wizard, _ = make_wizard()
    try:
        wizard.resize(1000, 700)
        wizard.show()
        qapp.processEvents()
        toast = toast_view.Toast(wizard, "草稿已保存", "示例路径（测试）", duration_ms=9000)
        toast.show_at_bottom_center()
        qapp.processEvents()

        assert toast._timer.isActive()
        assert announced and "草稿已保存" in announced[0]
        assert "示例路径（测试）" in announced[0]

        toast.setFocus()
        qapp.processEvents()
        assert toast.hasFocus()
        assert toast._timer.isActive() is False, "focus pauses the auto-dismiss timer"
        assert 0 < toast._remaining_ms <= 9000

        wizard.setFocus()
        qapp.processEvents()
        assert toast.hasFocus() is False
        assert toast._timer.isActive() is True, "leaving resumes the remaining time"

        toast.setFocus()
        qapp.processEvents()
        QTest.keyClick(toast, Qt.Key.Key_Escape)
        qapp.processEvents()
        assert toast.isVisible() is False
    finally:
        wizard.hide()
        wizard.deleteLater()


def test_evidence_summary_counts_only_exportable_rows_and_resets_confirm_button(qapp):
    """The "将写入" count must ignore blank rows, and confirming all disables the button."""
    wizard, _ = make_wizard()
    try:
        select_case(wizard, "loan")
        evidence = wizard.evidence_page
        evidence.initializePage()
        rows_before = evidence.table.rowCount()

        assert len(evidence.get_exportable_evidence_items()) == 0
        assert "已确认 0 项" in evidence.summary_label.text()

        evidence.add_row()  # empty user row — not exportable yet
        qapp.processEvents()
        assert evidence.table.rowCount() == rows_before + 1
        assert len(evidence.get_exportable_evidence_items()) == 0
        assert "已确认 0 项" in evidence.summary_label.text()

        new_row = evidence.table.rowCount() - 1
        evidence.table.item(new_row, 0).setText("示例证据（测试）")
        evidence.table.item(new_row, 1).setText("证明目的（测试）")
        qapp.processEvents()
        assert len(evidence.get_exportable_evidence_items()) == 1
        assert "已确认 1 项" in evidence.summary_label.text()

        evidence.table.item(new_row, 0).setText("")
        evidence.table.item(new_row, 1).setText("")
        qapp.processEvents()
        assert len(evidence.get_exportable_evidence_items()) == 0
        assert "已确认 0 项" in evidence.summary_label.text()

        evidence.confirm_suggested_btn.click()
        qapp.processEvents()
        assert evidence._suggested_count == 0
        assert evidence.confirm_suggested_btn.isEnabled() is False
    finally:
        wizard.deleteLater()


def test_muted_text_meets_contrast_on_page_surfaces():
    from views.theme import (
        COLOR_BACKGROUND,
        COLOR_SURFACE_SUBTLE,
        COLOR_TEXT_MUTED,
        COLOR_WHITE,
    )

    def luminance(hex_color):
        channels = [int(hex_color[index:index + 2], 16) / 255 for index in (1, 3, 5)]
        channels = [
            channel / 12.92
            if channel <= 0.03928
            else ((channel + 0.055) / 1.055) ** 2.4
            for channel in channels
        ]
        return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]

    def contrast(first, second):
        lighter, darker = sorted((luminance(first), luminance(second)), reverse=True)
        return (lighter + 0.05) / (darker + 0.05)

    for surface in (COLOR_WHITE, COLOR_SURFACE_SUBTLE, COLOR_BACKGROUND):
        assert contrast(COLOR_TEXT_MUTED, surface) >= 4.5, surface


def test_checkbox_focus_ring_is_visible(qapp):
    from PySide6.QtWidgets import QCheckBox, QVBoxLayout, QWidget
    from views import theme

    previous_sheet = qapp.styleSheet()
    host = QWidget()
    layout = QVBoxLayout(host)
    focused = QCheckBox("选项甲")
    unfocused = QCheckBox("选项乙")
    layout.addWidget(focused)
    layout.addWidget(unfocused)
    try:
        theme.apply_theme(qapp)
        host.show()
        focused.setFocus()
        qapp.processEvents()
        assert focused.hasFocus()
        focused_image = focused.grab().toImage()
        unfocused_image = unfocused.grab().toImage()
        differences = sum(
            focused_image.pixel(x, y) != unfocused_image.pixel(x, y)
            for y in range(min(focused_image.height(), unfocused_image.height()))
            for x in range(min(focused_image.width(), unfocused_image.width()))
        )
        assert differences > 0, "keyboard focus must change the checkbox rendering"
    finally:
        host.hide()
        host.deleteLater()
        qapp.setStyleSheet(previous_sheet)


def test_radio_button_focus_ring_is_visible(qapp):
    from PySide6.QtWidgets import QRadioButton, QVBoxLayout, QWidget
    from views import theme

    previous_sheet = qapp.styleSheet()
    host = QWidget()
    layout = QVBoxLayout(host)
    focused = QRadioButton("选项甲")
    unfocused = QRadioButton("选项乙")
    layout.addWidget(focused)
    layout.addWidget(unfocused)
    try:
        theme.apply_theme(qapp)
        host.show()
        focused.setFocus()
        qapp.processEvents()
        assert focused.hasFocus()
        focused_image = focused.grab().toImage()
        unfocused_image = unfocused.grab().toImage()
        differences = sum(
            focused_image.pixel(x, y) != unfocused_image.pixel(x, y)
            for y in range(min(focused_image.height(), unfocused_image.height()))
            for x in range(min(focused_image.width(), unfocused_image.width()))
        )
        assert differences > 0, "keyboard focus must change the radio-button rendering"
    finally:
        host.hide()
        host.deleteLater()
        qapp.setStyleSheet(previous_sheet)


def test_export_initialize_builds_inline_preview_once(qapp, monkeypatch):
    wizard, _ = make_wizard()
    try:
        prepare_case(wizard, "loan")
        page = wizard.export_page
        calls = []
        original = page.refresh_inline_preview
        monkeypatch.setattr(
            page,
            "refresh_inline_preview",
            lambda *args, **kwargs: (calls.append(1), original(*args, **kwargs))[1],
        )
        page.initializePage()
        assert len(calls) == 1
    finally:
        wizard.deleteLater()


def test_preservation_scope_is_visible_without_hover(qapp):
    from views import theme

    wizard, _ = make_wizard()
    try:
        prepare_case(wizard, "loan")
        page = wizard.export_page
        description = page.preservation_checkbox.accessibleDescription()
        assert "不含诉前保全" in description
        assert "同步提交" in description
        assert page.preservation_scope_note.objectName() == theme.HINT_LABEL
        assert page.preservation_scope_note.text() == description
    finally:
        wizard.deleteLater()


def test_preview_tabs_expose_checked_state(qapp):
    """The active preview tab is a real checkable state, not only a colour."""
    wizard, _ = make_wizard()
    try:
        wizard.show()
        prepare_case(wizard, "loan")
        wizard.setCurrentId(wizard.PAGE_EXPORT)
        qapp.processEvents()
        page = wizard.export_page

        assert page.preview_main_tab.isCheckable()
        assert page.preview_main_tab.isChecked() is True
        assert page.preview_pres_tab.isCheckable()
        page.preview_main_tab.click()
        qapp.processEvents()
        assert page.preview_main_tab.isChecked() is True

        page._switch_preview_tab("preservation")
        assert page.preview_pres_tab.isChecked() is True
        assert page.preview_main_tab.isChecked() is False
        page._switch_preview_tab("main")
        assert page.preview_main_tab.isChecked() is True
        assert page.preview_pres_tab.isChecked() is False
    finally:
        wizard.hide()
        wizard.deleteLater()


def test_document_card_keyboard_activation_and_accessibility(qapp):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    wizard, _ = make_wizard()
    try:
        wizard.show()
        prepare_case(wizard, "loan")
        wizard.setCurrentId(wizard.PAGE_EXPORT)
        qapp.processEvents()
        page = wizard.export_page
        card = page._doc_cards[0][0]

        assert card.focusPolicy() == Qt.FocusPolicy.StrongFocus
        assert card.accessibleName() == "预览民事起诉状"
        assert "切换预览" in card.accessibleDescription()

        page._switch_preview_tab("preservation")
        card.setFocus()
        qapp.processEvents()
        assert card.hasFocus()
        QTest.keyClick(card, Qt.Key.Key_Return)
        qapp.processEvents()
        assert page._active_preview_tab == "main"

        page._switch_preview_tab("preservation")
        QTest.keyClick(card, Qt.Key.Key_Space)
        qapp.processEvents()
        assert page._active_preview_tab == "main"
    finally:
        wizard.hide()
        wizard.deleteLater()
