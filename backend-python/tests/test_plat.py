"""Jalankan dari backend-python: .venv/bin/python -m unittest discover -s tests"""

import json
import subprocess
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from plat import grammar  # noqa: E402
from plat.appearance import decode_expiry, plate_color  # noqa: E402
from plat.detector import Box, merge  # noqa: E402
from plat.geometry import Char, line_quad, main_line, warp  # noqa: E402
from plat.pipeline import PlateError, dedupe, open_image  # noqa: E402
from plat.reader import align_score, fuse  # noqa: E402

SAMPLES = ROOT.parent / "backend-go" / "web" / "static" / "img"


def slots(text: str, sure: float = 0.96, **doubt: dict) -> np.ndarray:
    """Tabel log-peluang seperti keluaran model; `doubt` mengatur posisi tertentu, misalnya p3={"8": .6}."""
    table = np.full((grammar.SLOTS, 37), (1 - sure) / 36)
    padded = text.ljust(grammar.SLOTS, "_")
    for i, ch in enumerate(padded):
        table[i, grammar.INDEX[ch]] = sure
    for name, choices in doubt.items():
        row = int(name[1:])
        table[row] = 1e-4
        for ch, p in choices.items():
            table[row, grammar.INDEX[ch]] = p
    return np.log(table)


def chars(text: str, size: float = 40, slope: float = 0.0, gap: float = 1.0, y: float = 100) -> list[Char]:
    out = []
    for i, ch in enumerate(text):
        probs = np.full(36, 0.001)
        probs[grammar.INDEX[ch]] = 0.95
        x = 50 + i * size * gap
        out.append(Char(x, y + slope * x, size * 0.6, size, probs))
    return out


class GrammarTest(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(grammar.parse("bk-4272 amq").formatted, "BK 4272 AMQ")
        self.assertEqual(grammar.parse("B1234").compact, "B1234")
        for bad in ("", "1234", "BK0123A", "BKA1A", "B12345A", "B1ABCD"):
            self.assertIsNone(grammar.parse(bad), bad)

    def test_letters_never_land_in_digit_positions(self):
        # Model paling yakin pada O dan I, tetapi posisinya harus angka.
        table = slots("BK4O7IAMQ", p3={"O": 0.7, "0": 0.28}, p5={"I": 0.6, "1": 0.38})
        self.assertEqual(grammar.candidates(table)[0], "BK4071AMQ")

    def test_first_digit_is_not_zero(self):
        table = slots("B0234AB", p1={"0": 0.8, "8": 0.15})
        self.assertEqual(grammar.candidates(table)[0], "B8234AB")

    def test_unknown_area_code_needs_strong_evidence(self):
        self.assertEqual(grammar.candidates(slots("8K1234AB", p0={"X": 0.55, "B": 0.4}))[0], "BK1234AB")
        self.assertEqual(grammar.candidates(slots("XX1234AB", sure=0.999))[0], "XX1234AB")


class ReaderTest(unittest.TestCase):
    def test_second_opinion_breaks_a_tie(self):
        table = slots("D1971SA", p2={"9": 0.48, "8": 0.5})[None]
        self.assertEqual(fuse([(table, 1.0)], None, 0.4, 1.0, 1.6).text, "D1871SA")
        reading = fuse([(table, 1.0)], main_line(chars("D1971SA")), 0.4, 1.0, 1.6)
        self.assertEqual(reading.text, "D1971SA")
        self.assertIn("D1871SA", [t for t, _ in reading.alternatives])
        self.assertLess(reading.char_confidence[2], reading.char_confidence[1])

    def test_confidence_drops_when_image_is_unclear(self):
        sure = fuse([(slots("AB3512XY")[None], 1.0)], None, 0.4, 1.0, 1.6)
        vague = fuse([(slots("AB3512XY", sure=0.35)[None], 1.0)], None, 0.4, 1.0, 1.6)
        self.assertGreater(sure.confidence, 0.9)
        self.assertLess(vague.confidence, 0.5)

    def test_alignment_prefers_the_matching_text(self):
        found = chars("BK1427AMQ")
        self.assertGreater(align_score(found, "BK1427AMQ"), align_score(found, "BK1427AMO"))
        self.assertGreater(align_score(found, "BK1427AMQ"), align_score(found, "BK142AMQ"))


class GeometryTest(unittest.TestCase):
    def test_expiry_row_is_not_part_of_the_number(self):
        line = main_line(chars("AG2765RBS") + chars("0622", size=16, y=150))
        self.assertEqual(len(line.chars), 9)

    def test_tilted_plate_is_straightened(self):
        line = main_line(chars("AG2765RBS", slope=0.25))
        self.assertAlmostEqual(np.degrees(line.angle), 14.0, delta=0.5)
        quad = line_quad(line)
        top = quad[1] - quad[0]
        self.assertAlmostEqual(top[1] / top[0], 0.25, delta=0.01)
        self.assertEqual(warp(np.zeros((300, 500, 3), np.uint8), quad, 200, 80).shape, (80, 200, 3))

    def test_too_few_characters(self):
        self.assertIsNone(main_line(chars("AB")))

    def test_merge_overlapping_boxes(self):
        kept = merge([Box(0, 0, 100, 30, 0.6), Box(4, 2, 98, 31, 0.9), Box(300, 0, 400, 30, 0.5)])
        self.assertEqual([b.conf for b in kept], [0.9, 0.5])


class DedupeTest(unittest.TestCase):
    def test_one_entry_per_physical_plate(self):
        def plate(text, confidence, *corners):
            return {"text": text, "confidence": confidence, "_box": Box(*corners, 0.9), "_rank": 1.0}

        kept = dedupe([
            plate("AG1069BM", 0.54, 100, 100, 200, 130),
            plate("AG1069BW", 0.60, 102, 98, 205, 131),  # plat yang sama, dilihat lebih dekat
            plate("D1971SA", 0.98, 400, 100, 500, 130),
            plate("D1971SA", 0.70, 700, 100, 800, 130),  # nomor sama di depan dan belakang
        ])
        self.assertEqual([p["text"] for p in kept], ["D1971SA", "AG1069BW"])
        self.assertTrue(all("_box" not in p and "_seen" not in p for p in kept))


class AppearanceTest(unittest.TestCase):
    def paint(self, back, front, band=None):
        image = np.full((200, 480, 3), back[::-1], np.uint8)
        for c in chars("AG2765RBS"):
            x, y, w, h = int(c.x), int(c.y), int(c.w / 2), int(c.h / 2)
            cv2.rectangle(image, (x - w, y - h), (x - w + 8, y + h), front[::-1], -1)
            cv2.rectangle(image, (x - w, y - 4), (x + w, y + 4), front[::-1], -1)
        if band:
            image[126:170] = band[::-1]
        return plate_color(image, main_line(chars("AG2765RBS")))

    def test_colors(self):
        self.assertEqual(self.paint((240, 240, 236), (25, 25, 28)), ("putih", False))
        self.assertEqual(self.paint((32, 32, 36), (230, 230, 226)), ("hitam", False))
        self.assertEqual(self.paint((240, 178, 30), (25, 25, 25)), ("kuning", False))
        self.assertEqual(self.paint((176, 30, 34), (245, 240, 236)), ("merah", False))
        self.assertEqual(self.paint((36, 134, 84), (20, 24, 20)), ("hijau", False))
        self.assertEqual(self.paint((240, 240, 236), (25, 25, 28), band=(30, 90, 190)), ("putih", True))

    def test_expiry_must_be_a_real_month_and_a_sane_year(self):
        month, year, p = decode_expiry(slots("0627")[None], 2026)
        self.assertEqual((month, year), (6, 2027))
        self.assertGreater(p, 0.6)
        self.assertLess(decode_expiry(slots("3199")[None], 2026)[2], 0.001)


class ImageTest(unittest.TestCase):
    def save(self, image: Image.Image, name: str, **options) -> str:
        path = Path(self.dir.name) / name
        image.save(path, **options)
        return str(path)

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)

    def test_phone_rotation_is_applied(self):
        exif = Image.Exif()
        exif[274] = 6  # diputar 90 derajat, kebiasaan kamera ponsel
        path = self.save(Image.new("RGB", (400, 200), "red"), "a.jpg", exif=exif)
        self.assertEqual(open_image(path).shape[:2], (400, 200))

    def test_large_photo_is_reduced(self):
        self.assertEqual(max(open_image(self.save(Image.new("RGB", (5000, 2500)), "b.jpg")).shape), 2400)

    def test_transparent_png_gets_white_background(self):
        image = open_image(self.save(Image.new("RGBA", (50, 50), (0, 0, 0, 0)), "c.png"))
        self.assertEqual(int(image.min()), 255)

    def test_bad_files(self):
        broken = Path(self.dir.name) / "d.jpg"
        broken.write_bytes(b"\xff\xd8\xff\xe0 bukan gambar")
        for path in (str(broken), "/tidak/ada.jpg", self.save(Image.new("RGB", (20, 20)), "e.gif")):
            with self.assertRaises(PlateError) as caught:
                open_image(path)
            self.assertEqual(caught.exception.code, "BAD_IMAGE")


class WorkerTest(unittest.TestCase):
    """Seluruh alur lewat protokol yang sama dengan yang dipakai server Go."""

    def test_protocol_and_real_photos(self):
        blank = Path(tempfile.gettempdir()) / "plat-uji-kosong.png"
        Image.new("RGB", (640, 480), (120, 140, 160)).save(blank)
        self.addCleanup(blank.unlink)
        jobs = [SAMPLES / "contoh-1.jpg", SAMPLES / "contoh-2.jpg", SAMPLES / "contoh-3.jpg", blank, Path("/tidak/ada.jpg")]
        lines = "".join(json.dumps({"id": str(i), "path": str(p)}) + "\n" for i, p in enumerate(jobs))
        done = subprocess.run([sys.executable, "-u", str(ROOT / "worker.py")], input=lines, capture_output=True, text=True, timeout=180)
        self.assertEqual(done.returncode, 0, done.stderr[-2000:])
        ready, *replies = [json.loads(line) for line in done.stdout.splitlines()]
        self.assertEqual(ready["event"], "ready")
        self.assertEqual([r["id"] for r in replies], ["0", "1", "2", "3", "4"])

        texts = [{p["text"] for p in r["result"]["plates"]} if r["ok"] else r["code"] for r in replies]
        self.assertEqual(texts, [{"D1971SA", "D1901TV"}, {"BH1959AG"}, {"B8288KT"}, "NO_PLATE", "BAD_IMAGE"])
        colors = [replies[i]["result"]["plates"][0]["color"] for i in range(3)]
        self.assertEqual(colors, ["kuning", "putih", "hitam"])
        for x, y in replies[1]["result"]["plates"][0]["polygon"]:
            self.assertTrue(0 <= x <= 1 and 0 <= y <= 1)


if __name__ == "__main__":
    unittest.main()
