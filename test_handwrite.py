import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageDraw, ImageChops

import handwrite
import renderer
import random


class Geometry(unittest.TestCase):
    def test_neighbor_only_uses_previous_right_edge(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "page.jpg"
            Image.new("RGB", (500, 700), "white").save(path)
            bg = dict(
                file=path,
                quad=[[110, 50], [460, 60], [470, 640], [115, 650]],
                neighbor=[[0, 50], [75, 60], [80, 660], [0, 670]],
                fraction=0.15,
            )
            renderer.EFFECTS = dict(handwrite.EFFECTS, camera=0)
            blank = Image.new("L", (400, 600))
            prev = blank.copy()
            draw = ImageDraw.Draw(prev)
            draw.rectangle((0, 100, 200, 500), fill=255)

            def shot(p):
                return renderer.photograph(blank, bg, p, random.Random(0))

            original = shot(None)
            self.assertIsNone(ImageChops.difference(original, shot(prev)).getbbox())
            draw.rectangle((360, 260, 390, 290), fill=255)
            x, y, right, bottom = ImageChops.difference(original, shot(prev)).getbbox()
            self.assertTrue(0 < x < right < 80 and 240 < y < bottom < 400)

    def test_bad_corner_order(self):
        with self.assertRaises(ValueError):
            handwrite.quad([[0, 0], [0, 100], [100, 100], [100, 0]], (100, 100))


class Workflow(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "Мои листы"
        self.run_cli("init", self.root, "--chars", "абв.")
        self.cfg = self.root / "profile.json"
        self.source = self.root / "input.txt"
        self.source.write_text(("абв " * 12 + "\n") * 45, encoding="utf8")

    def run_cli(self, *args, success=True):
        proc = subprocess.run(
            [sys.executable, "-B", "-X", "utf8", Path(__file__).with_name("handwrite.py"), *args],
            capture_output=True,
            encoding="utf8",
        )
        self.assertEqual(proc.returncode, 0 if success else 2, proc.stderr + proc.stdout)
        return json.loads(proc.stdout if success else proc.stderr)

    def fill(self):
        with Image.open(self.root / "template.png") as sheet:
            pen = ImageDraw.Draw(sheet)
            for i in range(4):
                x = 100 + 180 * i
                pen.line([(x + 55, 230), (x + 80, 162), (x + 100, 230)], 0, 6)
            sheet.save(self.root / "filled.png")

    def test_missing_blank_and_unsupported(self):
        self.assertIn(
            "filled.png", self.run_cli("check", self.cfg, self.source, success=False)["error"]
        )
        (self.root / "filled.png").write_bytes((self.root / "template.png").read_bytes())
        self.assertIn("абв", self.run_cli("check", self.cfg, self.source, success=False)["error"])
        self.fill()
        self.source.write_text("абв я!", encoding="utf8")
        self.assertIn("я", self.run_cli("check", self.cfg, self.source, success=False)["error"])

    def test_alphabet_and_multiple_sheets(self):
        self.fill()
        result = self.run_cli("init", self.root / "new", "--from-text", self.source)
        self.assertEqual(result["cells"], 3)
        cfg = json.loads(self.cfg.read_text(encoding="utf8"))
        cfg["sheets"].append(
            dict(file="filled.png", quad=[[0, 0], [2000, 0], [2000, 2828], [0, 2828]])
        )
        self.cfg.write_text(json.dumps(cfg), encoding="utf8")
        handwrite.configure(self.cfg, "абв")
        self.assertEqual(len(renderer.GLYPHS["а"]), 2)

    def test_render_and_repeat(self):
        self.fill()
        cfg = json.loads(self.cfg.read_text(encoding="utf8"))
        cfg["rows"] = 14
        cfg["backgrounds"] = []
        for i in range(4):
            path = self.root / f"{i}.jpg"
            Image.new("RGB", (800, 1000), "white").save(path)
            bg = dict(
                file=path.name,
                side="right" if i % 2 else "left",
                quad=[[110, 70], [745, 50], [750, 940], [120, 955]],
            )
            if i % 2:
                bg["neighbor"] = [[0, 70], [90, 70], [95, 950], [0, 950]]
            cfg["backgrounds"].append(bg)
        self.cfg.write_text(json.dumps(cfg), encoding="utf8")
        check = self.run_cli("check", self.cfg, self.source)
        self.assertGreaterEqual(check["pages"], 4)
        args = ("render", self.cfg, self.source)
        a, b = self.root / "a", self.root / "b"
        result = self.run_cli(*args, a, "--seed", "7")
        self.run_cli(*args, b, "--seed", "7")
        self.assertEqual(check["pages"], len(result["files"]))
        self.assertEqual(len(set(f["background"] for f in result["files"][:4])), 4)
        for i, item in enumerate(result["files"]):
            self.assertEqual(item["side"], ("left", "right")[i % 2])
            p = a / item["file"]
            self.assertEqual(p.read_bytes(), (b / p.name).read_bytes())
            with Image.open(p) as im:
                self.assertEqual(im.size, (800, 1000))
                self.assertLess(im.convert("L").getextrema()[0], 180)
        self.run_cli(*args, a, success=False)
        self.assertTrue((a / "manifest.json").exists())

    def test_paper_and_validation(self):
        self.fill()
        self.source.write_text("абв.", encoding="utf8")
        result = self.run_cli("render", self.cfg, self.source, self.root / "out")
        self.assertEqual(len(result["files"]), 1)
        cfg = json.loads(self.cfg.read_text(encoding="utf8"))
        cfg["effects"]["fatigue"] = 2
        self.cfg.write_text(json.dumps(cfg), encoding="utf8")
        self.run_cli("check", self.cfg, self.source, success=False)


if __name__ == "__main__":
    unittest.main()
