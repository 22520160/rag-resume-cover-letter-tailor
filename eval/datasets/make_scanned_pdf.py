"""Generate `eval/datasets/scanned_mock.pdf` — a valid PDF with drawn graphics
and ZERO selectable text characters to test the `SCANNED_PDF` input guardrail.
"""

from pathlib import Path
import pymupdf


def generate_scanned_mock_pdf(output_path: Path | None = None) -> Path:
    target = output_path or (Path(__file__).resolve().parent / "scanned_mock.pdf")
    target.parent.mkdir(parents=True, exist_ok=True)

    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)  # A4 portrait
    # Draw visual bars mimicking a scanned resume image without any text layer
    page.draw_rect(pymupdf.Rect(50, 50, 545, 110), color=(0.2, 0.2, 0.25), fill=(0.93, 0.94, 0.96))
    for y in range(150, 720, 36):
        page.draw_rect(pymupdf.Rect(50, y, 520, y + 12), color=(0.75, 0.75, 0.78), fill=(0.88, 0.88, 0.9))
    doc.save(target)
    doc.close()
    return target


if __name__ == "__main__":
    out = generate_scanned_mock_pdf()
    print(f"Generated scanned mock PDF at: {out} ({out.stat().st_size} bytes)")
