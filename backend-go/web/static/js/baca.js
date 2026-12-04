// Alur utama: ambil foto, kirim, tampilkan hasil. Juga pencarian lewat ketikan.
(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const papan = $("papan");
  if (!papan) return;

  const layar = Object.fromEntries([...papan.querySelectorAll(".layar")].map((el) => [el.dataset.layar, el]));
  const wilayah = new Map(JSON.parse($("dataWilayah").textContent).map((w) => [w.kode, w]));
  const SISI_MAKS = 1800;
  const KUNCI = "plat-riwayat";

  let urlFoto = "";       // foto yang sedang ditampilkan
  let kiriman = null;     // Blob terakhir, untuk "coba lagi"
  let permintaan = null;  // XHR yang sedang berjalan
  let giliran = 0;        // membatalkan langkah lama kalau pengguna memulai yang baru
  let hasil = null;
  let aliran = null;
  let video = null;       // dibuat hanya selama kamera dipakai, lihat hemat.js
  let rataRata = 1800;

  // --- Bantuan kecil ---------------------------------------------------------------
  const el = (tag, isi = {}, ...anak) => {
    const n = Object.assign(document.createElement(tag), isi);
    n.append(...anak.filter((a) => a != null));
    return n;
  };
  const svgEl = (tag, atr) => {
    const n = document.createElementNS("http://www.w3.org/2000/svg", tag);
    Object.entries(atr).forEach(([k, v]) => n.setAttribute(k, v));
    return n;
  };
  const urai = (teks) => (teks || "").toUpperCase().replace(/[^A-Z0-9]/g, "").match(/^([A-Z]{1,2})([1-9]\d{0,3})([A-Z]{0,3})$/);

  function tampil(nama) {
    Object.entries(layar).forEach(([k, n]) => { n.hidden = k !== nama; });
    papan.dataset.layar = nama;
    const judul = layar[nama].querySelector("[tabindex='-1']");
    judul?.focus({ preventScroll: true });
    const atas = papan.getBoundingClientRect().top;
    // Tinggi papan berubah jauh antarlayar, jadi langsung lompat; gulir halus akan meleset.
    if (atas < 0 || atas > innerHeight * 0.5) papan.scrollIntoView({ block: "start", behavior: "instant" });
  }

  function gantiFoto(sumber) {
    if (urlFoto) URL.revokeObjectURL(urlFoto);
    urlFoto = sumber ? URL.createObjectURL(sumber) : "";
  }

  function berhenti() {
    giliran++;
    permintaan?.abort();
    permintaan = null;
    clearInterval(maju.jam);
    aliran?.getTracks().forEach((t) => t.stop());
    aliran = null;
    $("bidikan").replaceChildren($("bingkai"));
    video = null;
  }

  function ulang() {
    berhenti();
    $("fileFoto").value = "";
    $("fileKamera").value = "";
    tampil("mulai");
  }

  function gagal(judul, ket, denganFoto = true) {
    $("gagalJudul").textContent = judul;
    $("gagalKet").textContent = ket;
    $("gagalFotoBungkus").hidden = !denganFoto || !urlFoto;
    if (urlFoto) $("gagalFoto").src = urlFoto;
    layar.gagal.querySelector("[data-aksi='coba-lagi']").hidden = !kiriman;
    tampil("gagal");
  }

  // --- Dari berkas menjadi hasil --------------------------------------------------------
  async function pakaiFoto(berkas) {
    if (!berkas) return;
    berhenti();
    const no = giliran;
    kiriman = null;
    gantiFoto(berkas);
    if (berkas.size > 40 * 1024 * 1024) return gagal("Fotonya terlalu besar", "Pilih foto di bawah 40 MB.", false);
    mulaiProses("Menyiapkan foto", "Mengecilkan ukuran supaya cepat terkirim.");
    try {
      kiriman = await kecilkan(berkas);
    } catch {
      if (no === giliran) { urlFoto = ""; gagal("Fotonya tidak bisa dibuka", "Pakai foto JPG, PNG, atau WebP. Foto HEIC dari iPhone perlu diubah ke JPG dulu.", false); }
      return;
    }
    if (no !== giliran) return;
    gantiFoto(kiriman);
    $("prosesFoto").src = urlFoto;
    kirim(no);
  }

  // Browser lama menolak opsi arah foto, dan Safari hanya bisa membuka HEIC lewat <img>.
  async function buka(berkas) {
    try {
      const b = await createImageBitmap(berkas, { imageOrientation: "from-image" });
      return { sumber: b, w: b.width, h: b.height, tutup: () => b.close() };
    } catch {
      const alamat = URL.createObjectURL(berkas), img = new Image();
      img.src = alamat;
      try { await img.decode(); } catch (e) { URL.revokeObjectURL(alamat); throw e; }
      return { sumber: img, w: img.naturalWidth, h: img.naturalHeight, tutup: () => URL.revokeObjectURL(alamat) };
    }
  }

  async function kecilkan(berkas) {
    const gambar = await buka(berkas);
    const skala = Math.min(1, SISI_MAKS / Math.max(gambar.w, gambar.h));
    const kanvas = el("canvas", { width: Math.round(gambar.w * skala), height: Math.round(gambar.h * skala) });
    const c = kanvas.getContext("2d");
    c.fillStyle = "#fff";
    c.fillRect(0, 0, kanvas.width, kanvas.height);
    c.imageSmoothingQuality = "high";
    c.drawImage(gambar.sumber, 0, 0, kanvas.width, kanvas.height);
    gambar.tutup();
    return new Promise((ok, tolak) => kanvas.toBlob((b) => (b ? ok(b) : tolak(new Error("kosong"))), "image/jpeg", 0.9));
  }

  function mulaiProses(judul, ket) {
    $("prosesFoto").src = urlFoto;
    $("prosesJudul").textContent = judul;
    $("prosesKet").textContent = ket;
    tampil("proses");
    maju(0.03);
  }

  function maju(nilai) {
    const marka = layar.proses.querySelector(".marka");
    marka.style.setProperty("--maju", nilai.toFixed(3));
    marka.style.setProperty("--lebar", `${marka.clientWidth}px`);
  }

  function kirim(no) {
    const isi = new FormData();
    isi.append("image", kiriman, "plat.jpg");
    const x = new XMLHttpRequest();
    permintaan = x;
    x.open("POST", "/detect");
    x.responseType = "json";
    x.timeout = 95000;
    $("prosesJudul").textContent = "Mengirim foto";
    $("prosesKet").textContent = "";
    x.upload.onprogress = (e) => {
      if (!e.lengthComputable || no !== giliran) return;
      maju(0.05 + (0.35 * e.loaded) / e.total);
      $("prosesKet").textContent = `${Math.round((100 * e.loaded) / e.total)}% terkirim`;
    };
    x.upload.onload = () => {
      if (no !== giliran) return;
      $("prosesJudul").textContent = "Membaca platnya";
      $("prosesKet").textContent = `Biasanya selesai dalam ${Math.max(1, Math.round(rataRata / 1000))} detik.`;
      const mulai = performance.now();
      clearInterval(maju.jam);
      maju.jam = setInterval(() => {
        const t = performance.now() - mulai;
        maju(0.4 + 0.55 * (1 - Math.exp(-t / rataRata)));
        if (t > rataRata * 3.5 + 3000) $("prosesKet").textContent = "Servernya sedang ramai, fotomu masih dalam antrean.";
      }, 200);
    };
    const putus = () => { if (no === giliran) { clearInterval(maju.jam); gagal("Tidak tersambung ke server", "Periksa koneksi internetmu, lalu coba lagi."); } };
    x.onerror = putus;
    x.ontimeout = putus;
    x.onload = () => {
      if (no !== giliran) return;
      clearInterval(maju.jam);
      permintaan = null;
      const balas = x.response;
      if (x.status === 200 && balas?.status === "success") {
        maju(1);
        hasil = balas;
        setTimeout(() => { if (no === giliran) { tampilkanHasil(0); simpan(balas.data.plate, balas.data.vehicle_region); umumkan(); susulkan(); } }, 260);
        return;
      }
      const e = balas?.error || {};
      const judul = { NO_PLATE: "Platnya belum ketemu", UNREADABLE: "Platnya terlihat, tapi belum terbaca" }[e.reason] || e.message || "Ada masalah di server";
      gagal(judul, e.hint || "Coba lagi sebentar lagi.");
    };
    x.send(isi);
  }

  // --- Hasil -----------------------------------------------------------------------------
  function gambarPlat(p) {
    const plat = el("span", { className: "plat plat-besar" });
    isiPlat(plat, p);
    return plat;
  }
  function isiPlat(wadah, p) {
    wadah.dataset.warna = p.type?.color || "putih";
    wadah.toggleAttribute("data-listrik", !!p.type?.electric);
    const nomor = el("span", { className: "plat-nomor" });
    let i = 0;
    [p.components.prefix, p.components.number, p.components.suffix].filter(Boolean).forEach((bagian, b) => {
      if (b) nomor.append(" ");
      for (const huruf of bagian) {
        const s = el("span", { textContent: huruf });
        s.style.setProperty("--i", i);
        const yakin = p.characters?.[i]?.confidence;
        if (yakin != null && yakin < 0.75) { s.className = "ragu"; s.title = `Model ragu dengan huruf ini (${Math.round(yakin * 100)}%)`; }
        nomor.append(s);
        i++;
      }
    });
    const v = p.valid_until;
    const masa = v ? `${String(v.month).padStart(2, "0")}.${String(v.year).slice(2)}` : "";
    wadah.classList.toggle("polos", !masa);
    wadah.replaceChildren(nomor, masa ? el("span", { className: "plat-masa", textContent: masa }) : "");
    wadah.setAttribute("aria-label", `Nomor plat ${p.formatted}`);
  }

  function tampilkanRincian(p) {
    const r = p.vehicle_region;
    $("hasilDaerah").textContent = r?.daerah || p.area?.name || "Daerahnya belum dikenal";
    $("hasilProvinsi").textContent = r?.provinsi || p.area?.province || "";
    const baris = [];
    if (r?.wilayah_samsat) {
      const peta = el("a", { href: `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(`${r.wilayah_samsat} ${r.alamat_samsat}`)}`, target: "_blank", rel: "noopener", textContent: "Buka di peta" });
      baris.push(["Samsat", el("span", {}, r.wilayah_samsat, el("br"), el("span", { textContent: `${r.alamat_samsat} ` }), peta)]);
    }
    if (p.area) baris.push([`Kode ${p.area.code}`, p.area.covers.join(", ")]);
    if (p.type) baris.push(["Jenis plat", `${p.type.label}${p.type.electric ? ", listrik" : ""}`]);
    if (p.category) baris.push(["Kendaraan", `${p.category.label} (perkiraan dari nomornya)`]);
    if (p.valid_until) baris.push(["Berlaku sampai", el("span", {}, p.valid_until.label, p.valid_until.expired ? el("span", { className: "lewat", textContent: "sudah lewat" }) : null)]);
    if (p.alternatives?.length && p.confidence < 0.9) baris.push(["Mungkin juga", p.alternatives.join(" atau ")]);
    $("hasilRincian").replaceChildren(...baris.flatMap(([k, v]) => [el("dt", { textContent: k }), el("dd", {}, v)]));
  }

  // samsat.info sesekali telat, dan hasil baca tidak menunggunya. Kantornya disusulkan di sini.
  function susulkan() {
    const milik = hasil, kurang = (milik.data.plates || []).filter((p) => p.area && p.components.suffix && !p.vehicle_region);
    if (!kurang.length) return;
    setTimeout(async () => {
      for (const p of kurang) {
        try {
          const r = (await (await fetch(`/lookup?plate=${encodeURIComponent(p.raw)}`)).json()).data?.vehicle_region;
          if (!r) continue;
          p.vehicle_region = r;
          if (p.raw === milik.data.plate.raw) { milik.data.vehicle_region = r; simpan(milik.data.plate, r); }
        } catch { return; }
      }
      if (hasil === milik && milik.aktif.vehicle_region) tampilkanRincian(milik.aktif);
    }, 1500);
  }

  function tampilkanHasil(indeks) {
    const { plates, plate } = hasil.data;
    const semua = plates?.length ? plates : [{ ...plate, vehicle_region: hasil.data.vehicle_region }];
    const p = semua[indeks];
    const foto = !!(urlFoto && p.polygon);
    layar.hasil.querySelector(".dua").classList.toggle("tanpa-foto", !foto);
    $("hasilBukti").hidden = !foto;
    $("hasilPotong").hidden = !p.crop;
    if (p.crop) $("hasilPotong").querySelector("img").src = p.crop;
    if (foto) {
      $("hasilFoto").src = urlFoto;
      $("hasilKotak").replaceChildren(...semua.filter((s) => s.polygon).map((s) => svgEl("polygon", { points: s.polygon.map((t) => t.join(",")).join(" "), class: s === p ? "" : "lain" })));
    }

    const persen = Math.round(p.confidence * 100);
    const tingkat = !foto ? "" : p.confidence >= 0.9 ? "hijau" : p.confidence >= 0.55 ? "kuning" : "merah";
    $("hasilYakin").hidden = !foto;
    $("hasilYakin").dataset.tingkat = tingkat;
    $("hasilYakin").querySelector("span").textContent = { hijau: `Yakin ${persen}%`, kuning: `Keyakinan ${persen}%, cek lagi hurufnya`, merah: `Masih ragu (${persen}%), cocokkan dengan fotonya` }[tingkat] || "";

    isiPlat($("hasilPlat"), p);
    tampilkanRincian(p);

    const lain = $("hasilLain");
    lain.hidden = semua.length < 2;
    if (semua.length > 1) {
      lain.replaceChildren(`${semua.length} plat di foto ini:`, ...semua.map((s, i) => {
        const b = el("button", { type: "button", onclick: () => tampilkanHasil(i) });
        const kecil = gambarPlat({ ...s, characters: null, valid_until: null });
        kecil.className = "plat plat-kecil";
        b.append(kecil);
        b.setAttribute("aria-pressed", String(i === indeks));
        return b;
      }));
    }
    $("hasilJson").textContent = JSON.stringify(hasil, (k, v) => (k === "crop" ? "(gambar base64)" : v), 2);
    hasil.aktif = p;
    if (layar.hasil.hidden) tampil("hasil");
  }

  function umumkan() {
    const p = hasil.data.plate;
    document.dispatchEvent(new CustomEvent("plat:hasil", { detail: { plat: p, foto: urlFoto } }));
  }

  // --- Ketik nomor -----------------------------------------------------------------------------
  const input = $("inputPlat"), ket = $("ketikKet");
  function rapikan(teks) {
    const bersih = teks.toUpperCase().replace(/[^A-Z0-9]/g, "");
    const m = bersih.match(/^([A-Z]{0,2})(\d{0,4})([A-Z]{0,3})/);
    return m ? [m[1], m[2], m[3]].filter(Boolean).join(" ") : "";
  }
  function petunjuk() {
    const kode = input.value.trim().match(/^[A-Z]{1,2}(?=\s|$)/)?.[0];
    const w = kode && wilayah.get(kode);
    ket.textContent = w ? `${kode} itu ${w.nama}` : kode && /\d/.test(input.value) ? `Kode ${kode} tidak terdaftar` : "";
  }
  input.addEventListener("input", () => {
    const diUjung = input.selectionEnd === input.value.length;
    if (diUjung) input.value = rapikan(input.value);
    petunjuk();
  });
  function bukaKetik(awal = "") {
    berhenti();
    tampil("ketik");
    input.value = awal;
    petunjuk();
    input.focus({ preventScroll: true });
    input.select();
  }
  async function cari(teks) {
    const no = ++giliran;
    if (!urai(teks)) { ket.textContent = "Formatnya kode, angka, lalu huruf. Contoh: BK 4272 AMQ"; input.focus(); return; }
    ket.textContent = "Mencari...";
    let balas;
    try {
      balas = await (await fetch(`/lookup?plate=${encodeURIComponent(teks)}`)).json();
    } catch {
      if (no === giliran) ket.textContent = "Tidak tersambung ke server. Coba lagi.";
      return;
    }
    if (no !== giliran) return;
    if (balas.status !== "success") { ket.textContent = [balas.error?.message, balas.error?.hint].filter(Boolean).join(". "); return; }
    gantiFoto(null);
    hasil = { ...balas, data: { plate: balas.data, vehicle_region: balas.data.vehicle_region, plates: [balas.data] } };
    tampilkanHasil(0);
    simpan(balas.data, balas.data.vehicle_region);
    umumkan();
  }
  $("formKetik").addEventListener("submit", (e) => { e.preventDefault(); cari(input.value); });

  // --- Kamera ---------------------------------------------------------------------------------------
  async function bukaKamera() {
    // Di ponsel, aplikasi kamera bawaan lebih tajam dan bisa zoom.
    if (matchMedia("(pointer: coarse)").matches || !navigator.mediaDevices?.getUserMedia) { $("fileKamera").click(); return; }
    berhenti();
    const no = giliran;
    tampil("kamera");
    try {
      const s = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment", width: { ideal: 1920 }, height: { ideal: 1080 } } });
      if (no !== giliran) { s.getTracks().forEach((t) => t.stop()); return; }
      aliran = s;
      video = el("video", { muted: true, playsInline: true, srcObject: s });
      $("bidikan").prepend(video);
      await video.play();
    } catch (e) {
      if (no !== giliran) return;
      kiriman = null;
      gantiFoto(null);
      gagal("Kameranya tidak bisa dibuka", e.name === "NotAllowedError" ? "Izinkan akses kamera di browser, atau pilih foto yang sudah ada." : "Tidak ada kamera yang bisa dipakai. Pilih foto yang sudah ada saja.", false);
    }
  }
  function jepret() {
    const v = video;
    if (!v?.videoWidth) return;
    const k = el("canvas", { width: v.videoWidth, height: v.videoHeight });
    k.getContext("2d").drawImage(v, 0, 0);
    k.toBlob((b) => pakaiFoto(b), "image/jpeg", 0.93);
  }

  // --- Riwayat di perangkat ----------------------------------------------------------------------------
  const baca = () => { try { return JSON.parse(localStorage.getItem(KUNCI)) || []; } catch { return []; } };
  function simpan(p, r) {
    const baru = [{ nomor: p.formatted, warna: p.type?.color || "putih", daerah: r?.daerah || p.area?.name || "" }, ...baca().filter((x) => x.nomor !== p.formatted)].slice(0, 8);
    try { localStorage.setItem(KUNCI, JSON.stringify(baru)); } catch { /* penyimpanan diblokir: riwayat memang opsional */ }
    tampilkanRiwayat();
  }
  function tampilkanRiwayat() {
    const isi = baca();
    $("riwayat").hidden = !isi.length;
    $("daftarRiwayat").replaceChildren(...isi.map((x) => {
      const plat = el("span", { className: "plat plat-kecil", textContent: x.nomor });
      plat.dataset.warna = x.warna;
      return el("li", {}, el("button", { type: "button", title: `Lihat lagi ${x.nomor}`, onclick: () => { bukaKetik(x.nomor); cari(x.nomor); } }, plat, el("span", { textContent: x.daerah })));
    }));
  }
  $("hapusRiwayat").addEventListener("click", () => { try { localStorage.removeItem(KUNCI); } catch { /* diblokir */ } tampilkanRiwayat(); });

  // --- Sambungan tombol -----------------------------------------------------------------------------------
  async function salin(tombol) {
    try { await navigator.clipboard.writeText(hasil.aktif.formatted); tombol.textContent = "Tersalin"; }
    catch { tombol.textContent = "Gagal menyalin"; }
    setTimeout(() => { tombol.textContent = "Salin nomor"; }, 1500);
  }
  const aksi = {
    kamera: bukaKamera,
    pilih: () => $("fileFoto").click(),
    ketik: () => bukaKetik(""),
    betulkan: () => bukaKetik(hasil.aktif.formatted),
    ulang,
    jepret,
    salin,
    "coba-lagi": () => { berhenti(); mulaiProses("Mengirim foto", ""); kirim(giliran); },
  };
  papan.addEventListener("click", async (e) => {
    const b = e.target.closest("button");
    if (!b) return;
    if (b.dataset.aksi) aksi[b.dataset.aksi]?.(b);
    else if (b.dataset.contoh) {
      b.disabled = true;
      try { await pakaiFoto(await (await fetch(b.dataset.contoh)).blob()); } finally { b.disabled = false; }
    }
  });
  for (const id of ["fileFoto", "fileKamera"]) $(id).addEventListener("change", (e) => pakaiFoto(e.target.files[0]));

  let kedalaman = 0;
  const adaBerkas = (e) => [...(e.dataTransfer?.types || [])].includes("Files");
  addEventListener("dragenter", (e) => { if (adaBerkas(e)) { e.preventDefault(); kedalaman++; papan.classList.add("seret"); } });
  addEventListener("dragover", (e) => { if (adaBerkas(e)) e.preventDefault(); });
  addEventListener("dragleave", (e) => { if (adaBerkas(e) && --kedalaman <= 0) { kedalaman = 0; papan.classList.remove("seret"); } });
  addEventListener("drop", (e) => {
    if (!adaBerkas(e)) return;
    e.preventDefault();
    kedalaman = 0;
    papan.classList.remove("seret");
    pakaiFoto([...e.dataTransfer.files].find((f) => f.type.startsWith("image/")) || e.dataTransfer.files[0]);
  });
  addEventListener("paste", (e) => {
    const f = [...(e.clipboardData?.files || [])].find((x) => x.type.startsWith("image/"));
    if (f) { e.preventDefault(); pakaiFoto(f); }
  });
  papan.addEventListener("keydown", (e) => { if (e.key === "Escape" && papan.dataset.layar !== "mulai") ulang(); });

  tampilkanRiwayat();
  fetch("/status").then((r) => r.json()).then((s) => { if (s.average_ms > 0) rataRata = Math.min(12000, Math.max(800, s.average_ms)); }).catch(() => {});

  // --- "Cara kerja" memakai foto pengguna setelah ada hasil ---------------------------------------------------
  function demoFoto(sumber, polygon) {
    const wadah = $("demoCari"), xs = polygon.map((t) => t[0]), ys = polygon.map((t) => t[1]);
    const gambar = wadah.querySelector("img"), kotak = wadah.querySelector(".demo-kotak");
    const atur = () => {
      // object-fit: cover memotong gambar, jadi posisi kotaknya dihitung ulang.
      const [w, h] = [wadah.clientWidth, wadah.clientHeight], [nw, nh] = [gambar.naturalWidth, gambar.naturalHeight], s = Math.max(w / nw, h / nh);
      const tx = Math.min(...xs) * nw * s, ty = Math.min(...ys) * nh * s, lw = (Math.max(...xs) - Math.min(...xs)) * nw * s, lh = (Math.max(...ys) - Math.min(...ys)) * nh * s;
      const sisaX = nw * s - w, sisaY = nh * s - h;
      const geserX = Math.min(Math.max(tx + lw / 2 - w / 2, 0), sisaX), geserY = Math.min(Math.max(ty + lh / 2 - h / 2, 0), sisaY);
      gambar.style.objectPosition = `${sisaX > 0 ? (100 * geserX) / sisaX : 50}% ${sisaY > 0 ? (100 * geserY) / sisaY : 50}%`;
      Object.assign(kotak.style, { left: `${tx - geserX - 7}px`, top: `${ty - geserY - 7}px`, width: `${lw + 14}px`, height: `${lh + 14}px` });
    };
    gambar.onload = atur;
    gambar.src = sumber;
  }
  const contohDemo = $("demoCari").querySelector("img");
  window.Terlihat.pantau($("demoCari"), (ya) => { if (ya && contohDemo.dataset.src && !contohDemo.src) demoFoto(contohDemo.dataset.src, [[0.669, 0.661], [0.87, 0.769]]); }, 500);

  document.addEventListener("plat:hasil", ({ detail: { plat, foto } }) => {
    if (!foto || !plat.polygon) return;
    demoFoto(foto, plat.polygon);
    if (plat.crop) $("demoLurus").replaceChildren(el("img", { src: plat.crop, alt: "Plat dari fotomu yang sudah diluruskan" }));
    $("demoAsal").querySelector("b").textContent = plat.components.prefix;
    demoBaca(plat.formatted);
  });

  const MIRIP = { B: "8", D: "0", O: "0", Q: "0", G: "6", S: "5", Z: "2", I: "1", T: "7", A: "4", 8: "B", 0: "O", 6: "G", 5: "S", 2: "Z", 1: "I", 7: "T", 4: "A", 3: "8", 9: "8", E: "F", F: "E", K: "X", X: "K", M: "N", N: "M", R: "K", W: "V", V: "Y", Y: "V", U: "V", L: "I", P: "F", H: "M", J: "U", C: "G" };
  function demoBaca(teks) {
    const salah = [...teks].map((h, i) => (h === " " ? -1 : i)).filter((i) => i >= 0);
    const a = salah[Math.floor(salah.length * 0.3)], b = salah[salah.length - 2];
    const baris = (keliru) => {
      const n = el("div", { className: "baris-baca" });
      [...teks].forEach((h, i) => { const s = el("span", { textContent: i === keliru ? MIRIP[h] || h : h }); s.style.setProperty("--i", i); if (i === keliru) { s.className = "keliru"; s.dataset.benar = h; } n.append(s); });
      return n;
    };
    const akhir = baris(-1);
    akhir.classList.add("sepakat");
    $("demoBaca").replaceChildren(baris(a), baris(b), baris(-1), akhir);
  }
  demoBaca("AG 2765 RBS");

  // --- Terminal yang terus mengetik ----------------------------------------------------------------------------
  const layarKetik = $("ketikJson");
  const CONTOH = [["AB 3512 XY", "Kota Yogyakarta", 0.98], ["DK 2871 FC", "Kabupaten Gianyar", 0.96], ["BK 1427 AMQ", "Kota Medan", 0.99]];
  if (layarKetik) {
    const diam = matchMedia("(prefers-reduced-motion: reduce)").matches;
    const isi = ([nomor, daerah, yakin]) => JSON.stringify({ status: "success", data: { plate: { formatted: nomor, confidence: yakin }, vehicle_region: { daerah } } }, null, 2);
    let ke = 0, huruf = 0, terlihat = false, jalan = false;
    const ketik = () => {
      if (!terlihat || document.hidden) { jalan = false; return; }
      const teks = isi(CONTOH[ke]);
      huruf += 1;
      layarKetik.textContent = teks.slice(0, huruf);
      if (huruf >= teks.length) { huruf = 0; ke = (ke + 1) % CONTOH.length; setTimeout(ketik, 3600); } else setTimeout(ketik, teks[huruf] === " " ? 4 : 26);
    };
    if (diam) layarKetik.textContent = isi(CONTOH[0]);
    else {
      const mulai = () => { if (terlihat && !jalan) { jalan = true; ketik(); } };
      window.Terlihat.pantau(layarKetik.closest(".terminal"), (ya) => { terlihat = ya; mulai(); }, 0);
      document.addEventListener("visibilitychange", mulai);
    }
  }
})();
