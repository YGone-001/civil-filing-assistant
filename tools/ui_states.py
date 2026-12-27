# File: tools/ui_states.py
# Purpose: Catalogue of capturable UI states for tools/ui_capture.py.
# Encoding: UTF-8
"""State catalogue for ``tools/ui_capture.py``.

One recipe per state id from ``docs/ui-state-inventory.md``. A recipe receives
the capture ``Session`` and records its evidence through ``S.shot``,
``S.dialog``, ``S.sequence`` ... The variants listed in the decorator name the
capture runs (see ``VARIANTS`` in the engine) in which the recipe takes part.

Recipes drive the real wizard with the fictional sample data from
``tests/helpers.py`` plus the constants below. Nothing here may type a real
name, ID number, address, phone number or case fact.

Dialogs are never built by hand when production code can produce them: the
engine intercepts ``exec()``, so a recipe triggers the real action (closing
the window, saving a draft, deleting evidence) and shows the dialog instance
the application itself created.
"""

from collections import OrderedDict, namedtuple
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QDialog, QMessageBox, QPushButton, QScrollArea, QWizard, QWidget

import helpers
from ui_capture import scrub
from views.theme import STEP_INDICATOR

State = namedtuple("State", "recipe variants")
REGISTRY = OrderedDict()

# Variant groups. ``default`` is the offscreen 1180x800 run; ``native`` is the
# hidden real-window run at this machine's own DPI.
DEF = ("default",)
NAT = ("default", "native")
MIN = ("default", "min", "native", "native-min")
MIN_O = ("default", "min")
LAP = ("default", "laptop")


def state(state_id, *variants):
    def decorate(recipe):
        if state_id in REGISTRY:
            raise ValueError(f"duplicate state id {state_id}")
        REGISTRY[state_id] = State(recipe, variants)
        return recipe
    return decorate


def select(variant, filters=()):
    """State ids that belong to *variant*; with *filters*, those matching any substring."""
    wanted = [state_id for state_id, entry in REGISTRY.items() if variant in entry.variants]
    if filters:
        wanted = [state_id for state_id in wanted if any(text in state_id for text in filters)]
    return wanted


# --------------------------------------------------------------------------- #
# Fictional sample data
# ---------------------------------------------------------------------------

DESKTOP = r"C:\Users\示例用户\Desktop"
P_PERSON = helpers.DEFAULT_PLAINTIFFS[0]
D_PERSON = helpers.DEFAULT_DEFENDANTS[0]
P_COMPANY = {
    "name": "示例建设有限公司（测试）",
    "is_company": True,
    "credit_code": "示例信用代码-原告单位",
    "legal_rep": "示例法定代表人-丙",
    "address": "北京市示例区示例大厦2层",
    "phone": "010-00000000",
}
D_COMPANY = {
    "name": "示例商贸有限公司（测试）",
    "is_company": True,
    "credit_code": "示例信用代码-被告单位",
    "legal_rep": "示例法定代表人-丁",
    "address": "上海市示例区示例街8号",
    "phone": "021-00000000",
}
P_SECOND = {"name": "原告乙（测试）", "id_number": "示例证件号-原告乙",
            "address": "北京市示例区示例路3号", "phone": "13700000001"}
D_SECOND = {"name": "被告丙（测试）", "id_number": "示例证件号-被告丙",
            "address": "上海市示例区示例街5号", "phone": "13900000002"}
LONG_NAME = "示例超长名称仅用于检验界面截断表现的虚构当事人甲乙丙丁戊科技有限公司"
LONG_ADDRESS = ("北京市示例区示例街道示例路甲一号院二号号楼三层东侧三〇一室"
                "（虚构地址，仅用于检验换行与截断表现）")
LONG_PARAGRAPH = (
    "示例（虚构）事实经过：" + "原告与被告约定于示例日期在示例地点交付示例货物，"
    "被告验收后仅支付部分款项，剩余款项经多次催告仍未支付。" * 6
)
AGENT = {"name": "示例代理人（测试）", "type": "律师", "org": "示例律师事务所",
         "phone": "13600000000", "authority": "特别授权代理"}


# --------------------------------------------------------------------------- #
# Navigation helpers
# ---------------------------------------------------------------------------

def _expect(wizard, page_id, what):
    if wizard.currentId() != page_id:
        raise RuntimeError(f"{what}: expected page {page_id}, wizard is on {wizard.currentId()}")


def _pick(combo, data):
    index = combo.findData(data)
    if index < 0:
        raise RuntimeError(f"{type(combo).__name__} has no item {data!r}")
    combo.setCurrentIndex(index)


def _at_welcome(S, demo=False):
    wizard = S.fresh(demo=demo)
    _expect(wizard, wizard.PAGE_WELCOME, "welcome")
    return wizard


def _at_case(S, key=None):
    wizard = S.fresh()
    wizard.next()
    _expect(wizard, wizard.PAGE_CASE_SELECTION, "case selection")
    if key is not None:
        wizard.case_selection_page._select_case_by_key(key)
    return wizard


def _at_party(S, case="loan"):
    wizard = S.fresh()
    helpers.select_case(wizard, case)
    wizard.restart()
    wizard.next()
    wizard.next()
    _expect(wizard, wizard.PAGE_PARTY, "party")
    return wizard


def _at_claim(S, case, *, fill=False, plaintiffs=None, defendants=None):
    wizard = S.fresh()
    helpers.select_case(wizard, case)
    helpers.set_parties(wizard, plaintiffs=plaintiffs, defendants=defendants)
    if fill:
        helpers.fill_case_facts(wizard, case)
    wizard.restart()
    for _ in range(3):
        wizard.next()
    _expect(wizard, wizard._claim_page_id(case), f"{case} claim")
    return wizard


def _at_evidence(S, case, **kwargs):
    wizard = _at_claim(S, case, fill=True, **kwargs)
    wizard.next()
    _expect(wizard, wizard.PAGE_EVIDENCE, "evidence")
    return wizard


def _at_export(S, case, **kwargs):
    wizard = _at_evidence(S, case, **kwargs)
    wizard.next()
    _expect(wizard, wizard.PAGE_EXPORT, "export")
    return wizard


def _click_next(wizard):
    QTest.mouseClick(wizard.button(QWizard.WizardButton.NextButton), Qt.MouseButton.LeftButton)


def _page(wizard, case):
    return getattr(wizard, f"{case}_claim_page")


def _valid_preservation() -> dict:
    from models.constants import PRESERVATION_CLUES_SPECIFIC, PRESERVATION_GUARANTEE_INSURANCE
    from models.preservation import default_preservation_dict

    data = default_preservation_dict()
    data.update({
        "enabled": True,
        "amount": "50000",
        "guarantee_mode": PRESERVATION_GUARANTEE_INSURANCE,
        "guarantee_provider": "示例财产保险有限公司",
        "guarantee_detail": "提交诉讼财产保全责任保险保单保函",
        "clues_mode": PRESERVATION_CLUES_SPECIFIC,
        "clues": [{"clue_type": "bank_account", "identifier": "示例银行账号尾号6618", "detail": "常用收款账户"}],
        "target_defendant_indices": [0],
        "urgency_facts": "被告拒绝清偿借款且存在转移名下存款的现实风险，不保全将导致生效判决难以执行。",
        "error_liability_acknowledged": True,
    })
    return data


def _profile_record(**values) -> dict:
    """A complete fictional party record (profiles require every PARTY_KEYS field)."""
    from drafts.schema import PARTY_KEYS

    record = {key: "" for key in PARTY_KEYS}
    record.update(values)
    record["service_address_source"] = "party_confirmed"
    return record


def _profile_store():
    from drafts.profiles import ProfileStore, add_agent_profile, add_court_profile, add_party_profile

    person = _profile_record(name=P_PERSON["name"], id_number=P_PERSON["id_number"],
                             address=P_PERSON["address"], phone=P_PERSON["phone"])
    person.update({"gender": "女", "birth_date": "1990-01-01", "ethnicity": "汉", "occupation": "示例职业"})
    company = _profile_record(name=P_COMPANY["name"], is_company=True,
                              credit_code=P_COMPANY["credit_code"], legal_representative=P_COMPANY["legal_rep"],
                              address=P_COMPANY["address"], phone=P_COMPANY["phone"])
    store = add_party_profile(ProfileStore.empty(), person, label="常用原告甲")
    store = add_party_profile(store, company, label="常用单位原告")
    store = add_agent_profile(store, dict(AGENT), label="代理律师")
    return add_court_profile(store, "北京市示例区人民法院")


def _last_dialog(S):
    captured = S.take_captured()
    if not captured:
        raise RuntimeError("production code did not create a dialog")
    return captured[0]


# --------------------------------------------------------------------------- #
# 0. Shell: toasts, step strip, navigation buttons, toolbar, focus order
# ---------------------------------------------------------------------------

@state("toast-draft-saved", *NAT)
def toast_draft_saved(S):
    wizard = _at_party(S)
    helpers.set_parties(wizard)
    S.toast("toast-draft-saved", "草稿已保存",
            "已加密保存到：\n" + DESKTOP + r"\案件草稿_20261220_1030.cfdraft\n\n"
            "仅同一 Windows 账户可打开；程序不会自动保存，请妥善保留该文件。")


@state("toast-draft-opened", *DEF)
def toast_draft_opened(S):
    from drafts.schema import SCHEMA_VERSION

    wizard = _at_party(S)
    helpers.set_parties(wizard)
    S.toast("toast-draft-opened", "草稿已打开", f"已从草稿恢复：民间借贷纠纷（草稿 v{SCHEMA_VERSION}）。\n已回到上次停留的页面，可继续填写。")


@state("step-strip-states", *DEF)
def step_strip_states(S):
    wizard = _at_export(S, "loan")
    indicator = wizard.export_page.findChild(QWidget, STEP_INDICATOR)
    done_chip = indicator._chips[0]
    frames = [
        ("第 5 步为当前步，1–4 已完成（✓，可点击回退）", lambda: None),
        ("悬停已完成的步骤", lambda: S.hover(done_chip, True)),
        ("键盘焦点落在已完成的步骤", lambda: (S.hover(done_chip, False), done_chip.setFocus(Qt.FocusReason.TabFocusReason))),
    ]
    S.sequence("step-strip-states", frames,
               region=lambda: S.window_rect(indicator).adjusted(-8, -8, 8, 8), width=900, columns=1,
               note="step indicator on the export page")


@state("nav-next-states", *DEF)
def nav_next_states(S):
    wizard = _at_party(S)
    helpers.set_parties(wizard)
    S.interaction_states("nav-next-states", wizard.button(QWizard.WizardButton.NextButton),
                         note="下一步（主按钮）")


@state("nav-back-states", *DEF)
def nav_back_states(S):
    wizard = _at_party(S)
    helpers.set_parties(wizard)
    S.interaction_states("nav-back-states", wizard.button(QWizard.WizardButton.BackButton),
                         note="上一步（次按钮）")


@state("nav-finish-states", *DEF)
def nav_finish_states(S):
    wizard = _at_export(S, "loan")
    S.interaction_states("nav-finish-states", wizard.button(QWizard.WizardButton.FinishButton),
                         note="生成 Word 初稿（末页主按钮）")


@state("nav-next-disabled", *DEF)
def nav_next_disabled(S):
    wizard = _at_party(S)
    bar = wizard.button(QWizard.WizardButton.NextButton)
    S.shot("nav-next-disabled", note="当事人未填：下一步禁用")
    S.crops("nav-next-disabled", [bar, wizard.button(QWizard.WizardButton.BackButton)], zoom=2.0, pad=14)


@state("toolbar-button-states", *DEF)
def toolbar_button_states(S):
    wizard = _at_party(S)
    helpers.set_parties(wizard)
    S.interaction_states("toolbar-button-states", wizard.save_draft_button,
                         states=("normal", "hover", "focus"), note="顶部草稿操作栏：保存草稿")


@state("focus-walk-party", *DEF)
def focus_walk_party(S):
    wizard = _at_party(S)
    helpers.set_parties(wizard)
    wizard.party_page.plaintiff_widgets[0]["name"].setFocus(Qt.FocusReason.OtherFocusReason)
    S.focus_walk("focus-walk-party", 24, note="Tab order on the party page")


@state("focus-walk-loan", *DEF)
def focus_walk_loan(S):
    wizard = _at_claim(S, "loan", fill=True)
    _page(wizard, "loan").disbursement_mode_combo.setFocus(Qt.FocusReason.OtherFocusReason)
    S.focus_walk("focus-walk-loan", 26, note="Tab order on the loan claim page")


@state("focus-walk-export", *DEF)
def focus_walk_export(S):
    wizard = _at_export(S, "loan")
    wizard.export_page.change_dir_btn.setFocus(Qt.FocusReason.OtherFocusReason)
    S.focus_walk("focus-walk-export", 16, note="Tab order on the export page")


@state("focus-walk-case", *DEF)
def focus_walk_case(S):
    wizard = _at_case(S)
    wizard.case_selection_page._case_cards[0][1].setFocus(Qt.FocusReason.OtherFocusReason)
    S.focus_walk("focus-walk-case", 11, note="Tab order on the case selection page")


# --------------------------------------------------------------------------- #
# 1. Welcome
# ---------------------------------------------------------------------------

@state("welcome-default", *MIN, "laptop", "max", "dpi150")
def welcome_default(S):
    wizard = _at_welcome(S)
    S.shot("welcome-default", note=f"landing page, production mode, window {wizard.width()}x{wizard.height()}")


@state("welcome-demo", *NAT)
def welcome_demo(S):
    wizard = _at_welcome(S, demo=True)
    S.shot("welcome-demo", note="demo mode: badge + test-data button")


@state("welcome-chip-states", *DEF)
def welcome_chip_states(S):
    wizard = _at_welcome(S)
    chip = wizard.welcome_page._quick_case_buttons[0][1]
    S.interaction_states("welcome-chip-states", chip, states=("normal", "hover", "focus"),
                         note="案由直达按钮")


@state("welcome-cta-states", *DEF)
def welcome_cta_states(S):
    wizard = _at_welcome(S)
    S.interaction_states("welcome-cta-states", wizard.welcome_page.start_btn,
                         note="开始填写案件（主按钮）")


@state("dialog-demo-filled", *NAT)
def dialog_demo_filled(S):
    wizard = _at_welcome(S, demo=True)
    wizard._demo_fill()
    S.show_dialog("dialog-demo-filled", _last_dialog(S), note="演示数据填入后的提示（生产代码构造）")


# --------------------------------------------------------------------------- #
# 2. Case selection
# ---------------------------------------------------------------------------

@state("case-default-loan", *MIN, "laptop", "max", "dpi150")
def case_default_loan(S):
    wizard = _at_case(S)
    S.shot("case-default-loan", note="fresh start: no case preselected; Next disabled (legacy state ID retained)")
    cards = wizard.case_selection_page._case_cards
    S.crops("case-default-loan", [cards[0][1], cards[1][1]], zoom=1.5, pad=10)


@state("case-selected-labor", *NAT)
def case_selected_labor(S):
    wizard = _at_case(S, "labor")
    S.shot("case-selected-labor", note="劳动报酬 selected: procedure notice under the list")


@state("case-selected-contract", *DEF)
def case_selected_contract(S):
    wizard = _at_case(S, "contract")
    S.shot("case-selected-contract", note="买卖合同 selected (meta tag 出卖人 / 买受人)")


@state("case-selected-child_support", *DEF)
def case_selected_child_support(S):
    wizard = _at_case(S, "child_support")
    S.shot("case-selected-child_support", note="抚养费 selected (meta tag 1–5名子女 · 3份文书)")


@state("case-card-states", *DEF)
def case_card_states(S):
    wizard = _at_case(S)
    unselected = wizard.case_selection_page._case_cards[1][1]
    S.interaction_states("case-card-states", unselected, note="未选中的案由卡：normal / hover / pressed / 焦点")


# --------------------------------------------------------------------------- #
# 3. Party
# ---------------------------------------------------------------------------

@state("party-initial-untouched", *NAT)
def party_initial_untouched(S):
    wizard = _at_party(S)
    S.shot("party-initial-untouched", note="first visit: blank cards, no message, 下一步 disabled")


@state("party-ready", *MIN, "laptop", "dpi150")
def party_ready(S):
    wizard = _at_party(S)
    helpers.set_parties(wizard)
    S.shot("party-ready", note="both cards filled with fictional parties")


@state("party-touched-missing-names", *NAT)
def party_touched_missing_names(S):
    wizard = _at_party(S)
    wizard.party_page._on_field_edited()
    S.shot("party-touched-missing-names", note="after first edit: blocking message in the fixed header")
    S.crops("party-touched-missing-names", [wizard.party_page.msg_label], zoom=1.5, pad=10)


@state("party-blocked-next-focus", *DEF)
def party_blocked_next_focus(S):
    wizard = _at_party(S)
    helpers.set_parties(wizard)
    wizard.party_page.add_party_ui(1)
    wizard.next()
    _expect(wizard, wizard.PAGE_PARTY, "blocked next")
    S.shot("party-blocked-next-focus", note="Next pressed with an extra blank card: focus moves to the empty name")
    S.crops("party-blocked-next-focus", [wizard.party_page.msg_label, wizard.party_page.defendant_widgets[1]["group"]], zoom=1.2)


@state("party-advisory-phone", *DEF)
def party_advisory_phone(S):
    wizard = _at_party(S)
    helpers.set_parties(wizard)
    wizard.party_page.defendant_widgets[0]["phone"].setText("123")
    wizard.party_page._on_field_edited()
    S.shot("party-advisory-phone", note="phone length advisory distinct from a blocking error")
    S.crops("party-advisory-phone", [wizard.party_page.msg_label], zoom=1.5, pad=10)


@state("dialog-party-delete-confirm", *MIN)
def dialog_party_delete_confirm(S):
    wizard = _at_party(S)
    helpers.set_parties(wizard)
    wizard.party_page.defendant_widgets[0]["delete_btn"].click()
    S.show_dialog("dialog-party-delete-confirm", _last_dialog(S), note="cancel by default, explain linked data")


@state("dialog-agent-delete-confirm", *NAT)
def dialog_agent_delete_confirm(S):
    page = _at_party(S).party_page
    page.agent_toggle_btn.click()
    page.agent_name_edit.setText("代理人（虚构）")
    page.agent_toggle_btn.click()
    S.show_dialog("dialog-agent-delete-confirm", _last_dialog(S), note="confirm clearing an entered agent")


@state("party-plaintiff-company", *DEF)
def party_plaintiff_company(S):
    wizard = _at_party(S)
    helpers.set_parties(wizard, plaintiffs=[P_COMPANY])
    S.shot("party-plaintiff-company", note="plaintiff as 单位/企业: credit-code and legal-representative rows")


@state("party-defendant-company", *NAT)
def party_defendant_company(S):
    wizard = _at_party(S)
    helpers.set_parties(wizard, defendants=[D_COMPANY])
    S.shot("party-defendant-company", note="defendant as 单位/企业 next to a natural-person plaintiff")


@state("party-multi", *MIN_O)
def party_multi(S):
    wizard = _at_party(S)
    helpers.set_parties(wizard, plaintiffs=[P_PERSON, P_COMPANY, P_SECOND],
                        defendants=[D_PERSON, D_SECOND, D_COMPANY])
    wizard.party_page.add_party_ui(2)
    wizard.party_page.third_party_widgets[0]["name"].setText("示例第三人（测试）")
    S.shot("party-multi", note="3 plaintiffs, 3 defendants (one company) and one third party")


@state("party-card-collapsed", *DEF)
def party_card_collapsed(S):
    wizard = _at_party(S)
    helpers.set_parties(wizard)
    card = wizard.party_page.defendant_widgets[0]
    wizard.party_page._toggle_party_collapse(card)
    S.shot("party-card-collapsed", note="collapsed card shows a summary line")
    S.crops("party-card-collapsed", [card["group"]], zoom=1.5, pad=10)


@state("party-optional-expanded", *DEF)
def party_optional_expanded(S):
    wizard = _at_party(S)
    helpers.set_parties(wizard)
    card = wizard.party_page.plaintiff_widgets[0]
    wizard.party_page._set_optional_expanded(card, True)
    card["id_type"].setText("居民身份证")
    card["workplace"].setText("示例工作单位")
    S.shot("party-optional-expanded", note="natural person: supplementary fields expanded")


@state("party-optional-expanded-company", *DEF)
def party_optional_expanded_company(S):
    wizard = _at_party(S)
    helpers.set_parties(wizard, plaintiffs=[P_COMPANY])
    card = wizard.party_page.plaintiff_widgets[0]
    wizard.party_page._set_optional_expanded(card, True)
    S.shot("party-optional-expanded-company", note="company: supplementary fields expanded (2 fields)")


@state("party-ethnicity-other", *DEF)
def party_ethnicity_other(S):
    wizard = _at_party(S)
    helpers.set_parties(wizard)
    card = wizard.party_page.plaintiff_widgets[0]
    card["ethnicity"].setCurrentText("其他")
    S.shot("party-ethnicity-other", note="ethnicity 其他 reveals a free-text row")
    S.crops("party-ethnicity-other", [card["group"]], zoom=1.2, pad=10)


@state("party-agent-open", *NAT)
def party_agent_open(S):
    wizard = _at_party(S)
    helpers.set_parties(wizard)
    wizard.party_page.set_agent_data(dict(AGENT))
    S.shot("party-agent-open", note="agent section expanded and filled")


@state("party-property-addr-hint", *DEF)
def party_property_addr_hint(S):
    wizard = _at_party(S, "property")
    helpers.set_parties(wizard)
    S.shot("party-property-addr-hint", note="property case: service-address hint on the defendant card")


@state("party-long-values", *MIN_O)
def party_long_values(S):
    wizard = _at_party(S)
    helpers.set_parties(wizard, plaintiffs=[dict(P_PERSON, name=LONG_NAME, address=LONG_ADDRESS)])
    S.shot("party-long-values", note="long fictional name and address")


# --------------------------------------------------------------------------- #
# 4. Loan
# ---------------------------------------------------------------------------

@state("loan-default", *NAT)
def loan_default(S):
    wizard = _at_claim(S, "loan")
    S.shot("loan-default", note="first visit: single disbursement, repayment unconfirmed warning visible")


@state("loan-single-complete", *MIN, "laptop", "dpi150")
def loan_single_complete(S):
    wizard = _at_claim(S, "loan", fill=True)
    S.shot("loan-single-complete", note="single disbursement, never repaid, all fields filled")


@state("loan-multi-empty", *NAT)
def loan_multi_empty(S):
    wizard = _at_claim(S, "loan")
    _page(wizard, "loan").set_disbursement_mode("multiple")
    wizard.next()
    _expect(wizard, wizard.PAGE_LOAN_CLAIM, "loan multi empty")
    S.shot("loan-multi-empty", note="multiple disbursements without rows; Next pressed -> blocked")


@state("loan-multi-ready", *DEF)
def loan_multi_ready(S):
    wizard = _at_claim(S, "loan")
    page = _page(wizard, "loan")
    page.set_disbursement_mode("multiple")
    page.set_disbursement_rows([
        {"date": "2023-01-01", "amount": "20000", "method": "银行转账", "voucher": "转账凭证"},
        {"date": "2023-02-01", "amount": "30000", "method": "微信", "voucher": "微信记录"},
    ])
    S.shot("loan-multi-ready", note="2 valid rows: summary shown, apply button enabled")
    S.crops("loan-multi-ready", [page.disbursement_panel], zoom=1.2, pad=10)


@state("loan-multi-principal-mismatch", *DEF)
def loan_multi_principal_mismatch(S):
    wizard = _at_claim(S, "loan")
    page = _page(wizard, "loan")
    page.set_disbursement_mode("multiple")
    page.set_disbursement_rows([
        {"date": "2023-01-01", "amount": "20000", "method": "银行转账", "voucher": "转账凭证"},
        {"date": "2023-02-01", "amount": "30000", "method": "微信", "voucher": "微信记录"},
    ])
    page.principal.setText("45000")
    S.shot("loan-multi-principal-mismatch", note="principal differs from the row total")
    S.crops("loan-multi-principal-mismatch", [page.disbursement_hint], zoom=1.5, pad=10)


@state("loan-repayment-yes-empty", *DEF)
def loan_repayment_yes_empty(S):
    wizard = _at_claim(S, "loan", fill=True)
    page = _page(wizard, "loan")
    page.repayment_yes.setChecked(True)
    S.shot("loan-repayment-yes-empty", note="repayment = yes without rows: warning")
    S.crops("loan-repayment-yes-empty", [page.repayment_hint], zoom=1.5, pad=10)


@state("loan-repayment-valid", *DEF)
def loan_repayment_valid(S):
    wizard = _at_claim(S, "loan", fill=True)
    page = _page(wizard, "loan")
    page.repayment_yes.setChecked(True)
    page.set_repayment_rows([
        {"date": "2024-01-10", "amount": "10000", "method": "银行转账", "note": "第一笔"},
        {"date": "2024-03-15", "amount": "5000", "method": "微信", "note": "第二笔"},
    ])
    page.remaining_principal.setText("35000")
    S.shot("loan-repayment-valid", note="repayment rows + remaining principal")


@state("loan-guarantor-present-unmarked", *LAP)
def loan_guarantor_present_unmarked(S):
    wizard = _at_claim(S, "loan", fill=True)
    _page(wizard, "loan").set_guarantor_mode("present")
    S.shot("loan-guarantor-present-unmarked", note="guarantor = present, nobody marked: warning")


@state("loan-guarantor-marked-unconfigured", *DEF)
def loan_guarantor_marked_unconfigured(S):
    wizard = _at_claim(S, "loan", fill=True)
    page = _page(wizard, "loan")
    page.set_guarantor_mode("present")
    _first_guarantor_row(page)["is_guarantor"].setChecked(True)
    S.shot("loan-guarantor-marked-unconfigured", note="defendant marked as guarantor, type/period unselected")


@state("loan-guarantor-general", *LAP)
def loan_guarantor_general(S):
    wizard = _at_claim(S, "loan", fill=True, defendants=[D_PERSON, D_SECOND])
    page = _page(wizard, "loan")
    page.set_guarantor_mode("present")
    row = _first_guarantor_row(page)
    row["is_guarantor"].setChecked(True)
    _pick(row["guarantee_type"], "general")
    _pick(row["guarantee_period_mode"], "agreed")
    row["guarantee_period_text"].setText("主债务履行期届满之日起二年")
    row["guarantee_date"].setText("2023-01-01")
    S.shot("loan-guarantor-general", note="general guarantee configured; 先诉抗辩权 notice")


def _first_guarantor_row(page):
    if not page._guarantor_rows:
        raise RuntimeError("no guarantor row was created")
    return next(iter(page._guarantor_rows.values()))


@state("loan-rate-valid", *DEF)
def loan_rate_valid(S):
    wizard = _at_claim(S, "loan", fill=True)
    _page(wizard, "loan").rate.setText("14.6")
    S.shot("loan-rate-valid", note="interest rate filled: reminder visible")


@state("loan-demand-mismatch", *DEF)
def loan_demand_mismatch(S):
    wizard = _at_claim(S, "loan", fill=True)
    _page(wizard, "loan").demand_method.setText("")
    S.shot("loan-demand-mismatch", note="demand time without demand method: warning")


@state("loan-long-facts", *LAP)
def loan_long_facts(S):
    wizard = _at_claim(S, "loan", fill=True)
    page = _page(wizard, "loan")
    page.extra_claims.setPlainText("判令被告支付利息人民币3000元；\n判令被告承担本案诉讼费用；\n判令被告承担律师费人民币5000元；")
    page.extra_facts.setPlainText(LONG_PARAGRAPH)
    S.shot("loan-long-facts", note="long fictional supplement text in the bounded text areas")
    _next_to_export(wizard)
    S.shot("export-long-content", note="live preview with long supplement content")


def _next_to_export(wizard):
    wizard.next()
    _expect(wizard, wizard.PAGE_EVIDENCE, "evidence after long facts")
    wizard.next()
    _expect(wizard, wizard.PAGE_EXPORT, "export after long facts")


# --------------------------------------------------------------------------- #
# 5. Contract
# ---------------------------------------------------------------------------

@state("contract-default", *NAT)
def contract_default(S):
    wizard = _at_claim(S, "contract")
    S.shot("contract-default", note="role unselected: seller sections + blocking notice")


@state("contract-seller-default", *DEF)
def contract_seller_default(S):
    wizard = _at_claim(S, "contract")
    _page(wizard, "contract").set_contract_role("seller")
    S.shot("contract-seller-default", note="seller role, everything unconfirmed")


@state("contract-seller-complete", *MIN, "dpi150")
def contract_seller_complete(S):
    wizard = _at_claim(S, "contract", fill=True)
    S.shot("contract-seller-complete", note="seller path fully filled")


@state("contract-seller-conflict", *DEF)
def contract_seller_conflict(S):
    wizard = _at_claim(S, "contract", fill=True)
    page = _page(wizard, "contract")
    page.del_no.setChecked(True)
    page.sign_yes.setChecked(True)
    S.shot("contract-seller-conflict", note="未交货 + 已签收 conflict warning")


@state("contract-seller-delivered-no-date", *DEF)
def contract_seller_delivered_no_date(S):
    wizard = _at_claim(S, "contract", fill=True)
    page = _page(wizard, "contract")
    page.delivery_date.setText("")
    page.del_yes.setChecked(True)
    S.shot("contract-seller-delivered-no-date", note="已交货 without a delivery date")


@state("contract-penalty-calc-daily", *DEF)
def contract_penalty_calc_daily(S):
    wizard = _at_claim(S, "contract", fill=True)
    page = _page(wizard, "contract")
    page.overdue_end.setText("2023-03-08")
    page.calc_penalty_daily_5_per_10k()
    S.shot("contract-penalty-calc-daily", note="helper calculation wrote 105.00 into the penalty field")
    S.crops("contract-penalty-calc-daily", [page.seller_amounts_box], zoom=1.2, pad=10)


@state("contract-buyer-default", *NAT)
def contract_buyer_default(S):
    wizard = _at_claim(S, "contract")
    _page(wizard, "contract").set_contract_role("buyer")
    S.shot("contract-buyer-default", note="buyer role, nothing selected")


@state("contract-buyer-realestate-blocked", *MIN_O)
def contract_buyer_realestate_blocked(S):
    wizard = _at_claim(S, "contract")
    page = _page(wizard, "contract")
    page.set_contract_role("buyer")
    _pick(page.buyer_subject_combo, "real_estate")
    S.shot("contract-buyer-realestate-blocked", note="real estate selected: long blocking notice")


@state("contract-buyer-quality", *DEF)
def contract_buyer_quality(S):
    wizard = _at_claim(S, "contract")
    page = _page(wizard, "contract")
    page.set_contract_role("buyer")
    _pick(page.buyer_subject_combo, "movable_goods")
    _pick(page.buyer_delivery_combo, "delivered_defective")
    _pick(page.buyer_breach_combo, "quality_defect")
    S.shot("contract-buyer-quality", note="quality defect: quality-objection radios and date row appear")


@state("contract-buyer-claims-termination-notified", *DEF)
def contract_buyer_claims_termination_notified(S):
    wizard = _at_claim(S, "contract")
    page = _page(wizard, "contract")
    page.set_contract_role("buyer")
    _pick(page.buyer_subject_combo, "movable_goods")
    _pick(page.buyer_delivery_combo, "undelivered")
    _pick(page.buyer_breach_combo, "non_delivery")
    page.set_buyer_claims(("termination",))
    _pick(page.buyer_term_basis_combo, "already_notified")
    S.shot("contract-buyer-claims-termination-notified", note="termination claim: basis row and notice date row")


@state("contract-buyer-claims-exclusive", *DEF)
def contract_buyer_claims_exclusive(S):
    wizard = _at_claim(S, "contract")
    page = _page(wizard, "contract")
    page.set_contract_role("buyer")
    _pick(page.buyer_subject_combo, "movable_goods")
    _pick(page.buyer_delivery_combo, "undelivered")
    _pick(page.buyer_breach_combo, "non_delivery")
    page.set_buyer_claims(("delivery", "termination"))
    S.shot("contract-buyer-claims-exclusive", note="delivery + termination: mutually exclusive warning")


@state("contract-buyer-reference-expanded", *LAP)
def contract_buyer_reference_expanded(S):
    wizard = _at_claim(S, "contract")
    page = _page(wizard, "contract")
    page.set_contract_role("buyer")
    page.buyer_reference_toggle.setChecked(True)
    S.shot("contract-buyer-reference-expanded", note="buyer reference panel expanded")


def _populate_buyer(page):
    page.set_contract_role("buyer")
    page.contract_date.setText("2026-06-01")
    page.contract_name.setText("示例设备采购合同")
    page.product_name.setText("2台示例加工设备")
    page.total_amount.setText("120000")
    _pick(page.buyer_subject_combo, "movable_goods")
    page.buyer_paid_amount.setText("60000")
    page.buyer_pay_date.setText("2026-06-05")
    _pick(page.buyer_delivery_combo, "undelivered")
    _pick(page.buyer_breach_combo, "non_delivery")
    page.buyer_breach_detail.setPlainText("约定2026年8月1日交货，卖方经催告仍未交付。")
    page.set_buyer_claims(("termination", "refund", "penalty"))
    _pick(page.buyer_term_basis_combo, "already_notified")
    page.buyer_termination_date.setText("2026-09-01")
    page.buyer_refund_amount.setText("60000")
    page.buyer_penalty_amount.setText("6000")
    page.court_name.setText("北京市示例区人民法院")
    return page


@state("contract-buyer-complete", *DEF)
def contract_buyer_complete(S):
    wizard = _at_claim(S, "contract")
    _populate_buyer(_page(wizard, "contract"))
    S.shot("contract-buyer-complete", note="buyer path fully filled; standing reminder visible")


@state("contract-lawyer-fee-dialog", *NAT)
def contract_lawyer_fee_dialog(S):
    wizard = _at_claim(S, "contract", fill=True)
    _page(wizard, "contract")._open_lawyer_fee_quick_fill()
    S.show_dialog("contract-lawyer-fee-dialog", _last_dialog(S), note="快捷填写：律师费 (contract wording)")


# --------------------------------------------------------------------------- #
# 6. Property
# ---------------------------------------------------------------------------

@state("property-default", *NAT)
def property_default(S):
    wizard = _at_claim(S, "property")
    S.shot("property-default", note="first visit: 系统计算 box before any input")


@state("property-calculated", *MIN_O, "dpi150")
def property_calculated(S):
    wizard = _at_claim(S, "property", fill=True)
    S.shot("property-calculated", note="four inputs valid: months and principal computed")


@state("property-user-total-mismatch", *DEF)
def property_user_total_mismatch(S):
    wizard = _at_claim(S, "property", fill=True)
    page = _page(wizard, "property")
    page.total_input.setText("7000")
    page.update_calc()
    S.shot("property-user-total-mismatch", note="user total differs from the computed amount")


@state("property-reversed-period", *MIN_O, "dpi150")
def property_reversed_period(S):
    page = _at_claim(S, "property", fill=True).property_claim_page
    page.period_end.setText("2023-01-01")
    S.settle()
    page.findChild(QScrollArea).ensureWidgetVisible(page.billing_hint)
    S.shot("property-reversed-period", note="reversed period blocks navigation and preserves manual input")


@state("property-demo-mode", *DEF)
def property_demo_mode(S):
    wizard = _at_claim(S, "property")
    wizard.property_claim_page.set_demo_mode(True)
    S.shot("property-demo-mode", note="demo badge and test-data button on the property page")


# --------------------------------------------------------------------------- #
# 7. Labor
# ---------------------------------------------------------------------------

def _labor(S, procedure=None, role=None, fill=False):
    wizard = _at_claim(S, "labor", fill=fill)
    page = _page(wizard, "labor")
    if procedure is not None:
        _pick(page.procedure_combo, procedure)
    if role is not None:
        page._role_buttons[role].setChecked(True)
    return wizard, page


@state("labor-procedure-unselected", *NAT)
def labor_procedure_unselected(S):
    wizard, _ = _labor(S)
    S.shot("labor-procedure-unselected", note="first visit already shows a blocking notice")


@state("labor-not-applied-employer-blocked", *MIN)
def labor_not_applied_employer_blocked(S):
    wizard, _ = _labor(S, "not_applied", "employer")
    S.shot("labor-not-applied-employer-blocked", note="employer as applicant: long blocking notice")


@state("labor-not-applied-role-unconfirmed", *DEF)
def labor_not_applied_role_unconfirmed(S):
    wizard, _ = _labor(S, "not_applied")
    S.shot("labor-not-applied-role-unconfirmed", note="not applied yet, role not confirmed")


@state("labor-not-applied-eligible", *DEF)
def labor_not_applied_eligible(S):
    wizard, page = _labor(S, "not_applied", "employee")
    page.arb_commission.setText("示例劳动人事争议仲裁委员会")
    S.shot("labor-not-applied-eligible", note="arbitration application stage, employee side")


@state("labor-not-accepted-refusal-unselected", *DEF)
def labor_not_accepted_refusal_unselected(S):
    wizard, _ = _labor(S, "not_accepted")
    S.shot("labor-not-accepted-refusal-unselected", note="refusal ground not selected")


@state("labor-not-accepted-no-jurisdiction-blocked", *DEF)
def labor_not_accepted_no_jurisdiction_blocked(S):
    wizard, page = _labor(S, "not_accepted", "employee")
    page._refusal_buttons["no_jurisdiction"].setChecked(True)
    page.arb_commission.setText("示例劳动人事争议仲裁委员会")
    page.arb_receipt_date.setText("2024-06-01")
    S.shot("labor-not-accepted-no-jurisdiction-blocked", note="refusal for lack of jurisdiction: blocked")


@state("labor-non-final-award-complete", *MIN, "laptop", "dpi150")
def labor_non_final_award_complete(S):
    wizard, _ = _labor(S, fill=True)
    S.shot("labor-non-final-award-complete", note="non-final award received, employee side, fully filled")


@state("labor-final-award-employer-blocked", *DEF)
def labor_final_award_employer_blocked(S):
    wizard, _ = _labor(S, "final_award", "employer")
    S.shot("labor-final-award-employer-blocked", note="final award + employer: revocation guidance")


@state("labor-acceptance-overdue-delay-unconfirmed", *DEF)
def labor_acceptance_overdue_delay_unconfirmed(S):
    wizard, _ = _labor(S, "acceptance_overdue")
    S.shot("labor-acceptance-overdue-delay-unconfirmed", note="acceptance overdue: delay tri-state row")


@state("labor-invalid-employment", *MIN_O, "dpi150")
def labor_invalid_employment(S):
    _, page = _labor(S, fill=True)
    page.emp_join_date.setText("2024-02-31")
    S.settle()
    page.findChild(QScrollArea).ensureWidgetVisible(page.employment_hint)
    S.shot("labor-invalid-employment", note="invalid employment date blocks navigation with a local hint")


@state("labor-ambiguous-wage-period", *MIN_O, "dpi150")
def labor_ambiguous_wage_period(S):
    _, page = _labor(S, fill=True)
    page.unpaid_months.setText("约3个月")
    S.settle()
    page.findChild(QScrollArea).ensureWidgetVisible(page.unpaid_period_hint)
    S.shot("labor-ambiguous-wage-period", note="ambiguous month count keeps the manual review placeholder")


@state("labor-no-contract-yes", *LAP)
def labor_no_contract_yes(S):
    wizard, page = _labor(S, fill=True)
    page.no_contract_yes.setChecked(True)
    page.double_wage_period.setText("2023-02-15 至 2024-01-14")
    page.double_wage_amount.setText("88000")
    S.shot("labor-no-contract-yes", note="unsigned contract: double-wage rows and long reference note")


@state("labor-termination-n", *NAT)
def labor_termination_n(S):
    wizard, page = _labor(S, fill=True)
    _pick(page.termination_claim_combo, "severance_n")
    _pick(page.termination_basis_combo, "art38_forced_resignation")
    page.termination_reason.setPlainText("用人单位未足额支付劳动报酬，劳动者依法通知解除。")
    page.avg_monthly_salary.setText("8500")
    page.service_years.setText("2.5")
    page.severance_amount.setText("21250")
    S.shot("labor-termination-n", note="severance N claimed: basis, reason, base, years, formula note")


@state("labor-annual-leave-yes", *DEF)
def labor_annual_leave_yes(S):
    wizard, page = _labor(S, fill=True)
    page.annual_leave_yes.setChecked(True)
    page.annual_leave_days.setText("5")
    page.annual_leave_amount.setText("3678")
    S.shot("labor-annual-leave-yes", note="annual leave claimed: days, formula note, amount")


@state("labor-tips-expanded", *NAT)
def labor_tips_expanded(S):
    wizard, page = _labor(S, fill=True)
    page.employee_evidence_tips_toggle.setChecked(True)
    page.employee_procedure_toggle.setChecked(True)
    S.shot("labor-tips-expanded", note="both collapsible reference sections expanded")


@state("labor-combo-popup", *DEF)
def labor_combo_popup(S):
    wizard, page = _labor(S)
    combo = page.procedure_combo
    S.popup("labor-combo-popup", combo.showPopup, combo.hidePopup, combo.view().window(),
            note="procedure combo drop-down with long item texts")


# --------------------------------------------------------------------------- #
# 8. Divorce
# ---------------------------------------------------------------------------

@state("divorce-default", *DEF)
def divorce_default(S):
    wizard = _at_claim(S, "divorce")
    S.shot("divorce-default", note="first visit: no child, no notice")


@state("divorce-child-without-name-blocked", *DEF)
def divorce_child_without_name_blocked(S):
    wizard = _at_claim(S, "divorce")
    _page(wizard, "divorce").child_birthday.setText("2020-01-01")
    S.shot("divorce-child-without-name-blocked", note="child birthday without a child name: warning")


@state("divorce-child-minor", *MIN)
def divorce_child_minor(S):
    wizard = _at_claim(S, "divorce", fill=True)
    S.shot("divorce-child-minor", note="minor child: visitation quick-fill button appears")


@state("divorce-ref-expanded", *LAP)
def divorce_ref_expanded(S):
    wizard = _at_claim(S, "divorce", fill=True)
    _page(wizard, "divorce").special_claims_ref_toggle.setChecked(True)
    S.shot("divorce-ref-expanded", note="divorce reference panel expanded")


@state("dialog-visitation", *NAT)
def dialog_visitation(S):
    wizard = _at_claim(S, "divorce", fill=True)
    _page(wizard, "divorce")._open_visitation_quick_fill()
    S.show_dialog("dialog-visitation", _last_dialog(S), note="快捷填写：探望安排 (custody text present)", audit=True)


@state("dialog-visitation-issue", *DEF)
def dialog_visitation_issue(S):
    wizard = _at_claim(S, "divorce", fill=True)
    page = _page(wizard, "divorce")
    page._open_visitation_quick_fill()
    S.show_dialog("dialog-visitation-issue", _last_dialog(S),
                  note="submitted empty: inline issue label", audit=True,
                  prepare=lambda dialog: dialog.submit.click())


# --------------------------------------------------------------------------- #
# 9. Rental
# ---------------------------------------------------------------------------

@state("rental-role-unselected", *DEF)
def rental_role_unselected(S):
    wizard = _at_claim(S, "rental")
    S.shot("rental-role-unselected", note="first visit already shows a blocking notice")


@state("rental-lessor-empty", *DEF)
def rental_lessor_empty(S):
    wizard = _at_claim(S, "rental")
    _page(wizard, "rental").set_rental_role("lessor")
    S.shot("rental-lessor-empty", note="lessor selected, nothing filled")


@state("rental-lessor-complete", *MIN)
def rental_lessor_complete(S):
    wizard = _at_claim(S, "rental", fill=True)
    S.shot("rental-lessor-complete", note="lessor path fully filled (termination requested, not returned)")


@state("rental-lessor-status-terminated", *DEF)
def rental_lessor_status_terminated(S):
    wizard = _at_claim(S, "rental", fill=True)
    page = _page(wizard, "rental")
    _pick(page.lease_status_combo, "terminated")
    page.termination_date.setText("2024-06-30")
    S.shot("rental-lessor-status-terminated", note="contract already terminated: termination date row")


@state("rental-lessee-default", *DEF)
def rental_lessee_default(S):
    wizard = _at_claim(S, "rental")
    _page(wizard, "rental").set_rental_role("lessee")
    S.shot("rental-lessee-default", note="lessee selected, no claim checked")


def _fill_lessee(page):
    page.set_rental_role("lessee")
    page.property_address.setText("示例市示例区示例路5号602室")
    page.contract_date.setText("2023-01-01")
    page.lease_start.setText("2023-01-01")
    page.lease_end.setText("2024-12-31")
    page.monthly_rent.setText("3000")
    page.payment_cycle.setText("按月支付")
    page.set_lessee_claims(("deposit_refund", "prepaid_refund"))
    page.deposit_paid_yes.setChecked(True)
    page.deposit_amount.setText("3000")
    page.deposit_pay_date.setText("2023-01-01")
    _pick(page.deposit_refund_status_combo, "unpaid")
    page.deposit_refund_amount.setText("3000")
    page.prepaid_period.setText("2025年1月1日至2025年1月31日")
    page.prepaid_refund_amount.setText("3000")
    _pick(page.lessee_term_basis_combo, "mutual_or_notified")
    page.termination_date.setText("2024-12-20")
    page.lessee_termination_reason.setPlainText("双方协商一致解除，已书面通知退租。")
    page.returned_yes.setChecked(True)
    page.demand_record.setPlainText("2025年1月通过微信催退押金，对方未回复。")
    page.court_name.setText("北京市示例区人民法院")
    return page


@state("rental-lessee-complete", *DEF)
def rental_lessee_complete(S):
    wizard = _at_claim(S, "rental")
    _fill_lessee(_page(wizard, "rental"))
    S.shot("rental-lessee-complete", note="lessee path fully filled (deposit + prepaid refund)")


@state("rental-lessee-claims-termination-only", *DEF)
def rental_lessee_claims_termination_only(S):
    wizard = _at_claim(S, "rental")
    page = _page(wizard, "rental")
    page.set_rental_role("lessee")
    page.set_lessee_claims(("termination",))
    S.shot("rental-lessee-claims-termination-only", note="only termination checked: deposit section becomes an empty shell")


@state("rental-lessee-claims-delivery-conflict", *DEF)
def rental_lessee_claims_delivery_conflict(S):
    wizard = _at_claim(S, "rental")
    page = _page(wizard, "rental")
    page.set_rental_role("lessee")
    page.set_lessee_claims(("delivery", "deposit_refund"))
    S.shot("rental-lessee-claims-delivery-conflict", note="delivery + deposit refund: mutually exclusive warning")


@state("rental-multi-defendant", *MIN_O)
def rental_multi_defendant(S):
    wizard = _at_claim(S, "rental", fill=True, defendants=[D_PERSON, D_SECOND])
    page = _page(wizard, "rental")
    page.sync_obligation_rows()
    S.shot("rental-multi-defendant", note="two named defendants: per-defendant obligation rows")


@state("rental-ref-expanded-lessee", *LAP)
def rental_ref_expanded_lessee(S):
    wizard = _at_claim(S, "rental")
    page = _page(wizard, "rental")
    page.set_rental_role("lessee")
    page.special_claims_ref_toggle.setChecked(True)
    S.shot("rental-ref-expanded-lessee", note="lessee reference panel expanded")


# --------------------------------------------------------------------------- #
# 10. Child support
# ---------------------------------------------------------------------------

@state("child_support-initial", *NAT)
def child_support_initial(S):
    wizard = _at_claim(S, "child_support")
    S.shot("child_support-initial", note="first visit: mode and capacity unselected, scope notice")


@state("child_support-capacity-unselected", *DEF)
def child_support_capacity_unselected(S):
    wizard = _at_claim(S, "child_support")
    _page(wizard, "child_support").set_claim_mode("arrears")
    S.shot("child_support-capacity-unselected", note="mode chosen, capacity still unselected")


@state("child_support-arrears-minor", *MIN, "laptop", "dpi150")
def child_support_arrears_minor(S):
    wizard = _at_claim(S, "child_support", fill=True)
    S.shot("child_support-arrears-minor", note="arrears mode, minor child, statutory representative, fully filled")


@state("child_support-payments-summed", *DEF)
def child_support_payments_summed(S):
    wizard = _at_claim(S, "child_support", fill=True)
    page = _page(wizard, "child_support")
    page.set_payment_rows([
        {"date": "2024-06-10", "amount": "2000", "method": "微信", "note": "示例付款"},
        {"date": "2025-01-15", "amount": "2000", "method": "银行转账", "note": "示例付款"},
    ])
    S.shot("child_support-payments-summed", note="two payment rows: reference total shown")


@state("child_support-adult-student", *DEF)
def child_support_adult_student(S):
    wizard = _at_claim(S, "child_support")
    page = _page(wizard, "child_support")
    page.set_claim_mode("arrears")
    page.set_plaintiff_capacity("adult_high_school")
    page.adult_hs_yes.setChecked(True)
    page.adult_indep_yes.setChecked(True)
    S.shot("child_support-adult-student", note="adult high-school student: two tri-state rows, no representative section")


@state("child_support-adult-other-blocked", *MIN_O)
def child_support_adult_other_blocked(S):
    wizard = _at_claim(S, "child_support")
    page = _page(wizard, "child_support")
    page.set_claim_mode("arrears")
    page.set_plaintiff_capacity("adult_other")
    S.shot("child_support-adult-other-blocked", note="adult not in school: long blocking notice")


@state("child_support-enforcement-court-blocked", *MIN_O)
def child_support_enforcement_court_blocked(S):
    wizard = _at_claim(S, "child_support", fill=True)
    _pick(_page(wizard, "child_support").enforcement_basis_combo, "court_judgment_or_mediation")
    S.shot("child_support-enforcement-court-blocked", note="already holding a court document: enforcement guidance")


@state("child_support-increase", *DEF)
def child_support_increase(S):
    wizard = _at_claim(S, "child_support")
    _page(wizard, "child_support").set_claim_mode("increase_standard")
    S.shot("child_support-increase", note="increase mode: relabelled rows, prior-instrument row")


def _fill_increase(page):
    page.set_claim_mode("increase_standard")
    page.set_plaintiff_capacity("minor")
    page.divorce_reg_yes.setChecked(True)
    page.divorce_reg_date.setText("2023-10-15")
    _pick(page.prior_instrument_combo, "divorce_registry_agreement")
    page.set_statutory_rep_data([{
        "name": "法定代理人（测试）", "relation": "母亲",
        "qualification_basis": "离婚协议约定由其直接抚养", "confirmed": True,
    }])
    page.prior_monthly_amount.setText("2000")
    page.proposed_monthly_amount.setText("3000")
    page.set_increase_grounds(["illness_or_school"])
    page.increase_reason_detail.setPlainText("子女入学后实际教育支出显著增加（示例）。")
    page.court_name.setText("北京市示例区人民法院")
    return page


@state("child_support-increase-ready", *DEF)
def child_support_increase_ready(S):
    wizard = _at_claim(S, "child_support")
    _fill_increase(_page(wizard, "child_support"))
    S.shot("child_support-increase-ready", note="increase mode fully filled")


# --------------------------------------------------------------------------- #
# 11. Labor service
# ---------------------------------------------------------------------------

@state("labor_service-initial", *DEF)
def labor_service_initial(S):
    wizard = _at_claim(S, "labor_service")
    S.shot("labor_service-initial", note="five tri-state groups unconfirmed, first notice visible")


@state("labor_service-blocked-labor", *DEF)
def labor_service_blocked_labor(S):
    wizard = _at_claim(S, "labor_service")
    _page(wizard, "labor_service").not_labor_no.setChecked(True)
    S.shot("labor_service-blocked-labor", note="employment relationship confirmed: blocked")


@state("labor_service-partial-paid-valid", *DEF)
def labor_service_partial_paid_valid(S):
    wizard = _at_claim(S, "labor_service", fill=True)
    page = _page(wizard, "labor_service")
    page.partial_yes.setChecked(True)
    page.add_payment_row("2025-04-01", "3000", "微信", "示例付款")
    page.add_payment_row("2025-04-20", "2000", "银行转账", "示例付款")
    S.shot("labor_service-partial-paid-valid", note="partial payment: rows and reference total")


@state("labor_service-interest-agreed", *DEF)
def labor_service_interest_agreed(S):
    wizard = _at_claim(S, "labor_service", fill=True)
    page = _page(wizard, "labor_service")
    _pick(page.ls_interest_mode_combo, "agreed_rate")
    page.interest_start_date.setText("2025-06-01")
    page.interest_rate.setText("3.45")
    S.shot("labor_service-interest-agreed", note="agreed interest rate: start date and rate fields")


@state("labor_service-ready", *MIN)
def labor_service_ready(S):
    wizard = _at_claim(S, "labor_service", fill=True)
    S.shot("labor_service-ready", note="fully filled, no notice")


# --------------------------------------------------------------------------- #
# 12. Evidence
# ---------------------------------------------------------------------------

def _affirm_evidence_fixture(action):
    """Explicit affirmative click for synthetic *confirmed* screenshot states.

    The capture engine normally declines all dialogs. A confirmed screenshot
    must go through the real production question and its real Yes button;
    changing the capture seam only for this action leaves every other modal
    safely rejected.
    """
    original_exec = QDialog.exec
    original_message_exec = QMessageBox.exec

    def affirm(dialog, *args, **kwargs):
        if not isinstance(dialog, QMessageBox):
            return original_exec(dialog, *args, **kwargs)
        if dialog.windowTitle() not in ("确认列入证据清单", "确认列入关联证据"):
            return original_message_exec(dialog, *args, **kwargs)
        yes = dialog.button(QMessageBox.StandardButton.Yes)
        no = dialog.button(QMessageBox.StandardButton.No)
        if yes is None or no is None:
            return original_message_exec(dialog, *args, **kwargs)
        if dialog.defaultButton() is not no or dialog.escapeButton() is not no:
            raise RuntimeError("证据确认必须安全默认取消")
        yes.click()
        if dialog.clickedButton() is not yes:
            raise RuntimeError("合成证据确认未实际点击")
        return QMessageBox.StandardButton.Yes

    QDialog.exec = affirm
    QMessageBox.exec = affirm
    try:
        return action()
    finally:
        QDialog.exec = original_exec
        QMessageBox.exec = original_message_exec


@state("evidence-suggested", *MIN, "max", "dpi150")
def evidence_suggested(S):
    wizard = _at_evidence(S, "loan")
    S.shot("evidence-suggested", note="loan suggestions loaded (tinted rows)")


@state("evidence-selection-confirmed", *MIN, "dpi150")
def evidence_selection_confirmed(S):
    page = _at_evidence(S, "loan").evidence_page
    page.table.selectRow(0)
    _affirm_evidence_fixture(page.confirm_selected_btn.click)
    assert len(page.get_exportable_evidence_items()) == 1
    page.table.selectRow(2)
    S.shot("evidence-selection-confirmed", note="one confirmed suggestion, another selected, remaining rows pending")


@state("evidence-mixed", *DEF)
def evidence_mixed(S):
    wizard = _at_evidence(S, "loan")
    page = wizard.evidence_page
    _affirm_evidence_fixture(page.confirm_all_suggestions)
    assert not page.pending_suggestion_rows()
    page.add_row("补充证据（示例）", "证明补充事实", auto_edit=False)
    S.shot("evidence-mixed", note="confirmed suggestions + one user row")


@state("evidence-all-confirmed", *DEF)
def evidence_all_confirmed(S):
    wizard = _at_evidence(S, "loan")
    _affirm_evidence_fixture(wizard.evidence_page.confirm_all_suggestions)
    assert not wizard.evidence_page.pending_suggestion_rows()
    S.shot("evidence-all-confirmed", note="all suggestions confirmed: tint removed, summary updated")


@state("evidence-empty-cleared", *DEF)
def evidence_empty_cleared(S):
    wizard = _at_evidence(S, "loan")
    wizard.evidence_page.clear_all_rows()
    S.shot("evidence-empty-cleared", note="table cleared: empty-state summary")


@state("evidence-row-selected", *DEF)
def evidence_row_selected(S):
    wizard = _at_evidence(S, "loan")
    page = wizard.evidence_page
    _affirm_evidence_fixture(page.confirm_all_suggestions)
    assert not page.pending_suggestion_rows()
    page.table.selectRow(1)
    S.shot("evidence-row-selected", note="middle row selected: move up/down and delete enabled")
    S.crops("evidence-row-selected",
            [lambda: S.window_rect(page.add_row_btn).united(S.window_rect(page.confirm_suggested_btn))],
            zoom=1.5, pad=10)


@state("evidence-linked", *DEF)
def evidence_linked(S):
    wizard = _at_claim(S, "loan", fill=True)
    _page(wizard, "loan").extra_claims.setPlainText("判令被告支付原告律师费人民币5000.00元（依据：借款协议约定）；")
    wizard.next()
    _expect(wizard, wizard.PAGE_EVIDENCE, "evidence linked")
    S.shot("evidence-linked", note="lawyer-fee claim present: linked-evidence candidates box")


@state("evidence-scroll", *DEF)
def evidence_scroll(S):
    wizard = _at_evidence(S, "loan")
    page = wizard.evidence_page
    for index in range(10):
        page.add_row(f"补充证据{index + 1}（示例）", "证明示例事实", auto_edit=False)
    S.shot("evidence-scroll", note="12+ rows: table reaches its height cap and scrolls")


@state("evidence-long-text", *DEF)
def evidence_long_text(S):
    wizard = _at_evidence(S, "loan")
    wizard.evidence_page.add_row(LONG_NAME + "合同及全部附件", LONG_PARAGRAPH[:120], auto_edit=False)
    S.shot("evidence-long-text", note="long fictional evidence name and purpose")


@state("dialog-evidence-delete-confirm", *NAT)
def dialog_evidence_delete_confirm(S):
    wizard = _at_evidence(S, "loan")
    page = wizard.evidence_page
    page.table.selectRow(0)
    page.remove_selected_rows()
    S.show_dialog("dialog-evidence-delete-confirm", _last_dialog(S), note="删除选中行 with content (production dialog)")


# --------------------------------------------------------------------------- #
# 13. Export
# ---------------------------------------------------------------------------

@state("export-default", *MIN, "max", "dpi150")
def export_default(S):
    wizard = _at_export(S, "loan")
    S.shot("export-default", note="loan case filled: cards, fee reference, live preview")


@state("export-review", *MIN, "dpi150")
def export_review(S):
    wizard = _at_claim(S, "property", fill=True)
    wizard.property_claim_page.total_input.setText("9000")
    _next_to_export(wizard)
    config = _valid_preservation()
    config.update(amount="1000", target_defendant_indices=[])
    wizard.export_page.set_preservation_data(config)
    S.shot("export-review", note="missing preservation target, manual total and pending evidence")


@state("export-private-names", *MIN, "dpi150")
def export_private_names(S):
    page = _at_export(S, "loan").export_page
    page.omit_party_names.setChecked(True)
    S.settle()
    page.workbench_splitter.widget(0).ensureWidgetVisible(page.omit_party_names, 0, 100)
    S.shot("export-private-names", note="omit names in new paths while retaining document content")


@state("export-evidence-preview", *MIN, "dpi150")
def export_evidence_preview(S):
    wizard = _at_evidence(S, "loan")
    wizard.evidence_page.add_row("借款约定（虚构）", "说明约定的本金及交付时间", auto_edit=False)
    wizard.evidence_page.add_row("转账凭证（虚构）", "核对款项交付情况", auto_edit=False)
    _click_next(wizard)
    _expect(wizard, wizard.PAGE_EXPORT, "export confirmed evidence")
    wizard.export_page._preview_tabs["evidence"].click()
    S.shot("export-evidence-preview", note="only confirmed evidence entries, in order")


@state("export-address-preview", *MIN, "dpi150")
def export_address_preview(S):
    wizard = _at_export(S, "loan", defendants=[D_COMPANY, D_SECOND])
    page = wizard.export_page
    QTest.mouseClick(page._doc_cards[2][0], Qt.MouseButton.LeftButton)
    S.shot("export-address-preview", note="service address tables for multiple parties")


@state("export-arbitration", *DEF)
def export_arbitration(S):
    wizard = _at_claim(S, "labor", fill=True)
    _pick(_page(wizard, "labor").procedure_combo, "not_applied")
    wizard.next()
    _expect(wizard, wizard.PAGE_EVIDENCE, "evidence arbitration")
    wizard.next()
    _expect(wizard, wizard.PAGE_EXPORT, "export arbitration")
    S.shot("export-arbitration", note="arbitration stage: arbitration card set, preservation disabled")


@state("export-evidence-empty-hint", *DEF)
def export_evidence_empty_hint(S):
    wizard = _at_claim(S, "loan", fill=True)
    wizard.evidence_page.clear_all_rows()
    wizard.next()
    wizard.next()
    _expect(wizard, wizard.PAGE_EXPORT, "export empty evidence")
    S.shot("export-evidence-empty-hint", note="no exportable evidence: hint above the cards")


@state("export-fee-custom-valid", *DEF)
def export_fee_custom_valid(S):
    wizard = _at_export(S, "loan")
    page = wizard.export_page
    page.court_fee_custom_input.setText("500000")
    S.shot("export-fee-custom-valid", note="custom amount trial: fee estimate shown")
    S.crops("export-fee-custom-valid", [page.court_fee_group], zoom=1.3, pad=10)


@state("export-fee-custom-invalid", *DEF)
def export_fee_custom_invalid(S):
    wizard = _at_export(S, "loan")
    wizard.export_page.court_fee_custom_input.setText("abc")
    S.shot("export-fee-custom-invalid", note="invalid custom amount: notice")
    S.crops("export-fee-custom-invalid", [wizard.export_page.court_fee_group], zoom=1.3, pad=10)


@state("export-fee-divorce", *DEF)
def export_fee_divorce(S):
    wizard = _at_export(S, "divorce")
    S.shot("export-fee-divorce", note="divorce case: per-case fee wording")


@state("export-preservation-on-incomplete", *NAT)
def export_preservation_on_incomplete(S):
    wizard = _at_export(S, "loan")
    wizard.export_page.preservation_checkbox.setChecked(True)
    S.shot("export-preservation-on-incomplete", note="preservation checked but not configured")


@state("export-preservation-ready", *MIN_O, "dpi150")
def export_preservation_ready(S):
    wizard = _at_export(S, "loan")
    wizard.export_page.set_preservation_data(_valid_preservation())
    S.shot("export-preservation-ready", note="preservation configured: 4th card, tab, ready status")


@state("export-preservation-preview", *MIN_O, "dpi150")
def export_preservation_preview(S):
    page = _at_export(S, "loan").export_page
    page.set_preservation_data(_valid_preservation())
    page.preview_pres_tab.click()
    S.shot("export-preservation-preview", note="preservation application with explicitly selected respondent")


@state("export-preservation-tab-unavailable", *DEF)
def export_preservation_tab_unavailable(S):
    wizard = _at_export(S, "loan")
    page = wizard.export_page
    page.preservation_checkbox.setChecked(True)
    page._switch_preview_tab("preservation")
    S.shot("export-preservation-tab-unavailable", note="preservation tab before configuration: unavailable notice in the preview")


@state("export-preservation-arbitration-blocked", *DEF)
def export_preservation_arbitration_blocked(S):
    wizard = _at_claim(S, "labor", fill=True)
    _pick(_page(wizard, "labor").procedure_combo, "not_applied")
    wizard.next()
    wizard.next()
    _expect(wizard, wizard.PAGE_EXPORT, "export arbitration preservation")
    wizard.export_page.preservation_checkbox.setChecked(True)
    S.shot("export-preservation-arbitration-blocked", note="previous selection can be unchecked")


@state("export-result-success", *MIN, "dpi150")
def export_result_success(S):
    wizard = _at_export(S, "loan")
    _real_export(wizard, S.scratch / "export-loan")
    S.show_dialog("dialog-export-success", _last_dialog(S), note="real export to a scratch folder; success notice (path scrubbed)")
    page = wizard.export_page
    if not page.last_export_dir:
        raise RuntimeError("the real export has no published result directory")
    published = Path(page.last_export_dir)
    produced = sorted(published.glob("*.docx"))
    if (not published.is_relative_to(S.scratch / "export-loan")
            or len(produced) != 3):
        raise RuntimeError("the real export produced no valid three-document result")
    # Do not overwrite the production result or its input-context identity
    # merely to replace the path with a fictional display path. The real
    # published location is already under the synthetic capture workspace.
    S.shot("export-result-success", note="actual result panel after real three-document publish")


@state("dialog-export-failed", *DEF)
def dialog_export_failed(S):
    wizard = _at_export(S, "loan")
    blocker = S.scratch / "blocker.txt"
    blocker.write_text("not a directory", encoding="utf-8")
    wizard.export_page.output_dir = str(blocker / "sub")
    wizard.button(QWizard.WizardButton.FinishButton).click()
    S.show_dialog("dialog-export-failed", _last_dialog(S), note="export error: critical notice (production dialog)")


def _real_export(wizard, target):
    target.mkdir(parents=True, exist_ok=True)
    wizard.export_page.output_dir = str(target)
    wizard.export_page.dir_label.setText(scrub(str(target)))
    wizard.button(QWizard.WizardButton.FinishButton).click()


@state("export-long-path", *MIN_O, "dpi150")
def export_long_path(S):
    wizard = _at_export(S, "loan")
    page = wizard.export_page
    long_path = DESKTOP + "\\虚构示例\\" + "ExampleCase" * 9 + "&A"
    page.output_dir = long_path
    page.dir_label.setText(long_path)
    S.settle()
    page.workbench_splitter.widget(0).ensureWidgetVisible(page.dir_label)
    S.shot("export-long-path", note="long fictional output path")
    S.crops("export-long-path", [page.dir_label.parentWidget()], zoom=1.3, pad=10)


@state("dialog-preview-complaint", *NAT)
def dialog_preview_complaint(S):
    wizard = _at_export(S, "loan")
    wizard.export_page.show_preview()
    S.show_dialog("dialog-preview-complaint", _last_dialog(S), note="预览起诉状 (production dialog, live HTML)", audit=True)


@state("dialog-preservation-config", *NAT)
def dialog_preservation_config(S):
    wizard = _at_export(S, "loan")
    wizard.export_page.open_preservation_dialog()
    S.show_dialog("dialog-preservation-config", _last_dialog(S), note="配置保全信息: initial state", audit=True)


@state("dialog-preservation-config-specific", *DEF)
def dialog_preservation_config_specific(S):
    wizard = _at_export(S, "loan")
    wizard.export_page.preservation_checkbox.setChecked(True)

    def configure(dialog):
        dialog.amount_edit.setText("50000")
        dialog.clues_mode_specific.setChecked(True)
        row = dialog.add_clue_row()
        _pick(row["clue_type"], "bank_account")
        row["identifier"].setText("示例银行账号尾号6618")

    S.dialog("dialog-preservation-config-specific",
             lambda: _preservation_dialog(wizard), note="specific property clue row added",
             prepare=configure, audit=True)


@state("dialog-preservation-config-network", *DEF)
def dialog_preservation_config_network(S):
    wizard = _at_export(S, "loan")

    def configure(dialog):
        dialog.clues_mode_network.setChecked(True)
        dialog.network_inquiry_reason_edit.setPlainText("申请人系普通个人，仅掌握被申请人住所地，客观上无从查知其财产明细（示例）。")

    S.dialog("dialog-preservation-config-network", lambda: _preservation_dialog(wizard),
             note="network inquiry mode: reason field replaces clue rows", prepare=configure, audit=True)


@state("dialog-preservation-manual-claim", *MIN_O, "dpi150")
def dialog_preservation_manual_claim(S):
    from views.preservation_dialog import PreservationConfigDialog

    wizard = _at_claim(S, "divorce", fill=True)
    wizard.divorce_claim_page.support_monthly.clear()
    wizard.divorce_claim_page.asset_description.setText("虚构财产归被告，被告向原告支付折价款50000元")
    wizard.next()
    wizard.next()
    _expect(wizard, wizard.PAGE_EXPORT, "manual monetary claim")
    S.dialog("dialog-preservation-manual-claim",
             lambda: PreservationConfigDialog(wizard, _valid_preservation(), wizard.export_page),
             note="free text alone never establishes a monetary request", audit=True)


@state("dialog-preservation-long-respondent", *MIN_O, "dpi150")
def dialog_preservation_long_respondent(S):
    from views.preservation_dialog import PreservationConfigDialog

    company = dict(D_COMPANY, name="测试单位A&B（虚构）" + "VeryLongName" * 7)
    wizard = _at_export(S, "loan", defendants=[company])

    def reveal(dialog):
        QTimer.singleShot(0, lambda: dialog.scroll_area.ensureWidgetVisible(dialog.defendant_checkboxes[0]))

    S.dialog("dialog-preservation-long-respondent",
             lambda: PreservationConfigDialog(wizard, _valid_preservation(), wizard.export_page),
             note="long unbroken name and literal ampersand in a narrow dialog", prepare=reveal, audit=True)


@state("dialog-preservation-clue-delete-confirm", *DEF)
def dialog_preservation_clue_delete_confirm(S):
    from views.preservation_dialog import PreservationConfigDialog

    wizard = _at_export(S, "loan")
    dialog = PreservationConfigDialog(wizard, _valid_preservation(), wizard.export_page)
    remove = dialog._clue_row_widgets[0]["widget"].findChild(QPushButton)
    remove.click()
    QTimer.singleShot(0, lambda: dialog.scroll_area.ensureWidgetVisible(remove))
    S.show_dialog("dialog-preservation-clue-delete-confirm", _last_dialog(S),
                  note="cancel by default before removing an entered clue", behind=(dialog,))


@state("dialog-preservation-config-ready", *DEF)
def dialog_preservation_config_ready(S):
    wizard = _at_export(S, "loan")
    from views.preservation_dialog import PreservationConfigDialog
    S.dialog("dialog-preservation-config-ready",
             lambda: PreservationConfigDialog(wizard, _valid_preservation(), wizard.export_page),
             note="fully configured: green ready banner", audit=True)


def _preservation_dialog(wizard):
    from views.preservation_dialog import PreservationConfigDialog
    from models.preservation import default_preservation_dict
    return PreservationConfigDialog(wizard, default_preservation_dict(), wizard.export_page)


# --------------------------------------------------------------------------- #
# 14. Dialogs raised by the application itself
# ---------------------------------------------------------------------------

@state("dialog-exit-confirm", *NAT)
def dialog_exit_confirm(S):
    wizard = _at_party(S)
    helpers.set_parties(wizard)
    wizard.reject()
    S.show_dialog("dialog-exit-confirm", _last_dialog(S), note="closing a filled window: 退出确认")


@state("dialog-draft-save-confirm", *NAT)
def dialog_draft_save_confirm(S):
    wizard = _at_party(S)
    helpers.set_parties(wizard)
    from presenters.draft_presenter import DraftPresenter
    DraftPresenter(wizard, S.presenter).save_draft()
    S.show_dialog("dialog-draft-save-confirm", _last_dialog(S), note="保存草稿: sensitive-data confirmation (8 lines)")


@state("dialog-draft-overwrite", *DEF)
def dialog_draft_overwrite(S):
    wizard = _at_party(S)
    helpers.set_parties(wizard)
    from presenters.draft_presenter import DraftPresenter
    existing = S.scratch / "案件草稿_示例.cfdraft"
    existing.write_text("placeholder", encoding="utf-8")
    DraftPresenter(wizard, S.presenter)._confirm_overwrite(str(existing))
    S.show_dialog("dialog-draft-overwrite", _last_dialog(S), note="覆盖草稿 (path scrubbed)")


@state("dialog-replace-session", *DEF)
def dialog_replace_session(S):
    wizard = _at_party(S)
    helpers.set_parties(wizard)
    from presenters.draft_presenter import DraftPresenter
    DraftPresenter(wizard, S.presenter)._confirm_replace_session()
    S.show_dialog("dialog-replace-session", _last_dialog(S), note="替换当前内容")


@state("dialog-info-short", *DEF)
def dialog_info_short(S):
    wizard = _at_claim(S, "loan", fill=True)
    _page(wizard, "loan").extra_claims.setPlainText("判令被告支付原告律师费人民币5000.00元（依据：借款协议约定）；")
    wizard.next()
    wizard.evidence_page.add_selected_linked_candidates()
    S.show_dialog("dialog-info-short", _last_dialog(S), note="提示: 请先勾选需要添加的关联证据。")


@state("dialog-profile-empty", *NAT)
def dialog_profile_empty(S):
    wizard = _at_party(S)
    helpers.set_parties(wizard)
    from views.profile_dialog import ProfileManagerDialog
    path = str(S.scratch / "no-such-profiles.cfprofiles")
    for suffix, tab_index in (("party", 0), ("agent", 1), ("court", 2)):
        S.dialog(f"dialog-profile-empty-{suffix}",
                 lambda: ProfileManagerDialog(wizard, wizard, profiles_path=path),
                 note=f"常用信息档案, tab {suffix}, empty store",
                 prepare=lambda dialog, index=tab_index: dialog.tabs.setCurrentIndex(index), audit=True)


@state("dialog-profile-filled", *NAT)
def dialog_profile_filled(S):
    wizard = _at_party(S)
    helpers.set_parties(wizard)
    from views.profile_dialog import ProfileManagerDialog
    path = str(S.scratch / "no-such-profiles.cfprofiles")
    store = _profile_store()
    for suffix, tab_index in (("party", 0), ("agent", 1), ("court", 2)):
        def build(index=tab_index):
            dialog = ProfileManagerDialog(wizard, wizard, profiles_path=path)
            dialog._store = store
            dialog._refresh_all_views()
            dialog.tabs.setCurrentIndex(index)
            return dialog
        S.dialog(f"dialog-profile-filled-{suffix}", build, note=f"常用信息档案, tab {suffix}, three saved entries", audit=True)


@state("dialog-profile-delete-all", *NAT)
def dialog_profile_delete_all(S):
    wizard = _at_party(S)
    helpers.set_parties(wizard)
    from views.profile_dialog import ProfileManagerDialog
    dialog = ProfileManagerDialog(wizard, wizard, profiles_path=str(S.scratch / "no-such-profiles.cfprofiles"))
    dialog._store = _profile_store()
    dialog._refresh_all_views()
    dialog._on_delete_all_clicked()
    S.show_dialog("dialog-profile-delete-all", _last_dialog(S), behind=[dialog],
                  note="删除全部常用档案 confirmation (with informative text) over the profile dialog")


@state("dialog-help", *NAT)
def dialog_help(S):
    wizard = _at_party(S)
    helpers.set_parties(wizard)
    wizard._current_draft_bar().help_button.click()
    S.show_dialog("dialog-help", _last_dialog(S), note="使用说明 (F1)", audit=True)


@state("dialog-facts-examples", *NAT)
def dialog_facts_examples(S):
    wizard = _at_claim(S, "loan", fill=True)
    from views.facts_examples_dialog import FactsExamplesDialog
    S.dialog("dialog-facts-examples", lambda: FactsExamplesDialog("loan", _page(wizard, "loan")),
             note="范例参考", audit=True)


@state("dialog-lawyer-fee", *NAT)
def dialog_lawyer_fee(S):
    wizard = _at_claim(S, "loan", fill=True)
    _page(wizard, "loan")._open_lawyer_fee_quick_fill()
    S.show_dialog("dialog-lawyer-fee", _last_dialog(S), note="快捷填写：律师费, single defendant", audit=True)


@state("dialog-lawyer-fee-multi", *DEF)
def dialog_lawyer_fee_multi(S):
    wizard = _at_claim(S, "loan", fill=True, defendants=[D_PERSON, D_SECOND])
    _page(wizard, "loan")._open_lawyer_fee_quick_fill()
    S.show_dialog("dialog-lawyer-fee-multi", _last_dialog(S), note="two defendants: responsible-party dropdown and hint", audit=True)


@state("dialog-lawyer-fee-error", *DEF)
def dialog_lawyer_fee_error(S):
    wizard = _at_claim(S, "loan", fill=True)
    from views.pages.common import LawyerFeeQuickDialog
    S.dialog("dialog-lawyer-fee-error", lambda: LawyerFeeQuickDialog("loan", parent=_page(wizard, "loan")),
             note="submitted empty: inline error label", audit=True,
             prepare=lambda dialog: dialog.submit_btn.click())


@state("popup-calendar", *DEF)
def popup_calendar(S):
    wizard = _at_claim(S, "loan", fill=True)
    field = _page(wizard, "loan").loan_date
    S.popup("popup-calendar", field._open_calendar, lambda: field._popup.hide(), lambda: field._popup,
            note="calendar popup below a date field")


# --------------------------------------------------------------------------- #
# 15. Complete flows with fictional data (wizard step transitions)
# ---------------------------------------------------------------------------

def _flow(S, seq_id, case, fill=None):
    """Walk welcome -> export with real button clicks, one frame per step.

    A click that does not advance is a broken precondition and fails the
    recipe instead of producing misleading frames.
    """
    wizard = S.fresh()
    helpers.select_case(wizard, case)
    helpers.set_parties(wizard)
    if fill is not None:
        fill(wizard)
    else:
        helpers.fill_case_facts(wizard, case)
    wizard.evidence_page.initializePage()
    wizard.restart()
    route = [wizard.PAGE_CASE_SELECTION, wizard.PAGE_PARTY, wizard._claim_page_id(case),
             wizard.PAGE_EVIDENCE, wizard.PAGE_EXPORT]
    captions = ["2 案由选择（点击“开始填写案件”）", "3 当事人（点击“下一步”）", "4 案情与请求（点击“下一步”）",
                "5 证据清单（点击“下一步”）", "6 核对与导出（点击“下一步”）"]
    frames = [(f"{case} · 1 欢迎页", lambda: None)]
    for expected, caption in zip(route, captions):
        def step(expected=expected):
            if wizard.currentId() == wizard.PAGE_WELCOME:
                QTest.mouseClick(wizard.welcome_page.start_btn, Qt.MouseButton.LeftButton)
            else:
                _click_next(wizard)
            _expect(wizard, expected, f"{seq_id}: {caption}")
        frames.append((caption, step))
    S.sequence(seq_id, frames, note=f"complete {case} flow, every step reached by a real button click",
               width=580, columns=2)
    return wizard


@state("flow-loan-full", *DEF)
def flow_loan_full(S):
    _flow(S, "flow-loan-full", "loan")


@state("flow-labor-arbitration", *DEF)
def flow_labor_arbitration(S):
    def fill(wizard):
        helpers.fill_case_facts(wizard, "labor")
        _pick(wizard.labor_claim_page.procedure_combo, "not_applied")
    _flow(S, "flow-labor-arbitration", "labor", fill)


@state("flow-rental-lessee", *DEF)
def flow_rental_lessee(S):
    _flow(S, "flow-rental-lessee", "rental", lambda wizard: _fill_lessee(wizard.rental_claim_page))


@state("flow-child-support-increase", *DEF)
def flow_child_support_increase(S):
    def fill(wizard):
        wizard.party_page.plaintiff_widgets[0]["birth"].setText("2019-06-01")
        _fill_increase(wizard.child_support_claim_page)
    _flow(S, "flow-child-support-increase", "child_support", fill)


@state("flow-contract-buyer", *DEF)
def flow_contract_buyer(S):
    def fill(wizard):
        _populate_buyer(wizard.contract_claim_page)
    _flow(S, "flow-contract-buyer", "contract", fill)
