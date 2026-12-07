"""Configuration model and TOML loader for DXF shop drawing exports."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import tomllib

PAGE_SIZES_PT: dict[str, tuple[float, float]] = {
    "letter": (612.0, 792.0),
    "tabloid": (792.0, 1224.0),
}


@dataclass(frozen=True)
class ExportConfig:
    """Settings controlling shop drawing layout and batch export behavior."""

    page_size: str = "letter"
    orientation: str = "landscape"
    margin: float = 36.0
    title_block_height: float = 64.0
    fit_padding: float = 0.88
    drawn_by: str = "H. LINDQVIST"
    checked_by: str = "M. RUIZ"
    firm_title: str = "LINDQVIST STRUCTURAL DETAILING - PRECAST SHOP DRAWING"
    overwrite: bool = True
    log_level: str = "INFO"

    def page_dimensions(self) -> tuple[float, float]:
        """Return (width, height) in PDF points for the configured sheet."""
        key = self.page_size.lower()
        if key not in PAGE_SIZES_PT:
            raise ValueError(
                f"Unsupported page_size {self.page_size!r}; "
                f"choose from {', '.join(sorted(PAGE_SIZES_PT))}"
            )
        short_side, long_side = PAGE_SIZES_PT[key]
        orient = self.orientation.lower()
        if orient == "landscape":
            return (long_side, short_side)
        if orient == "portrait":
            return (short_side, long_side)
        raise ValueError(
            f"Unsupported orientation {self.orientation!r}; choose 'landscape' or 'portrait'"
        )


def load_config(config_path: Path | None) -> ExportConfig:
    """Load ExportConfig defaults optionally overridden by a TOML file."""
    if config_path is None:
        return ExportConfig()

    resolved = Path(config_path).expanduser().resolve()
    if not resolved.is_file():
        raise FileNotFoundError(f"Config file not found: {config_path}")

    with resolved.open("rb") as handle:
        raw = tomllib.load(handle)

    section = raw.get("export", raw)
    allowed = {field_name for field_name in ExportConfig.__dataclass_fields__}
    unknown = sorted(set(section) - allowed)
    if unknown:
        raise ValueError(f"Unknown config option(s): {', '.join(unknown)}")

    return ExportConfig(**section)
