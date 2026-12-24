# -*- coding: utf-8 -*-
"""2026-12-20 回归：green_ground 身份地面证据收紧。

冬照 VEGD 是冠层读数：地面采样充足、低带份额低于既有
406 阶梯界（LADDER_406）者不认 green_ground 身份；份额
达界者保留；地面回波不足（遮蔽）证据缺席保留；无低带格
公告降级。SOIL 裸土地面读数不走本门。
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import numpy as np
from shapely.geometry import box

import lidar_lowband as lb
import ortho_identity as oi


def check(name, cond):
    print(("PASS " if cond else "FAIL ") + name)
    assert cond, name


class _Grid:
    """合成低带格：200x200 m，真北=引擎 XY（decl=0）。"""
    def __init__(self):
        self.g_half = 100.0
        self._cos, self._sin = 1.0, 0.0
        self.has_c3 = True
        # tot 10/m2 全域；gnd 5/m2（采样充足）
        self.tot = np.full((200, 200), 10.0)
        self.gnd = np.full((200, 200), 5.0)
        self.band = np.zeros((200, 200))
        self.band_c3 = np.zeros((200, 200))
        # 左半（e<0，ix<100）：冠下草坪 band_c3=0 -> share 0
        # 中带（0<=e<50）：真灌木 share=0.10 >= 0.028
        self.band_c3[:, 100:150] = 1.0
        # 右带（e>=50）：遮蔽 gnd=0、share 0 -> 证据缺席
        self.gnd[:, 150:] = 0.0


class _FakeOI(oi.OrthoIdentity):
    def __init__(self):
        self.ok = True
        self.logs = []
        self.log = self.logs.append
        self._esri = None
        self._esri_lawn_cache = None
        # 200x200 格全 VEGD，引擎坐标 e=EX-100, n=EY-100
        self.cls = np.full((200, 200), oi.VEGD, np.uint8)
        self.x0, self.y1 = 0.0, 200.0
        gx = np.arange(200) + 0.5 - 100
        gy = 100 - np.arange(200) - 0.5
        self.EX, self.EY = np.meshgrid(gx, gy)
        self.proj = lambda la, lo: (lo, la)

    def _contour_poly(self, comp_mask):
        ys, xs = np.where(comp_mask)
        if not len(xs):
            return None
        return box(xs.min() - 100, 100 - ys.max() - 1,
                   xs.max() + 1 - 100, 100 - ys.min())


fake = _FakeOI()
zone = [box(-100, -100, 100, 100)]
faces, stats = fake.faces(zone, [], [], [], overlay=True,
                          veg_zones_xy=zone,
                          ground_grid=_Grid())
gg = [p for k, p in [(k, p) for k, p, a in faces]
      if k == "green_ground"]
check("green_ground faces exist", len(gg) >= 1)
# 冠下草坪左半核心区（避 15m 窗边缘）不得有身份面
check("canopy-over-lawn dropped",
      all(p.intersection(box(-95, -95, -20, 95)).area < 1.0
          for p in gg))
# 真灌木中带核心保留
check("shrub ground kept",
      sum(p.intersection(box(10, -95, 40, 95)).area
          for p in gg) > 0.9 * 30 * 190)
# 遮蔽右带核心保留（证据缺席不清除）
check("occluded kept",
      sum(p.intersection(box(65, -95, 95, 95)).area
          for p in gg) > 0.9 * 30 * 190)
check("stats dropped>0",
      stats["green_ground_vegd_cells_dropped_canopy"] > 10000)
check("stats unknown kept>0",
      stats["green_ground_vegd_cells_unknown_kept"] > 5000)
check("gate params recorded",
      stats["green_ground_ground_gate"]["thr"] == lb.LADDER_406)

# 无低带格（合并轮：先夏照佐证，本 fake 无夏照）：公告
# 降级、旧口径全保留并记账
fake2 = _FakeOI()
faces2, stats2 = fake2.faces(zone, [], [], [], overlay=True,
                             veg_zones_xy=zone)
check("no-grid announced",
      any("无低带格" in m for m in fake2.logs)
      and stats2["green_ground_kept_no_source_cells"] == 40000)
check("no-grid old behaviour",
      stats2["green_ground_vegd_cells_after"]
      == stats2["green_ground_vegd_cells_before"] == 40000)

# SOIL 不走本门：全 SOIL + 冠下草坪格仍落 green_ground
fake3 = _FakeOI()
fake3.cls = np.full((200, 200), oi.SOIL, np.uint8)
faces3, stats3 = fake3.faces(zone, [], [], [], overlay=True,
                             veg_zones_xy=zone,
                             ground_grid=_Grid())
check("soil ground reading kept",
      any(k == "green_ground" for k, p, a in faces3))
print("ALL PASS")
