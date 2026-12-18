"""Render original COLONY ZERO brand artwork. Requires optional Pillow."""
from math import cos, sin, pi
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "branding"
OUT.mkdir(parents=True, exist_ok=True)
S = 2
im = Image.new("RGB", (1280 * S, 640 * S))
d = ImageDraw.Draw(im)


def line(points, color, width=1):
    d.line([(round(x * S), round(y * S)) for x, y in points], fill=color, width=round(width * S), joint="curve")


def font(size, bold=False):
    names = ["C:/Windows/Fonts/segoeuib.ttf" if bold else "C:/Windows/Fonts/segoeui.ttf",
             "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]
    for name in names:
        if Path(name).exists():
            return ImageFont.truetype(name, size * S)
    return ImageFont.load_default(size=size * S)


def label(x, y, text, size, color, bold=False):
    d.text((x * S, y * S), text, font=font(size, bold), fill=color, stroke_width=0)


for y in range(640 * S):
    t = y / (640 * S)
    d.line([(0, y), (1280 * S, y)], fill=(round(15 - 7 * t), round(29 - 15 * t), round(45 - 24 * t)))
for x in range(0, 1281, 32):
    line([(x, 0), (x, 640)], "#182d3b")
for y in range(0, 641, 32):
    line([(0, y), (1280, y)], "#182d3b")
line([(48, 64), (1232, 64)], "#34505e")
line([(48, 576), (1232, 576)], "#34505e")
label(48, 24, "CZ / RESEARCH SYSTEMS", 15, "#76d9dc", True)
label(1000, 24, "LOCAL-FIRST  /  01", 15, "#88a5b2")
label(64, 190, "COLONY ZERO", 60, "#e3f2f5", True)
label(68, 275, "Intelligence, visualized.", 29, "#80e6e6")
label(68, 352, "Multi-agent research laboratory", 20, "#a3bac5")
label(48, 592, "EXPERIMENTAL  /  MOCK BY DEFAULT", 14, "#8ba8b5")
label(1050, 592, "COLONY ZERO", 14, "#76d9dc", True)

cx, cy = 946, 316
for r in (185, 158, 123, 82, 40):
    pts = [(cx + r * cos(i * 2 * pi / 96), cy + r * sin(i * 2 * pi / 96)) for i in range(97)]
    line(pts, "#2b6676" if r != 123 else "#54c7d0", 2 if r == 123 else 1)
for i in range(12):
    a = i * pi / 6
    line([(cx + 160 * cos(a), cy + 160 * sin(a)), (cx + 180 * cos(a), cy + 180 * sin(a))], "#5ad8db", 3)
for r in (70, 29):
    pts = [(cx + r * cos(pi / 6 + i * pi / 3), cy + r * sin(pi / 6 + i * pi / 3)) for i in range(7)]
    line(pts, "#8bf5ef", 3)
line([(cx - 44, cy), (cx, cy - 24), (cx + 44, cy), (cx, cy + 24), (cx - 44, cy)], "#43a5b5", 2)
im.resize((1280, 640), Image.Resampling.LANCZOS).save(OUT / "social-preview.png", optimize=True)
print("Wrote docs/branding/social-preview.png (1280 × 640)")
