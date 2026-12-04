# backend-python

Mesin pembaca plat nomor Indonesia. Dijalankan dan diawasi oleh `backend-go`; tidak membuka port apa pun.

## Alur

1. **Cari plat.** `detektor_plat.onnx` (YOLOv8n, hasil latihan project ini) menandai letak plat. Kalau platnya belum terbaca, detektor cadangan ikut mencari, lalu foto diperiksa lagi pada ukuran lebih besar.
2. **Luruskan.** `detektor_karakter.onnx` menunjuk tiap huruf. Garis yang melewati huruf-huruf itu dipakai untuk menegakkan plat yang miring.
3. **Baca.** `pembaca_indonesia.onnx` membaca tiga versi potongan. Pendapatnya dijumlahkan dengan pendapat detektor karakter, lalu dicari nomor yang paling mungkin **dan** patuh pada tata plat Indonesia (`plat/grammar.py`). Huruf O tidak akan muncul di bagian angka. Kalau hasilnya belum meyakinkan, `pembaca_global.onnx` yang lebih berat ikut ditanya.
4. **Lihat lagi.** Bacaan yang meragukan diulang setelah platnya sedikit diputar dan diregangkan, lalu diambil suara terbanyak.
5. **Lengkapi.** Warna plat, pita biru kendaraan listrik, dan bulan-tahun masa berlaku. Tanggal hanya dijawab kalau `pembaca_masa.onnx` dan `pembaca_masa_global.onnx` sepakat; makin kecil tulisannya, makin bulat kesepakatan yang diminta.

## Menjalankan

```bash
python3 -m venv --system-site-packages .venv
.venv/bin/pip install -r requirements.txt

.venv/bin/python detect.py foto.jpg            # ringkas
.venv/bin/python detect.py foto.jpg --penuh    # lengkap dengan letak dan keyakinan tiap huruf
.venv/bin/python -m unittest discover -s tests
```

`worker.py` adalah proses yang tetap hidup: satu JSON per baris masuk lewat stdin, satu balasan per baris keluar lewat stdout. Model dimuat sekali, jadi tiap foto hanya butuh waktu membacanya saja.

## Model

| Berkas | Isi | Asal dan lisensi |
| --- | --- | --- |
| `best.pt`, `detektor_plat.onnx` | YOLOv8n pencari plat | Dilatih untuk project ini; `.onnx` dibuat dengan `tools/export_detector.py` |
| `detektor_cadangan.onnx` | YOLO11n pencari plat | [carlravel/indonesian-plate-detector-yolo11](https://huggingface.co/carlravel/indonesian-plate-detector-yolo11), MIT |
| `detektor_karakter.onnx` | YOLO11n 36 karakter, tinggi gambar bebas | [carlravel/indonesian-plate-recognizer-yolo11](https://huggingface.co/carlravel/indonesian-plate-recognizer-yolo11), MIT; ukurannya dilepas dengan `tools/free_characters.py` |
| `pembaca_global.onnx` | CCT-S v2 | [ankandrew/fast-plate-ocr](https://github.com/ankandrew/fast-plate-ocr), MIT |
| `pembaca_indonesia.onnx` | CCT-XS v2 yang dilatih ulang | Model awal dari fast-plate-ocr (MIT), dilatih dengan `tools/train_ocr.py` |
| `pembaca_masa.onnx` | CCT-XS v2 yang dilatih mencari bulan dan tahun | Model awal dari fast-plate-ocr (MIT), dilatih dengan `tools/train_expiry.py` |
| `pembaca_masa_global.onnx` | CCT-XS v2, pemeriksa kedua untuk bulan dan tahun | [ankandrew/fast-plate-ocr](https://github.com/ankandrew/fast-plate-ocr), MIT |

Semua model dari luar dipakai dalam format ONNX, yang tidak bisa menjalankan kode saat dibuka.

## Mengukur dan melatih ulang

```bash
.venv/bin/pip install -r requirements-latih.txt
.venv/bin/python tools/fetch_indo_alpr.py train
.venv/bin/python tools/fetch_indo_alpr.py test
.venv/bin/python tools/fetch_commons.py

.venv/bin/python tools/detect_characters.py train test   # posisi huruf untuk meluruskan foto latih
.venv/bin/python tools/train_ocr.py --base data/models/cct_xs_v2_global.onnx --out data/runs/xs
.venv/bin/python tools/train_expiry.py --out data/runs/masa

.venv/bin/python tools/evaluate.py potongan
.venv/bin/python tools/evaluate.py foto
```

Pelatihan berjalan di CPU (sekitar 2,5 menit per putaran di i7-6600U) dan beristirahat sendiri kalau prosesor terlalu panas.

Data latih dan uji:

- **INDO-ALPR**, Wahyu, Suciati, dan Fatichah, Institut Teknologi Sepuluh Nopember (2023), [doi:10.17632/j3256db3fz.1](https://doi.org/10.17632/j3256db3fz.1), CC BY 4.0. Plat di bagian `test` yang juga muncul di `train` tidak dihitung saat menguji. Dari 1.037 potongan yang dipakai mengukur, 42 labelnya keliru menurut gambarnya sendiri dan dibetulkan lewat `evaluasi/koreksi_indo_alpr.json`.
- **Wikimedia Commons**, kategori *Automobiles with license plates of Indonesia*. Hanya untuk menguji, tidak untuk melatih. Label yang sudah diperiksa mata ada di `evaluasi/`.
- **Plat sintetis** dari `tools/synth.py`, mencakup 61 kode wilayah dan semua warna plat.
