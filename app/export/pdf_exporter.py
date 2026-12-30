from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from typing import Optional, Tuple

from fpdf import FPDF

from app.export.assembler import (
    assemble_structured_documents,
    clean_cover_letter_prose,
    get_cover_letter_template_fields,
)
from app.export.markdown_exporter import ExportBlockedError
from app.schemas.verification import SessionState

FONT_PAIRS: list[Tuple[str, Optional[str]]] = [
    (r"C:\Windows\Fonts\calibri.ttf", r"C:\Windows\Fonts\calibrib.ttf"),
    (r"C:\Windows\Fonts\segoeui.ttf", r"C:\Windows\Fonts\segoeuib.ttf"),
    (r"C:\Windows\Fonts\arial.ttf", r"C:\Windows\Fonts\arialbd.ttf"),
    ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    ("/System/Library/Fonts/Supplemental/Arial Unicode.ttf", None),
]


def _find_unicode_fonts() -> Tuple[Optional[str], Optional[str]]:
    for reg, bold in FONT_PAIRS:
        if Path(reg).exists():
            bold_ok = bold if (bold and Path(bold).exists()) else None
            return reg, bold_ok
    return None, None


def _hex_to_rgb_tuple(hex_color: str) -> tuple[int, int, int]:
    h = (hex_color or "#18181b").lstrip("#")
    if len(h) != 6:
        return (24, 24, 27)
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def _check_export_gate(state: SessionState, force_override: bool) -> None:
    if force_override or not state.verification_report:
        return
    accepted_diff_ids = {d.diff_id for d in state.diffs if d.user_decision == "accepted"}
    accepted_block_ids = {
        b.block_id for b in state.cover_letter_blocks if b.user_decision == "accepted"
    }
    blocking = [
        iss
        for iss in state.verification_report.issues
        if iss.severity == "error"
        and (
            (iss.target_type == "cv_diff" and iss.target_id in accepted_diff_ids)
            or (iss.target_type == "cover_letter" and iss.target_id in accepted_block_ids)
        )
    ]
    if blocking:
        details = "; ".join(f"[{e.target_id}] {e.message}" for e in blocking[:5])
        raise ExportBlockedError(
            f"Export blocked: {len(blocking)} accepted item(s) have unresolved verification errors: {details}"
        )


def _find_libreoffice() -> Optional[str]:
    found = shutil.which("soffice") or shutil.which("libreoffice")
    if found:
        return found
    for win_path in (
        r"C:\Program Files\LibreOffice\program\soffice.exe",
        r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
    ):
        if Path(win_path).exists():
            return win_path
    return None


def _convert_docx_bytes_to_pdf_via_libreoffice(docx_bytes: bytes) -> Optional[bytes]:
    soffice = _find_libreoffice()
    if not soffice:
        return None
    try:
        with tempfile.TemporaryDirectory() as tmp:
            in_path = Path(tmp) / "resume.docx"
            in_path.write_bytes(docx_bytes)
            res = subprocess.run(
                [soffice, "--headless", "--convert-to", "pdf", "--outdir", tmp, str(in_path)],
                capture_output=True,
                timeout=30,
                check=False,
            )
            out_pdf = Path(tmp) / "resume.pdf"
            if res.returncode == 0 and out_pdf.exists():
                return out_pdf.read_bytes()
    except Exception:  # noqa: BLE001
        return None
    return None


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip()).lower()


def _try_patch_original_pdf_inplace(state: SessionState) -> Optional[bytes]:
    """Attempt direct in-place PDF redaction + text overlay via PyMuPDF when every modified bullet
    fits comfortably within the original bounding box; return None to fall back cleanly if overflow occurs."""
    if (
        state.original_file_ext != ".pdf"
        or not state.original_file_path
        or not Path(state.original_file_path).exists()
    ):
        return None

    assembled = assemble_structured_documents(state, preserve_style=True)
    orig_by_fact = {f.fact_id: f.content for f in state.cv_facts}
    changes: list[tuple[str, str]] = []
    for sec in assembled.cv.sections:
        for b in sec.bullets:
            orig_txt = orig_by_fact.get(b.fact_id)
            if orig_txt and _norm(orig_txt) != _norm(b.text):
                # Reject in-place patching if new text is notably longer (would clip/overflow PDF box)
                if len(b.text) > max(len(orig_txt) * 1.22, len(orig_txt) + 18):
                    return None
                changes.append((orig_txt, b.text))

    # If user made no text modifications at all, return exact original PDF verbatim!
    if not changes:
        return Path(state.original_file_path).read_bytes()

    reg_font, _ = _find_unicode_fonts()
    if not reg_font:
        return None

    try:
        import fitz

        doc = fitz.open(state.original_file_path)
        for old_txt, new_txt in changes:
            matched_page = None
            union_rect = None
            for page in doc:
                rects = page.search_for(old_txt[:120])
                if rects:
                    matched_page = page
                    union_rect = rects[0]
                    for r in rects[1:]:
                        union_rect |= r
                    break
            if matched_page is None or union_rect is None:
                return None

            # Expand slightly vertically for clean descenders while staying inside line box
            box = fitz.Rect(
                union_rect.x0 - 1,
                union_rect.y0 - 1,
                union_rect.x1 + 4,
                union_rect.y1 + 2,
            )
            matched_page.add_redact_annot(box, fill=(1, 1, 1))
            matched_page.apply_redactions()

            font_sz = state.original_style.body_font_size_pt if state.original_style else 9.5
            rc = matched_page.insert_textbox(
                box,
                new_txt,
                fontsize=min(font_sz, 9.5),
                fontname="cvuni",
                fontfile=reg_font,
                color=(0.1, 0.1, 0.12),
                align=0,
            )
            if rc < 0:
                # Overflow detected -> fall back cleanly to original_style re-render
                return None

        return doc.tobytes()
    except Exception:  # noqa: BLE001
        return None


def export_pdf_bytes(
    state: SessionState,
    doc_type: str = "bundle",
    force_override: bool = False,
    compact: bool = False,
    preserve_style: bool = True,
) -> bytes:
    """Render PDF:
    - CV with original `.docx` + `preserve_style=True`: LibreOffice headless conversion if available, else original_style PDF.
    - CV with original `.pdf` + `preserve_style=True`: in-place PyMuPDF patch if safe fit, else original_style PDF.
    - Cover Letter: minimalist 1-page A4 format (22mm margins, left-aligned, 10.5pt, line-height 1.5, 3 prose paragraphs).
    """
    _check_export_gate(state, force_override)

    # Priority 1: Preserve original .docx or .pdf directly when exporting CV only
    if doc_type == "cv" and preserve_style:
        if state.original_file_ext == ".docx":
            from app.export.docx_exporter import _export_inplace_original_docx

            inplace_docx = _export_inplace_original_docx(state)
            if inplace_docx is not None:
                converted = _convert_docx_bytes_to_pdf_via_libreoffice(inplace_docx)
                if converted is not None:
                    return converted
        elif state.original_file_ext == ".pdf" and not compact:
            patched_pdf = _try_patch_original_pdf_inplace(state)
            if patched_pdf is not None:
                return patched_pdf

    assembled = assemble_structured_documents(state, compact=compact, preserve_style=preserve_style)
    style = state.original_style if preserve_style else None

    cv_margin_mm = 9.0 if compact else 12.0
    cv_body_pt = 9.0 if compact else (style.body_font_size_pt if style else 9.8)
    cv_line_h = 4.6 if compact else 5.4
    cv_sec_gap = 2.5 if compact else 4.0
    accent_rgb = _hex_to_rgb_tuple(style.accent_color) if style else (24, 24, 27)
    text_rgb = _hex_to_rgb_tuple(style.primary_color) if style else (24, 24, 27)

    pdf = FPDF(orientation="P", unit="mm", format="A4")
    pdf.set_auto_page_break(auto=True, margin=cv_margin_mm)

    reg_path, bold_path = _find_unicode_fonts()
    if reg_path:
        pdf.add_font("AtsFont", "", reg_path)
        pdf.add_font("AtsFont", "B", bold_path or reg_path)
        font_family = "AtsFont"
        unicode_ok = True
    else:
        font_family = "Helvetica"
        unicode_ok = False

    def _safe(text: str) -> str:
        if unicode_ok:
            return text
        return text.encode("latin-1", errors="replace").decode("latin-1")

    def _render_cv():
        pdf.set_margins(cv_margin_mm, cv_margin_mm, cv_margin_mm)
        pdf.set_auto_page_break(auto=True, margin=cv_margin_mm)
        pdf.add_page()
        cv = assembled.cv

        pdf.set_text_color(*accent_rgb)
        name_sz = 15 if compact else (style.name_font_size_pt if style else 16.5)
        pdf.set_font(font_family, "B", name_sz)
        pdf.multi_cell(pdf.epw, 7.5 if compact else 8.5, _safe(cv.contact.full_name), new_x="LMARGIN", new_y="NEXT")

        contact_parts = [
            p for p in [cv.contact.email, cv.contact.phone, cv.contact.location, *cv.contact.links] if p
        ]
        if contact_parts:
            pdf.set_text_color(82, 82, 91)
            pdf.set_font(font_family, "", cv_body_pt - 0.8)
            pdf.multi_cell(pdf.epw, cv_line_h - 0.4, _safe(" | ".join(contact_parts)), new_x="LMARGIN", new_y="NEXT")

        pdf.ln(1.5)
        y = pdf.get_y()
        pdf.set_draw_color(*accent_rgb)
        pdf.line(cv_margin_mm, y, 210 - cv_margin_mm, y)
        pdf.ln(cv_sec_gap)

        for sec in cv.sections:
            pdf.set_font(font_family, "B", cv_body_pt + 0.8)
            pdf.set_text_color(*accent_rgb)
            pdf.multi_cell(pdf.epw, cv_line_h + 0.5, _safe(sec.title.upper()), new_x="LMARGIN", new_y="NEXT")
            y = pdf.get_y()
            pdf.set_draw_color(228, 228, 231)
            pdf.line(cv_margin_mm, y, 210 - cv_margin_mm, y)
            pdf.ln(1.5)

            pdf.set_text_color(*text_rgb)
            last_role = None
            for b in sec.bullets:
                role_key = (b.role, b.period)
                if b.role and role_key != last_role:
                    role_line = f"{b.role}  ({b.period})" if b.period else b.role
                    pdf.set_font(font_family, "B", cv_body_pt)
                    pdf.multi_cell(pdf.epw, cv_line_h, _safe(role_line), new_x="LMARGIN", new_y="NEXT")
                    last_role = role_key
                pdf.set_font(font_family, "", cv_body_pt)
                pdf.multi_cell(pdf.epw, cv_line_h, _safe(f"•  {b.text}"), new_x="LMARGIN", new_y="NEXT")
                pdf.ln(0.5 if compact else 1.0)
            pdf.ln(cv_sec_gap)

    def _render_cover_letter():
        cl_margin = 18.0 if compact else 22.0
        cl_pt = 10.0 if compact else 10.8
        cl_line_h = 5.4 if compact else 6.0
        para_gap = 3.2 if compact else 4.2

        pdf.set_margins(cl_margin, cl_margin, cl_margin)
        pdf.set_auto_page_break(auto=True, margin=cl_margin)
        pdf.add_page()

        cl = assembled.cover_letter
        fields = get_cover_letter_template_fields(
            cl, raw_jd=state.raw_jd, output_language=state.output_language
        )

        # Minimalist 3-line left-aligned header (no box, no icon)
        pdf.set_text_color(9, 9, 11)
        pdf.set_font(font_family, "B", 13)
        pdf.multi_cell(pdf.epw, 6.8, _safe(fields["upper_name"]), new_x="LMARGIN", new_y="NEXT")

        pdf.set_text_color(39, 39, 42)
        pdf.set_font(font_family, "", cl_pt)
        pdf.multi_cell(pdf.epw, cl_line_h, _safe(fields["application_line"]), new_x="LMARGIN", new_y="NEXT")

        pdf.set_text_color(82, 82, 91)
        pdf.set_font(font_family, "", cl_pt - 0.5)
        pdf.multi_cell(pdf.epw, cl_line_h - 0.4, _safe(fields["date_line"]), new_x="LMARGIN", new_y="NEXT")
        pdf.ln(6.0)

        # Salutation
        pdf.set_text_color(24, 24, 27)
        pdf.set_font(font_family, "", cl_pt)
        pdf.multi_cell(pdf.epw, cl_line_h, _safe(fields["salutation"]), new_x="LMARGIN", new_y="NEXT")
        pdf.ln(para_gap)

        # Prose paragraphs (NO bullets, NO subheadings)
        if cl.blocks:
            for b in cl.blocks:
                cleaned = clean_cover_letter_prose(b.text)
                if not cleaned:
                    continue
                pdf.multi_cell(pdf.epw, cl_line_h, _safe(cleaned), new_x="LMARGIN", new_y="NEXT")
                pdf.ln(para_gap)
        else:
            pdf.multi_cell(
                pdf.epw,
                cl_line_h,
                _safe("Chưa có đoạn Cover Letter nào được chấp nhận."),
                new_x="LMARGIN",
                new_y="NEXT",
            )
            pdf.ln(para_gap)

        # Sign-off & Signature
        pdf.ln(2.0)
        pdf.multi_cell(pdf.epw, cl_line_h, _safe(fields["signoff"]), new_x="LMARGIN", new_y="NEXT")
        pdf.set_font(font_family, "B", cl_pt)
        pdf.multi_cell(pdf.epw, cl_line_h, _safe(fields["signature_name"]), new_x="LMARGIN", new_y="NEXT")

    if doc_type == "cv":
        _render_cv()
    elif doc_type == "cover_letter":
        _render_cover_letter()
    else:
        _render_cv()
        _render_cover_letter()

    return bytes(pdf.output())
