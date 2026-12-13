"""Unit tests for export_embed_dxfs CLI, $INSUNITS unit conversion, and batch export."""

from __future__ import annotations

from pathlib import Path, PureWindowsPath
import shutil

import pytest
from typer.testing import CliRunner

import export_embed_dxfs as cli

RUNNER = CliRunner()

SAMPLE_SPECS = [
    ("embed_plate_ep01.dxf", 1, 12.0, 8.0, "MARK EP-01 - TOP-OF-WALL BEARING EMBED"),
    ("embed_plate_ep02.dxf", 1, 16.0, 10.0, "MARK EP-02 - SPANDREL LATERAL TIE-BACK EMBED"),
    ("embed_plate_ep03.dxf", 4, 300.0, 200.0, "MARK EP-03 - COLUMN CORBEL SEAT EMBED"),
    ("embed_plate_ep04.dxf", 4, 250.0, 400.0, "MARK EP-04 - SHEAR WALL JAMB CONNECTION EMBED"),
    ("embed_plate_ep05.dxf", 4, 350.0, 150.0, "MARK EP-05 - DOUBLE-TEE FLANGE WELD EMBED"),
    ("embed_plate_ep06.dxf", 4, 200.0, 200.0, "MARK EP-06 - PARAPET TOP-OF-WALL CLIP EMBED"),
]


def _write_ascii_dxf(
    dest: Path, insunits: int, width: float, height: float, title: str
) -> Path:
    lines = [
        "0", "SECTION", "2", "HEADER",
        "9", "$INSUNITS", "70", str(insunits),
        "0", "ENDSEC",
        "0", "SECTION", "2", "ENTITIES",
        "0", "LWPOLYLINE", "8", "PLATE_OUTLINE", "70", "1",
        "10", "0.0", "20", "0.0",
        "10", str(width), "20", "0.0",
        "10", str(width), "20", str(height),
        "10", "0.0", "20", str(height),
        "0", "LINE", "8", "CENTERLINES",
        "10", "0.0", "20", str(height / 2.0),
        "11", str(width), "21", str(height / 2.0),
        "0", "CIRCLE", "8", "ANCHOR_STUDS",
        "10", str(width * 0.25), "20", str(height * 0.25), "40", "0.5",
        "0", "CIRCLE", "8", "ANCHOR_STUDS",
        "10", str(width * 0.75), "20", str(height * 0.75), "40", "0.5",
        "0", "TEXT", "8", "ANNOTATIONS",
        "10", "0.0", "20", str(height), "40", "0.5", "1", title,
        "0", "ENDSEC", "0", "EOF",
    ]
    dest.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return dest


@pytest.fixture
def sample_dir(tmp_path: Path) -> Path:
    folder = tmp_path / "sample_dxfs"
    folder.mkdir()
    for name, insunits, w, h, title in SAMPLE_SPECS:
        _write_ascii_dxf(folder / name, insunits, w, h, title)
    return folder


def test_parse_all_six_sample_dxfs_and_unit_scaling(sample_dir: Path) -> None:
    dxf_files = cli.discover_dxf_files(sample_dir)
    assert [p.name for p in dxf_files] == [spec[0] for spec in SAMPLE_SPECS]
    expected_extents = {
        "embed_plate_ep01.dxf": (304.8, 203.2),
        "embed_plate_ep02.dxf": (406.4, 254.0),
        "embed_plate_ep03.dxf": (300.0, 200.0),
        "embed_plate_ep04.dxf": (250.0, 400.0),
        "embed_plate_ep05.dxf": (350.0, 150.0),
        "embed_plate_ep06.dxf": (200.0, 200.0),
    }
    for dxf_path in dxf_files:
        entities = cli.parse_dxf_entities(dxf_path)
        min_x, min_y, max_x, max_y = cli.compute_bounding_box(entities)
        exp_w, exp_h = expected_extents[dxf_path.name]
        assert (max_x - min_x) == pytest.approx(exp_w, rel=1e-4)
        assert (max_y - min_y) == pytest.approx(exp_h, rel=1e-4)


def test_insunits_header_and_entity_normalization(tmp_path: Path) -> None:
    inch_file = _write_ascii_dxf(tmp_path / "plate_in.dxf", 1, 10.0, 6.0, "INCH PLATE")
    mm_file = _write_ascii_dxf(tmp_path / "plate_mm.dxf", 4, 254.0, 152.4, "MM PLATE")

    assert cli.read_dxf_insunits(inch_file) == 1
    assert cli.read_dxf_insunits(mm_file) == 4
    assert cli.unit_scale_to_mm(1) == pytest.approx(25.4)
    assert cli.unit_scale_to_mm(4) == pytest.approx(1.0)

    raw_in = cli.parse_dxf_entities(inch_file, normalize_units=False)
    scaled_in, factor = cli.normalize_entities_to_mm(raw_in, insunits=1)
    assert factor == pytest.approx(25.4)
    circle_raw = next(e for e in raw_in if e["type"] == "CIRCLE")
    circle_mm = next(e for e in scaled_in if e["type"] == "CIRCLE")
    assert circle_mm["radius"] == pytest.approx(circle_raw["radius"] * 25.4)


def test_batch_export_normalizes_inch_drawings_into_pdf_extents(
    sample_dir: Path, tmp_path: Path
) -> None:
    out_dir = tmp_path / "batch_pdfs"
    exported = cli.convert_dxf_batch(sample_dir, out_dir)
    assert len(exported) == 6
    ep01_pdf = (out_dir / "embed_plate_ep01.pdf").read_bytes().decode("ascii")
    ep03_pdf = (out_dir / "embed_plate_ep03.pdf").read_bytes().decode("ascii")
    assert "304.80 x 203.20 MM" in ep01_pdf
    assert "300.00 x 200.00 MM" in ep03_pdf


def test_missing_path_raises_custom_error(tmp_path: Path) -> None:
    missing = tmp_path / "does_not_exist" / "ep99.dxf"
    with pytest.raises(cli.PathNotFoundError):
        cli.parse_dxf_entities(missing)
    with pytest.raises(cli.PathNotFoundError):
        cli.convert_dxf_batch(tmp_path / "missing_dir", tmp_path / "out")


def test_windows_style_path_objects_are_accepted() -> None:
    win_path = PureWindowsPath(r"C:\Projects\SD-92101\Submittals\embed_plate_ep01.dxf")
    coerced = cli._coerce_path(str(win_path))
    assert isinstance(coerced, Path)
    assert "embed_plate_ep01.dxf" in str(coerced)


def test_recursive_batch_export_preserves_nested_structure(
    sample_dir: Path, tmp_path: Path
) -> None:
    src = tmp_path / "input"
    nested = src / "roof" / "level_04"
    nested.mkdir(parents=True)
    shutil.copy2(sample_dir / "embed_plate_ep01.dxf", src / "embed_plate_ep01.dxf")
    shutil.copy2(sample_dir / "embed_plate_ep02.dxf", nested / "embed_plate_ep02.dxf")

    out = tmp_path / "output" / "pdfs"
    cfg = cli.ExportConfig(src_dir=src, out_dir=out, recursive=True)
    exported = cli.convert_dxf_batch(src, out, config=cfg)

    assert len(exported) == 2
    top_pdf = out / "embed_plate_ep01.pdf"
    nested_pdf = out / "roof" / "level_04" / "embed_plate_ep02.pdf"
    assert top_pdf.is_file()
    assert nested_pdf.is_file()
    for pdf in (top_pdf, nested_pdf):
        data = pdf.read_bytes()
        assert data.startswith(b"%PDF-1.4\n")
        assert data.rstrip().endswith(b"%%EOF")


def test_toml_config_and_cli_override_precedence(
    sample_dir: Path, tmp_path: Path
) -> None:
    out_from_toml = tmp_path / "toml_pdfs"
    out_from_cli = tmp_path / "cli_pdfs"
    config_file = tmp_path / "export.toml"
    config_file.write_text(
        f"""
[export]
src_dir = "{sample_dir.as_posix()}"
out_dir = "{out_from_toml.as_posix()}"
recursive = true
page_size = "tabloid-landscape"
drawn_by = "CONFIG AUTHOR"
checked_by = "CONFIG CHECKER"
log_level = "DEBUG"
""".strip(),
        encoding="utf-8",
    )

    merged = cli.build_config(
        config_path=config_file,
        out_dir=out_from_cli,
        drawn_by="CLI AUTHOR",
    )
    assert merged.out_dir == out_from_cli
    assert merged.page_size == "tabloid-landscape"
    assert merged.page_dimensions() == (1224.0, 792.0)
    assert merged.drawn_by == "CLI AUTHOR"
    assert merged.checked_by == "CONFIG CHECKER"
    assert merged.log_level == "DEBUG"


def test_cli_export_and_logging_to_file(sample_dir: Path, tmp_path: Path) -> None:
    out_dir = tmp_path / "shop_pdfs"
    log_file = tmp_path / "logs" / "batch.log"
    result = RUNNER.invoke(
        cli.app,
        [
            "export",
            "--src-dir",
            str(sample_dir),
            "--out-dir",
            str(out_dir),
            "--log-level",
            "INFO",
            "--log-file",
            str(log_file),
        ],
    )
    assert result.exit_code == 0, result.output
    assert "Processed 6 sheet(s)." in result.output
    assert len(list(out_dir.glob("*.pdf"))) == 6
    log_text = log_file.read_text(encoding="utf-8")
    assert "Discovered 6 DXF file(s)" in log_text
    assert "Scaled embed_plate_ep01.dxf from inches ($INSUNITS=1) to mm (x25.4)" in log_text
    assert "Completed batch export of 6 sheet(s)." in log_text


def test_cli_dry_run_and_inspect(sample_dir: Path, tmp_path: Path) -> None:
    dry_out = tmp_path / "dry_pdfs"
    dry_res = RUNNER.invoke(
        cli.app,
        [
            "export",
            "--src-dir",
            str(sample_dir),
            "--out-dir",
            str(dry_out),
            "--dry-run",
        ],
    )
    assert dry_res.exit_code == 0, dry_res.output
    assert "Processed 6 sheet(s)." in dry_res.output
    assert not dry_out.exists()

    inspect_res = RUNNER.invoke(cli.app, ["inspect", "--src-dir", str(sample_dir)])
    assert inspect_res.exit_code == 0, inspect_res.output
    assert "embed_plate_ep01.dxf" in inspect_res.output
    assert "304.80 x 203.20 mm" in inspect_res.output
    assert "embed_plate_ep06.dxf" in inspect_res.output
