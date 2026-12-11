"""Command line interface for the precast shop drawing exporter."""

import logging
import tomllib
from pathlib import Path
from typing import Annotated

import typer

from export_embed_dxfs import PathNotFoundError, convert_dxf_batch

app = typer.Typer(add_completion=False)


@app.command()
def export(
    source: Annotated[Path | None, typer.Option(help="Directory containing DXF details.")] = None,
    output: Annotated[Path | None, typer.Option(help="Directory for the PDF shop drawings.")] = None,
    config: Annotated[Path | None, typer.Option(help="Optional TOML configuration file.")] = None,
    log_level: Annotated[str | None, typer.Option(help="DEBUG, INFO, WARNING, or ERROR.")] = None,
):
    """Export the DXF files in one directory to landscape Letter PDFs."""
    try:
        settings = {}
        if config is not None:
            with config.open("rb") as stream:
                settings = tomllib.load(stream)
            unknown = settings.keys() - {"source", "output", "log_level"}
            if unknown:
                raise ValueError(f"Unknown configuration keys: {', '.join(sorted(unknown))}")
            if any(not isinstance(v, str) or not v.strip() for v in settings.values()):
                raise ValueError("Configuration values must be nonempty strings")

        def directory(option, key, default):
            if option is not None:
                return option
            if key in settings:
                return config.parent / settings[key]
            return Path(default)

        level = (log_level or settings.get("log_level", "INFO")).upper()
        if level not in {"DEBUG", "INFO", "WARNING", "ERROR"}:
            raise ValueError(f"Invalid log level: {level}")
        logging.basicConfig(level=level, format="%(levelname)s %(message)s", force=True)
        results = convert_dxf_batch(directory(source, "source", "sample_dxfs"),
                                    directory(output, "output", "shop_pdfs"))
    except (OSError, ValueError, PathNotFoundError) as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(1) from exc
    typer.echo(f"Exported {len(results)} sheets.")
