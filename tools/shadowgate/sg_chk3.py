# -*- coding: utf-8 -*-
"""Check 3 redesigned (2026-12-03): cross-date BLOB-LEVEL chromatic
comparison for transient objects (parked cars) on a traced outline.

Why the V4 design failed (repair-report-shadowgate-2026-11-30.md §6):
  (a) the LAS compact-blob route is structurally empty on this data
      (CoV LAS filters vehicles into the ground class), and
  (b) the cross-date STRIP-ratio test averages a ~2 m compact blob
      into a long strip median - insensitive by construction.

Redesign: work on blobs, not strips, in colour space, not luminance.
For a window around the span, sample CoV 2022 ortho (own backend
data, lot native mosaic) and Esri World Imagery (different date,
cached tiles) onto a common 0.15 m grid; robustly align Esri to CoV
per channel (percentile gain/offset over the whole window - a
vehicle is a small minority of the window, so the alignment is
background-dominated); form the per-pixel normalised chromatic
distance D; threshold, clean, and label connected components.
A component is a TRANSIENT (present in the traced epoch only) iff
ALL of:
  * shape: vehicle-footprint priors (area, bbox dims, fill) - the
    same family as the retired sg_blobs design bounds;
  * attribution: the component's median colour deviates strongly
    from ITS OWN CoV surround (present in CoV) AND matches its Esri
    surround (absent in Esri - the other epoch shows background).
    Cross-date shadow/phenology differences fail this in one
    direction or the other (they are diffuse, thin, or present in
    both epochs' texture), as the calibration record shows.
  * proximity: the component footprint comes within DIST_M of the
    span (the old transient_near convention, 1.6 m).

Thresholds are frozen in chk3_cal.json, calibrated by
sg_chk3_cal.py on windows DISJOINT from every validation span
(the two known cars, ISL-05, the bay-band chains): T_D is the
smallest grid value with zero full-criteria false positives in
calibration; shape bounds are a-priori vehicle priors, not fitted
to the validation cars. Abstains (returns no hit) outside Esri
coverage or where the window lacks valid pixels.
"""
import json
import os

import numpy as np
from scipy import ndimage

import sg_common as C

HERE = os.path.dirname(os.path.abspath(__file__))
RES = 0.15
DIST_M = 1.6

try:
    _cal = json.load(open(os.path.join(HERE, "chk3_cal.json")))
except Exception:
    _cal = {}
T_D = float(_cal.get("T_D") or 3.5)
AREA_MIN = float(_cal.get("area_min_m2", 1.5))
AREA_MAX = float(_cal.get("area_max_m2", 20.0))
DIM_MIN = float(_cal.get("dim_min_m", 1.2))
DIM_MAX = float(_cal.get("dim_max_m", 7.5))
FILL_MIN = float(_cal.get("fill_min", 0.40))
COV_DEV_MIN = float(_cal.get("cov_dev_min", 4.0))
ESR_DEV_MAX = float(_cal.get("esr_dev_max", 2.0))
# Shadow veto (neutral-gain model): a cast shadow is, to first
# order, the SAME surface under a near-neutral multiplicative
# dimming - per-channel blob/surround ratios all < 1 with a small
# spread. A vehicle has its own colour: ratios > 1 (bright car) or
# a wide spread (coloured car). Bounds set from the lamp-head
# shadow blobs in the calibration windows (spreads 1.04-1.08) with
# margin; neutral-dark vehicles are the known blind spot of this
# test (registered in the validation report).
SHADOW_RATIO_MAX = float(_cal.get("shadow_ratio_max", 0.95))
SHADOW_SPREAD_MAX = float(_cal.get("shadow_spread_max", 1.30))
# Pavement gate: a transient that can bend a traced outline sits
# ON the paved surface being traced. A cross-date blob on a
# vegetated surface (median strip, lawn, canopy) is phenology /
# shadow territory, not a parked vehicle. ExG class boundary from
# the calibration windows: pavement-dominated windows have median
# ExG 8-11, vegetation-dominated 35-50; 20 sits in the empty gap.
EXG_MAX = float(_cal.get("exg_max", 20.0))


def _cov_rgb(E, N):
    return np.stack([C.sample_bilinear(C.LOT_RGB[ch].astype(np.float32),
                                       E, N, lot=True)
                     for ch in range(3)], axis=-1)


def _esr_rgb(E, N):
    import sg_esri as S
    x, y = S.esri_px(E, N)
    H, W = S.ESRI_RGB.shape[:2]
    x0 = np.floor(x).astype(int); y0 = np.floor(y).astype(int)
    fx = x - x0; fy = y - y0
    ok = (x0 >= 0) & (y0 >= 0) & (x0 < W - 1) & (y0 < H - 1)
    x0c = np.clip(x0, 0, W - 2); y0c = np.clip(y0, 0, H - 2)
    out = []
    for ch in range(3):
        arr = S.ESRI_RGB[:, :, ch].astype(np.float32)
        v = (arr[y0c, x0c] * (1 - fx) * (1 - fy)
             + arr[y0c, x0c + 1] * fx * (1 - fy)
             + arr[y0c + 1, x0c] * (1 - fx) * fy
             + arr[y0c + 1, x0c + 1] * fx * fy)
        out.append(np.where(ok, v, np.nan))
    return np.stack(out, axis=-1)


def diff_map(e0, e1, n0, n1, res=RES):
    """Normalised chromatic distance D on a common grid.
    Returns (D, cov_rgb, esr_rgb, valid_mask, EE, NN)."""
    es = np.arange(e0, e1 + 1e-9, res)
    ns = np.arange(n1, n0 - 1e-9, -res)
    EE, NN = np.meshgrid(es, ns)
    A = _cov_rgb(EE, NN)
    B = _esr_rgb(EE, NN)
    valid = np.isfinite(A).all(axis=2) & np.isfinite(B).all(axis=2)
    D = np.full(EE.shape, np.nan)
    if valid.sum() >= 200:
        a = A[valid]; b = B[valid]
        R = np.empty_like(a)
        for ch in range(3):
            pa = np.percentile(a[:, ch], [16, 50, 84])
            pb = np.percentile(b[:, ch], [16, 50, 84])
            gain = (pa[2] - pa[0]) / max(pb[2] - pb[0], 1e-6)
            gain = min(max(gain, 0.5), 2.0)
            off = pa[1] - gain * pb[1]
            R[:, ch] = a[:, ch] - (gain * b[:, ch] + off)
        s = 1.4826 * np.median(np.abs(R - np.median(R, axis=0)),
                               axis=0) + 3.0
        D[valid] = np.sqrt(np.sum((R / s) ** 2, axis=1))
    return D, A, B, valid, EE, NN


def detect_blobs(e0, e1, n0, n1, T=None):
    """All thresholded components in the window with shape and
    attribution metrics (no qualification applied)."""
    T = T_D if T is None else T
    D, A, B, valid, EE, NN = diff_map(e0, e1, n0, n1)
    if not np.isfinite(D).any() or valid.mean() < 0.35:
        return [], dict(abstain=True,
                        valid_frac=float(valid.mean()))
    mask = (D >= T) & valid
    mask = ndimage.binary_opening(mask, structure=np.ones((3, 3)))
    mask = ndimage.binary_closing(mask, structure=np.ones((3, 3)))
    lab, nb = ndimage.label(mask, structure=np.ones((3, 3)))
    px = RES * RES
    out = []
    for i in range(1, nb + 1):
        m = lab == i
        area = float(m.sum() * px)
        if area < 1.2 or area > 26:
            continue
        ys, xs = np.nonzero(m)
        w_m = float((xs.max() - xs.min() + 1) * RES)
        h_m = float((ys.max() - ys.min() + 1) * RES)
        d_this = ndimage.distance_transform_edt(~m) * RES
        surr = (d_this >= 0.8) & (d_this <= 2.8) & valid
        if surr.sum() < 40 or m.sum() < 20:
            continue
        exg_fp = C.sample_bilinear(C.LOT_EXG, EE[m], NN[m], lot=True)
        rec = dict(area=round(area, 2), w=round(w_m, 2),
                   h=round(h_m, 2),
                   fill=round(area / max(w_m * h_m, 1e-9), 2),
                   cen=[round(float(EE[m].mean()), 2),
                        round(float(NN[m].mean()), 2)],
                   meanD=round(float(np.nanmean(D[m])), 2),
                   exg_med=round(float(np.nanmedian(exg_fp)), 1),
                   _mask_pts=np.column_stack([EE[m], NN[m]]))
        for tag, img in (("cov", A), ("esr", B)):
            med_b = np.median(img[m].reshape(-1, 3), axis=0)
            med_s = np.median(img[surr].reshape(-1, 3), axis=0)
            mad_s = 1.4826 * np.median(
                np.abs(img[surr].reshape(-1, 3) - med_s), axis=0) + 4.0
            rec[tag + "_dev"] = round(
                float(np.sqrt(np.sum(((med_b - med_s) / mad_s) ** 2))), 2)
            if tag == "cov":
                ratio = med_b / np.maximum(med_s, 1e-6)
                rec["cov_ratio"] = [round(float(r), 2) for r in ratio]
                rec["ratio_spread"] = round(
                    float(ratio.max() / max(ratio.min(), 1e-6)), 2)
        out.append(rec)
    return out, dict(abstain=False, valid_frac=float(valid.mean()))


def shadow_like(b):
    """Neutral-gain dimming signature (cast shadow), see the
    SHADOW_* constants. Vetoed: such a blob is check 1/2 territory,
    not a transient object."""
    return (max(b["cov_ratio"]) <= SHADOW_RATIO_MAX
            and b["ratio_spread"] <= SHADOW_SPREAD_MAX)


def qualifies(b):
    """Full transient criteria: vehicle shape + CoV-only
    attribution + not a neutral-gain shadow. Frozen thresholds
    (chk3_cal.json)."""
    return (AREA_MIN <= b["area"] <= AREA_MAX
            and DIM_MIN <= b["w"] <= DIM_MAX
            and DIM_MIN <= b["h"] <= DIM_MAX
            and b["fill"] >= FILL_MIN
            and b["cov_dev"] >= COV_DEV_MIN
            and b["esr_dev"] <= ESR_DEV_MAX
            and b["exg_med"] <= EXG_MAX
            and not shadow_like(b))


def _span_samples(span_pts, step=0.25):
    P = np.asarray(span_pts, float)
    if len(P) < 2:
        return P
    seg = np.hypot(np.diff(P[:, 0]), np.diff(P[:, 1]))
    s = np.concatenate([[0], np.cumsum(seg)])
    if s[-1] == 0:
        return P
    su = np.arange(0, s[-1], step)
    return np.column_stack([np.interp(su, s, P[:, 0]),
                            np.interp(su, s, P[:, 1])])


def transient_blobs(span_pts, dist=DIST_M):
    """Qualifying transient blobs whose footprint comes within
    `dist` of the span. Returns a list of JSON-able blob records
    (empty = no transient evidence / abstention)."""
    P = np.asarray(span_pts, float)
    if len(P) == 0:
        return []
    cx, cy = P.mean(axis=0)
    half = max(6.5, float(np.max(np.hypot(P[:, 0] - cx,
                                          P[:, 1] - cy))) + 5.0)
    half = min(half, 13.0)
    blobs, info = detect_blobs(cx - half, cx + half,
                               cy - half, cy + half)
    if info.get("abstain"):
        return []
    S = _span_samples(P)
    out = []
    for b in blobs:
        if not qualifies(b):
            continue
        mp = b.pop("_mask_pts")
        sub = mp[::3]  # 0.45 m subsample of footprint pixels
        d = float(np.min(np.hypot(
            sub[:, 0][:, None] - S[:, 0][None, :],
            sub[:, 1][:, None] - S[:, 1][None, :])))
        if d <= dist:
            out.append(dict(b, dist_to_span_m=round(d, 2)))
    for b in blobs:
        b.pop("_mask_pts", None)
    return out


def transient_hit(span_pts):
    """(hit, blobs) - the sg_gate check-3 entry point."""
    bl = transient_blobs(span_pts)
    return bool(bl), bl
