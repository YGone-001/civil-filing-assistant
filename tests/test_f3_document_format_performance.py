"""Formatting-only performance change: canonical package parity with F2 setters."""

from copy import deepcopy
from pathlib import Path
from zipfile import ZipFile

from docx import Document
from docx.enum.text import WD_LINE_SPACING
from docx.oxml.ns import qn
from docx.shared import Pt
from lxml import etree
import pytest

from drafts.schema import validate_document
from helpers import make_wizard, navigate_to_export, prepare_case, _set_party
from presenters.case_checks import case_notice, preservation_notice
from presenters.model_builder import build_export_snapshot
from utils.batch_manager import BatchExportManager
from utils.doc_generator import DocumentGenerator, _cell_paragraph_template
from utils.labor_security import PROCEDURE_NOT_APPLIED
from views.draft_io import capture_draft


class _ReferenceGenerator(DocumentGenerator):
    """F2's original repeated style setters; content/layout code is shared."""

    def _set_cell_text(self, cell, text, font_name, font_size, bold, line_spacing=28):
        cell.text = ""
        p = cell.paragraphs[0] if cell.paragraphs else cell.add_paragraph()
        p.paragraph_format.line_spacing_rule = WD_LINE_SPACING.EXACTLY
        p.paragraph_format.line_spacing = Pt(line_spacing)
        run = p.add_run(text)
        run.bold = bold
        run.font.size = Pt(font_size)
        run.font.name = font_name
        run._element.rPr.rFonts.set(qn("w:eastAsia"), font_name)


def _canonical_members(path):
    with ZipFile(path) as archive:
        assert archive.testzip() is None
        members = {}
        for name in archive.namelist():
            data = archive.read(name)
            if name.endswith((".xml", ".rels")):
                data = etree.tostring(etree.fromstring(data), method="c14n")
            members[name] = data
        return members


def _compare_exports(model, tmp_path, count):
    reference_dir, old_files = BatchExportManager(_ReferenceGenerator()).run_batch_export(
        deepcopy(model), tmp_path / "ref", omit_party_names=True,
    )
    candidate_dir, new_files = BatchExportManager(DocumentGenerator()).run_batch_export(
        deepcopy(model), tmp_path / "new", omit_party_names=True,
    )
    old = {Path(path).name: path for path in old_files}
    new = {Path(path).name: path for path in new_files}
    assert len(old) == len(new) == count
    assert old.keys() == new.keys()
    for name, path in old.items():
        assert _canonical_members(path) == _canonical_members(new[name]), name
    assert len(list(Path(reference_dir).iterdir())) == len(list(Path(candidate_dir).iterdir())) == count
    return new


def _make_evidence(count):
    return [
        {"name": f"合成证据{idx:02d}-" + "虚构证据内容" * (35 if count == 50 else 1),
         "target": f"合成证明目的{idx:02d}-" + "仅供软件性能测试并非真实案情" * (40 if count == 50 else 1)
                   + ("\t制表符\n换行示例" if idx == 0 else ""),
         "suggested": False}
        for idx in range(count)
    ]


def test_style_prototype_never_contains_cell_text_and_clones_are_independent():
    generator = DocumentGenerator()
    table = generator.doc.add_table(rows=1, cols=2)
    prototype = _cell_paragraph_template("SimHei", 14, True, 18)
    before = etree.tostring(prototype, method="c14n")
    generator._set_cell_text(table.cell(0, 0), "SYNTHETIC_ONLY_A\t\n", "SimHei", 14, True, 18)
    generator._set_cell_text(table.cell(0, 1), "SYNTHETIC_ONLY_B", "SimHei", 14, True, 18)
    table.cell(0, 0).paragraphs[0].paragraph_format.keep_with_next = True
    assert "SYNTHETIC_ONLY_A" in table.cell(0, 0).text
    assert "SYNTHETIC_ONLY_A" not in table.cell(0, 1).text
    assert table.cell(0, 1).paragraphs[0].paragraph_format.keep_with_next is None
    assert etree.tostring(prototype, method="c14n") == before
    assert b"SYNTHETIC" not in before


@pytest.mark.parametrize("route,count", [("arbitration", 2), ("civil", 3), ("preservation", 4)])
def test_ordinary_route_canonical_docx_package_parity(qapp, tmp_path, route, count):
    from test_v19_preservation_application import _valid_loan_preservation
    case = "labor" if route == "arbitration" else "loan"
    wizard, _ = make_wizard(case)
    prepare_case(wizard, case)
    if route == "arbitration":
        combo = wizard.labor_claim_page.procedure_combo
        combo.setCurrentIndex(combo.findData(PROCEDURE_NOT_APPLIED))
    wizard.evidence_page.restore_evidence(case, wizard.evidence_page.USER_MODIFIED, _make_evidence(2))
    navigate_to_export(wizard)
    if route == "preservation":
        wizard.export_page.set_preservation_data(_valid_loan_preservation())
    model, choices = build_export_snapshot(wizard)
    validate_document(capture_draft(wizard))
    for notice in (case_notice(case, model, choices), preservation_notice(model)):
        assert notice is None or not notice.blocking
    _compare_exports(model, tmp_path, count)


def test_heavy_sixty_party_fifty_evidence_canonical_docx_parity(qapp, tmp_path):
    def parties(side):
        return [{"name": f"合成{side}{idx:02d}-" + "虚构测试单位描述" * 8,
                 "id_number": f"SYNTHETIC-{side}-{idx:02d}",
                 "address": f"虚构测试地点{idx:02d}" + "示例地址非真实地点" * 25,
                 "phone": "", "occupation": "测试职业" * 10}
                for idx in range(20)]
    wizard, _ = make_wizard("loan")
    prepare_case(wizard, "loan", plaintiffs=parties("P"), defendants=parties("D"), with_evidence=False)
    for row in parties("T"):
        wizard.party_page.add_party_ui(2)
        _set_party(wizard.party_page.third_party_widgets[-1], row)
    wizard.evidence_page.restore_evidence("loan", wizard.evidence_page.USER_MODIFIED, _make_evidence(50))
    wizard.setField("loan_extra_facts", ("合成补充说明，仅供性能测试，不代表实际案情。\n" * 270)[:6500])
    navigate_to_export(wizard)
    model, choices = build_export_snapshot(wizard)
    assert [len(getattr(model.party_manager, name)) for name in ("plaintiffs", "defendants", "third_parties")] == [20, 20, 20]
    assert len(model.evidences) == 50
    validate_document(capture_draft(wizard))
    notice = case_notice("loan", model, choices)
    assert notice is None or not notice.blocking
    files = _compare_exports(model, tmp_path, 3)
    # Canonical package parity above includes every XML part and binary member.
    # Confirm the actual high-cardinality table structure, not merely a digest.
    evidence = next(path for name, path in files.items() if "证据清单" in name)
    addresses = next(path for name, path in files.items() if "送达地址" in name)
    assert len(Document(evidence).tables[0].rows) == 51
    assert len(Document(addresses).tables) == 60
