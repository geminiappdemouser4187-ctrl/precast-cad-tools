"""Pure-Python PDF shop drawing renderer using pathlib."""

from __future__ import annotations

import logging
import math
from pathlib import Path
from typing import Any

from precast_cad_tools.config import ExportConfig
from precast_cad_tools.dxf_parser import compute_bounding_box

logger = logging.getLogger(__name__)


def escape_pdf_text(value: str) -> str:
    """Escape special characters for PDF literal text strings."""
    return (
        value.replace("\\", "\\\\")
        .replace("(", "\\(")
        .replace(")", "\\)")
    )


def render_shop_drawing_pdf(
    sheet_title: str,
    entities: list[dict[str, Any]],
    pdf_path: str | Path,
    config: ExportConfig | None = None,
    unit_label: str = "mm",
) -> Path:
    """Render parsed embed plate entities onto a landscape PDF shop drawing sheet."""
    cfg = config or ExportConfig()
    out_path = Path(pdf_path).expanduser()
    out_path.parent.mkdir(parents=True, exist_ok=True)

    page_w, page_h = cfg.page_dimensions
    margin = cfg.margin
    title_block_h = cfg.title_block_height
    draw_x0 = margin + 24.0
    draw_y0 = margin + title_block_h + 24.0
    draw_w = max(page_w - 2.0 * (margin + 24.0), 1.0)
    draw_h = max(page_h - margin - 24.0 - draw_y0, 1.0)

    min_x, min_y, max_x, max_y = compute_bounding_box(entities)
    span_x = max(max_x - min_x, 1e-6)
    span_y = max(max_y - min_y, 1e-6)
    scale = min(draw_w / span_x, draw_h / span_y) * cfg.fit_padding
    offset_x = draw_x0 + (draw_w - span_x * scale) * 0.5 - min_x * scale
    offset_y = draw_y0 + (draw_h - span_y * scale) * 0.5 - min_y * scale

    def tx(x_val: float) -> float:
        return offset_x + x_val * scale

    def ty(y_val: float) -> float:
        return offset_y + y_val * scale

    ops: list[str] = [
        "0.9 w",
        f"{margin:.2f} {margin:.2f} {page_w - 2 * margin:.2f} {page_h - 2 * margin:.2f} re S",
    ]
    if title_block_h > 0:
        ops.append(
            f"{margin:.2f} {margin + title_block_h:.2f} m "
            f"{page_w - margin:.2f} {margin + title_block_h:.2f} l S"
        )

    for ent in entities:
        etype = ent["type"]
        if etype == "LINE":
            if ent["layer"] == cfg.centerline_layer:
                ops.append("[6 3] 0 d 0.45 w")
            else:
                ops.append("[] 0 d 1.0 w")
            ops.append(
                f"{tx(ent['x1']):.2f} {ty(ent['y1']):.2f} m "
                f"{tx(ent['x2']):.2f} {ty(ent['y2']):.2f} l S"
            )
        elif etype == "LWPOLYLINE":
            ops.append("[] 0 d 1.25 w")
            pts = ent["points"]
            ops.append(f"{tx(pts[0][0]):.2f} {ty(pts[0][1]):.2f} m")
            for px, py in pts[1:]:
                ops.append(f"{tx(px):.2f} {ty(py):.2f} l")
            ops.append("h S" if ent["closed"] else "S")
        elif etype == "CIRCLE":
            ops.append("[] 0 d 0.85 w")
            cx, cy = tx(ent["cx"]), ty(ent["cy"])
            rad = max(ent["radius"] * scale, 1.5)
            segs = 24
            for step in range(segs):
                ang = 2.0 * math.pi * step / segs
                px = cx + rad * math.cos(ang)
                py = cy + rad * math.sin(ang)
                ops.append(f"{px:.2f} {py:.2f} {'m' if step == 0 else 'l'}")
            ops.append("h S")
        elif etype == "TEXT" and ent["text"]:
            font_pt = max(7.0, min(12.0, ent["height"] * scale))
            safe_txt = escape_pdf_text(ent["text"])
            ops.append(
                f"BT /F1 {font_pt:.2f} Tf "
                f"{tx(ent['x']):.2f} {ty(ent['y']):.2f} Td ({safe_txt}) Tj ET"
            )

    safe_header = escape_pdf_text(cfg.firm_header)
    safe_sheet = escape_pdf_text(sheet_title.upper())
    summary = escape_pdf_text(
        f"EXTENTS: {span_x:.2f} x {span_y:.2f} {unit_label} | ENTITIES: {len(entities)}"
    )
    safe_signoff = escape_pdf_text(
        f"DRAWN BY: {cfg.drawn_by}   |   CHECKED BY: {cfg.checked_by}"
    )

    if title_block_h > 0:
        ops.extend(
            [
                f"BT /F1 11 Tf {margin + 14:.2f} {margin + 40:.2f} Td "
                f"({safe_header}) Tj ET",
                f"BT /F1 9 Tf {margin + 14:.2f} {margin + 22:.2f} Td "
                f"(DRAWING SHEET: {safe_sheet}   |   {summary}) Tj ET",
                f"BT /F1 8 Tf {margin + 14:.2f} {margin + 8:.2f} Td "
                f"({safe_signoff}) Tj ET",
            ]
        )

    stream_bytes = ("\n".join(ops) + "\n").encode("latin-1", errors="replace")

    objects = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        (
            b"3 0 obj\n<< /Type /Page /Parent 2 0 R "
            + f"/MediaBox [0 0 {page_w:.2f} {page_h:.2f}] ".encode("ascii")
            + b"/Resources << /Font << /F1 4 0 R >> >> "
            + b"/Contents 5 0 R >>\nendobj\n"
        ),
        b"4 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
        (
            f"5 0 obj\n<< /Length {len(stream_bytes)} >>\nstream\n".encode("ascii")
            + stream_bytes
            + b"endstream\nendobj\n"
        ),
    ]

    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objects:
        offsets.append(len(out))
        out.extend(obj)

    xref_pos = len(out)
    out.extend(f"xref\n0 {len(offsets)}\n".encode("ascii"))
    out.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    out.extend(
        f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\n"
        f"startxref\n{xref_pos}\n%%EOF\n".encode("ascii")
    )

    out_path.write_bytes(bytes(out))
    logger.debug("Wrote PDF shop drawing: %s (%d bytes)", out_path, len(out))
    return out_path
