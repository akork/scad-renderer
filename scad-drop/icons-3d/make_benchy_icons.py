from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

# Reuse the exact tile/stroke helpers from the 16-icon sheet.
from make_icons import (
    FONT,
    S,
    TILE,
    TILE_COLOR,
    WHITE,
    circle,
    ellipse,
    line,
    p,
    poly,
    rect,
    w,
)

OUT = Path(__file__).resolve().parent
ICONS = [
    ("01", "Контур", "outline"),
    ("02", "Силуэт", "solid"),
    ("03", "Слои", "layers"),
    ("04", "На столе", "bed"),
    ("05", "В принтере", "printer"),
    ("06", "Медальон", "medallion"),
    ("07", "Low-poly", "lowpoly"),
    ("08", "Мини", "mini"),
]


def hull_outline(d: ImageDraw.ImageDraw, width=5):
    line(
        d,
        [
            (16, 64),
            (22, 80),
            (34, 88),
            (78, 88),
            (94, 77),
            (103, 66),
            (103, 62),
            (16, 62),
            (16, 64),
        ],
        width,
    )


def cabin_outline(d: ImageDraw.ImageDraw, width=5):
    line(
        d,
        [
            (38, 62),
            (38, 43),
            (43, 38),
            (70, 38),
            (76, 43),
            (76, 62),
        ],
        width,
    )
    # Roof cap and the two windows/door.
    line(d, [(36, 43), (78, 43)], 4)
    rect(d, 45, 48, 10, 9, radius=2, width_px=3)
    rect(d, 62, 48, 9, 13, radius=2, width_px=3)
    line(d, [(62, 55), (71, 55)], 2)


def chimney_outline(d: ImageDraw.ImageDraw, width=5):
    rect(d, 71, 19, 12, 20, radius=2, width_px=width)
    line(d, [(68, 19), (86, 19)], 4)
    line(d, [(74, 26), (80, 26)], 2)


def boat_line(d: ImageDraw.ImageDraw, width=5):
    hull_outline(d, width)
    cabin_outline(d, width)
    chimney_outline(d, width)
    # Deck and bow detail.
    line(d, [(24, 68), (96, 68)], 3)
    line(d, [(96, 68), (103, 64)], 3)


def boat_solid(d: ImageDraw.ImageDraw):
    # White tugboat silhouette with maroon cut-outs.
    poly(d, [(16, 62), (103, 62), (96, 77), (78, 88), (34, 88), (20, 78)])
    rect(d, 38, 38, 38, 24, radius=5, outline=WHITE, width_px=5, fill=WHITE)
    rect(d, 71, 19, 12, 20, radius=2, outline=WHITE, width_px=4, fill=WHITE)
    # Cut-outs.
    rect(d, 45, 48, 10, 9, radius=2, outline=WHITE, width_px=0, fill=TILE_COLOR)
    rect(d, 62, 48, 9, 13, radius=2, outline=WHITE, width_px=0, fill=TILE_COLOR)
    line(d, [(24, 68), (95, 68)], 3, TILE_COLOR)
    line(d, [(72, 26), (82, 26)], 2, TILE_COLOR)


def boat_small(d: ImageDraw.ImageDraw):
    # Deliberately chunkier for 16/32 px.
    poly(d, [(15, 62), (104, 62), (96, 78), (80, 88), (34, 88), (20, 78)])
    rect(d, 37, 37, 40, 25, radius=6, outline=WHITE, width_px=5, fill=WHITE)
    rect(d, 72, 18, 12, 20, radius=2, outline=WHITE, width_px=4, fill=WHITE)
    rect(d, 46, 47, 10, 10, radius=2, outline=WHITE, width_px=0, fill=TILE_COLOR)
    rect(d, 63, 47, 8, 13, radius=2, outline=WHITE, width_px=0, fill=TILE_COLOR)


def draw_benchy(d: ImageDraw.ImageDraw, kind: str):
    if kind == "outline":
        boat_line(d)
    elif kind == "solid":
        boat_solid(d)
    elif kind == "layers":
        boat_line(d)
        # Horizontal slicer layers across the hull.
        for y in (68, 73, 78, 83):
            line(d, [(22, y), (96, y)], 3)
    elif kind == "bed":
        boat_line(d, 4)
        line(d, [(14, 95), (106, 95)], 5)
        line(d, [(26, 101), (94, 101)], 3)
        # Nozzle above the boat.
        line(d, [(60, 10), (60, 19)], 3)
        poly(d, [(53, 19), (67, 19), (64, 27), (56, 27)])
    elif kind == "printer":
        rect(d, 14, 12, 92, 92, radius=8, width_px=4)
        line(d, [(14, 30), (106, 30)], 3)
        line(d, [(14, 91), (106, 91)], 3)
        boat_line(d, 4)
        line(d, [(60, 30), (60, 38)], 2)
    elif kind == "medallion":
        circle(d, 60, 60, 43, width_px=5)
        boat_line(d, 4)
        line(d, [(22, 96), (98, 96)], 3)
    elif kind == "lowpoly":
        # Faceted white silhouette: hull, cabin and chimney as flat planes.
        poly(d, [(16, 62), (54, 62), (54, 88), (34, 88), (20, 78)])
        poly(d, [(54, 62), (103, 62), (96, 77), (78, 88), (54, 88)])
        poly(d, [(38, 38), (76, 38), (76, 62), (38, 62)])
        poly(d, [(71, 19), (83, 19), (83, 39), (71, 39)])
        for pts in (
            [(38, 38), (54, 62)],
            [(76, 38), (54, 62)],
            [(54, 62), (54, 88)],
            [(71, 39), (76, 62)],
        ):
            line(d, pts, 2, TILE_COLOR)
    elif kind == "mini":
        boat_small(d)


def render(kind: str, size: int = 256) -> Image.Image:
    canvas = Image.new("RGBA", (TILE, TILE), (0, 0, 0, 0))
    d = ImageDraw.Draw(canvas)
    d.rounded_rectangle((0, 0, TILE - 1, TILE - 1), radius=24 * S, fill=TILE_COLOR)
    draw_benchy(d, kind)
    return canvas.resize((size, size), Image.Resampling.LANCZOS)


def label_font(size: int):
    try:
        return ImageFont.truetype(str(FONT), size)
    except OSError:
        return ImageFont.load_default()


def make_sheet():
    cols, rows = 4, 2
    cell_w, cell_h = 260, 280
    header = 74
    sheet = Image.new("RGB", (cols * cell_w, header + rows * cell_h), (246, 246, 246))
    d = ImageDraw.Draw(sheet)
    d.text((28, 20), "SCAD Render — Benchy", fill=(25, 25, 25), font=label_font(28))
    d.text((28, 52), "минималистичные варианты · тёмная плитка · белая линия", fill=(100, 100, 100), font=label_font(14))
    for i, (num, name, kind) in enumerate(ICONS):
        col, row = i % cols, i // cols
        x = col * cell_w
        y = header + row * cell_h
        icon = render(kind, 148)
        sheet.paste(icon, (x + (cell_w - 148) // 2, y + 12), icon)
        text = f"{num} · {name}"
        tw = d.textlength(text, font=label_font(18))
        d.text((x + (cell_w - tw) / 2, y + 174), text, fill=(35, 35, 35), font=label_font(18))
        small = render(kind, 32)
        sheet.paste(small, (x + 64, y + 210), small)
        tiny = render(kind, 16)
        sheet.paste(tiny, (x + 112, y + 218), tiny)
        d.text((x + 154, y + 214), "32   16", fill=(130, 130, 130), font=label_font(11))
        d.line((x + 26, y + cell_h - 2, x + cell_w - 26, y + cell_h - 2), fill=(220, 220, 220), width=1)
    sheet.save(OUT / "benchy-icons-sheet.png")


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for num, name, kind in ICONS:
        for size in (16, 32, 256):
            render(kind, size).save(OUT / f"benchy-{num}-{kind}-{size}.png")
    make_sheet()
    print(f"wrote {len(ICONS)} Benchy icons to {OUT}")


if __name__ == "__main__":
    main()
