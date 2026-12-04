"""Latih pembaca masa berlaku ("06.27" di bawah nomor plat).

Pakai: .venv/bin/python tools/train_expiry.py --out data/runs/masa

Tidak ada dataset berlabel untuk bagian ini, jadi labelnya dibuat sendiri: model
global menyapu baris bawah foto INDO-ALPR, dan hanya bacaan yang sangat yakin yang
diambil sebagai label. Ditambah plat sintetis yang labelnya pasti benar, serta
jendela yang meleset sebagai contoh "bukan tanggal".
"""

from __future__ import annotations

import argparse
import json
import math
import random
import sys
import time
from multiprocessing import Pool
from pathlib import Path

import cv2
import numpy as np
import torch

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]
import synth  # noqa: E402
from plat.appearance import expiry_dates, expiry_scores, expiry_windows  # noqa: E402
from plat.geometry import warp  # noqa: E402
from plat.reader import SlotReader  # noqa: E402
from train_ocr import _package_sensor, augment, cool_down, encode, export, load_model, load_split, loss_fn, PlateHead  # noqa: E402

PSEUDO_YEAR = 2024  # foto INDO-ALPR diambil sekitar 2022-2023
SURE = 0.35
SIZES = ((1.75, 0.62, 0.9), (2.3, 0.8, 0.94), (2.9, 1.0, 1.02))


def pseudo_labels(base: str) -> list[dict]:
    """Baca masa berlaku di foto asli dan simpan yang sangat meyakinkan beserta letaknya."""
    reader, dates, found = SlotReader(base, 2), expiry_dates(PSEUDO_YEAR), []
    for item in load_split("train"):
        line = item["line"]
        if line is None or line.height < 13:
            continue
        quads = expiry_windows(line, SIZES, 0.32)
        if not quads:
            continue
        scores = expiry_scores(reader([warp(item["image"], q) for q in quads]), dates)
        window, best = np.unravel_index(scores.argmax(), scores.shape)
        if np.exp(scores[window, best]) < SURE:
            continue
        month, year = dates[best]
        found.append({"image": item["image"], "quad": quads[window], "label": f"{month:02d}{year % 100:02d}"})
    return found


def _render(args):
    seed, fonts = args
    image, label, (x0, y0, x1, y1) = synth.render(random.Random(seed), fonts, with_expiry=True)
    pad = (y1 - y0) * 0.45
    quad = np.float32([[x0 - pad, y0 - pad], [x1 + pad, y0 - pad], [x1 + pad, y1 + pad], [x0 - pad, y1 + pad]])
    return {"image": image, "quad": quad, "label": label}


def window(item: dict, rng: random.Random) -> dict:
    """Jendela acak di sekitar tanggal; yang terlalu meleset dilabeli kosong."""
    quad = item["quad"]
    right, down = quad[1] - quad[0], quad[3] - quad[0]
    miss = rng.random() < 0.22
    shift = rng.choice([-1, 1]) * rng.uniform(0.42, 0.9) if miss else rng.uniform(-0.1, 0.1)
    grow_x, grow_y = rng.uniform(-0.04, 0.42), rng.uniform(-0.06, 0.4)
    moved = quad + right * shift + down * rng.uniform(-0.12, 0.12)
    ux, uy = right * grow_x / 2, down * grow_y / 2
    moved = moved + np.float32([-ux - uy, ux - uy, ux + uy, -ux + uy])
    return {"image": warp(item["image"], moved.astype(np.float32), 192, 96), "label": "" if miss else item["label"]}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="data/models/cct_xs_v2_global.onnx")
    ap.add_argument("--out", required=True)
    ap.add_argument("--epochs", type=int, default=14)
    ap.add_argument("--lr", type=float, default=3e-4)
    ap.add_argument("--batch", type=int, default=48)
    ap.add_argument("--synthetic", type=int, default=4500)
    ap.add_argument("--max-temp", type=float, default=88)
    args = ap.parse_args()
    torch.manual_seed(3)
    torch.set_num_threads(3)
    out = ROOT / args.out
    out.mkdir(parents=True, exist_ok=True)

    real = pseudo_labels(args.base)
    with Pool(3) as pool:
        fake = pool.map(_render, [(50_000 + i, synth.load_fonts()) for i in range(args.synthetic)], 64)
    print(f"foto asli berlabel sendiri {len(real)}, sintetis {len(fake)}", flush=True)

    model = PlateHead(load_model(args.base))
    params = [p for p in model.parameters() if p.requires_grad]
    opt = torch.optim.AdamW(params, lr=args.lr, weight_decay=1e-3)
    bag = real * max(1, round(len(fake) / max(1, len(real)) * 0.8)) + fake
    steps, step, history = args.epochs * (len(bag) // args.batch), 0, []
    ema = {k: v.detach().clone() for k, v in model.named_parameters() if v.requires_grad}
    sensor = _package_sensor()
    for epoch in range(1, args.epochs + 1):
        rng = random.Random(epoch)
        rng.shuffle(bag)
        total, n, started = 0.0, 0, time.time()
        for i in range(0, len(bag) - args.batch + 1, args.batch):
            if step % 4 == 0:
                cool_down(sensor, args.max_temp)
            part = [window(item, rng) for item in bag[i : i + args.batch]]
            x = torch.from_numpy(np.stack([augment({**item, "line": None}, rng) for item in part]).copy())
            y = torch.tensor([encode(item["label"]) for item in part])
            for group in opt.param_groups:
                group["lr"] = args.lr * min(1, (step + 1) / 100) * (0.02 + 0.98 * 0.5 * (1 + math.cos(math.pi * step / steps)))
            loss = loss_fn(model(x), y, smooth=0.02)
            opt.zero_grad(set_to_none=True)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(params, 1.0)
            opt.step()
            with torch.no_grad():
                for k, v in model.named_parameters():
                    if k in ema:
                        ema[k].mul_(0.997).add_(v, alpha=0.003)
            total, n, step = total + loss.item(), n + 1, step + 1
        history.append({"putaran": epoch, "loss": round(total / n, 4), "detik": round(time.time() - started)})
        print(json.dumps(history[-1]), flush=True)
    with torch.no_grad():
        for k, v in model.named_parameters():
            if k in ema:
                v.copy_(ema[k])
    export(model, args.base, out / "best.onnx")
    (out / "history.json").write_text(json.dumps(history, indent=1))
    print("selesai", flush=True)


if __name__ == "__main__":
    cv2.setNumThreads(1)
    main()
