from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

OUT = Path(__file__).resolve().parent
S = 8
TILE = 120 * S
TILE_COLOR = (140, 40, 40, 255)
WHITE = (255, 255, 255, 255)
FONT = Path(r"C:\Windows\Fonts\segoeui.ttf")

ICONS = [
    ("01", "Слои", "layers"),
    ("02", "Сопло", "nozzle"),
    ("03", "Катушка", "spool"),
    ("04", "Каркас куба", "cube"),
    ("05", "Оси", "axes"),
    ("06", "Сетка сферы", "sphere"),
    ("07", "Видоискатель", "viewfinder"),
    ("08", "Принтер", "printer"),
    ("09", "Полигоны", "polygons"),
    ("10", "Срезы", "slices"),
    ("11", "Орбита", "orbit"),
    ("12", "Разрез", "section"),
    ("13", "Поддержки", "supports"),
    ("14", "Подложка", "raft"),
    ("15", "Воксели", "voxels"),
    ("16", "Линза", "lens"),
]


def p(x: float, y: float) -> tuple[int, int]:
    return (round(x * S), round(y * S))


def w(value: float) -> int:
    return max(1, round(value * S))


def line(d: ImageDraw.ImageDraw, points, width=6, fill=WHITE, caps=True):
    pts = [p(x, y) for x, y in points]
    d.line(pts, fill=fill, width=w(width), joint="curve")
    if caps:
        r = w(width) / 2
        for x, y in pts:
            d.ellipse((x - r, y - r, x + r, y + r), fill=fill)


def rect(d: ImageDraw.ImageDraw, x, y, width, height, radius=8, outline=WHITE, width_px=6, fill=None):
    d.rounded_rectangle(
        (round(x * S), round(y * S), round((x + width) * S), round((y + height) * S)),
        radius=round(radius * S),
        outline=outline,
        fill=fill,
        width=w(width_px),
    )


def circle(d: ImageDraw.ImageDraw, cx, cy, r, outline=WHITE, width_px=6, fill=None):
    d.ellipse(
        (round((cx - r) * S), round((cy - r) * S), round((cx + r) * S), round((cy + r) * S)),
        outline=outline,
        fill=fill,
        width=w(width_px),
    )


def ellipse(d: ImageDraw.ImageDraw, cx, cy, rx, ry, outline=WHITE, width_px=6):
    d.ellipse(
        (
            round((cx - rx) * S),
            round((cy - ry) * S),
            round((cx + rx) * S),
            round((cy + ry) * S),
        ),
        outline=outline,
        width=w(width_px),
    )


def poly(d: ImageDraw.ImageDraw, points, fill=WHITE):
    d.polygon([p(x, y) for x, y in points], fill=fill)


def arrow(d: ImageDraw.ImageDraw, points, width=6, head=8):
    (x1, y1), (x2, y2) = points[-2], points[-1]
    line(d, points, width)
    angle = math.atan2(y2 - y1, x2 - x1)
    for delta in (2.55, -2.55):
        hx = x2 + head * math.cos(angle + delta)
        hy = y2 + head * math.sin(angle + delta)
        line(d, [(x2, y2), (hx, hy)], width, caps=False)


def draw_icon(d: ImageDraw.ImageDraw, kind: str):
    if kind == "layers":
        for i, y in enumerate((42, 59, 76)):
            rect(d, 29, y, 62, 12, radius=5, width_px=5)
        line(d, [(34, 35), (86, 35)], 5)
    elif kind == "nozzle":
        line(d, [(60, 22), (60, 38)], 5)
        poly(d, [(46, 38), (74, 38), (66, 62), (54, 62)])
        line(d, [(54, 62), (60, 76), (66, 62)], 5)
        line(d, [(34, 86), (86, 86)], 5)
        circle(d, 60, 80, 3, width_px=0, fill=WHITE)
    elif kind == "spool":
        circle(d, 53, 55, 31, width_px=6)
        circle(d, 53, 55, 10, width_px=5)
        line(d, [(81, 63), (94, 72), (94, 87), (83, 93)], 5)
        line(d, [(31, 70), (20, 80), (20, 91)], 4)
    elif kind == "cube":
        top = (60, 21)
        ur, lr = (91, 39), (91, 77)
        bottom, ll, ul = (60, 95), (29, 77), (29, 39)
        line(d, [top, ur, lr, bottom, ll, ul, top], 5)
        line(d, [(60, 58), top], 4)
        line(d, [(60, 58), lr], 4)
        line(d, [(60, 58), ll], 4)
    elif kind == "axes":
        line(d, [(32, 87), (60, 68), (88, 87)], 5)
        line(d, [(60, 68), (60, 24)], 5)
        arrow(d, [(32, 87), (32, 74)], 4, 6)
        arrow(d, [(88, 87), (88, 74)], 4, 6)
        arrow(d, [(60, 24), (60, 35)], 4, 6)
        circle(d, 60, 68, 4, width_px=0, fill=WHITE)
    elif kind == "sphere":
        circle(d, 60, 61, 33, width_px=5)
        ellipse(d, 60, 61, 33, 14, width_px=4)
        ellipse(d, 60, 61, 14, 33, width_px=4)
        line(d, [(27, 61), (93, 61)], 3)
    elif kind == "viewfinder":
        for x1, y1, x2, y2 in ((32, 27, 49, 27), (71, 27, 88, 27), (32, 93, 49, 93), (71, 93, 88, 93)):
            line(d, [(x1, y1), (x2, y2)], 6)
        for x1, y1, x2, y2 in ((32, 27, 32, 44), (88, 27, 88, 44), (32, 76, 32, 93), (88, 76, 88, 93)):
            line(d, [(x1, y1), (x2, y2)], 6)
        circle(d, 60, 60, 9, width_px=5)
    elif kind == "printer":
        rect(d, 28, 24, 64, 70, radius=7, width_px=5)
        line(d, [(28, 38), (92, 38)], 4)
        line(d, [(28, 78), (92, 78)], 4)
        line(d, [(60, 38), (60, 49)], 4)
        poly(d, [(53, 49), (67, 49), (63, 62), (57, 62)])
        line(d, [(44, 88), (76, 88)], 5)
    elif kind == "polygons":
        poly(d, [(60, 27), (90, 82), (30, 82)], fill=None)
        line(d, [(60, 27), (90, 82), (30, 82), (60, 27)], 5)
        line(d, [(60, 27), (60, 61), (45, 82)], 4)
        line(d, [(60, 61), (75, 82)], 4)
        circle(d, 60, 61, 3, width_px=0, fill=WHITE)
    elif kind == "slices":
        rect(d, 30, 27, 60, 65, radius=8, width_px=5)
        for y in (43, 57, 71):
            line(d, [(32, y), (88, y)], 4)
        line(d, [(44, 92), (76, 92)], 4)
    elif kind == "orbit":
        circle(d, 60, 60, 21, width_px=6)
        d.arc(
            (round(18 * S), round(37 * S), round(102 * S), round(83 * S)),
            190,
            350,
            fill=WHITE,
            width=w(4),
        )
        circle(d, 93, 45, 5, width_px=0, fill=WHITE)
        line(d, [(30, 78), (23, 85)], 3)
    elif kind == "section":
        poly(d, [(60, 24), (96, 43), (60, 62), (24, 43)], fill=None)
        line(d, [(60, 24), (96, 43), (60, 62), (24, 43), (60, 24)], 5)
        line(d, [(24, 43), (24, 83), (60, 101), (96, 83), (96, 43)], 4)
        line(d, [(60, 62), (60, 101)], 4)
        line(d, [(38, 51), (38, 89)], 3)
        line(d, [(78, 51), (78, 89)], 3)
    elif kind == "supports":
        line(d, [(30, 37), (90, 37)], 6)
        line(d, [(60, 43), (60, 88)], 5)
        for x in (38, 60, 82):
            line(d, [(x, 43), (x, 70)], 4)
        line(d, [(38, 58), (52, 72)], 3)
        line(d, [(82, 58), (68, 72)], 3)
        line(d, [(34, 88), (86, 88)], 5)
        circle(d, 38, 58, 2.5, width_px=0, fill=WHITE)
        circle(d, 82, 58, 2.5, width_px=0, fill=WHITE)
    elif kind == "raft":
        poly(d, [(60, 31), (83, 44), (60, 57), (37, 44)])
        line(d, [(37, 44), (37, 53), (60, 66), (83, 53), (83, 44)], 4)
        for y, rx in ((76, 29), (84, 37), (92, 44)):
            d.arc(
                (round((60 - rx) * S), round((y - 6) * S), round((60 + rx) * S), round((y + 6) * S)),
                0,
                180,
                fill=WHITE,
                width=w(4),
            )
    elif kind == "voxels":
        for y in (34, 55, 76):
            for x in (29, 51, 73):
                rect(d, x, y, 18, 18, radius=4, width_px=3)
        line(d, [(38, 72), (38, 79)], 3)
        line(d, [(60, 93), (60, 100)], 3)
    elif kind == "lens":
        circle(d, 60, 60, 34, width_px=6)
        circle(d, 60, 60, 22, width_px=4)
        circle(d, 60, 60, 10, width_px=4)
        line(d, [(39, 42), (48, 33)], 4)
        line(d, [(70, 87), (83, 74)], 4)
        circle(d, 71, 49, 3, width_px=0, fill=WHITE)


def render(kind: str, size: int = 256) -> Image.Image:
    canvas = Image.new("RGBA", (TILE, TILE), (0, 0, 0, 0))
    d = ImageDraw.Draw(canvas)
    d.rounded_rectangle((0, 0, TILE - 1, TILE - 1), radius=24 * S, fill=TILE_COLOR)
    draw_icon(d, kind)
    return canvas.resize((size, size), Image.Resampling.LANCZOS)


def label_font(size: int):
    try:
        return ImageFont.truetype(str(FONT), size)
    except OSError:
        return ImageFont.load_default()


def make_sheet():
    cols, rows = 4, 4
    cell_w, cell_h = 260, 280
    header = 74
    sheet = Image.new("RGB", (cols * cell_w, header + rows * cell_h), (246, 246, 246))
    d = ImageDraw.Draw(sheet)
    d.text((28, 20), "SCAD Render — 16 вариантов иконки", fill=(25, 25, 25), font=label_font(28))
    d.text((28, 52), "тёмная плитка · белая линия · 3D-печать и визуализация", fill=(100, 100, 100), font=label_font(14))
    for i, (num, name, kind) in enumerate(ICONS):
        col, row = i % cols, i // cols
        x = col * cell_w
        y = header + row * cell_h
        icon = render(kind, 148)
        sheet.paste(icon, (x + (cell_w - 148) // 2, y + 12), icon)
        text = f"{num} · {name}"
        tw = d.textlength(text, font=label_font(18))
        d.text((x + (cell_w - tw) / 2, y + 174), text, fill=(35, 35, 35), font=label_font(18))
        # small-size readability strip
        small = render(kind, 32)
        sheet.paste(small, (x + 64, y + 210), small)
        tiny = render(kind, 16)
        sheet.paste(tiny, (x + 112, y + 218), tiny)
        d.text((x + 154, y + 214), "32   16", fill=(130, 130, 130), font=label_font(11))
        d.line((x + 26, y + cell_h - 2, x + cell_w - 26, y + cell_h - 2), fill=(220, 220, 220), width=1)
    sheet.save(OUT / "icons-3d-sheet.png")
    return sheet


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for num, name, kind in ICONS:
        for size in (16, 32, 256):
            render(kind, size).save(OUT / f"icon-{num}-{kind}-{size}.png")
    make_sheet()
    print(f"wrote {len(ICONS)} icons to {OUT}")


if __name__ == "__main__":
    main()
