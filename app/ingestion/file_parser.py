from pathlib import Path
from typing import Tuple


class DocumentParseError(ValueError):
    """Raised when an uploaded document cannot be parsed or is unreadable."""


def parse_document_bytes(data: bytes, filename: str) -> Tuple[str, list[str]]:
    """Extract UTF-8 text from PDF, DOCX, Markdown, or plain text bytes."""
    ext = Path(filename).suffix.lower()
    warnings: list[str] = []

    if ext in (".md", ".markdown", ".txt", ""):
        if data.startswith((b"\xff\xfe", b"\xfe\xff")):
            try:
                text = data.decode("utf-16")
            except UnicodeDecodeError:
                text = data.decode("utf-16", errors="replace")
                warnings.append("File UTF-16 encoding contained invalid bytes that were replaced.")
            return text.strip(), warnings
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = data.decode("utf-8", errors="replace")
            warnings.append("File encoding was not strict UTF-8; invalid bytes were replaced.")
        return text.strip(), warnings

    if ext == ".pdf":
        import fitz  # pymupdf

        doc = fitz.open(stream=data, filetype="pdf")
        if doc.page_count == 0:
            raise DocumentParseError("PDF has 0 pages.")
        pages_text: list[str] = []
        low_text_pages = 0
        for page in doc:
            # Sort blocks top-to-bottom, left-to-right to mitigate multi-column scrambling
            blocks = page.get_text("blocks")
            blocks_sorted = sorted(blocks, key=lambda b: (round(b[1] / 12.0), round(b[0] / 24.0)))
            page_lines = [b[4].strip() for b in blocks_sorted if len(b) > 4 and b[4].strip()]
            joined = "\n".join(page_lines).strip()
            if len(joined) < 50:
                low_text_pages += 1
            pages_text.append(joined)
        full_text = "\n\n".join(p for p in pages_text if p).strip()
        if not full_text or (low_text_pages == doc.page_count and len(full_text) < 80):
            raise DocumentParseError(
                "PDF appears to be image-based/scanned (very little extractable text). "
                "Please upload a text-based PDF, DOCX, or Markdown file."
            )
        if low_text_pages > 0:
            warnings.append(
                f"{low_text_pages}/{doc.page_count} PDF page(s) had minimal text; "
                "verify multi-column or scanned sections."
            )
        return full_text, warnings

    if ext == ".docx":
        import io
        from docx import Document

        doc = Document(io.BytesIO(data))
        lines: list[str] = []
        for para in doc.paragraphs:
            txt = para.text.strip()
            if txt:
                lines.append(txt)
        for table in doc.tables:
            for row in table.rows:
                cells = [c.text.strip() for c in row.cells if c.text.strip()]
                if cells:
                    lines.append(" | ".join(cells))
        # Also extract text from Word/Canva textboxes (`w:txbxContent`) not exposed by doc.paragraphs
        seen_lines = set(lines)
        ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
        for txbx in doc.element.body.findall(".//w:txbxContent", ns):
            for p_el in txbx.findall(".//w:p", ns):
                txt = "".join(t.text or "" for t in p_el.findall(".//w:t", ns)).strip()
                if txt and txt not in seen_lines:
                    seen_lines.add(txt)
                    lines.append(txt)
        full_text = "\n".join(lines).strip()
        if not full_text:
            raise DocumentParseError("DOCX file contains no readable text.")
        return full_text, warnings

    raise DocumentParseError(
        f"Unsupported file format '{ext}'. Supported formats: .md, .txt, .pdf, .docx"
    )
