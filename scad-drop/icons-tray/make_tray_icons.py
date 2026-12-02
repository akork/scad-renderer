from __future__ import annotations

from pathlib import Path
import json

from PIL import Image, ImageDraw, ImageFont

OUT = Path(__file__).resolve().parent
S = 8
SIZE = 32 * S
PERCENTS = (90, 100, 110, 120, 130)
FONT = Path(r"C:\Windows\Fonts\segoeui.ttf")
THEME = Path(__file__).parents[1] / "theme.json"
ACCENT = json.loads(THEME.read_text(encoding="utf-8"))["accent"] if THEME.is_file() else "#0E8F93"

# Exact palette and names from the supplied SVG sheet.
ITEMS = [
    ("01", "Benchy · силуэт", "#0E8F93", "benchy-silhouette"),
    ("02", "Benchy · детали", "#2F6BFF", "benchy-details"),
    ("03", "Benchy · слои", "#6D4AFF", "benchy-layers"),
    ("04", "Benchy · контур", "#2B303B", "benchy-outline"),
    ("05", "Сопло", "#E8590C", "nozzle"),
    ("06", "Сопло и слой", "#D6336C", "nozzle-layer"),
    ("07", "Сопло и капля", "#1F9D6B", "nozzle-drop"),
    ("08", "Куб", "#3B5BDB", "cube"),
    ("09", "Куб из слоёв", "#0E8F93", "cube-layers"),
    ("10", "Куб-каркас", "#2B303B", "cube-wire"),
]


def rgb(hex_color: str):
    h = hex_color.lstrip("#")
    return tuple(int(h[i : i + 2], 16) for i in (0, 2, 4)) + (255,)


def xy(x: float, y: float, k: float = 1.0, translate_y: float = 0.0):
    # The supplied SVGs use a viewBox of 32 and shift glyph layers by y=2.
    cx = cy = 16.0
    return (
        round((cx + (x - cx) * k) * S),
        round((cy + (y + translate_y - cy) * k) * S),
    )


def poly(d: ImageDraw.ImageDraw, points, fill, k=1.0, ty=0.0):
    d.polygon([xy(x, y, k, ty) for x, y in points], fill=fill)


def line(d: ImageDraw.ImageDraw, points, fill, width, k=1.0, ty=0.0, caps=True):
    pts = [xy(x, y, k, ty) for x, y in points]
    d.line(pts, fill=fill, width=max(1, round(width * k * S)), joint="curve")
    if caps:
        r = max(1, round(width * k * S)) / 2
        for x, y in pts:
            d.ellipse((x - r, y - r, x + r, y + r), fill=fill)


def rect(d, x, y, w, h, fill, k=1.0, ty=0.0, rx=0):
    p1, p2 = xy(x, y, k, ty), xy(x + w, y + h, k, ty)
    if rx:
        d.rounded_rectangle(
            (p1[0], p1[1], p2[0], p2[1]),
            radius=max(1, round(rx * k * S)),
            fill=fill,
        )
    else:
        d.rectangle((p1[0], p1[1], p2[0], p2[1]), fill=fill)


def circle(d, cx, cy, r, fill, k=1.0, ty=0.0):
    c = xy(cx, cy, k, ty)
    rr = max(1, round(r * k * S))
    d.ellipse((c[0] - rr, c[1] - rr, c[0] + rr, c[1] + rr), fill=fill)


def draw(kind: str, d: ImageDraw.ImageDraw, tile, k: float):
    white = (255, 255, 255, 255)
    ty = 2.0
    if kind == "benchy-silhouette":
        poly(d, [(2, 17), (22, 17), (30, 13), (25, 26), (6, 26)], white, k, ty)
        rect(d, 8, 9, 12, 9, white, k, ty)
        rect(d, 9, 2, 4, 8, white, k, ty)
    elif kind == "benchy-details":
        poly(d, [(2, 17), (22, 17), (30, 13), (25, 26), (6, 26)], white, k, ty)
        rect(d, 9, 10, 10, 8, white, k, ty)
        rect(d, 6, 7, 16, 3.5, white, k, ty)
        rect(d, 10, 2, 4, 5.5, white, k, ty)
        rect(d, 9, 1.5, 6, 2, white, k, ty)
        rect(d, 11, 12.2, 6, 2.4, tile, k, ty)
        line(d, [(3, 21), (27, 21)], tile, 1.6, k, ty)
    elif kind == "benchy-layers":
        poly(d, [(2, 17), (22, 17), (30, 13), (25, 26), (6, 26)], white, k, ty)
        rect(d, 8, 9, 12, 9, white, k, ty)
        rect(d, 9, 2, 4, 8, white, k, ty)
        for y in (9, 13, 17, 21):
            line(d, [(0, y), (32, y)], tile, 1.8, k, ty)
    elif kind == "benchy-outline":
        pts = [
            (7, 27), (25, 27), (29, 15), (23, 19), (21, 19),
            (21, 11), (13, 11), (13, 3), (9, 3), (9, 11),
            (7, 11), (7, 19), (3, 19), (7, 27),
        ]
        line(d, pts, white, 2, k, 0)
    elif kind == "nozzle":
        rect(d, 8, 4, 16, 6, white, k, 0, 1)
        poly(d, [(10, 12), (22, 12), (18, 24), (14, 24)], white, k, 0)
        rect(d, 4, 26, 24, 2, white, k, 0, 1)
    elif kind == "nozzle-layer":
        rect(d, 4, 24, 24, 4, white, k, 0, 1)
        rect(d, 4, 18, 24, 4, white, k, 0, 1)
        rect(d, 4, 12, 13, 4, white, k, 0, 1)
        rect(d, 12, 2, 16, 4, white, k, 0, 1)
        poly(d, [(14, 8), (26, 8), (22, 12), (18, 12)], white, k, 0)
    elif kind == "nozzle-drop":
        rect(d, 8, 2, 16, 6, white, k, 0, 1)
        poly(d, [(10, 10), (22, 10), (18, 16), (14, 16)], white, k, 0)
        circle(d, 16, 25.5, 5, white, k, 0)
        poly(d, [(13, 24), (16, 18), (19, 24)], white, k, 0)
    elif kind == "cube":
        poly(
            d,
            [(16, 3), (27.2583, 9.5), (27.2583, 22.5), (16, 29), (4.74167, 22.5), (4.74167, 9.5)],
            white, k, 0,
        )
        line(d, [(2.57661, 8.25), (16, 16), (29.4234, 8.25)], tile, 2.2, k, 0)
        line(d, [(16, 16), (16, 31.5)], tile, 2.2, k, 0)
    elif kind == "cube-layers":
        poly(
            d,
            [(16, 3), (27.2583, 9.5), (27.2583, 22.5), (16, 29), (4.74167, 22.5), (4.74167, 9.5)],
            white, k, 0,
        )
        line(d, [(2.57661, 8.25), (16, 16), (29.4234, 8.25)], tile, 2.2, k, 0)
        line(d, [(16, 16), (16, 31.5)], tile, 2.2, k, 0)
        line(d, [(1.74167, 12.4), (16, 20.6), (30.2583, 12.4)], tile, 2, k, 0)
        line(d, [(1.74167, 17), (16, 25.2), (30.2583, 17)], tile, 2, k, 0)
    elif kind == "cube-wire":
        pts = [(16, 4.2), (26.2191, 10.1), (26.2191, 21.9), (16, 27.8), (5.7809, 21.9), (5.7809, 10.1), (16, 4.2)]
        line(d, pts, white, 2.6, k, 0)
        line(d, [(5.7809, 10.1), (16, 16), (26.2191, 10.1)], white, 2.6, k, 0)
        line(d, [(16, 16), (16, 27.8)], white, 2.6, k, 0)


def render(kind: str, color: str, percent: int, size: int = 256) -> Image.Image:
    canvas = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    d = ImageDraw.Draw(canvas)
    tile = rgb(color)
    d.rounded_rectangle((0, 0, SIZE - 1, SIZE - 1), radius=7 * S, fill=tile)
    draw(kind, d, tile, percent / 100.0)
    return canvas.resize((size, size), Image.Resampling.LANCZOS)


def font(size):
    try:
        return ImageFont.truetype(str(FONT), size)
    except OSError:
        return ImageFont.load_default()


def sheet():
    cols, rows = 5, 2
    cw, ch = 220, 240
    out = Image.new("RGB", (cols * cw, 70 + rows * ch), (246, 246, 246))
    d = ImageDraw.Draw(out)
    d.text((24, 16), "SCAD Render — 10 tray icons", fill=(25, 25, 25), font=font(26))
    d.text((24, 46), "from tray_icons_01-10.md · 100 % glyph scale", fill=(100, 100, 100), font=font(13))
    for i, (num, name, color, kind) in enumerate(ITEMS):
        col, row = i % cols, i // cols
        x, y = col * cw, 70 + row * ch
        icon = render(kind, ACCENT, 100, 136)
        out.paste(icon, (x + (cw - 136) // 2, y + 8), icon)
        t = f"{num} · {name}"
        tw = d.textlength(t, font=font(15))
        d.text((x + (cw - tw) / 2, y + 156), t, fill=(35, 35, 35), font=font(15))
    out.save(OUT / "tray-icons-sheet.png")


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for num, _name, color, kind in ITEMS:
        for percent in PERCENTS:
            render(kind, ACCENT, percent).save(OUT / f"icon-{num}-{percent}.png")
    sheet()
    print(f"wrote {len(ITEMS) * len(PERCENTS)} tray icons")


if __name__ == "__main__":
    main()
