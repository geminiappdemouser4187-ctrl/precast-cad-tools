import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from export_embed_dxfs import compute_bounding_box, parse_dxf_entities

HERE = Path(__file__).resolve().parent
FIXTURES = HERE / "fixtures"


class DrawingTests(unittest.TestCase):
    def test_bounds_include_circle_radius_and_line_endpoints(self):
        entities = [
            {"type": "CIRCLE", "cx": 3, "cy": 2, "radius": 5},
            {"type": "LINE", "x1": 0, "y1": 1, "x2": 15, "y2": 9},
        ]
        self.assertEqual(compute_bounding_box(entities), (-2, -3, 15, 9))

    def test_parser_retains_supported_geometry(self):
        entities = parse_dxf_entities(FIXTURES / "embed_plate_ep01.dxf")
        self.assertEqual({e["type"] for e in entities}, {"LINE", "CIRCLE", "LWPOLYLINE", "TEXT"})

    def test_inch_and_mm_scale_every_geometric_field(self):
        sample = (FIXTURES / "embed_plate_ep01.dxf").read_text()
        inch = parse_dxf_entities(FIXTURES / "embed_plate_ep01.dxf")
        lines = sample.splitlines()
        lines[lines.index("$INSUNITS") + 2] = "4"
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "metric.dxf"
            path.write_text("\n".join(lines))
            metric = parse_dxf_entities(path)
        for scaled, raw in zip(inch, metric, strict=True):
            for key, value in raw.items():
                if key == "points":
                    for (x, y), (sx, sy) in zip(value, scaled[key], strict=True):
                        self.assertAlmostEqual(sx, x * 25.4)
                        self.assertAlmostEqual(sy, y * 25.4)
                elif isinstance(value, float):
                    self.assertAlmostEqual(scaled[key], value * 25.4)
                else:
                    self.assertEqual(scaled[key], value)

    def test_unresolved_units_fail(self):
        lines = (FIXTURES / "embed_plate_ep01.dxf").read_text().splitlines()
        index = lines.index("$INSUNITS")
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "unknown.dxf"
            for variable, code, value in [("$INSUNITS", "70", "0"), ("$OTHER", "70", "1"),
                                          ("$INSUNITS", "70", "abc"), ("$INSUNITS", "40", "1")]:
                with self.subTest(variable=variable, code=code, value=value):
                    lines[index:index + 3] = [variable, code, value]
                    path.write_text("\n".join(lines))
                    with self.assertRaisesRegex(ValueError, "INSUNITS"):
                        parse_dxf_entities(path)


class CommandTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)
        self.out = self.work / "shop drawings"

    def run_cli(self, *args):
        return subprocess.run(
            [sys.executable, str(HERE.parent / "export_embed_dxfs.py"), *map(str, args)],
            cwd=self.work, capture_output=True, text=True, check=False,
        )

    def test_all_six_pdfs_match_mm_reference(self):
        result = self.run_cli("--source", FIXTURES, "--output", self.out)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("6 sheets", result.stdout)
        self.assertIn("INFO Exported", result.stderr)
        extents_mm = ["304.80 x 203.20", "406.40 x 254.00", "300.00 x 200.00",
                      "250.00 x 400.00", "350.00 x 150.00", "200.00 x 200.00"]
        for index, extent in enumerate(extents_mm, 1):
            pdf = self.out / f"embed_plate_ep{index:02}.pdf"
            self.assertIn(f"EXTENTS: {extent} mm".encode(), pdf.read_bytes())
        actual = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in self.out.iterdir()}
        self.assertEqual(actual, json.loads((HERE / "expected.json").read_text()))

    def test_config_relative_paths_uppercase_extension_and_flag_override(self):
        folder = self.work / "configuration"
        source = folder / "input details"
        source.mkdir(parents=True)
        shutil.copyfile(FIXTURES / "embed_plate_ep01.dxf", source / "EP 01.DXF")
        config = folder / "settings.toml"
        config.write_text('source="input details"\noutput="unused"\nlog_level="WARNING"')
        result = self.run_cli("--config", config, "--output", self.out)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        self.assertTrue((self.out / "EP 01.pdf").is_file())
        self.assertFalse((folder / "unused").exists())

    def test_invalid_drawing_preserves_existing_sheet(self):
        (self.work / "bad.dxf").write_text("invalid")
        self.out.mkdir()
        target = self.out / "bad.pdf"
        target.write_bytes(b"existing")
        result = self.run_cli("--source", self.work, "--output", self.out)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("bad.dxf", result.stderr)
        self.assertEqual(target.read_bytes(), b"existing")

    def test_missing_source_and_invalid_configuration(self):
        config = self.work / "config.toml"
        config.write_text('soruce="inputs"')
        for args, message in [
            (["--source", "missing"], "missing"),
            (["--config", config], "Unknown configuration keys"),
            (["--log-level", "LOUD"], "Invalid log level"),
        ]:
            with self.subTest(args=args):
                result = self.run_cli(*args)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(message, result.stderr)
