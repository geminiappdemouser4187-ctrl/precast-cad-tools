"""Typer CLI for batch-exporting precast embed plate DXFs to PDF shop drawings."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional

import typer
import yaml

from precast_cad_tools import __version__
from precast_cad_tools.config import ExportConfig, PAGE_SIZES, load_config
from precast_cad_tools.dxf_parser import (
    DxfParseError,
    PathNotFoundError,
    compute_bounding_box,
    parse_dxf_document,
)
from precast_cad_tools.exporter import convert_dxf_batch, discover_dxf_files

app = typer.Typer(
    name="precast-export",
    help="Batch-export precast concrete embed plate DXF details into PDF shop drawings.",
    no_args_is_help=True,
)


def _configure_logging(
    verbose: bool = False,
    quiet: bool = False,
    log_file: Path | None = None,
) -> None:
    """Configure root logging handlers with optional file output."""
    if quiet:
        level = logging.WARNING
    elif verbose:
        level = logging.DEBUG
    else:
        level = logging.INFO

    handlers: list[logging.Handler] = [logging.StreamHandler()]
    if log_file is not None:
        log_file.parent.mkdir(parents=True, exist_ok=True)
        handlers.append(logging.FileHandler(log_file, encoding="utf-8"))

    logging.basicConfig(
        level=level,
        format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        handlers=handlers,
        force=True,
    )


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(f"precast-cad-tools {__version__}")
        raise typer.Exit()


@app.callback()
def main(
    version: bool = typer.Option(
        False,
        "--version",
        "-V",
        callback=_version_callback,
        is_eager=True,
        help="Show package version and exit.",
    ),
) -> None:
    """Precast CAD tools CLI."""


@app.command("export")
def export_cmd(
    src_dir: Path = typer.Argument(
        ...,
        help="Directory containing input .dxf embed plate drawings.",
    ),
    out_dir: Path = typer.Option(
        Path("shop_pdfs"),
        "--out-dir",
        "-o",
        help="Output directory for generated PDF shop drawings.",
    ),
    config_file: Optional[Path] = typer.Option(
        None,
        "--config",
        "-c",
        help="Optional YAML or JSON configuration file.",
    ),
    page_size: Optional[str] = typer.Option(
        None,
        "--page-size",
        help=f"Landscape page size ({', '.join(sorted(PAGE_SIZES))}).",
    ),
    margin: Optional[float] = typer.Option(
        None,
        "--margin",
        help="Sheet border margin in PDF points.",
    ),
    firm_header: Optional[str] = typer.Option(
        None,
        "--firm-header",
        help="Title block header text.",
    ),
    drawn_by: Optional[str] = typer.Option(
        None,
        "--drawn-by",
        help="Drawn-by name in title block.",
    ),
    checked_by: Optional[str] = typer.Option(
        None,
        "--checked-by",
        help="Checked-by name in title block.",
    ),
    recursive: bool = typer.Option(
        False,
        "--recursive",
        "-r",
        help="Recursively scan subdirectories for .dxf files.",
    ),
    no_overwrite: bool = typer.Option(
        False,
        "--no-overwrite",
        help="Skip drawings whose output PDF already exists.",
    ),
    normalize_mm: Optional[bool] = typer.Option(
        None,
        "--normalize-mm/--no-normalize-mm",
        help="Normalize geometry to millimeters using DXF $INSUNITS (default: enabled).",
    ),
    dry_run: bool = typer.Option(
        False,
        "--dry-run",
        help="Log planned exports without writing PDF files.",
    ),
    log_file: Optional[Path] = typer.Option(
        None,
        "--log-file",
        help="Optional path to write log output.",
    ),
    verbose: bool = typer.Option(
        False,
        "--verbose",
        "-v",
        help="Enable DEBUG logging.",
    ),
    quiet: bool = typer.Option(
        False,
        "--quiet",
        "-q",
        help="Suppress INFO logs (WARNING and ERROR only).",
    ),
) -> None:
    """Batch-export DXF files in SRC_DIR into PDF shop drawings."""
    _configure_logging(verbose=verbose, quiet=quiet, log_file=log_file)

    try:
        cfg = load_config(config_file) if config_file is not None else ExportConfig()
        if page_size is not None:
            cfg.page_size = page_size.lower()
        if margin is not None:
            cfg.margin = margin
        if firm_header is not None:
            cfg.firm_header = firm_header
        if drawn_by is not None:
            cfg.drawn_by = drawn_by
        if checked_by is not None:
            cfg.checked_by = checked_by
        if recursive:
            cfg.recursive = True
        if no_overwrite:
            cfg.overwrite = False
        if normalize_mm is not None:
            cfg.normalize_to_mm = normalize_mm
        cfg.__post_init__()

        result = convert_dxf_batch(src_dir, out_dir, config=cfg, dry_run=dry_run)
    except (FileNotFoundError, PathNotFoundError, ValueError, DxfParseError) as exc:
        typer.secho(f"Error: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1) from exc

    prefix = "[DRY RUN] " if dry_run else ""
    typer.echo(
        f"{prefix}Completed: {len(result.exported)} exported, "
        f"{len(result.skipped)} skipped, {len(result.failed)} failed."
    )
    if result.failed:
        raise typer.Exit(code=1)


@app.command("inspect")
def inspect_cmd(
    src_dir: Path = typer.Argument(
        ...,
        help="Directory containing .dxf drawings to inspect.",
    ),
    recursive: bool = typer.Option(
        False,
        "--recursive",
        "-r",
        help="Recursively scan subdirectories for .dxf files.",
    ),
    normalize_mm: bool = typer.Option(
        True,
        "--normalize-mm/--no-normalize-mm",
        help="Normalize extents to millimeters using DXF $INSUNITS.",
    ),
    verbose: bool = typer.Option(
        False,
        "--verbose",
        "-v",
        help="Enable DEBUG logging.",
    ),
) -> None:
    """Summarize entity counts, $INSUNITS, and extents for DXF files in SRC_DIR."""
    _configure_logging(verbose=verbose)
    try:
        files = discover_dxf_files(src_dir, recursive=recursive)
        if not files:
            typer.echo(f"No .dxf files found in {src_dir}")
            return
        for dxf_path in files:
            doc = parse_dxf_document(dxf_path, normalize_to_mm=normalize_mm)
            min_x, min_y, max_x, max_y = compute_bounding_box(doc.entities)
            unit_out = "mm" if doc.normalized_to_mm else doc.unit_name
            conv = f" (x{doc.scale_factor:g})" if doc.scale_factor != 1.0 else ""
            typer.echo(
                f"{dxf_path.name}: {len(doc.entities)} entities | "
                f"$INSUNITS={doc.insunits} ({doc.unit_name}){conv} | "
                f"extents ({max_x - min_x:.2f} x {max_y - min_y:.2f} {unit_out})"
            )
    except (PathNotFoundError, DxfParseError) as exc:
        typer.secho(f"Error: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1) from exc


@app.command("init-config")
def init_config_cmd(
    output: Path = typer.Argument(
        Path("precast-export.yaml"),
        help="Destination path for the starter YAML configuration file.",
    ),
    force: bool = typer.Option(
        False,
        "--force",
        "-f",
        help="Overwrite the config file if it already exists.",
    ),
) -> None:
    """Write a starter YAML configuration file with default export settings."""
    out_path = output.expanduser()
    if out_path.exists() and not force:
        typer.secho(
            f"Error: {out_path} already exists (use --force to overwrite).",
            fg=typer.colors.RED,
            err=True,
        )
        raise typer.Exit(code=1)

    default = ExportConfig()
    payload = {
        "page_size": default.page_size,
        "margin": default.margin,
        "title_block_height": default.title_block_height,
        "fit_padding": default.fit_padding,
        "firm_header": default.firm_header,
        "drawn_by": default.drawn_by,
        "checked_by": default.checked_by,
        "recursive": default.recursive,
        "overwrite": default.overwrite,
        "normalize_to_mm": default.normalize_to_mm,
        "centerline_layer": default.centerline_layer,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")
    typer.echo(f"Wrote starter config to {out_path}")
