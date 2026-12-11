#!/usr/bin/env python3
"""Batch export precast concrete embed plate DXF details to PDF shop drawings.

Author: Henrik Lindqvist
Practice: Lindqvist Structural Detailing (Atlanta, GA)
"""

import math
import logging
import tempfile
from pathlib import Path


class PathNotFoundError(Exception):
    """Raised when an input DXF path or output PDF path cannot be located."""


def _require_path(built_path):
    """Resolve an existing path using native filesystem semantics."""
    if not built_path:
        raise PathNotFoundError("Empty filesystem path supplied")
    try:
        return Path(built_path).resolve(strict=True)
    except (OSError, RuntimeError) as exc:
        raise PathNotFoundError(f"Path could not be found: {built_path}") from exc


def _millimeters_per_unit(pairs):
    """Read the insertion units from the DXF HEADER section."""
    in_header = False
    scale = None
    for index, pair in enumerate(pairs):
        if pair == (0, "SECTION"):
            in_header = pairs[index + 1:index + 2] == [(2, "HEADER")]
        elif pair == (0, "ENDSEC"):
            in_header = False
        elif in_header and pair == (9, "$INSUNITS"):
            if scale is not None:
                raise ValueError("Duplicate $INSUNITS declaration")
            if index + 1 >= len(pairs) or pairs[index + 1][0] != 70:
                raise ValueError("Malformed $INSUNITS declaration")
            value = pairs[index + 1][1]
            try:
                scale = {1: 25.4, 4: 1.0}[int(value)]
            except (ValueError, KeyError):
                raise ValueError(f"Unsupported $INSUNITS {value!r}; expected 1 (inches) or 4 (mm)") from None
    if scale is None:
        raise ValueError("Missing $INSUNITS in the DXF HEADER")
    return scale


def parse_dxf_entities(dxf_path):
    """Read 2D geometric entities from an ASCII DXF, with all lengths in millimeters."""
    _require_path(dxf_path)
    with open(dxf_path, "r", encoding="utf-8", errors="replace") as handle:
        raw_lines = [line.rstrip("\r\n") for line in handle]

    pairs = []
    limit = len(raw_lines) - (len(raw_lines) % 2)
    for idx in range(0, limit, 2):
        code_text = raw_lines[idx].strip()
        if not code_text or not code_text.lstrip("-").isdigit():
            continue
        pairs.append((int(code_text), raw_lines[idx + 1].strip()))

    mm_per_unit = _millimeters_per_unit(pairs)
    in_entities = False
    records = []
    current = None

    for idx, (code, value) in enumerate(pairs):
        if code == 0 and value == "SECTION":
            if idx + 1 < len(pairs) and pairs[idx + 1] == (2, "ENTITIES"):
                in_entities = True
            continue
        if code == 0 and value == "ENDSEC":
            if current is not None:
                records.append(current)
                current = None
            in_entities = False
            continue
        if not in_entities:
            continue

        if code == 0:
            if current is not None:
                records.append(current)
            if value in ("LINE", "LWPOLYLINE", "CIRCLE", "TEXT"):
                current = {"type": value, "tags": []}
            else:
                current = None
        elif current is not None:
            current["tags"].append((code, value))

    entities = []
    for rec in records:
        etype = rec["type"]
        tags = rec["tags"]
        layer = "0"
        for c, v in tags:
            if c == 8:
                layer = v
                break

        if etype == "LINE":
            coords = {10: 0.0, 20: 0.0, 11: 0.0, 21: 0.0}
            for c, v in tags:
                if c in coords:
                    coords[c] = float(v) * mm_per_unit
            entities.append({
                "type": "LINE",
                "layer": layer,
                "x1": coords[10],
                "y1": coords[20],
                "x2": coords[11],
                "y2": coords[21],
            })
        elif etype == "LWPOLYLINE":
            pts = []
            closed = False
            cur_x = None
            for c, v in tags:
                if c == 70:
                    closed = bool(int(v) & 1)
                elif c == 10:
                    cur_x = float(v) * mm_per_unit
                elif c == 20 and cur_x is not None:
                    pts.append((cur_x, float(v) * mm_per_unit))
                    cur_x = None
            if pts:
                entities.append({
                    "type": "LWPOLYLINE",
                    "layer": layer,
                    "points": pts,
                    "closed": closed,
                })
        elif etype == "CIRCLE":
            vals = {10: 0.0, 20: 0.0, 40: mm_per_unit}
            for c, v in tags:
                if c in vals:
                    vals[c] = float(v) * mm_per_unit
            entities.append({
                "type": "CIRCLE",
                "layer": layer,
                "cx": vals[10],
                "cy": vals[20],
                "radius": vals[40],
            })
        elif etype == "TEXT":
            tx, ty, th, label = 0.0, 0.0, 2.5 * mm_per_unit, ""
            for c, v in tags:
                if c == 10:
                    tx = float(v) * mm_per_unit
                elif c == 20:
                    ty = float(v) * mm_per_unit
                elif c == 40:
                    th = float(v) * mm_per_unit
                elif c == 1:
                    label = v
            entities.append({
                "type": "TEXT",
                "layer": layer,
                "x": tx,
                "y": ty,
                "height": th,
                "text": label,
            })

    return entities


def compute_bounding_box(entities):
    """Calculate (min_x, min_y, max_x, max_y) across parsed 2D entities."""
    xs, ys = [], []
    for ent in entities:
        etype = ent["type"]
        if etype == "LINE":
            xs.extend([ent["x1"], ent["x2"]])
            ys.extend([ent["y1"], ent["y2"]])
        elif etype == "LWPOLYLINE":
            for px, py in ent["points"]:
                xs.append(px)
                ys.append(py)
        elif etype == "CIRCLE":
            r = ent["radius"]
            xs.extend([ent["cx"] - r, ent["cx"] + r])
            ys.extend([ent["cy"] - r, ent["cy"] + r])
        elif etype == "TEXT":
            xs.append(ent["x"])
            ys.append(ent["y"])
    if not xs or not ys:
        return (0.0, 0.0, 100.0, 100.0)
    return (min(xs), min(ys), max(xs), max(ys))


def _escape_pdf_text(value):
    return (
        value.replace("\\", "\\\\")
        .replace("(", "\\(")
        .replace(")", "\\)")
    )


def render_shop_drawing_pdf(sheet_title, entities, pdf_path):
    """Render parsed embed plate entities onto a US Letter landscape PDF sheet."""
    page_w, page_h = 792.0, 612.0
    margin = 36.0
    title_block_h = 64.0
    draw_x0 = margin + 24.0
    draw_y0 = margin + title_block_h + 24.0
    draw_w = page_w - 2.0 * (margin + 24.0)
    draw_h = page_h - margin - 24.0 - draw_y0

    min_x, min_y, max_x, max_y = compute_bounding_box(entities)
    span_x = max(max_x - min_x, 1e-6)
    span_y = max(max_y - min_y, 1e-6)
    scale = min(draw_w / span_x, draw_h / span_y) * 0.88
    offset_x = draw_x0 + (draw_w - span_x * scale) * 0.5 - min_x * scale
    offset_y = draw_y0 + (draw_h - span_y * scale) * 0.5 - min_y * scale

    def tx(x_val):
        return offset_x + x_val * scale

    def ty(y_val):
        return offset_y + y_val * scale

    ops = [
        "0.9 w",
        f"{margin:.2f} {margin:.2f} {page_w - 2*margin:.2f} {page_h - 2*margin:.2f} re S",
        f"{margin:.2f} {margin + title_block_h:.2f} m {page_w - margin:.2f} {margin + title_block_h:.2f} l S",
    ]

    for ent in entities:
        etype = ent["type"]
        if etype == "LINE":
            if ent["layer"] == "CENTERLINES":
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
            safe_txt = _escape_pdf_text(ent["text"])
            ops.append(
                f"BT /F1 {font_pt:.2f} Tf "
                f"{tx(ent['x']):.2f} {ty(ent['y']):.2f} Td ({safe_txt}) Tj ET"
            )

    safe_sheet = _escape_pdf_text(sheet_title.upper())
    summary = _escape_pdf_text(
        f"EXTENTS: {span_x:.2f} x {span_y:.2f} mm | ENTITIES: {len(entities)}"
    )
    ops.extend([
        f"BT /F1 11 Tf {margin + 14:.2f} {margin + 40:.2f} Td "
        "(LINDQVIST STRUCTURAL DETAILING - PRECAST SHOP DRAWING) Tj ET",
        f"BT /F1 9 Tf {margin + 14:.2f} {margin + 22:.2f} Td "
        f"(DRAWING SHEET: {safe_sheet}   |   {summary}) Tj ET",
        f"BT /F1 8 Tf {margin + 14:.2f} {margin + 8:.2f} Td "
        "(DRAWN BY: H. LINDQVIST   |   CHECKED BY: M. RUIZ) Tj ET",
    ])

    stream_bytes = ("\n".join(ops) + "\n").encode("ascii")

    objects = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        (
            b"3 0 obj\n<< /Type /Page /Parent 2 0 R "
            b"/MediaBox [0 0 792 612] "
            b"/Resources << /Font << /F1 4 0 R >> >> "
            b"/Contents 5 0 R >>\nendobj\n"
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

    with open(pdf_path, "wb") as out_f:
        out_f.write(out)


def convert_dxf_batch(src_dir, out_dir):
    """Batch-export all .dxf drawings in src_dir into PDF sheets in out_dir."""
    source = _require_path(src_dir)
    output = Path(out_dir)
    entries = sorted(p for p in source.iterdir() if p.is_file() and p.suffix.lower() == ".dxf")
    output.mkdir(parents=True, exist_ok=True)
    targets = [p.with_suffix(".pdf").name.casefold() for p in entries]
    if len(set(targets)) != len(targets):
        raise ValueError("DXF names would produce duplicate PDF filenames")
    exported = []
    for drawing in entries:
        target = output / drawing.with_suffix(".pdf").name
        try:
            entities = parse_dxf_entities(drawing)
            if not entities:
                raise ValueError("No supported entities in the DXF")
            with tempfile.NamedTemporaryFile(dir=output, delete=False) as temp:
                temporary = Path(temp.name)
            try:
                render_shop_drawing_pdf(drawing.stem, entities, temporary)
                temporary.replace(target)
            finally:
                temporary.unlink(missing_ok=True)
        except (ValueError, OSError, PathNotFoundError) as exc:
            raise ValueError(f"{drawing.name}: {exc}") from exc
        logging.getLogger(__name__).info("Exported %s", target)
        exported.append(str(target))
    return exported


if __name__ == "__main__":
    from precast_cli import app

    app()
