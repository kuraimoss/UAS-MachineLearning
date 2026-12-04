"""Latih ulang pembaca plat dengan foto plat Indonesia dan plat sintetis.

Pakai:
    python tools/fetch_indo_alpr.py train && python tools/fetch_indo_alpr.py test
    python tools/detect_characters.py train test
    python tools/train_ocr.py --base data/models/cct_xs_v2_global.onnx --out data/runs/xs

Model awal : cct-xs-v2 dari ankandrew/fast-plate-ocr (MIT).
Data       : INDO-ALPR (CC BY 4.0) bagian train, ditambah tools/synth.py.
Plat yang juga muncul di data uji dikeluarkan dari pengukuran, jadi angka akhir
hanya menghitung plat yang belum pernah dilihat model.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import pickle
import random
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from multiprocessing import Pool
from pathlib import Path

import cv2
import numpy as np
import torch

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]
import synth  # noqa: E402
from plat import grammar  # noqa: E402
from plat.geometry import Char, line_quad, main_line, warp  # noqa: E402

DATA = ROOT / "data"
LABEL_RE = re.compile(r"^([A-Z]{0,2}) ?(\d{1,4})(?: ([A-Z]{1,3}))?_\d+\.(?:png|jpe?g)$", re.I)
cv2.setNumThreads(1)


def label_of(name: str) -> str | None:
    match = LABEL_RE.match(name)
    return "".join(g or "" for g in match.groups()).upper() if match else None


def load_split(split: str) -> list[dict]:
    chars = pickle.loads((DATA / f"chars_{split}.pkl").read_bytes())
    items = []
    for path in sorted((DATA / "indo-alpr" / split).iterdir()):
        label = label_of(path.name)
        image = cv2.imread(str(path))
        if not label or image is None or min(image.shape[:2]) < 8:
            continue
        scale = min(1.0, 320 / image.shape[1])
        if scale < 1:
            image = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        found = [Char(x * scale, y * scale, w * scale, h * scale, p) for x, y, w, h, p in chars.get(path.name, [])]
        items.append({"image": image, "label": label, "line": main_line(found), "name": path.name})
    return items


def _render(args):
    seed, fonts = args
    return synth.render(random.Random(seed), fonts)


# --- Augmentasi -----------------------------------------------------------------


def full_quad(shape, rng) -> np.ndarray:
    h, w = shape[:2]
    a, b, c, d = (rng.uniform(-0.05, 0.1) for _ in range(4))
    return np.float32([[a * w, b * h], [w - c * w, b * h], [w - c * w, h - d * h], [a * w, h - d * h]])


def augment(item: dict, rng: random.Random) -> np.ndarray:
    image, line = item["image"], item.get("line")
    if line is not None and rng.random() < 0.62:
        quad = line_quad(line, rng.uniform(0.2, 0.95), rng.uniform(0.12, 0.7), rng.uniform(0.15, 1.05))
    else:
        quad = full_quad(image.shape, rng)
    size = np.array([np.linalg.norm(quad[1] - quad[0]), np.linalg.norm(quad[3] - quad[0])])
    noise = np.float32([[rng.gauss(0, 0.022), rng.gauss(0, 0.035)] for _ in range(4)]) * size
    angle = math.radians(rng.gauss(0, 3.0))
    center = quad.mean(0)
    rot = np.float32([[math.cos(angle), math.sin(angle)], [-math.sin(angle), math.cos(angle)]])
    quad = ((quad - center) @ rot + center + noise).astype(np.float32)

    if rng.random() < 0.5:
        out = cv2.resize(warp(image, quad), (128, 64), interpolation=cv2.INTER_AREA)
    else:
        out = warp(image, quad, 128, 64)

    if rng.random() < 0.25:  # resolusi rendah
        k = rng.uniform(0.28, 0.8)
        small = cv2.resize(out, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
        out = cv2.resize(small, (128, 64), interpolation=rng.choice([cv2.INTER_LINEAR, cv2.INTER_CUBIC]))
    if rng.random() < 0.22:  # goyang kamera
        n = rng.choice([3, 5, 7])
        kernel = np.zeros((n, n), np.float32)
        kernel[n // 2] = 1 / n
        m = cv2.getRotationMatrix2D(((n - 1) / 2, (n - 1) / 2), rng.uniform(0, 180), 1)
        kernel = cv2.warpAffine(kernel, m, (n, n))
        out = cv2.filter2D(out, -1, kernel / max(kernel.sum(), 1e-3))
    elif rng.random() < 0.2:
        out = cv2.GaussianBlur(out, (0, 0), rng.uniform(0.4, 1.5))

    x = out.astype(np.float32)
    if rng.random() < 0.22:  # hitam-putih terbalik: meniru plat putih baru
        x = 255 - x
    if rng.random() < 0.25:
        gray = x @ np.float32([0.114, 0.587, 0.299])
        x = x + (gray[..., None] - x) * rng.uniform(0.5, 1.0)
    if rng.random() < 0.75:
        x = (x - x.mean()) * rng.uniform(0.45, 1.5) + x.mean() + rng.uniform(-35, 35)
        x = x * np.float32([rng.uniform(0.86, 1.14) for _ in range(3)])
    if rng.random() < 0.3:
        x = 255 * (np.clip(x, 0, 255) / 255) ** rng.uniform(0.55, 1.8)
    if rng.random() < 0.35:
        x = x + np.random.default_rng(rng.getrandbits(32)).normal(0, rng.uniform(2, 14), x.shape)
    if rng.random() < 0.12:  # tertutup kotoran atau baut
        cx, cy, r = rng.randrange(128), rng.randrange(64), rng.randint(2, 6)
        cv2.circle(x, (cx, cy), r, [rng.uniform(0, 255)] * 3, -1)
    out = np.clip(x, 0, 255).astype(np.uint8)
    if rng.random() < 0.25:
        out = cv2.imdecode(cv2.imencode(".jpg", out, [cv2.IMWRITE_JPEG_QUALITY, rng.randint(18, 70)])[1], 1)
    return out[..., ::-1]


def _package_sensor() -> Path | None:
    for zone in Path("/sys/class/thermal").glob("thermal_zone*"):
        try:
            if (zone / "type").read_text().strip() == "x86_pkg_temp":
                return zone / "temp"
        except OSError:
            continue
    return None


def cool_down(sensor: Path | None, limit: float) -> None:
    """Tunggu sampai suhu CPU turun; server ini juga melayani situs lain."""
    for _ in range(60):
        if sensor is None or int(sensor.read_text()) / 1000 <= limit:
            return
        time.sleep(1.0)


# --- Model ----------------------------------------------------------------------


def load_model(path: str) -> torch.nn.Module:
    """Ubah ONNX menjadi modul PyTorch yang bisa dilatih lagi."""
    import onnx
    from onnx2torch import convert

    model = convert(onnx.load(path))
    for name, buf in list(model.named_buffers()):
        if buf.dtype == torch.float32 and buf.numel() > 1:
            owner, _, leaf = name.rpartition(".")
            module = model.get_submodule(owner)
            del module._buffers[leaf]
            module.register_parameter(leaf, torch.nn.Parameter(buf.clone()))
    for p in model.parameters():
        p.requires_grad_(p.dtype == torch.float32)
    return model


class PlateHead(torch.nn.Module):
    def __init__(self, net):
        super().__init__()
        self.net = net

    def forward(self, x):
        out = self.net(x)
        return out[0] if isinstance(out, (tuple, list)) else out


def encode(label: str) -> list[int]:
    ids = [grammar.INDEX[c] for c in label[: grammar.SLOTS]]
    return ids + [grammar.PAD] * (grammar.SLOTS - len(ids))


def loss_fn(probs: torch.Tensor, target: torch.Tensor, smooth: float = 0.04) -> torch.Tensor:
    logp = probs.clamp_min(1e-7).log()
    nll = -logp.gather(2, target[..., None])[..., 0]
    weight = torch.where(target == grammar.PAD, 0.5, 1.0)
    return (((1 - smooth) * nll - smooth * logp.mean(2)) * weight).sum(1).mean()


@torch.no_grad()
def evaluate(model, items) -> dict:
    """Akurasi satu kali baca (tanpa gabungan model) untuk memantau pelatihan."""
    model.eval()
    raw = ruled = 0
    for i in range(0, len(items), 64):
        part = items[i : i + 64]
        crops = [
            cv2.resize(warp(it["image"], line_quad(it["line"])) if it["line"] else it["image"], (128, 64), interpolation=cv2.INTER_AREA)[..., ::-1]
            for it in part
        ]
        logp = model(torch.from_numpy(np.stack(crops).copy())).clamp_min(1e-5).log().numpy()
        for it, table in zip(part, logp):
            raw += "".join(grammar.ALPHABET[k] for k in table.argmax(1)).replace("_", "") == it["label"]
            ruled += grammar.candidates(table)[0] == it["label"]
    return {"mentah": round(100 * raw / len(items), 2), "dengan_aturan": round(100 * ruled / len(items), 2)}


def transplant(base: str, params: dict[str, np.ndarray], out: Path) -> None:
    """Simpan bobot hasil latihan ke dalam graf ONNX asli.

    Ekspor lewat torch.onnx mengunci ukuran batch, karena beberapa operasi bentuk
    ikut menjadi konstanta. Arsitekturnya tidak berubah, jadi cukup bobotnya yang
    diganti. Pasangannya dicari dari nilai awal yang sama persis.
    """
    import onnx
    from onnx import numpy_helper

    graph = onnx.load(base)
    slots = {}
    for init in graph.graph.initializer:
        value = numpy_helper.to_array(init)
        if value.dtype == np.float32 and value.size > 1:
            slots.setdefault((value.shape, value.tobytes()), []).append(init)
    replaced = 0
    for name, param in load_model(base).named_parameters():
        start = param.detach().numpy()
        for init in slots.get((start.shape, start.tobytes()), []):
            init.CopyFrom(numpy_helper.from_array(params[name].astype(np.float32).reshape(start.shape), init.name))
            replaced += 1
    expected = sum(len(v) for v in slots.values())
    if replaced < expected:
        raise RuntimeError(f"hanya {replaced} dari {expected} bobot yang berpasangan")
    # Kepala penebak negara tidak dipakai; membuangnya membuat model lebih ringan.
    while len(graph.graph.output) > 1:
        graph.graph.output.pop()
    onnx.checker.check_model(graph)
    onnx.save(graph, str(out))


def export(model, base: str, out: Path) -> None:
    transplant(base, {k.removeprefix("net."): v.detach().numpy() for k, v in model.named_parameters()}, out)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--epochs", type=int, default=24)
    ap.add_argument("--lr", type=float, default=4e-4)
    ap.add_argument("--batch", type=int, default=64)
    ap.add_argument("--real-repeat", type=int, default=2)
    ap.add_argument("--synthetic", type=int, default=4000, help="plat sintetis per putaran")
    ap.add_argument("--pool", type=int, default=9000)
    ap.add_argument("--threads", type=int, default=2)
    ap.add_argument("--max-temp", type=float, default=86, help="suhu CPU maksimum sebelum pelatihan istirahat")
    args = ap.parse_args()

    torch.manual_seed(5)
    np.random.seed(5)
    torch.set_num_threads(args.threads)
    out = ROOT / args.out
    out.mkdir(parents=True, exist_ok=True)

    train, test = load_split("train"), load_split("test")
    test_labels = {t["label"] for t in test}
    only_train = sorted({t["label"] for t in train if t["label"] not in test_labels and grammar.parse(t["label"])})
    dev_labels = set(random.Random(9).sample(only_train, int(len(only_train) * 0.1)))
    dev = [t for t in train if t["label"] in dev_labels]
    real = [t for t in train if t["label"] not in dev_labels]
    print(f"foto latih {len(real)}, foto pantau {len(dev)} ({len(dev_labels)} plat)", flush=True)

    fonts = synth.load_fonts()
    with Pool(args.threads) as pool:
        fake = [{"image": im, "label": lb} for im, lb in pool.map(_render, [(i, fonts) for i in range(args.pool)], 64)]
    print(f"plat sintetis {len(fake)}", flush=True)

    model = PlateHead(load_model(args.base))
    decay = [p for p in model.parameters() if p.requires_grad and p.ndim > 1]
    plain = [p for p in model.parameters() if p.requires_grad and p.ndim <= 1]
    opt = torch.optim.AdamW([{"params": decay, "weight_decay": 2e-3}, {"params": plain, "weight_decay": 0}], lr=args.lr)
    steps = args.epochs * ((len(real) * args.real_repeat + args.synthetic) // args.batch)
    ema = {k: v.detach().clone() for k, v in model.named_parameters() if v.requires_grad}
    history, best, step = [{"putaran": 0, **evaluate(model, dev)}], -1.0, 0
    print(history[0], flush=True)

    sensor = _package_sensor()
    with ThreadPoolExecutor(2) as pool:
        for epoch in range(1, args.epochs + 1):
            rng = random.Random(1000 + epoch)
            bag = real * args.real_repeat + rng.sample(fake, min(args.synthetic, len(fake)))
            rng.shuffle(bag)
            seeds = [rng.getrandbits(48) for _ in bag]
            started, total, n = time.time(), 0.0, 0
            model.train()
            make = lambda j: augment(bag[j], random.Random(seeds[j]))  # noqa: E731
            pending = None
            for i in range(0, len(bag) - args.batch + 1, args.batch):
                if step % 4 == 0:
                    cool_down(sensor, args.max_temp)
                ids = range(i, i + args.batch)
                images = pending if pending is not None else [pool.submit(make, j) for j in ids]
                nxt = range(i + args.batch, min(i + 2 * args.batch, len(bag)))
                pending = [pool.submit(make, j) for j in nxt] if len(nxt) == args.batch else None
                x = torch.from_numpy(np.stack([f.result() for f in images]).copy())
                y = torch.tensor([encode(bag[j]["label"]) for j in ids])
                warm = min(1.0, (step + 1) / 150)
                for group in opt.param_groups:
                    group["lr"] = args.lr * warm * (0.02 + 0.98 * 0.5 * (1 + math.cos(math.pi * step / steps)))
                loss = loss_fn(model(x), y)
                opt.zero_grad(set_to_none=True)
                loss.backward()
                torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
                opt.step()
                d = min(0.998, (1 + step) / (10 + step))
                with torch.no_grad():
                    for k, v in model.named_parameters():
                        if k in ema:
                            ema[k].mul_(d).add_(v, alpha=1 - d)
                total, n, step = total + loss.item(), n + 1, step + 1

            live = {k: v.detach().clone() for k, v in model.named_parameters() if k in ema}
            with torch.no_grad():
                for k, v in model.named_parameters():
                    if k in ema:
                        v.copy_(ema[k])
            row = {"putaran": epoch, "loss": round(total / n, 4), **evaluate(model, dev), "detik": round(time.time() - started)}
            history.append(row)
            print(json.dumps(row), flush=True)
            if row["dengan_aturan"] >= best:
                best = row["dengan_aturan"]
                export(model, args.base, out / "best.onnx")
            with torch.no_grad():
                for k, v in model.named_parameters():
                    if k in live:
                        v.copy_(live[k])
            (out / "history.json").write_text(json.dumps(history, indent=1))
    print("selesai, terbaik", best, flush=True)


if __name__ == "__main__":
    os.environ.setdefault("OMP_NUM_THREADS", "2")
    main()
