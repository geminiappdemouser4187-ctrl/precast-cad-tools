"""Cross-platform DXF parser and PDF shop drawing renderer using pathlib."""

from __future__ import annotations

import logging
import math
from pathlib import Path
from typing import Any

from precast_cad_tools.config import ExportConfig

logger = logging.getLogger(__name__)

# AutoCAD DXF $INSUNITS (group code 70) conversion factors to millimeters.
INSUNITS_TO_MM: dict[int, float] = {
    0: 1.0,      # Unitless
    1: 25.4,     # Inches
    2: 304.8,    # Feet
    4: 1.0,      # Millimeters
    5: 10.0,     # Centimeters
    6: 1000.0,   # Meters
}


class PathNotFoundError(FileNotFoundError):
    """Raised when an input DXF path or directory cannot be located."""


def require_path(path: str | Path) -> Path:
    """Resolve and verify that a filesystem path exists across OSes."""
    if path is None or (isinstance(path, str) and not path.strip()):
        raise PathNotFoundError("Empty filesystem path supplied")

    candidate = Path(path).expanduser()
    resolved = candidate.resolve(strict=False)
    if not resolved.exists():
        raise PathNotFoundError(f"Path could not be found: {path}")
    return resolved


def _read_group_pairs(resolved: Path) -> list[tuple[int, str]]:
    raw_lines = resolved.read_text(encoding="utf-8", errors="replace").splitlines()
    pairs: list[tuple[int, str]] = []
    limit = len(raw_lines) - (len(raw_lines) % 2)
    for idx in range(0, limit, 2):
        code_text = raw_lines[idx].strip()
        if not code_text or not code_text.lstrip("-").isdigit():
            continue
        pairs.append((int(code_text), raw_lines[idx + 1].strip()))
    return pairs


def _extract_insunits(pairs: list[tuple[int, str]], source: Path) -> int:
    in_header = False
    for idx, (code, value) in enumerate(pairs):
        if code == 0 and value == "SECTION":
            if idx + 1 < len(pairs) and pairs[idx + 1] == (2, "HEADER"):
                in_header = True
            continue
        if code == 0 and value == "ENDSEC":
            if in_header:
                break
            continue
        if in_header and code == 9 and value == "$INSUNITS":
            for next_code, next_val in pairs[idx + 1 : idx + 6]:
                if next_code == 70:
                    return int(next_val)
                if next_code == 9:
                    break

    logger.warning("Missing $INSUNITS header in %s; assuming millimeters (4)", source.name)
    return 4


def parse_insunits(dxf_path: str | Path) -> int:
    """Read the $INSUNITS header variable (group code 70) from a DXF file."""
    resolved = require_path(dxf_path)
    return _extract_insunits(_read_group_pairs(resolved), resolved)


def scale_factor_to_mm(insunits: int) -> float:
    """Return multiplier converting coordinates in $INSUNITS to millimeters."""
    if insunits not in INSUNITS_TO_MM:
        logger.warning("Unsupported $INSUNITS=%d; leaving coordinates unscaled", insunits)
        return 1.0
    if insunits == 0:
        logger.warning("$INSUNITS=0 (unitless); assuming millimeters")
    return INSUNITS_TO_MM[insunits]


def parse_dxf_entities(
    dxf_path: str | Path,
    *,
    normalize_to_mm: bool = True,
) -> list[dict[str, Any]]:
    """Read 2D entities from ENTITIES, optionally normalizing $INSUNITS to mm."""
    resolved = require_path(dxf_path)
    pairs = _read_group_pairs(resolved)

    scale = 1.0
    if normalize_to_mm:
        insunits = _extract_insunits(pairs, resolved)
        scale = scale_factor_to_mm(insunits)
        if scale != 1.0:
            logger.debug(
                "Normalizing %s from $INSUNITS=%d to mm (x%.4g)",
                resolved.name,
                insunits,
                scale,
            )

    in_entities = False
    records: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None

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

    entities: list[dict[str, Any]] = []
    for rec in records:
        etype = rec["type"]
        tags = rec["tags"]
        layer = next((v for c, v in tags if c == 8), "0")

        if etype == "LINE":
            coords = {10: 0.0, 20: 0.0, 11: 0.0, 21: 0.0}
            for c, v in tags:
                if c in coords:
                    coords[c] = float(v)
            entities.append(
                {
                    "type": "LINE",
                    "layer": layer,
                    "x1": coords[10] * scale,
                    "y1": coords[20] * scale,
                    "x2": coords[11] * scale,
                    "y2": coords[21] * scale,
                }
            )
        elif etype == "LWPOLYLINE":
            pts: list[tuple[float, float]] = []
            closed = False
            cur_x: float | None = None
            for c, v in tags:
                if c == 70:
                    closed = bool(int(v) & 1)
                elif c == 10:
                    cur_x = float(v)
                elif c == 20 and cur_x is not None:
                    pts.append((cur_x * scale, float(v) * scale))
                    cur_x = None
            if pts:
                entities.append(
                    {
                        "type": "LWPOLYLINE",
                        "layer": layer,
                        "points": pts,
                        "closed": closed,
                    }
                )
        elif etype == "CIRCLE":
            vals = {10: 0.0, 20: 0.0, 40: 1.0}
            for c, v in tags:
                if c in vals:
                    vals[c] = float(v)
            entities.append(
                {
                    "type": "CIRCLE",
                    "layer": layer,
                    "cx": vals[10] * scale,
                    "cy": vals[20] * scale,
                    "radius": vals[40] * scale,
                }
            )
        elif etype == "TEXT":
            tx, ty, th, label = 0.0, 0.0, 2.5, ""
            for c, v in tags:
                if c == 10:
                    tx = float(v)
                elif c == 20:
                    ty = float(v)
                elif c == 40:
                    th = float(v)
                elif c == 1:
                    label = v
            entities.append(
                {
                    "type": "TEXT",
                    "layer": layer,
                    "x": tx * scale,
                    "y": ty * scale,
                    "height": th * scale,
                    "text": label,
                }
            )

    logger.debug("Parsed %d entities from %s", len(entities), resolved)
    return entities


def compute_bounding_box(
    entities: list[dict[str, Any]],
) -> tuple[float, float, float, float]:
    """Calculate (min_x, min_y, max_x, max_y) across parsed 2D entities."""
    xs: list[float] = []
    ys: list[float] = []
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


def _escape_pdf_text(value: str) -> str:
    ascii_safe = value.encode("ascii", errors="replace").decode("ascii")
    return (
        ascii_safe.replace("\\", "\\\\")
        .replace("(", "\\(")
        .replace(")", "\\)")
    )


def render_shop_drawing_pdf(
    sheet_title: str,
    entities: list[dict[str, Any]],
    pdf_path: str | Path,
    config: ExportConfig | None = None,
) -> Path:
    """Render parsed embed plate entities (in mm) onto a PDF shop drawing."""
    cfg = config or ExportConfig()
    page_w, page_h = cfg.page_dimensions()
    margin = cfg.margin
    title_block_h = cfg.title_block_height
    draw_x0 = margin + 24.0
    draw_y0 = margin + title_block_h + 24.0
    draw_w = page_w - 2.0 * (margin + 24.0)
    draw_h = page_h - margin - 24.0 - draw_y0
    if draw_w <= 0 or draw_h <= 0:
        raise ValueError("Margins and title block leave no drawable area")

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

    ops = [
        "0.9 w",
        f"{margin:.2f} {margin:.2f} {page_w - 2 * margin:.2f} {page_h - 2 * margin:.2f} re S",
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
    safe_firm = _escape_pdf_text(cfg.firm_title)
    safe_credit = _escape_pdf_text(
        f"DRAWN BY: {cfg.drawn_by} | CHECKED BY: {cfg.checked_by}"
    )
    summary = _escape_pdf_text(
        f"EXTENTS: {span_x:.2f} x {span_y:.2f} mm | ENTITIES: {len(entities)}"
    )
    ops.extend(
        [
            f"BT /F1 11 Tf {margin + 14:.2f} {margin + 40:.2f} Td ({safe_firm}) Tj ET",
            f"BT /F1 9 Tf {margin + 14:.2f} {margin + 22:.2f} Td "
            f"(DRAWING SHEET: {safe_sheet} | {summary}) Tj ET",
            f"BT /F1 8 Tf {margin + 14:.2f} {margin + 8:.2f} Td ({safe_credit}) Tj ET",
        ]
    )

    stream_bytes = ("\n".join(ops) + "\n").encode("ascii")

    objects = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        (
            b"3 0 obj\n<< /Type /Page /Parent 2 0 R "
            + f"/MediaBox [0 0 {page_w:.0f} {page_h:.0f}] ".encode("ascii")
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

    target = Path(pdf_path).expanduser()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(out)
    return target.resolve()


def convert_dxf_batch(
    src_dir: str | Path,
    out_dir: str | Path,
    config: ExportConfig | None = None,
) -> list[Path]:
    """Batch-export all .dxf drawings in src_dir into PDF sheets in out_dir."""
    cfg = config or ExportConfig()
    src_path = require_path(src_dir)
    if not src_path.is_dir():
        raise NotADirectoryError(f"Source path is not a directory: {src_dir}")

    out_path = Path(out_dir).expanduser()
    out_path.mkdir(parents=True, exist_ok=True)
    out_resolved = require_path(out_path)

    dxf_files = sorted(
        (
            entry
            for entry in src_path.iterdir()
            if entry.is_file() and entry.suffix.lower() == ".dxf"
        ),
        key=lambda item: item.name.lower(),
    )

    exported: list[Path] = []
    for dxf_file in dxf_files:
        pdf_file = out_resolved / f"{dxf_file.stem}.pdf"
        if pdf_file.exists() and not cfg.overwrite:
            logger.warning("Skipping existing shop drawing: %s", pdf_file)
            continue

        entities = parse_dxf_entities(dxf_file, normalize_to_mm=True)
        if not entities:
            logger.warning("No supported entities found in %s", dxf_file.name)

        rendered = render_shop_drawing_pdf(
            dxf_file.stem, entities, pdf_file, config=cfg
        )
        require_path(rendered)
        logger.info("Exported shop drawing: %s", rendered)
        exported.append(rendered)

    logger.info("Completed batch export of %d sheet(s).", len(exported))
    return exported
