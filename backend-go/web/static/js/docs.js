(() => {
  "use strict";
  const $ = (s, n = document) => n.querySelector(s), $$ = (s, n = document) => [...n.querySelectorAll(s)];

  // Warna JSON tanpa innerHTML, jadi isi jawaban server tidak pernah dianggap HTML.
  function warnai(wadah, teks) {
    const pola = /("(?:\\.|[^"\\])*")(\s*:)?|-?\d+(?:\.\d+)?(?:e[+-]?\d+)?|\b(?:true|false|null)\b/gi;
    const isi = document.createDocumentFragment();
    let akhir = 0;
    for (const m of teks.matchAll(pola)) {
      isi.append(teks.slice(akhir, m.index));
      const s = document.createElement("span");
      s.className = m[2] ? "k" : m[1] ? "t" : "n";
      s.textContent = m[1] || m[0];
      isi.append(s, m[2] || "");
      akhir = m.index + m[0].length;
    }
    isi.append(teks.slice(akhir));
    wadah.replaceChildren(isi);
  }
  $$("code.json").forEach((c) => warnai(c, c.textContent));

  // Tab bahasa
  $$("[data-tab]").forEach((kotak) => {
    const tab = $$("[role=tab]", kotak), isi = $$("[role=tabpanel]", kotak);
    const pilih = (i) => tab.forEach((t, k) => { t.setAttribute("aria-selected", String(k === i)); t.tabIndex = k === i ? 0 : -1; isi[k].hidden = k !== i; });
    tab.forEach((t, i) => {
      t.id = `tab-${i}`; isi[i].id = `isi-${i}`; t.setAttribute("aria-controls", isi[i].id); isi[i].setAttribute("aria-labelledby", t.id);
      t.addEventListener("click", () => pilih(i));
      t.addEventListener("keydown", (e) => {
        const arah = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
        if (arah) { const n = (i + arah + tab.length) % tab.length; pilih(n); tab[n].focus(); }
      });
    });
  });

  document.addEventListener("click", async (e) => {
    const b = e.target.closest(".salin");
    if (!b) return;
    const sumber = b.dataset.salin ? $(b.dataset.salin) : $("pre:not([hidden]) code", b.closest(".kode"));
    try { await navigator.clipboard.writeText(sumber.textContent); b.textContent = "Tersalin"; } catch { b.textContent = "Gagal"; }
    setTimeout(() => { b.textContent = "Salin"; }, 1400);
  });

  // Keadaan mesin, diperbarui selama halaman dibuka
  const status = $("#statusMesin");
  async function periksa() {
    if (document.hidden) return;
    try {
      const s = await (await fetch("/status")).json();
      status.dataset.keadaan = s.state;
      const rata = s.average_ms ? `, rata-rata ${(s.average_ms / 1000).toLocaleString("id-ID", { maximumFractionDigits: 1 })} detik per foto` : "";
      $("span", status).textContent = { ready: s.queue ? `sibuk, ${s.queue} foto dalam antrean` : `siap${rata}`, loading: "sedang dinyalakan", down: "sedang bermasalah" }[s.state] || s.state;
    } catch { status.dataset.keadaan = "down"; $("span", status).textContent = "tidak tersambung"; }
  }
  periksa();
  setInterval(periksa, 10000);

  // Coba langsung
  function coba(form, kirim) {
    const ket = $(".coba-ket", form), pre = $("pre", form), tombol = $("button", form);
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      tombol.disabled = true; ket.textContent = "Mengirim..."; pre.hidden = true;
      const t = performance.now();
      try {
        const r = await kirim();
        const j = await r.json();
        ket.textContent = `HTTP ${r.status}, ${((performance.now() - t) / 1000).toLocaleString("id-ID", { maximumFractionDigits: 2 })} detik`;
        warnai($("code", pre), JSON.stringify(j, (k, v) => (k === "crop" && v ? `${v.slice(0, 40)}...` : v), 2));
        pre.hidden = false;
      } catch { ket.textContent = "Tidak tersambung ke server. Coba lagi."; }
      tombol.disabled = false;
    });
  }
  coba($("#cobaDetect"), () => { const f = new FormData(); f.append("image", $("#cobaFile").files[0]); return fetch("/detect", { method: "POST", body: f }); });
  coba($("#cobaLookup"), () => fetch(`/lookup?plate=${encodeURIComponent($("#cobaPlat").value)}`));

  // Tandai bagian yang sedang dibaca
  const bagian = $$(".docs-utama section"), tautan = new Map($$(".docs-isi a[href^='#']").map((a) => [a.hash.slice(1), a]));
  let terjadwal = false;
  const tandai = () => {
    terjadwal = false;
    const kini = bagian.filter((s) => s.getBoundingClientRect().top < innerHeight * 0.28).pop() || bagian[0];
    tautan.forEach((a, id) => a.classList.toggle("kini", id === kini.id));
  };
  addEventListener("scroll", () => { if (!terjadwal) { terjadwal = true; requestAnimationFrame(tandai); } }, { passive: true });
  tandai();
})();
