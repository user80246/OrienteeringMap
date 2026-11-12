#!/usr/bin/env bash
# v1.6 station-1 screenshots (HTML written by prove-base-gen.test.tsx
# from the REAL components + the app's built CSS) -> PNG via
# WeasyPrint + pdftoppm (this machine's Chromium is policy-gated
# against headless use; see prove-phase-j-shots.sh).
#
# WeasyPrint quirks handled here, same as the Phase J pipeline:
#  - it drops flex siblings next to the map area's absolutely
#    positioned children, so the generate-mode page is composited
#    with PIL from separate renders of the same real components
#    (header strip / map area / inspector) at exact geometry;
#  - CSS grid renders loosely, so the mode-switch tabs look wider
#    in these renders than in a real browser (the SSR proofs assert
#    the grid structure; the fixed two-line return-align button is
#    verified on the tall inspector render, where no grid sits
#    above it in the crop that matters).
# The live MapLibre map cannot render in this pipeline — the centre
# shows BaseGenMap's real loading state.
set -euo pipefail
cd "$(dirname "$0")"
WZ=~/workspace/tools/weasy-venv/bin/python
"$WZ" - <<'EOF'
from weasyprint import HTML, CSS
page = lambda w, h: CSS(string=f"@page {{ size: {w}px {h}px; margin: 0 }} html,body{{margin:0;padding:0}}")
HTML(filename="proof-station1-gen.html").render(stylesheets=[page(1560, 980)]).write_pdf("/tmp/pg-frame.pdf")
HTML(filename="proof-station1-gen-centre.html").render(stylesheets=[page(1332, 928)]).write_pdf("/tmp/pg-centre.pdf")
HTML(filename="proof-station1-gen-inspector.html").render(stylesheets=[page(228, 928)]).write_pdf("/tmp/pg-insp.pdf")
HTML(filename="proof-station1-upload.html").render(stylesheets=[page(1560, 980)]).write_pdf("/tmp/pu-frame.pdf")
HTML(filename="proof-station1-upload-inspector.html").render(stylesheets=[page(228, 1500)]).write_pdf("/tmp/pu-insp.pdf")
print("pdfs rendered")
EOF
pdftoppm -png -r 96 -singlefile /tmp/pg-frame.pdf /tmp/pg-frame
pdftoppm -png -r 96 -singlefile /tmp/pg-centre.pdf /tmp/pg-centre
pdftoppm -png -r 96 -singlefile /tmp/pg-insp.pdf /tmp/pg-insp
pdftoppm -png -r 96 -singlefile /tmp/pu-frame.pdf proof-station1-upload
pdftoppm -png -r 96 -singlefile /tmp/pu-insp.pdf proof-station1-upload-inspector
"$WZ" - <<'EOF'
from PIL import Image
frame = Image.open("/tmp/pg-frame.png")      # header strip (0..52) is faithful
centre = Image.open("/tmp/pg-centre.png")    # 1332x928
insp = Image.open("/tmp/pg-insp.png")        # 228x928
out = Image.new("RGB", (1560, 980), (226, 232, 240))
out.paste(frame.crop((0, 0, 1560, 52)), (0, 0))
out.paste(centre, (0, 52))
out.paste(insp, (1332, 52))
out.save("proof-station1-gen.png")
print("gen page composited")
EOF
rm -f /tmp/pg-*.pdf /tmp/pu-*.pdf
echo "proof-station1-gen.png / proof-station1-upload.png / proof-station1-upload-inspector.png done"
