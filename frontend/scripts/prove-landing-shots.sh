#!/usr/bin/env bash
# Landing page screenshot: proof-landing.html (written by
# prove-welcome.test.tsx from the REAL Landing component in visitor
# view + the app's built CSS) -> proof-landing.png.
#
# Renderer note: the bundled Chromium is policy-gated against headless
# use, so the page is rendered with WeasyPrint (pure-local HTML/CSS
# engine) + pdftoppm — same pipeline as prove-phase-j-shots.sh.
# Known renderer differences vs a real browser: Chinese glyphs fall
# back to a local CJK font (the app's Geist has no CJK anyway), the
# hero contour draw-in animation is static, backdrop blur/rotation
# niceties may render plainly, and `svh` units are approximated.
# Layout, content and link destinations are the app's own.
#
# Setup (once): python3 -m venv ~/workspace/tools/weasy-venv && ~/workspace/tools/weasy-venv/bin/pip install weasyprint
set -euo pipefail
cd "$(dirname "$0")"
WZ=~/workspace/tools/weasy-venv/bin/python
"$WZ" - <<'EOF'
from weasyprint import HTML, CSS
# One tall page so the whole landing (header, hero, features, footer)
# lands in a single shot. WeasyPrint stacks the hero's two-column
# grid vertically, so the page is made extra tall and the trailing
# blank is trimmed off the PNG below.
extra = CSS(string="@page { size: 1560px 3200px; margin: 0 } html,body{margin:0;padding:0}")
HTML(filename="proof-landing.html").render(stylesheets=[extra]).write_pdf("proof-landing.pdf")
print("pdf rendered")
EOF
pdftoppm -png -r 96 -singlefile proof-landing.pdf proof-landing
"$WZ" - <<'EOF'
# The root div's min-h-svh stretches to the (deliberately oversized)
# page height, so below the footer there is a tail of uniform page
# background (#f8fafc). Trim to the last row that differs from it.
from PIL import Image
im = Image.open("proof-landing.png").convert("RGB")
w, h = im.size
px = im.load()
BG = (248, 250, 252)
def is_bg_row(y):
    return all(
        abs(px[x, y][0] - BG[0]) <= 6 and abs(px[x, y][1] - BG[1]) <= 6 and abs(px[x, y][2] - BG[2]) <= 6
        for x in range(0, w, 8)
    )
last = h - 1
while last > 0 and is_bg_row(last):
    last -= 1
out = im.crop((0, 0, w, min(h, last + 41)))
out.save("proof-landing.png")
print("trimmed to", out.size)
EOF
rm -f proof-landing.pdf
echo "proof-landing.png done"
