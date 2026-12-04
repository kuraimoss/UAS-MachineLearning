// Peta kode plat: bisa didekati per pulau, dicari, dan selalu ada yang bergerak di lautnya.
(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const peta = $("petaSvg"), laut = $("laut");
  if (!peta) return;

  const wilayah = JSON.parse($("dataWilayah").textContent);
  const kartu = $("kartuKode"), tombolPulau = [...$("pilihPulau").querySelectorAll("button")], cari = $("cariKode");
  const tenang = matchMedia("(prefers-reduced-motion: reduce)");
  const NS = "http://www.w3.org/2000/svg";
  const s = (tag, atr = {}, isi = "") => { const n = document.createElementNS(NS, tag); for (const k in atr) n.setAttribute(k, atr[k]); if (isi) n.innerHTML = isi; return n; };

  // Bingkai tiap pulau: bujur barat, lintang utara, bujur timur, lintang selatan.
  const BINGKAI = {
    "": [94.2, 7, 141.8, -11.4],
    Sumatra: [94.6, 6.4, 109.2, -6.6],
    Jawa: [104.9, -5.3, 114.9, -9.1],
    Kalimantan: [107.8, 5, 119.6, -4.6],
    Sulawesi: [117.6, 4.8, 127, -6.4],
    "Bali dan Nusa Tenggara": [114, -7.3, 125.4, -11.2],
    Maluku: [124, 3.4, 135, -9],
    Papua: [129.6, 1.4, 141.6, -9.4],
  };
  let data, aktif = "", terpilih = null, kotak = null, animasi = 0, tanda = [];
  const X = (lon) => (lon - data.lon0) * data.skala, Y = (lat) => (data.lat0 - lat) * data.skala;

  function bingkai(nama) {
    const [a, b, c, d] = BINGKAI[nama];
    let x = X(a), y = Y(b), w = X(c) - x, h = Y(d) - y;
    const rasio = laut.clientWidth / laut.clientHeight;
    // Perluas bingkai supaya mengisi wadah tanpa memotong pulaunya.
    if (w / h < rasio) { const baru = h * rasio; x -= (baru - w) / 2; w = baru; } else { const baru = w / rasio; y -= (baru - h) / 2; h = baru; }
    return [x, y, w, h];
  }
  function pasang([x, y, w, h], bergerak) {
    kotak = [x, y, w, h];
    peta.setAttribute("viewBox", kotak.map((v) => v.toFixed(2)).join(" "));
    const k = w / laut.clientWidth; // satuan peta per piksel layar
    peta.style.setProperty("--k", k);
    if (bergerak) return;
    // Di tampilan jauh kode-kode Jawa terlalu rapat, jadi sebagian cukup berupa titik.
    const taruh = [];
    for (const t of [...tanda].sort((a, b) => (b.w === terpilih) - (a.w === terpilih) || b.besar - a.besar)) {
      const px = (t.x - x) / k, py = (t.y - y) / k, lw = t.w.kode.length > 1 ? 40 : 30;
      const r = [px - lw / 2, py - 15, px + lw / 2, py + 15];
      const bentrok = t.w !== terpilih && taruh.some((q) => r[0] < q[2] + 2 && r[2] > q[0] - 2 && r[1] < q[3] + 2 && r[3] > q[1] - 2);
      t.n.classList.toggle("titik", bentrok);
      if (!bentrok) taruh.push(r);
    }
  }
  // Plat selalu digambar di atas titik, dan yang terpilih di atas semuanya.
  function tumpuk() {
    const induk = tanda[0]?.n.parentNode, urut = (t) => (t.w === terpilih ? 2 : t.n.classList.contains("titik") ? 0 : 1);
    if (induk) induk.append(...[...tanda].sort((a, b) => urut(a) - urut(b)).map((t) => t.n));
  }
  function dekati(nama, lama = 900) {
    aktif = nama;
    tombolPulau.forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.pulau === nama)));
    laut.dataset.pulau = nama;
    const dari = kotak || bingkai(""), ke = bingkai(nama), mulai = performance.now(), no = ++animasi;
    if (tenang.matches || !kotak) { pasang(ke); tumpuk(); return; }
    langit.classList.add("sembunyi");
    (function langkah(t) {
      if (no !== animasi) return;
      const p = Math.min(1, (t - mulai) / lama), e = p < 0.5 ? 4 * p ** 3 : 1 - (-2 * p + 2) ** 3 / 2;
      pasang(dari.map((v, i) => v + (ke[i] - v) * e), p < 1);
      if (p < 1) requestAnimationFrame(langkah); else { tumpuk(); jalankan(); }
    })(mulai);
  }

  function pilihKode(w, denganPulau) {
    terpilih = w;
    tanda.forEach((t) => { t.n.classList.toggle("pilih", t.w === w); t.n.setAttribute("aria-pressed", String(t.w === w)); });
    if (denganPulau && aktif !== w.pulau) dekati(w.pulau); else { pasang(kotak); const fokus = document.activeElement; tumpuk(); fokus?.focus?.({ preventScroll: true }); }
    kartu.hidden = false;
    kartu.innerHTML = '<span class="plat plat-kecil" data-warna="putih"></span><div><b></b><em></em><p></p></div><button type="button" aria-label="Tutup keterangan">&times;</button>';
    kartu.querySelector(".plat").textContent = w.kode;
    kartu.querySelector("b").textContent = w.nama;
    kartu.querySelector("em").textContent = w.provinsi === w.nama ? w.pulau : w.provinsi;
    kartu.querySelector("p").textContent = w.cakupan.join(", ");
    kartu.querySelector("button").onclick = tutup;
  }
  function tutup() { terpilih = null; kartu.hidden = true; tanda.forEach((t) => { t.n.classList.remove("pilih"); t.n.setAttribute("aria-pressed", "false"); }); pasang(kotak); }

  const KAPAL = '<svg class="kapal" viewBox="-24 -20 48 36" width="48" height="36"><path d="M-17 2h34l-5 9h-24z" fill="#fff"/><path d="M-17 2h34l-1.200 2.400h-31.600z" fill="#d9452f"/><rect x="-10" y="-6" width="18" height="8" rx="1.500" fill="#f4f6f3"/><path d="M-7-3.500h3M-2-3.500h3M3-3.500h3" stroke="#5e8797" stroke-width="2.200"/><rect x="-5" y="-12" width="5" height="6" fill="#f7c63d"/><path d="M-22 12q4-3 8 0t8 0 8 0 8 0 8 0" fill="none" stroke="#fff" stroke-width="1.800" stroke-linecap="round" opacity=".8"/></svg><i class="asap"></i>';
  const PESAWAT = '<svg viewBox="-24 -18 48 36" width="48" height="36"><path d="M-16 0c0-2 2-3 5-3h18c5 0 9 1.500 9 3s-4 3-9 3h-18c-3 0-5-1-5-3z" fill="#fff"/><path d="M1-2-6-14h4L9-2zM1 2-6 14h4L9 2z" fill="#e5ece9"/><path d="M-12-1-17-7h3.500l5 6zM-12 1-17 7h3.500l5-6z" fill="#1c6b50"/></svg>';
  // Jalur kapal dan pesawat dalam bujur/lintang.
  const JALUR = [
    { isi: KAPAL, rute: "kapal", lama: 46, titik: [[106.8, -5.2], [109, -4.6], [112, -5.4], [115.4, -5.6], [118.2, -5.1]] },
    { isi: KAPAL, rute: "kapal", lama: 58, titik: [[120.8, -6.2], [124, -6.4], [127.4, -4.6], [130, -5], [133, -5.4]] },
    { isi: KAPAL, rute: "kapal", lama: 52, titik: [[105.2, 0.6], [107, 1.8], [107.8, 0], [107.2, -1.8], [105.4, -4.2]] },
    { isi: PESAWAT, rute: "pesawat", lama: 34, titik: [[95.4, 5.4], [103, 4.6], [112, 5], [121, 2.6], [130, 1.6], [140.6, -2.6]] },
    { isi: PESAWAT, rute: "pesawat", lama: 40, titik: [[140.4, -8.4], [131, -9.6], [122, -9.4], [113, -9.8], [103, -8], [97, -1]] },
  ];
  let penumpang = [];
  const langit = document.createElement("div");
  langit.className = "lintasan";
  langit.setAttribute("aria-hidden", "true");

  function gambarJalur(g) {
    penumpang = JALUR.map((j, i) => {
      const t = j.titik.map(([a, b]) => [X(a), Y(b)]);
      let d = `M${t[0]}`;
      for (let k = 1; k < t.length; k++) { const a = t[k - 1], b = t[k], c = t[k + 1] || b, z = t[k - 2] || a; d += `C${a[0] + (b[0] - z[0]) / 6} ${a[1] + (b[1] - z[1]) / 6} ${b[0] - (c[0] - a[0]) / 6} ${b[1] - (c[1] - a[1]) / 6} ${b[0]} ${b[1]}`; }
      const garis = s("path", { d, class: `rute-${j.rute}` });
      g.append(garis);
      const n = document.createElement("div");
      n.className = `penumpang ${j.rute}`;
      n.innerHTML = j.isi;
      langit.append(n);
      // Contoh titik di sepanjang jalur, sekali saja; posisi layarnya dihitung ulang saat peta didekati.
      const L = garis.getTotalLength(), N = 48;
      const contoh = Array.from({ length: N + 1 }, (_, q) => { const p = garis.getPointAtLength((L * q) / N); return [p.x, p.y]; });
      return { ...j, n, contoh, awal: i * 0.23, jalan: null };
    });
  }

  // Posisi dijadikan keyframes, jadi geraknya dijalankan GPU tanpa menyentuh gambar peta.
  function jalankan() {
    if (tenang.matches || !kotak) return;
    const k = kotak[2] / laut.clientWidth, [x0, y0] = kotak;
    for (const p of penumpang) {
      const layar = p.contoh.map(([x, y]) => [(x - x0) / k, (y - y0) / k]), N = layar.length - 1, kapal = p.rute === "kapal";
      const langkah = [];
      const tambah = (q, f, mundur) => {
        const a = layar[Math.max(0, q - 1)], b = layar[Math.min(N, q + 1)], dx = (b[0] - a[0]) * (mundur ? -1 : 1), dy = (b[1] - a[1]) * (mundur ? -1 : 1);
        const hadap = kapal ? `scaleX(${dx < 0 ? -1 : 1})` : `rotate(${((Math.atan2(dy, dx) * 180) / Math.PI).toFixed(1)}deg)`;
        const tepi = Math.min(1, Math.min(q, N - q) / (kapal ? 1 : 3));
        langkah.push({ offset: f, transform: `translate(${layar[q][0].toFixed(1)}px,${layar[q][1].toFixed(1)}px) ${hadap}`, opacity: tepi });
      };
      if (kapal) { for (let q = 0; q <= N; q++) tambah(q, (0.5 * q) / N, false); for (let q = N; q >= 0; q--) tambah(q, 0.5 + (0.5 * (N - q)) / N, true); } // pulang-pergi
      else for (let q = 0; q <= N; q++) tambah(q, q / N, false);
      const lama = p.lama * 1000 * (kapal ? 2 : 1), kini = p.jalan ? p.jalan.currentTime : p.awal * lama;
      p.jalan?.cancel();
      p.jalan = p.n.animate(langkah, { duration: lama, iterations: Infinity });
      p.jalan.currentTime = kini;
      if (!terlihat) p.jalan.pause();
    }
    langit.classList.remove("sembunyi");
  }
  let terlihat = false;
  const hidupkan = () => penumpang.forEach((p) => (terlihat && !document.hidden ? p.jalan?.play() : p.jalan?.pause()));

  async function siapkan() {
    data = await (await fetch(peta.dataset.sumber)).json();
    peta.append(s("path", { d: data.sekitar, class: "sekitar" }), s("path", { d: data.indonesia, class: "pantai" }), s("path", { d: data.indonesia, class: "darat" }));
    const gJalur = s("g"), gTanda = s("g");
    peta.append(gJalur, gTanda);
    peta.after(langit);
    gambarJalur(gJalur);
    const UTAMA = { B: 9, BK: 8, L: 7, DK: 7, DD: 7, D: 6, AB: 6, BG: 5, KB: 5, KT: 5, PA: 5, H: 5, BL: 4, BM: 4 };
    tanda = wilayah.map((w) => {
      const x = X(w.lon), y = Y(w.lat), lw = w.kode.length > 1 ? 38 : 28;
      const n = s("g", { class: "tanda", role: "button", tabindex: "0", "aria-pressed": "false", "aria-label": `${w.kode}, ${w.nama}`, transform: `translate(${x.toFixed(2)} ${y.toFixed(2)})` },
        `<g class="tanda-isi"><circle class="sentuh" r="17"/><circle class="bulat" r="5"/><g class="tanda-plat"><rect x="${-lw / 2}" y="-13" width="${lw}" height="26" rx="5"/><rect class="tepi" x="${-lw / 2 + 2}" y="-11" width="${lw - 4}" height="22" rx="3.500"/><text y="7" text-anchor="middle">${w.kode}</text></g></g>`);
      const buka = () => pilihKode(w, aktif === "" );
      n.addEventListener("click", buka);
      n.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); buka(); } });
      gTanda.append(n);
      return { w, n, x, y, besar: UTAMA[w.kode] || 1 };
    });
    pasang(bingkai(""));
    tumpuk();
    jalankan();
    if (siapkan.tunda) { const f = siapkan.tunda; siapkan.tunda = null; f(); }
  }
  const nanti = (f) => { if (data && tanda.length) f(); else { siapkan.tunda = f; mulai(); } };
  let dimulai = false;
  function mulai() { if (!dimulai) { dimulai = true; siapkan().catch(() => { dimulai = false; }); } }

  window.Terlihat.pantau(laut, (ya) => { terlihat = ya; if (ya) mulai(); hidupkan(); }, 200);
  document.addEventListener("visibilitychange", hidupkan);
  let jam;
  addEventListener("resize", () => { clearTimeout(jam); jam = setTimeout(() => { if (data && tanda.length) { pasang(bingkai(aktif)); jalankan(); } }, 150); });

  $("pilihPulau").addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) nanti(() => { tutup(); dekati(b.dataset.pulau); }); });
  addEventListener("keydown", (e) => { if (e.key === "Escape" && terpilih && laut.contains(document.activeElement)) tutup(); });

  cari.addEventListener("input", () => {
    const q = cari.value.trim().toLowerCase();
    if (!q) { nanti(() => { tutup(); dekati(""); }); return; }
    const skor = (w) => (w.kode.toLowerCase() === q ? 100 : 0) + Math.max(0, ...[w.nama, w.provinsi, ...w.cakupan].map((t) => { const i = t.toLowerCase().indexOf(q); return i === 0 ? 60 : i > 0 && t[i - 1] === " " ? 40 : i > 0 ? 10 : 0; }));
    const temu = wilayah.map((w) => [skor(w), w]).filter((r) => r[0] > 0).sort((a, b) => b[0] - a[0])[0];
    nanti(() => {
      if (temu) pilihKode(temu[1], true);
      else { tutup(); kartu.hidden = false; kartu.innerHTML = "<p></p>"; kartu.firstChild.textContent = `Belum ada yang cocok dengan "${cari.value.trim()}".`; }
    });
  });

  // Hasil baca ikut ditandai di peta, tanpa menggeser halaman.
  document.addEventListener("plat:hasil", ({ detail }) => { const w = wilayah.find((x) => x.kode === detail.plat.components.prefix); if (w) nanti(() => pilihKode(w, true)); });
})();
