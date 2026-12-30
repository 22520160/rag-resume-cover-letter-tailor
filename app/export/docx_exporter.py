import io
from pathlib import Path
import re

from docx import Document
from docx.shared import Mm, Pt, RGBColor

from app.export.assembler import (
    assemble_structured_documents,
    clean_cover_letter_prose,
    get_cover_letter_template_fields,
    is_vietnamese_text,
)
from app.export.pdf_exporter import _check_export_gate
from app.schemas.verification import SessionState


def _hex_to_rgb(hex_color: str) -> RGBColor:
    h = (hex_color or "#18181b").lstrip("#")
    if len(h) != 6:
        return RGBColor(24, 24, 27)
    return RGBColor(int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"^[-*•▪●]+\s*", "", (text or "").strip())).lower()


def _iter_all_docx_paragraphs(doc: Document):
    for p in doc.paragraphs:
        yield p
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                for p in cell.paragraphs:
                    yield p


def _replace_paragraph_preserving_style(paragraph, new_text: str) -> None:
    """Replace paragraph text in-place while keeping the first non-empty run's exact formatting."""
    runs = list(paragraph.runs)
    if not runs:
        paragraph.text = new_text
        return
    # Preserve leading bullet marker if the original paragraph started with one
    orig_full = paragraph.text
    prefix_m = re.match(r"^([-*•▪●]+\s+)", orig_full)
    final_text = f"{prefix_m.group(1)}{new_text}" if (prefix_m and not new_text.startswith(prefix_m.group(1))) else new_text

    target_idx = next((idx for idx, r in enumerate(runs) if r.text.strip()), 0)
    runs[target_idx].text = final_text
    for idx, r in enumerate(runs):
        if idx != target_idx:
            r.text = ""


def _export_inplace_original_docx(state: SessionState) -> bytes | None:
    """Clone original uploaded .docx and replace modified bullets in-place, preserving 100% original layout."""
    if (
        state.original_file_ext != ".docx"
        or not state.original_file_path
        or not Path(state.original_file_path).exists()
    ):
        return None

    assembled = assemble_structured_documents(state, preserve_style=True)
    orig_by_fact = {f.fact_id: f.content for f in state.cv_facts}
    replacements: dict[str, str] = {}
    for sec in assembled.cv.sections:
        for b in sec.bullets:
            orig_txt = orig_by_fact.get(b.fact_id)
            if orig_txt and _norm(orig_txt) != _norm(b.text):
                replacements[_norm(orig_txt)] = b.text

    doc = Document(state.original_file_path)
    if replacements:
        for para in _iter_all_docx_paragraphs(doc):
            key = _norm(para.text)
            if key in replacements:
                _replace_paragraph_preserving_style(para, replacements[key])

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def export_docx_bytes(
    state: SessionState,
    doc_type: str = "bundle",
    force_override: bool = False,
    compact: bool = False,
    preserve_style: bool = True,
) -> bytes:
    """Render DOCX:
    - For CV with original `.docx` & `preserve_style=True`: clones original `.docx` in-place (100% original format).
    - For Cover Letter: minimalist 1-page A4 format (22mm margins, Calibri 10.5pt, 3 prose paragraphs).
    """
    _check_export_gate(state, force_override)

    # Priority 1: Preserve original .docx format 100% when exporting CV only
    # (Skip in-place clone if user explicitly translated CV into a different language than the original .docx)
    orig_is_vi = is_vietnamese_text(state.raw_cv)
    lang_switched = (state.output_language == "en" and orig_is_vi) or (
        state.output_language == "vi" and not orig_is_vi
    )
    if doc_type == "cv" and preserve_style and not lang_switched:
        inplace_bytes = _export_inplace_original_docx(state)
        if inplace_bytes is not None:
            return inplace_bytes

    assembled = assemble_structured_documents(state, compact=compact, preserve_style=preserve_style)
    style = state.original_style if preserve_style else None

    doc = Document()
    is_cl_only = doc_type == "cover_letter"
    margin_mm = (18 if compact else 22) if is_cl_only else (9 if compact else 12)
    body_pt = (10.0 if compact else 10.8) if is_cl_only else (9.0 if compact else (style.body_font_size_pt if style else 9.8))
    font_name = "Calibri" if is_cl_only else (style.primary_font if (style and style.primary_font) else "Arial")
    accent_rgb = _hex_to_rgb(style.accent_color) if (style and not is_cl_only) else RGBColor(24, 24, 27)
    para_after_pt = 2 if compact else 4

    for section in doc.sections:
        section.page_width = Mm(210)
        section.page_height = Mm(297)
        section.top_margin = Mm(margin_mm)
        section.bottom_margin = Mm(margin_mm)
        section.left_margin = Mm(margin_mm)
        section.right_margin = Mm(margin_mm)

    normal_style = doc.styles["Normal"]
    normal_style.font.name = font_name
    normal_style.font.size = Pt(body_pt)

    def _add_cv_header(contact):
        p_name = doc.add_paragraph()
        p_name.paragraph_format.space_before = Pt(0)
        p_name.paragraph_format.space_after = Pt(2)
        run_name = p_name.add_run(contact.full_name)
        run_name.bold = True
        run_name.font.size = Pt(15 if compact else (style.name_font_size_pt if style else 16.5))
        run_name.font.color.rgb = accent_rgb
        run_name.font.name = font_name

        contact_parts = [
            p for p in [contact.email, contact.phone, contact.location, *contact.links] if p
        ]
        if contact_parts:
            p_c = doc.add_paragraph()
            p_c.paragraph_format.space_before = Pt(0)
            p_c.paragraph_format.space_after = Pt(6 if compact else 9)
            r_c = p_c.add_run(" | ".join(contact_parts))
            r_c.font.size = Pt(body_pt - 0.8)
            r_c.font.color.rgb = RGBColor(82, 82, 91)
            r_c.font.name = font_name

    def _add_cv():
        cv = assembled.cv
        _add_cv_header(cv.contact)
        for sec in cv.sections:
            p_sec = doc.add_paragraph()
            p_sec.paragraph_format.space_before = Pt(6 if compact else 10)
            p_sec.paragraph_format.space_after = Pt(3)
            r_sec = p_sec.add_run(sec.title.upper())
            r_sec.bold = True
            r_sec.font.size = Pt(body_pt + 0.8)
            r_sec.font.color.rgb = accent_rgb
            r_sec.font.name = font_name

            last_role = None
            for b in sec.bullets:
                role_key = (b.role, b.period)
                if b.role and role_key != last_role:
                    p_role = doc.add_paragraph()
                    p_role.paragraph_format.space_before = Pt(3 if compact else 5)
                    p_role.paragraph_format.space_after = Pt(1.5)
                    r_role = p_role.add_run(f"{b.role} ({b.period})" if b.period else b.role)
                    r_role.bold = True
                    r_role.font.size = Pt(body_pt)
                    r_role.font.name = font_name
                    last_role = role_key

                p_b = doc.add_paragraph(style="List Bullet")
                p_b.paragraph_format.space_before = Pt(0)
                p_b.paragraph_format.space_after = Pt(para_after_pt)
                r_b = p_b.add_run(b.text)
                r_b.font.size = Pt(body_pt)
                r_b.font.name = font_name

    def _add_cover_letter():
        cl = assembled.cover_letter
        fields = get_cover_letter_template_fields(
            cl, raw_jd=state.raw_jd, output_language=state.output_language
        )
        cl_font = "Calibri"
        cl_pt = 10.0 if compact else 10.8

        # 3-line minimalist left-aligned header (no box, no icon)
        p1 = doc.add_paragraph()
        p1.paragraph_format.space_before = Pt(0)
        p1.paragraph_format.space_after = Pt(2)
        r1 = p1.add_run(fields["upper_name"])
        r1.bold = True
        r1.font.size = Pt(13)
        r1.font.name = cl_font

        p2 = doc.add_paragraph()
        p2.paragraph_format.space_before = Pt(0)
        p2.paragraph_format.space_after = Pt(2)
        r2 = p2.add_run(fields["application_line"])
        r2.font.size = Pt(cl_pt)
        r2.font.name = cl_font

        p3 = doc.add_paragraph()
        p3.paragraph_format.space_before = Pt(0)
        p3.paragraph_format.space_after = Pt(14)
        r3 = p3.add_run(fields["date_line"])
        r3.font.size = Pt(cl_pt - 0.5)
        r3.font.color.rgb = RGBColor(82, 82, 91)
        r3.font.name = cl_font

        # Salutation
        ps = doc.add_paragraph()
        ps.paragraph_format.space_before = Pt(0)
        ps.paragraph_format.space_after = Pt(10)
        rs = ps.add_run(fields["salutation"])
        rs.font.size = Pt(cl_pt)
        rs.font.name = cl_font

        # Prose paragraphs (NO bullets, NO subheadings)
        if cl.blocks:
            for b in cl.blocks:
                cleaned = clean_cover_letter_prose(b.text)
                if not cleaned:
                    continue
                p = doc.add_paragraph()
                p.paragraph_format.space_before = Pt(0)
                p.paragraph_format.space_after = Pt(9 if compact else 11)
                p.paragraph_format.line_spacing = 1.45
                r = p.add_run(cleaned)
                r.font.size = Pt(cl_pt)
                r.font.name = cl_font
        else:
            doc.add_paragraph("Chưa có đoạn Cover Letter nào được chấp nhận.")

        # Sign-off & Signature
        pso = doc.add_paragraph()
        pso.paragraph_format.space_before = Pt(6)
        pso.paragraph_format.space_after = Pt(2)
        rso = pso.add_run(fields["signoff"])
        rso.font.size = Pt(cl_pt)
        rso.font.name = cl_font

        psig = doc.add_paragraph()
        psig.paragraph_format.space_before = Pt(0)
        psig.paragraph_format.space_after = Pt(0)
        rsig = psig.add_run(fields["signature_name"])
        rsig.bold = True
        rsig.font.size = Pt(cl_pt)
        rsig.font.name = cl_font

    if doc_type == "cv":
        _add_cv()
    elif doc_type == "cover_letter":
        _add_cover_letter()
    else:
        _add_cv()
        doc.add_page_break()
        _add_cover_letter()

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()
