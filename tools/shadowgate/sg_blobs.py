# -*- coding: utf-8 -*-
"""Transient-blob layer (check 3): compact above-ground LAS clusters
0.4-2.3 m tall on flat paved ground, outside caster footprints -
the parked-car signature. Built once over the LAS window.
"""
import json
import numpy as np
from scipy import ndimage

import sg_common as C
import las_lib as L
import sg_casters

gz = np.load(C.SMW + "/ground_raster.npy")
GX0, GY0 = -262.0, -211.0
ci = np.clip((L.X - GX0).astype(int), 0, 363)
cj = np.clip((L.Y - GY0).astype(int), 0, 361)
hg = L.Z - gz[cj, ci]

casters = sg_casters.load_casters()
# rasterise caster footprint discs (0.5 m grid over LAS window)
RES = 0.5
GW, GH = int(361 / RES), int(359 / RES)
E0g, N0g = -261.0, -210.0
in_caster = np.zeros((GH, GW), bool)
for c in casters:
    r = c["r_fp"] + 0.5
    i0 = max(0, int((c["E"] - r - E0g) / RES)); i1 = min(GW, int((c["E"] + r - E0g) / RES) + 1)
    j0 = max(0, int((c["N"] - r - N0g) / RES)); j1 = min(GH, int((c["N"] + r - N0g) / RES) + 1)
    yy, xx = np.mgrid[j0:j1, i0:i1]
    EE = E0g + (xx + 0.5) * RES; NN = N0g + (yy + 0.5) * RES
    in_caster[j0:j1, i0:i1] |= (np.hypot(EE - c["E"], NN - c["N"]) < r)

sel = (L.CLS != 2) & (hg > 0.4) & (hg < 2.3)
gi = np.clip(((L.X[sel] - E0g) / RES).astype(int), 0, GW - 1)
gj = np.clip(((L.Y[sel] - N0g) / RES).astype(int), 0, GH - 1)
grid = np.zeros((GH, GW), int)
np.add.at(grid, (gj, gi), 1)
occ = (grid >= 3) & ~in_caster
lab, n = ndimage.label(occ, structure=np.ones((3, 3), bool))
blobs = []
for i, sl in enumerate(ndimage.find_objects(lab), start=1):
    m = lab[sl] == i
    area = float(m.sum()) * RES ** 2
    if not (2.0 <= area <= 16.0):
        continue
    h_m = (sl[0].stop - sl[0].start) * RES
    w_m = (sl[1].stop - sl[1].start) * RES
    Llong, Lshort = max(h_m, w_m), min(h_m, w_m)
    if not (1.4 <= Llong <= 6.5 and 1.2 <= Lshort <= 2.8):
        continue
    ys, xs = np.nonzero(m)
    Ec = E0g + (sl[1].start + xs.mean() + 0.5) * RES
    Nc = N0g + (sl[0].start + ys.mean() + 0.5) * RES
    # ground flatness under the blob (b1 ground raster, 1 m)
    gi1 = int(Ec - GX0); gj1 = int(Nc - GY0)
    patch = gz[max(0, gj1 - 3):gj1 + 4, max(0, gi1 - 3):gi1 + 4]
    if patch.size == 0 or float(np.nanstd(patch)) > 0.15:
        continue
    # paved beneath: ortho bright-ish, low ExG at centroid
    lv = float(C.best_lum(np.array([Ec]), np.array([Nc]))[0])
    ev = float(C.best_exg(np.array([Ec]), np.array([Nc]))[0])
    if not (lv > 90 and ev < 35):
        continue
    blobs.append(dict(E=round(float(Ec), 2), N=round(float(Nc), 2),
                      area_m2=round(area, 1), len_m=round(float(Llong), 1),
                      wid_m=round(float(Lshort), 1),
                      bbox=[round(E0g + sl[1].start * RES, 1),
                            round(N0g + sl[0].start * RES, 1),
                            round(E0g + sl[1].stop * RES, 1),
                            round(N0g + sl[0].stop * RES, 1)]))
print(f"transient blobs: {len(blobs)}")
json.dump(blobs, open(C.HERE + "/blobs.json", "w"), indent=1)
