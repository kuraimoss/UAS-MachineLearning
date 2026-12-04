"""Pelurusan plat memakai posisi karakternya sendiri."""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

READER_W, READER_H = 128, 64


@dataclass
class Char:
    """Satu karakter hasil deteksi pada potongan plat (koordinat piksel)."""

    x: float
    y: float
    w: float
    h: float
    probs: np.ndarray  # 36 kelas: angka lalu huruf


@dataclass
class Line:
    """Baris nomor utama beserta arah garis dasarnya."""

    chars: list[Char]
    angle: float  # radian
    u0: float
    u1: float
    v: float
    height: float


def main_line(chars: list[Char]) -> Line | None:
    """Ambil baris nomor utama; tulisan masa berlaku yang lebih kecil dibuang."""
    if len(chars) < 3:
        return None
    heights = np.array([c.h for c in chars])
    ref = float(np.median(np.sort(heights)[::-1][:5]))
    main = [c for c in chars if c.h > 0.62 * ref]
    if len(main) < 3:
        return None

    xs, ys = np.array([c.x for c in main]), np.array([c.y for c in main])
    slope = 0.0
    if np.ptp(xs) > ref * 0.8:
        fit = np.polyfit(xs, ys, 1)
        keep = np.abs(ys - np.polyval(fit, xs)) < 0.55 * ref
        if keep.sum() >= 3:
            main = [c for c, k in zip(main, keep) if k]
            xs, ys = xs[keep], ys[keep]
            if np.ptp(xs) > ref * 0.8:
                fit = np.polyfit(xs, ys, 1)
        slope = float(np.clip(fit[0], -0.9, 0.9))

    angle = float(np.arctan(slope))
    cos, sin = np.cos(angle), np.sin(angle)
    u = np.array([c.x * cos + c.y * sin for c in main])
    v = np.array([-c.x * sin + c.y * cos for c in main])
    half = np.array([c.w for c in main]) / 2
    order = np.argsort(u)
    return Line(
        chars=[main[i] for i in order],
        angle=angle,
        u0=float((u - half).min()),
        u1=float((u + half).max()),
        v=float(np.median(v)),
        height=float(np.median([c.h for c in main])),
    )


def line_quad(line: Line, side: float = 0.5, top: float = 0.35, bottom: float = 0.7) -> np.ndarray:
    """Empat sudut plat (kiri-atas searah jarum jam); margin dalam tinggi huruf."""
    h = line.height
    u0, u1 = line.u0 - side * h, line.u1 + side * h
    v0, v1 = line.v - (0.5 + top) * h, line.v + (0.5 + bottom) * h
    cos, sin = np.cos(line.angle), np.sin(line.angle)
    corners = np.array([[u0, v0], [u1, v0], [u1, v1], [u0, v1]])
    return (corners @ np.array([[cos, sin], [-sin, cos]])).astype(np.float32)


def warp(image: np.ndarray, quad: np.ndarray, width: int = READER_W * 2, height: int = READER_H * 2) -> np.ndarray:
    """Tarik segi empat `quad` menjadi gambar tegak lurus."""
    target = np.array([[0, 0], [width, 0], [width, height], [0, height]], np.float32)
    matrix = cv2.getPerspectiveTransform(quad.astype(np.float32), target)
    return cv2.warpPerspective(image, matrix, (width, height), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)


def to_reader(image: np.ndarray) -> np.ndarray:
    """Ubah potongan BGR ke ukuran masukan model pembaca (RGB 128x64)."""
    shrink = image.shape[1] > READER_W * 1.5
    small = cv2.resize(image, (READER_W, READER_H), interpolation=cv2.INTER_AREA if shrink else cv2.INTER_LINEAR)
    return cv2.cvtColor(small, cv2.COLOR_BGR2RGB)


def boost_contrast(image: np.ndarray) -> np.ndarray:
    """Pertegas plat pudar tanpa mengubah warnanya."""
    lab = cv2.cvtColor(image, cv2.COLOR_BGR2LAB)
    lab[..., 0] = cv2.createCLAHE(clipLimit=2.5, tileGridSize=(4, 4)).apply(lab[..., 0])
    return cv2.cvtColor(lab, cv2.COLOR_LAB2BGR)
