# backend-go

Server web dan API Plat Detection. Hanya memakai pustaka standar Go.

## Susunan

```
cmd/server            titik masuk, pengaturan server, dan penutupan yang rapi
internal/config       konfigurasi dari environment atau .env, semuanya punya bawaan
internal/engine       menjaga worker Python tetap hidup dan mengirim foto kepadanya
internal/service      menyusun jawaban: hasil baca, daerah, dan Samsat
internal/region       61 kode wilayah dan perkiraan jenis kendaraan (tanpa internet)
internal/samsat       pencarian kantor Samsat di samsat.info, disimpan 30 hari
internal/httpapi      unggah foto, batas laju, header keamanan, bentuk jawaban
internal/handler      halaman web dan endpoint
web/                  template, gaya, skrip, font, dan gambar
```

## Menjalankan

Siapkan dulu `backend-python` (lihat README di sana), lalu:

```bash
cd backend-go
go test ./...
go run ./cmd/server
```

Buka `http://localhost:8080`. Template dan berkas di `web/` dibaca ulang kalau berubah, jadi mengubah tampilan tidak perlu menyalakan ulang server.

## Memasang di server

```bash
go build -trimpath -ldflags "-s -w" -o plat-detection ./cmd/server
pm2 startOrReload ecosystem.config.js --update-env
pm2 save
curl localhost:8080/status    # "state":"ready" berarti mesin siap
```

## Konfigurasi

Semua opsional.

| Variabel | Bawaan | Guna |
| --- | --- | --- |
| `ADDR` | `:8080` | Alamat server |
| `PYTHON_BIN` | `../backend-python/.venv/bin/python` | Python untuk worker |
| `ENGINE_SCRIPT` | `../backend-python/worker.py` | Lokasi worker |
| `ENGINE_THREADS` | `2` | Thread untuk menjalankan model |
| `ENGINE_QUEUE` | `8` | Foto yang boleh menunggu sebelum dijawab 503 |
| `YOLO_TIMEOUT_SECONDS` | `45` | Batas waktu membaca satu foto |
| `MAX_UPLOAD_MB` | `15` | Ukuran foto maksimum |
| `DETECT_PER_MINUTE`, `LOOKUP_PER_MINUTE` | `30`, `90` | Batas per alamat IP; `0` berarti tanpa batas |
| `MIN_PLATE_CONFIDENCE` | `0` | Tolak plat dengan `detection_confidence` di bawah ini |
| `SCRAPE_TIMEOUT_SECONDS` | `2` | Batas menunggu samsat.info; kalau lewat, hasil dikirim dulu dan pencariannya diteruskan di belakang |
| `SAMSAT_CACHE_FILE` | folder cache pengguna | Simpanan kantor Samsat yang pernah dicari |
| `SAMSAT_FIRESTORE_API_KEY` | kosong | Hanya kalau samsat.info mulai mewajibkannya |

## API

Dokumentasi lengkap ada di `/docs` dan `/openapi.json`.

```bash
curl -F "image=@plat.jpg" http://localhost:8080/detect
curl "http://localhost:8080/lookup?plate=BK4272AMQ"
```

Kolom jawaban versi pertama (`plate.raw`, `plate.formatted`, `plate.components`, `vehicle_region`, dan seterusnya) tidak berubah nama. `plate.confidence` sekarang berarti peluang seluruh nomor terbaca benar; nilai lamanya, keyakinan bahwa benda itu plat, pindah ke `detection_confidence`.
