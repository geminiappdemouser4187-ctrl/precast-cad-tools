#!/usr/bin/env python3
"""Cross-platform Typer CLI to batch-export precast embed plate DXFs to PDF shop drawings.

Reads the DXF ``$INSUNITS`` header variable and automatically scales inch-based
drawings (``$INSUNITS = 1``) to millimeters (``x 25.4``) before export.

Author: Henrik Lindqvist
Practice: Lindqvist Structural Detailing (Atlanta, GA)
"""

from __future__ import annotations

from dataclasses import dataclass, field
import logging
import math
from pathlib import Path
from typing import Any, Optional

import typer

try:
    import tomllib
except ModuleNotFoundError:  # pragma: no cover - Python < 3.11 fallback
    import tomli as tomllib  # type: ignore[no-redef]

LOGGER = logging.getLogger("export_embed_dxfs")

INCH_TO_MM = 25.4
INSUNITS_UNITLESS = 0
INSUNITS_INCHES = 1
INSUNITS_MILLIMETERS = 4

PAGE_PRESETS: dict[str, tuple[float, float]] = {
    "letter-landscape": (792.0, 612.0),
    "letter-portrait": (612.0, 792.0),
    "tabloid-landscape": (1224.0, 792.0),
}

VALID_LOG_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")

app = typer.Typer(
    name="export-embed-dxfs",
    help="Batch-export precast concrete embed plate DXF details to PDF shop drawings.",
    no_args_is_help=True,
    add_completion=False,
)


class PathNotFoundError(FileNotFoundError):
    """Raised when an input DXF path or directory cannot be located."""


class ConfigurationError(ValueError):
    """Raised when a TOML configuration file or option value is invalid."""


@dataclass
class ExportConfig:
    """Configuration settings for DXF-to-PDF shop drawing export."""

    src_dir: Path = field(default_factory=lambda: Path("sample_dxfs"))
    out_dir: Path = field(default_factory=lambda: Path("shop_pdfs"))
    recursive: bool = False
    create_out_dir: bool = True
    page_size: str = "letter-landscape"
    margin: float = 36.0
    title_block_height: float = 64.0
    fit_ratio: float = 0.88
    firm_header: str = "LINDQVIST STRUCTURAL DETAILING - PRECAST SHOP DRAWING"
    drawn_by: str = "H. LINDQVIST"
    checked_by: str = "M. RUIZ"
    log_level: str = "INFO"
    log_file: Optional[Path] = None

    def page_dimensions(self) -> tuple[float, float]:
        key = self.page_size.lower()
        if key not in PAGE_PRESETS:
            supported = ", ".join(sorted(PAGE_PRESETS))
            raise ConfigurationError(
                f"Unsupported page_size {self.page_size!r}; expected one of: {supported}"
            )
        return PAGE_PRESETS[key]


def _coerce_path(raw: str | Path) -> Path:
    """Normalize a string or Path object into a native pathlib.Path."""
    if raw is None:
        raise PathNotFoundError("Empty filesystem path supplied")
    text = str(raw).strip()
    if not text:
        raise PathNotFoundError("Empty filesystem path supplied")
    return Path(text).expanduser()


def _require_existing_path(raw: str | Path, *, expect_dir: bool = False) -> Path:
    """Verify that a path exists using pathlib and matches the expected kind."""
    path = _coerce_path(raw)
    if not path.exists():
        raise PathNotFoundError(f"Path could not be found: {raw}")
    if expect_dir and not path.is_dir():
        raise PathNotFoundError(f"Expected a directory path: {raw}")
    if not expect_dir and not path.is_file():
        raise PathNotFoundError(f"Expected a file path: {raw}")
    return path.resolve()


def _read_group_pairs(resolved: Path) -> list[tuple[int, str]]:
    """Read (group_code, value) pairs from an ASCII DXF file."""
    raw_lines = resolved.read_text(encoding="utf-8", errors="replace").splitlines()
    pairs: list[tuple[int, str]] = []
    limit = len(raw_lines) - (len(raw_lines) % 2)
    for idx in range(0, limit, 2):
        code_text = raw_lines[idx].strip()
        if not code_text or not code_text.lstrip("-").isdigit():
            continue
        pairs.append((int(code_text), raw_lines[idx + 1].strip()))
    return pairs


def read_dxf_insunits(dxf_path: str | Path) -> int:
    """Read the DXF ``$INSUNITS`` header code (1 = inches, 4 = millimeters, 0 = unset)."""
    resolved = _require_existing_path(dxf_path, expect_dir=False)
    pairs = _read_group_pairs(resolved)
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
            if idx + 1 < len(pairs) and pairs[idx + 1][0] == 70:
                try:
                    return int(pairs[idx + 1][1])
                except ValueError:
                    return INSUNITS_UNITLESS
    return INSUNITS_UNITLESS


def unit_scale_to_mm(insunits: int) -> float:
    """Return the linear scale factor converting a DXF ``$INSUNITS`` code to millimeters."""
    if insunits == INSUNITS_INCHES:
        return INCH_TO_MM
    return 1.0


def normalize_entities_to_mm(
    entities: list[dict[str, Any]], insunits: int
) -> tuple[list[dict[str, Any]], float]:
    """Scale entity geometry to millimeters when ``insunits == 1`` (inches)."""
    factor = unit_scale_to_mm(insunits)
    if factor == 1.0:
        return ([dict(ent) for ent in entities], 1.0)

    scaled: list[dict[str, Any]] = []
    for ent in entities:
        etype = ent["type"]
        if etype == "LINE":
            scaled.append(
                {
                    **ent,
                    "x1": ent["x1"] * factor,
                    "y1": ent["y1"] * factor,
                    "x2": ent["x2"] * factor,
                    "y2": ent["y2"] * factor,
                }
            )
        elif etype == "LWPOLYLINE":
            scaled.append(
                {
                    **ent,
                    "points": [(px * factor, py * factor) for px, py in ent["points"]],
                }
            )
        elif etype == "CIRCLE":
            scaled.append(
                {
                    **ent,
                    "cx": ent["cx"] * factor,
                    "cy": ent["cy"] * factor,
                    "radius": ent["radius"] * factor,
                }
            )
        elif etype == "TEXT":
            scaled.append(
                {
                    **ent,
                    "x": ent["x"] * factor,
                    "y": ent["y"] * factor,
                    "height": ent["height"] * factor,
                }
            )
        else:
            scaled.append(dict(ent))
    return (scaled, factor)


def load_config(config_path: Optional[Path]) -> dict[str, Any]:
    """Load export settings from a TOML file (`[export]` table or top-level keys)."""
    if config_path is None:
        return {}
    resolved = _require_existing_path(config_path, expect_dir=False)
    try:
        with resolved.open("rb") as handle:
            data = tomllib.load(handle)
    except Exception as exc:
        raise ConfigurationError(f"Failed to parse config file {resolved}: {exc}") from exc

    section = data.get("export", data)
    if not isinstance(section, dict):
        raise ConfigurationError(
            f"Configuration file {resolved} must contain a table of key/value settings"
        )
    return dict(section)


def build_config(
    *,
    config_path: Optional[Path] = None,
    src_dir: Optional[Path] = None,
    out_dir: Optional[Path] = None,
    recursive: Optional[bool] = None,
    create_out_dir: Optional[bool] = None,
    page_size: Optional[str] = None,
    margin: Optional[float] = None,
    title_block_height: Optional[float] = None,
    fit_ratio: Optional[float] = None,
    firm_header: Optional[str] = None,
    drawn_by: Optional[str] = None,
    checked_by: Optional[str] = None,
    log_level: Optional[str] = None,
    log_file: Optional[Path] = None,
) -> ExportConfig:
    """Merge defaults, optional TOML config values, and explicit CLI overrides."""
    raw = load_config(config_path)
    allowed_keys = {
        "src_dir",
        "out_dir",
        "recursive",
        "create_out_dir",
        "page_size",
        "margin",
        "title_block_height",
        "fit_ratio",
        "firm_header",
        "drawn_by",
        "checked_by",
        "log_level",
        "log_file",
    }
    unknown = sorted(set(raw) - allowed_keys)
    if unknown:
        raise ConfigurationError(f"Unknown configuration key(s): {', '.join(unknown)}")

    cfg = ExportConfig()
    if "src_dir" in raw:
        cfg.src_dir = _coerce_path(raw["src_dir"])
    if "out_dir" in raw:
        cfg.out_dir = _coerce_path(raw["out_dir"])
    if "recursive" in raw:
        cfg.recursive = bool(raw["recursive"])
    if "create_out_dir" in raw:
        cfg.create_out_dir = bool(raw["create_out_dir"])
    if "page_size" in raw:
        cfg.page_size = str(raw["page_size"])
    if "margin" in raw:
        cfg.margin = float(raw["margin"])
    if "title_block_height" in raw:
        cfg.title_block_height = float(raw["title_block_height"])
    if "fit_ratio" in raw:
        cfg.fit_ratio = float(raw["fit_ratio"])
    if "firm_header" in raw:
        cfg.firm_header = str(raw["firm_header"])
    if "drawn_by" in raw:
        cfg.drawn_by = str(raw["drawn_by"])
    if "checked_by" in raw:
        cfg.checked_by = str(raw["checked_by"])
    if "log_level" in raw:
        cfg.log_level = str(raw["log_level"]).upper()
    if "log_file" in raw and raw["log_file"]:
        cfg.log_file = _coerce_path(raw["log_file"])

    overrides: dict[str, Any] = {
        "src_dir": src_dir,
        "out_dir": out_dir,
        "recursive": recursive,
        "create_out_dir": create_out_dir,
        "page_size": page_size,
        "margin": margin,
        "title_block_height": title_block_height,
        "fit_ratio": fit_ratio,
        "firm_header": firm_header,
        "drawn_by": drawn_by,
        "checked_by": checked_by,
        "log_level": log_level.upper() if log_level is not None else None,
        "log_file": log_file,
    }
    for key, value in overrides.items():
        if value is not None:
            setattr(cfg, key, value)

    if cfg.log_level not in VALID_LOG_LEVELS:
        raise ConfigurationError(
            f"Unsupported log_level {cfg.log_level!r}; expected one of: {', '.join(VALID_LOG_LEVELS)}"
        )
    if not (0.1 <= cfg.fit_ratio <= 1.0):
        raise ConfigurationError("fit_ratio must be between 0.1 and 1.0")
    if cfg.margin < 0:
        raise ConfigurationError("margin must be non-negative")
    cfg.page_dimensions()
    return cfg


def configure_logging(level: str = "INFO", log_file: Optional[Path] = None) -> logging.Logger:
    """Configure console and optional file logging for the CLI."""
    normalized = level.upper()
    if normalized not in VALID_LOG_LEVELS:
        raise ConfigurationError(
            f"Unsupported log level {level!r}; expected one of: {', '.join(VALID_LOG_LEVELS)}"
        )

    for handler in list(LOGGER.handlers):
        LOGGER.removeHandler(handler)
        handler.close()

    LOGGER.setLevel(getattr(logging, normalized))
    LOGGER.propagate = False

    formatter = logging.Formatter(
        fmt="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    stream_handler = logging.StreamHandler()
    stream_handler.setFormatter(formatter)
    LOGGER.addHandler(stream_handler)

    if log_file is not None:
        target = _coerce_path(log_file)
        target.parent.mkdir(parents=True, exist_ok=True)
        file_handler = logging.FileHandler(target, encoding="utf-8")
        file_handler.setFormatter(formatter)
        LOGGER.addHandler(file_handler)

    return LOGGER


def close_logging() -> None:
    """Flush and close attached logging handlers (safe for Windows file locks)."""
    for handler in list(LOGGER.handlers):
        handler.flush()
        LOGGER.removeHandler(handler)
        handler.close()


def parse_dxf_entities(
    dxf_path: str | Path, *, normalize_units: bool = True
) -> list[dict[str, Any]]:
    """Read 2D entities from an ASCII DXF, scaling inches ($INSUNITS=1) to mm."""
    resolved = _require_existing_path(dxf_path, expect_dir=False)
    pairs = _read_group_pairs(resolved)

    in_entities = False
    records: list[dict[str, Any]] = []
    current: Optional[dict[str, Any]] = None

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
        layer = "0"
        for code, val in tags:
            if code == 8:
                layer = val
                break

        if etype == "LINE":
            coords = {10: 0.0, 20: 0.0, 11: 0.0, 21: 0.0}
            for code, val in tags:
                if code in coords:
                    coords[code] = float(val)
            entities.append(
                {
                    "type": "LINE",
                    "layer": layer,
                    "x1": coords[10],
                    "y1": coords[20],
                    "x2": coords[11],
                    "y2": coords[21],
                }
            )
        elif etype == "LWPOLYLINE":
            pts: list[tuple[float, float]] = []
            closed = False
            cur_x: Optional[float] = None
            for code, val in tags:
                if code == 70:
                    closed = bool(int(val) & 1)
                elif code == 10:
                    cur_x = float(val)
                elif code == 20 and cur_x is not None:
                    pts.append((cur_x, float(val)))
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
            for code, val in tags:
                if code in vals:
                    vals[code] = float(val)
            entities.append(
                {
                    "type": "CIRCLE",
                    "layer": layer,
                    "cx": vals[10],
                    "cy": vals[20],
                    "radius": vals[40],
                }
            )
        elif etype == "TEXT":
            tx, ty, th, label = 0.0, 0.0, 2.5, ""
            for code, val in tags:
                if code == 10:
                    tx = float(val)
                elif code == 20:
                    ty = float(val)
                elif code == 40:
                    th = float(val)
                elif code == 1:
                    label = val
            entities.append(
                {
                    "type": "TEXT",
                    "layer": layer,
                    "x": tx,
                    "y": ty,
                    "height": th,
                    "text": label,
                }
            )

    if normalize_units:
        insunits = read_dxf_insunits(resolved)
        entities, factor = normalize_entities_to_mm(entities, insunits)
        if factor != 1.0:
            LOGGER.info(
                "Scaled %s from inches ($INSUNITS=%d) to mm (x%.1f)",
                resolved.name,
                insunits,
                factor,
            )

    LOGGER.debug("Parsed %d entities from %s", len(entities), resolved)
    return entities


def compute_bounding_box(entities: list[dict[str, Any]]) -> tuple[float, float, float, float]:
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
            radius = ent["radius"]
            xs.extend([ent["cx"] - radius, ent["cx"] + radius])
            ys.extend([ent["cy"] - radius, ent["cy"] + radius])
        elif etype == "TEXT":
            xs.append(ent["x"])
            ys.append(ent["y"])
    if not xs or not ys:
        return (0.0, 0.0, 100.0, 100.0)
    return (min(xs), min(ys), max(xs), max(ys))


def _escape_pdf_text(value: str) -> str:
    return value.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def render_shop_drawing_pdf(
    sheet_title: str,
    entities: list[dict[str, Any]],
    pdf_path: str | Path,
    config: Optional[ExportConfig] = None,
) -> Path:
    """Render parsed (millimeter-normalized) embed plate entities onto a PDF sheet."""
    cfg = config or ExportConfig()
    target = _coerce_path(pdf_path)
    target.parent.mkdir(parents=True, exist_ok=True)

    page_w, page_h = cfg.page_dimensions()
    margin = cfg.margin
    title_block_h = cfg.title_block_height
    draw_x0 = margin + 24.0
    draw_y0 = margin + title_block_h + 24.0
    draw_w = max(page_w - 2.0 * (margin + 24.0), 1.0)
    draw_h = max(page_h - margin - 24.0 - draw_y0, 1.0)

    min_x, min_y, max_x, max_y = compute_bounding_box(entities)
    span_x = max(max_x - min_x, 1e-6)
    span_y = max(max_y - min_y, 1e-6)
    scale = min(draw_w / span_x, draw_h / span_y) * cfg.fit_ratio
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
    safe_header = _escape_pdf_text(cfg.firm_header)
    safe_credits = _escape_pdf_text(
        f"DRAWN BY: {cfg.drawn_by}   |   CHECKED BY: {cfg.checked_by}"
    )
    summary = _escape_pdf_text(
        f"EXTENTS: {span_x:.2f} x {span_y:.2f} MM | ENTITIES: {len(entities)}"
    )
    ops.extend(
        [
            f"BT /F1 11 Tf {margin + 14:.2f} {margin + 40:.2f} Td ({safe_header}) Tj ET",
            f"BT /F1 9 Tf {margin + 14:.2f} {margin + 22:.2f} Td "
            f"(DRAWING SHEET: {safe_sheet}   |   {summary}) Tj ET",
            f"BT /F1 8 Tf {margin + 14:.2f} {margin + 8:.2f} Td ({safe_credits}) Tj ET",
        ]
    )

    stream_bytes = ("\n".join(ops) + "\n").encode("ascii", errors="replace")

    objects = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        (
            f"3 0 obj\n<< /Type /Page /Parent 2 0 R "
            f"/MediaBox [0 0 {int(page_w)} {int(page_h)}] "
            f"/Resources << /Font << /F1 4 0 R >> >> "
            f"/Contents 5 0 R >>\nendobj\n"
        ).encode("ascii"),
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

    target.write_bytes(bytes(out))
    return target.resolve()


def discover_dxf_files(src_dir: str | Path, *, recursive: bool = False) -> list[Path]:
    """Return sorted DXF files in src_dir using pathlib (case-insensitive extension)."""
    root = _require_existing_path(src_dir, expect_dir=True)
    iterator = root.rglob("*") if recursive else root.iterdir()
    files = [
        candidate
        for candidate in iterator
        if candidate.is_file() and candidate.suffix.lower() == ".dxf"
    ]
    return sorted(files, key=lambda p: p.relative_to(root).as_posix().lower())


def convert_dxf_batch(
    src_dir: str | Path,
    out_dir: str | Path,
    *,
    config: Optional[ExportConfig] = None,
    dry_run: bool = False,
) -> list[Path]:
    """Batch-export DXF drawings in src_dir into millimeter-scaled PDF shop drawings."""
    cfg = config or ExportConfig()
    src_root = _require_existing_path(src_dir, expect_dir=True)
    out_root = _coerce_path(out_dir)

    if out_root.exists():
        if not out_root.is_dir():
            raise PathNotFoundError(f"Output path is not a directory: {out_dir}")
        out_root = out_root.resolve()
    elif cfg.create_out_dir:
        if not dry_run:
            out_root.mkdir(parents=True, exist_ok=True)
        out_root = out_root.resolve()
    else:
        raise PathNotFoundError(f"Path could not be found: {out_dir}")

    dxf_files = discover_dxf_files(src_root, recursive=cfg.recursive)
    LOGGER.info(
        "Discovered %d DXF file(s) in %s (recursive=%s)",
        len(dxf_files),
        src_root,
        cfg.recursive,
    )

    exported: list[Path] = []
    for dxf_path in dxf_files:
        rel_path = dxf_path.relative_to(src_root)
        pdf_path = out_root / rel_path.with_suffix(".pdf")
        if dry_run:
            LOGGER.info("[DRY RUN] Would export %s -> %s", dxf_path, pdf_path)
            exported.append(pdf_path)
            continue

        entities = parse_dxf_entities(dxf_path, normalize_units=True)
        written = render_shop_drawing_pdf(dxf_path.stem, entities, pdf_path, config=cfg)
        LOGGER.info("Exported shop drawing: %s (%d entities)", written, len(entities))
        exported.append(written)

    LOGGER.info("Completed batch export of %d sheet(s).", len(exported))
    return exported


@app.command("export")
def export_command(
    src_dir: Optional[Path] = typer.Option(
        None,
        "--src-dir",
        "-s",
        envvar="PRECAST_DXF_SRC_DIR",
        help="Input directory containing ASCII .dxf embed plate drawings.",
    ),
    out_dir: Optional[Path] = typer.Option(
        None,
        "--out-dir",
        "-o",
        envvar="PRECAST_DXF_OUT_DIR",
        help="Output directory for generated PDF shop drawings.",
    ),
    config_file: Optional[Path] = typer.Option(
        None,
        "--config",
        "-c",
        envvar="PRECAST_DXF_CONFIG",
        help="Path to a TOML configuration file.",
    ),
    recursive: Optional[bool] = typer.Option(
        None,
        "--recursive/--no-recursive",
        "-r",
        help="Recursively scan nested subdirectories for .dxf files.",
    ),
    page_size: Optional[str] = typer.Option(
        None,
        "--page-size",
        help="PDF sheet preset: letter-landscape, letter-portrait, or tabloid-landscape.",
    ),
    margin: Optional[float] = typer.Option(
        None,
        "--margin",
        help="Sheet border margin in PDF points.",
    ),
    drawn_by: Optional[str] = typer.Option(
        None,
        "--drawn-by",
        help="Title block DRAWN BY label.",
    ),
    checked_by: Optional[str] = typer.Option(
        None,
        "--checked-by",
        help="Title block CHECKED BY label.",
    ),
    firm_header: Optional[str] = typer.Option(
        None,
        "--firm-header",
        help="Title block header text.",
    ),
    log_level: Optional[str] = typer.Option(
        None,
        "--log-level",
        envvar="PRECAST_DXF_LOG_LEVEL",
        help="Logging level (DEBUG, INFO, WARNING, ERROR, CRITICAL).",
    ),
    log_file: Optional[Path] = typer.Option(
        None,
        "--log-file",
        envvar="PRECAST_DXF_LOG_FILE",
        help="Optional path to write structured log output.",
    ),
    dry_run: bool = typer.Option(
        False,
        "--dry-run",
        help="List planned DXF-to-PDF conversions without writing PDF files.",
    ),
) -> None:
    """Batch-export DXF files from SRC_DIR into PDF shop drawings in OUT_DIR."""
    try:
        cfg = build_config(
            config_path=config_file,
            src_dir=src_dir,
            out_dir=out_dir,
            recursive=recursive,
            page_size=page_size,
            margin=margin,
            drawn_by=drawn_by,
            checked_by=checked_by,
            firm_header=firm_header,
            log_level=log_level,
            log_file=log_file,
        )
        configure_logging(level=cfg.log_level, log_file=cfg.log_file)
        results = convert_dxf_batch(cfg.src_dir, cfg.out_dir, config=cfg, dry_run=dry_run)
        typer.echo(f"Processed {len(results)} sheet(s).")
    except (PathNotFoundError, ConfigurationError) as exc:
        LOGGER.error("%s", exc)
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    finally:
        close_logging()


@app.command("inspect")
def inspect_command(
    src_dir: Path = typer.Option(
        Path("sample_dxfs"),
        "--src-dir",
        "-s",
        help="Directory containing ASCII .dxf files to summarize.",
    ),
    recursive: bool = typer.Option(
        False,
        "--recursive/--no-recursive",
        "-r",
        help="Scan nested subdirectories recursively.",
    ),
    log_level: str = typer.Option(
        "INFO",
        "--log-level",
        help="Logging level (DEBUG, INFO, WARNING, ERROR, CRITICAL).",
    ),
) -> None:
    """Summarize entity counts, $INSUNITS, layers, and normalized mm extents."""
    try:
        configure_logging(level=log_level)
        dxf_files = discover_dxf_files(src_dir, recursive=recursive)
        for dxf_path in dxf_files:
            insunits = read_dxf_insunits(dxf_path)
            entities = parse_dxf_entities(dxf_path, normalize_units=True)
            min_x, min_y, max_x, max_y = compute_bounding_box(entities)
            layers = sorted({ent["layer"] for ent in entities})
            typer.echo(
                f"{dxf_path.name}: {len(entities)} entities | insunits={insunits} | "
                f"extents {max_x - min_x:.2f} x {max_y - min_y:.2f} mm | "
                f"layers={','.join(layers)}"
            )
    except (PathNotFoundError, ConfigurationError) as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    finally:
        close_logging()


def main() -> None:
    app()


if __name__ == "__main__":
    main()
