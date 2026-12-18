# -*- coding: utf-8 -*-
"""Check-3 threshold calibration (sg_chk3). Discipline: thresholds
are calibrated ONLY on windows disjoint from all validation data -
the windows below avoid the two known cars (strip2 outline
idx82-83 / idx93-98), the ISL-05 ring and the NE bay-band chains
by >=6 m, and cover pavement / lawn / canopy / roof / road surfaces.
T_D is the smallest grid value with ZERO full-criteria false
positives across the calibration windows. Shape bounds are
a-priori vehicle-footprint priors (sg_blobs design family), the
attribution bounds are set from the calibration record (see the
printed stats), NOT from the validation cars.
Writes chk3_cal.json (frozen thresholds read by sg_chk3.py).
"""
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sg_chk3 as X

# (centre E, centre N), 12x12 m windows, stage frame
CAL_WINDOWS = [(-60, -70), (-20, -160), (20, -150), (40, -100),
               (0, -180), (-65, -180), (-66, -110), (-10, -135),
               (30, -120), (-35, -150), (0, -120), (-45, -65)]
T_GRID = [3.0, 3.5, 4.0, 4.5, 5.0, 6.0]


def main():
    per_T = {}
    stats_at = {}
    for T in T_GRID:
        fps = []
        for c in CAL_WINDOWS:
            blobs, info = X.detect_blobs(c[0] - 6, c[0] + 6,
                                         c[1] - 6, c[1] + 6, T=T)
            if T == 3.5:
                stats_at[c] = blobs
            for b in blobs:
                b.pop("_mask_pts", None)
                if X.qualifies(b):
                    fps.append((c, b))
        per_T[T] = fps
        print("T=%.1f  full-criteria FP: %d" % (T, len(fps)),
              [(c, b["area"], b["cov_dev"], b["esr_dev"])
               for c, b in fps])
    chosen = next((T for T in T_GRID if not per_T[T]), None)
    print("chosen T_D:", chosen)
    allb = [b for blobs in stats_at.values() for b in blobs]
    mx = max((b["cov_dev"] for b in allb if b["esr_dev"] <= 2.0),
             default=None)
    mn = min((b["esr_dev"] for b in allb if b["cov_dev"] >= 4.0),
             default=None)
    print("at T=3.5: n_blobs=%d  max cov_dev (esr_dev<=2): %s  "
          "min esr_dev (cov_dev>=4): %s" % (len(allb), mx, mn))
    attr_pass_shape_fail = [
        (c, {k: b[k] for k in ("area", "w", "h", "fill",
                               "cov_dev", "esr_dev")})
        for c, blobs in stats_at.items() for b in blobs
        if b["cov_dev"] >= X.COV_DEV_MIN
        and b["esr_dev"] <= X.ESR_DEV_MAX and not X.qualifies(b)]
    print("attribution-pass but shape-rejected at T=3.5:",
          attr_pass_shape_fail)
    cal = dict(
        T_D=chosen, area_min_m2=X.AREA_MIN, area_max_m2=X.AREA_MAX,
        dim_min_m=X.DIM_MIN, dim_max_m=X.DIM_MAX,
        fill_min=X.FILL_MIN, cov_dev_min=X.COV_DEV_MIN,
        esr_dev_max=X.ESR_DEV_MAX,
        shadow_ratio_max=X.SHADOW_RATIO_MAX,
        shadow_spread_max=X.SHADOW_SPREAD_MAX,
        exg_max=X.EXG_MAX,
        res_m=X.RES, dist_m=X.DIST_M,
        cal_windows=CAL_WINDOWS, T_grid=T_GRID,
        FP_by_T={str(T): len(per_T[T]) for T in T_GRID},
        blobs_at_T3p5=len(allb),
        max_cov_dev_esr_le2=mx, min_esr_dev_cov_ge4=mn,
        attr_pass_shape_rejected=attr_pass_shape_fail,
        provenance=("calibration windows disjoint (>=6 m) from "
                    "both validation cars, ISL-05 ring and bay-band "
                    "chains; T_D = smallest grid T with zero "
                    "full-criteria FP; shape bounds are vehicle "
                    "footprint priors; no validation data used"))
    json.dump(cal, open(os.path.join(X.HERE, "chk3_cal.json"), "w"),
              indent=1, default=str)
    print("wrote chk3_cal.json")


if __name__ == "__main__":
    main()
