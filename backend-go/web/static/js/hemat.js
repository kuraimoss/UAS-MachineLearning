// Tahu bagian mana yang sedang terlihat, dan hentikan animasi di bagian yang tidak terlihat.
//
// Sengaja tidak memakai IntersectionObserver. Di Chrome, selama ada pengamat aktif (juga
// yang dibuat diam-diam oleh <video> dan gambar malas), setiap animasi transform
// membangunkan utas utama 60 kali per detik. Tanpa pengamat, animasinya sepenuhnya di GPU.
window.Terlihat = (() => {
  "use strict";
  const daftar = [];
  let terjadwal = false;
  function periksa() {
    terjadwal = false;
    for (const d of daftar) {
      const k = d.el.getBoundingClientRect();
      const kini = k.height > 0 && k.bottom > -d.batas && k.top < innerHeight + d.batas;
      if (kini !== d.kini) { d.kini = kini; d.kabari(kini); }
    }
  }
  const nanti = () => { if (!terjadwal) { terjadwal = true; requestAnimationFrame(periksa); } };
  addEventListener("scroll", nanti, { passive: true });
  addEventListener("resize", nanti);
  addEventListener("load", nanti);
  new ResizeObserver(nanti).observe(document.body);
  return {
    // Panggil kabari(true/false) sekarang dan setiap kali keadaannya berubah.
    pantau(el, kabari, batas = 120) { daftar.push({ el, kabari, batas }); nanti(); },
  };
})();
document.querySelectorAll("main > section, main .angka, .docs-atas, .kaki").forEach((n) => window.Terlihat.pantau(n, (ya) => n.classList.toggle("diam", !ya)));
