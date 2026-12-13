# precast-cad-tools

Cross-platform CLI (`typer` + `pathlib`) for batch-exporting precast concrete embed plate ASCII DXF details into PDF shop drawings.

## Usage

```bash
pip install -e ".[dev]"
export-embed-dxfs export --src-dir sample_dxfs --out-dir shop_pdfs --recursive --log-level INFO
export-embed-dxfs inspect --src-dir sample_dxfs
```

Pass `--config config.example.toml` (or set `PRECAST_DXF_CONFIG`) to load defaults from a TOML file; explicit CLI flags override file settings.
