// Ilustrasi kendaraan dilihat dari belakang. Tiap fungsi mengembalikan teks HTML.
//
// Satu kendaraan terdiri dari beberapa lapisan SVG. Bagian yang bergerak (badan yang
// bergetar, ekor, kepala, rahang kambing) punya lapisan sendiri, jadi browser cukup
// menggeser lapisan itu di GPU tanpa menggambar ulang seluruh kendaraan tiap bingkai.
(() => {
  "use strict";

  const WARNA_PLAT = {
    putih: ["#fbfcf9", "#1d2a26"],
    hitam: ["#24292c", "#f3f4f0"],
    kuning: ["#f7c63d", "#23261f"],
    merah: ["#bf3a2c", "#ffffff"],
  };

  // Potongan gambar di kotak x,y,w,h (koordinat kendaraan), diletakkan tepat di tempatnya.
  const lapis = (x, y, w, h, isi, kelas = "", gaya = "", dx = 0, dy = 0) =>
    `<svg class="lapis ${kelas}" viewBox="${x} ${y} ${w} ${h}" width="${w}" height="${h}" style="left:${x - dx}px;top:${y - dy}px;${gaya}" focusable="false">${isi}</svg>`;
  // Bagian bergerak dengan titik putar px,py.
  const gerak = (kelas, [x, y, w, h], [px, py], isi) => lapis(x, y, w, h, isi, kelas, `transform-origin:${px - x}px ${py - y}px`);
  const susun = (kelas, w, h, bawah, badan, bagian = "") =>
    `<div class="gambar ${kelas}" style="width:${w}px;height:${h}px">${lapis(0, 0, w, h, bawah)}<div class="badan">${lapis(0, 0, w, h, badan)}${bagian}</div></div>`;

  const bayangan = (x, y, rx, ry = 7) => `<ellipse cx="${x}" cy="${y}" rx="${rx}" ry="${ry}" fill="#1f272b" opacity=".26"/>`;
  const ban = (x, y, w, h) =>
    `<rect x="${x}" y="${y}" width="${w}" height="${h}" rx="${Math.min(w, h) * 0.3}" fill="#2a3135"/>` +
    `<rect x="${x + w * 0.2}" y="${y + h * 0.55}" width="${w * 0.6}" height="${h * 0.34}" rx="${w * 0.12}" fill="#3b444a"/>`;

  // Pasangan kiri-kanan dari satu bentuk, dicerminkan di sumbu tengah.
  const kembar = (tengah, isi) => `${isi}<g transform="translate(${tengah * 2} 0) scale(-1 1)">${isi}</g>`;

  function plat(x, y, w, p) {
    const h = w * 0.31;
    const [latar, tulis] = WARNA_PLAT[p.warna] || WARNA_PLAT.putih;
    const listrik = p.listrik
      ? `<path d="M${-w / 2} ${h * 0.24}H${w / 2}V${h * 0.36}q0 ${h * 0.14}-${h * 0.14} ${h * 0.14}H${-w / 2 + h * 0.14}q-${h * 0.14} 0-${h * 0.14}-${h * 0.14}z" fill="#2a6cb0"/>`
      : "";
    return (
      `<g class="plat-mini" transform="translate(${x} ${y})">` +
      `<rect x="${-w / 2}" y="${-h / 2}" width="${w}" height="${h}" rx="${h * 0.14}" fill="${latar}"/>${listrik}` +
      `<rect x="${-w / 2 + h * 0.07}" y="${-h / 2 + h * 0.07}" width="${w - h * 0.14}" height="${h * 0.86}" rx="${h * 0.09}" fill="none" stroke="${tulis}" stroke-width="${h * 0.045}" opacity=".75"/>` +
      `<text y="${h * 0.16}" text-anchor="middle" class="huruf-plat" font-size="${h * 0.63}" fill="${tulis}">${p.nomor}</text>` +
      `<text y="${h * 0.415}" text-anchor="middle" class="huruf-plat" font-size="${h * 0.22}" fill="${p.listrik ? "#fff" : tulis}">${p.masa}</text></g>`
    );
  }

  const lampuRem = (x, y, w, h, r = 6) =>
    `<rect x="${x}" y="${y}" width="${w}" height="${h}" rx="${r}" fill="#b93426"/><rect class="rem" x="${x}" y="${y}" width="${w}" height="${h}" rx="${r}" fill="#ff5b45"/>`;

  // Kucing di kaca belakang: tubuhnya diam, ekor dan matanya lapisan terpisah.
  const KUCING =
    `<g transform="translate(150 70)"><path d="M-14 18c0-17 6-25 14-25s14 8 14 25z" fill="#dd9448"/><path d="M-11-11l1-13 9 6zM11-11l-1-13-9 6z" fill="#dd9448"/>` +
    `<circle cy="-9" r="12.5" fill="#eeab61"/><path d="M-2.2-5.4h4.4L0-3z" fill="#b8543f"/><path d="M-9-5l-8-1M-9-3l-8 2M9-5l8-1M9-3l8 2" stroke="#fff" stroke-width="1" opacity=".7"/></g>`;
  const KUCING_GERAK =
    gerak("ekor", [157, 48, 34, 38], [163, 82], `<path d="M163 80c13-1 17-12 11-23" fill="none" stroke="#dd9448" stroke-width="6" stroke-linecap="round"/>`) +
    gerak("mata", [141, 56, 18, 8], [150, 60], `<circle cx="145.4" cy="60" r="2" fill="#23282b"/><circle cx="154.6" cy="60" r="2" fill="#23282b"/>`);

  function mobil(p, o) {
    const c = o.cat;
    return susun(
      "mobil", 240, 204,
      bayangan(120, 196, 110) + kembar(120, ban(26, 148, 37, 48)),
      `<path d="M33 96 49 34c3-14 13-20 30-20h82c17 0 27 6 30 20l16 62z" fill="${c}"/>` +
      `<path d="M52 88 64 42c2-9 8-13 18-13h76c10 0 16 4 18 13l12 46z" fill="#33454d"/>` +
      `<path d="M78 88 93 29h18L94 88z" fill="#fff" opacity=".1"/>` +
      (o.kucing ? KUCING : `<path d="M70 88c0-12 5-18 13-18s13 6 13 18zM144 88c0-12 5-18 13-18s13 6 13 18z" fill="#22313a"/>`) +
      `<rect x="96" y="18" width="48" height="5" rx="2.5" class="rem" fill="#ff5b45"/>` +
      `<rect x="18" y="84" width="204" height="84" rx="25" fill="${c}"/>` +
      `<path d="M18 120h204v22c0 14-11 26-26 26H44c-15 0-26-12-26-26z" fill="#12201c" opacity=".09"/>` +
      `<path d="M44 90h152" stroke="#fff" stroke-width="3" stroke-linecap="round" opacity=".35"/>` +
      kembar(120, lampuRem(24, 98, 25, 34, 9) + `<rect class="sein" x="28" y="120" width="17" height="7" rx="3.5" fill="#f7c63d"/>`) +
      `<circle cx="120" cy="103" r="6.5" fill="#fff" opacity=".6"/>` +
      `<rect x="13" y="147" width="214" height="25" rx="12.5" fill="#39434a"/>` +
      kembar(120, `<rect x="30" y="156" width="28" height="6" rx="3" fill="#c8402f"/>`) +
      plat(120, 130, 92, p),
      o.kucing ? KUCING_GERAK : ""
    );
  }

  const BALON = [[-26, -46, "#e0604c"], [0, -62, "#f7c63d"], [27, -47, "#5aa9c9"], [-38, -78, "#6db58b"], [-12, -92, "#e88a9a"], [16, -88, "#e0604c"], [40, -80, "#f2a65a"], [2, -118, "#5aa9c9"]]
    .map(([x, y, w]) => `<path d="M60 92Q${60 + x * 0.4} ${50 + y * 0.5} ${60 + x} ${20 + y + 17}" fill="none" stroke="#fff" stroke-width="1" opacity=".7"/><ellipse cx="${60 + x}" cy="${20 + y}" rx="15" ry="18" fill="${w}"/><ellipse cx="${55 + x}" cy="${13 + y}" rx="4" ry="6" fill="#fff" opacity=".4"/>`)
    .join("");

  function motor(p, o) {
    const j = o.jaket;
    const kepala =
      (o.kuping ? `<path d="M38 18 35-3l16 9zM82 18 85-3 69 6z" fill="${o.helm}"/>` : "") +
      `<path d="M35 30C35 14 46 4 60 4s25 10 25 26c0 9-3 15-7 18H42c-4-3-7-9-7-18z" fill="${o.helm}"/>` +
      `<path d="M36 24c11-5 37-5 48 0v8c-11-4-37-4-48 0z" fill="#fff" opacity=".38"/><path d="M46 12c4-3 9-4 14-4" stroke="#fff" stroke-width="4" stroke-linecap="round" opacity=".4" fill="none"/>`;
    return susun(
      "motor", 120, 206,
      bayangan(60, 198, 38, 5) + ban(50, 138, 20, 60) + `<rect x="73" y="150" width="14" height="36" rx="7" fill="#93a0a6"/><circle cx="80" cy="180" r="4.3" fill="#2a3135"/>`,
      kembar(60, `<path d="M41 116c-11 9-16 23-14 43" fill="none" stroke="${o.celana}" stroke-width="16" stroke-linecap="round"/><rect x="15" y="160" width="23" height="11" rx="5.5" fill="#262c30"/>`) +
      `<path d="M37 112h46c5 0 7 3 6 8l-7 33c-1 6-6 9-11 9H49c-5 0-10-3-11-9l-7-33c-1-5 1-8 6-8z" fill="${o.cat}"/>` +
      lampuRem(44, 119, 32, 12, 6) + kembar(60, `<circle class="sein" cx="38" cy="126" r="4.5" fill="#f7c63d"/>`) +
      plat(60, 148, 54, p) +
      `<rect x="33" y="103" width="54" height="13" rx="6.5" fill="#23292d"/>` +
      kembar(60, `<path d="M17 98 9 78" stroke="#39434a" stroke-width="3"/><rect x="0" y="62" width="17" height="15" rx="7" fill="#2a3135"/><rect x="2.5" y="64.500" width="12" height="10" rx="5" fill="#c5dde5"/><path d="M36 66C22 71 14 82 16 99" fill="none" stroke="${j}" stroke-width="16" stroke-linecap="round"/><circle cx="16" cy="101" r="7" fill="#c98f65"/>`) +
      `<path d="M35 63c4-9 13-13 25-13s21 4 25 13l4 38c1 7-3 10-9 10H40c-6 0-10-3-9-10z" fill="${j}"/>` +
      (o.kotak
        ? `<rect x="22" y="50" width="76" height="62" rx="9" fill="${o.kotak}"/><path d="M22 68h76" stroke="#12201c" stroke-width="2" opacity=".16"/><rect x="38" y="78" width="44" height="19" rx="4" fill="#fff" opacity=".92"/><text x="60" y="92" text-anchor="middle" class="huruf-rambu" font-size="12.500" fill="#1d2a26">PAKET</text>`
        : `<path d="M34 82h52l.7 7H33.300z" fill="#f4f1d6" opacity=".9"/>`) +
      `<rect x="52" y="40" width="16" height="13" fill="#b98059"/>`,
      gerak("kepala", [31, -5, 58, 55], [60, 48], kepala) + (o.balon ? gerak("balon", [2, -119, 118, 213], [60, 92], BALON) : "")
    );
  }

  function angkot(p, o) {
    const orang = (x, kulit, rambut, jilbab) =>
      lapis(x - 20, 52, 40, 52,
        `<path d="M${x - 20} 104c0-17 8-24 20-24s20 7 20 24z" fill="${rambut}" opacity=".9"/><circle cx="${x}" cy="72" r="14" fill="${jilbab ? rambut : kulit}"/>` +
        (jilbab ? `<ellipse cx="${x}" cy="73" rx="8.500" ry="10" fill="${kulit}"/>` : `<path d="M${x - 14} 71c0-12 6-17 14-17s14 5 14 17c-8-5-20-5-28 0z" fill="#2b2320"/>`) +
        `<circle cx="${x - 4}" cy="74" r="1.600" fill="#23282b"/><circle cx="${x + 4}" cy="74" r="1.600" fill="#23282b"/><path d="M${x - 3} 79q3 2.500 6 0" stroke="#8a4a38" stroke-width="1.400" fill="none" stroke-linecap="round"/>`,
        "orang", "", 34, 38);
    return susun(
      "angkot", 236, 226,
      bayangan(118, 217, 110) + kembar(118, ban(30, 166, 38, 51)),
      `<rect x="84" y="3" width="68" height="23" rx="7" fill="#f7c63d"/><text x="118" y="20" text-anchor="middle" class="huruf-rambu" font-size="17" fill="#1d2a26">${o.trayek}</text>` +
      `<rect x="16" y="20" width="204" height="168" rx="31" fill="${o.cat}"/><path d="M40 27h156" stroke="#fff" stroke-width="4" stroke-linecap="round" opacity=".4"/>` +
      `<rect x="16" y="110" width="204" height="29" fill="#fff" opacity=".9"/><text x="118" y="130.500" text-anchor="middle" class="huruf-rambu" font-size="17" fill="${o.teks}">${o.slogan}</text>` +
      kembar(118, lampuRem(25, 147, 18, 26, 6) + `<rect class="sein" x="46" y="147" width="12" height="26" rx="6" fill="#f7c63d"/>`) +
      plat(118, 160, 86, p) + `<rect x="9" y="177" width="218" height="19" rx="9.500" fill="#39434a"/>`,
      `<div class="kaca">${orang(80, "#d9a078", "#7c9fc4", true)}${orang(124, "#c98f65", "#e2d3a6")}${orang(164, "#d9a078", "#d98f9b", true)}${lapis(34, 38, 168, 62, `<path d="M58 100 74 38h20L76 100z" fill="#fff" opacity=".1"/>`, "", "", 34, 38)}</div>`
    );
  }

  const muat = (teks, lebar, maks) => Math.min(maks, lebar / (teks.length * 0.64)).toFixed(1);

  function truk(p, o) {
    const papan = [64, 88, 112, 136, 160, 184].map((y) => `<path d="M22 ${y}h220" stroke="#8d5527" stroke-width="2" opacity=".55"/>`).join("");
    return susun(
      "truk", 264, 290,
      bayangan(132, 280, 118, 8) + kembar(132, ban(34, 216, 30, 64) + ban(62, 216, 30, 64)),
      `<path d="M18 58C40 14 84 4 132 4s92 10 114 54z" fill="${o.terpal}"/><path d="M52 24c22-10 48-13 80-13" stroke="#fff" stroke-width="5" stroke-linecap="round" opacity=".28" fill="none"/>` +
      `<rect x="16" y="46" width="232" height="166" rx="10" fill="#c98646"/>${papan}` +
      kembar(132, `<rect x="16" y="46" width="15" height="166" rx="6" fill="#9a5f2e"/>`) +
      `<rect x="42" y="52" width="180" height="30" rx="6" fill="#1c6b50"/><text x="132" y="73" text-anchor="middle" class="huruf-rambu" font-size="${muat(o.atas, 166, 18)}" fill="#fff">${o.atas}</text>` +
      `<clipPath id="lukis-${o.id}"><rect x="42" y="88" width="180" height="84" rx="8"/></clipPath><g clip-path="url(#lukis-${o.id})"><rect x="42" y="88" width="180" height="84" fill="#a9d6e2"/><circle cx="132" cy="122" r="19" fill="#f7c63d"/>` +
      `<path d="M30 172 84 106l34 40 26-30 60 56z" fill="#4f9a73"/><path d="M84 106l12 14-8 5-7-4-8 4z" fill="#fff"/><path d="M100 172c10-22 24-34 34-40 8 8 14 20 18 40z" fill="#e9dfb6"/><path d="M42 160c30-10 60-8 90 0s60 8 90-2v20H42z" fill="#79b98b"/>` +
      `<path d="M196 162c2-18 0-30-4-40" stroke="#8d5527" stroke-width="5" fill="none"/><path d="M192 122c-12-8-22-4-26 4 10-3 18-3 26-4zm0 0c10-10 22-8 27-1-10-1-18 0-27 1zm0 0c-4-12-14-16-22-13 8 3 15 7 22 13z" fill="#2f7d55"/></g>` +
      `<rect x="42" y="178" width="180" height="28" rx="6" fill="#1c6b50"/><text x="132" y="198" text-anchor="middle" class="huruf-rambu" font-size="${muat(o.bawah, 166, 17)}" fill="#fff">${o.bawah}</text>` +
      `<rect x="20" y="210" width="224" height="30" rx="8" fill="#39434a"/>` +
      kembar(132, `<circle cx="38" cy="225" r="8.500" fill="#b93426"/><circle class="rem" cx="38" cy="225" r="8.500" fill="#ff5b45"/><circle class="sein" cx="58" cy="225" r="6.500" fill="#f7c63d"/><rect x="34" y="240" width="58" height="28" rx="4" fill="#23292d"/>`) +
      plat(132, 226, 88, p)
    );
  }

  function bajaj(p, o) {
    return susun(
      "bajaj", 176, 198,
      bayangan(88, 190, 78, 6) + kembar(88, ban(22, 152, 24, 38)),
      `<path d="M22 84C22 34 42 10 88 10s66 24 66 74z" fill="#2f3a40"/><path d="M42 40c10-14 24-20 46-20" stroke="#fff" stroke-width="4" stroke-linecap="round" opacity=".22" fill="none"/>` +
      `<rect x="52" y="36" width="72" height="34" rx="12" fill="#b9d6de"/><path d="M66 70 76 36h12L77 70z" fill="#fff" opacity=".5"/>` +
      `<path d="M14 98c0-12 8-20 20-20h108c12 0 20 8 20 20v46c0 14-10 24-24 24H38c-14 0-24-10-24-24z" fill="${o.cat}"/><path d="M34 85h108" stroke="#fff" stroke-width="3.500" stroke-linecap="round" opacity=".4"/>` +
      `<path d="M62 98h52M62 106h52M62 114h52" stroke="#12201c" stroke-width="3.500" stroke-linecap="round" opacity=".25"/>` +
      kembar(88, lampuRem(21, 108, 17, 17, 8.5) + `<circle class="sein" cx="29.500" cy="136" r="6" fill="#f7c63d"/>`) +
      plat(88, 138, 74, p) + `<rect x="18" y="158" width="140" height="13" rx="6.500" fill="#39434a"/>`
    );
  }

  function pikap(p, o) {
    const kambing = (x, y, bulu, kuping) =>
      `<g transform="translate(${x} ${y})"><path d="M-9-20c-6-10-3-18 4-22-2 8 0 14 4 20zM9-20c6-10 3-18-4-22 2 8 0 14-4 20z" fill="#b7a98c"/>` +
      `<path d="M-13-9c-14-5-22 0-25 8 11 4 19 2 26-2zM13-9c14-5 22 0 25 8-11 4-19 2-26-2z" fill="${kuping}"/>` +
      `<path d="M-22 44c0-24 8-36 22-36s22 12 22 36z" fill="${bulu}"/><path d="M-14-10c0-9 6-14 14-14s14 5 14 14c0 14-4 28-14 28S-14 4-14-10z" fill="${bulu}"/></g>`;
    const wajah = (x, y) =>
      gerak("mata", [x - 11, y - 11, 22, 8], [x, y - 7], `<ellipse cx="${x - 6.5}" cy="${y - 7}" rx="2.600" ry="2.200" fill="#23282b"/><ellipse cx="${x + 6.5}" cy="${y - 7}" rx="2.600" ry="2.200" fill="#23282b"/>`) +
      gerak("kunyah", [x - 10, y - 3, 30, 22], [x, y + 6], `<g transform="translate(${x} ${y})"><path d="M-7 6c0-4 3-6 7-6s7 2 7 6c0 6-3 10-7 10S-7 12-7 6z" fill="#e7c3ad"/><path d="M-2 4v2M2 4v2M-3 10q3 2 6 0" stroke="#8a5a48" stroke-width="1.400" fill="none" stroke-linecap="round"/><path d="M4 11c6 1 9-1 13-5" stroke="#5fa35f" stroke-width="2.600" fill="none" stroke-linecap="round"/></g>`);
    return susun(
      "pikap", 244, 216,
      bayangan(122, 207, 112) + kembar(122, ban(28, 160, 37, 48)),
      `<path d="M56 92 66 34c2-12 10-18 24-18h64c14 0 22 6 24 18l10 58z" fill="${o.cat}"/><path d="M72 84 80 42c1-8 6-11 14-11h56c8 0 13 3 14 11l8 42z" fill="#33454d"/>` +
      `<path d="M24 62v54M220 62v54M24 66h196M24 88h196" stroke="#7f8b91" stroke-width="5.500" stroke-linecap="round" fill="none"/>` +
      kambing(84, 70, "#f7f3ea", "#e7ddcb") + kambing(160, 76, "#a9744c", "#8a5a3a") +
      `<rect x="16" y="104" width="212" height="72" rx="14" fill="${o.cat}"/><rect x="50" y="114" width="144" height="20" rx="6" fill="#12201c" opacity=".09"/><text x="122" y="129" text-anchor="middle" class="huruf-rambu" font-size="14" fill="#1d2a26" opacity=".7">KAMBING SEHAT</text>` +
      kembar(122, lampuRem(22, 116, 20, 38, 7) + `<rect class="sein" x="25" y="142" width="14" height="9" rx="4" fill="#f7c63d"/>`) +
      plat(122, 152, 86, p) + `<rect x="12" y="168" width="220" height="18" rx="9" fill="#39434a"/>`,
      wajah(84, 70) + wajah(160, 76)
    );
  }

  window.Kendaraan = { mobil, motor, angkot, truk, bajaj, pikap, lapis };
})();
