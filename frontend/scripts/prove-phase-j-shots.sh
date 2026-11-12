#!/usr/bin/env bash
# Phase J station screenshots: proof-station1..4.html (written by
# prove-phase-j.test.tsx from the REAL components + the app's built
# CSS) -> PNG.
#
# Renderer note: the bundled Chromium is policy-gated against headless
# use, so the pages are rendered with WeasyPrint (pure-local HTML/CSS
# engine) + pdftoppm. Known renderer differences vs a real browser:
# range inputs draw as number fields, the stepper's pulse renders as a
# filled pill, and SVG <text> halos render lightly. Layout, content
# and state are the app's own.
#
# WeasyPrint quirk: with the tall survey rail present it drops the
# following flex siblings, so station 2 is composited with PIL from
# two renders of the same real components (rail alone; map+inspector
# alone) — every pixel still comes from the real UI.
#
# Setup (once): python3 -m venv ~/workspace/tools/weasy-venv && ~/workspace/tools/weasy-venv/bin/pip install weasyprint
set -euo pipefail
cd "$(dirname "$0")"
WZ=~/workspace/tools/weasy-venv/bin/python
"$WZ" - <<'EOF'
from weasyprint import HTML, CSS
extra = CSS(string="@page { size: 1560px 980px; margin: 0 } html,body{margin:0;padding:0}")
for n in (1, 2, 3, 4):
    HTML(filename=f"proof-station{n}.html").render(stylesheets=[extra]).write_pdf(f"proof-station{n}.pdf")
print("pdfs rendered")
EOF
for n in 1 2 3 4; do pdftoppm -png -r 96 -singlefile "proof-station$n.pdf" "proof-station$n"; done
"$WZ" - <<'EOF'
# Station 2 composite (see header note): left-column strip from the
# full render; header + map + inspector from the no-column render.
import re
from weasyprint import HTML, CSS
from PIL import Image
html = open("proof-station2.html").read()
# Excise the whole left column (rail + selection dock, marked
# data-leftcol in prove-phase-j) with balanced-div scanning.
start = html.index('<div data-leftcol="1"')
depth = 0
i = start
while True:
    nxt_open = html.find("<div", i)
    nxt_close = html.find("</div>", i)
    if nxt_close == -1:
        raise SystemExit("unbalanced leftcol div")
    if nxt_open != -1 and nxt_open < nxt_close:
        depth += 1
        i = nxt_open + 4
    else:
        depth -= 1
        i = nxt_close + len("</div>")
        if depth == 0:
            break
nopal = html[:start] + html[i:]
extra = CSS(string="@page { size: 1560px 980px; margin: 0 } html,body{margin:0;padding:0}")
HTML(string=nopal, base_url=".").render(stylesheets=[extra]).write_pdf("/tmp/st2-nopal.pdf")
import subprocess
subprocess.run(["pdftoppm", "-png", "-r", "96", "-singlefile", "/tmp/st2-nopal.pdf", "/tmp/st2-nopal"], check=True)
full = Image.open("proof-station2.png")
npimg = Image.open("/tmp/st2-nopal.png")
W, H, HEAD, PALW = 1560, 980, 52, 224
out = Image.new("RGB", (W, H), (226, 232, 240))
out.paste(npimg.crop((0, 0, W, HEAD)), (0, 0))
out.paste(full.crop((0, HEAD, PALW, H)), (0, HEAD))
out.paste(npimg.crop((0, HEAD, W - PALW, H)), (PALW, HEAD))
out.save("proof-station2.png")
print("station2 composited")
EOF
rm -f proof-station*.pdf
echo "proof-station1..4.png done"
