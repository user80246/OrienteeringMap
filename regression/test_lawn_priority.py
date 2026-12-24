# -*- coding: utf-8 -*-
"""2026-12-20 回归：判级面让草坪身份 + green_ground 地面证据门。

- ground_identity.cut_graded_by_lawn：判级/分级面（areas+
  canopy）按草坪身份并集切除；橄榄管理面/402 不切；记账。
- final_exclusive_partition(lawn_identity_u=...)：终局兜底，
  草坪黄不被判级面盖、互斥断言仍过。
- ortho_identity.faces 地面证据门（合并轮口径）：低带在场
  走 green-ground 支线 15 m 门（由
  test_green_ground_ground_evidence 覆盖）；无低带时嫁接
  本支线夏照佐证——夏照读草坪切、读 VEGD 留；无证据源
  保留并记账。soil_out 不受门。
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import numpy as np
from shapely.geometry import box
from shapely.ops import unary_union

import ground_identity as gi
import ortho_identity as oi


def check(name, cond):
    print(("PASS " if cond else "FAIL ") + name)
    assert cond, name


# ---- cut_graded_by_lawn ----
lawn = box(0, 0, 50, 100)
areas = [("park", lawn),
         ("veg_walk", box(25, 0, 100, 100)),      # 408 压草坪一半
         ("garden", box(0, 0, 50, 50)),           # 橄榄不切
         ("open_trees", box(0, 50, 50, 100))]     # 402 不切
canopy = [("forest", box(0, 0, 100, 100)),        # 405 全盖
          ("veg_pending", box(40, 0, 60, 100))]
a2, c2, st = gi.cut_graded_by_lawn(areas, canopy, lawn)
check("408 cut to non-lawn part",
      abs(sum(p.area for k, p in a2 if k == "veg_walk")
          - 5000) < 1)
check("garden untouched",
      abs(sum(p.area for k, p in a2 if k == "garden")
          - 2500) < 1)
check("open_trees untouched",
      abs(sum(p.area for k, p in a2 if k == "open_trees")
          - 2500) < 1)
check("405 canopy cut",
      abs(sum(p.area for k, p in c2 if k == "forest")
          - 5000) < 1)
check("pending cut",
      abs(sum(p.area for k, p in c2 if k == "veg_pending")
          - 1000) < 1)
check("cut booked by kind",
      st["cut_by_kind_m2"].get("veg_walk", 0) > 2499
      and st["cut_by_kind_m2"].get("forest", 0) > 4999)
# 无草坪身份：原样
a3, c3, st3 = gi.cut_graded_by_lawn(areas, canopy, None)
check("no lawn identity -> untouched",
      st3["cut_m2"] == 0 and len(a3) == len(areas))

# ---- final partition 兜底 ----
frame = box(0, 0, 100, 100)
a4, c4, st4 = gi.final_exclusive_partition(
    [("park", lawn)], [("forest", box(0, 0, 100, 100))],
    [], frame, lawn_identity_u=lawn)
check("partition lawn priority booked",
      st4["lawn_priority"]["cut_m2"] > 4999)
check("partition assert ok", st4["assert_ok"])
check("park survives full",
      abs(sum(p.area for k, p in a4 if k == "park")
          - 5000) < 1)
check("forest only non-lawn",
      abs(sum(p.area for k, p in c4 if k == "forest")
          - 5000) < 1)

# ---- green_ground 地面证据门（合并轮：夏照兜底）----
class _FakeOI(oi.OrthoIdentity):
    def __init__(self):
        self.ok = True
        self.log = print
        self._esri = None
        self._esri_lawn_cache = None
        self._esri_cls_cache = None
        # 100x100：全 VEGD；夏照左半草坪、右半 VEGD
        self.cls = np.full((100, 100), oi.VEGD, np.uint8)
        self.x0, self.y1 = 0.0, 100.0
        gx = np.arange(100) + 0.5
        gy = 100 - np.arange(100) - 0.5
        self.EX, self.EY = np.meshgrid(gx, gy)
        self.proj = lambda la, lo: (lo, la)

    def _contour_poly(self, comp_mask):
        ys, xs = np.where(comp_mask)
        if not len(xs):
            return None
        return box(xs.min(), 100 - ys.max() - 1,
                   xs.max() + 1, 100 - ys.min())


zone = [box(0, 0, 100, 100)]
# 无低带、夏照左草坪右 VEGD：只留右半
fake2 = _FakeOI()
esri_cls = np.full((100, 100), oi.VEGD, np.uint8)
esri_cls[:, :50] = oi.LAWN
fake2._esri_cls_cache = esri_cls
faces2, stats2 = fake2.faces(zone, [], [], [], overlay=True,
                             veg_zones_xy=zone)
gg2 = sum(a for k, _p, a in faces2 if k == "green_ground")
check("summer gate keeps only corroborated half",
      4000 < gg2 < 6000)
check("summer cut booked",
      stats2["green_ground_cut_summer_cells"] > 4000)
# 无证据源：保留并记账
fake3 = _FakeOI()
faces3, stats3 = fake3.faces(zone, [], [], [], overlay=True,
                             veg_zones_xy=zone)
gg3 = sum(a for k, _p, a in faces3 if k == "green_ground")
check("no source keeps legacy + books",
      gg3 > 9000
      and stats3["green_ground_kept_no_source_cells"] > 9000)

print("PASS test_lawn_priority")
