# -*- coding: utf-8 -*-
"""The gate.

Pattern-first design: a sliding local model (line / arc / staircase,
fitted on the chain's own clean context at +-4 m and +-8 m scales,
centre +-1.25 m excluded) predicts every chain point. An excursion
is a run of points no valid local model can explain (deviation
> 0.50 m while the model fits its context at RMS85 <= 0.35 m).
Excursions then go through the three checks + LAS arbitration; only
CONFIRMED excursions are replaced by the pattern continuation.

Verdicts: CONFIRMED-ARTEFACT (auto-fixable), REAL (LAS signature at
the drawn line), DOUBTFUL (deviating/flagged but the evidence chain
is incomplete - registered, never auto-changed), CLEAN / NO-MODEL
(context too irregular to judge - also never auto-changed).

Confirmation requires ALL of: a named cause (caster shadow cover
with the bulge pointing along the shadow vector, or a transient
blob / cross-date disagreement, or a strong spectral positive);
LAS flat at the drawn line with adequate coverage; a regular
pattern fit on clean neighbours from which the span deviates
>= 0.50 m; and a positive closer: LAS break at the pattern line,
or the normalisation re-extraction landing on the pattern line.
"""
import numpy as np
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import nearest_points

import sg_common as C
import sg_checks as K
import sg_casters

SH = sg_casters.SH
EXC_MIN = 0.50
PAT_RMS = 0.35

# Check-3 (transient) wiring switch. The original V4 design
# (LAS blobs + cross-date strip ratio) measured 0/2 - the LAS blob
# route is structurally empty on this data and the strip ratio is
# insensitive to compact blobs. The 2026-12-03 redesign
# (sg_chk3.py: cross-date BLOB-level chromatic comparison with
# vehicle shape + CoV-only attribution + neutral-gain shadow veto
# + pavement ExG gate, thresholds frozen in chk3_cal.json from
# disjoint calibration windows) re-validated: positives 2/2,
# false positives 0/100 negative spans - see
# runall-work/G/validation-report.md. sg_wire.py therefore wires
# the gate with this switch True.
CHK3_ENABLED = True


def resample(pts, step=0.25, closed=True):
    pts = np.asarray(pts, float)
    if closed and np.hypot(*(pts[0] - pts[-1])) > 1e-9:
        pts = np.vstack([pts, pts[0]])
    seg = np.hypot(np.diff(pts[:, 0]), np.diff(pts[:, 1]))
    s = np.concatenate([[0], np.cumsum(seg)])
    if s[-1] == 0:
        return pts, s
    su = np.arange(0, s[-1], step)
    x = np.interp(su, s, pts[:, 0]); y = np.interp(su, s, pts[:, 1])
    return np.column_stack([x, y]), su


def _p85(a):
    return float(np.percentile(a, 85)) if len(a) else np.inf


class LineModel:
    def __init__(self, ctx):
        self.c = ctx.mean(axis=0)
        _, _, vt = np.linalg.svd(ctx - self.c, full_matrices=False)
        self.d = vt[0]
        dist = np.abs((ctx - self.c) @ np.array([-self.d[1], self.d[0]]))
        self.frac = float(np.mean(dist <= PAT_RMS))
        inl = dist[dist <= PAT_RMS]
        self.rms = _p85(inl) if len(inl) else np.inf

    def project(self, pts):
        t = (pts - self.c) @ self.d
        return self.c + np.outer(t, self.d)


class ArcModel:
    def __init__(self, ctx):
        x, y = ctx[:, 0], ctx[:, 1]
        A = np.column_stack([2 * x, 2 * y, np.ones(len(x))])
        b = x ** 2 + y ** 2
        sol, *_ = np.linalg.lstsq(A, b, rcond=None)
        cx, cy, cc = sol
        self.c = np.array([cx, cy])
        self.R = float(np.sqrt(max(cc + cx ** 2 + cy ** 2, 0)))
        res = np.abs(np.hypot(x - cx, y - cy) - self.R)
        self.frac = float(np.mean(res <= PAT_RMS))
        inl = res[res <= PAT_RMS]
        self.rms = _p85(inl) if len(inl) else np.inf
        self.ok = 0.8 <= self.R <= 500

    def project(self, pts):
        v = pts - self.c
        n = np.linalg.norm(v, axis=1)
        return self.c + v / np.maximum(n, 1e-9)[:, None] * self.R


class StairModel:
    """Step pattern: two tread levels separated by risers. The
    prediction polyline is built from the tread runs observed in
    the context (chain order, same-state runs merged across
    unlabelled gaps <=5 m - a wrap sitting on a tread). If >=3
    risers with a consistent pitch exist, the steps are extended
    periodically; otherwise the nearest observed level is extended
    flat. Frames are tried four ways (dominant segment direction,
    cardinal E, cardinal N, line-fit direction); the QE teeth are a
    cardinal staircase and a wrap poisons any single frame."""

    def __init__(self, ctx):
        frames = []
        seg = np.diff(ctx, axis=0)
        L = np.hypot(seg[:, 0], seg[:, 1])
        m = L > 1e-9
        if m.sum() >= 4:
            sg, LL = seg[m], L[m]
            phi = np.arctan2(sg[:, 1], sg[:, 0]) % np.pi
            mean2 = np.arctan2(np.sum(LL * np.sin(2 * phi)),
                               np.sum(LL * np.cos(2 * phi))) / 2
            frames.append(np.array([np.cos(mean2), np.sin(mean2)]))
        frames.append(np.array([1.0, 0.0]))
        frames.append(np.array([0.0, 1.0]))
        frames.append(LineModel(ctx).d)
        best = None
        for d in frames:
            fit = self._try_frame(ctx, d)
            if fit is not None and (best is None or fit.rms < best.rms):
                best = fit
        if best is None:
            self.ok = False
            self.rms = np.inf
            return
        self.__dict__.update(best.__dict__)
        self.ok = True

    def _try_frame(self, ctx, d):
        c = ctx.mean(axis=0)
        nv = np.array([-d[1], d[0]])
        u = (ctx - c) @ d
        v = (ctx - c) @ nv
        seg = np.diff(ctx, axis=0)
        L = np.hypot(seg[:, 0], seg[:, 1])
        al = np.abs(seg @ d) / np.maximum(L, 1e-9)
        wpt = np.concatenate([[al[0]], 0.5 * (al[:-1] + al[1:]),
                              [al[-1]]]) if len(al) else np.ones(len(ctx))
        bins = np.arange(v.min() - 0.15, v.max() + 0.3, 0.3)
        if len(bins) < 3:
            return None
        hist, _ = np.histogram(v, bins=bins, weights=wpt)
        cents = 0.5 * (bins[:-1] + bins[1:])
        top = np.argsort(hist)[::-1]
        lev = None
        for i in top:
            if hist[i] <= 0:
                break
            for j in top:
                if abs(cents[i] - cents[j]) >= 0.8:
                    lo, hi = sorted((cents[i], cents[j]))
                    m_lo = np.abs(v - lo) <= 0.35
                    m_hi = np.abs(v - hi) <= 0.35
                    if wpt[m_lo | m_hi].sum() / max(wpt.sum(), 1e-9) >= 0.55:
                        lev = (float(np.median(v[m_lo])),
                               float(np.median(v[m_hi])))
                    break
            if lev:
                break
        if lev is None:
            return None
        thr = 0.5 * (lev[0] + lev[1])
        state = np.where(np.abs(v - lev[0]) <= 0.35, 0,
                         np.where(np.abs(v - lev[1]) <= 0.35, 1, -1))
        seglen = np.hypot(np.diff(ctx[:, 0]), np.diff(ctx[:, 1]))
        chainage = np.concatenate([[0.0], np.cumsum(seglen)])
        runs = []
        i = 0
        while i < len(ctx):
            if state[i] >= 0:
                j = i
                while j + 1 < len(ctx) and state[j + 1] == state[i]:
                    j += 1
                runs.append([state[i], min(u[i], u[j]), max(u[i], u[j]),
                             chainage[i], chainage[j]])
                i = j + 1
            else:
                i += 1
        runs = [r for r in runs if r[2] - r[1] >= 0.8]
        merged = []
        for r in runs:
            if merged and merged[-1][0] == r[0] and \
                    r[3] - merged[-1][4] <= 5.0:
                merged[-1][2] = max(merged[-1][2], r[2])
                merged[-1][1] = min(merged[-1][1], r[1])
                merged[-1][4] = r[4]
            else:
                merged.append(list(r))
        runs = sorted(merged, key=lambda r: 0.5 * (r[1] + r[2]))
        if len(runs) < 2 or len({r[0] for r in runs}) < 2:
            return None
        # boundaries between consecutive different-state runs
        bounds = []  # (u_boundary, state_after)
        for r0, r1 in zip(runs[:-1], runs[1:]):
            if r0[0] != r1[0]:
                bounds.append((0.5 * (r0[2] + r1[1]), r1[0]))
        if not bounds:
            return None
        pitch = None
        if len(bounds) >= 3:
            sp = np.diff([b[0] for b in bounds])
            if np.std(sp) / np.median(sp) <= 0.40:
                pitch = float(np.median(sp))
        out = StairModel.__new__(StairModel)
        out.c, out.d, out.nv = c, d, nv
        out.lev = lev
        out.state0 = runs[0][0] if runs[0][1] <= bounds[0][0] else bounds[0][1]
        # state for u < first boundary: the state of the run that
        # lies before it (or the opposite if runs start after)
        pre = [r for r in runs if 0.5 * (r[1] + r[2]) < bounds[0][0]]
        out.state0 = pre[-1][0] if pre else 1 - bounds[0][1]
        out.bounds = bounds
        out.pitch = pitch
        line = out._polyline(u.min() - 1.0, u.max() + 1.0)
        ls = LineString(line)
        # fit quality on the points the model claims to explain:
        # the near-level (tread) points. Riser and wrap points are
        # the unlabelled state and cannot vote against the fit.
        res = np.array([ls.distance(Point(*p))
                        for p, st in zip(ctx, state) if st >= 0])
        out.frac = float(np.mean(res <= PAT_RMS)) if len(res) else 0.0
        inl = res[res <= PAT_RMS]
        out.rms = _p85(inl) if len(inl) else np.inf
        return out

    def _v_of_u(self, uu):
        uu = np.asarray(uu, float)
        st = np.full(uu.shape, self.state0, dtype=int)
        bnds = list(self.bounds)
        if self.pitch:
            # local pitch: spacing of the nearest observed bound
            # pair on each side (a disturbed tooth runs short)
            sp = np.diff([b[0] for b in bnds])
            pitch_lo = float(sp[0]) if len(sp) else self.pitch
            pitch_hi = float(sp[-1]) if len(sp) else self.pitch
            # extend periodically beyond observed boundaries
            b0, s_after0 = bnds[0]
            u_min, u_max = uu.min(), uu.max()
            pre = []
            b, s = b0, s_after0
            while b - self.pitch > u_min:
                b -= self.pitch
                s = 1 - s
                pre.append((b, 1 - s if False else s))
            # recompute: walking backwards flips state each step
            pre = []
            b, s_next = b0, s_after0
            while b - pitch_lo > u_min:
                b -= pitch_lo
                s_next = 1 - s_next
                pre.append((b, s_next))
            pre.reverse()
            post = []
            b, s_last = bnds[-1]
            while b + pitch_hi < u_max:
                b += pitch_hi
                s_last = 1 - s_last
                post.append((b, s_last))
            bnds = pre + bnds + post
            # state0 must match the earliest boundary's before-state
            st = np.full(uu.shape, 1 - bnds[0][1], dtype=int)
        for b, s_after in bnds:
            st = np.where(uu >= b, s_after, st)
        return np.where(st == 1, self.lev[1], self.lev[0])

    def _polyline(self, u0, u1):
        us = [u0]
        for b, _ in self.bounds:
            if u0 < b < u1:
                us.append(b)
        if self.pitch:
            sp = np.diff([bb[0] for bb in self.bounds])
            pitch_lo = float(sp[0]) if len(sp) else self.pitch
            pitch_hi = float(sp[-1]) if len(sp) else self.pitch
            b = self.bounds[0][0]
            while b - pitch_lo > u0:
                b -= pitch_lo
                us.append(b)
            b = self.bounds[-1][0]
            while b + pitch_hi < u1:
                b += pitch_hi
                us.append(b)
        us = sorted(set(us + [u1]))
        pts = []
        for k, e in enumerate(us):
            if k > 0:
                pts.append((e, float(self._v_of_u(np.array([e - 1e-6]))[0])))
            pts.append((e, float(self._v_of_u(np.array([e + 1e-6]))[0])))
        P = np.array(pts)
        return self.c + np.outer(P[:, 0], self.d) + \
            np.outer(P[:, 1], self.nv)

    def project(self, pts):
        u = (pts - self.c) @ self.d
        line = self._polyline(u.min() - 0.1, u.max() + 0.1)
        ls = LineString(line)
        out = []
        for p in pts:
            q = nearest_points(ls, Point(*p))[0]
            out.append((q.x, q.y))
        return np.array(out)


class CubicModel:
    """Smooth-curve continuation: cubic E(idx), N(idx) over the
    resample index (proportional to chainage). For genuinely curved
    reaches (caps, aprons) that no circle fits within tolerance.
    Cannot follow steps, so it never validates on stair contexts."""

    def __init__(self, ctx, ctx_idx):
        idx = np.asarray(ctx_idx, float)
        self.i0 = float(np.median(idx))
        x = idx - self.i0
        deg = 3 if (idx.max() - idx.min()) >= 40 else 2
        self.ce = np.polyfit(x, ctx[:, 0], deg)
        self.cn = np.polyfit(x, ctx[:, 1], deg)
        pred = self.project(ctx, ctx_idx)
        dist = np.hypot(ctx[:, 0] - pred[:, 0], ctx[:, 1] - pred[:, 1])
        self.frac = float(np.mean(dist <= PAT_RMS))
        inl = dist[dist <= PAT_RMS]
        self.rms = _p85(inl) if len(inl) else np.inf

    def project(self, pts, idx=None):
        if idx is None:
            raise ValueError("CubicModel.project needs resample indices")
        x = np.asarray(idx, float) - self.i0
        return np.column_stack([np.polyval(self.ce, x),
                                np.polyval(self.cn, x)])


class SmoothModel:
    """Local-quadratic continuation in resample-index space with
    robust (Huber IRLS) weights: follows genuinely curved reaches
    (caps, aprons) while a minority excursion (a shadow wrap) is
    downweighted out of the fit. Cannot follow steps - on stair
    contexts its inlier fraction collapses and it stays invalid."""

    def __init__(self, ctx, ctx_idx, bw=6.0):
        self.i = np.asarray(ctx_idx, float)
        self.p = np.asarray(ctx, float)
        self.bw = bw  # in samples (6 samples = 1.5 m)
        w = np.ones(len(self.p))
        for _ in range(5):
            pred = self._eval(self.i, w)
            r = np.hypot(self.p[:, 0] - pred[:, 0],
                         self.p[:, 1] - pred[:, 1])
            w = np.minimum(1.0, 0.20 / np.maximum(r, 1e-6))
        # hard trim: a clustered excursion (a shadow wrap is a
        # local minority) must leave the fit entirely, then refit
        keep = r <= 0.5
        if 8 <= keep.sum() < len(self.p):
            self.i = self.i[keep]
            self.p = self.p[keep]
            w = np.ones(len(self.p))
            for _ in range(3):
                pred = self._eval(self.i, w)
                r = np.hypot(self.p[:, 0] - pred[:, 0],
                             self.p[:, 1] - pred[:, 1])
                w = np.minimum(1.0, 0.20 / np.maximum(r, 1e-6))
        pred = self._eval(self.i, np.ones(len(self.p)))
        dist = np.hypot(self.p[:, 0] - pred[:, 0],
                        self.p[:, 1] - pred[:, 1])
        self.frac = float(np.mean(dist <= PAT_RMS))
        inl = dist[dist <= PAT_RMS]
        self.rms = _p85(inl) if len(inl) else np.inf

    def _eval(self, qi, w):
        out = np.zeros((len(qi), 2))
        for k, q in enumerate(qi):
            kw = np.exp(-0.5 * ((self.i - q) / self.bw) ** 2) * w
            x = self.i - q
            A = np.column_stack([np.ones_like(x), x, x * x])
            Aw = A * kw[:, None]
            try:
                ce, *_ = np.linalg.lstsq(Aw.T @ A, Aw.T @ self.p[:, 0],
                                         rcond=None)
                cn, *_ = np.linalg.lstsq(Aw.T @ A, Aw.T @ self.p[:, 1],
                                         rcond=None)
            except np.linalg.LinAlgError:
                out[k] = self.p[np.argmin(np.abs(self.i - q))]
                continue
            out[k] = (ce[0], cn[0])
        return out

    def project(self, pts, idx=None):
        if idx is None:
            raise ValueError("SmoothModel.project needs resample indices")
        return self._eval(np.asarray(idx, float), np.ones(len(self.p)))


def _valid(m):
    """A local model explains its context if >=60% of the context
    points lie within the drawing tolerance of it and the inliers
    are tight (p85 <= 0.35 m). Mixed contexts (a regime boundary
    inside the window) can still be explained by the majority
    regime's model; a minority pattern cannot fake validity."""
    return getattr(m, "ok", True) and m.rms <= PAT_RMS and \
        getattr(m, "frac", 1.0) >= 0.60


def _ring_idx_dist(i, j, n, closed):
    d = abs(i - j)
    return min(d, n - d) if closed else d


def deviation_profile(P, closed=True, scales=(4.0, 8.0, 12.0), excl=1.25,
                      step=0.25):
    """For each resampled point: min over valid local models of the
    max deviation of the centre +-1.25 m span from the model.
    Returns (dev array, best_model_type array). Points with no valid
    model get dev=nan."""
    n = len(P)
    dev = np.full(n, np.nan)
    best = np.array([""] * n, dtype=object)
    half = int(round(excl / step))
    for i in range(n):
        ctx_all = []
        for sc in scales:
            R = int(round(sc / step))
            idx = [j for j in range(max(0, i - R), min(n, i + R + 1))
                   if _ring_idx_dist(i, j, n, closed) * step > excl] \
                if not closed else \
                [j for j in range(n)
                 if excl < _ring_idx_dist(i, j, n, closed) * step <= sc]
            if len(idx) >= 10:
                ctx_all.append(P[idx])
        centre = P[max(0, i - half):i + half + 1] if not closed else \
            P[[(i + k) % n for k in range(-half, half + 1)]]
        cands = []
        for ctx in ctx_all:
            for mk in (LineModel, ArcModel, StairModel):
                try:
                    m = mk(ctx)
                except Exception:
                    continue
                if _valid(m):
                    pr = m.project(centre)
                    dv = _p85(np.hypot(centre[:, 0] - pr[:, 0],
                                       centre[:, 1] - pr[:, 1]))
                    cands.append((dv, type(m).__name__))
        if cands:
            cands.sort()
            dev[i] = cands[0][0]
            best[i] = cands[0][1]
    return dev, best


def _excursions(dev, step=0.25):
    n = len(dev)
    runs = []
    i = 0
    ok = np.isfinite(dev)
    while i < n:
        if ok[i] and dev[i] > EXC_MIN:
            j = i
            while j + 1 < n and ok[j + 1] and dev[j + 1] > 0.30:
                j += 1
            runs.append((i, j))
            i = j + 1
        else:
            i += 1
    # merge runs separated by < 1 m
    merged = []
    for a, b in runs:
        if merged and (a - merged[-1][1]) * step < 1.0:
            merged[-1] = (merged[-1][0], b)
        else:
            merged.append((a, b))
    return merged


def normalisation_check(span_pts, pattern_pts, n_out, rho, dark_side):
    """Brighten the shadow side by 1/rho and re-find the edge on
    transects across the span (local normals, plateau crossing -
    the reextract_edge machinery); the re-extracted edge must land
    on the pattern line (median |offset difference| <= 0.30 m)."""
    span_pts = np.asarray(span_pts, float)
    if not all(C.in_lot(*p) for p in (span_pts[0], span_pts[-1])):
        return None
    edge, self_rms = reextract_edge(span_pts, n_out, rho, dark_side)
    if edge is None:
        return None
    n_out = np.array(n_out, float)
    idx = np.linspace(0, len(span_pts) - 1, len(edge)).astype(int)
    pat_off = np.array([np.sum((pattern_pts[i] - span_pts[i]) * n_out)
                        for i in idx])
    edge_off = np.array([np.sum((edge[k] - span_pts[i]) * n_out)
                         for k, i in enumerate(idx)])
    dev = np.abs(edge_off - pat_off)
    return dict(edge_offsets=[float(x) for x in edge_off],
                pattern_offset=float(np.median(pat_off)),
                median_dev=float(np.median(dev)),
                lands_on_pattern=bool(np.median(dev) <= 0.30))


def reextract_edge(span, n_out, rho, dark_side):
    """Normalisation re-extraction: brighten the dark side by 1/rho
    and re-find the luminance step on transects across the span.
    Transect normals follow the LOCAL tangent (a fixed normal is
    wrong on curving reaches); the step position is the plateau-
    midpoint crossing, not the gradient argmax (noise). Returns
    (edge_pts, self_rms): edge points in stage coords and their
    RMS deviation from a smoothed copy of themselves - the re-
    extracted edge must be a coherent curve to serve as a pattern.
    Lot native window only."""
    if not all(C.in_lot(*p) for p in (span[0], span[-1])):
        return None, None
    sgn = 1.0 if dark_side == "out" else -1.0
    offs = np.arange(-2.5, 2.51, 0.125)
    n_tr = 13
    idx = np.linspace(0, len(span) - 1, n_tr).astype(int)
    edge = []
    med_n = np.array(n_out, float)
    for i in idx:
        lo = span[max(0, i - 3)]; hi = span[min(len(span) - 1, i + 3)]
        tg = hi - lo
        tg = tg / max(np.hypot(*tg), 1e-9)
        no = np.array([tg[1], -tg[0]])
        if no @ med_n < 0:
            no = -no
        e, n = span[i]
        xs = e + no[0] * offs; ys = n + no[1] * offs
        prof = C.lum_at(xs, ys, lot=True).copy()
        side = np.sign(offs) == sgn
        prof[side] = prof[side] / rho
        if not np.isfinite(prof).sum() > 20:
            return None, None
        inner = np.nanmean(prof[(offs >= -2.5) & (offs <= -1.0)])
        outer = np.nanmean(prof[(offs >= 1.0) & (offs <= 2.5)])
        if not (np.isfinite(inner) and np.isfinite(outer)) or \
                abs(outer - inner) < 12:
            return None, None
        mid = 0.5 * (inner + outer)
        # crossing nearest offset 0
        cr = None
        for k in range(len(offs) - 1):
            a, b = prof[k] - mid, prof[k + 1] - mid
            if np.isfinite(a) and np.isfinite(b) and a * b <= 0 and b != a:
                off = offs[k] + (offs[k + 1] - offs[k]) * (0 - a) / (b - a)
                if cr is None or abs(off) < abs(cr):
                    cr = off
        if cr is None:
            return None, None
        edge.append((e + no[0] * cr, n + no[1] * cr))
    edge = np.array(edge)
    # self-smoothness: gaussian sigma ~1.2 m along the edge chain
    seg = np.hypot(np.diff(edge[:, 0]), np.diff(edge[:, 1]))
    ch = np.concatenate([[0], np.cumsum(seg)])
    sm = np.zeros_like(edge)
    for i in range(len(edge)):
        w = np.exp(-0.5 * ((ch - ch[i]) / 1.2) ** 2)
        sm[i] = (edge * w[:, None]).sum(axis=0) / w.sum()
    rms = float(np.sqrt(np.mean(np.sum((edge - sm) ** 2, axis=1))))
    return edge, rms


def snap_to_edge(pts, rho, dark_side):
    """Move pattern points onto the normalised ortho edge: per
    point, a transect along the local pattern normal (+-1.2 m,
    native res), dark side brightened by 1/rho, plateau-midpoint
    crossing nearest 0 wins if within 1.0 m."""
    pts = np.asarray(pts, float)
    if len(pts) < 3 or not all(C.in_lot(*p) for p in (pts[0], pts[-1])):
        return pts
    sgn = 1.0 if dark_side == "out" else -1.0
    offs = np.arange(-1.2, 1.21, 0.125)
    out = pts.copy()
    for i in range(len(pts)):
        lo = pts[max(0, i - 3)]; hi = pts[min(len(pts) - 1, i + 3)]
        tg = hi - lo
        tg = tg / max(np.hypot(*tg), 1e-9)
        no = np.array([tg[1], -tg[0]])
        e, n = pts[i]
        prof = C.lum_at(e + no[0] * offs, n + no[1] * offs,
                        lot=True).copy()
        side = np.sign(offs) == sgn
        prof[side] = prof[side] / rho
        inner = np.nanmean(prof[(offs >= -1.2) & (offs <= -0.5)])
        outer = np.nanmean(prof[(offs >= 0.5) & (offs <= 1.2)])
        if not (np.isfinite(inner) and np.isfinite(outer)) or \
                abs(outer - inner) < 12:
            continue
        mid = 0.5 * (inner + outer)
        cr = None
        for k in range(len(offs) - 1):
            aa, bb = prof[k] - mid, prof[k + 1] - mid
            if np.isfinite(aa) and np.isfinite(bb) and aa * bb <= 0 \
                    and bb != aa:
                off = offs[k] + (offs[k + 1] - offs[k]) * (0 - aa) / (bb - aa)
                if cr is None or abs(off) < abs(cr):
                    cr = off
        if cr is not None and abs(cr) <= 1.0:
            out[i] = pts[i] + no * cr
    return out


def _judge_span(rec, span, pred, model, casters, blobs, poly,
                replace, ga, gb, reextract_ok=False,
                closer_ok=False):
    """Three checks + LAS arbitration + closer for one deviating
    sub-span. Confirmation follows the design chain: a named cause
    (check 1/2/3), no LAS height signature at the drawn line, and
    a positive closer (LAS break at the pattern line, or the
    normalisation re-extraction landing on the pattern line, or -
    for photometric patterns - the re-extracted edge's own
    self-consistency)."""
    rec.update(pattern=type(model).__name__ if model is not None
               else "Reextract",
               pattern_rms=round(float(model.rms), 3) if model is not None
               else None,
               excursion_m=round(float(np.max(np.hypot(
                   span[:, 0] - pred[:, 0], span[:, 1] - pred[:, 1]))), 2))
    mid = span[len(span) // 2]
    tang = span[min(len(span) - 1, len(span) // 2 + 2)] \
        - span[max(0, len(span) // 2 - 2)]
    tang = tang / max(np.hypot(*tang), 1e-9)
    n_out = np.array([tang[1], -tang[0]])
    if poly is not None and poly.contains(Point(mid + n_out * 0.8)):
        n_out = -n_out
    rec["n_out"] = [float(n_out[0]), float(n_out[1])]
    cover, hits = K.shadow_cover(span, casters)
    apex_i = int(np.argmax(np.hypot(span[:, 0] - pred[:, 0],
                                    span[:, 1] - pred[:, 1])))
    disp = span[apex_i] - pred[apex_i]
    dir_align = float(disp @ SH / max(np.hypot(*disp), 1e-9))
    chk1 = bool(cover >= 0.5 and dir_align > 0.3)
    spec = K.spectral_test(span, tuple(n_out))
    chk2 = bool(spec.get("shadow_positive"))
    nb = []
    if CHK3_ENABLED:
        bl = K.transient_near(span, blobs)
        cd = None
        chk3 = bool(bl)
        if spec.get("ok"):
            cd = K.crossdate_dark_disagree(span, tuple(n_out),
                                           spec["dark_side"])
            if cd and cd["disagree"]:
                chk3 = True
        # redesigned route (sg_chk3, 2026-12-03): cross-date
        # blob-level chromatic comparison - the primary transient
        # evidence; the LAS-blob / strip-ratio routes above are
        # retained only as legacy corroboration.
        try:
            import sg_chk3
            nb = sg_chk3.transient_blobs(span)
            if nb:
                chk3 = True
        except Exception:
            nb = []
    else:
        # check 3 disabled by switch: no transient evidence is
        # gathered or used in this configuration.
        bl, cd, chk3 = [], None, False
    rec.update(cover=round(cover, 2),
               cover_hits={f"{k[0]}@{k[1]},{k[2]}": round(v, 2)
                           for k, v in hits.items()},
               dir_align=round(dir_align, 2),
               chk1_shadow=chk1, chk2_spectral=chk2,
               chk3_transient=chk3, chk3_wired=bool(CHK3_ENABLED),
               spectral={k2: spec.get(k2) for k2 in
                         ("rho", "rho_close", "gcorr", "dexg",
                          "dark_side", "dimming_consistent")},
               blobs=[(bb[0]["E"], bb[0]["N"]) for bb in bl],
               chk3_blobs=nb,
               crossdate=cd)
    flagged = chk1 or chk2 or chk3
    rec["flagged"] = flagged
    arb = K.las_arbitration(span, tuple(n_out), pattern_pts=pred)
    rec["las"] = {k2: arb[k2] for k2 in
                  ("sig_at_drawn", "sig_at_pattern", "flat",
                   "coverage")}
    rec["las_stations"] = [
        dict(at=[round(float(st["at"][0]), 1), round(float(st["at"][1]), 1)],
             breaks=[(round(dz, 3), round(t, 2)) for dz, t in st["breaks"]])
        for st in arb["stations"]]
    if arb["sig_at_drawn"]:
        rec["verdict"] = "REAL"
        rec["reason"] = "LAS height signature at the drawn line"
        return rec
    if not flagged:
        rec["verdict"] = "DOUBTFUL"
        rec["reason"] = "pattern deviation without shadow/transient cause"
        return rec
    if arb["coverage"] < 0.5:
        rec["verdict"] = "DOUBTFUL"
        rec["reason"] = "LAS coverage insufficient to arbitrate"
        return rec
    # corner/cap guard: a span that itself turns a corner
    # (>35 deg over +-1 m) is a cap/corner OBJECT, not a deviation
    # from a pattern - no auto-confirmation on such spans, with
    # any pattern and any shadow cover (island end caps are the
    # canonical case: the pattern rounds them, LAS finds the real
    # kerb nearby, and a coincidental cause check must not turn a
    # simplification into a "shadow artefact")
    span_turn_max = 0.0
    for k in range(len(span)):
        k0 = max(0, k - 4); k1 = min(len(span) - 1, k + 4)
        v1 = span[k] - span[k0]; v2 = span[k1] - span[k]
        if np.hypot(*v1) < 1e-9 or np.hypot(*v2) < 1e-9:
            continue
        cosang = float(v1 @ v2 / (np.hypot(*v1) * np.hypot(*v2)))
        span_turn_max = max(span_turn_max,
                            float(np.degrees(np.arccos(
                                max(-1.0, min(1.0, cosang))))))
    rec["span_turn_deg"] = round(span_turn_max, 1)
    pred_turn_max = 0.0
    for k in range(len(pred)):
        k0 = max(0, k - 4); k1 = min(len(pred) - 1, k + 4)
        v1 = pred[k] - pred[k0]; v2 = pred[k1] - pred[k]
        if np.hypot(*v1) < 1e-9 or np.hypot(*v2) < 1e-9:
            continue
        cosang = float(v1 @ v2 / (np.hypot(*v1) * np.hypot(*v2)))
        pred_turn_max = max(pred_turn_max,
                            float(np.degrees(np.arccos(
                                max(-1.0, min(1.0, cosang))))))
    rec["pred_turn_deg"] = round(pred_turn_max, 1)
    span_len_m = float(np.sum(np.hypot(*np.diff(span, axis=0).T)))
    cap_guard = (span_turn_max > 35.0 and
                 pred_turn_max < span_turn_max - 20.0 and
                 span_len_m >= 1.0)
    # brightness-step-at-drawn: a shadow/transient artefact's
    # drawn line must coincide with an ortho brightness step
    step_hit, step_det = K.step_at_drawn(span, tuple(n_out))
    rec["step_at_drawn"] = step_hit
    rec["step_detail"] = step_det
    norm = None
    if not reextract_ok and spec.get("ok") and \
            spec.get("dimming_consistent"):
        rho_eff = spec["rho_close"]
        rho_loc = K.local_shadow_rho(span, tuple(n_out),
                                     spec["dark_side"], casters)
        if rho_loc is not None:
            rho_eff = min(rho_eff, rho_loc)
        norm = normalisation_check(span, pred, tuple(n_out),
                                   rho_eff, spec["dark_side"])
        if norm is not None:
            norm["rho_used"] = rho_eff
            if model is not None:
                tol = max(0.30, float(model.rms))
                norm["lands_tol"] = tol
                norm["lands_on_pattern"] = bool(
                    norm["median_dev"] <= tol)
    rec["normalisation"] = norm
    if (norm and norm["lands_on_pattern"]) or arb.get("sig_at_pattern") \
            or reextract_ok or closer_ok:
        if cap_guard:
            rec["verdict"] = "DOUBTFUL"
            rec["reason"] = ("span turns %.0f deg but pattern only "
                              "%.0f - cap/corner object, no "
                              "auto-confirmation"
                              % (span_turn_max, pred_turn_max))
            return rec
        if not step_hit:
            rec["verdict"] = "DOUBTFUL"
            rec["reason"] = ("no ortho brightness step at the drawn "
                              "line - not a brightness-traced "
                              "artefact")
            return rec
        rec["verdict"] = "CONFIRMED-ARTEFACT"
        rec["reason"] = ("normalisation re-extraction lands on "
                          "pattern line" if (norm and
                          norm["lands_on_pattern"]) else
                          "LAS break at pattern line, flat at drawn"
                          if arb.get("sig_at_pattern") else
                          "re-extracted edge self-consistent, no LAS "
                          "signature at drawn line")
        replace[(ga, gb)] = pred
    else:
        rec["verdict"] = "DOUBTFUL"
        rec["reason"] = "flagged + no LAS signature at drawn, but no closer evidence"
    return rec


def _local_pattern(P, closed, ga, gb, dev):
    """Second-chance pattern at the sub-span's own scale: fit
    line/arc/stair/smooth on the clean chain 0.5-6.0 m around the
    sub-span (other excursion runs excluded), requiring the
    pattern to connect to the drawn chain at both sub-span ends
    (<=0.50 m). Returns (model, pred) or None."""
    n = len(P)

    def rd(j, a, b):
        da = min(abs(j - a), n - abs(j - a)) if closed else abs(j - a)
        db = min(abs(j - b), n - abs(j - b)) if closed else abs(j - b)
        return min(da, db) * 0.25

    core = np.isfinite(dev) & (dev > 0.5)
    cidx = [j for j in range(n)
            if 0.5 <= rd(j, ga, gb) <= 6.0 and not core[j]]
    if len(cidx) < 10:
        return None
    ctx = P[cidx]
    span = P[ga:gb + 1]
    fits = []
    for mk in (LineModel, ArcModel, StairModel):
        try:
            mm = mk(ctx)
        except Exception:
            continue
        if _valid(mm):
            fits.append(mm)
    for mk in (CubicModel, SmoothModel):
        try:
            mm = mk(ctx, cidx)
            if _valid(mm):
                fits.append(mm)
        except Exception:
            pass
    fits.sort(key=lambda mm: (-getattr(mm, "frac", 1.0), mm.rms))
    for mm in fits:
        if isinstance(mm, (CubicModel, SmoothModel)):
            pr = mm.project(span, np.arange(ga, gb + 1))
        else:
            pr = mm.project(span)
        if np.hypot(*(pr[0] - span[0])) <= 0.50 and \
                np.hypot(*(pr[-1] - span[-1])) <= 0.50:
            return mm, pr
    return None


def gate_chain(ring_pts, casters, blobs, closed=True, label=""):
    P, s = resample(ring_pts, 0.25, closed)
    n = len(P)
    dev, best = deviation_profile(P, closed)
    runs = _excursions(dev)
    poly = Polygon(np.asarray(ring_pts, float)) if closed else None
    verdicts = []
    replace = {}
    for (a, b) in runs:
        span = P[a:b + 1]
        rec = dict(label=label, span_idx=[int(a), int(b)],
                   span_mid=[float(span[len(span) // 2][0]),
                             float(span[len(span) // 2][1])],
                   span_len_m=round(float((b - a) * 0.25), 1))
        # refit: adaptive context radii; a model must be valid AND
        # predict the clean anchor points flanking the run (phase
        # continuity) - a phase-shifted staircase fails the anchors
        def rd(j):
            da = min(abs(j - a), n - abs(j - a)) if closed else abs(j - a)
            db = min(abs(j - b), n - abs(j - b)) if closed else abs(j - b)
            return min(da, db) * 0.25
        # context excludes the run plus a 1.0 m shoulder on each
        # side (the excursion's own flanks must not teach the
        # pattern a fake riser at the wrap); farther points keep
        # their full geometry - risers included, they ARE the
        # pattern. Anchors sit just outside the shoulders.
        anch_idx = [j for j in range(n) if 1.0 <= rd(j) <= 2.5]
        anch = P[anch_idx] if anch_idx else np.empty((0, 2))

        def anchor_ok(model, span_idx_arr):
            if len(anch) < 4:
                return False
            if isinstance(model, (CubicModel, SmoothModel)):
                pr = model.project(anch, np.array(anch_idx))
            else:
                pr = model.project(anch)
            dd = np.hypot(anch[:, 0] - pr[:, 0], anch[:, 1] - pr[:, 1])
            return _p85(dd) <= PAT_RMS

        model = None
        span_idx_arr = np.arange(a, b + 1)
        for radius in (6.0, 9.0, 12.5):
            cidx = [j for j in range(n) if 1.0 < rd(j) <= radius]
            if len(cidx) < 10:
                continue
            ctx = P[cidx]
            fits = []
            for mk in (LineModel, ArcModel, StairModel):
                try:
                    mm = mk(ctx)
                except Exception:
                    continue
                if _valid(mm):
                    fits.append(mm)
            # index-space interpolators (Cubic/Smooth) are NOT
            # pattern evidence across a gap: they bow through
            # excursions. Curved reaches are handled by the
            # self-fit stage and the re-extraction path.
            fits = [mm for mm in fits if anchor_ok(mm, span_idx_arr)]
            if fits:
                fits.sort(key=lambda mm: (-getattr(mm, "frac", 1.0),
                                          mm.rms))
                model = fits[0]
                break
        if model is None:
            # photometric fallback: the normalisation re-extraction
            # itself is the pattern (design order: normalise first).
            mid0 = span[len(span) // 2]
            tg = span[min(len(span) - 1, len(span) // 2 + 2)] \
                - span[max(0, len(span) // 2 - 2)]
            tg = tg / max(np.hypot(*tg), 1e-9)
            n_out_r = np.array([tg[1], -tg[0]])
            if poly is not None and \
                    poly.contains(Point(mid0 + n_out_r * 0.8)):
                n_out_r = -n_out_r
            spec_r = K.spectral_test(span, tuple(n_out_r))
            edge = None
            if spec_r.get("ok") and spec_r.get("dimming_consistent"):
                edge, self_rms = reextract_edge(
                    span, tuple(n_out_r), spec_r["rho_close"],
                    spec_r["dark_side"])
            if edge is None or self_rms is None or self_rms > PAT_RMS:
                edge = None
            if edge is not None:
                ls = LineString(edge)
                pred_all = np.array([nearest_points(ls, Point(*p))[0].coords[0]
                                     for p in span])
                dmod = np.hypot(span[:, 0] - pred_all[:, 0],
                                span[:, 1] - pred_all[:, 1])
                subs = []
                i2 = 0
                while i2 < len(span):
                    if dmod[i2] > EXC_MIN:
                        j2 = i2
                        while j2 + 1 < len(span) and dmod[j2 + 1] > 0.30:
                            j2 += 1
                        subs.append((i2, j2))
                        i2 = j2 + 1
                    else:
                        i2 += 1
                if not subs:
                    rec["verdict"] = "CLEAN"
                    rec["reason"] = "re-extracted edge agrees with drawn span"
                    rec["pattern"] = "Reextract"
                    verdicts.append(rec)
                    continue
                for (sa, sb) in subs:
                    sub = dict(rec)
                    sub["span_idx"] = [int(a + sa), int(a + sb)]
                    sub["span_mid"] = [float(span[(sa + sb) // 2][0]),
                                       float(span[(sa + sb) // 2][1])]
                    sub["span_len_m"] = round(float((sb - sa) * 0.25), 1)
                    verdicts.append(_judge_span(
                        sub, span[sa:sb + 1], pred_all[sa:sb + 1], None,
                        casters, blobs, poly, replace, a + sa, a + sb,
                        reextract_ok=True))
                continue

        if model is None:
            # self-fit stage: robust fits on the run's own points.
            # The artefact is a minority excursion; the pattern must
            # be anchored by inliers in BOTH end thirds of the run
            # (clean data on both sides of the excursion).
            def end_anchored(mm, pred_run):
                dd = np.hypot(span[:, 0] - pred_run[:, 0],
                              span[:, 1] - pred_run[:, 1])
                third = max(len(span) // 3, 1)
                return (np.min(dd[:third]) <= PAT_RMS and
                        np.min(dd[-third:]) <= PAT_RMS)
            if model is None:
                # robust arc: IRLS circle on the run points - wrap
                # points fall out, the cap arc (majority) remains
                pts = span.copy()
                arc = None
                for _ in range(3):
                    try:
                        cand = ArcModel(pts)
                    except Exception:
                        cand = None
                        break
                    if not getattr(cand, "ok", False):
                        break
                    arc = cand
                    pr = cand.project(span)
                    dd = np.hypot(span[:, 0] - pr[:, 0],
                                  span[:, 1] - pr[:, 1])
                    keep = dd <= 0.5
                    if keep.sum() < 8 or keep.all():
                        break
                    pts = span[keep]
                if arc is not None and _valid(arc):
                    pr = arc.project(span)
                    if end_anchored(arc, pr):
                        model = arc
            try:
                # stiff bandwidth for the self-fit: a 2 m-wide
                # wrap must not bend the pattern into itself
                sm = SmoothModel(span, span_idx_arr, bw=10.0)
                if _valid(sm) and end_anchored(
                        sm, sm.project(span, span_idx_arr)):
                    model = sm
            except Exception:
                pass
            if model is None:
                try:
                    stm = StairModel(span)
                    if _valid(stm) and end_anchored(
                            stm, stm.project(span)):
                        model = stm
                except Exception:
                    pass
        if model is None:
            # flank fallback: fit on the run's own end pieces, still
            # required to predict the external anchors
            fl = list(range(a, min(a + 10, b + 1))) + \
                list(range(max(b - 9, a), b + 1))
            ctx = P[fl]
            fits = []
            if len(ctx) >= 8:
                for mk in (LineModel, ArcModel, StairModel):
                    try:
                        mm = mk(ctx)
                    except Exception:
                        continue
                    if _valid(mm):
                        fits.append(mm)
                try:
                    cm = CubicModel(ctx, fl)
                    if _valid(cm):
                        fits.append(cm)
                except Exception:
                    pass
                fits = [mm for mm in fits
                        if anchor_ok(mm, span_idx_arr)]
                if fits:
                    fits.sort(key=lambda mm: (-getattr(mm, "frac", 1.0),
                                              mm.rms))
                    model = fits[0]
        if isinstance(model, (CubicModel, SmoothModel)):
            pred_all = model.project(span, span_idx_arr)
        else:
            pred_all = model.project(span)
        dmod = np.hypot(span[:, 0] - pred_all[:, 0],
                        span[:, 1] - pred_all[:, 1])
        # sub-spans: contiguous distance-to-model > EXC_MIN, widened
        subs = []
        i2 = 0
        while i2 < len(span):
            if dmod[i2] > EXC_MIN:
                j2 = i2
                while j2 + 1 < len(span) and dmod[j2 + 1] > 0.30:
                    j2 += 1
                subs.append((i2, j2))
                i2 = j2 + 1
            else:
                i2 += 1
        if not subs:
            # suspicion band: a sub-tolerance deviation (0.35-0.50)
            # inside a caster shadow zone with the bulge pointing
            # along the shadow vector still goes to arbitration -
            # a smooth interpolator can "explain" a shallow wrap
            # that the shadow evidence indicts
            subs35 = []
            i2 = 0
            while i2 < len(span):
                if dmod[i2] > 0.35:
                    j2 = i2
                    while j2 + 1 < len(span) and dmod[j2 + 1] > 0.25:
                        j2 += 1
                    subs35.append((i2, j2))
                    i2 = j2 + 1
                else:
                    i2 += 1
            judged = False
            for (sa, sb) in subs35:
                sp = span[sa:sb + 1]; pr = pred_all[sa:sb + 1]
                cov, _h = K.shadow_cover(sp, casters)
                ai = int(np.argmax(np.hypot(sp[:, 0] - pr[:, 0],
                                            sp[:, 1] - pr[:, 1])))
                dsp = sp[ai] - pr[ai]
                da = float(dsp @ SH / max(np.hypot(*dsp), 1e-9))
                if cov >= 0.5 and da > 0.3:
                    sub = dict(rec)
                    sub["span_idx"] = [int(a + sa), int(a + sb)]
                    sub["span_mid"] = [float(sp[len(sp) // 2][0]),
                                       float(sp[len(sp) // 2][1])]
                    sub["span_len_m"] = round(float((sb - sa) * 0.25), 1)
                    sub["suspicion_band"] = True
                    use_model, use_pred = model, pr
                    loc = _local_pattern(P, closed, a + sa, a + sb,
                                         dev)
                    if loc is not None:
                        lm, lp = loc
                        exc_l = float(np.max(np.hypot(
                            sp[:, 0] - lp[:, 0], sp[:, 1] - lp[:, 1])))
                        if exc_l >= 0.35:
                            use_model, use_pred = lm, lp
                            sub["local_pattern"] = type(lm).__name__
                    verdicts.append(_judge_span(
                        sub, sp, use_pred, use_model, casters, blobs,
                        poly, replace, a + sa, a + sb))
                    judged = True
            if judged:
                continue
            rec["verdict"] = "CLEAN"
            rec["reason"] = "wide-context pattern explains the span"
            rec["pattern"] = type(model).__name__
            verdicts.append(rec)
            continue
        for (sa, sb) in subs:
            sub = dict(rec)
            sub["span_idx"] = [int(a + sa), int(a + sb)]
            sub["span_mid"] = [float(span[(sa + sb) // 2][0]),
                               float(span[(sa + sb) // 2][1])]
            sub["span_len_m"] = round(float((sb - sa) * 0.25), 1)
            use_model, use_pred = model, pred_all[sa:sb + 1]
            loc = _local_pattern(P, closed, a + sa, a + sb, dev)
            if loc is not None:
                lm, lp = loc
                exc_l = float(np.max(np.hypot(
                    span[sa:sb + 1][:, 0] - lp[:, 0],
                    span[sa:sb + 1][:, 1] - lp[:, 1])))
                if exc_l >= 0.35:
                    use_model, use_pred = lm, lp
                    sub["local_pattern"] = type(lm).__name__
            verdicts.append(_judge_span(sub, span[sa:sb + 1],
                                        use_pred, use_model,
                                        casters, blobs, poly,
                                        replace, a + sa, a + sb))

    # geometric-pattern closer: a flagged span with no LAS
    # signature at the drawn line is confirmed when an independent
    # GEOMETRIC pattern (line/arc/stair fitted on clean context,
    # frac>=0.9, rms<=0.25, boundary-continuous) puts the true
    # edge >=0.75 m away - the strip3 manual method (fitted
    # regular geometry + LAS transects), automated.
    for v in list(verdicts):
        if v.get("verdict") != "DOUBTFUL" or not v.get("flagged"):
            continue
        ga, gb = v["span_idx"]
        loc = _local_pattern(P, closed, ga, gb, dev)
        if loc is None:
            continue
        lm, lp = loc
        if isinstance(lm, (CubicModel, SmoothModel)):
            continue
        if getattr(lm, "frac", 0.0) < 0.9 or float(lm.rms) > 0.25:
            continue
        sp = P[ga:gb + 1]
        exc_l = float(np.max(np.hypot(sp[:, 0] - lp[:, 0],
                                      sp[:, 1] - lp[:, 1])))
        if exc_l < 0.75:
            continue
        v2 = _judge_span(dict(v), sp, lp, lm, casters, blobs, poly,
                         replace, ga, gb, closer_ok=True)
        if v2.get("verdict") == "CONFIRMED-ARTEFACT":
            v2["closer"] = "geometric-pattern:" + type(lm).__name__
            verdicts[verdicts.index(v)] = v2
    # closer rescue: flagged DOUBTFUL sub-spans whose spectral is
    # dimming-consistent get re-judged against the normalisation
    # re-extraction itself as the pattern (design order: the
    # brightened re-drawn edge IS the continuation evidence)
    for v in verdicts:
        if v.get("verdict") != "DOUBTFUL" or not v.get("flagged"):
            continue
        spec_v = v.get("spectral") or {}
        if not spec_v.get("dimming_consistent"):
            continue
        ga, gb = v["span_idx"]
        sp = P[ga:gb + 1]
        n_out_v = np.array(v["n_out"], float)
        rho_eff = spec_v["rho_close"]
        rho_loc = K.local_shadow_rho(sp, tuple(n_out_v),
                                      spec_v["dark_side"], casters)
        if rho_loc is not None:
            rho_eff = min(rho_eff, rho_loc)
        edge, self_rms = reextract_edge(sp, tuple(n_out_v),
                                        rho_eff, spec_v["dark_side"])
        if edge is None or self_rms is None or self_rms > PAT_RMS:
            continue
        ls = LineString(edge)
        pred_r = np.array([nearest_points(ls, Point(*p))[0].coords[0]
                           for p in sp])
        exc_r = float(np.max(np.hypot(sp[:, 0] - pred_r[:, 0],
                                      sp[:, 1] - pred_r[:, 1])))
        if exc_r < 0.35:
            continue
        v2 = _judge_span(dict(v), sp, pred_r, None, casters, blobs,
                         poly, replace, ga, gb, reextract_ok=True)
        if v2.get("verdict") == "CONFIRMED-ARTEFACT":
            v2["rescue"] = "reextract-pattern"
            verdicts[verdicts.index(v)] = v2
    if replace:
        Q = P.copy()
        by_span = {tuple(v["span_idx"]): v for v in verdicts
                   if v.get("verdict") == "CONFIRMED-ARTEFACT"}
        for (a, b), pred in replace.items():
            Q[a:b + 1] = pred
        corrected = Q
    else:
        corrected = np.asarray(ring_pts, float)
    return verdicts, corrected, P, s
