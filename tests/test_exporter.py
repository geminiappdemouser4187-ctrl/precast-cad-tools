"""Unit tests for pathlib-based DXF parsing, unit normalization, and PDF export."""

from __future__ import annotations

import logging
from pathlib import Path

from pypdf import PdfReader
import pytest

from precast_cad_tools.config import ExportConfig, load_config
from precast_cad_tools.exporter import (
    PathNotFoundError,
    compute_bounding_box,
    convert_dxf_batch,
    parse_dxf_entities,
    parse_insunits,
    render_shop_drawing_pdf,
    require_path,
)

SAMPLES_DIR = Path(__file__).resolve().parent.parent / "sample_dxfs"


def test_require_path_resolves_nested_and_spaced_paths(tmp_path: Path) -> None:
    target = tmp_path / "embed plates" / "plate 01.dxf"
    target.parent.mkdir(parents=True)
    target.write_text("0\nEOF\n", encoding="utf-8")

    resolved = require_path(target)
    assert resolved == target.resolve()
    assert resolved.is_file()


def test_require_path_raises_on_missing_or_empty(tmp_path: Path) -> None:
    with pytest.raises(PathNotFoundError):
        require_path("")
    with pytest.raises(PathNotFoundError):
        require_path(tmp_path / "does_not_exist.dxf")


def test_insunits_detection_and_mm_normalization() -> None:
    for inch_name in ("embed_plate_ep01.dxf", "embed_plate_ep02.dxf"):
        path = SAMPLES_DIR / inch_name
        assert parse_insunits(path) == 1
        raw_box = compute_bounding_box(parse_dxf_entities(path, normalize_to_mm=False))
        mm_box = compute_bounding_box(parse_dxf_entities(path, normalize_to_mm=True))
        assert (mm_box[2] - mm_box[0]) == pytest.approx((raw_box[2] - raw_box[0]) * 25.4)
        assert (mm_box[3] - mm_box[1]) == pytest.approx((raw_box[3] - raw_box[1]) * 25.4)

    for idx in range(3, 7):
        path = SAMPLES_DIR / f"embed_plate_ep0{idx}.dxf"
        assert parse_insunits(path) == 4
        raw_box = compute_bounding_box(parse_dxf_entities(path, normalize_to_mm=False))
        mm_box = compute_bounding_box(parse_dxf_entities(path, normalize_to_mm=True))
        assert mm_box == pytest.approx(raw_box)


def test_all_six_sample_dxfs_parse_and_export(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    out_dir = tmp_path / "nested output" / "shop pdfs"
    with caplog.at_level(logging.INFO, logger="precast_cad_tools.exporter"):
        exported = convert_dxf_batch(SAMPLES_DIR, out_dir)

    assert len(exported) == 6
    expected_stems = [f"embed_plate_ep0{i}" for i in range(1, 7)]
    assert [p.stem for p in exported] == expected_stems

    for pdf_path in exported:
        assert pdf_path.exists()
        assert pdf_path.read_bytes().startswith(b"%PDF-1.4")
        reader = PdfReader(str(pdf_path))
        assert len(reader.pages) == 1
        text = reader.pages[0].extract_text() or ""
        assert pdf_path.stem.upper() in text
        assert " mm |" in text

    assert any("Completed batch export of 6 sheet(s)." in rec.message for rec in caplog.records)


def test_case_insensitive_extension_and_no_overwrite(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    src = tmp_path / "src"
    out = tmp_path / "out"
    src.mkdir()
    sample_copy = src / "CUSTOM_PLATE.DXF"
    sample_copy.write_bytes((SAMPLES_DIR / "embed_plate_ep01.dxf").read_bytes())

    first = convert_dxf_batch(src, out)
    assert [p.name for p in first] == ["CUSTOM_PLATE.pdf"]

    with caplog.at_level(logging.WARNING, logger="precast_cad_tools.exporter"):
        second = convert_dxf_batch(src, out, config=ExportConfig(overwrite=False))
    assert second == []
    assert any("Skipping existing shop drawing" in rec.message for rec in caplog.records)


def test_load_config_from_toml(tmp_path: Path) -> None:
    cfg_file = tmp_path / "precast.toml"
    cfg_file.write_text(
        '[export]\npage_size = "tabloid"\norientation = "portrait"\ndrawn_by = "A. TESTER"\n',
        encoding="utf-8",
    )
    cfg = load_config(cfg_file)
    assert cfg.page_size == "tabloid"
    assert cfg.orientation == "portrait"
    assert cfg.drawn_by == "A. TESTER"
    assert cfg.page_dimensions() == (792.0, 1224.0)


def test_compute_bounding_box_fallback_when_empty() -> None:
    assert compute_bounding_box([]) == (0.0, 0.0, 100.0, 100.0)


def test_render_respects_custom_title_block(tmp_path: Path) -> None:
    entities = parse_dxf_entities(SAMPLES_DIR / "embed_plate_ep02.dxf")
    pdf_path = render_shop_drawing_pdf(
        "EP-02",
        entities,
        tmp_path / "ep02.pdf",
        config=ExportConfig(drawn_by="H. L.", checked_by="M. R.", firm_title="ACME PRECAST"),
    )
    text = PdfReader(str(pdf_path)).pages[0].extract_text() or ""
    assert "ACME PRECAST" in text
    assert "DRAWN BY: H. L. | CHECKED BY: M. R." in text
