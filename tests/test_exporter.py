"""Unit tests for batch DXF-to-PDF exporter."""

from pathlib import Path

import pytest

from precast_cad_tools.config import ExportConfig
from precast_cad_tools.dxf_parser import PathNotFoundError
from precast_cad_tools.exporter import convert_dxf_batch, discover_dxf_files

SAMPLE_DIR = Path(__file__).resolve().parent.parent / "sample_dxfs"


def test_batch_export_sample_dxfs(tmp_path: Path) -> None:
    out_dir = tmp_path / "pdfs"
    result = convert_dxf_batch(SAMPLE_DIR, out_dir)
    assert len(result.exported) == 6
    assert len(result.skipped) == 0
    assert len(result.failed) == 0
    for pdf in result.exported:
        assert pdf.is_file()
        assert pdf.read_bytes().startswith(b"%PDF-1.4\n")


def test_batch_export_no_overwrite(tmp_path: Path) -> None:
    out_dir = tmp_path / "pdfs"
    first = convert_dxf_batch(SAMPLE_DIR, out_dir)
    assert len(first.exported) == 6

    second = convert_dxf_batch(SAMPLE_DIR, out_dir, config=ExportConfig(overwrite=False))
    assert len(second.exported) == 0
    assert len(second.skipped) == 6


def test_batch_export_dry_run_creates_no_files(tmp_path: Path) -> None:
    out_dir = tmp_path / "dry_pdfs"
    result = convert_dxf_batch(SAMPLE_DIR, out_dir, dry_run=True)
    assert len(result.exported) == 6
    assert not out_dir.exists()


def test_discover_recursive(tmp_path: Path) -> None:
    nested = tmp_path / "sub"
    nested.mkdir()
    sample_content = (SAMPLE_DIR / "embed_plate_ep01.dxf").read_text(encoding="utf-8")
    (tmp_path / "root.dxf").write_text(sample_content, encoding="utf-8")
    (nested / "child.DXF").write_text(sample_content, encoding="utf-8")

    assert len(discover_dxf_files(tmp_path, recursive=False)) == 1
    assert len(discover_dxf_files(tmp_path, recursive=True)) == 2


def test_batch_export_missing_src_raises(tmp_path: Path) -> None:
    with pytest.raises(PathNotFoundError):
        convert_dxf_batch(tmp_path / "missing", tmp_path / "out")
