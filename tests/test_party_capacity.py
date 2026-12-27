"""The wizard must not permit more parties than its draft format can save."""

import pytest

from drafts import from_json_bytes, to_json_bytes, validate_document
from drafts.schema import MAX_PARTIES_PER_SIDE
from helpers import make_wizard, prepare_case
from views.draft_io import apply_draft, capture_draft


@pytest.mark.parametrize("kind,side,button_attr", [
    (0, "plaintiffs", "add_p_btn"),
    (1, "defendants", "add_d_btn"),
    (2, "third_parties", "add_third_btn"),
])
def test_party_capacity_and_draft_restore(qapp, isolated_home, kind, side, button_attr):
    wizard, _ = make_wizard()
    prepare_case(wizard, "loan")
    page = wizard.party_page
    cards = page.party_widgets(kind)
    button = getattr(page, button_attr)
    while len(cards) < MAX_PARTIES_PER_SIDE - 1:
        assert button.isEnabled()
        button.click()
        cards[-1]["name"].setText(f"Synthetic party {kind}-{len(cards)}")

    assert button.isEnabled()
    button.click()
    cards[-1]["name"].setText(f"Synthetic party {kind}-{len(cards)}")
    assert len(cards) == MAX_PARTIES_PER_SIDE
    assert not button.isEnabled()
    assert str(MAX_PARTIES_PER_SIDE) in button.accessibleDescription()
    assert "上限" in button.text()

    before = [card["party_id"] for card in cards]
    button.click()  # disabled UI cannot append
    page.add_party_ui(kind)  # direct/programmatic callers cannot bypass capacity
    assert [card["party_id"] for card in cards] == before
    assert page.parties_complete()

    payload = capture_draft(wizard)
    document = from_json_bytes(to_json_bytes(validate_document(payload)))
    replacement, _ = make_wizard()
    replacement.restart()
    apply_draft(replacement, document)
    restored_page = replacement.party_page
    restored = restored_page.party_widgets(kind)
    assert [card["party_id"] for card in restored] == before
    assert capture_draft(replacement)["parties"][side] == payload["parties"][side]
    restored_button = getattr(restored_page, button_attr)
    assert not restored_button.isEnabled()

    restored_page.remove_party_ui(kind, MAX_PARTIES_PER_SIDE - 1)
    assert restored_button.isEnabled()
    restored_button.click()
    assert len(restored) == MAX_PARTIES_PER_SIDE
    assert not restored_button.isEnabled()
    assert restored[-1]["party_id"] not in before
