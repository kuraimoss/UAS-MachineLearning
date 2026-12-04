"""Tata nomor plat Indonesia: kode wilayah, pola, dan pencarian bacaan terbaik.

Pola umum: 1-2 huruf kode wilayah, 1-4 angka (tidak diawali 0), lalu 0-3 huruf
seri. Aturan ini dipakai untuk memilih bacaan yang paling mungkin dari keluaran
model, jadi huruf O tidak akan muncul di bagian angka dan sebaliknya.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from itertools import combinations

import numpy as np

# Urutan kelas pada model pembaca: angka, huruf, lalu penanda kosong.
ALPHABET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ_"
PAD = 36
SLOTS = 10
INDEX = {c: i for i, c in enumerate(ALPHABET)}

# Kode wilayah yang berlaku. Harus sama dengan backend-go/internal/region.
AREA_CODES = frozenset(
    (
        "BL BB BK BA BM BP BH BD BG BN BE "
        "A B F T E D Z R G H K AA AD AB AE AG S W L M N P "
        "KB KH DA KT KU "
        "DL DB DM DN DC DP DW DD DT "
        "DK DR EA ED EB DH "
        "DE DG "
        "PA PB PG PS PT PY"
    ).split()
)

PLATE_RE = re.compile(r"^([A-Z]{1,2})([1-9]\d{0,3})([A-Z]{0,3})$")

# Seberapa lazim panjang angka dan seri pada plat sipil.
_NUMBER_PRIOR = {1: -3.5, 2: -2.8, 3: -1.4, 4: 0.0}
_SERIES_PRIOR = {0: -4.0, 1: -1.6, 2: 0.0, 3: 0.0}
_CODES_BY_LEN = {n: sorted(c for c in AREA_CODES if len(c) == n) for n in (1, 2)}
_CODE_IDS = {n: np.array([[INDEX[ch] for ch in c] for c in codes]) for n, codes in _CODES_BY_LEN.items()}
UNKNOWN_CODE_PENALTY = -4.0


@dataclass(frozen=True)
class Plate:
    prefix: str
    number: str
    suffix: str

    @property
    def compact(self) -> str:
        return self.prefix + self.number + self.suffix

    @property
    def formatted(self) -> str:
        return " ".join(p for p in (self.prefix, self.number, self.suffix) if p)

    @property
    def known_area(self) -> bool:
        return self.prefix in AREA_CODES


def parse(text: str) -> Plate | None:
    """Uraikan teks plat; None kalau polanya bukan plat sipil Indonesia."""
    compact = re.sub(r"[^A-Z0-9]", "", (text or "").upper())
    match = PLATE_RE.match(compact)
    return Plate(*match.groups()) if match else None


def prior(text: str) -> float:
    """Skor kelaziman sebuah bacaan, makin tinggi makin lazim."""
    plate = parse(text)
    if plate is None:
        return -12.0
    score = _NUMBER_PRIOR[len(plate.number)] + _SERIES_PRIOR[len(plate.suffix)]
    return score if plate.known_area else score + UNKNOWN_CODE_PENALTY


def slot_score(logp: np.ndarray, text: str) -> float:
    """Log-peluang `text` menurut model berslot (baris = posisi karakter)."""
    n = min(len(text), SLOTS)
    idx = [INDEX[c] for c in text[:n]]
    return float(logp[np.arange(n), idx].sum() + logp[n:, PAD].sum())


def candidates(logp: np.ndarray, per_pattern: int = 2) -> list[str]:
    """Bacaan terbaik untuk tiap pola plat, sebelum digabung dengan model lain.

    Semua posisi dinilai sekali di awal, lalu 32 pola tinggal menjumlahkan potongannya.
    """
    digit, letter = logp[:, :10].argmax(1), logp[:, 10:36].argmax(1)
    digit_sum = np.concatenate([[0.0], np.cumsum(logp[:, :10].max(1))])
    letter_sum = np.concatenate([[0.0], np.cumsum(logp[:, 10:36].max(1))])
    pad_tail = np.concatenate([np.cumsum(logp[::-1, PAD])[::-1], [0.0]])
    digits = [ALPHABET[d] for d in digit]
    letters = [ALPHABET[10 + c] for c in letter]

    found: dict[str, float] = {}
    for a in (1, 2):
        scores = logp[np.arange(a), _CODE_IDS[a]].sum(1)
        heads = [(_CODES_BY_LEN[a][k], float(scores[k]), 0.0) for k in np.argsort(scores)[::-1][:per_pattern]]
        free = "".join(letters[:a])
        if free not in AREA_CODES:
            heads.append((free, float(letter_sum[a]), UNKNOWN_CODE_PENALTY))
        first = int(logp[a, 1:10].argmax()) + 1
        for b in (1, 2, 3, 4):
            number = ALPHABET[first] + "".join(digits[a + 1 : a + b])
            body = logp[a, first] + digit_sum[a + b] - digit_sum[a + 1] + _NUMBER_PRIOR[b]
            for c in (0, 1, 2, 3):
                n = a + b + c
                tail = letter_sum[n] - letter_sum[a + b] + pad_tail[n] + _SERIES_PRIOR[c]
                series = "".join(letters[a + b : n])
                for code, head, penalty in heads:
                    found[code + number + series] = head + penalty + float(body + tail)
    return sorted(found, key=found.get, reverse=True)


def lookalikes(logp: np.ndarray, text: str, single: int = 8, double: int = 4) -> list[str]:
    """Bacaan yang beda satu atau dua karakter dari `text`, mulai dari yang paling mungkin.

    `candidates` hanya memakai pilihan pertama di tiap posisi. Tanpa saingan ini, angka 8
    yang peluangnya hampir sama dengan 9 akan tampak pasti.
    """
    plate = parse(text)
    a, b = len(plate.prefix), len(plate.number)
    swaps = []
    for i, ch in enumerate(text):
        low, high = (0, 10) if a <= i < a + b else (10, 36)
        for k in low + np.argsort(logp[i, low:high])[-3:]:
            if ALPHABET[k] != ch and not (i == a and k == 0):
                swaps.append((float(logp[i, INDEX[ch]] - logp[i, k]), i, ALPHABET[k]))
    swaps.sort()
    chosen = [(s,) for s in swaps[:single]] + [p for p in combinations(swaps[:double], 2) if p[0][1] != p[1][1]]
    found = []
    for swap in chosen:
        letters = list(text)
        for _, i, ch in swap:
            letters[i] = ch
        found.append("".join(letters))
    return [t for t in found if t[:a] in AREA_CODES]
