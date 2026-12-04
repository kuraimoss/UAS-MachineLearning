"""Mencari letak plat pada foto utuh."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from .reader import letterbox, session, to_blob


@dataclass
class Box:
    x1: float
    y1: float
    x2: float
    y2: float
    conf: float

    @property
    def width(self) -> float:
        return self.x2 - self.x1

    @property
    def height(self) -> float:
        return self.y2 - self.y1

    @property
    def area(self) -> float:
        return max(0.0, self.width) * max(0.0, self.height)


def shared(a: Box, b: Box) -> float:
    return max(0.0, min(a.x2, b.x2) - max(a.x1, b.x1)) * max(0.0, min(a.y2, b.y2) - max(a.y1, b.y1))


def overlap(a: Box, b: Box) -> float:
    """Irisan dibagi kotak yang lebih kecil; menangkap kotak yang saling menindih."""
    return shared(a, b) / max(1e-6, min(a.area, b.area))


def same_box(a: Box, b: Box) -> bool:
    """Hampir berimpit, jadi membacanya lagi percuma. Kotak yang jauh lebih pas tidak termasuk."""
    both = shared(a, b)
    return both >= 0.6 * max(1e-6, a.area + b.area - both)


class PlateDetector:
    """Detektor utama hasil latihan project ini, dibantu satu detektor cadangan."""

    def __init__(self, main: Path | str, backup: Path | str | None = None, threads: int = 2):
        self.main = session(main, threads)
        self.backup = session(backup, threads) if backup and Path(backup).exists() else None

    def _run(self, net, image: np.ndarray, size: int, conf: float) -> list[Box]:
        canvas, scale, dx, dy = letterbox(image, size, size)
        # Detektor utama menerima ukuran bebas, jadi tepi kosongnya dipangkas.
        x_off = y_off = 0
        if net is self.main:
            h, w = image.shape[:2]
            nh, nw = round(h * scale), round(w * scale)
            ph, pw = min(size, -(-nh // 32) * 32), min(size, -(-nw // 32) * 32)
            y_off, x_off = min(dy, size - ph), min(dx, size - pw)
            canvas = canvas[y_off : y_off + ph, x_off : x_off + pw]
        out = net.run(None, {net.get_inputs()[0].name: to_blob(canvas)})[0][0].T
        out = out[out[:, 4] > conf]
        if not len(out):
            return []
        boxes = np.column_stack([out[:, 0] - out[:, 2] / 2, out[:, 1] - out[:, 3] / 2, out[:, 2], out[:, 3]])
        keep = np.array(cv2.dnn.NMSBoxes(boxes.tolist(), out[:, 4].tolist(), conf, 0.45)).flatten()
        found = []
        h, w = image.shape[:2]
        for i in keep:
            bx, by, bw, bh = boxes[i]
            x1 = (bx + x_off - dx) / scale
            y1 = (by + y_off - dy) / scale
            box = Box(max(0.0, x1), max(0.0, y1), min(w, x1 + bw / scale), min(h, y1 + bh / scale), float(out[i, 4]))
            if box.width >= 12 and box.height >= 5:
                found.append(box)
        return found

    def __call__(self, image: np.ndarray) -> list[Box]:
        """Satu kali lihat pada ukuran kecil; cukup untuk kebanyakan foto."""
        return rank(self._run(self.main, image, 640, 0.25))

    def look_again(self, image: np.ndarray, found: list[Box]) -> Iterator[list[Box]]:
        """Cari plat yang terlewat, satu tahap setiap kali diminta: detektor cadangan dulu
        karena cepat, lalu detektor utama pada ukuran yang lebih besar.
        """
        known, long_side = list(found), max(image.shape[:2])
        stages = [(self.backup, 640, 0.3)] if self.backup else []
        if long_side > 800:
            stages.append((self.main, min(1280, -(-long_side // 32) * 32), 0.25))
        for net, size, conf in stages:
            fresh = [b for b in self._run(net, image, size, conf) if not any(same_box(b, k) for k in known)]
            known += fresh
            yield rank(fresh)


def rank(boxes: list[Box]) -> list[Box]:
    return sorted(boxes, key=lambda b: b.conf * b.area**0.25, reverse=True)
