"""Buat model/detektor_karakter.onnx yang menerima gambar setinggi apa pun.

Ekspor aslinya terkunci di 640x640, padahal plat selalu lebih lebar daripada tinggi, jadi
lebih dari separuh hitungannya habis untuk tepi kosong. Bobotnya sama persis. Yang dilepas
hanya angka ukuran yang ikut membeku saat diekspor: titik jangkar, stride, dan ukuran kisi
attention menjadi masukan model (lihat `grid` di plat/reader.py).

Pakai (dari backend-python, butuh requirements-latih.txt):
    .venv/bin/python tools/free_characters.py data/models/char_yolo11n.onnx   # ekspor aslinya
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import onnx
from onnx import TensorProto, helper, numpy_helper

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from plat.reader import grid  # noqa: E402

# Bentuk Reshape yang membeku, dan gantinya yang dihitung sendiri oleh ONNX Runtime.
SHAPES = {
    (1, 2, 128, 400): (1, 2, 128, -1),
    (1, 4, 16, 8400): (1, 4, 16, -1),
    (1, 4, 8400): (1, 4, -1),
}


def free(source: Path | str, target: Path | str) -> None:
    model = onnx.load(source)
    graph = model.graph
    frozen = {"points": grid(640, 640)[0], "strides": grid(640, 640)[1], "cells": grid(640, 640)[2]}
    renamed: dict[str, str] = {}
    reshaped = 0
    for tensor in list(graph.initializer):
        value = numpy_helper.to_array(tensor)
        name = next((n for n, old in frozen.items() if value.dtype == old.dtype and np.array_equal(value, old)), None)
        if name:
            renamed[tensor.name] = name
            graph.initializer.remove(tensor)
        elif value.ndim == 1 and value.dtype == np.int64 and tuple(value.tolist()) in SHAPES:
            tensor.CopyFrom(numpy_helper.from_array(np.array(SHAPES[tuple(value.tolist())], np.int64), tensor.name))
            reshaped += 1
    for node in graph.node:
        for i, name in enumerate(node.input):
            if name in renamed:
                node.input[i] = renamed[name]
    if set(renamed.values()) != set(frozen) or reshaped != len(SHAPES):
        raise SystemExit(f"susunan modelnya berbeda dari yang dikenal: {sorted(renamed.values())}, {reshaped} bentuk")

    graph.input[0].type.tensor_type.shape.dim[2].dim_param = "tinggi"
    graph.input[0].type.tensor_type.shape.dim[3].dim_param = "lebar"
    graph.output[0].type.tensor_type.shape.dim[2].dim_param = "titik"
    graph.input.extend([
        helper.make_tensor_value_info("points", TensorProto.FLOAT, [1, 2, "titik"]),
        helper.make_tensor_value_info("strides", TensorProto.FLOAT, [1, "titik"]),
        helper.make_tensor_value_info("cells", TensorProto.INT64, [4]),
    ])
    del graph.value_info[:]
    onnx.checker.check_model(model)
    onnx.save(model, target)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    free(sys.argv[1], ROOT / "model" / "detektor_karakter.onnx")
