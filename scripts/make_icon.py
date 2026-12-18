"""Generate the livetrans application icon (assets/livetrans.ico + .png)."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets"

TOP = (37, 99, 235)
BOTTOM = (109, 40, 217)


def _background(size: int) -> Image.Image:
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    px = img.load()
    for y in range(size):
        t = y / max(1, size - 1)
        r = int(TOP[0] + (BOTTOM[0] - TOP[0]) * t)
        g = int(TOP[1] + (BOTTOM[1] - TOP[1]) * t)
        b = int(TOP[2] + (BOTTOM[2] - TOP[2]) * t)
        for x in range(size):
            px[x, y] = (r, g, b, 255)

    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        (0, 0, size - 1, size - 1), radius=int(size * 0.22), fill=255
    )
    img.putalpha(mask)
    return img


def _glyph_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for name in ("msyhbd.ttc", "msyh.ttc", "simhei.ttf", "segoeuib.ttf"):
        path = Path(r"C:\Windows\Fonts") / name
        if path.is_file():
            try:
                return ImageFont.truetype(str(path), int(size * 0.62))
            except OSError:
                continue
    return ImageFont.load_default()


def build(size: int = 256) -> Image.Image:
    img = _background(size)
    draw = ImageDraw.Draw(img)
    font = _glyph_font(size)
    glyph = "译"
    box = draw.textbbox((0, 0), glyph, font=font)
    w, h = box[2] - box[0], box[3] - box[1]
    draw.text(
        ((size - w) / 2 - box[0], (size - h) / 2 - box[1] - size * 0.02),
        glyph,
        font=font,
        fill=(255, 255, 255, 255),
    )
    # subtitle underline
    bar_w = int(size * 0.46)
    bar_h = max(2, int(size * 0.05))
    x0 = (size - bar_w) // 2
    y0 = int(size * 0.79)
    draw.rounded_rectangle((x0, y0, x0 + bar_w, y0 + bar_h), radius=bar_h // 2, fill=(255, 255, 255, 235))
    return img


def main() -> None:
    ASSETS.mkdir(parents=True, exist_ok=True)
    img = build(256)
    png = ASSETS / "livetrans.png"
    ico = ASSETS / "livetrans.ico"
    img.save(png)
    img.save(ico, format="ICO", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    print(f"wrote {png}")
    print(f"wrote {ico}")


if __name__ == "__main__":
    main()
