"""Precast concrete embed plate DXF-to-PDF shop drawing CLI package."""

from precast_cad_tools.config import ExportConfig, PAGE_SIZES, load_config
from precast_cad_tools.dxf_parser import (
    DxfDocument,
    DxfParseError,
    INSUNITS_TO_MM,
    PathNotFoundError,
    compute_bounding_box,
    extract_insunits,
    normalize_entities_to_mm,
    parse_dxf_document,
    parse_dxf_entities,
)
from precast_cad_tools.exporter import ExportResult, convert_dxf_batch, convert_single_dxf
from precast_cad_tools.pdf_renderer import render_shop_drawing_pdf

__all__ = [
    "DxfDocument",
    "DxfParseError",
    "ExportConfig",
    "ExportResult",
    "INSUNITS_TO_MM",
    "PAGE_SIZES",
    "PathNotFoundError",
    "compute_bounding_box",
    "convert_dxf_batch",
    "convert_single_dxf",
    "extract_insunits",
    "load_config",
    "normalize_entities_to_mm",
    "parse_dxf_document",
    "parse_dxf_entities",
    "render_shop_drawing_pdf",
]

__version__ = "0.2.0"
