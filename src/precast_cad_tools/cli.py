"""Typer CLI for batch-exporting precast embed plate DXFs to PDF shop drawings."""

from __future__ import annotations

from collections import Counter
from dataclasses import replace
import logging
from pathlib import Path
from typing import Annotated

import typer

from precast_cad_tools.config import ExportConfig, load_config
from precast_cad_tools.exporter import (
    PathNotFoundError,
    compute_bounding_box,
    convert_dxf_batch,
    parse_dxf_entities,
    parse_insunits,
)

app = typer.Typer(
    name="precast-dxf",
    help="Batch-export precast concrete embed plate DXF details to PDF shop drawings.",
    no_args_is_help=True,
)


def configure_logging(level: str, log_file: Path | None = None) -> None:
    """Configure console and optional file logging."""
    numeric = getattr(logging, level.upper(), None)
    if not isinstance(numeric, int):
        raise ValueError(f"Invalid log level: {level}")

    handlers: list[logging.Handler] = [logging.StreamHandler()]
    if log_file is not None:
        resolved_log = Path(log_file).expanduser()
        resolved_log.parent.mkdir(parents=True, exist_ok=True)
        handlers.append(logging.FileHandler(resolved_log, encoding="utf-8"))

    logging.basicConfig(
        level=numeric,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=handlers,
        force=True,
    )


def _merge_config(
    base: ExportConfig,
    *,
    page_size: str | None,
    orientation: str | None,
    margin: float | None,
    fit_padding: float | None,
    drawn_by: str | None,
    checked_by: str | None,
    firm_title: str | None,
    overwrite: bool | None,
    log_level: str | None,
) -> ExportConfig:
    overrides: dict[str, object] = {}
    if page_size is not None:
        overrides["page_size"] = page_size
    if orientation is not None:
        overrides["orientation"] = orientation
    if margin is not None:
        overrides["margin"] = margin
    if fit_padding is not None:
        overrides["fit_padding"] = fit_padding
    if drawn_by is not None:
        overrides["drawn_by"] = drawn_by
    if checked_by is not None:
        overrides["checked_by"] = checked_by
    if firm_title is not None:
        overrides["firm_title"] = firm_title
    if overwrite is not None:
        overrides["overwrite"] = overwrite
    if log_level is not None:
        overrides["log_level"] = log_level
    return replace(base, **overrides) if overrides else base


@app.command()
def export(
    src_dir: Annotated[
        Path,
        typer.Argument(help="Directory containing input ASCII .dxf files."),
    ] = Path("sample_dxfs"),
    out_dir: Annotated[
        Path,
        typer.Argument(help="Directory where rendered PDF shop drawings are written."),
    ] = Path("shop_pdfs"),
    config: Annotated[
        Path | None,
        typer.Option("--config", "-c", help="Optional TOML configuration file."),
    ] = None,
    page_size: Annotated[
        str | None,
        typer.Option("--page-size", help="Sheet size: letter or tabloid."),
    ] = None,
    orientation: Annotated[
        str | None,
        typer.Option("--orientation", help="Sheet orientation: landscape or portrait."),
    ] = None,
    margin: Annotated[
        float | None,
        typer.Option("--margin", min=0.0, help="Sheet border margin in PDF points."),
    ] = None,
    fit_padding: Annotated[
        float | None,
        typer.Option("--fit-padding", min=0.1, max=1.0, help="Viewport scale factor."),
    ] = None,
    drawn_by: Annotated[
        str | None,
        typer.Option("--drawn-by", help="Detailer credit for the title block."),
    ] = None,
    checked_by: Annotated[
        str | None,
        typer.Option("--checked-by", help="Checker credit for the title block."),
    ] = None,
    firm_title: Annotated[
        str | None,
        typer.Option("--firm-title", help="Title block header text."),
    ] = None,
    overwrite: Annotated[
        bool | None,
        typer.Option("--overwrite/--no-overwrite", help="Overwrite existing PDFs."),
    ] = None,
    log_level: Annotated[
        str | None,
        typer.Option("--log-level", help="Logging verbosity (DEBUG, INFO, WARNING, ERROR)."),
    ] = None,
    log_file: Annotated[
        Path | None,
        typer.Option("--log-file", help="Optional file path for log output."),
    ] = None,
) -> None:
    """Batch-export all DXF files in SRC_DIR to PDF shop drawings in OUT_DIR."""
    try:
        base_cfg = load_config(config)
        merged = _merge_config(
            base_cfg,
            page_size=page_size,
            orientation=orientation,
            margin=margin,
            fit_padding=fit_padding,
            drawn_by=drawn_by,
            checked_by=checked_by,
            firm_title=firm_title,
            overwrite=overwrite,
            log_level=log_level,
        )
        configure_logging(merged.log_level, log_file=log_file)
        exported = convert_dxf_batch(src_dir, out_dir, config=merged)
    except (PathNotFoundError, FileNotFoundError, NotADirectoryError, ValueError) as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from exc

    typer.echo(f"Exported {len(exported)} PDF shop drawing(s) to {Path(out_dir)}")


@app.command()
def inspect(
    dxf_path: Annotated[
        Path,
        typer.Argument(help="Path to a single ASCII .dxf file."),
    ],
    log_level: Annotated[
        str,
        typer.Option("--log-level", help="Logging verbosity."),
    ] = "WARNING",
) -> None:
    """Summarize source units, entity counts, and normalized mm extents."""
    try:
        configure_logging(log_level)
        insunits = parse_insunits(dxf_path)
        entities = parse_dxf_entities(dxf_path, normalize_to_mm=True)
    except (PathNotFoundError, ValueError) as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from exc

    counts = Counter(ent["type"] for ent in entities)
    min_x, min_y, max_x, max_y = compute_bounding_box(entities)
    typer.echo(f"File: {Path(dxf_path).name}")
    typer.echo(f"Source $INSUNITS: {insunits}")
    typer.echo(f"Entities: {len(entities)}")
    for etype in sorted(counts):
        typer.echo(f"  {etype}: {counts[etype]}")
    typer.echo(f"Extents: {max_x - min_x:.2f} x {max_y - min_y:.2f} mm")
