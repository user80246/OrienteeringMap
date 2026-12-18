# -*- coding: utf-8 -*-
"""Caster inventory + shadow polygons.

Casters: LAS crown/building clusters (shadowmap-work/casters.json).
Lamp bases: b3's ortho bright-square detection degenerated at mosaic
corners (lamps_all/lamps_platform are one corner artefact cluster),
so for scenes that carry a verified lamp inventory (the lot sidecar's
pits_light_squares, recorded at rebuild time from the ortho) those are
used; lamp height is measured from LAS returns at the base.
Shadow polygon: footprint disc swept along the calibrated shadow
vector (shadow_cal.json) by L = min(k * top_h, 12 m).
"""
import json
import numpy as np
from shapely.geometry import Point
from shapely.ops import unary_union

import sg_common as C
import las_lib as L

CAL = json.load(open(C.HERE + "/shadow_cal.json"))
SH = np.array(CAL["azimuth_unit_vec"])  # (E,N) unit, pointing NNE
K = CAL["k_len_per_height"]
CAP = 12.0


def sweep_len(top_h):
    return float(min(K * top_h, CAP))


def shadow_polygon(E, N, r_fp, top_h, allow=0.5):
    """Cover-test shadow zone. `allow` extends the sweep: lamp
    heads sit on arms offset from the pole base and cast a compact
    blob beyond the geometric sweep (+1.5 m); crowns/buildings get
    a +0.5 m penumbra allowance. Operational allowances, stated in
    the report - they widen only the cover test, never a verdict."""
    L = sweep_len(top_h) + allow
    disc = Point(E, N).buffer(max(r_fp, 0.3))
    tip = Point(E + SH[0] * L, N + SH[1] * L).buffer(max(r_fp, 0.3))
    return unary_union([disc, tip,
                        Point(E + SH[0] * L / 2, N + SH[1] * L / 2)
                        .buffer(max(r_fp, 0.3))]).convex_hull


def las_height_at(E, N, r=1.0):
    gz, _ = L.ground_z(E, N, 1.2)
    if gz is None:
        return None
    m = (np.abs(L.X - E) < r) & (np.abs(L.Y - N) < r)
    if m.sum() < 3:
        return None
    return float(np.percentile(L.Z[m], 98) - gz)


def load_casters(extra_lamps=None, extra_trees=None):
    """Returns list of dicts: kind,E,N,r_fp,top_h,poly."""
    out = []
    for c in json.load(open(C.SMW + "/casters.json")):
        r = float(np.sqrt(c["area_m2"] / np.pi))
        out.append(dict(kind=c["kind"], E=c["E"], N=c["N"], r_fp=r,
                        top_h=c["top_h"],
                        poly=shadow_polygon(c["E"], c["N"], r,
                                            c["top_h"], allow=0.5)))
    for p in (extra_lamps or []):
        E, N = p["centre_stage"]
        h = las_height_at(E, N)
        if h is None or not (3.0 <= h <= 10.0):
            h = 6.0  # standard lot lamp; flagged in report
        # lamp shadow zone: the head sits on an arm up to ~1.3 m
        # from the pole base (direction unknown), so the zone is a
        # 1.6 m radius capsule, not the 0.55 m pit disc
        out.append(dict(kind="lamp", E=float(E), N=float(N), r_fp=0.55,
                        top_h=float(h),
                        poly=shadow_polygon(float(E), float(N), 1.6,
                                            float(h), allow=1.5)))
    for t in (extra_trees or []):
        E, N = t["centre_stage"]
        r = float(t["crown_diam_m"]) / 2
        # tree height from LAS: 98th pct above ground within crown disc
        gz, _ = L.ground_z(E, N, 1.5)
        h = None
        if gz is not None:
            m = (np.hypot(L.X - E, L.Y - N) < r) & (L.CLS == 5)
            if m.sum() >= 5:
                h = float(np.percentile(L.Z[m], 98) - gz)
        if h is None or h < 3:
            h = 10.0
        out.append(dict(kind="tree", E=float(E), N=float(N), r_fp=r,
                        top_h=float(h),
                        poly=shadow_polygon(float(E), float(N), r,
                                            float(h), allow=0.5)))
    return out
