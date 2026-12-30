from collections import Counter
import io
from pathlib import Path
import re
from typing import Optional

from app.ingestion.cv_extractor import _detect_section
from app.schemas.judge import OriginalCvStyle

UPLOADS_DIR = Path("./data/uploads")


def save_original_cv_file(session_id: str, filename: str, data: bytes) -> tuple[str, str]:
    """Persist the original uploaded CV file linked to session_id."""
    ext = Path(filename or "resume.md").suffix.lower() or ".txt"
    target_dir = UPLOADS_DIR / session_id
    target_dir.mkdir(parents=True, exist_ok=True)
    target_path = target_dir / f"original{ext}"
    target_path.write_bytes(data)
    return str(target_path.resolve()), ext


def _clean_font_name(raw_font: str) -> str:
    if not raw_font:
        return "Inter"
    # Strip PDF subset prefix like "ABCDEE+Calibri-Bold"
    name = re.sub(r"^[A-Z]{6}\+", "", raw_font)
    name = re.split(r"[-,_]", name)[0].strip()
    mapping = {
        "calibri": "Calibri",
        "arial": "Arial",
        "helvetica": "Helvetica",
        "segoeui": "Segoe UI",
        "timesnewroman": "Times New Roman",
        "roboto": "Roboto",
        "inter": "Inter",
        "lato": "Lato",
        "opensans": "Open Sans",
        "montserrat": "Montserrat",
        "georgia": "Georgia",
        "cambria": "Cambria",
        "tahoma": "Tahoma",
        "verdana": "Verdana",
    }
    key = re.sub(r"\s+", "", name.lower())
    return mapping.get(key, name or "Inter")


def _int_color_to_hex(color_int: int) -> str:
    r = (color_int >> 16) & 255
    g = (color_int >> 8) & 255
    b = color_int & 255
    return f"#{r:02x}{g:02x}{b:02x}"


def _is_accent_color(hex_color: str) -> bool:
    """True if color is not near-black, near-white, or pure neutral gray."""
    h = hex_color.lstrip("#")
    if len(h) != 6:
        return False
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    mx, mn = max(r, g, b), min(r, g, b)
    if mx > 235 and mn > 235:
        return False  # white
    if mx < 55:
        return False  # near-black dark text
    return (mx - mn) >= 38  # noticeable chromatic saturation


def extract_pdf_style(data: bytes) -> OriginalCvStyle:
    """Extract font, sizes, accent color, 1/2-column layout, and section order from PDF via PyMuPDF."""
    import fitz

    doc = fitz.open(stream=data, filetype="pdf")
    if doc.page_count == 0:
        return OriginalCvStyle(source_format="pdf")

    font_weights: Counter[str] = Counter()
    body_size_weights: Counter[float] = Counter()
    heading_sizes: list[float] = []
    max_size = 15.0
    accent_weights: Counter[str] = Counter()
    text_color_weights: Counter[str] = Counter()

    section_order: list[str] = []
    left_sections: list[str] = []
    right_sections: list[str] = []

    page1 = doc[0]
    page_w = float(page1.rect.width) or 595.0
    left_blocks = 0
    right_blocks = 0
    left_max_x = 0.0
    right_min_x = page_w

    for p_idx, page in enumerate(doc):
        pw = float(page.rect.width) or 595.0
        # Also sample accent colors from vector shapes (lines, header bars, sidebar backgrounds)
        try:
            for drw in page.get_drawings():
                for col_key in ("fill", "color"):
                    col = drw.get(col_key)
                    if isinstance(col, (tuple, list)) and len(col) == 3:
                        hx = f"#{int(col[0]*255):02x}{int(col[1]*255):02x}{int(col[2]*255):02x}"
                        if _is_accent_color(hx):
                            accent_weights[hx] += 4
        except Exception:  # noqa: BLE001
            pass

        d = page.get_text("dict")
        for block in d.get("blocks", []):
            if block.get("type") != 0:
                continue
            bx0, by0, bx1, _by1 = block.get("bbox", (0, 0, pw, 0))
            block_width = bx1 - bx0
            # Detect 2-column split on page 1 below header area (y > 90pt)
            if p_idx == 0 and by0 > 85 and block_width < pw * 0.62:
                if bx1 < pw * 0.48:
                    left_blocks += 1
                    left_max_x = max(left_max_x, bx1)
                elif bx0 > pw * 0.34:
                    right_blocks += 1
                    right_min_x = min(right_min_x, bx0)

            for line in block.get("lines", []):
                line_text = "".join(sp.get("text", "") for sp in line.get("spans", [])).strip()
                if not line_text:
                    continue
                sec = _detect_section(line_text)
                if sec and len(line_text) <= 45:
                    if sec not in section_order:
                        section_order.append(sec)
                    if p_idx == 0 and block_width < pw * 0.62:
                        if bx1 < pw * 0.48 and sec not in left_sections:
                            left_sections.append(sec)
                        elif bx0 > pw * 0.34 and sec not in right_sections:
                            right_sections.append(sec)

                for sp in line.get("spans", []):
                    txt = sp.get("text", "").strip()
                    if not txt:
                        continue
                    n_chars = len(txt)
                    fname = _clean_font_name(sp.get("font", ""))
                    sz = round(float(sp.get("size", 10.0)), 1)
                    flags = int(sp.get("flags", 0))
                    hx = _int_color_to_hex(int(sp.get("color", 0)))

                    font_weights[fname] += n_chars
                    if 7.5 <= sz <= 12.0:
                        body_size_weights[sz] += n_chars
                    if sz > max_size and sz <= 30.0:
                        max_size = sz
                    if (flags & 16) or sz >= 11.5:  # bold or larger heading
                        heading_sizes.append(sz)
                    if _is_accent_color(hx):
                        accent_weights[hx] += n_chars * (2 if (flags & 16) else 1)
                    else:
                        text_color_weights[hx] += n_chars

    primary_font = font_weights.most_common(1)[0][0] if font_weights else "Inter"
    body_pt = body_size_weights.most_common(1)[0][0] if body_size_weights else 9.8
    body_pt = max(8.5, min(11.5, body_pt))
    heading_pt = (
        round(min(14.0, max(body_pt + 1.0, sum(heading_sizes[:10]) / len(heading_sizes[:10]))), 1)
        if heading_sizes
        else round(body_pt + 1.5, 1)
    )
    name_pt = round(min(22.0, max(14.5, max_size)), 1)
    accent_color = accent_weights.most_common(1)[0][0] if accent_weights else "#18181b"
    primary_color = text_color_weights.most_common(1)[0][0] if text_color_weights else "#18181b"

    is_two_col = (
        left_blocks >= 2
        and right_blocks >= 2
        and left_max_x <= right_min_x + 25.0
        and len(left_sections) >= 1
        and len(right_sections) >= 1
    )
    left_ratio = round(min(0.42, max(0.28, (left_max_x / page_w) if left_max_x > 0 else 0.34)), 2)

    return OriginalCvStyle(
        source_format="pdf",
        primary_font=primary_font,
        body_font_size_pt=body_pt,
        heading_font_size_pt=heading_pt,
        name_font_size_pt=name_pt,
        primary_color=primary_color,
        accent_color=accent_color,
        layout_columns=2 if is_two_col else 1,
        left_column_ratio=left_ratio,
        section_order=section_order,
        left_sections=left_sections if is_two_col else [],
        right_sections=right_sections if is_two_col else [],
        preserves_original_docx=False,
    )


def extract_docx_style(data: bytes) -> OriginalCvStyle:
    """Extract font, sizes, accent color, and section order from uploaded DOCX."""
    from docx import Document

    doc = Document(io.BytesIO(data))
    font_weights: Counter[str] = Counter()
    accent_weights: Counter[str] = Counter()
    section_order: list[str] = []
    body_pt = 10.0

    try:
        normal_font = doc.styles["Normal"].font
        if normal_font.name:
            font_weights[_clean_font_name(normal_font.name)] += 50
        if normal_font.size:
            body_pt = round(normal_font.size.pt, 1)
    except Exception:  # noqa: BLE001
        pass

    all_paras = list(doc.paragraphs)
    for tbl in doc.tables:
        for row in tbl.rows:
            for cell in row.cells:
                all_paras.extend(cell.paragraphs)

    for p in all_paras:
        txt = p.text.strip()
        if not txt:
            continue
        sec = _detect_section(txt)
        if sec and len(txt) <= 45 and sec not in section_order:
            section_order.append(sec)
        for run in p.runs:
            rtxt = run.text.strip()
            if not rtxt:
                continue
            if run.font.name:
                font_weights[_clean_font_name(run.font.name)] += len(rtxt)
            if run.font.color and run.font.color.rgb:
                hx = f"#{str(run.font.color.rgb).lower()}"
                if _is_accent_color(hx):
                    accent_weights[hx] += len(rtxt) * (4 if run.bold else 1)

    primary_font = font_weights.most_common(1)[0][0] if font_weights else "Calibri"
    accent_color = accent_weights.most_common(1)[0][0] if accent_weights else "#18181b"

    return OriginalCvStyle(
        source_format="docx",
        primary_font=primary_font,
        body_font_size_pt=max(8.5, min(11.5, body_pt)),
        heading_font_size_pt=round(body_pt + 1.5, 1),
        name_font_size_pt=16.5,
        primary_color="#18181b",
        accent_color=accent_color,
        layout_columns=1,
        section_order=section_order,
        preserves_original_docx=True,
    )


def extract_original_style(data: bytes, ext: str) -> Optional[OriginalCvStyle]:
    ext_low = ext.lower()
    try:
        if ext_low == ".pdf":
            return extract_pdf_style(data)
        if ext_low == ".docx":
            return extract_docx_style(data)
    except Exception:  # noqa: BLE001
        return None
    return OriginalCvStyle(source_format="md" if ext_low in (".md", ".markdown") else "text")
