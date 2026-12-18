"""Unit tests for the pure-Python PDF shop drawing renderer."""

from pathlib import Path

from precast_cad_tools.config import ExportConfig
from precast_cad_tools.pdf_renderer import escape_pdf_text, render_shop_drawing_pdf


def test_escape_pdf_text() -> None:
    assert escape_pdf_text(r"A (B) \ C") == r"A \(B\) \\ C"


def test_render_creates_parent_dirs_and_valid_pdf(tmp_path: Path) -> None:
    entities = [
        {
            "type": "LWPOLYLINE",
            "layer": "PLATE",
            "points": [(0.0, 0.0), (12.0, 0.0), (12.0, 8.0), (0.0, 8.0)],
            "closed": True,
        },
        {"type": "CIRCLE", "layer": "STUDS", "cx": 3.0, "cy": 4.0, "radius": 0.25},
        {"type": "LINE", "layer": "CENTERLINES", "x1": 0.0, "y1": 4.0, "x2": 12.0, "y2": 4.0},
        {"type": "TEXT", "layer": "NOTES", "x": 1.0, "y": 1.0, "height": 0.5, "text": "EM-01 (TYP)"},
    ]
    out_pdf = tmp_path / "nested" / "sub" / "em01.pdf"
    cfg = ExportConfig(page_size="a4", drawn_by="TEST USER", checked_by="QA LEAD")
    written = render_shop_drawing_pdf("em01", entities, out_pdf, config=cfg)

    assert written == out_pdf
    data = out_pdf.read_bytes()
    assert data.startswith(b"%PDF-1.4\n")
    assert b"%%EOF" in data
    assert b"MediaBox [0 0 841.89 595.28]" in data
    assert b"TEST USER" in data
    assert b"EM-01 \\(TYP\\)" in data
