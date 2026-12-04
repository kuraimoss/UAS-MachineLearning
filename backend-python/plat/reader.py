"""Pembaca teks plat: beberapa model ringan yang saling memeriksa.

- CharDetector  menunjuk letak tiap huruf/angka. Hasilnya dipakai untuk
  meluruskan plat dan sebagai pendapat kedua.
- SlotReader    membaca seluruh plat sekaligus dari beberapa versi potongan.

Semua pendapat dijumlahkan sebagai log-peluang untuk tiap kandidat bacaan yang
patuh pada tata nomor plat Indonesia, lalu diambil yang skornya tertinggi.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np
import onnxruntime as ort

from . import grammar
from .geometry import Char, Line, boost_contrast, line_quad, main_line, to_reader, warp

_FLOOR = 0.004


def session(path: Path | str, threads: int = 2) -> ort.InferenceSession:
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = threads
    opts.inter_op_num_threads = 1
    opts.log_severity_level = 3
    opts.add_session_config_entry("session.intra_op.allow_spinning", "0")
    return ort.InferenceSession(str(path), opts, providers=["CPUExecutionProvider"])


def letterbox(image: np.ndarray, size: int) -> tuple[np.ndarray, float, int, int]:
    """Muat gambar ke bujur sangkar `size` tanpa mengubah perbandingannya."""
    h, w = image.shape[:2]
    scale = min(size / h, size / w)
    nw, nh = max(1, round(w * scale)), max(1, round(h * scale))
    interp = cv2.INTER_AREA if scale < 1 else cv2.INTER_LINEAR
    canvas = np.full((size, size, 3), 114, np.uint8)
    dx, dy = (size - nw) // 2, (size - nh) // 2
    canvas[dy : dy + nh, dx : dx + nw] = cv2.resize(image, (nw, nh), interpolation=interp)
    return canvas, scale, dx, dy


def to_blob(image: np.ndarray) -> np.ndarray:
    return cv2.cvtColor(image, cv2.COLOR_BGR2RGB).transpose(2, 0, 1)[None].astype(np.float32) / 255.0


class CharDetector:
    """YOLO11n yang menandai tiap karakter pada potongan plat."""

    def __init__(self, path: Path | str, threads: int = 2, conf: float = 0.15, iou: float = 0.5):
        self.net = session(path, threads)
        self.name = self.net.get_inputs()[0].name
        self.conf, self.iou = conf, iou

    def __call__(self, image: np.ndarray) -> list[Char]:
        canvas, scale, dx, dy = letterbox(image, 640)
        out = self.net.run(None, {self.name: to_blob(canvas)})[0][0].T
        best = out[:, 4:].max(1)
        out, best = out[best > self.conf], best[best > self.conf]
        if not len(out):
            return []
        boxes = np.column_stack([out[:, 0] - out[:, 2] / 2, out[:, 1] - out[:, 3] / 2, out[:, 2], out[:, 3]])
        keep = np.array(cv2.dnn.NMSBoxes(boxes.tolist(), best.tolist(), self.conf, self.iou)).flatten()
        return [
            Char((o[0] - dx) / scale, (o[1] - dy) / scale, o[2] / scale, o[3] / scale, o[4:40].copy())
            for o in out[keep]
        ]


class SlotReader:
    """Transformer kecil yang membaca seluruh plat sekaligus (maks. 10 karakter)."""

    def __init__(self, path: Path | str, threads: int = 2):
        self.net = session(path, threads)
        self.name = self.net.get_inputs()[0].name
        self.out = self.net.get_outputs()[0].name

    def __call__(self, crops: list[np.ndarray]) -> np.ndarray:
        batch = np.stack([to_reader(c) for c in crops]).astype(np.uint8)
        probs = self.net.run([self.out], {self.name: batch})[0]
        return np.log(np.clip(probs, 1e-5, 1.0))


def align_score(chars: list[Char], text: str, miss: float = -2.2, extra: float = -2.5) -> float:
    """Cocokkan karakter terdeteksi dengan `text` (Needleman-Wunsch)."""
    idx = [grammar.INDEX[c] for c in text]
    row = np.arange(len(text) + 1) * miss
    for ch in chars:
        logp = np.log(np.clip(ch.probs, _FLOOR, 1.0))
        skip = extra * min(1.0, float(ch.probs.max()) * 1.5)
        new = np.empty_like(row)
        new[0] = row[0] + skip
        for j, k in enumerate(idx, 1):
            new[j] = max(row[j - 1] + logp[k], row[j] + skip, new[j - 1] + miss)
        row = new
    return float(row[-1])


def chars_as_slots(chars: list[Char]) -> np.ndarray:
    """Ubah deteksi karakter menjadi tabel posisi x kelas agar bisa dicari kandidatnya."""
    table = np.full((grammar.SLOTS, 37), np.log(_FLOOR))
    for i, ch in enumerate(chars[: grammar.SLOTS]):
        table[i, :36] = np.log(np.clip(ch.probs, _FLOOR, 1.0))
    table[len(chars) :, grammar.PAD] = 0.0
    return table


@dataclass
class Reading:
    text: str
    confidence: float
    char_confidence: list[float]
    alternatives: list[tuple[str, float]] = field(default_factory=list)
    line: Line | None = None
    image: np.ndarray | None = None  # potongan yang dibaca, mungkin sudah diputar
    back: np.ndarray | None = None  # matriks untuk kembali ke potongan semula


def crop_variants(image: np.ndarray, line: Line | None) -> list[np.ndarray]:
    """Beberapa versi potongan; kesalahan tiap versi berbeda sehingga saling menutupi.

    Versi lebar menolong ketika satu huruf di tepi luput dari detektor karakter.
    """
    if line is None:
        return [image, boost_contrast(image)]
    return [image, warp(image, line_quad(line)), warp(image, line_quad(line, 1.25, 0.4, 0.75))]


def rotate(image: np.ndarray, degrees: float) -> tuple[np.ndarray, np.ndarray]:
    """Putar tanpa memotong sudutnya; kembalikan juga matriks kebalikannya."""
    h, w = image.shape[:2]
    matrix = cv2.getRotationMatrix2D((w / 2, h / 2), degrees, 1.0)
    cos, sin = abs(matrix[0, 0]), abs(matrix[0, 1])
    nw, nh = int(h * sin + w * cos), int(h * cos + w * sin)
    matrix[:, 2] += (nw - w) / 2, (nh - h) / 2
    turned = cv2.warpAffine(image, matrix, (nw, nh), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    return turned, cv2.invertAffineTransform(matrix)


class PlateReader:
    """Gabungan semua pembaca. Bobotnya disetel pada data pantau (tools/evaluate.py)."""

    CHAR_WEIGHT = 0.35
    PRIOR_WEIGHT = 1.0
    # Skor diubah menjadi peluang dengan suhu ini.
    TEMPERATURE = 1.6
    # Bacaan yang meragukan dibaca lagi dari sudut lain, lalu diambil suara terbanyak.
    DOUBTFUL = 0.35
    ANGLES = ((-9, 9), (-25, 25))

    def __init__(self, chars: Path | str, slots: list[tuple[Path | str, float]], threads: int = 2):
        self.chars = CharDetector(chars, threads)
        self.slots = [(SlotReader(path, threads), weight) for path, weight in slots]

    def read(self, image: np.ndarray) -> Reading:
        seen = [self._read(image, None)]
        best = seen[0]
        for angles in self.ANGLES:
            if best.confidence >= (self.DOUBTFUL if len(seen) == 1 else 0.15):
                break
            seen += [self._read(*rotate(image, degrees)) for degrees in angles]
            best = vote(seen)
        return best

    def _read(self, image: np.ndarray, back: np.ndarray | None) -> Reading:
        line = main_line(self.chars(image))
        variants = crop_variants(image, line)
        tables = [(slot(variants), weight) for slot, weight in self.slots]
        reading = fuse(tables, line, self.CHAR_WEIGHT, self.PRIOR_WEIGHT, self.TEMPERATURE)
        reading.image, reading.back = image, back
        return reading


def vote(readings: list[Reading]) -> Reading:
    """Bacaan dengan jumlah keyakinan terbesar; yang seri dimenangkan oleh yang paling awal."""
    total: dict[str, float] = {}
    for r in readings:
        total[r.text] = total.get(r.text, 0.0) + r.confidence
    winner = max(total, key=total.get)
    return max((r for r in readings if r.text == winner), key=lambda r: r.confidence)


def fuse(
    tables: list[tuple[np.ndarray, float]],
    line: Line | None,
    char_weight: float,
    prior_weight: float,
    temperature: float,
) -> Reading:
    """Pilih bacaan terbaik dari semua pendapat.

    `tables` berisi pasangan (log-peluang [versi, posisi, kelas], bobot).
    """
    mixed = sum(weight * table.mean(0) for table, weight in tables)
    pool = set(grammar.candidates(mixed)[:16])
    for table, _ in tables:
        for single in table:
            pool.update(grammar.candidates(single)[:3])
    if line is not None:
        pool.update(grammar.candidates(chars_as_slots(line.chars))[:6])

    scored = []
    for text in pool:
        score = grammar.slot_score(mixed, text) + prior_weight * grammar.prior(text)
        if line is not None:
            score += char_weight * align_score(line.chars, text)
        scored.append((score, text))
    scored.sort(reverse=True)
    scores = np.array([s for s, _ in scored[:24]])
    weights = np.exp((scores - scores[0]) / temperature)
    weights /= weights.sum()
    ranked = [(text, float(p)) for (_, text), p in zip(scored, weights)]
    best = ranked[0][0]

    # Keyakinan tiap karakter: jumlah peluang semua kandidat yang sepakat di posisi itu.
    per_char = []
    for i, ch in enumerate(best):
        agree = sum(p for text, p in ranked if len(text) == len(best) and text[i] == ch)
        per_char.append(round(min(1.0, agree), 4))
    # Kualitas mutlak: seberapa yakin model terhadap tiap posisi, bukan hanya
    # dibandingkan kandidat lain. Foto buram bisa unggul tipis tetapi tetap meragukan.
    strength = float(np.exp(grammar.slot_score(mixed, best) / max(1, len(best))))
    return Reading(
        text=best,
        confidence=ranked[0][1] * strength,
        char_confidence=per_char,
        alternatives=[(t, round(p, 4)) for t, p in ranked[1:4] if p > 0.04],
        line=line,
    )
