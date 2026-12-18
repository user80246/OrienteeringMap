# -*- coding: utf-8 -*-
"""Spectral-threshold calibration on independent samples (neither the
strip truth nor the sweep ledger):
  REAL class: transects across LAS building-cluster footprint edges
    (material boundaries defined by LAS, not by brightness).
  SHADOW class: transects across crown-shadow lateral boundaries on
    open ground (crowns with an LAS-open corridor along the approx.
    sun direction; transect perpendicular to it at mid-shadow).
Features from sg_checks.spectral_test with a dummy wide calibration
(none of the returned verdicts is used, only rho/gcorr/dexg).
"""
import json
import numpy as np

import sg_common as C
import sg_checks as K
import las_lib as L

# spectral_test reads thresholds from spectral_cal.json at import;
# monkeypatch to permissive so raw features are returned unbiased.
K.RHO_LO, K.RHO_HI, K.GCORR_MIN, K.DEXG_MAX = 0.0, 2.0, -2.0, 1e9

casters = json.load(open(C.SMW + "/casters.json"))


def feat(pts, n_out):
    r = K.spectral_test(np.asarray(pts, float), n_out)
    return (r["rho"], r["gcorr"], r["dexg"]) if r.get("ok") else None


real = []
for c in casters:
    if c["kind"] != "building":
        continue
    E, N = c["E"], c["N"]
    r = np.sqrt(c["area_m2"] / np.pi)
    for azd in (20, 110, 200, 290):
        a = np.radians(azd)
        n_out = (np.sin(a), np.cos(a))
        base = np.array([E + n_out[0] * r, N + n_out[1] * r])
        tang = np.array([np.cos(a), -np.sin(a)])
        pts = [base + tang * t for t in np.arange(-2.4, 2.41, 0.6)]
        f = feat(pts, n_out)
        if f:
            real.append(f)

# shadow class: crowns with open corridor along az 15 (approx sun dir
# from the physical setup; used ONLY to place sample transects, the
# features measured are independent of it)
gz = np.load(C.SMW + "/ground_raster.npy")
GX0, GY0 = -262.0, -211.0
ci = np.clip((L.X - GX0).astype(int), 0, 363)
cj = np.clip((L.Y - GY0).astype(int), 0, 361)
hg = L.Z - gz[cj, ci]
occ = np.zeros((362, 364), bool)
np.add.at(occ, (cj[(L.CLS != 2) & (hg > 2.0)],
                ci[(L.CLS != 2) & (hg > 2.0)]), True)
SH = np.array([np.sin(np.radians(15)), np.cos(np.radians(15))])
shadow = []
for c in casters:
    if c["kind"] != "crown" or c["top_h"] < 8.0:
        continue
    E, N, h = c["E"], c["N"], c["top_h"]
    r_fp = np.sqrt(c["area_m2"] / np.pi)
    ds = np.arange(r_fp + 0.5, r_fp + 1.2 * h, 0.5)
    ii = np.clip((E + SH[0] * ds - GX0).astype(int), 0, 363)
    jj = np.clip((N + SH[1] * ds - GY0).astype(int), 0, 361)
    if occ[jj, ii].mean() >= 0.10:
        continue
    # lateral shadow boundary: a line along SH at lateral offset
    # +0.85*r_fp from the shadow axis, spanning mid-shadow; the
    # spectral line is that boundary, its normal is lateral (tang),
    # strips sample shadow interior (toward axis) vs sunlit outside.
    tang = np.array([SH[1], -SH[0]])
    base = np.array([E, N]) + tang * (0.85 * r_fp)
    pts = [base + SH * s
           for s in np.arange(r_fp * 0.4, r_fp + 0.55 * h, 0.6)]
    f = feat(pts, (float(tang[0]), float(tang[1])))
    if f:
        shadow.append(f)

def stats(name, arr):
    a = np.array(arr)
    print(f"{name}: n={len(a)}")
    for j, nm in enumerate(("rho", "gcorr", "dexg")):
        print(f"  {nm}: p10 {np.percentile(a[:,j],10):.2f} med "
              f"{np.median(a[:,j]):.2f} p90 {np.percentile(a[:,j],90):.2f}")
    return a

ra = stats("REAL (building edges)", real)
sa = stats("SHADOW (crown shadow edges)", shadow)
# thresholds (graded design): rho range from the SHADOW class band
# distribution widened one step (penumbra dilutes band means; the
# near-offset rho_close used by the gate runs lower); dexg guard at
# the level separating material class changes (veg<->pavement runs
# 20-60; both calibration classes sit below ~15 at p90, so 10 is a
# coarse class guard, not a discriminator); gcorr is positive-only
# evidence (spanning linear features) - set where the REAL class
# almost never reaches (p90 0.26) and shadow cases with stall lines
# do; absent texture it simply never fires.
rho_lo = float(max(0.45, np.percentile(sa[:, 0], 5) - 0.15))
rho_hi = 0.95
gc = 0.30
de = 10.0
out = dict(rho_range=[rho_lo, rho_hi], gcorr_min=gc, dexg_max=de,
           real_n=len(real), shadow_n=len(shadow),
           real_med=[float(np.median(ra[:, j])) for j in range(3)],
           shadow_med=[float(np.median(sa[:, j])) for j in range(3)],
           note="graded: shadow_positive needs dimming+gcorr; "
                "dimming_consistent alone is weak evidence")
json.dump(out, open(C.HERE + "/spectral_cal.json", "w"), indent=1)
print("thresholds:", out)
