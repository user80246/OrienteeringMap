#!/usr/bin/env python3
"""Phase I pixel proof — companion to prove-phase-i.test.tsx.

Rasterises the two SVGs that test wrote and asserts sampled pixels:
  fixture (400x300 sheet, rendered at 800x600 -> 2 px per sheet unit):
    * untouched open land stays ISOM yellow (content survives)
    * the brushed sine band is WHITE along its whole centreline
      (continuous band — no gaps, no dot strings)
    * a control ring lying on the band is whitened away
    * a control ring away from the band stays course-magenta
    * a sponsor logo placed ON the band stays magenta — layout
      furniture always paints above the whiteout
  sample map -> proof-whiteout.png (eyeball render).

Run after the vitest proof:
  ~/workspace/tools/orienteering-venv/bin/python scripts/prove-phase-i-pixels.py
"""
import math
import os
import sys

import cairosvg
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
fails = []


def check(name, cond, detail=""):
    print(("ok  " if cond else "FAIL") + f" {name} {detail}")
    if not cond:
        fails.append(name)


def render(svg_name, png_name, width):
    src = os.path.join(HERE, svg_name)
    dst = os.path.join(HERE, png_name)
    cairosvg.svg2png(url=src, write_to=dst, output_width=width)
    return Image.open(dst).convert("RGB")


# ---------- fixture ----------
img = render("proof-whiteout-fixture.svg", "proof-whiteout-fixture.png", 800)


def px(x, y):
    return img.getpixel((int(round(2 * x)), int(round(2 * y))))


def is_white(c, tol=248):
    return all(v >= tol for v in c)


# untouched content: open-land yellow #FFC233 at (60, 60)
c = px(60, 60)
check("off-band content is open-land yellow", abs(c[0] - 255) <= 16 and abs(c[1] - 194) <= 16 and abs(c[2] - 51) <= 16, str(c))

# the whole centreline of the sine band is white (continuous band)
band_ok = True
worst = None
for x in range(20, 381, 15):
    y = 150 + 12 * math.sin((x - 20) / 45)
    c = px(x, y)
    if not is_white(c, 245):
        band_ok = False
        worst = (x, round(y, 1), c)
check("band centreline continuously white", band_ok, f"worst={worst}")

# control ring on the band is whitened (200,150) ring point (185,150)
c = px(185, 150)
check("control on the band is whitened", is_white(c), str(c))

# control ring off the band stays course magenta (330,60), ring at 200 deg
c = px(330 + 15 * math.cos(math.radians(200)), 60 + 15 * math.sin(math.radians(200)))
check("control off the band stays magenta", c[0] >= 140 and c[1] <= 110 and c[0] - c[1] >= 80, str(c))

# sponsor logo centred ON the band (200,150) stays visible magenta
c = px(200, 150)
check("logo on the band stays visible (furniture above whiteout)",
      not is_white(c, 200) and c[0] >= 140 and c[1] <= 120 and c[2] >= 80, str(c))

# ---------- eyeball render ----------
render("proof-whiteout.svg", "proof-whiteout.png", 1500)
print("proof-whiteout.png written (eyeball: brushed corners, logo on whiteout)")

if fails:
    print(f"\n{len(fails)} PIXEL CHECKS FAILED")
    sys.exit(1)
print("\nALL PIXEL CHECKS PASSED")
