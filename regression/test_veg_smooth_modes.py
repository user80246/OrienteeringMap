# -*- coding: utf-8 -*-
"""2026-12-20 合并轮回归：棋盘格圆法 A/B 模式。

合成等量三等级 27 m 棋盘格（6x6）：guarded 守卫回退；
corner 小σ圆角过原守卫（逐等级漂移 ≤35%）；redistribute
溶解棋盘格（再分配 ≤35% 域面积、外界漂移 ≤10%、等级不
消灭），且再分配量大于 corner。"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from shapely.geometry import box
from shapely.ops import unary_union

import lidar_lowband as lb


def check(name, cond):
    print(("PASS " if cond else "FAIL ") + name)
    assert cond, name


pieces = []
for i in range(6):
    for j in range(6):
        k = ["forest", "veg_slow", "veg_walk"][(i + 2 * j) % 3]
        pieces.append((k, box(i * 27, j * 27,
                              (i + 1) * 27, (j + 1) * 27)))
face = unary_union([g for _k, g in pieces])
old = {k: sum(g.area for kk, g in pieces if kk == k)
       for k in ("forest", "veg_slow", "veg_walk")}

_new, info_g = lb._smooth_block_partition(
    pieces, face, "forest", mode="guarded")
check("guarded falls back on checkerboard", info_g is None)

new_a, info_a = lb._smooth_block_partition(
    pieces, face, "forest", mode="corner")
check("corner smooths checkerboard", info_a is not None)
check("corner path is small-sigma/chaikin",
      info_a["path"] in ("corner_field", "corner_chaikin"))
check("corner keeps per-kind drift <=35%",
      all(abs(info_a["kind_drift_m2"][k]) <= 0.35 * old[k]
          for k in old))
check("corner outer drift <=10%",
      abs(info_a["outer_area_drift"]) <= 0.10)

new_b, info_b = lb._smooth_block_partition(
    pieces, face, "forest", mode="redistribute")
check("redistribute dissolves checkerboard",
      info_b is not None
      and info_b["path"] == "redistribute_field")
check("redistribute budget <=35% face",
      info_b["redistributed_m2"] <= 0.35 * face.area)
check("redistribute outer drift <=10%",
      abs(info_b["outer_area_drift"]) <= 0.10)
check("redistribute keeps every kind >=10%",
      all(old[k] + info_b["kind_drift_m2"][k] >= 0.10 * old[k]
          for k in old))
check("redistribute moves more area than corner",
      info_b["redistributed_m2"] > info_a["redistributed_m2"])
# 分区互斥：新 pieces 并集面积 = 各 piece 面积和（无重叠）
for nm, new in (("corner", new_a), ("redistribute", new_b)):
    tot = sum(g.area for _k, g in new)
    uni = unary_union([g for _k, g in new]).area
    check(f"{nm} partition exclusive", abs(tot - uni) < 1.0)

print("PASS test_veg_smooth_modes")
