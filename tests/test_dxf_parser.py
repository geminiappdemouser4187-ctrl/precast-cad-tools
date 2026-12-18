"""Unit tests for the pathlib-based DXF parser and $INSUNITS normalization."""

from pathlib import Path

import pytest

from precast_cad_tools.dxf_parser import (
    DxfParseError,
    PathNotFoundError,
    compute_bounding_box,
    extract_insunits,
    normalize_entities_to_mm,
    parse_dxf_document,
    parse_dxf_entities,
    require_path,
)

SAMPLE_DIR = Path(__file__).resolve().parent.parent / "sample_dxfs"


def test_require_path_accepts_path_and_str(tmp_path: Path) -> None:
    sample = tmp_path / "plate.dxf"
    sample.write_text("", encoding="utf-8")
    assert require_path(sample) == sample.resolve()
    assert require_path(str(sample)) == sample.resolve()


def test_require_path_rejects_empty_and_missing(tmp_path: Path) -> None:
    with pytest.raises(PathNotFoundError):
        require_path("")
    with pytest.raises(PathNotFoundError):
        require_path(tmp_path / "does_not_exist.dxf")


def test_parse_all_sample_dxfs_normalized_to_mm() -> None:
    expected = {
        "embed_plate_ep01.dxf": (1, "in", 25.4, 304.80, 203.20),
        "embed_plate_ep02.dxf": (1, "in", 25.4, 406.40, 254.00),
        "embed_plate_ep03.dxf": (4, "mm", 1.0, 300.00, 200.00),
        "embed_plate_ep04.dxf": (4, "mm", 1.0, 250.00, 400.00),
        "embed_plate_ep05.dxf": (4, "mm", 1.0, 350.00, 150.00),
        "embed_plate_ep06.dxf": (4, "mm", 1.0, 200.00, 200.00),
    }
    dxfs = sorted(SAMPLE_DIR.glob("*.dxf"))
    assert len(dxfs) == 6
    for dxf in dxfs:
        doc = parse_dxf_document(dxf, normalize_to_mm=True)
        exp_code, exp_name, exp_factor, exp_w, exp_h = expected[dxf.name]
        assert doc.insunits == exp_code
        assert doc.unit_name == exp_name
        assert doc.scale_factor == pytest.approx(exp_factor)
        min_x, min_y, max_x, max_y = compute_bounding_box(doc.entities)
        assert (max_x - min_x) == pytest.approx(exp_w, abs=1e-2)
        assert (max_y - min_y) == pytest.approx(exp_h, abs=1e-2)


def test_parse_sample_dxf_without_normalization() -> None:
    doc = parse_dxf_document(SAMPLE_DIR / "embed_plate_ep01.dxf", normalize_to_mm=False)
    assert doc.insunits == 1
    assert doc.scale_factor == 1.0
    min_x, min_y, max_x, max_y = compute_bounding_box(doc.entities)
    assert (max_x - min_x) == pytest.approx(12.0)
    assert (max_y - min_y) == pytest.approx(8.0)


def test_extract_insunits_missing_defaults_to_zero() -> None:
    pairs = [(0, "SECTION"), (2, "HEADER"), (0, "ENDSEC")]
    assert extract_insunits(pairs) == 0


def test_normalize_entities_scales_all_types() -> None:
    raw = [
        {"type": "LINE", "layer": "0", "x1": 1.0, "y1": 2.0, "x2": 3.0, "y2": 4.0},
        {"type": "LWPOLYLINE", "layer": "0", "points": [(0.0, 0.0), (2.0, 1.0)], "closed": True},
        {"type": "CIRCLE", "layer": "0", "cx": 1.0, "cy": 1.0, "radius": 0.5},
        {"type": "TEXT", "layer": "0", "x": 1.0, "y": 2.0, "height": 0.25, "text": "A"},
    ]
    scaled, unit_name, factor = normalize_entities_to_mm(raw, 1)
    assert unit_name == "in"
    assert factor == 25.4
    assert scaled[0]["x2"] == pytest.approx(76.2)
    assert scaled[1]["points"][1] == pytest.approx((50.8, 25.4))
    assert scaled[2]["radius"] == pytest.approx(12.7)
    assert scaled[3]["height"] == pytest.approx(6.35)


def test_compute_bounding_box_empty() -> None:
    assert compute_bounding_box([]) == (0.0, 0.0, 100.0, 100.0)


def test_parse_invalid_numeric_raises(tmp_path: Path) -> None:
    bad = tmp_path / "bad.dxf"
    bad.write_text(
        "0\nSECTION\n2\nENTITIES\n0\nLINE\n8\n0\n10\nnot_a_number\n0\nENDSEC\n",
        encoding="utf-8",
    )
    with pytest.raises(DxfParseError, match="Invalid numeric value"):
        parse_dxf_entities(bad)
