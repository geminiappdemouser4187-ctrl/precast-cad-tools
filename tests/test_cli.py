"""Unit tests for the Typer CLI."""

from pathlib import Path

from typer.testing import CliRunner

from precast_cad_tools.cli import app

runner = CliRunner()
SAMPLE_DIR = Path(__file__).resolve().parent.parent / "sample_dxfs"


def test_cli_version() -> None:
    res = runner.invoke(app, ["--version"])
    assert res.exit_code == 0
    assert "precast-cad-tools" in res.stdout


def test_cli_inspect_shows_insunits_and_mm_extents() -> None:
    res = runner.invoke(app, ["inspect", str(SAMPLE_DIR)])
    assert res.exit_code == 0
    assert "$INSUNITS=1 (in) (x25.4)" in res.stdout
    assert "304.80 x 203.20 mm" in res.stdout
    assert "$INSUNITS=4 (mm)" in res.stdout
    assert "embed_plate_ep06.dxf" in res.stdout


def test_cli_export_and_log_file(tmp_path: Path) -> None:
    out_dir = tmp_path / "out"
    log_path = tmp_path / "logs" / "run.log"
    res = runner.invoke(
        app,
        [
            "export",
            str(SAMPLE_DIR),
            "--out-dir",
            str(out_dir),
            "--page-size",
            "tabloid",
            "--log-file",
            str(log_path),
            "--verbose",
        ],
    )
    assert res.exit_code == 0
    assert "6 exported" in res.stdout
    assert len(list(out_dir.glob("*.pdf"))) == 6
    assert log_path.is_file()
    log_text = log_path.read_text(encoding="utf-8")
    assert "normalized to mm (x25.4)" in log_text
    assert "Batch complete" in log_text


def test_cli_export_missing_dir_fails(tmp_path: Path) -> None:
    res = runner.invoke(app, ["export", str(tmp_path / "nope")])
    assert res.exit_code == 1


def test_cli_init_config_and_export_with_config(tmp_path: Path) -> None:
    cfg_path = tmp_path / "cfg.yaml"
    res_init = runner.invoke(app, ["init-config", str(cfg_path)])
    assert res_init.exit_code == 0
    assert cfg_path.is_file()

    # Refuses overwrite without --force
    res_dup = runner.invoke(app, ["init-config", str(cfg_path)])
    assert res_dup.exit_code == 1

    out_dir = tmp_path / "pdfs"
    res_exp = runner.invoke(
        app,
        ["export", str(SAMPLE_DIR), "--config", str(cfg_path), "--out-dir", str(out_dir)],
    )
    assert res_exp.exit_code == 0
    assert "6 exported" in res_exp.stdout
