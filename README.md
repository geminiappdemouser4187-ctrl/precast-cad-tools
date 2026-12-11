# Precast CAD tools

Install with Python 3.11 or newer and run from the directory containing your drawings.

```sh
python -m pip install .
precast-cad --source "embed details" --output "shop drawings"
```

With no options the CLI reads `sample_dxfs` and writes `shop_pdfs` under the current directory. It processes immediate DXF files in filename order, accepts mixed-case extensions and creates the output directory. Each successful sheet replaces the existing PDF of the same name. A failed sheet stops the batch with a nonzero exit status and leaves completed sheets in place.

For repeat runs, pass `--config settings.toml`. Paths in the file resolve relative to that file. Command-line options override file settings. Per-sheet logs go to stderr and the completion count goes to stdout.

```toml
source = "embed details"
output = "shop drawings"
log_level = "INFO"
```

The legacy renderer supports ASCII DXF LINE, LWPOLYLINE, CIRCLE and TEXT entities and produces one landscape US Letter sheet per file. The exporter reads $INSUNITS from each DXF header. Code 1 converts inches to millimeters at 25.4 mm/in, and code 4 uses millimeters directly. The title block reports extents in mm. Missing, unitless, malformed, or unsupported unit declarations stop the batch and identify the file. Other entities are skipped. A drawing with no supported entities fails.

Run `python -m unittest discover -s tests -v` to check the parser, batch behavior and six sample PDFs against reference hashes for millimeter-normalized drawings.
