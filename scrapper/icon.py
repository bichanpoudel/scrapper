"""Draws the app icon (a red rounded square with a bold 'S' over text lines) as a multi-size .ico."""

from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


def draw(size: int = 256) -> Image.Image:
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    r = size // 5
    d.rounded_rectangle((0, 0, size - 1, size - 1), radius=r, fill=(224, 69, 95, 255))
    d.rounded_rectangle((size * 0.08, size * 0.08, size * 0.92, size * 0.92), radius=int(r * 0.8),
                        outline=(255, 255, 255, 60), width=max(1, size // 64))
    try:
        font = ImageFont.truetype("seguibl.ttf", int(size * 0.62))
    except OSError:
        font = ImageFont.load_default()
    box = d.textbbox((0, 0), "S", font=font)
    w, h = box[2] - box[0], box[3] - box[1]
    d.text(((size - w) / 2 - box[0], size * 0.46 - h / 2 - box[1]), "S", font=font, fill="white")
    # lines of text under the letter: it collects text
    for i, width in enumerate((0.56, 0.40)):
        y = size * (0.76 + i * 0.075)
        d.rounded_rectangle((size * 0.22, y, size * (0.22 + width), y + size * 0.04), radius=size // 90, fill=(255, 255, 255, 215))
    return img


def main() -> None:
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "assets/scrapper.ico")
    out.parent.mkdir(parents=True, exist_ok=True)
    draw(256).save(out, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    print(out)


if __name__ == "__main__":
    main()
