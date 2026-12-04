"""Warna plat dan masa berlaku yang tercetak di bawah nomornya."""

from __future__ import annotations

from datetime import date

import cv2
import numpy as np

from .geometry import Line, line_quad, warp
from .grammar import PAD


def plate_color(image: np.ndarray, line: Line) -> tuple[str, bool]:
    """Kembalikan (warna, listrik). Warna: putih, hitam, kuning, merah, hijau."""
    # Baris nomor saja, sehingga bodi kendaraan di sekitarnya tidak ikut dihitung.
    strip = cv2.GaussianBlur(warp(image, line_quad(line, 0.12, 0.04, 0.04), 256, 64), (3, 3), 0)
    samples = cv2.cvtColor(strip, cv2.COLOR_BGR2LAB).reshape(-1, 3).astype(np.float32)
    _, labels, centers = cv2.kmeans(samples, 2, None, (3, 12, 1.0), 2, cv2.KMEANS_PP_CENTERS)
    # Sela antarhuruf pasti latar; tulisan tidak pernah memenuhi lebih dari separuh baris.
    back = int(np.bincount(labels.ravel(), minlength=2).argmax())
    bgr = cv2.cvtColor(centers[[back, 1 - back]].astype(np.uint8)[None], cv2.COLOR_LAB2BGR)
    (h, s, v), (_, _, v_text) = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)[0].astype(int)

    if s > 85 and v > 70 and 14 <= h <= 36:
        color = "kuning"
    elif s > 105 and v > 60 and (h <= 9 or h >= 170):
        color = "merah"
    elif s > 80 and v > 45 and 42 <= h <= 88:
        color = "hijau"
    else:
        color = "putih" if v > v_text else "hitam"

    # Plat kendaraan listrik punya pita biru di baris masa berlaku.
    band = cv2.cvtColor(warp(image, bottom_quad(line, 0.12, 0.5), 256, 32), cv2.COLOR_BGR2HSV).reshape(-1, 3)
    blue = (band[:, 0] > 98) & (band[:, 0] < 128) & (band[:, 1] > 105) & (band[:, 2] > 60)
    return color, bool(color in {"putih", "kuning", "merah"} and blue.mean() > 0.5)


def bottom_quad(line: Line, gap: float, height: float) -> np.ndarray:
    """Daerah di bawah baris nomor, tempat bulan dan tahun masa berlaku."""
    h = line.height
    v0, v1 = line.v + (0.5 + gap) * h, line.v + (0.5 + gap + height) * h
    cos, sin = np.cos(line.angle), np.sin(line.angle)
    corners = np.array([[line.u0, v0], [line.u1, v0], [line.u1, v1], [line.u0, v1]])
    return (corners @ np.array([[cos, sin], [-sin, cos]])).astype(np.float32)


# Lebar, tinggi, dan jarak ke bawah jendela pencari tanggal, dalam satuan tinggi huruf.
WINDOW = (2.3, 0.8, 0.94)


def expiry_windows(line: Line, sizes=(WINDOW,), step: float = 0.48) -> list[np.ndarray]:
    """Jendela calon letak "06.27": di bawah nomor, di tengah pada mobil dan kanan pada motor."""
    span = (line.u1 - line.u0) / line.height
    cos, sin = np.cos(line.angle), np.sin(line.angle)
    rotate = np.array([[cos, sin], [-sin, cos]])
    quads = []
    for width, height, drop in sizes:
        for center in np.arange(width / 2 - 0.15, span - width / 2 + 0.16, step):
            u0 = line.u0 + (center - width / 2) * line.height
            u1 = line.u0 + (center + width / 2) * line.height
            v0 = line.v + (drop - height / 2) * line.height
            v1 = line.v + (drop + height / 2) * line.height
            quads.append((np.array([[u0, v0], [u1, v0], [u1, v1], [u0, v1]]) @ rotate).astype(np.float32))
    return quads


def expiry_dates(this_year: int) -> list[tuple[int, int]]:
    """Plat berlaku lima tahun, jadi tahun yang lebih jauh dari itu tidak masuk akal."""
    return [(month, year) for month in range(1, 13) for year in range(this_year - 15, this_year + 6)]


def expiry_scores(logp: np.ndarray, dates: list[tuple[int, int]]) -> np.ndarray:
    """Log-peluang tiap tanggal (kolom) di tiap jendela (baris)."""
    digits = np.array([[int(d) for d in f"{month:02d}{year % 100:02d}"] for month, year in dates])
    return logp[:, 4:, PAD].sum(1)[:, None] + sum(logp[:, i][:, digits[:, i]] for i in range(4))


def decode_expiry(scores: np.ndarray, dates: list[tuple[int, int]]) -> tuple[int, int, float, float]:
    """Tanggal dengan suara terbanyak: bulan, tahun, porsi suaranya, dan peluang tertingginya.

    Porsi suara jauh lebih bisa dipercaya daripada peluangnya sendiri: angka 9 dan 7 yang
    sama-sama mungkin membagi suara, sedangkan peluang tertingginya bisa tetap tampak tinggi.
    """
    votes = np.exp(scores).sum(0)
    best = int(votes.argmax())
    return *dates[best], float(votes[best] / max(votes.sum(), 1e-300)), float(np.exp(scores[:, best].max()))


def read_expiry(image: np.ndarray, line: Line, own, world, today: date | None = None) -> dict | None:
    """Baca masa berlaku di bawah nomor. None kalau tidak cukup meyakinkan.

    Model khusus tanggal peka tetapi terlalu percaya diri, model global teliti tetapi sering
    tidak melihat. Yang pertama mencari letaknya, lalu keduanya memutuskan bersama.
    """
    if line.height < 16:  # angkanya hanya sekitar sepertiga tinggi huruf utama
        return None
    crops = [warp(image, quad) for quad in expiry_windows(line)]
    if not crops:
        return None
    dates = expiry_dates((today or date.today()).year)
    scores = expiry_scores(own(crops), dates)
    likely = np.argsort(-scores.max(1))[:3]
    checked = expiry_scores(world([crops[i] for i in likely]), dates)
    month, year, portion, peak = decode_expiry(0.4 * scores[likely] + 0.6 * checked, dates)
    # Makin kecil cetakannya, makin bulat suara yang diminta: di bawah 26 piksel, satu dari
    # sepuluh jawaban yang hanya menang 70% ternyata salah.
    share = 0.7 if line.height >= 26 else 0.9
    return {"month": month, "year": year} if portion >= share and peak >= 0.005 else None
