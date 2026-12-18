# -*- coding: utf-8 -*-
"""Production wiring layer for the shadow gate (接入层).

Sits between outline extraction and drawing (validation report
repair-report-shadowgate-2026-11-30.md §7 接入形态): it consumes
extracted outlines WITH source metadata and emits three lists -
auto-fixed spans (with expected error + annotated crop), alarm
records (doubtful spans: position, which checks hit, LAS
arbitration result), and judged-real spans. It does not touch the
engine grading chain.

Routing (strictly the validated scope - do not widen):
  * mode=chain, source=ortho-measured (a measured polyline chain
    such as the lot-steps ISL-03 outline): full gate; a span the
    gate confirms through the closed evidence loop (geometric
    pattern + LAS arbitration) may be auto-fixed, and ONLY if an
    annotated before/after crop carrying the expected error is
    written to the run's gate/ directory. No annotation, no change.
  * segment-mode raster rings, junction/end-cap class segments,
    and unknown-source segments: ALARM ONLY. The judge runs, alarm
    records are written, geometry is never modified.
  * source=osm: EXCLUDED entirely - the gate never sees the
    outline (V2 lesson: on non-brightness-traced geometry the
    gate's confirmation semantics do not hold).
  * source=las / las-mixed centrelines: likewise excluded - not
    brightness-traced outlines.
  * Abstention is a normal output: segments with no locally valid
    pattern are counted as abstentions, never force-judged.

Master switch: env ORIMAP_SHADOW_GATE = on (default) / alarm
(chain auto-fix downgraded to alarm-only) / off (layer inert).
Check 3 (transient) is wired since 2026-12-03 - see
TRANSIENT_CHECK_REGISTRATION.
"""
import json
import os

import numpy as np
from shapely.geometry import LineString, Point

import sg_common as C
import sg_checks as K
import sg_casters
import sg_gate as G

# ------------------------------------------------------------------
# Check 3 (transient objects) - WIRED since 2026-12-03.
# The original V4 design measured 0/2 (LAS compact-blob route
# structurally empty on CoV LAS; cross-date strip-ratio test
# insensitive to compact blobs). The redesign (sg_chk3.py) does
# cross-date BLOB-level chromatic comparison: CoV 2022 vs Esri
# ortho on a common grid, robust per-channel alignment, connected
# components of the normalised chromatic distance, qualified by
# vehicle shape priors, CoV-only attribution, a neutral-gain
# shadow veto and a pavement ExG gate. Thresholds frozen in
# chk3_cal.json from calibration windows disjoint from all
# validation data. Re-validation (sg_chk3_validate.py): positives
# 2/2 (both known strip2 cars), false positives 0/100 negative
# spans (ISL-05 + bay-band chains; the single ISL-05 hit is a
# verified real CoV-only vehicle, not a false report) - see
# runall-work/G/validation-report.md. wire_chain therefore runs
# the gate with sg_gate.CHK3_ENABLED = True.
# ------------------------------------------------------------------
TRANSIENT_CHECK_REGISTRATION = dict(
    check="chk3_transient",
    wired=True,
    status="WIRED",
    validation=("redesign validation 2026-12-03: positives 2/2, "
                "false positives 0/100 negative spans "
                "(runall-work/G/validation-report.md)"),
    reason=("V4 design retired: LAS blob route structurally "
            "empty; strip-ratio insensitive to compact blobs"),
    redesign=("cross-date blob-level chromatic comparison "
              "(sg_chk3.py) - built and validated 2026-12-03"),
    interface="sg_wire.transient_check(span_pts, n_out)")


def transient_check(span_pts, n_out=None):
    """Check 3 (transient objects), redesigned and wired.
    Returns the registration record plus hit/abstain/blobs:
    hit=True iff a qualifying CoV-only transient blob (sg_chk3)
    lies within 1.6 m of the span; abstain=True only when the
    check itself could not run (import/data failure)."""
    try:
        import sg_chk3
        blobs = sg_chk3.transient_blobs(span_pts)
        return dict(TRANSIENT_CHECK_REGISTRATION,
                    hit=bool(blobs), abstain=False, blobs=blobs)
    except Exception as exc:
        return dict(TRANSIENT_CHECK_REGISTRATION,
                    hit=False, abstain=True,
                    error="%s: %s" % (type(exc).__name__, exc))


def gate_mode():
    return os.environ.get("ORIMAP_SHADOW_GATE", "on").strip().lower()


def route(source, mode):
    """Routing decision for one outline. Returns one of:
    'autofix-chain', 'alarm-only', 'excluded'."""
    if source == "osm":
        return "excluded"
    if source in ("las", "las-mixed"):
        return "excluded"
    if mode == "chain" and source == "ortho-measured":
        return "autofix-chain"
    # segment-mode raster rings, junction/end-cap class segments,
    # unknown sources: alarm only, never modified.
    return "alarm-only"


# ------------------------------------------------------------------
# Annotated crop for an auto-fixed span (before/after + expected
# error). Failure to annotate vetoes the change (caller reverts).
# ------------------------------------------------------------------
def annotate_autofix(label, k, orig_span, fixed_span, ring_pts,
                     expected_err_m, excursion_m, out_path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    span = np.vstack([orig_span, fixed_span])
    cx, cy = span.mean(axis=0)
    half = max(6.0, float(np.hypot(*(span.max(axis=0)
                                     - span.min(axis=0)))) / 2 + 3.0)
    fig, ax = plt.subplots(figsize=(7, 7))
    if C.in_lot(cx, cy):
        ax.imshow(np.transpose(C.LOT_RGB, (1, 2, 0)),
                  extent=[C.LOT_E0, C.LOT_E0 + C.LOT_RGB.shape[2]
                          * C.LOT_RES, C.LOT_N1 - C.LOT_RGB.shape[1]
                          * C.LOT_RES, C.LOT_N1], origin="upper")
    ring = np.asarray(ring_pts, float)
    ax.plot(ring[:, 0], ring[:, 1], color="0.6", lw=0.8)
    ax.plot(orig_span[:, 0], orig_span[:, 1], "r-", lw=2.2,
            label="before (drawn)")
    ax.plot(fixed_span[:, 0], fixed_span[:, 1], "g-", lw=2.2,
            label="after (pattern continuation)")
    ax.set_xlim(cx - half, cx + half)
    ax.set_ylim(cy - half, cy + half)
    ax.set_aspect("equal")
    ax.legend(loc="best", fontsize=8)
    ax.set_title("%s autofix #%d  expected error %.2f m  "
                 "excursion %.2f m"
                 % (label, k, expected_err_m, excursion_m),
                 fontsize=10)
    fig.tight_layout()
    fig.savefig(out_path, dpi=110)
    plt.close(fig)
    return out_path


# ------------------------------------------------------------------
# Chain mode (measured polylines): full gate, annotation-gated
# auto-fix. Check 3 wired (CHK3_ENABLED True; sg_gate gathers
# sg_chk3 blob evidence per span; legacy LAS blobs passed for
# corroboration only).
# ------------------------------------------------------------------
def wire_chain(ring_pts, casters, label, gate_dir, closed=True):
    os.makedirs(gate_dir, exist_ok=True)
    G.CHK3_ENABLED = True
    try:
        blobs = json.load(open(os.path.join(C.HERE, "blobs.json")))
    except Exception:
        blobs = []
    ring = np.asarray(ring_pts, float)
    verdicts, corrected, P, _s = G.gate_chain(
        ring, casters, blobs, closed=closed, label=label)
    # abstention accounting: resampled points no valid local model
    # could judge (deviation profile is nan there)
    dev, _best = G.deviation_profile(P, closed)
    n_abstain_pts = int(np.sum(~np.isfinite(dev)))
    mode = gate_mode()
    allow_fix = (mode == "on")
    Q = np.array(corrected, float)
    autofix, alarms, reals = [], [], []
    n_conf = 0
    for v in verdicts:
        base = dict(label=label, mode="chain",
                    source="ortho-measured",
                    span_idx=v.get("span_idx"),
                    span_mid=v.get("span_mid"),
                    span_len_m=v.get("span_len_m"),
                    checks_hit=dict(
                        chk1_shadow=v.get("chk1_shadow"),
                        chk2_spectral=v.get("chk2_spectral"),
                        chk3_transient=v.get("chk3_transient")),
                    las_arbitration=v.get("las"),
                    pattern=v.get("pattern"),
                    pattern_rms=v.get("pattern_rms"),
                    excursion_m=v.get("excursion_m"),
                    verdict=v.get("verdict"),
                    reason=v.get("reason"))
        if v.get("verdict") == "CONFIRMED-ARTEFACT":
            n_conf += 1
            a, b = v["span_idx"]
            exp_err = v.get("pattern_rms")
            if exp_err is None:
                exp_err = G.PAT_RMS
            rec = dict(base, expected_error_m=round(float(exp_err), 3),
                       autofix_applied=False, annotation=None)
            if allow_fix:
                crop = os.path.join(
                    gate_dir, "autofix-%s-%02d.png"
                    % (label.replace("/", "_"), n_conf))
                try:
                    annotate_autofix(label, n_conf, P[a:b + 1],
                                     Q[a:b + 1], ring, float(exp_err),
                                     float(v.get("excursion_m") or 0.0),
                                     crop)
                    rec["annotation"] = os.path.basename(crop)
                    rec["autofix_applied"] = True
                except Exception as exc:  # no annotation, no change
                    Q[a:b + 1] = P[a:b + 1]
                    rec["reason"] = (str(rec["reason"]) +
                                      " | annotation failed (%s) - "
                                      "change withheld" % exc)
                    alarms.append(rec)
                    continue
            else:
                Q[a:b + 1] = P[a:b + 1]
                rec["reason"] = (str(rec["reason"]) +
                                  " | ORIMAP_SHADOW_GATE=%s - "
                                  "downgraded to alarm" % mode)
                alarms.append(rec)
                continue
            autofix.append(rec)
        elif v.get("verdict") == "DOUBTFUL":
            alarms.append(base)
        elif v.get("verdict") == "REAL":
            reals.append(base)
    applied = [r for r in autofix if r["autofix_applied"]]
    if applied:
        out_ring = Q
    else:
        out_ring = ring
    summary = dict(label=label, mode="chain", source="ortho-measured",
                   routing="autofix-chain" if allow_fix
                   else "alarm-only (master switch %s)" % mode,
                   verdicts=len(verdicts),
                   confirmed=n_conf,
                   autofix_applied=len(applied),
                   alarms=len(alarms), reals=len(reals),
                   abstain_points=n_abstain_pts,
                   resampled_points=len(P),
                   chk3=TRANSIENT_CHECK_REGISTRATION["status"])
    return dict(verdicts=verdicts, out_ring=out_ring,
                autofix=autofix, alarms=alarms, reals=reals,
                summary=summary)


# ------------------------------------------------------------------
# Segment mode (raster-polygonised rings): the V3 judge with
# check 3 wired as evidence only. ALARM ONLY - geometry is never
# modified here.
# ------------------------------------------------------------------
def _assemble_rings(segs):
    from collections import defaultdict
    rings = defaultdict(list)
    for i, sg in enumerate(segs):
        rings[(sg["set"], sg["id"], sg["ring"])].append(i)
    ring_pts, seg_span = {}, {}
    for key, idxs in rings.items():
        idxs.sort(key=lambda i: segs[i]["run"])
        pts = []
        for i in idxs:
            p = [tuple(q) for q in segs[i]["pts"]]
            start = len(pts)
            pts.extend(p if not pts or pts[-1] != p[0] else p[1:])
            seg_span[i] = (start, len(pts) - 1)
        ring_pts[key] = np.array(pts, float)
    return ring_pts, seg_span


def _ring_normal(ring_pts, key, a, b):
    P = ring_pts[key]
    mid = P[a:b + 1].mean(axis=0)
    cen = P.mean(axis=0)
    d = mid - cen
    t = P[min(b, a + 1)] - P[a]
    if np.hypot(*t) < 1e-9:
        t = P[b] - P[a]
    t = t / max(1e-9, np.hypot(*t))
    n = np.array([t[1], -t[0]])
    if n @ d < 0:
        n = -n
    return tuple(n)


def _fit_pattern(ring_pts, key, a, b):
    P = ring_pts[key]
    n = len(P)
    closed = np.hypot(*(P[0] - P[-1])) < 0.6
    ctx_idx = []
    for j in range(n):
        da = min(abs(j - a), n - abs(j - a)) if closed else abs(j - a)
        db = min(abs(j - b), n - abs(j - b)) if closed else abs(j - b)
        d = min(da, db) * 0.25
        if 1.0 <= d <= 10.0:
            ctx_idx.append(j)
    if len(ctx_idx) < 8:
        return None
    ctx = P[ctx_idx]
    best = None
    for mk in (G.LineModel, G.ArcModel):
        try:
            mm = mk(ctx)
        except Exception:
            continue
        if mm.rms <= 0.35 and (best is None or mm.rms < best[1]):
            best = (mm, float(mm.rms), type(mm).__name__)
    if best is None:
        return None
    mm = best[0]
    resid = np.hypot(*(ctx - mm.project(ctx)).T)
    p85 = float(np.quantile(resid, 0.85)) if len(resid) else 0.0
    loc_idx = [j for j in ctx_idx
               if min(abs(j - a), abs(j - b)) * 0.25 <= 3.0]
    local_ok = False
    if len(loc_idx) >= 5:
        lp = P[loc_idx]
        lr = np.hypot(*(lp - mm.project(lp)).T)
        local_ok = float(np.quantile(lr, 0.85)) <= 0.35
    return best + (p85, local_ok)


def _turn_max(pts):
    pts = np.asarray(pts, float)
    tm = 0.0
    for k in range(len(pts)):
        k0 = max(0, k - 1); k1 = min(len(pts) - 1, k + 1)
        v1 = pts[k] - pts[k0]; v2 = pts[k1] - pts[k]
        if np.hypot(*v1) < 1e-9 or np.hypot(*v2) < 1e-9:
            continue
        ca = float(v1 @ v2 / (np.hypot(*v1) * np.hypot(*v2)))
        tm = max(tm, float(np.degrees(np.arccos(max(-1, min(1, ca))))))
    return tm


def wire_segments(segs, casters, source="ortho-classification"):
    """Alarm-only segment pass. Returns (records, summary).
    Check 3 wired (2026-12-03): sg_chk3 blob evidence is gathered
    for deviating segments and recorded in checks_hit; it can only
    add a named cause to an alarm, never edit geometry.
    A CONFIRMED-ARTEFACT verdict in this mode is recorded as an
    alarm with the auto-fix suppressed (segment mode never edits)."""
    SH = np.array(sg_casters.SH, float)
    ring_pts, seg_span = _assemble_rings(segs)
    records, alarms, reals = [], [], []
    abstain = 0
    suppressed = 0
    for i, sg in enumerate(segs):
        key = (sg["set"], sg["id"], sg["ring"])
        a, b = seg_span[i]
        span = np.array(sg["pts"], float)
        n_out = _ring_normal(ring_pts, key, a, b)
        rec = dict(key=[sg["set"], sg["id"], sg["ring"], sg["run"]],
                   mid=sg["mid"], len_m=sg["len"], mode="segment",
                   source=source,
                   checks_hit=dict(chk1_shadow=None,
                                   chk2_spectral=None,
                                   chk3_transient=None),
                   las_arbitration=None, verdict=None, reason=None)
        pat = _fit_pattern(ring_pts, key, a, b)
        if pat is None:
            rec.update(verdict="CLEAN", unjudged=True,
                       reason="no fittable neighbour pattern")
            abstain += 1
            records.append(rec)
            continue
        pmodel, _prms, pkind, ctx_p85, local_ok = pat
        pred = pmodel.project(span)
        dev = np.hypot(span[:, 0] - pred[:, 0],
                       span[:, 1] - pred[:, 1])
        exc = float(dev.max())
        rec.update(excursion_m=round(exc, 2), pattern=pkind,
                   ctx_p85=round(ctx_p85, 2))
        if not local_ok:
            rec.update(verdict="CLEAN", unjudged=True,
                       reason="no locally valid pattern - not judged")
            abstain += 1
            records.append(rec)
            continue
        if not (exc >= 0.50 and exc > 2.0 * ctx_p85
                and exc > ctx_p85 + 0.35):
            rec.update(verdict="CLEAN",
                       reason="deviation within ring quantisation "
                              "noise")
            records.append(rec)
            continue
        near = [c for c in casters
                if abs(c["E"] - sg["mid"][0]) < 30
                and abs(c["N"] - sg["mid"][1]) < 30]
        cover, _h = K.shadow_cover(span, near)
        apex = int(np.argmax(dev))
        disp = span[apex] - pred[apex]
        dir_align = float(disp @ SH / max(1e-9, np.hypot(*disp)))
        chk1 = cover >= 0.5 and dir_align > 0.3
        spec = K.spectral_test(span, n_out)
        chk2 = bool(spec.get("shadow_positive"))
        chk3 = False
        try:
            import sg_chk3
            chk3 = bool(sg_chk3.transient_blobs(span))
        except Exception:
            chk3 = False
        rec["checks_hit"] = dict(
            chk1_shadow=chk1, chk2_spectral=chk2,
            chk3_transient=chk3)
        rec.update(cover=round(float(cover), 2),
                   dir_align=round(dir_align, 2))
        if not (chk1 or chk2 or chk3):
            rec.update(verdict="DOUBTFUL",
                       reason="deviation without shadow/transient "
                              "cause")
            alarms.append(rec)
            records.append(rec)
            continue
        arb = K.las_arbitration(span, n_out, pattern_pts=pred)
        rec["las_arbitration"] = {k2: arb[k2] for k2 in
                                  ("sig_at_drawn", "sig_at_pattern",
                                   "flat", "coverage")}
        if arb["sig_at_drawn"]:
            rec.update(verdict="REAL",
                       reason="LAS height signature at the drawn "
                              "line")
            reals.append(rec)
            records.append(rec)
            continue
        if arb["coverage"] < 0.5:
            rec.update(verdict="DOUBTFUL",
                       reason="LAS coverage insufficient")
            alarms.append(rec)
            records.append(rec)
            continue
        st = _turn_max(span)
        pt = _turn_max(pred)
        seg_len = float(np.sum(np.hypot(*np.diff(span, axis=0).T)))
        if st > 35.0 and pt < st - 20.0 and seg_len >= 1.0:
            rec.update(verdict="DOUBTFUL",
                       reason="cap/corner segment, no "
                              "auto-confirmation")
            alarms.append(rec)
            records.append(rec)
            continue
        step_hit, _det = K.step_at_drawn(span, n_out)
        rec["step_at_drawn"] = step_hit
        if not step_hit:
            rec.update(verdict="DOUBTFUL",
                       reason="no brightness step at the drawn line")
            alarms.append(rec)
            records.append(rec)
            continue
        norm = None
        if spec.get("ok") and spec.get("dimming_consistent"):
            rho_eff = spec["rho_close"]
            rho_loc = K.local_shadow_rho(span, n_out,
                                         spec["dark_side"], near)
            if rho_loc is not None:
                rho_eff = min(rho_eff, rho_loc)
            norm = G.normalisation_check(span, pred, n_out, rho_eff,
                                         spec["dark_side"])
        lands = bool(norm and norm["lands_on_pattern"])
        if lands or arb.get("sig_at_pattern"):
            suppressed += 1
            rec.update(verdict="DOUBTFUL",
                       reason="segment mode: gate confirmation "
                              "recorded as alarm only, geometry "
                              "unchanged (would-be confirmation: %s)"
                              % ("normalisation lands on pattern"
                                 if lands else
                                 "LAS break at pattern line"))
            alarms.append(rec)
        else:
            rec.update(verdict="DOUBTFUL",
                       reason="flagged, no closer evidence")
            alarms.append(rec)
        records.append(rec)
    summary = dict(mode="segment", source=source,
                   routing="alarm-only",
                   segments=len(segs), alarms=len(alarms),
                   reals=len(reals), abstentions=abstain,
                   suppressed_confirmations=suppressed,
                   chk3=TRANSIENT_CHECK_REGISTRATION["status"])
    return records, alarms, reals, summary


def write_run_outputs(gate_dir, alarms, autofix, reals, summaries,
                      extra=None):
    os.makedirs(gate_dir, exist_ok=True)
    json.dump(alarms, open(os.path.join(gate_dir, "alarms.json"), "w"),
              indent=1, default=str)
    json.dump(autofix, open(os.path.join(gate_dir, "autofix.json"),
                             "w"), indent=1, default=str)
    json.dump(reals, open(os.path.join(gate_dir, "reals.json"), "w"),
              indent=1, default=str)
    summ = dict(summaries=summaries, chk3=TRANSIENT_CHECK_REGISTRATION,
                master_switch=gate_mode(), extra=extra or {})
    json.dump(summ, open(os.path.join(gate_dir, "summary.json"), "w"),
              indent=1, default=str)
    return summ
