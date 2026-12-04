"""Unduh foto utuh kendaraan berplat Indonesia dari Wikimedia Commons.

Dipakai untuk menguji seluruh alur (cari plat lalu baca), bukan untuk pelatihan.
Tiap foto berlisensi bebas; judul, pembuat, dan lisensinya dicatat di
data/commons/sumber.json.
"""

import json
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

HEADERS = {"User-Agent": "plat-detection-research/1.0 (evaluasi model; non-komersial)"}
API = "https://commons.wikimedia.org/w/api.php?"
OUT = Path(__file__).resolve().parent.parent / "data" / "commons"


def get(url: str) -> bytes:
    for wait in (0, 3, 10):
        time.sleep(wait)
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=HEADERS), timeout=60) as resp:
                return resp.read()
        except Exception as err:
            last = err
    raise last


def main(category: str = "Category:Automobiles with license plates of Indonesia", width: int = 1280) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    meta, cont = {}, {}
    while True:
        query = {
            "action": "query", "format": "json", "generator": "categorymembers", "gcmtitle": category,
            "gcmtype": "file", "gcmlimit": 50, "prop": "imageinfo", "iiprop": "url|extmetadata|mime", "iiurlwidth": width, **cont,
        }
        data = json.loads(get(API + urllib.parse.urlencode(query)))
        for page in data.get("query", {}).get("pages", {}).values():
            info = page["imageinfo"][0]
            if info["mime"] != "image/jpeg":
                continue
            ext = info.get("extmetadata", {})
            clean = lambda k: re.sub(r"<[^>]+>", "", ext.get(k, {}).get("value", "")).strip()  # noqa: E731
            meta[f"{page['pageid']}.jpg"] = {
                "judul": page["title"], "pembuat": clean("Artist"), "lisensi": clean("LicenseShortName"),
                "halaman": info["descriptionurl"], "url": info.get("thumburl") or info["url"],
            }
        if "continue" not in data:
            break
        cont = data["continue"]
    for name, item in sorted(meta.items()):
        target = OUT / name
        if not target.exists():
            try:
                target.write_bytes(get(item["url"]))
                time.sleep(0.25)
            except Exception as err:
                print("lewati", name, err)
    (OUT / "sumber.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1))
    print("foto:", len(list(OUT.glob("*.jpg"))), "dari", len(meta))


if __name__ == "__main__":
    main(*sys.argv[1:2])
