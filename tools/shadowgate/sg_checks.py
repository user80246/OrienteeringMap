# -*- coding: utf-8 -*-
"""The three checks + LAS arbitration + normalisation re-extraction.

② spectral_test(span_pts, n_out): samples two strips (0.5-2.0 m each
side of the line). Features:
  rho    = dark-side / bright-side mean luminance (uniform dimming
           factor of a shadow; a material change is not a pure gain)
  gcorr  = Pearson correlation of along-span gradient magnitude
           between the two strips after gain correction (texture -
           cracks, joints, stall paint - continues through a shadow;
           a different material has its own texture)
  dexg   = |mean ExG difference| (vegetation<->pavement class change)
Shadow-positive: rho in spectral_cal range AND gcorr >= cal AND
dexg <= cal. Thresholds calibrated in sg_spectral_cal.py on
independent samples (building edges vs open-ground crown shadows).
"""
import json
import numpy as np

import sg_common as C
import las_lib as L

try:
    CAL = json.load(open(C.HERE + "/spectral_cal.json"))
    RHO_LO, RHO_HI = CAL["rho_range"]
    GCORR_MIN = CAL["gcorr_min"]
    DEXG_MAX = CAL["dexg_max"]
except Exception:
    RHO_LO, RHO_HI, GCORR_MIN, DEXG_MAX = 0.45, 0.93, 0.35, 12.0

OFFS = np.array([0.6, 0.9, 1.2, 1.6, 2.0])


def _strips(pts, n_out):
    """Returns (lum_out, lum_in, exg_out, exg_in) matrices [npts, noff]."""
    pts = np.asarray(pts, float)
    nx, ny = n_out
    res = {}
    for sgn, key in ((1.0, "out"), (-1.0, "in")):
        xs = pts[:, 0][:, None] + sgn * nx * OFFS[None, :]
        ys = pts[:, 1][:, None] + sgn * ny * OFFS[None, :]
        res["lum_" + key] = C.best_lum(xs, ys)
        res["exg_" + key] = C.best_exg(xs, ys)
    return res


def spectral_test(pts, n_out):
    s = _strips(pts, n_out)
    lo, li = s["lum_out"], s["lum_in"]
    mo, mi = np.nanmean(lo), np.nanmean(li)
    if not (np.isfinite(mo) and np.isfinite(mi)) or min(mo, mi) <= 0:
        return dict(ok=False)
    if mo < mi:
        dark, bright, rho = lo, li, mo / mi
        de = abs(np.nanmean(s["exg_out"]) - np.nanmean(s["exg_in"]))
    else:
        dark, bright, rho = li, lo, mi / mo
        de = abs(np.nanmean(s["exg_out"]) - np.nanmean(s["exg_in"]))
    rho_close = float(np.nanmean(dark[:, :2]) / np.nanmean(bright[:, :2]))
    # gain-correct dark strip, compare along-span gradient magnitudes
    dc = dark / rho
    def grad(M):
        g = np.abs(np.diff(M, axis=0))
        return g[np.isfinite(g)]
    gd, gb = grad(dc), grad(bright)
    if len(gd) < 8 or len(gb) < 8 or gd.std() == 0 or gb.std() == 0:
        gcorr = 0.0
    else:
        n = min(len(gd), len(gb))
        gcorr = float(np.corrcoef(gd[:n], gb[:n])[0, 1])
    dimming = bool(RHO_LO <= rho_close <= RHO_HI and de <= DEXG_MAX)
    shadow = bool(dimming and gcorr >= GCORR_MIN)
    return dict(ok=True, rho=float(rho), rho_close=rho_close,
                gcorr=gcorr, dexg=float(de),
                dimming_consistent=dimming,
                shadow_positive=shadow,
                dark_side=("out" if mo < mi else "in"))


def las_breaks(e, n, nx, ny):
    """All ground-profile breaks (dz, t) with dz>=0.04, t in [-2.5,2.5].
    Transect along outward normal (nx,ny) through (e,n); dz(t) =
    z(t-0.5)-z(t+0.5) (drop outward = +dz, the kerb convention)."""
    med, cnt = L.ground_profile(e, n, nx, ny)
    out = []
    TS = L.TS
    for k in range(len(TS) - 4):
        t = TS[k] + 0.5
        if t < -2.5 or t > 2.5:
            continue
        a, b = med[k], med[k + 4]
        if np.isfinite(a) and np.isfinite(b) and a - b >= 0.04:
            out.append((float(a - b), float(t)))
    # merge adjacent (peaks within 0.5 m: keep max)
    merged = []
    for dz, t in sorted(out, key=lambda x: x[1]):
        if merged and t - merged[-1][1] <= 0.5:
            if dz > merged[-1][0]:
                merged[-1] = (dz, t)
        else:
            merged.append((dz, t))
    return merged, med, cnt


def las_arbitration(pts, n_out, pattern_pts=None):
    """3 stations along the span. Signature at a line = a break
    dz>=0.06 within |t|<=0.6 m of it (t measured from the drawn line
    along the outward normal; pattern line offset is folded in by
    passing pattern stations instead when pattern_pts given)."""
    pts = np.asarray(pts, float)
    idx = [len(pts) // 4, len(pts) // 2, 3 * len(pts) // 4]
    stations = []
    for i in idx:
        e, n = pts[i]
        br, med, cnt = las_breaks(e, n, n_out[0], n_out[1])
        cov = float(np.mean(cnt >= 3))
        stations.append(dict(at=[float(e), float(n)], breaks=br,
                             coverage=cov))
    def sig(st, dt=0.0):
        return any(dz >= 0.06 and abs(t - dt) <= 0.6
                   for dz, t in st["breaks"])
    # majority rule: a real edge breaks at >=2 of the 3 stations;
    # a single stray break (pad, joint, noise) must not veto
    res = dict(stations=stations,
               sig_at_drawn=sum(sig(st) for st in stations) >= 2,
               flat=not any(dz >= 0.06 and abs(t) <= 1.2
                            for st in stations for dz, t in st["breaks"]),
               coverage=float(np.mean([st["coverage"]
                                       for st in stations])))
    if pattern_pts is not None:
        pp = np.asarray(pattern_pts, float)
        sigs = []
        for i in idx:
            e, n = pp[i] if i < len(pp) else pp[-1]
            br, _, _ = las_breaks(e, n, n_out[0], n_out[1])
            sigs.append(any(dz >= 0.06 and abs(t) <= 0.6
                            for dz, t in br))
        res["sig_at_pattern"] = sum(sigs) >= 2
    return res


def shadow_cover(pts, casters):
    """Fraction of span points inside any caster shadow polygon +
    the covering casters (kind,E,N)."""
    from shapely.geometry import Point
    pts = np.asarray(pts, float)
    hits = {}
    inside = np.zeros(len(pts), bool)
    for c in casters:
        m = np.array([c["poly"].contains(Point(x, y)) for x, y in pts])
        if m.any():
            hits[(c["kind"], round(c["E"], 1), round(c["N"], 1))] = \
                float(m.mean())
            inside |= m
    return float(inside.mean()), hits


def transient_near(pts, blobs, dist=1.6):
    """LAS transient blobs whose bbox comes within dist of the span."""
    pts = np.asarray(pts, float)
    out = []
    for b in blobs:
        x0, y0, x1, y1 = b["bbox"]
        dx = np.maximum(np.maximum(x0 - pts[:, 0], pts[:, 0] - x1), 0)
        dy = np.maximum(np.maximum(y0 - pts[:, 1], pts[:, 1] - y1), 0)
        d = float(np.min(np.hypot(dx, dy)))
        if d <= dist:
            out.append((b, d))
    return out


def crossdate_dark_disagree(pts, n_out, dark_side):
    """Cross-date transient evidence (lot/Esri window only): the
    CoV-dark strip beside the line is NOT dark in Esri (normalised),
    i.e. the dark thing is not a fixed surface feature.
    Returns dict or None when outside the Esri window."""
    import sg_esri as S
    pts = np.asarray(pts, float)
    sgn = 1.0 if dark_side == "out" else -1.0
    xs = pts[:, 0][:, None] + sgn * n_out[0] * OFFS[None, :]
    ys = pts[:, 1][:, None] + sgn * n_out[1] * OFFS[None, :]
    cov = C.lum_at(xs, ys, lot=True)
    esr = S.lum_at(xs, ys)
    if not np.isfinite(esr).mean() > 0.5:
        return None
    # far reference strips (5-7 m out, same side) normalise each source
    xs2 = pts[:, 0][:, None] + sgn * n_out[0] * np.array([5.5, 6.5])[None, :]
    ys2 = pts[:, 1][:, None] + sgn * n_out[1] * np.array([5.5, 6.5])[None, :]
    rc = np.nanmean(C.lum_at(xs2, ys2, lot=True))
    re_ = np.nanmean(S.lum_at(xs2, ys2))
    if not (np.isfinite(rc) and np.isfinite(re_)) or rc <= 0 or re_ <= 0:
        return None
    cov_r = float(np.nanmean(cov) / rc)
    esr_r = float(np.nanmean(esr) / re_)
    return dict(cov_ratio=cov_r, esri_ratio=esr_r,
                disagree=bool(cov_r < 0.82 and esr_r > 0.90))


def local_shadow_rho(span_pts, n_out, dark_side, casters):
    """Dimming factor measured INSIDE the covering casters' shadow
    polygons on the span's dark side, vs matched dark-side points
    outside the polygons. The span-averaged rho dilutes a compact
    head shadow; the local value is the one the normalisation
    must undo. Returns None when not measurable."""
    from shapely.geometry import Point as ShPoint
    from sg_common import best_lum
    span = np.asarray(span_pts, float)
    ctr = span.mean(axis=0)
    polys = []
    for c in casters:
        if abs(c["E"] - ctr[0]) > 25 or abs(c["N"] - ctr[1]) > 25:
            continue
        if c.get("poly") is not None:
            polys.append(c["poly"])
    if not polys:
        return None
    sgn = 1.0 if dark_side == "out" else -1.0
    ins, outs = [], []
    for off in (1.0, 1.6):
        for p in span:
            q = p + sgn * off * np.asarray(n_out, float)
            lum = best_lum(q[0], q[1])
            if lum is None:
                continue
            pt = ShPoint(q[0], q[1])
            (ins if any(poly.contains(pt) for poly in polys)
             else outs).append(lum)
    if len(ins) < 3 or len(outs) < 3:
        return None
    ri = float(np.median(ins) / max(1.0, np.median(outs)))
    return ri if 0.25 <= ri <= 0.97 else None


def step_at_drawn(span_pts, n_out):
    """Does an ortho brightness step sit AT the drawn line?
    A shadow/transient artefact exists because a brightness edge
    was traced - the step must coincide with the drawn line
    (|t| <= 0.45 m on a majority of transects, step >= 12 lum).
    A line drawn from OSM geometry or simplification has no
    step at itself. Returns (hit, details)."""
    from sg_common import best_lum
    span = np.asarray(span_pts, float)
    if len(span) < 2:
        return False, {}
    nv = np.asarray(n_out, float)
    ts = np.arange(-2.5, 2.51, 0.15)
    hits, valid = 0, 0
    for frac in (0.15, 0.32, 0.5, 0.68, 0.85):
        c = span[min(len(span) - 1, int(frac * len(span)))]
        prof = []
        for t in ts:
            lum = best_lum(c[0] + t * nv[0], c[1] + t * nv[1])
            prof.append(np.nan if lum is None else float(np.ravel(lum)[0]))
        prof = np.array(prof, float)
        if np.sum(~np.isnan(prof)) < 20:
            continue
        idx = np.where(~np.isnan(prof))[0]
        prof = np.interp(np.arange(len(prof)), idx, prof[idx])
        sm = np.convolve(prof, np.ones(3) / 3, mode="same")
        g = np.abs(np.gradient(sm, 0.15))
        g[:2] = 0; g[-2:] = 0
        k = int(np.argmax(g))
        step_h = abs(float(sm[min(len(sm) - 1, k + 3)] -
                           sm[max(0, k - 3)]))
        valid += 1
        if abs(ts[k]) <= 0.45 and step_h >= 12:
            hits += 1
    return (valid >= 3 and hits * 2 > valid), {"hits": hits,
                                               "valid": valid}
