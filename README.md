# Plat Detection

Foto plat nomor kendaraan Indonesia, lalu lihat nomornya, daerah asalnya, kantor Samsatnya, warna platnya, dan masa berlakunya. Project UAS Machine Learning.

Situs: <https://platdetection.kuraimos.com>

![Tampilan halaman utama](backend-go/web/static/img/pratinjau.png)

## Yang bisa dilakukan

- Baca plat dari kamera, galeri, seret-lepas, atau tempel (Ctrl+V); bisa beberapa plat dalam satu foto
- Cari asal plat dengan mengetik nomornya, tanpa foto
- Peta 61 kode plat yang bisa dicari dan didekati per pulau
- API JSON untuk aplikasi lain, dengan dokumentasi di `/docs` dan `/openapi.json`

## Cara kerjanya

```
foto ─► Go (backend-go) ─► worker Python yang selalu hidup (backend-python)
                              1. cari plat          YOLOv8n, dilatih untuk project ini
                              2. luruskan           dari posisi huruf (YOLO11n)
                              3. baca               transformer kecil + detektor huruf,
                                                    model kedua hanya kalau belum yakin
                              4. saring             tata nomor plat Indonesia
        Go ◄────────────────  nomor, keyakinan tiap huruf, warna, masa berlaku
        └─► daerah dan kantor Samsat
```

Modelnya dimuat sekali saat server menyala, jadi tiap foto hanya butuh waktu membacanya.

## Hasil pengukuran

Diukur di CPU i7-6600U (2 core, tanpa GPU) dengan `backend-python/tools/evaluate.py`.

| Yang diuji | Versi sekarang | YOLOv8 + PaddleOCR | YOLOv8 + TrOCR |
| --- | --- | --- | --- |
| Foto utuh, plat terbaca persis | **98,9%** (173 dari 175) | 40,6% (71 dari 175) | 65% (26 dari 40) |
| Potongan sulit, terbaca persis | **86,2%** (594 plat) | 37% (200 plat) | 25% (60 plat) |
| Waktu per foto | 0,2 detik (tengah), 0,6 detik (p95) | 1,1 detik untuk membaca saja | 12 detik, belum termasuk memuat model |

- *Foto utuh*: kendaraan di jalan dari Wikimedia Commons. Tidak ada yang dipakai untuk melatih pembaca.
- *Potongan sulit*: potongan plat INDO-ALPR yang platnya tidak pernah muncul di data latih, termasuk yang buram, pudar, dan terpotong.
- *Benar* berarti seluruh nomor sama persis, bukan per huruf.
- Angka keyakinan yang ditampilkan sudah dikalibrasi. Di antara potongan sulit, bacaan dengan keyakinan 90% ke atas benar 97,8%.
- Sebanyak 29 label potongan sulit keliru menurut gambarnya sendiri (plat bertulisan B 7454 PPA dilabeli B7454PA) dan dibetulkan lewat `backend-python/evaluasi/koreksi_indo_alpr.json`. Terhadap label aslinya angkanya 81,7%.
- Masa berlaku terjawab pada 99 dari 159 foto utuh yang tanggalnya terbaca mata, dan semuanya benar. Tulisan yang terlalu kecil tidak dijawab.
- Dua kolom di kanan adalah versi sebelumnya dari project ini, diukur terhadap label asli pada sebagian foto dari kumpulan yang sama karena jauh lebih lambat.

## Menjalankan

Butuh Go 1.24 dan Python 3.10 ke atas.

```bash
cd backend-python
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

cd ../backend-go
go run ./cmd/server
```

Buka <http://localhost:8080>. Di Windows, ganti `.venv/bin/pip` dengan `.venv\Scripts\pip`. Model sudah ada di `backend-python/model/`, dan semua pengaturan punya nilai bawaan (lihat [backend-go](backend-go/README.md)).

Tes:

```bash
cd backend-go && go test ./...
cd ../backend-python && .venv/bin/python -m unittest discover -s tests
```

## Memasang di VM (misalnya Google Cloud)

1. Buat VM Ubuntu, lalu buka firewall untuk port 22 (SSH) dan 80 (HTTP). Port 8080 tidak perlu dibuka karena sudah lewat Nginx.
2. Pasang kebutuhannya:
   ```bash
   sudo apt update
   sudo apt install -y git python3 python3-venv nginx
   sudo snap install go --classic
   ```
3. Ambil project dan siapkan Python:
   ```bash
   git clone https://github.com/kuraimoss/UAS-MachineLearning.git
   cd UAS-MachineLearning/backend-python
   python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
   ```
4. Build server:
   ```bash
   cd ../backend-go
   go build -o plat-detection ./cmd/server
   ```
5. Jalankan otomatis dengan systemd (atau PM2, lihat `backend-go/ecosystem.config.js`):
   ```bash
   sudo tee /etc/systemd/system/plate.service > /dev/null <<'UNIT'
   [Unit]
   Description=Plat Detection
   After=network.target

   [Service]
   User=<user>
   WorkingDirectory=/home/<user>/UAS-MachineLearning/backend-go
   Environment=ADDR=127.0.0.1:8080
   ExecStart=/home/<user>/UAS-MachineLearning/backend-go/plat-detection
   Restart=always
   RestartSec=3

   [Install]
   WantedBy=multi-user.target
   UNIT
   sudo systemctl daemon-reload
   sudo systemctl enable --now plate.service
   ```
6. Pasang Nginx di depannya:
   ```bash
   sudo tee /etc/nginx/sites-available/plate.conf > /dev/null <<'NGINX'
   server {
       listen 80;
       server_name <domain-atau-ip>;
       client_max_body_size 16m;

       location / {
           proxy_pass http://127.0.0.1:8080;
           proxy_set_header Host $host;
           proxy_set_header X-Real-IP $remote_addr;
           proxy_set_header X-Forwarded-Proto $scheme;
           proxy_read_timeout 120s;
       }
   }
   NGINX
   sudo ln -s /etc/nginx/sites-available/plate.conf /etc/nginx/sites-enabled/plate.conf
   sudo nginx -t && sudo systemctl restart nginx
   ```
7. Buka `http://<domain-atau-ip>/`. `curl localhost:8080/status` harus menjawab `"state":"ready"`. Kamera di laptop hanya bisa dibuka lewat HTTPS atau localhost; di ponsel tombol kamera tetap jalan karena memakai aplikasi kamera bawaan.

## Mencoba API dengan Postman

- Method `POST`, URL `http://localhost:8080/detect`
- Body `form-data`, key `image` (tipe File), pilih fotonya

## Batasan

- Hanya plat sipil. Plat TNI, Polri, diplomatik, dan kepresidenan belum didukung.
- Jenis kendaraan diperkirakan dari rentang nomornya menurut Perkap 7/2021, bukan dari data registrasi.
- Kantor Samsat berasal dari [samsat.info](https://samsat.info) dan belum mencakup plat Papua.

## Sumber dan lisensi

Kode: MIT, lihat [LICENSE](LICENSE). Asal tiap model dan data latih ada di [backend-python](backend-python/README.md). Foto contoh dari Wikimedia Commons: [NFarras](https://commons.wikimedia.org/wiki/File:Two_Microbuses_at_IKEA_Padalarang.jpg) (CC BY-SA 4.0), [Firzafp](https://commons.wikimedia.org/wiki/File:Chevrolet_Aveo_(T250)_hatchback_in_Telanai_Indah_Estate_-_Jambi_City,_JA_(front).jpg) dan [Haysnawri10](https://commons.wikimedia.org/wiki/File:2017_Suzuki_APV_Arena_GL.jpg) (CC BY 4.0). Garis pantai dari Natural Earth. Font Overpass, Overpass Mono, dan Barlow Condensed berlisensi SIL OFL.
