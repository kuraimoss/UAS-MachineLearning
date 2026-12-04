"""Ubah model/best.pt menjadi model/detektor_plat.onnx (ukuran masukan bebas)."""

import os
import shutil
from pathlib import Path

os.environ.setdefault("YOLO_AUTOINSTALL", "false")
os.environ.setdefault("YOLO_VERBOSE", "false")

from ultralytics import YOLO  # noqa: E402

model_dir = Path(__file__).resolve().parent.parent / "model"
exported = YOLO(str(model_dir / "best.pt")).export(format="onnx", imgsz=640, dynamic=True, simplify=False, opset=17)
shutil.move(exported, model_dir / "detektor_plat.onnx")
print("tersimpan:", model_dir / "detektor_plat.onnx")
