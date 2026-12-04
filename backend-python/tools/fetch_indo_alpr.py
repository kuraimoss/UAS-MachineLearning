"""Unduh foto plat berlabel INDO-ALPR untuk mengukur akurasi.

Sumber : Wahyu, Suciati, Fatichah (2023), "INDO-ALPR", Mendeley Data V1,
         doi:10.17632/j3256db3fz.1, lisensi CC BY 4.0.
Pakai  : python tools/fetch_indo_alpr.py [test|train] [jumlah_maks]

Nama file memuat label plat, misalnya "1037 UL_2.jpg". Data disimpan di
backend-python/data/ yang tidak ikut masuk git.
"""

from __future__ import annotations

import hashlib
import json
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

BASE = "https://data.mendeley.com/public-api/datasets/j3256db3fz"
HEADERS = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) plat-detection-research/1.0"}
OUT = Path(__file__).resolve().parent.parent / "data" / "indo-alpr"


def _get(url: str, timeout: int = 120) -> bytes:
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def _folder_id(split: str) -> str:
    folders = json.loads(_get(f"{BASE}/folders/1"))
    original = next(f["id"] for f in folders if f["name"] == "original")
    return next(f["id"] for f in folders if f["name"] == split and f.get("parent_id") == original)


def _download(item: dict, dest: Path) -> str:
    # Nama file datang dari luar, jadi hanya nama dasarnya yang dipakai.
    target = dest / Path(item["filename"]).name
    if target.exists() and target.stat().st_size == item["size"]:
        return "ada"
    for _ in range(3):
        try:
            blob = _get(item["content_details"]["download_url"], timeout=60)
        except Exception:
            continue
        if hashlib.sha256(blob).hexdigest() == item["content_details"]["sha256_hash"]:
            target.write_bytes(blob)
            return "baru"
    return "gagal"


def main() -> int:
    split = sys.argv[1] if len(sys.argv) > 1 else "test"
    limit = int(sys.argv[2]) if len(sys.argv) > 2 else 0
    if split not in {"test", "train"}:
        print(__doc__)
        return 2

    folder = _folder_id(split)
    files = [f for f in json.loads(_get(BASE))["files"] if f.get("folder_id") == folder]
    if not files:
        files = json.loads(_get(f"{BASE}/files?folder_id={folder}&version=1"))
    files.sort(key=lambda f: f["filename"])
    if limit:
        files = files[:limit]

    dest = OUT / split
    dest.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(8) as pool:
        status = list(pool.map(lambda f: _download(f, dest), files))
    print({"split": split, "total": len(files), **{s: status.count(s) for s in sorted(set(status))}})
    return 1 if "gagal" in status else 0


if __name__ == "__main__":
    raise SystemExit(main())
