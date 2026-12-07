"""CLI tests for the Typer precast-dxf interface."""

from __future__ import annotations

from pathlib import Path

from typer.testing import CliRunner

from precast_cad_tools.cli import app

runner = CliRunner()
SAMPLES_DIR = Path(__file__).resolve().parent.parent / "sample_dxfs"


def test_cli_export_with_config_and_log_file(tmp_path: Path) -> None:
    cfg_file = tmp_path / "config.toml"
    cfg_file.write_text('[export]\ndrawn_by = "CONFIG USER"\n', encoding="utf-8")
    out_dir = tmp_path / "pdfs"
    log_file = tmp_path / "logs" / "export.log"

    result = runner.invoke(
        app,
        [
            "export",
            str(SAMPLES_DIR),
            str(out_dir),
            "--config",
            str(cfg_file),
            "--drawn-by",
            "CLI OVERRIDE",
            "--log-level",
            "INFO",
            "--log-file",
            str(log_file),
        ],
    )
    assert result.exit_code == 0, result.output
    assert "Exported 6 PDF shop drawing(s)" in result.output
    assert len(list(out_dir.glob("*.pdf"))) == 6
    assert log_file.exists()
    assert "Completed batch export of 6 sheet(s)." in log_file.read_text(encoding="utf-8")


def test_cli_export_missing_source_exits_nonzero(tmp_path: Path) -> None:
    result = runner.invoke(app, ["export", str(tmp_path / "missing"), str(tmp_path / "out")])
    assert result.exit_code == 1
    assert "Error:" in result.output


def test_cli_inspect_single_dxf() -> None:
    result = runner.invoke(app, ["inspect", str(SAMPLES_DIR / "embed_plate_ep01.dxf")])
    assert result.exit_code == 0, result.output
    assert "File: embed_plate_ep01.dxf" in result.output
    assert "Extents:" in result.output
