# File: utils/doc_generator.py
# Purpose: Generate the docx file for lawsuit
# Encoding: UTF-8

import os
from docx import Document
from docx.shared import Pt, Cm
from docx.enum.text import WD_PARAGRAPH_ALIGNMENT, WD_LINE_SPACING
from docx.oxml.ns import qn

from models.document_ir import (
    birth_text,
    build_address_document,
    build_arbitration_document,
    build_complaint_document,
    build_evidence_document,
    build_preservation_document,
    ethnicity_text,
    format_agent_text,
    format_party_line,
    format_statutory_rep_text,
    rep_plaintiff_names,
)

class DocumentGenerator:
    def __init__(self):
        self.doc = Document()
        self._set_global_style()

    def reset(self):
        self.doc = Document()
        self._set_global_style()

    def _set_global_style(self):
        # A4 纸 + GB/T 9704-2012 公文版式页边距（上 3.7 / 下 3.5 / 左 2.8 /
        # 右 2.6 cm，版心 15.6×24.7cm）。纸型必须与边距所引用的同一版式配套，
        # 不能停留在 python-docx 的默认 Letter；各类文书共用同一版式设置。
        for section in self.doc.sections:
            section.page_width = Cm(21.0)
            section.page_height = Cm(29.7)
            section.top_margin = Cm(3.7)
            section.bottom_margin = Cm(3.5)
            section.left_margin = Cm(2.8)
            section.right_margin = Cm(2.6)

    def _add_text(self, text, font_name, font_size, bold, align, first_line_indent):
        p = self.doc.add_paragraph()
        p.alignment = align
        p.paragraph_format.line_spacing_rule = WD_LINE_SPACING.EXACTLY
        p.paragraph_format.line_spacing = Pt(28)
        if first_line_indent > 0:
            p.paragraph_format.first_line_indent = Pt(first_line_indent)

        run = p.add_run(text)
        run.bold = bold
        run.font.size = Pt(font_size)
        run.font.name = font_name
        run._element.rPr.rFonts.set(qn('w:eastAsia'), font_name)
        return p

    def add_title(self, text):
        self._add_text(text, "SimSun", 22, True, WD_PARAGRAPH_ALIGNMENT.CENTER, 0)

    def add_heading(self, text):
        p = self._add_text(text, "SimHei", 16, True, WD_PARAGRAPH_ALIGNMENT.LEFT, 0)
        p.paragraph_format.keep_with_next = True

    def add_body(self, text, align=WD_PARAGRAPH_ALIGNMENT.JUSTIFY, first_line_indent=32):
        self._add_text(text, "FangSong_GB2312", 16, False, align, first_line_indent)

    def _add_labeled_paragraph(self, label_with_colon, content):
        """Render one SimHei label + FangSong body paragraph with shared line spacing."""
        p = self.doc.add_paragraph()
        p.paragraph_format.line_spacing_rule = WD_LINE_SPACING.EXACTLY
        p.paragraph_format.line_spacing = Pt(28)

        run1 = p.add_run(label_with_colon)
        run1.font.name = "SimHei"
        run1._element.rPr.rFonts.set(qn('w:eastAsia'), "SimHei")
        run1.font.size = Pt(16)
        run1.bold = False

        run2 = p.add_run(content)
        run2.font.name = "FangSong_GB2312"
        run2._element.rPr.rFonts.set(qn('w:eastAsia'), "FangSong_GB2312")
        run2.font.size = Pt(16)
        return p

    def add_party_block(self, title, parties):
        if len(parties) == 1:
            prefixes = [f"{title}："]
        else:
            prefixes = [f"{title}{i}：" for i in range(1, len(parties) + 1)]

        for i, party in enumerate(parties):
            self._add_labeled_paragraph(prefixes[i], self._party_line(party))

    @staticmethod
    def _birth_text(raw):
        """Delegate to shared formatting in :mod:`models.document_ir`."""
        return birth_text(raw)

    @staticmethod
    def _ethnicity_text(raw):
        """Delegate to shared formatting in :mod:`models.document_ir`."""
        return ethnicity_text(raw)

    @classmethod
    def format_party_line(cls, party):
        """Public wrapper delegating to :mod:`models.document_ir`."""
        return format_party_line(party)

    @staticmethod
    def format_agent_text(agent):
        """Return the agent paragraph text (delegated to :mod:`models.document_ir`)."""
        return format_agent_text(agent)

    @classmethod
    def _party_line(cls, party):
        return format_party_line(party)

    def add_agent_block(self, agent, label="诉讼代理人"):
        """Add the optional agent paragraph after the plaintiff/applicant block."""
        content = self.format_agent_text(agent)
        if not content:
            return
        self._add_labeled_paragraph(f"{label}：", content)

    @staticmethod
    def _rep_plaintiff_names(rep, plaintiffs):
        return rep_plaintiff_names(rep, plaintiffs)

    @classmethod
    def format_statutory_rep_text(cls, rep, plaintiff_names=""):
        """Return formatted statutory-representative text (delegated to :mod:`models.document_ir`)."""
        return format_statutory_rep_text(rep, plaintiff_names)

    def add_statutory_rep_blocks(self, reps, plaintiffs):
        """Render statutory-representative paragraphs right after the plaintiffs."""
        for rep in reps or ():
            p_names = self._rep_plaintiff_names(rep, plaintiffs)
            content = self.format_statutory_rep_text(rep, p_names)
            if not content:
                continue
            label = "共同法定代理人：" if len(p_names) > 1 else "法定代理人："
            self._add_labeled_paragraph(label, content)

    def add_claims(self, claims, heading="诉讼请求："):
        self.add_heading(heading)
        for idx, claim in enumerate(claims, 1):
            self.add_body(f"{idx}. {claim}", align=WD_PARAGRAPH_ALIGNMENT.JUSTIFY, first_line_indent=32)

    def add_facts(self, facts_text):
        self.add_heading("事实与理由：")
        # ``all_facts()`` separates the generated narrative and the optional
        # user-supplied note with a blank line; each becomes its own paragraph.
        paragraphs = [part.strip() for part in str(facts_text).split("\n\n") if part.strip()]
        if not paragraphs:
            paragraphs = [""]
        for paragraph in paragraphs:
            self.add_body(
                paragraph,
                align=WD_PARAGRAPH_ALIGNMENT.JUSTIFY,
                first_line_indent=32,
            )

    def add_footer(
        self,
        court_name,
        signer_label="具状人",
        *,
        signature_gap=28,
        plaintiff_name="",
        statutory_rep_name="",
    ):
        # Keep "此致", the recipient and the signature block on the same page.
        # A long multi-party complaint must not leave "此致" orphaned at the
        # bottom of one page while the court name starts the next.
        p = self._add_text("此致", "FangSong_GB2312", 16, False, WD_PARAGRAPH_ALIGNMENT.LEFT, 0)
        p.paragraph_format.keep_with_next = True
        p = self._add_text(
            str(court_name or ""), "FangSong_GB2312", 16, False,
            WD_PARAGRAPH_ALIGNMENT.LEFT, 0,
        )
        p.paragraph_format.keep_with_next = True
        if (statutory_rep_name or "").strip():
            p = self._add_text(
                f"{signer_label}：{plaintiff_name}", "FangSong_GB2312", 16, False,
                WD_PARAGRAPH_ALIGNMENT.RIGHT, 0,
            )
            p.paragraph_format.space_before = Pt(signature_gap)
            p.paragraph_format.keep_with_next = True
            p = self._add_text(
                "法定代理人（代签）：", "FangSong_GB2312", 16, False,
                WD_PARAGRAPH_ALIGNMENT.RIGHT, 0,
            )
            p.paragraph_format.keep_with_next = True
        else:
            p = self._add_text(
                f"{signer_label}：", "FangSong_GB2312", 16, False,
                WD_PARAGRAPH_ALIGNMENT.RIGHT, 0,
            )
            p.paragraph_format.space_before = Pt(signature_gap)
            p.paragraph_format.keep_with_next = True
        self._add_text(
            "年   月   日", "FangSong_GB2312", 16, False,
            WD_PARAGRAPH_ALIGNMENT.RIGHT, 0,
        )

    def _add_gap(self, compact=False):
        paragraph = self.doc.add_paragraph()
        if compact:
            paragraph.paragraph_format.line_spacing = Pt(6)
            paragraph.paragraph_format.space_after = Pt(0)

    @staticmethod
    def _repeat_table_header(table):
        """Mark the first row as a repeating header for multi-page tables."""
        from docx.oxml import OxmlElement

        tr_pr = table.rows[0]._tr.get_or_add_trPr()
        tr_pr.append(OxmlElement("w:tblHeader"))

    @staticmethod
    def _keep_rows_from_splitting(table):
        """Prevent a single table row from breaking across pages."""
        from docx.oxml import OxmlElement

        for row in table.rows:
            tr_pr = row._tr.get_or_add_trPr()
            tr_pr.append(OxmlElement("w:cantSplit"))

    @staticmethod
    def _keep_table_together(table):
        """Prevent a party's address table from splitting across pages."""
        from docx.oxml import OxmlElement

        for row in table.rows:
            tr_pr = row._tr.get_or_add_trPr()
            tr_pr.append(OxmlElement("w:cantSplit"))
            for cell in row.cells:
                for paragraph in cell.paragraphs:
                    paragraph.paragraph_format.keep_together = True
                    paragraph.paragraph_format.keep_with_next = True
                    paragraph.paragraph_format.space_before = Pt(0)
                    paragraph.paragraph_format.space_after = Pt(0)

    @staticmethod
    def _set_table_widths(table, widths):
        """Pin a table to fixed column widths honoured by Word and WPS.

        ``cell.width`` alone only writes ``w:tcW``. WPS keeps the original
        equal ``w:gridCol`` widths in that case, so the evidence header wrapped
        mid-word. The grid, the table width and the fixed layout must all agree.
        """
        from docx.oxml import OxmlElement
        from docx.oxml.ns import qn

        table.autofit = False
        table.allow_autofit = False

        tbl_pr = table._tbl.tblPr
        tbl_w = tbl_pr.find(qn("w:tblW"))
        if tbl_w is None:
            tbl_w = OxmlElement("w:tblW")
            tbl_pr.append(tbl_w)
        tbl_w.set(qn("w:type"), "dxa")
        tbl_w.set(qn("w:w"), str(sum(int(width.twips) for width in widths)))

        for index, width in enumerate(widths):
            column = table.columns[index]
            column.width = width
            for cell in column.cells:
                cell.width = width

    def _set_cell_text(self, cell, text, font_name, font_size, bold, line_spacing=28):
        cell.text = ""
        p = cell.paragraphs[0] if cell.paragraphs else cell.add_paragraph()
        p.paragraph_format.line_spacing_rule = WD_LINE_SPACING.EXACTLY
        p.paragraph_format.line_spacing = Pt(line_spacing)
        run = p.add_run(text)
        run.bold = bold
        run.font.size = Pt(font_size)
        run.font.name = font_name
        run._element.rPr.rFonts.set(qn('w:eastAsia'), font_name)

    @staticmethod
    def _add_pagination(doc):
        from docx.oxml import OxmlElement

        for section in doc.sections:
            footer = section.footer
            para = footer.paragraphs[0] if footer.paragraphs else footer.add_paragraph()
            para.alignment = WD_PARAGRAPH_ALIGNMENT.CENTER

            run = para.add_run("- ")

            fldChar1 = OxmlElement('w:fldChar')
            fldChar1.set(qn('w:fldCharType'), 'begin')

            instrText = OxmlElement('w:instrText')
            instrText.set(qn('xml:space'), 'preserve')
            instrText.text = " PAGE "

            fldChar2 = OxmlElement('w:fldChar')
            fldChar2.set(qn('w:fldCharType'), 'separate')

            fldChar3 = OxmlElement('w:fldChar')
            fldChar3.set(qn('w:fldCharType'), 'end')

            run._r.append(fldChar1)
            run._r.append(instrText)
            run._r.append(fldChar2)
            run._r.append(fldChar3)

            para.add_run(" -")

    def save(self, output_path):
        self.doc.save(output_path)

    def _render_pleading_body(self, ir):
        """Render the shared IR header, parties, claims, facts, and appendix."""
        self.reset()
        if ir.compact:
            self.doc.styles["Normal"].paragraph_format.space_after = Pt(4)
        self.add_title(ir.title)
        self._add_gap(ir.compact)
        for line in ir.parties:
            self._add_labeled_paragraph(f"{line.label}：", line.content)
        self._add_gap(ir.compact)
        self.add_claims(ir.claims, heading=ir.claim_heading)
        self._add_gap(ir.compact)
        self.add_facts(ir.facts_text)
        self._add_gap(ir.compact)
        if ir.appendix:
            self.add_body(ir.appendix)

    def export_complaint(self, model, file_path):
        ir = build_complaint_document(model)
        self._render_pleading_body(ir)
        self.add_footer(
            ir.recipient,
            signer_label=ir.signer_label,
            signature_gap=12 if ir.compact else 28,
            plaintiff_name=ir.signer_name,
            statutory_rep_name=ir.statutory_rep_name,
        )
        self._add_pagination(self.doc)
        self.save(file_path)

    def export_arbitration_application(self, model, file_path):
        """Write the employee-side labour arbitration application (pre-filing)."""
        ir = build_arbitration_document(model)
        self._render_pleading_body(ir)
        self.add_footer(
            ir.recipient,
            signer_label=ir.signer_label,
            signature_gap=28,
            plaintiff_name=ir.signer_name,
            statutory_rep_name=ir.statutory_rep_name,
        )
        self._add_pagination(self.doc)
        self.save(file_path)

    def export_preservation_application(self, model, file_path):
        """Write the optional litigation-stage property preservation application."""
        ir = build_preservation_document(model)
        self._render_pleading_body(ir)
        self.add_footer(
            ir.recipient,
            signer_label=ir.signer_label,
            signature_gap=28,
            plaintiff_name=ir.signer_name,
            statutory_rep_name=ir.statutory_rep_name,
        )
        self._add_pagination(self.doc)
        self.save(file_path)

    def _add_appendix(self, model, copy_label="本状"):
        """Add the attachment note: one copy per respondent/defendant.

        The count follows the defendant list actually present in the model, so
        an unusual party setup can never print a wrong number. Users edit the
        exported file to add further attachments.
        """
        defendant_count = len(model.party_manager.defendants)
        if defendant_count <= 0:
            return
        self.add_body(f"附：{copy_label}副本{defendant_count}份。")

    def export_evidence_list(self, model, file_path):
        ir = build_evidence_document(model)
        self.reset()
        self.add_title(ir.title)
        self.doc.add_paragraph()
        if ir.empty_note:
            self.add_body(ir.empty_note)

        table = self.doc.add_table(rows=1, cols=len(ir.headers))
        table.style = "Table Grid"
        for cell, heading in zip(table.rows[0].cells, ir.headers, strict=True):
            self._set_cell_text(cell, heading, "SimHei", 16, True)
        for values in ir.rows:
            for cell, text in zip(table.add_row().cells, values, strict=True):
                self._set_cell_text(cell, text, "FangSong_GB2312", 16, False)

        # Fixed widths keep the long "证明对象/目的" header on one line and
        # leave the remark column readable without inventing content.
        self._set_table_widths(table, (Cm(1.8), Cm(4.4), Cm(7.2), Cm(2.2)))
        # A long evidence list spans pages; repeat the header row so pages 2+
        # remain readable, and never split a single evidence row across pages.
        # Order matters for the OOXML row-properties sequence: cantSplit before
        # tblHeader.
        self._keep_rows_from_splitting(table)
        self._repeat_table_header(table)

        self.save(file_path)

    def export_address_form(self, model, file_path):
        # Keep each seven-row table with its own confirmation and date.
        table_font_size = 14
        table_line_spacing = 18
        self.reset()
        ir = build_address_document(model)
        self.add_title(ir.title)
        self._add_gap(compact=True)
        self.add_body(ir.introduction, align=WD_PARAGRAPH_ALIGNMENT.JUSTIFY, first_line_indent=32)
        self._add_gap(compact=True)

        for block in ir.blocks:
            table = self.doc.add_table(rows=len(block.rows), cols=2)
            table.style = "Table Grid"
            self._set_table_widths(table, (Cm(7.2), Cm(8.4)))

            for row, (label, value) in zip(table.rows, block.rows, strict=True):
                self._set_cell_text(
                    row.cells[0], label, "SimHei", table_font_size, True, table_line_spacing,
                )
                self._set_cell_text(
                    row.cells[1], value, "FangSong_GB2312", table_font_size, False, table_line_spacing,
                )

            self._keep_table_together(table)
            confirmation = self._add_text(
                block.confirmation, "FangSong_GB2312", 16, False,
                WD_PARAGRAPH_ALIGNMENT.LEFT, 0,
            )
            confirmation.paragraph_format.keep_with_next = True
            confirmation.paragraph_format.line_spacing = Pt(22)
            confirmation.paragraph_format.space_after = Pt(0)
            date_line = self._add_text(
                block.date_label, "FangSong_GB2312", 16, False,
                WD_PARAGRAPH_ALIGNMENT.LEFT, 0,
            )
            # Small gap after each signature block; the next party's table
            # otherwise starts flush against this date line.
            date_line.paragraph_format.line_spacing = Pt(22)
            date_line.paragraph_format.space_after = Pt(8)

        self._add_pagination(self.doc)
        self.save(file_path)
