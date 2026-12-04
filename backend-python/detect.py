"""Baca plat dari satu foto lewat terminal.

Pakai: .venv/bin/python detect.py foto.jpg [--penuh]

Tanpa --penuh, keluarannya sama seperti versi pertama:
{"plate_raw": "BK 4272 AMQ", "plate_cleaned": "BK4272AMQ", "confidence": 0.97}
"""

import json
import sys


def main(argv: list[str]) -> int:
    full = "--penuh" in argv
    paths = [a for a in argv if not a.startswith("--")]
    if not paths:
        print(json.dumps({"error": "Path gambar belum diberikan"}))
        return 1
    from plat.pipeline import Engine, PlateError

    try:
        result = Engine().analyze(paths[0])
    except PlateError as err:
        print(json.dumps({"error": str(err)}, ensure_ascii=False))
        return 1
    if full:
        for plate in result["plates"]:
            plate.pop("crop")
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    best = result["plates"][0]
    spaced = " ".join(p for p in (best["prefix"], best["number"], best["suffix"]) if p)
    print(json.dumps({"plate_raw": spaced, "plate_cleaned": best["text"], "confidence": best["confidence"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
