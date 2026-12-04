"""Simpan posisi huruf tiap foto INDO-ALPR, supaya pelatihan bisa meluruskan plat miring.

Pakai: .venv/bin/python tools/detect_characters.py train test
"""

from __future__ import annotations

import pickle
import sys
import time
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from plat.reader import CharDetector  # noqa: E402


def main(splits: list[str]) -> int:
    if not splits:
        print(__doc__)
        return 2
    detector = CharDetector(ROOT / "model" / "detektor_karakter.onnx", threads=4)
    for split in splits:
        found, started = {}, time.time()
        files = sorted((ROOT / "data" / "indo-alpr" / split).iterdir())
        for i, path in enumerate(files, 1):
            image = cv2.imread(str(path))
            if image is not None:
                found[path.name] = [(c.x, c.y, c.w, c.h, c.probs.astype(np.float16)) for c in detector(image)]
            if i % 500 == 0:
                print(f"{split} {i}/{len(files)}, {1000 * (time.time() - started) / i:.0f} ms per foto", flush=True)
        (ROOT / "data" / f"chars_{split}.pkl").write_bytes(pickle.dumps(found))
        print(split, "selesai:", len(found), "foto")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
