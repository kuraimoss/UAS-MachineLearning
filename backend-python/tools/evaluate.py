"""Ukur akurasi pembaca plat.

Pakai (dari backend-python, setelah data diunduh dengan tools/fetch_*.py):
    .venv/bin/python tools/evaluate.py setel      # cari bobot gabungan di data pantau
    .venv/bin/python tools/evaluate.py pantau     # akurasi di data pantau, untuk mencoba perubahan
    .venv/bin/python tools/evaluate.py potongan   # potongan plat INDO-ALPR yang belum pernah dilihat
    .venv/bin/python tools/evaluate.py foto       # foto utuh kendaraan dari Wikimedia Commons

Tiga kumpulan data itu terpisah: model dilatih di INDO-ALPR bagian train, bobotnya
disetel di plat train yang disisihkan, dan angka akhirnya diambil dari plat bagian
test yang tidak muncul di train. Foto Commons tidak dipakai untuk pelatihan sama sekali.

Sebagian label INDO-ALPR keliru (plat yang jelas tertulis B 7454 PPA dilabeli B7454PA).
Yang keliru menurut gambarnya sendiri dibetulkan lewat evaluasi/koreksi_indo_alpr.json;
ketepatan terhadap label aslinya tetap ikut dilaporkan.
"""

from __future__ import annotations

import json
import random
import sys
import time
from datetime import date
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]
from plat import grammar  # noqa: E402
from plat.geometry import main_line  # noqa: E402
from plat.pipeline import Engine, PlateError, calibrate  # noqa: E402
from plat.reader import PlateReader, crop_variants, fuse  # noqa: E402
from train_ocr import label_of  # noqa: E402

DATA = ROOT / "data"
CORRECTIONS: dict[str, str] = json.loads((ROOT / "evaluasi" / "koreksi_indo_alpr.json").read_text())


def corrected(path: Path, label: str) -> str:
    return CORRECTIONS.get(f"{path.parent.name}/{path.name}", label)


def crops(which: str) -> list[tuple[Path, str]]:
    """Potongan plat berlabel asli: 'pantau' (disisihkan dari train) atau 'uji' (tidak ada di train)."""
    def listing(split):
        pairs = [(p, label_of(p.name)) for p in sorted((DATA / "indo-alpr" / split).iterdir())]
        return [(p, t) for p, t in pairs if t]

    train, test = listing("train"), listing("test")
    train_labels, test_labels = {t for _, t in train}, {t for _, t in test}
    if which == "uji":
        return [(p, t) for p, t in test if t not in train_labels and grammar.parse(t)]
    only_train = sorted(t for t in train_labels if t not in test_labels and grammar.parse(t))
    held = set(random.Random(9).sample(only_train, int(len(only_train) * 0.1)))  # sama dengan train_ocr.py
    return [(p, t) for p, t in train if t in held]


def opinions(reader: PlateReader, items) -> list[dict]:
    """Jalankan semua model sekali; penggabungannya bisa dicoba berulang tanpa hitung ulang."""
    out = []
    for path, label in items:
        image = cv2.imread(str(path))
        line = main_line(reader.chars(image))
        variants = crop_variants(image, line)
        out.append({"label": corrected(path, label), "line": line, "tables": [reader.own(variants), reader.world(variants)]})
    return out


def per_plate(rows: list[tuple[str, bool]]) -> float:
    """Rata-rata per plat, supaya plat yang difoto berkali-kali tidak mendominasi."""
    by: dict[str, list[bool]] = {}
    for label, ok in rows:
        by.setdefault(label, []).append(ok)
    return 100 * float(np.mean([np.mean(v) for v in by.values()]))


def accuracy(data, weights, char_weight, prior=PlateReader.PRIOR_WEIGHT) -> float:
    rows = []
    for d in data:
        tables = [(t, w) for t, w in zip(d["tables"], weights) if w > 0]
        line = d["line"] if char_weight > 0 else None
        rows.append((d["label"], fuse(tables, line, char_weight, prior, PlateReader.TEMPERATURE).text == d["label"]))
    return per_plate(rows)


def tune(engine: Engine) -> None:
    data = opinions(engine.reader, crops("pantau"))
    results = []
    for own in (0.4, 0.55, 0.7, 0.85):
        for char_weight in (0.2, 0.35, 0.5, 0.7):
            for prior in (0.6, 1.0):
                results.append((accuracy(data, (own, 1 - own), char_weight, prior), own, char_weight, prior))
    for score, own, char_weight, prior in sorted(results, reverse=True)[:8]:
        print(f"{score:.2f}%  model Indonesia {own:.2f}, global {1 - own:.2f}, karakter {char_weight}, kelaziman {prior}")


def evaluate_crops(engine: Engine, which: str = "uji") -> dict:
    items, reader = crops(which), engine.reader
    data = opinions(reader, items)
    labels = [d["label"] for d in data]
    report = {"foto": len(items), "plat": len(set(labels)), "label_dikoreksi": sum(new != old for new, (_, old) in zip(labels, items))}
    report["hanya_model_global"] = round(accuracy(data, (0, 1), 0), 1)
    report["hanya_model_indonesia"] = round(accuracy(data, (1, 0), 0), 1)
    report["ditambah_detektor_huruf"] = round(accuracy(data, (1, 0), reader.CHAR_WEIGHT), 1)
    report["ketiganya"] = round(accuracy(data, (reader.OWN_WEIGHT, 1 - reader.OWN_WEIGHT), reader.CHAR_WEIGHT), 1)

    # Persis seperti yang berjalan di server, termasuk membaca ulang yang meragukan.
    started = time.perf_counter()
    readings = [reader.read(cv2.imread(str(path))) for path, _ in items]
    report["ms_per_plat"] = round(1000 * (time.perf_counter() - started) / len(items))
    good = np.array([r.text == t for r, t in zip(readings, labels)])
    report["seperti_di_server"] = round(per_plate(list(zip(labels, good))), 1)
    report["seperti_di_server_label_asli"] = round(per_plate([(t, r.text == t) for r, (_, t) in zip(readings, items)]), 1)
    chance = np.array([calibrate(r.confidence) for r in readings])
    edges = (0, 0.12, 0.3, 0.5, 0.7, 0.8, 0.9, 0.95, 1.01)
    report["keyakinan"] = [
        {"rentang": f"{a:.2f}-{min(b, 1):.2f}", "foto": int(m.sum()), "rata_rata": round(100 * float(chance[m].mean()), 1), "benar": round(100 * float(good[m].mean()), 1)}
        for a, b in zip(edges, edges[1:])
        if (m := (chance >= a) & (chance < b)).any()
    ]
    green = chance >= 0.9  # tanda hijau di halaman web
    report["tanda_hijau"] = {"foto": int(green.sum()), "benar": round(100 * float(good[green].mean()), 1)}
    return report


def evaluate_photos(engine: Engine) -> dict:
    truth = json.loads((ROOT / "evaluasi" / "foto_commons.json").read_text())
    labels = {name: t["plat"] for name, t in truth.items()}
    dates = {name: t["masa"] for name, t in truth.items() if "masa" in t}
    top = anywhere = date_said = date_right = 0
    spent, misses = [], []
    for name, label in sorted(labels.items()):
        started = time.perf_counter()
        try:
            plates = engine.analyze(str(DATA / "commons" / name))["plates"]
        except PlateError as err:
            plates, misses = [], misses + [(name, label, err.code)]
        spent.append(time.perf_counter() - started)
        if plates:
            top += plates[0]["text"] == label
            anywhere += any(p["text"] == label for p in plates)
            if plates[0]["text"] != label:
                misses.append((name, label, [(p["text"], p["confidence"]) for p in plates]))
            v = plates[0]["valid_until"]
            if name in dates and plates[0]["text"] == label and v:
                date_said += 1
                date_right += f"{v['month']:02d}{v['year'] % 100:02d}" == dates[name]
    for miss in misses:
        print("  meleset:", *miss)
    spent.sort()
    return {
        "foto": len(labels), "plat_utama_benar": round(100 * top / len(labels), 1), "terbaca_di_foto": round(100 * anywhere / len(labels), 1),
        "masa_berlaku": {"berlabel": len(dates), "dijawab": date_said, "benar": date_right},
        "ms_tengah": round(1000 * spent[len(spent) // 2]), "ms_p95": round(1000 * spent[int(len(spent) * 0.95)]),
    }


def main() -> int:
    task = sys.argv[1] if len(sys.argv) > 1 else ""
    if task not in {"setel", "pantau", "potongan", "foto"}:
        print(__doc__)
        return 2
    engine = Engine(threads=2)
    if task == "setel":
        tune(engine)
        return 0
    if task == "pantau":
        print(json.dumps(evaluate_crops(engine, "pantau"), ensure_ascii=False, indent=1))
        return 0
    report = {"tanggal": date.today().isoformat(), task: evaluate_crops(engine) if task == "potongan" else evaluate_photos(engine)}
    print(json.dumps(report, ensure_ascii=False, indent=1))
    target = DATA / f"evaluasi_{task}.json"
    target.write_text(json.dumps(report, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
