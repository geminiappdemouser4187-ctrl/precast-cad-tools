"""Cross-platform ASCII DXF entity parser with $INSUNITS normalization using pathlib."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

SUPPORTED_ENTITIES = ("LINE", "LWPOLYLINE", "CIRCLE", "TEXT")

# Standard AutoCAD DXF $INSUNITS codes mapped to (unit_name, scale_factor_to_mm).
INSUNITS_TO_MM: dict[int, tuple[str, float]] = {
    0: ("unitless", 1.0),
    1: ("in", 25.4),
    2: ("ft", 304.8),
    4: ("mm", 1.0),
    5: ("cm", 10.0),
    6: ("m", 1000.0),
}


class PathNotFoundError(FileNotFoundError):
    """Raised when an input DXF path or output PDF path cannot be located."""


class DxfParseError(ValueError):
    """Raised when a DXF file cannot be parsed into valid geometric entities."""


@dataclass
class DxfDocument:
    """Parsed DXF drawing metadata and 2D entities."""

    path: Path
    insunits: int
    unit_name: str
    scale_factor: float
    entities: list[dict[str, Any]]
    normalized_to_mm: bool = False


def require_path(path_value: str | Path) -> Path:
    """Resolve and verify that a filesystem path exists across Linux and Windows."""
    if path_value is None or str(path_value).strip() == "":
        raise PathNotFoundError("Empty filesystem path supplied")

    resolved = Path(path_value).expanduser().resolve(strict=False)
    if not resolved.exists():
        raise PathNotFoundError(f"Path could not be found: {path_value}")
    return resolved


def _read_tag_pairs(resolved: Path) -> list[tuple[int, str]]:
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


def extract_insunits(pairs: list[tuple[int, str]]) -> int:
    """Extract the $INSUNITS integer code from the DXF HEADER section.

    Returns 0 (unitless) when the header variable is absent.
    """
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
                except ValueError as exc:
                    raise DxfParseError(
                        f"Invalid $INSUNITS value: {pairs[idx + 1][1]!r}"
                    ) from exc
    return 0


def normalize_entities_to_mm(
    entities: list[dict[str, Any]],
    insunits: int,
) -> tuple[list[dict[str, Any]], str, float]:
    """Scale entity geometry and text height to millimeters based on $INSUNITS."""
    if insunits not in INSUNITS_TO_MM:
        logger.warning(
            "Unsupported $INSUNITS code %d; treating drawing as unitless (factor 1.0).",
            insunits,
        )
        unit_name, factor = (f"code_{insunits}", 1.0)
    else:
        unit_name, factor = INSUNITS_TO_MM[insunits]
        if insunits == 0:
            logger.warning(
                "$INSUNITS is missing or 0 (unitless); keeping original coordinates."
            )

    if factor == 1.0:
        return ([dict(ent) for ent in entities], unit_name, factor)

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

    return (scaled, unit_name, factor)


def _extract_entities(pairs: list[tuple[int, str]], filename: str) -> list[dict[str, Any]]:
    """Parse supported entities from the ENTITIES section."""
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
            if value in SUPPORTED_ENTITIES:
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
        for c, v in tags:
            if c == 8:
                layer = v
                break

        try:
            if etype == "LINE":
                coords = {10: 0.0, 20: 0.0, 11: 0.0, 21: 0.0}
                for c, v in tags:
                    if c in coords:
                        coords[c] = float(v)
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
                cur_x: float | None = None
                for c, v in tags:
                    if c == 70:
                        closed = bool(int(v) & 1)
                    elif c == 10:
                        cur_x = float(v)
                    elif c == 20 and cur_x is not None:
                        pts.append((cur_x, float(v)))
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
                        "cx": vals[10],
                        "cy": vals[20],
                        "radius": vals[40],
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
                        "x": tx,
                        "y": ty,
                        "height": th,
                        "text": label,
                    }
                )
        except ValueError as exc:
            raise DxfParseError(
                f"Invalid numeric value in {etype} entity of {filename}: {exc}"
            ) from exc

    return entities


def parse_dxf_document(
    dxf_path: str | Path,
    normalize_to_mm: bool = True,
) -> DxfDocument:
    """Parse an ASCII DXF file including $INSUNITS and optionally normalize to mm."""
    resolved = require_path(dxf_path)
    if not resolved.is_file():
        raise PathNotFoundError(f"Expected a DXF file path, got directory: {resolved}")

    logger.debug("Parsing DXF file: %s", resolved)
    pairs = _read_tag_pairs(resolved)
    insunits = extract_insunits(pairs)
    entities = _extract_entities(pairs, resolved.name)

    if normalize_to_mm:
        entities, unit_name, factor = normalize_entities_to_mm(entities, insunits)
        if factor != 1.0:
            logger.info(
                "%s: detected $INSUNITS=%d (%s); normalized to mm (x%g)",
                resolved.name,
                insunits,
                unit_name,
                factor,
            )
        else:
            logger.debug(
                "%s: detected $INSUNITS=%d (%s); no scaling needed",
                resolved.name,
                insunits,
                unit_name,
            )
    else:
        unit_name, factor = INSUNITS_TO_MM.get(insunits, (f"code_{insunits}", 1.0))

    logger.debug("Parsed %d entities from %s", len(entities), resolved.name)
    return DxfDocument(
        path=resolved,
        insunits=insunits,
        unit_name=unit_name,
        scale_factor=factor if normalize_to_mm else 1.0,
        entities=entities,
        normalized_to_mm=normalize_to_mm,
    )


def parse_dxf_entities(
    dxf_path: str | Path,
    normalize_to_mm: bool = True,
) -> list[dict[str, Any]]:
    """Read 2D geometric entities from an ASCII DXF file (normalized to mm by default)."""
    return parse_dxf_document(dxf_path, normalize_to_mm=normalize_to_mm).entities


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
