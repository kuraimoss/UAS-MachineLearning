"""Pembuat plat nomor sintetis untuk melatih pembaca plat.

Foto asli didominasi plat B dan AG berwarna hitam. Plat sintetis mengisi yang
jarang: semua kode wilayah, plat putih baru, kuning, merah, hijau, dan listrik.
"""

from __future__ import annotations

import random
import sys
import urllib.parse
import urllib.request
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from plat.grammar import AREA_CODES  # noqa: E402

FONT_DIR = Path(__file__).resolve().parent.parent / "data" / "fonts"
FONT_BASE = "https://raw.githubusercontent.com/google/fonts/main/"
FONTS = [
    "ofl/barlowcondensed/BarlowCondensed-SemiBold.ttf",
    "ofl/barlowsemicondensed/BarlowSemiCondensed-SemiBold.ttf",
    "ofl/rajdhani/Rajdhani-Bold.ttf",
    "ofl/pathwaygothicone/PathwayGothicOne-Regular.ttf",
    "ofl/sharetech/ShareTech-Regular.ttf",
    "ofl/khand/Khand-SemiBold.ttf",
    "ofl/pragatinarrow/PragatiNarrow-Bold.ttf",
    "ofl/sairacondensed/SairaCondensed-SemiBold.ttf",
    "ofl/sairasemicondensed/SairaSemiCondensed-SemiBold.ttf",
    "ofl/overpass/Overpass[wght].ttf",
    "ofl/robotocondensed/RobotoCondensed[wght].ttf",
    "ofl/oswald/Oswald[wght].ttf",
    "ofl/archivonarrow/ArchivoNarrow[wght].ttf",
    "ofl/dosis/Dosis[wght].ttf",
    "ofl/fjallaone/FjallaOne-Regular.ttf",
    "ofl/teko/Teko[wght].ttf",
]
CODES = sorted(AREA_CODES)
# (latar, tulisan) dalam RGB; bobot mengikuti yang ingin diperbanyak.
STYLES = [
    ((238, 238, 234), (26, 26, 28), 0.46),
    ((28, 28, 31), (226, 226, 222), 0.24),
    ((236, 190, 36), (30, 28, 24), 0.18),
    ((178, 32, 34), (240, 236, 232), 0.08),
    ((38, 132, 84), (24, 26, 24), 0.04),
]


def load_fonts() -> list[Path]:
    FONT_DIR.mkdir(parents=True, exist_ok=True)
    paths = []
    for item in FONTS:
        target = FONT_DIR / Path(item).name
        if not target.exists():
            with urllib.request.urlopen(FONT_BASE + urllib.parse.quote(item), timeout=60) as resp:
                target.write_bytes(resp.read())
        paths.append(target)
    return paths


def _font(path: Path, size: int, rng: random.Random) -> ImageFont.FreeTypeFont:
    font = ImageFont.truetype(str(path), size)
    if "[wght]" in path.name:
        low, high = next((a["minimum"], a["maximum"]) for a in font.get_variation_axes())
        font.set_variation_by_axes([min(high, max(low, rng.choice([500, 600, 700])))])
    return font


def random_label(rng: random.Random) -> tuple[str, str, str]:
    letters = "ABCDEFGHJKLMNPRSTUVWXYZ" * 3 + "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    digits = rng.choices([4, 3, 2, 1], [86, 9, 3, 2])[0]
    number = str(rng.randint(10 ** (digits - 1), 10**digits - 1))
    series = rng.choices([2, 3, 1, 0], [50, 44, 4, 2])[0]
    return rng.choice(CODES), number, "".join(rng.choice(letters) for _ in range(series))


def _draw_spaced(draw, xy, text, font, fill, spacing):
    x, y = xy
    for ch in text:
        draw.text((x, y), ch, font=font, fill=fill, anchor="ls")
        x += draw.textlength(ch, font=font) + spacing
    return x - spacing


def render(rng: random.Random, fonts: list[Path], with_expiry: bool = False):
    """Gambar satu plat; hasilnya potongan BGR dan label tanpa spasi.

    Dengan `with_expiry`, kembalikan juga teks masa berlaku dan kotaknya.
    """
    code, number, series = random_label(rng)
    bg, fg, _ = rng.choices(STYLES, [s[2] for s in STYLES])[0]
    jitter = lambda c, k=14: tuple(int(np.clip(v + rng.randint(-k, k), 0, 255)) for v in c)  # noqa: E731
    bg, fg = jitter(bg), jitter(fg)
    height = 150
    width = int(height * rng.choice([3.41, 3.1, 2.9, 2.39, 2.38]))
    plate = Image.new("RGB", (width, height), bg)
    draw = ImageDraw.Draw(plate)

    electric = bg[0] > 200 and rng.random() < 0.15
    if electric:
        draw.rectangle((0, int(height * 0.74), width, height), fill=jitter((40, 92, 186)))
    if rng.random() < 0.7:
        pad = rng.randint(3, 8)
        draw.rounded_rectangle((pad, pad, width - pad, height - pad), rng.randint(4, 14), outline=fg, width=rng.randint(2, 4))

    path = rng.choice(fonts)
    parts = [p for p in (code, number, series) if p]
    target_h = height * rng.uniform(0.44, 0.56)
    font = _font(path, 100, rng)
    top, bottom = font.getbbox("H", anchor="ls")[1], 0
    font = _font(path, max(20, int(100 * target_h / (bottom - top))), rng)
    for _ in range(12):
        spacing = font.size * rng.uniform(0.02, 0.09)
        widths = [sum(draw.textlength(c, font=font) for c in p) + spacing * (len(p) - 1) for p in parts]
        room = width * rng.uniform(0.86, 0.93) - sum(widths)
        if room > font.size * 0.22 * (len(parts) - 1):
            break
        font = _font(path, max(16, int(font.size * 0.93)), rng)
    gap = min(room / max(1, len(parts) - 1), font.size * rng.uniform(0.35, 0.95))
    total = sum(widths) + gap * (len(parts) - 1)
    x = (width - total) / 2 + rng.uniform(-4, 4)
    baseline = height * rng.uniform(0.62, 0.69)
    for part, w in zip(parts, widths):
        _draw_spaced(draw, (x, baseline), part, font, fg, spacing)
        x += w + gap

    small = _font(path, max(12, int(font.size * rng.uniform(0.3, 0.4))), rng)
    sep = rng.choice([".", "·", "-", " "])
    month, year = rng.randint(1, 12), rng.randint(15, 32)
    text = f"{month:02d}{sep}{year}"
    color = (240, 240, 240) if electric else fg
    spot = (width * rng.choice([0.5, 0.5, 0.5, 0.78]), height * rng.uniform(0.9, 0.95))
    draw.text(spot, text, font=small, fill=color, anchor="ms")
    expiry_box = draw.textbbox(spot, text, font=small, anchor="ms")
    for _ in range(rng.choice([0, 2, 2, 4])):
        r, cx, cy = rng.randint(4, 8), rng.choice([0.12, 0.33, 0.66, 0.88]) * width, rng.choice([0.13, 0.5, 0.85]) * height
        tone = rng.randint(70, 210)
        draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(tone, tone, tone))

    # Sekeliling plat: bemper atau bodi, warnanya acak.
    my, mx = int(height * rng.uniform(0.02, 0.4)), int(height * rng.uniform(0.02, 0.5))
    base = np.array([rng.randint(10, 225) for _ in range(3)], np.float32)
    canvas = np.ones((height + 2 * my, width + 2 * mx, 3), np.float32) * base
    canvas *= np.linspace(rng.uniform(0.6, 1.1), rng.uniform(0.6, 1.1), canvas.shape[0])[:, None, None]
    canvas[my : my + height, mx : mx + width] = np.asarray(plate, np.float32)
    if rng.random() < 0.3:  # bayangan miring
        ramp = np.linspace(-1, 1, canvas.shape[1])[None, :] + np.linspace(-0.6, 0.6, canvas.shape[0])[:, None]
        canvas *= np.where(ramp > rng.uniform(-0.8, 0.8), rng.uniform(0.4, 0.75), 1.0)[..., None]
    image = cv2.cvtColor(np.clip(canvas, 0, 255).astype(np.uint8), cv2.COLOR_RGB2BGR)
    image = cv2.resize(image, None, fx=0.6, fy=0.6, interpolation=cv2.INTER_AREA)
    if with_expiry:
        box = np.float32(expiry_box) + np.float32([mx, my, mx, my])
        return image, f"{month:02d}{year:02d}", box * 0.6
    return image, code + number + series


if __name__ == "__main__":
    rng = random.Random(3)
    fonts = load_fonts()
    tiles = []
    for _ in range(40):
        img, _label = render(rng, fonts)
        tile = np.full((150, 400, 3), 255, np.uint8)
        h, w = min(150, img.shape[0]), min(400, img.shape[1])
        tile[:h, :w] = img[:h, :w]
        tiles.append(tile)
    sheet = np.vstack([np.hstack(tiles[i : i + 5]) for i in range(0, 40, 5)])
    cv2.imwrite(sys.argv[1] if len(sys.argv) > 1 else "synth.jpg", sheet)
