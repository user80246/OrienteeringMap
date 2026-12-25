# -*- coding: utf-8 -*-
"""2026-12-24 回归：逐 kind 面积账（并集＋框内＋去向）。

501 诊断教训：面积和含重叠、面表不裁框，只看面积和会
把丢失区间定错。area_account 必须同时给面数/面积和/
并集/框内并集，阶段间丢失按覆盖 kind 分解＋无覆盖单列。
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from shapely.geometry import box

import governance as gov


def check(name, cond):
    print(("PASS " if cond else "FAIL ") + name)
    assert cond, name


t = gov.StageTrace()
r1 = t.area_account(
    "s1",
    [("paved", box(0, 0, 10, 10)),
     ("paved", box(5, 0, 15, 10)),      # 同 kind 重叠 50
     ("paved", box(100, 100, 120, 120)),  # 框外
     ("park", box(20, 0, 30, 10))],
    frame_half=(50, 50))
p = r1["kinds"]["paved"]
check("area_sum counts overlap", p["area_sum_m2"] == 600.0)
check("union dedupes overlap", p["union_m2"] == 550.0)
check("union_in_frame clips", p["union_in_frame_m2"] == 150.0)

r2 = t.area_account(
    "s2",
    [("paved", box(0, 0, 10, 10)),
     ("garden", box(10, 0, 15, 10))],
    frame_half=(50, 50))
tr = r2["transition_from_prev"]["paved"]
check("lost in-frame", tr["lost_m2"] == 50.0)
check("lost covered by garden",
      tr["lost_covered_by_m2"].get("garden") == 50.0)
check("lost uncovered zero", tr["lost_uncovered_m2"] == 0.0)
tr_park = r2["transition_from_prev"]["park"]
check("park lost uncovered",
      tr_park["lost_uncovered_m2"] == 100.0)
print("ALL PASS")
