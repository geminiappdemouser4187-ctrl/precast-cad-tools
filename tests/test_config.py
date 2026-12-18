"""Unit tests for configuration loading and validation."""

from pathlib import Path
import json

import pytest
import yaml

from precast_cad_tools.config import ExportConfig, PAGE_SIZES, load_config


def test_default_config() -> None:
    cfg = ExportConfig()
    assert cfg.page_size == "letter"
    assert cfg.page_dimensions == PAGE_SIZES["letter"]
    assert cfg.overwrite is True
    assert cfg.recursive is False


def test_invalid_page_size() -> None:
    with pytest.raises(ValueError, match="Unsupported page_size"):
        ExportConfig(page_size="poster")


def test_invalid_margin_and_padding() -> None:
    with pytest.raises(ValueError, match="margin"):
        ExportConfig(margin=0)
    with pytest.raises(ValueError, match="fit_padding"):
        ExportConfig(fit_padding=1.5)


def test_load_yaml_config(tmp_path: Path) -> None:
    cfg_file = tmp_path / "export.yaml"
    cfg_file.write_text(
        yaml.safe_dump({"page_size": "A3", "margin": 42.0, "drawn_by": "TEST"}),
        encoding="utf-8",
    )
    cfg = load_config(cfg_file)
    assert cfg.page_size == "a3"
    assert cfg.page_dimensions == PAGE_SIZES["a3"]
    assert cfg.margin == 42.0
    assert cfg.drawn_by == "TEST"


def test_load_json_config(tmp_path: Path) -> None:
    cfg_file = tmp_path / "export.json"
    cfg_file.write_text(json.dumps({"page_size": "tabloid", "recursive": True}), encoding="utf-8")
    cfg = load_config(cfg_file)
    assert cfg.page_size == "tabloid"
    assert cfg.recursive is True


def test_load_config_unknown_key(tmp_path: Path) -> None:
    cfg_file = tmp_path / "bad.yaml"
    cfg_file.write_text("bogus_option: 123\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Unknown configuration option"):
        load_config(cfg_file)


def test_load_config_missing_file(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        load_config(tmp_path / "missing.yaml")
