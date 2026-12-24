# -*- coding: utf-8 -*-
"""速度405 provisional单列 + fail-open守卫回归（2026-12-21）。"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from shapely.geometry import box
import ground_identity as gi

def main():
    frame = box(0, 0, 200, 100)
    areas = [("forest_provisional", box(0,0,100,100)),
             ("veg_slow", box(100,0,200,100))]
    m = gi.gate_metrics(areas, [], [], None, frame)
    assert m["provisional_405_share"] == 0.5, m["provisional_405_share"]
    assert m["confirmed_405_share"] == 0.0
    assert m["unresolved_share"] == 0.5  # provisional计未决，不换账消失
    assert m["accounts"]["evidence_degradation"]["area_m2"] == 10000.0
    # 同kind重叠面级互斥
    a2, _c, st = gi.final_exclusive_partition(
        [("veg_walk", box(0,0,100,60)), ("veg_walk", box(50,0,150,60))],
        [], [], box(-200,-200,200,200))
    assert st["same_kind_overlap_m2"] == 0.0 and st["assert_ok"], st
    assert abs(sum(p.area for _k,p in a2) - 9000.0) < 1.0
    # 未知kind入交付门FAIL
    g = gi.delivery_gate({"unidentified_share":0,"unresolved_share":0,
        "pending_share":0,
        "exclusive_partition":{"ok":True,"unknown_kinds":["mystery"]}})
    assert not g["pass"] and any("mystery" in f for f in g["failures"]), g
    print("test_prov405_failopen PASS")

if __name__ == "__main__":
    main()
