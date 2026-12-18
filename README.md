# precast-cad-tools

Cross-platform CLI for batch-exporting precast concrete embed plate ASCII DXF details into PDF shop drawings.

Refactored from the legacy `export_embed_dxfs.py` script to use `pathlib` (Linux and Windows compatible), `typer`, structured `logging`, YAML/JSON configuration, and `pytest`.

## Install

```bash
pip install -e ".[dev]"
```

## Usage

```bash
# Inspect DXF entity counts and extents
precast-export inspect sample_dxfs

# Batch-export all DXFs to PDF shop drawings
precast-export export sample_dxfs --out-dir shop_pdfs

# Export with a config file, debug logging, and a log file
precast-export init-config precast-export.yaml
precast-export export sample_dxfs --config precast-export.yaml --log-file export.log --verbose

# Dry run without writing PDFs
precast-export export sample_dxfs --dry-run
```

## Tests

```bash
pytest
```
