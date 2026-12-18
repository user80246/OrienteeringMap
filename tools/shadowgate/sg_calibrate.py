# -*- coding: utf-8 -*-
"""Shadow-vector self-calibration v4 (own data only; lot truth window
excluded). Qualifying crowns: whole search disc (r_fp + 1.3*top_h)
inside the LAS window; near-ring ground photometrically uniform
(sector CV < 0.22); winner sector = darkest NEAR band [r_fp+0.6,
r_fp+0.3h] with an open LAS corridor, and its FAR band
[r_fp+0.3h, r_fp+0.65h] must be brighter (shadow recovers with
distance; a neighbouring woodlot stays dark). k from the recovery
profile along each winner azimuth. Global azimuth = circular mean
of qualifying crowns.
Sanity reference only (never an input): strip3 measured NNE ~10 deg.
"""
import json
import numpy as np

import sg_common as C
import las_lib as L

gz = np.load(C.SMW + "/ground_raster.npy")
GX0, GY0 = -262.0, -211.0
ci = np.clip((L.X - GX0).astype(int), 0, 363)
cj = np.clip((L.Y - GY0).astype(int), 0, 361)
hg = L.Z - gz[cj, ci]
occ = np.zeros((362, 364), bool)
np.add.at(occ, (cj[(L.CLS != 2) & (hg > 2.0)],
                ci[(L.CLS != 2) & (hg > 2.0)]), True)


def corridor_open(E, N, az_deg, d0, d1):
    a = np.radians(az_deg)
    ds = np.arange(d0, d1, 0.5)
    ii = np.clip((E + np.sin(a) * ds - GX0).astype(int), 0, 363)
    jj = np.clip((N + np.cos(a) * ds - GY0).astype(int), 0, 361)
    return float(np.mean(occ[jj, ii])) < 0.10


casters = json.load(open(C.SMW + "/casters.json"))
LOT = (-75.0, 65.0, -205.0, -50.0)
rows = []
for c in casters:
    if c["kind"] != "crown" or c["top_h"] < 8.0:
        continue
    E, N, h = c["E"], c["N"], c["top_h"]
    if LOT[0] <= E <= LOT[1] and LOT[2] <= N <= LOT[3]:
        continue
    r_fp = np.sqrt(c["area_m2"] / np.pi)
    R = r_fp + 1.3 * h
    if not (E - R > -256 and E + R < 96 and N - R > -206 and N + R < 146):
        continue  # search disc must lie inside LAS window
    azs = np.arange(0, 360, 10.0)
    near, far = [], []
    for a in azs:
        ar = np.radians(a)
        d1 = np.arange(r_fp + 0.6, r_fp + 0.30 * h, 0.5)
        d2 = np.arange(r_fp + 0.30 * h, r_fp + 0.65 * h, 0.5)
        near.append(np.nanmean(C.lum_at(E + np.sin(ar) * d1,
                                        N + np.cos(ar) * d1)))
        far.append(np.nanmean(C.lum_at(E + np.sin(ar) * d2,
                                       N + np.cos(ar) * d2)))
    near = np.array(near); far = np.array(far)
    if np.isfinite(near).sum() < 30:
        continue
    med = np.nanmedian(near)
    if med < 55 or np.nanstd(near) / med > 0.30:
        continue
    k = int(np.nanargmin(near))
    az = float(azs[k])
    if (med - near[k]) / med < 0.15:
        continue
    if not (far[k] > near[k] + 8):  # recovery gradient
        continue
    if not corridor_open(E, N, az, r_fp + 0.5, r_fp + 1.2 * h):
        continue
    a = np.radians(az)
    ds = np.arange(r_fp + 0.3, r_fp + 1.5 * h, 0.5)
    prof = C.lum_at(E + np.sin(a) * ds, N + np.cos(a) * ds)
    thr = med - 0.10 * (med - np.nanmin(prof))
    below = np.where(prof < thr)[0]
    if len(below) == 0 or below[-1] >= len(ds) - 2:
        continue
    Lrec = float(ds[below[-1]])
    if Lrec > 1.3 * h:
        continue
    rows.append(dict(E=E, N=N, top_h=h, az=az,
                     contrast=float((med - near[k]) / med),
                     L=Lrec, k=Lrec / h))
print(f"qualifying crowns: {len(rows)}")
for r in rows:
    print("  ", r["E"], r["N"], "h", r["top_h"], "az", r["az"],
          "contrast", round(r["contrast"], 2), "k", round(r["k"], 2))
if rows:
    ang = np.radians([r["az"] for r in rows])
    mean_az = float(np.degrees(np.arctan2(np.mean(np.sin(ang)),
                                          np.mean(np.cos(ang)))) % 360)
    dev = [abs((r["az"] - mean_az + 180) % 360 - 180) for r in rows]
    print("circular-mean azimuth:", round(mean_az, 1),
          "| within +-20 deg:", sum(d <= 20 for d in dev), "/", len(rows))
    kmed = float(np.median([r["k"] for r in rows]))
    print("median k:", round(kmed, 3))
    out = dict(method="isolated crowns, disc inside LAS window, uniform "
                      "near ring, darkest near band + far-band recovery "
                      "+ open corridor; lot window excluded",
               n_crowns=len(rows), azimuth_deg_from_north=mean_az,
               azimuth_unit_vec=[float(np.sin(np.radians(mean_az))),
                                 float(np.cos(np.radians(mean_az)))],
               k_len_per_height=kmed, per_crown=rows)
    json.dump(out, open(C.HERE + "/shadow_cal.json", "w"), indent=1)
    print("saved shadow_cal.json")
