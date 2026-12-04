"""Alur lengkap: buka foto, cari plat, luruskan, baca, lalu tentukan jenisnya."""

from __future__ import annotations

import base64
import time
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageOps

from . import grammar
from .appearance import plate_color, read_expiry
from .detector import Box, PlateDetector, overlap
from .geometry import line_quad, warp
from .reader import PlateReader, Reading, SlotReader

Image.MAX_IMAGE_PIXELS = 80_000_000  # menolak berkas kecil yang membengkak saat dibuka
MAX_SIDE = 2400
MAX_PLATES = 4
DOUBTFUL = 0.75  # di bawah ini foto diperiksa lebih teliti
UNREADABLE = 0.12  # di bawah ini bacaannya lebih menyesatkan daripada membantu
SECONDARY = 0.5  # plat tambahan hanya ditampilkan kalau cukup meyakinkan
MODEL_DIR = Path(__file__).resolve().parent.parent / "model"


class PlateError(Exception):
    """Foto terproses tetapi tidak menghasilkan plat yang bisa dipakai."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def open_image(path: str) -> np.ndarray:
    """Buka foto sebagai BGR dengan arah yang benar (EXIF) dan ukuran wajar."""
    try:
        with Image.open(path, formats=("JPEG", "PNG", "WEBP", "MPO")) as img:
            img.draft("RGB", (MAX_SIDE, MAX_SIDE))
            img = ImageOps.exif_transpose(img)
            if img.mode in ("RGBA", "LA", "P"):
                img = img.convert("RGBA")
                flat = Image.new("RGB", img.size, (255, 255, 255))
                flat.paste(img, mask=img.getchannel("A"))
                img = flat
            else:
                img = img.convert("RGB")
            if max(img.size) > MAX_SIDE:
                img.thumbnail((MAX_SIDE, MAX_SIDE), Image.Resampling.LANCZOS)
            return cv2.cvtColor(np.asarray(img), cv2.COLOR_RGB2BGR)
    except Image.DecompressionBombError as err:
        raise PlateError("IMAGE_TOO_BIG", "Ukuran foto terlalu besar") from err
    except Exception as err:
        raise PlateError("BAD_IMAGE", "Gambar tidak ditemukan atau tidak bisa dibaca") from err


def crop_box(image: np.ndarray, box: Box, pad: float = 0.1) -> tuple[np.ndarray, int, int]:
    """Potong plat dengan sedikit ruang di sekelilingnya."""
    h, w = image.shape[:2]
    px, py = box.width * pad, box.height * (pad + 0.08)
    x1, y1 = max(0, int(box.x1 - px)), max(0, int(box.y1 - py))
    x2, y2 = min(w, int(box.x2 + px + 1)), min(h, int(box.y2 + py + 1))
    return image[y1:y2, x1:x2], x1, y1


class Engine:
    def __init__(self, model_dir: Path = MODEL_DIR, threads: int = 2):
        cv2.setNumThreads(threads)
        self.detector = PlateDetector(model_dir / "detektor_plat.onnx", model_dir / "detektor_cadangan.onnx", threads)
        self.reader = PlateReader(
            model_dir / "detektor_karakter.onnx",
            [(model_dir / "pembaca_indonesia.onnx", 0.65), (model_dir / "pembaca_global.onnx", 0.35)],
            threads,
        )
        self.expiry = SlotReader(model_dir / "pembaca_masa.onnx", threads)

    def warm_up(self) -> None:
        """Panggilan pertama ONNX Runtime selalu lebih lambat; lakukan sebelum ada pengguna."""
        blank = np.full((480, 640, 3), 120, np.uint8)
        self.detector(blank)
        self.reader.read(blank[:64, :200])

    def analyze(self, path: str) -> dict:
        clock = time.perf_counter()
        marks: dict[str, int] = {}

        def lap(name: str) -> None:
            nonlocal clock
            now = time.perf_counter()
            marks[name] = marks.get(name, 0) + round((now - clock) * 1000)
            clock = now

        image = open_image(path)
        height, width = image.shape[:2]
        lap("decode")
        boxes = self.detector(image)
        lap("detect")
        plates = self._read_boxes(image, boxes)
        lap("read")

        if not plates or max(p["confidence"] for p in plates) < DOUBTFUL:
            closer = self.detector.look_closer(image, boxes)
            lap("detect")
            fresh = [b for b in closer if all(b is not old for old in boxes)]
            plates += self._read_boxes(image, fresh)
            if not plates:
                whole = self._read_whole(image)  # foto yang sudah berupa potongan plat
                plates = [whole] if whole else []
            boxes = closer
            lap("read")

        plates = [p for p in plates if p["confidence"] >= UNREADABLE]
        if not plates:
            if boxes:
                raise PlateError("UNREADABLE", "Tulisan pada plat belum terbaca")
            raise PlateError("NO_PLATE", "Plat tidak terdeteksi")
        plates = dedupe(plates)
        plates.sort(key=lambda p: p.pop("_rank"), reverse=True)
        plates = plates[:1] + [p for p in plates[1:MAX_PLATES] if p["confidence"] >= SECONDARY]
        return {"image": {"width": width, "height": height}, "plates": plates, "timings_ms": marks}

    def _read_boxes(self, image: np.ndarray, boxes: list[Box]) -> list[dict]:
        return [self._read_box(image, b) for b in boxes[:MAX_PLATES]]

    def _read_box(self, image: np.ndarray, box: Box) -> dict:
        crop, ox, oy = crop_box(image, box)
        return self._describe(image, ox, oy, box, self.reader.read(crop))

    def _read_whole(self, image: np.ndarray) -> dict | None:
        h, w = image.shape[:2]
        if not 1.5 <= w / h <= 7:
            return None
        reading = self.reader.read(image)
        if reading.line is None or reading.confidence < 0.35:
            return None
        return self._describe(image, 0, 0, Box(0, 0, w, h, reading.confidence), reading)

    def _describe(self, image: np.ndarray, ox: int, oy: int, box: Box, reading: Reading) -> dict:
        h, w = image.shape[:2]
        crop = reading.image
        plate = grammar.parse(reading.text)
        color, electric, expiry = "putih", False, None
        if reading.line is not None:
            quad = line_quad(reading.line, 0.4, 0.3, 0.62)
            color, electric = plate_color(crop, reading.line)
            expiry = read_expiry(crop, reading.line, self.expiry)
            ratio = np.linalg.norm(quad[1] - quad[0]) / max(1e-3, np.linalg.norm(quad[3] - quad[0]))
            straight = warp(crop, quad, 480, int(np.clip(480 / ratio, 90, 260)))
        else:
            color = ""
            quad = np.float32([[0, 0], [crop.shape[1], 0], [crop.shape[1], crop.shape[0]], [0, crop.shape[0]]])
            straight = cv2.resize(crop, (480, int(np.clip(480 * crop.shape[0] / crop.shape[1], 90, 260))), interpolation=cv2.INTER_CUBIC)
        corners = quad if reading.back is None else cv2.transform(quad[None], reading.back)[0]
        jpeg = cv2.imencode(".jpg", straight, [cv2.IMWRITE_JPEG_QUALITY, 82])[1]
        return {
            "text": plate.compact,
            "prefix": plate.prefix,
            "number": plate.number,
            "suffix": plate.suffix,
            "confidence": round(calibrate(reading.confidence), 4),
            "detection_confidence": round(box.conf, 4),
            "characters": [{"char": c, "confidence": p} for c, p in zip(plate.compact, reading.char_confidence)],
            "alternatives": [t for t, _ in reading.alternatives],
            "polygon": [[round(float(x + ox) / w, 5), round(float(y + oy) / h, 5)] for x, y in corners],
            "color": color,
            "electric": electric,
            "valid_until": expiry,
            "crop": base64.b64encode(jpeg.tobytes()).decode("ascii"),
            "_box": box,
            "_rank": (reading.confidence + 0.15) * box.conf * max(box.area, 1.0) ** 0.25,
        }


# Skor mentah dan peluang benar yang terukur pada 1.037 potongan plat
# (tools/evaluate.py pantau dan potongan), supaya angka keyakinan bisa dibaca apa adanya.
_SCORE = (0.0, 0.1, 0.2, 0.4, 0.6, 0.78, 0.92, 1.0)
_CHANCE = (0.0, 0.1, 0.32, 0.59, 0.8, 0.925, 0.977, 0.995)


def calibrate(score: float) -> float:
    """Ubah skor mentah menjadi peluang seluruh nomor terbaca benar."""
    return float(np.interp(score, _SCORE, _CHANCE))


def dedupe(plates: list[dict]) -> list[dict]:
    """Satu plat bisa terdeteksi dua kali; simpan bacaan yang paling meyakinkan."""
    kept: list[dict] = []
    for plate in sorted(plates, key=lambda p: p["confidence"], reverse=True):
        box = plate.pop("_box")
        if all(plate["text"] != k["text"] and overlap(box, k["_seen"]) < 0.4 for k in kept):
            kept.append({**plate, "_seen": box})
    for plate in kept:
        del plate["_seen"]
    return kept
