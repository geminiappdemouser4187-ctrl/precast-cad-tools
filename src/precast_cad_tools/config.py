"""Configuration models and YAML/JSON loader for precast shop drawing exports."""

from __future__ import annotations

import json
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Any

import yaml

# Page dimensions in PDF points (1 inch = 72 pt), landscape orientation by default.
PAGE_SIZES: dict[str, tuple[float, float]] = {
    "letter": (792.0, 612.0),
    "tabloid": (1224.0, 792.0),
    "a4": (841.89, 595.28),
    "a3": (1190.55, 841.89),
}


@dataclass
class ExportConfig:
    """Configuration options controlling DXF-to-PDF batch export."""

    page_size: str = "letter"
    margin: float = 36.0
    title_block_height: float = 64.0
    fit_padding: float = 0.88
    firm_header: str = "LINDQVIST STRUCTURAL DETAILING - PRECAST SHOP DRAWING"
    drawn_by: str = "H. LINDQVIST"
    checked_by: str = "M. RUIZ"
    recursive: bool = False
    overwrite: bool = True
    normalize_to_mm: bool = True
    centerline_layer: str = "CENTERLINES"
    extra_metadata: dict[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.page_size = self.page_size.lower()
        if self.page_size not in PAGE_SIZES:
            valid = ", ".join(sorted(PAGE_SIZES))
            raise ValueError(
                f"Unsupported page_size {self.page_size!r}. Choose from: {valid}"
            )
        if self.margin <= 0:
            raise ValueError("margin must be positive.")
        if self.title_block_height < 0:
            raise ValueError("title_block_height cannot be negative.")
        if not (0.1 <= self.fit_padding <= 1.0):
            raise ValueError("fit_padding must be between 0.1 and 1.0.")

    @property
    def page_dimensions(self) -> tuple[float, float]:
        """Return (width, height) in PDF points for the configured page size."""
        return PAGE_SIZES[self.page_size]


def load_config(config_path: str | Path) -> ExportConfig:
    """Load an ExportConfig from a YAML or JSON file using pathlib."""
    path = Path(config_path).expanduser()
    if not path.is_file():
        raise FileNotFoundError(f"Configuration file not found: {path}")

    raw_text = path.read_text(encoding="utf-8")
    suffix = path.suffix.lower()
    if suffix in (".yaml", ".yml"):
        data: Any = yaml.safe_load(raw_text) or {}
    elif suffix == ".json":
        data = json.loads(raw_text)
    else:
        raise ValueError(
            f"Unsupported config format {path.suffix!r}. Use .yaml, .yml, or .json."
        )

    if not isinstance(data, dict):
        raise ValueError(f"Configuration root in {path} must be a mapping/object.")

    allowed = {f.name for f in fields(ExportConfig)}
    unknown = sorted(set(data) - allowed)
    if unknown:
        raise ValueError(f"Unknown configuration option(s): {', '.join(unknown)}")

    return ExportConfig(**data)
