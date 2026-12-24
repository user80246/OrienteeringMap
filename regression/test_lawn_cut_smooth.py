# -*- coding: utf-8 -*-
"""2026-12-20 回归：林内草坪切分作用域 + 27m 块界平滑。

- ortho_identity.faces(forest_lawn_zones_xy=...)：林地身份
  面内的 CoV LAWN 格成 park 面（供纠错覆盖切出草坪）；
  不传该参数时林内草坪不落面（旧行为对照）。
- lidar_lowband._smooth_block_partition：阶梯块界平滑后
  内界变短、逐 kind 面积守恒、覆盖守恒。
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import numpy as np
from shapely.geometry import box
from shapely.ops import unary_union

import lidar_lowband as lb
import ortho_identity as oi


def check(name, cond):
    print(("PASS " if cond else "FAIL ") + name)
    assert cond, name


# ---- 块界平滑 ----
face = box(0, 0, 162, 81)
pieces = []
for i in range(3):
    pieces.append(("forest", box(0, i * 27, 54 + i * 27, i * 27 + 27)))
    pieces.append(("veg_walk", box(54 + i * 27, i * 27, 162, i * 27 + 27)))
out, info = lb._smooth_block_partition(pieces, face, "forest")
check("smooth applied", info is not None)
check("boundary shorter",
      info["boundary_after_m"] < info["boundary_before_m"])
for k in ("forest", "veg_walk"):
    a_old = sum(g.area for kk, g in pieces if kk == k)
    a_new = sum(g.area for kk, g in out if kk == k)
    check(f"area conserved {k}", abs(a_new - a_old) < 0.02 * a_old)
check("coverage conserved",
      abs(unary_union([g for _k, g in out]).area - face.area)
      < 0.01 * face.area)
# 单 kind 整面落级同样圆角外边界（2026-12-20 菱角修复：
# 旧版单块面不平滑，身份面尖角原样落图）
from shapely.geometry import Polygon
import math as _math
_ang = Polygon([(0, 0), (80, 10), (60, 70), (20, 90),
                (-10, 40)])
out1, info1 = lb._smooth_block_partition(
    [("forest", _ang)], _ang, "forest")
check("single kind rounded", info1 is not None)
check("single kind area conserved",
      abs(out1[0][1].area - _ang.area) < 0.05 * _ang.area)


def _max_turn(p):
    cs = list(p.exterior.coords)
    m = 0.0
    for i in range(1, len(cs) - 1):
        ax, ay = cs[i][0] - cs[i - 1][0], cs[i][1] - cs[i - 1][1]
        bx, by = cs[i + 1][0] - cs[i][0], cs[i + 1][1] - cs[i][1]
        la, lb_ = _math.hypot(ax, ay), _math.hypot(bx, by)
        if la < 1e-9 or lb_ < 1e-9:
            continue
        c = max(-1.0, min(1.0, (ax * bx + ay * by) / (la * lb_)))
        m = max(m, _math.degrees(_math.acos(c)))
    return m


check("sharp corners gone",
      _max_turn(out1[0][1]) < 0.35 * _max_turn(_ang))

# ---- 林内草坪切分（合成身份格）----
# 构造最小 OrthoIdentity 替身：只用 faces() 所需字段/方法。
class _FakeOI(oi.OrthoIdentity):
    def __init__(self):
        self.ok = True
        self.log = print
        self._esri = None
        self._esri_lawn_cache = None
        # 100x100 m 格，左半 LAWN、右半 VEGD
        self.cls = np.full((100, 100), oi.VEGD, np.uint8)
        self.cls[:, :50] = oi.LAWN
        self.x0, self.y1 = 0.0, 100.0
        gx = np.arange(100) + 0.5
        gy = 100 - np.arange(100) - 0.5
        self.EX, self.EY = np.meshgrid(gx, gy)
        self.proj = lambda la, lo: (lo, la)  # 不经纬度往返时不用

    def _contour_poly(self, comp_mask):
        # 格掩膜 → XY 面（替身：用格坐标包络近似足够断言落面）
        ys, xs = np.where(comp_mask)
        if not len(xs):
            return None
        return box(xs.min(), 100 - ys.max() - 1,
                   xs.max() + 1, 100 - ys.min())


fake = _FakeOI()
forest_face = box(0, 0, 100, 100)
# 旧行为：作用域只有远处小硬面簇，林内草坪不落面
faces_old, _ = fake.faces([box(90, 90, 100, 100)], [], [], [],
                          overlay=True, veg_zones_xy=[])
check("no forest zone -> no lawn face in forest",
      not any(k == "park" for k, _p, _a in faces_old))
# 新行为：林地身份面作草坪作用域 -> park 面落出
faces_new, stats = fake.faces(
    [box(90, 90, 100, 100)], [], [], [], overlay=True,
    veg_zones_xy=[], forest_lawn_zones_xy=[forest_face])
park = [(p, a) for k, p, a in faces_new if k == "park"]
check("forest zone -> lawn face cut out", len(park) >= 1)
check("forest lawn cells counted",
      stats.get("forest_lawn_cells", 0) > 4000)

print("PASS test_lawn_cut_smooth")

# ---- 终局植被分区圆滑化（棋盘格直边）----
_kinds = ["forest", "veg_slow", "veg_walk", "veg_slow"]
_checker = [(_kinds[(i + j) % 4],
             box(i * 27, j * 27, i * 27 + 27, j * 27 + 27))
            for i in range(4) for j in range(4)]
_checker.append(("open", box(200, 0, 260, 60)))
_out, _can, _st = lb.smooth_veg_partition(_checker, [])
check("veg partition smoothed",
      _st["components_smoothed"] == 1)
_veg_u = unary_union([p for k, p in _out if k != "open"])
check("veg partition area conserved",
      abs(_veg_u.area - 108 * 108) < 0.10 * 108 * 108)
check("non-veg untouched",
      any(k == "open" for k, _p in _out))
print("PASS veg partition rounding")
