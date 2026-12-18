"""Batch DXF-to-PDF exporter built on pathlib and structured logging."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path

from precast_cad_tools.config import ExportConfig
from precast_cad_tools.dxf_parser import (
    PathNotFoundError,
    parse_dxf_document,
    require_path,
)
from precast_cad_tools.pdf_renderer import render_shop_drawing_pdf

logger = logging.getLogger(__name__)


@dataclass
class ExportResult:
    """Summary of a batch DXF-to-PDF export run."""

    exported: list[Path] = field(default_factory=list)
    skipped: list[Path] = field(default_factory=list)
    failed: list[tuple[Path, str]] = field(default_factory=list)


def discover_dxf_files(src_dir: str | Path, recursive: bool = False) -> list[Path]:
    """Locate .dxf files (case-insensitive) inside src_dir using pathlib."""
    resolved = require_path(src_dir)
    if not resolved.is_dir():
        raise PathNotFoundError(f"Expected a directory for DXF input: {resolved}")

    iterator = resolved.rglob("*") if recursive else resolved.iterdir()
    files = sorted(
        (p for p in iterator if p.is_file() and p.suffix.lower() == ".dxf"),
        key=lambda p: p.as_posix().lower(),
    )
    return files


def convert_single_dxf(
    dxf_path: str | Path,
    pdf_path: str | Path,
    config: ExportConfig | None = None,
) -> Path:
    """Parse one DXF file (normalizing units to mm if configured) and render PDF."""
    cfg = config or ExportConfig()
    src = require_path(dxf_path)
    dst = Path(pdf_path).expanduser()
    doc = parse_dxf_document(src, normalize_to_mm=cfg.normalize_to_mm)
    unit_label = "mm" if doc.normalized_to_mm else doc.unit_name
    return render_shop_drawing_pdf(
        src.stem,
        doc.entities,
        dst,
        config=cfg,
        unit_label=unit_label,
    )


def convert_dxf_batch(
    src_dir: str | Path,
    out_dir: str | Path,
    config: ExportConfig | None = None,
    dry_run: bool = False,
) -> ExportResult:
    """Batch-export all .dxf drawings in src_dir into PDF sheets in out_dir."""
    cfg = config or ExportConfig()
    resolved_src = require_path(src_dir)
    resolved_out = Path(out_dir).expanduser().resolve(strict=False)

    if not dry_run:
        resolved_out.mkdir(parents=True, exist_ok=True)

    dxf_files = discover_dxf_files(resolved_src, recursive=cfg.recursive)
    logger.info("Found %d DXF file(s) in %s", len(dxf_files), resolved_src)

    result = ExportResult()
    for dxf_path in dxf_files:
        rel_path = dxf_path.relative_to(resolved_src)
        pdf_path = resolved_out / rel_path.with_suffix(".pdf")

        if pdf_path.exists() and not cfg.overwrite:
            logger.info("Skipping existing PDF (overwrite disabled): %s", pdf_path)
            result.skipped.append(pdf_path)
            continue

        if dry_run:
            logger.info("[DRY RUN] Would export %s -> %s", dxf_path.name, pdf_path)
            result.exported.append(pdf_path)
            continue

        try:
            written = convert_single_dxf(dxf_path, pdf_path, config=cfg)
            logger.info("Exported shop drawing: %s", written)
            result.exported.append(written)
        except Exception as exc:  # noqa: BLE001
            logger.error("Failed to export %s: %s", dxf_path, exc)
            result.failed.append((dxf_path, str(exc)))

    logger.info(
        "Batch complete: %d exported, %d skipped, %d failed.",
        len(result.exported),
        len(result.skipped),
        len(result.failed),
    )
    return result
