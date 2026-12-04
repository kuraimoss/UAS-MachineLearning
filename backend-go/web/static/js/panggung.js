// Panggung "lampu merah": kendaraan datang, menunggu, dibaca kamera, lalu jalan lagi.
// Berulang terus selama halaman terlihat. Semua gerak memakai transform saja.
(() => {
  "use strict";
  const jalan = document.getElementById("jalan");
  if (!jalan || !window.Kendaraan) return;

  const K = window.Kendaraan;
  const rombongan = document.getElementById("rombongan");
  const latar = document.getElementById("latar");
  const bidik = document.getElementById("bidik");
  const lampu = document.getElementById("lampu");
  const hitung = document.getElementById("hitung");
  const kamera = document.getElementById("kameraJalan");
  const tenang = matchMedia("(prefers-reduced-motion: reduce)");
  const wilayah = JSON.parse(document.getElementById("dataWilayah").textContent);

  // --- Acak -------------------------------------------------------------------
  const pilih = (a) => a[Math.floor(Math.random() * a.length)];
  const antara = (a, b) => a + Math.random() * (b - a);
  const bulat = (a, b) => Math.floor(antara(a, b + 1));
  const acak = (a) => a.map((v) => [Math.random(), v]).sort((p, q) => p[0] - q[0]).map((p) => p[1]);
  const HURUF = "ABCDEFGHJKLMNPRSTUVWXYZ";
  const seri = (n) => Array.from({ length: n }, () => pilih([...HURUF])).join("");
  let nomorUnik = 0;

  // Tiap rombongan memakai kode yang berbeda-beda supaya semua daerah kebagian tampil.
  let tumpukan = [];
  function kodeBerikut() {
    if (!tumpukan.length) tumpukan = acak(wilayah);
    return tumpukan.pop();
  }
  function platUntuk(jenis) {
    const w = kodeBerikut();
    const rentang = { motor: w.kode === "B" ? [3000, 6999] : [2000, 6999], truk: [9000, 9999], pikap: w.kode === "B" ? [9000, 9999] : [8000, 8999], angkot: [1000, 1999], bajaj: [1000, 1999], mobil: [1000, 1999] }[jenis];
    const niaga = jenis === "angkot" || jenis === "truk" || jenis === "bajaj";
    return {
      wilayah: w,
      nomor: `${w.kode} ${bulat(...rentang)} ${seri(Math.random() < 0.55 ? 2 : 3)}`,
      warna: niaga ? "kuning" : Math.random() < 0.3 ? "hitam" : "putih",
      masa: `${String(bulat(1, 12)).padStart(2, "0")}.${bulat(27, 31)}`,
      listrik: jenis === "mobil" && Math.random() < 0.18,
    };
  }

  const CAT = ["#e9ece7", "#e88a7c", "#7fb3c8", "#f2c879", "#9cc3a5", "#c9d3d8", "#d7876b", "#8fa8c9"];
  const CAT_MOTOR = ["#e2574a", "#3f7fa6", "#f0a9b4", "#4b575e", "#6db58b", "#f2b04a"];
  const JAKET = ["#4f8fb0", "#d98f4e", "#f5f1e8", "#c9584a", "#6d8f7c", "#e8b7c0", "#5b6f86"];
  const CELANA = ["#3c4f63", "#4a4238", "#5c7fa3", "#2f3a40"];
  const BAK = [["PULANG MALU", "TAK PULANG RINDU"], ["DOA IBU", "SEPANJANG JALAN"], ["ANAK ISTRI", "MENUNGGU DI RUMAH"], ["SABAR SEBENTAR", "REZEKI TAK TERTUKAR"]];

  function gambar(jenis) {
    const p = platUntuk(jenis);
    const id = `k${++nomorUnik}`;
    const isi = {
      mobil: () => K.mobil(p, { cat: pilih(CAT), kucing: Math.random() < 0.45 }),
      motor: () => {
        const gaya = pilih(["biasa", "kotak", "kuping", "balon", "biasa"]);
        const helm = pilih(["#f7c63d", "#2f9d62", "#f4f4ee", "#e2574a", "#3f7fa6", "#f0a9b4"]);
        return K.motor(p, { cat: pilih(CAT_MOTOR), jaket: gaya === "kotak" ? "#2f9d62" : pilih(JAKET), helm: gaya === "kotak" ? "#2f9d62" : helm, celana: pilih(CELANA), kotak: gaya === "kotak" ? pilih(["#e07b4f", "#f2b04a"]) : "", kuping: gaya === "kuping", balon: gaya === "balon" });
      },
      angkot: () => K.angkot(p, { id, cat: pilih(["#79bcd6", "#8cc7a1", "#f2b76b"]), teks: "#1c6b50", slogan: pilih(["UTAMAKAN SELAMAT", "AWAS NGEREM", "NGETEM SEBENTAR"]), trayek: String(bulat(1, 48)).padStart(2, "0") }),
      truk: () => { const t = pilih(BAK); return K.truk(p, { id, terpal: pilih(["#4d8fb3", "#d98246", "#6d8f7c"]), atas: t[0], bawah: t[1] }); },
      bajaj: () => K.bajaj(p, { cat: pilih(["#3d8fc0", "#e08a4c"]) }),
      pikap: () => K.pikap(p, { cat: pilih(["#dfe4e2", "#8fb2c4", "#e9d9b6"]) }),
    }[jenis]();
    return { isi, p };
  }

  // --- Perspektif ---------------------------------------------------------------
  // s = skala: 1 di dekat mata, mengecil ke arah cakrawala. Posisi layar linear terhadap s,
  // jadi semua garis jalan lurus dan bertemu di satu titik hilang.
  let W = 0, H = 0, u = 1, R = 0, yHilang = 0, yDekat = 0;
  const JAUH = 0.2;
  const titik = (x, s) => [W / 2 + x * R * s, yHilang + (yDekat - yHilang) * s];
  const tata = (x, s) => { const [px, py] = titik(x, s); return `translate(${px.toFixed(1)}px,${py.toFixed(1)}px) scale(${(s * u).toFixed(4)})`; };

  function formasi() {
    // Diambil dari tumpukan supaya satu rombongan selalu beragam.
    const tumpuk = [...acak(["mobil", "angkot", "truk", "bajaj", "pikap"]), ...acak(["mobil", "mobil", "angkot", "bajaj"])].reverse();
    const besar = () => tumpuk.pop() || "mobil";
    if (W < 620) {
      const pendek = () => { const i = tumpuk.findIndex((j) => j !== "truk" && j !== "angkot"); return tumpuk.splice(i, 1)[0]; }; // barisan depan tidak menutupi yang di belakang
      return [() => [[besar(), -0.46, 0.62], ["motor", 0.1, 0.68], [besar(), 0.56, 0.62], ["motor", -0.42, 1], [pendek(), 0.27, 1]],
              () => [["motor", -0.6, 0.67], [besar(), -0.04, 0.62], ["motor", 0.5, 0.68], [pendek(), -0.28, 1], ["motor", 0.42, 1]]][bulat(0, 1)]();
    }
    if (W < 1100) {
      return [["motor", -0.94, 0.62], [besar(), -0.36, 0.6], ["motor", 0.1, 0.63], [besar(), 0.62, 0.6], [besar(), -0.66, 1], ["motor", -0.16, 1], [besar(), 0.34, 1], ["motor", 0.82, 0.98]];
    }
    return pilih([ // ditulis sebagai fungsi supaya hanya susunan terpilih yang mengambil dari tumpukan
      () => [[besar(), -0.96, 0.6], ["motor", -0.52, 0.63], [besar(), -0.1, 0.6], ["motor", 0.34, 0.64], [besar(), 0.84, 0.6], ["motor", -1.0, 1], [besar(), -0.62, 1], ["motor", -0.22, 0.98], [besar(), 0.2, 1], ["motor", 0.58, 1], [besar(), 0.96, 0.98]],
      () => [["motor", -0.9, 0.63], [besar(), -0.42, 0.6], ["motor", 0.06, 0.64], [besar(), 0.46, 0.6], ["motor", 0.98, 0.63], [besar(), -0.92, 1], ["motor", -0.52, 1], [besar(), -0.1, 1], ["motor", 0.3, 0.98], [besar(), 0.7, 1], ["motor", 1.06, 1]],
    ])();
  }

  // --- Latar dan aspal -----------------------------------------------------------
  const kelir = { bukit: "#b9d7c4", bukit2: "#9cc5a8", daun: "#6fae83", daun2: "#5a9a72", batang: "#9a7350", dinding: ["#f4ead6", "#f6f3ea", "#e7d7c4", "#dbe8e4", "#f0dcc8"], atap: ["#c9674c", "#b95a43", "#d07a58"], toren: ["#e58a45", "#4d8fb3"] };

  // Pohon menjadi lapisan kecil sendiri, jadi latar yang lebar tidak digambar ulang saat daunnya bergoyang.
  const pohonLapis = (x, y, t, isi) => K.lapis(Math.round(x - t * 0.62), Math.round(y - t * 1.3), Math.round(t * 1.3), Math.round(t * 1.3), isi, "pohon", `transform-origin:${Math.round(t * 0.62)}px 100%`);
  const kelapa = (x, y, t) => pohonLapis(x, y, t,
    `<path d="M${x} ${y}q${t * 0.1} -${t * 0.5} ${t * 0.06} -${t}" stroke="${kelir.batang}" stroke-width="${t * 0.075}" fill="none" stroke-linecap="round"/>` +
    [-158, -128, -96, -62, -28].map((a) => { const r = (a * Math.PI) / 180, l = t * 0.46, ex = x + t * 0.06 + Math.cos(r) * l, ey = y - t + Math.sin(r) * l * 0.55 + t * 0.16; return `<path d="M${x + t * 0.06} ${y - t}Q${(x + ex) / 2 + t * 0.03} ${y - t - t * 0.2} ${ex} ${ey}Q${(x + ex) / 2 + t * 0.03} ${y - t - t * 0.03} ${x + t * 0.06} ${y - t}z" fill="${a % 4 ? kelir.daun2 : kelir.daun}"/>`; }).join(""));
  const pohon = (x, y, t) => pohonLapis(x, y, t, `<path d="M${x} ${y}v-${t * 0.5}" stroke="${kelir.batang}" stroke-width="${t * 0.1}" stroke-linecap="round"/><circle cx="${x}" cy="${y - t * 0.68}" r="${t * 0.34}" fill="${kelir.daun}"/><circle cx="${x - t * 0.2}" cy="${y - t * 0.5}" r="${t * 0.23}" fill="${kelir.daun2}"/><circle cx="${x + t * 0.22}" cy="${y - t * 0.52}" r="${t * 0.22}" fill="${kelir.daun2}"/>`);
  function rumah(x, y, w, i) {
    const h = w * 0.52, d = kelir.dinding[i % 5], a = kelir.atap[i % 3];
    return `<g><rect x="${x}" y="${y - h}" width="${w}" height="${h}" fill="${d}"/><path d="M${x - w * 0.08} ${y - h + 1}L${x + w * 0.16} ${y - h - w * 0.28}H${x + w * 0.84}L${x + w * 1.08} ${y - h + 1}z" fill="${a}"/>` +
      `<rect x="${x + w * 0.12}" y="${y - h * 0.72}" width="${w * 0.2}" height="${h * 0.32}" rx="2" fill="#7fa3b1"/><rect x="${x + w * 0.66}" y="${y - h * 0.72}" width="${w * 0.2}" height="${h * 0.32}" rx="2" fill="#7fa3b1"/><rect x="${x + w * 0.41}" y="${y - h * 0.66}" width="${w * 0.18}" height="${h * 0.66}" fill="#a5714e"/>` +
      (i % 2 ? `<g><path d="M${x + w * 0.9} ${y - h}v-${w * 0.34}M${x + w * 1.1} ${y - h}v-${w * 0.34}" stroke="#8a979c" stroke-width="2"/><rect x="${x + w * 0.86}" y="${y - h - w * 0.64}" width="${w * 0.28}" height="${w * 0.32}" rx="${w * 0.05}" fill="${kelir.toren[(i >> 1) % 2]}"/></g>` : "") + `</g>`;
  }

  function gambarLatar() {
    const h = 230, dasar = h - 2;
    const b = [], hidup = [];
    b.push(`<path d="M0 ${h}V120Q${W * 0.12} 40 ${W * 0.28} 108T${W * 0.6} 96T${W} 60V${h}z" fill="${kelir.bukit}"/>`);
    b.push(`<path d="M0 ${h}V168Q${W * 0.16} 110 ${W * 0.36} 160T${W * 0.72} 150T${W} 128V${h}z" fill="${kelir.bukit2}"/>`);
    const n = Math.ceil(W / 118);
    for (let i = 0; i < n; i++) {
      const x = i * 118 + ((i * 37) % 28) - 10;
      if (i % 3 === 2) hidup.push(i % 2 ? kelapa(x + 40, dasar, 112) : pohon(x + 40, dasar, 92));
      else b.push(rumah(x, dasar, 74 + ((i * 13) % 22), i));
      if (i % 4 === 1) hidup.push(pohon(x + 100, dasar, 56));
    }
    // Tiang listrik dengan kabel ruwet dan burung yang bertengger.
    const tiang = W < 620 ? [0.06, 0.94] : [0.05, 0.36, 0.67, 0.97];
    const kabel = [];
    for (let i = 0; i < tiang.length - 1; i++) {
      const a = tiang[i] * W, c = tiang[i + 1] * W;
      [[42, 34], [50, 46], [58, 38]].forEach(([y, l]) => kabel.push(`<path d="M${a} ${y}Q${(a + c) / 2} ${y + l} ${c} ${y}"/>`));
    }
    const burung = W < 620 ? [] : [0.14, 0.17, 0.83, 0.86].map((f, i) => { const s = tiang.findIndex((t) => t > f) - 1, a = tiang[s] * W, c = tiang[s + 1] * W, x = f * W, t = (x - a) / (c - a), y = 42 + 2 * t * (1 - t) * 34; return K.lapis(Math.round(x) - 14, Math.round(y) - 18, 28, 18, `<g transform="translate(${Math.round(x)} ${Math.round(y) - 1})"><ellipse cy="-5" rx="5.5" ry="4.600" fill="#4b575e"/><circle cx="${i % 2 ? -4 : 4}" cy="-10" r="3.300" fill="#4b575e"/><path d="M${i % 2 ? "-7-10l-4 1 4 1.200" : "7-10l4 1-4 1.200"}z" fill="#f2a63c"/></g>`, "tengger", `animation-delay:${-i * 1.3}s`); });
    b.push(`<g stroke="#5e6b72" stroke-width="1.400" fill="none" opacity=".75">${kabel.join("")}</g>`);
    b.push(tiang.map((t) => `<path d="M${t * W} ${h}V30M${t * W - 16} 42h32M${t * W - 12} 52h24" stroke="#7c888e" stroke-width="5" stroke-linecap="round"/>`).join(""));
    latar.innerHTML = K.lapis(0, 0, W, h, b.join("")) + hidup.join("") + burung.join("");
  }

  function gambarAspal() {
    const poli = (pts, isi) => `<polygon points="${pts.map((p) => p.map((v) => v.toFixed(1)).join(",")).join(" ")}" fill="${isi}"/>`;
    const pita = (x1, x2, s1, s2, isi) => poli([titik(x1, s1), titik(x2, s1), titik(x2, s2), titik(x1, s2)], isi);
    const b = [`<rect y="${titik(0, JAUH)[1]}" width="${W}" height="${H}" fill="#9cc79b"/>`];
    b.push(pita(-1.62, 1.62, JAUH, 1.3, "#d9ddd5"), pita(-1.3, 1.3, JAUH, 1.3, "#69747b"));
    // Pinggiran trotoar hitam-putih.
    let s = JAUH, i = 0;
    while (s < 1.3) { const t = s * 1.13; [-1, 1].forEach((k) => b.push(pita(k * 1.3, k * 1.36, s, t, i % 2 ? "#3b454b" : "#f4f6f3"))); s = t; i++; }
    // Marka putus-putus, lalu zebra cross dan garis henti di depan barisan.
    for (const x of W < 620 ? [0] : [-0.43, 0.43]) { let a = 0.56; while (a < 1.3) { b.push(pita(x - 0.012, x + 0.012, a, a * 1.1, "#f7c63d")); a *= 1.22; } }
    for (let x = -1.24; x < 1.2; x += 0.16) b.push(pita(x, x + 0.085, 0.375, 0.455, "#f1f4f1"));
    b.push(pita(-1.28, 1.28, 0.485, 0.505, "#f1f4f1"));
    jalan.querySelector(".aspal").innerHTML = `<svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" focusable="false">${b.join("")}</svg>`;
  }

  // --- Daur lampu lalu lintas ------------------------------------------------------
  let armada = [], daur = 0, terlihat = true, wLama = 0;
  const jeda = (ms, no) => new Promise((ok) => {
    let sisa = ms, dulu = performance.now();
    (function cek() {
      const kini = performance.now();
      if (terlihat && !document.hidden) sisa -= Math.min(kini - dulu, 250);
      dulu = kini;
      if (sisa <= 0 || no !== daur) ok(); else setTimeout(cek, Math.min(120, Math.max(16, sisa)));
    })();
  });
  const nyala = (w) => { lampu.dataset.warna = w; jalan.dataset.lampu = w; };

  // Rombongan berikutnya dirakit satu kendaraan per giliran saat lampu merah, dalam keadaan
  // tersembunyi. Kalau dirakit sekaligus saat lampu berganti, HP yang lemah akan tersentak.
  let antrean = [];
  function rakit([jenis, x, s]) {
    const { isi, p } = gambar(jenis);
    const el = document.createElement("div");
    el.className = `kendaraan ${jenis} antre`;
    el.style.zIndex = Math.round(s * 100);
    el.style.setProperty("--getar", `${antara(-0.6, 0).toFixed(2)}s`);
    if (Math.random() < 0.3) el.classList.add("belok");
    el.innerHTML = isi;
    el.style.transform = tata(x, s);
    rombongan.append(el);
    return { el, p, x, s, jenis };
  }
  const susunan = () => formasi().sort((a, b) => a[2] - b[2]);
  async function siapkanBerikutnya(no) {
    const rencana = susunan();
    for (const r of rencana) { await jeda(180, no); if (no !== daur) return; antrean.push(rakit(r)); }
  }

  function datangkan(langsung) {
    armada.forEach((k) => k.el.remove());
    armada = antrean.length ? antrean : susunan().map(rakit);
    antrean = [];
    armada.forEach((k, i) => {
      k.el.classList.remove("antre");
      if (langsung) return;
      const dari = 1.75 + (1 - k.s) * 0.5;
      k.el.animate([{ transform: tata(k.x * 0.94, dari) }, { transform: tata(k.x, k.s * 0.985), offset: 0.86 }, { transform: tata(k.x, k.s) }], { duration: k.jenis === "motor" ? 1500 : 2100, delay: i * 130, easing: "cubic-bezier(.16,.8,.3,1)", fill: "backwards" });
    });
  }

  function berangkat() {
    let akhir = 0;
    [...armada].sort((a, b) => a.s - b.s || (a.jenis === "motor" ? -1 : 1)).forEach((k, i) => {
      const lama = k.jenis === "motor" ? 1900 : k.jenis === "truk" ? 2900 : 2400;
      const tunda = i * 170 + (k.jenis === "motor" ? 0 : 160);
      k.el.classList.add("jalan-terus");
      const g = k.el.animate([{ transform: tata(k.x, k.s), opacity: 1 }, { opacity: 1, offset: 0.8 }, { transform: tata(k.x * 0.86, JAUH * 0.9), opacity: 0 }], { duration: lama, delay: tunda, easing: "cubic-bezier(.5,.02,.75,.7)", fill: "forwards" });
      g.onfinish = () => k.el.remove();
      akhir = Math.max(akhir, lama + tunda);
    });
    return akhir;
  }

  // Kamera memilih plat yang benar-benar terlihat, tidak tertutup kendaraan di depannya.
  function tampak(k) {
    const r = k.el.querySelector(".plat-mini").getBoundingClientRect(), j = jalan.getBoundingClientRect();
    if (r.left < j.left + 8 || r.right > j.right - 8) return null;
    const halang = armada.some((m) => m !== k && m.s > k.s + 0.05 && (() => { const g = m.el.querySelector(".gambar").getBoundingClientRect(), balon = m.el.querySelector(".balon")?.getBoundingClientRect();
      const b = { left: Math.min(g.left, balon?.left ?? g.left), right: Math.max(g.right, balon?.right ?? g.right), top: Math.min(g.top, balon?.top ?? g.top), width: g.width, height: g.height }; return r.left < b.right - b.width * 0.1 && r.right > b.left + b.width * 0.1 && r.bottom > b.top + b.height * 0.12; })());
    return halang ? null : { x: r.left - j.left + r.width / 2, y: r.top - j.top + r.height / 2, w: r.width, h: r.height };
  }

  function tunjuk(k) {
    const t = tampak(k);
    if (!t) return false;
    const w = Math.round(t.w + 22), h = Math.round(t.h + 18);
    bidik.style.width = `${w}px`;
    bidik.style.height = `${h}px`;
    bidik.style.transform = `translate(${t.x - w / 2}px,${t.y - h / 2}px)`;
    const label = bidik.querySelector("span");
    label.textContent = `${k.p.wilayah.kode}: ${k.p.wilayah.nama}`;
    const lebar = label.offsetWidth / 2 + 8;
    label.style.setProperty("--geser", `${Math.min(0, W - t.x - lebar) + Math.max(0, lebar - t.x)}px`);
    bidik.classList.add("ada");
    const pusat = kamera.getBoundingClientRect(), j = jalan.getBoundingClientRect();
    const dx = t.x + j.left - (pusat.left + pusat.width / 2), dy = t.y + j.top - (pusat.top + pusat.height / 2), l = Math.hypot(dx, dy) || 1;
    kamera.style.setProperty("--mx", `${((dx / l) * 6).toFixed(1)}px`);
    kamera.style.setProperty("--my", `${((dy / l) * 5).toFixed(1)}px`);
    kamera.style.setProperty("--putar", `${((dx / l) * 9).toFixed(1)}deg`);
    return true;
  }

  async function putar() {
    const no = ++daur;
    let pertama = true;
    while (no === daur) {
      nyala("merah");
      datangkan(pertama);
      if (!pertama) await jeda(armada.length * 130 + 1500, no);
      pertama = false;
      siapkanBerikutnya(no);
      const sasaran = acak(armada).filter(tampak).slice(0, W < 620 ? 3 : 5);
      let sisa = sasaran.length * 2 + 2;
      hitung.textContent = sisa;
      for (const k of sasaran) {
        if (no !== daur) return;
        tunjuk(k);
        await jeda(1000, no); hitung.textContent = Math.max(0, --sisa);
        await jeda(1000, no); hitung.textContent = Math.max(0, --sisa);
      }
      bidik.classList.remove("ada");
      nyala("kuning");
      await jeda(1000, no); hitung.textContent = Math.max(0, --sisa);
      await jeda(600, no);
      if (no !== daur) return;
      nyala("hijau"); hitung.textContent = "";
      await jeda(berangkat() - 500, no);
    }
  }

  function ukur() {
    const r = jalan.getBoundingClientRect();
    W = Math.round(r.width); H = Math.round(r.height);
    u = Math.min(1.12, Math.max(0.66, W / 1300));
    R = W < 620 ? W * 0.66 : Math.min(W * 0.47, 760);
    yHilang = -H * 0.14; yDekat = H * 0.95;
    latar.style.setProperty("--naik", `${H - titik(0, JAUH)[1]}px`);
    gambarLatar(); gambarAspal();
  }

  function mulai() {
    ukur(); wLama = W;
    daur++; // hentikan daur lama beserta rombongan yang sedang dirakit
    antrean = []; armada = []; rombongan.textContent = "";
    if (tenang.matches) { nyala("merah"); datangkan(true); const k = armada.find(tampak); if (k) tunjuk(k); return; }
    putar();
  }

  window.Terlihat.pantau(jalan, (ya) => { terlihat = ya; }, 80);
  // Lampu sein cukup dua kali per detik, jadi tidak perlu animasi yang jalan tiap bingkai.
  setInterval(() => { if (terlihat && !document.hidden && !tenang.matches) rombongan.classList.toggle("nyala"); }, 420);
  let t;
  addEventListener("resize", () => { clearTimeout(t); t = setTimeout(() => { if (Math.abs(jalan.clientWidth - wLama) > 2) { bidik.classList.remove("ada"); mulai(); } }, 180); });
  tenang.addEventListener("change", mulai);

  // Hasil baca yang berhasil dirayakan: semua klakson, lampu langsung hijau.
  document.addEventListener("plat:hasil", () => {
    armada.forEach((k, i) => setTimeout(() => {
      if (!k.el.isConnected) return;
      const tin = document.createElement("b");
      tin.className = "klakson"; tin.textContent = k.jenis === "motor" ? "tin!" : k.jenis === "truk" ? "telolet!" : "tiin!";
      k.el.append(tin); setTimeout(() => tin.remove(), 1200);
    }, i * 90));
  });

  (document.fonts?.ready || Promise.resolve()).then(mulai);
})();
