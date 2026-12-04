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
from plat.appearance import decode_expiry, expiry_dates, expiry_scores, plate_color, read_expiry  # noqa: E402
from plat.detector import Box, PlateDetector  # noqa: E402
from plat.geometry import Char, line_quad, main_line, warp  # noqa: E402
from plat.pipeline import Found, PlateError, dedupe, open_image  # noqa: E402
from plat.reader import Aligner, PlateReader, Reading, fuse, reframe  # noqa: E402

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


def fused(table: np.ndarray, line=None) -> Reading:
    return fuse([(table[None], 1.0)], line, PlateReader.CHAR_WEIGHT, PlateReader.PRIOR_WEIGHT, PlateReader.TEMPERATURE)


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

    def test_lookalikes_follow_the_same_rules(self):
        table = slots("BK1427AMQ", sure=0.98, p2={"1": 0.6, "0": 0.39}, p4={"2": 0.6, "Z": 0.35}, p8={"Q": 0.5, "O": 0.49})
        found = grammar.lookalikes(table, "BK1427AMQ")
        self.assertEqual(found[0], "BK1427AMO")
        self.assertTrue(all(grammar.parse(t) and grammar.parse(t).known_area for t in found))

    def test_unknown_area_code_needs_strong_evidence(self):
        self.assertEqual(grammar.candidates(slots("8K1234AB", p0={"X": 0.55, "B": 0.4}))[0], "BK1234AB")
        self.assertEqual(grammar.candidates(slots("XX1234AB", sure=0.999))[0], "XX1234AB")


class ReaderTest(unittest.TestCase):
    def test_second_opinion_breaks_a_tie(self):
        table = slots("D1971SA", p2={"9": 0.48, "8": 0.5})
        self.assertEqual(fused(table).text, "D1871SA")
        reading = fused(table, main_line(chars("D1971SA")))
        self.assertEqual(reading.text, "D1971SA")
        self.assertIn("D1871SA", [t for t, _ in reading.alternatives])
        self.assertLess(reading.char_confidence[2], reading.char_confidence[1])

    def test_confidence_drops_when_image_is_unclear(self):
        sure = fused(slots("AB3512XY"))
        vague = fused(slots("AB3512XY", sure=0.35))
        self.assertGreater(sure.confidence, 0.9)
        self.assertLess(vague.confidence, 0.5)

    def test_alignment_prefers_the_matching_text(self):
        match = Aligner(chars("BK1427AMQ"))
        self.assertGreater(match("BK1427AMQ"), match("BK1427AMO"))
        self.assertGreater(match("BK1427AMQ"), match("BK142AMQ"))

    def test_close_call_is_not_reported_as_certain(self):
        reading = fused(slots("D1871SA", sure=0.99, p2={"8": 0.51, "9": 0.48}))
        self.assertLess(reading.confidence, 0.6)
        self.assertEqual(reading.alternatives[0][0], "D1971SA")
        self.assertLess(reading.char_confidence[2], 0.6)
        self.assertGreater(reading.char_confidence[1], 0.9)


class ThriftTest(unittest.TestCase):
    """Model yang berat dan pembacaan ulang hanya dipakai kalau memang perlu."""

    def reader(self, *own: np.ndarray, world: np.ndarray | None = None) -> PlateReader:
        r, self.asked = PlateReader.__new__(PlateReader), {"own": 0, "world": 0}
        answers = iter(own)

        def ask(name, answer):
            self.asked[name] += 1
            return answer[None]

        r.chars = lambda image: []
        r.own = lambda crops: ask("own", next(answers))
        r.world = lambda crops: ask("world", world)
        return r

    image = np.full((60, 180, 3), 200, np.uint8)

    def test_clear_plate_is_read_once_by_the_small_model(self):
        reading = self.reader(slots("AG2765RBS", sure=0.999)).read(self.image)
        self.assertEqual((reading.text, self.asked), ("AG2765RBS", {"own": 1, "world": 0}))

    def test_unsure_plate_gets_a_second_opinion(self):
        unsure = slots("D1871SA", sure=0.97, p2={"8": 0.5, "9": 0.47})
        reading = self.reader(unsure, world=slots("D1971SA", sure=0.97)).read(self.image)
        self.assertEqual((reading.text, self.asked), ("D1971SA", {"own": 1, "world": 1}))

    def test_doubtful_plate_is_read_again_by_the_small_model_only(self):
        blurry, views = slots("B8288KT", sure=0.3), len(PlateReader.VIEWS)
        reading = self.reader(blurry, *[slots("B8238KT")] * views, world=blurry).read(self.image)
        self.assertEqual((reading.text, self.asked), ("B8238KT", {"own": 1 + views, "world": 1}))

    def test_corners_can_be_traced_back_from_any_view(self):
        dot = np.zeros((60, 180, 3), np.uint8)
        cv2.circle(dot, (140, 18), 3, (255, 255, 255), -1)
        for degrees, stretch in PlateReader.VIEWS:
            moved, back = reframe(dot, degrees, stretch)
            y, x = np.unravel_index(cv2.GaussianBlur(moved[..., 0], (9, 9), 0).argmax(), moved.shape[:2])
            np.testing.assert_allclose(cv2.transform(np.float32([[[x, y]]]), back)[0, 0], (140, 18), atol=2)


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



class SearchTest(unittest.TestCase):
    def detector(self, answers: dict) -> PlateDetector:
        d, self.asked = PlateDetector.__new__(PlateDetector), []
        d.main, d.backup = "utama", "cadangan"

        def run(net, image, size, conf):
            self.asked.append((net, size))
            return answers.get(net, [])

        d._run = run
        return d

    def test_each_stage_runs_only_when_asked(self):
        photo = np.zeros((900, 1200, 3), np.uint8)
        known, copy = Box(0, 0, 100, 30, 0.6), Box(4, 2, 98, 31, 0.9)
        small, tighter = Box(300, 0, 400, 30, 0.5), Box(14, 4, 86, 26, 0.5)
        search = self.detector({"cadangan": [copy, small], "utama": [Box(305, 2, 398, 30, 0.8), tighter]}).look_again(photo, [known])
        self.assertEqual(self.asked, [])
        self.assertEqual(next(search), [small], "plat yang sudah dikenal tidak dibaca dua kali")
        self.assertEqual(self.asked, [("cadangan", 640)])
        self.assertEqual(next(search), [tighter], "kotak yang jauh lebih pas layak dibaca lagi")
        self.assertEqual(self.asked, [("cadangan", 640), ("utama", 1216)])
        self.assertIsNone(next(search, None))

    def test_small_photo_is_not_enlarged(self):
        list(self.detector({}).look_again(np.zeros((480, 640, 3), np.uint8), []))
        self.assertEqual(self.asked, [("cadangan", 640)])


class DedupeTest(unittest.TestCase):
    def test_one_entry_per_physical_plate(self):
        def found(text, confidence, *corners):
            return Found(Box(*corners, 0.9), 0, 0, Reading(text, confidence, []))

        kept = dedupe([
            found("AG1069BM", 0.54, 100, 100, 200, 130),
            found("AG1069BW", 0.60, 102, 98, 205, 131),  # plat yang sama, dilihat lebih dekat
            found("D1971SA", 0.98, 400, 100, 500, 130),
            found("D1971SA", 0.70, 700, 100, 800, 130),  # nomor sama di depan dan belakang
        ])
        self.assertEqual([f.reading.text for f in kept], ["D1971SA", "AG1069BW"])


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

    def expiry(self, *tables: np.ndarray) -> tuple:
        dates = expiry_dates(2026)
        return decode_expiry(expiry_scores(np.stack(tables), dates), dates)

    def test_expiry_must_be_a_real_month_and_a_sane_year(self):
        month, year, share, peak = self.expiry(slots("0627"))
        self.assertEqual((month, year), (6, 2027))
        self.assertGreater(min(share, peak), 0.6)
        self.assertLess(self.expiry(slots("3199"))[3], 0.001)

    def test_expiry_needs_a_clear_winner(self):
        line, image = main_line(chars("AG2765RBS")), np.full((200, 480, 3), 200, np.uint8)
        clear, torn, empty = slots("1129"), slots("1129", p3={"9": 0.5, "7": 0.49}), slots("", sure=0.99)

        def read(own, world):
            return read_expiry(image, line, lambda c: np.stack([own] * len(c)), lambda c: np.stack([world] * len(c)), date(2026, 12, 4))

        self.assertEqual(read(clear, clear), {"month": 11, "year": 2029})
        self.assertIsNone(read(torn, torn))
        self.assertIsNone(read(empty, empty))
        self.assertIsNone(read(clear, empty), "model kedua tidak melihat tanggal apa pun di sana")

    def test_small_print_needs_fuller_agreement(self):
        image, likely = np.full((200, 480, 3), 200, np.uint8), slots("1129", sure=0.99, p3={"9": 0.82, "7": 0.17})

        def read(size, table):
            line = main_line(chars("AG2765RBS", size=size, gap=0.8))
            return read_expiry(image, line, lambda c: np.stack([table] * len(c)), lambda c: np.stack([table] * len(c)), date(2026, 12, 4))

        self.assertEqual(read(40, likely), {"month": 11, "year": 2029})
        self.assertIsNone(read(20, likely))
        self.assertEqual(read(20, slots("1129", sure=0.99)), {"month": 11, "year": 2029})
        self.assertIsNone(read(12, slots("1129", sure=0.99)), "terlalu kecil untuk dipercaya")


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
        for size, want in (((5000, 2500), (1200, 2400)), ((3001, 4001), (2400, 1800)), ((2300, 900), (900, 2300))):
            for kind in ("jpg", "png"):
                self.assertEqual(open_image(self.save(Image.new("RGB", size), f"b.{kind}")).shape[:2], want)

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
