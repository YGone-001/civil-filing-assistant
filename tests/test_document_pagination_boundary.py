"""Unicode long-input pagination regressions; the printed page must not lose text."""
from docx import Document
from docx.oxml.ns import qn
from docx.shared import Pt

from drafts.schema import EVIDENCE_TEXT_LIMITS, PARTY_TEXT_LIMITS
from helpers import make_wizard, prepare_case
from presenters.model_builder import build_case_model
from utils.doc_generator import DocumentGenerator
from utils.document_preview import build_complaint_text, build_evidence_text


def _marked(limit, prefix):
    tail = f"{prefix}-END"
    return (f"虚构{prefix}仅供工程验收文字" * limit)[:limit - len(tail)] + tail


def _cant_split(row):
    props = row._tr.trPr
    return props is not None and props.find(qn("w:cantSplit")) is not None


def test_oversized_evidence_row_can_break_instead_of_clipping(qapp, tmp_path):
    wizard, presenter = make_wizard()
    prepare_case(wizard, "loan")
    page = wizard.evidence_page
    page.clear_all_rows()
    name = _marked(EVIDENCE_TEXT_LIMITS["name"], "NAME")
    target = _marked(EVIDENCE_TEXT_LIMITS["target"], "TARGET")
    page.add_row("短行一", "虚构", auto_edit=False)
    page.add_row(name, target, auto_edit=False)
    page.add_row("短行三", "虚构", auto_edit=False)
    model = build_case_model(wizard)
    wizard.export_page.omit_party_names.setChecked(True)
    wizard.export_page.output_dir = str(tmp_path)
    presenter.on_wizard_accepted()
    path = next(tmp_path.rglob("*证据清单.docx"))
    table = Document(path).tables[0]
    assert table.rows[0]._tr.trPr.find(qn("w:tblHeader")) is not None
    assert [_cant_split(row) for row in table.rows] == [True, True, False, True]
    assert table.rows[2].cells[1].text == name
    assert table.rows[2].cells[2].text == target
    assert name in build_evidence_text(model) and target in build_evidence_text(model)
    wizard.deleteLater()


def test_fitting_evidence_rows_and_hard_linebreak_estimation():
    # Even short explicit hard lines can comprise an oversized row.
    g = DocumentGenerator()
    assert g._estimated_lines("A\nB\n", 200, 16) == 3
    assert g._estimated_lines("短文", 200, 16) == 1


def test_oversized_address_block_retains_final_confirmation_chain(qapp, tmp_path):
    wizard, presenter = make_wizard()
    name = _marked(PARTY_TEXT_LIMITS["name"], "NAME")
    address = _marked(PARTY_TEXT_LIMITS["address"], "ADDR")
    prepare_case(
        wizard, "loan",
        plaintiffs=[{"name": name, "address": address, "id_number": "示例-无效证号"}],
        defendants=[{"name": "虚构被告", "address": "虚构地址"}],
    )
    wizard.export_page.omit_party_names.setChecked(True)
    wizard.export_page.output_dir = str(tmp_path)
    presenter.on_wizard_accepted()
    doc = Document(next(tmp_path.rglob("*送达地址确认书.docx")))
    long_block, normal_block = doc.tables
    assert long_block.rows[1].cells[1].text == name
    assert long_block.rows[4].cells[1].text == address
    assert not _cant_split(long_block.rows[4])
    assert long_block.rows[4].cells[1].paragraphs[0].paragraph_format.keep_together is False
    assert long_block.rows[0].cells[0].paragraphs[0].paragraph_format.keep_with_next is False
    assert all(p.paragraph_format.keep_with_next for c in long_block.rows[-1].cells for p in c.paragraphs)
    assert all(_cant_split(row) for row in normal_block.rows)
    assert all(p.paragraph_format.keep_with_next for row in normal_block.rows for c in row.cells for p in c.paragraphs)
    assert sum(p.text.startswith("确认人") for p in doc.paragraphs) == 2
    assert all(p.paragraph_format.keep_with_next for p in doc.paragraphs if p.text.startswith("确认人"))
    wizard.deleteLater()


def test_multiple_signature_layout_has_space_without_changing_pleading_text(qapp, tmp_path):
    wizard, presenter = make_wizard()
    prepare_case(wizard, "loan", plaintiffs=[{"name": f"虚构原告{i}", "address": "示例住址"} for i in range(3)])
    wizard.loan_claim_page.extra_facts.setPlainText("末段测试文字仅用于复验落款关联。")
    model = build_case_model(wizard)
    wizard.export_page.omit_party_names.setChecked(True)
    wizard.export_page.output_dir = str(tmp_path)
    presenter.on_wizard_accepted()
    d = Document(next(tmp_path.rglob("*起诉状.docx")))
    sig = next(p for p in d.paragraphs if p.text == "具状人：")
    assert sig.paragraph_format.right_indent == Pt(112)
    assert sig.paragraph_format.space_after > Pt(28)
    assert sig.paragraph_format.keep_with_next is True
    assert any(p.paragraph_format.keep_with_next is True for p in d.paragraphs if p.text.startswith("附："))
    assert any(p.paragraph_format.keep_with_next is True for p in d.paragraphs if "末段测试文字" in p.text)
    assert "\n".join(p.text for p in d.paragraphs).split() == build_complaint_text(model).split()
    wizard.deleteLater()
