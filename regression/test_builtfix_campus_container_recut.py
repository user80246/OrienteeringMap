# -*- coding: utf-8 -*-
"""builtfix 邻面回切 campus 容器回归（2026-12-25 UBC 门前账）。

病灶：_builtfix_final_pass §5 邻面回切的硬面切割集含
campus（_BF_HARD）。campus 是场地容器不是硬面（与
veg_hard_diff 2026-12-24 同裁定）：容器内候选面只要与
任一硬面 delta 小片相交，就被整片 campus 差分切除——
UBC defer 候选 forest_unknown 并集在 builtfix 区间
3,887→106 m²（521→138 面），文献门只收到 143.9 m²。
间隙指派同理：campus 轮廓移动不产生地面间隙，其
old−new 小片不得指派给邻面膨胀其面积。

合成探针（无成图、无地点补丁、无阈值变更）：
1. campus 容器内 forest_unknown/green_ground/open 面
   与铺装 delta 相交后仍存活（只被铺装本体切除重叠部）；
2. 铺装重叠部仍被切除（真硬面回切不放松）；
3. campus 间隙小片不指派给邻面（邻面面积不因容器
   轮廓规整膨胀）。
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))

from shapely.geometry import Polygon, box

import orienteering_map as om

FAIL = []


def check(name, cond):
    print(("PASS " if cond else "FAIL ") + name)
    if not cond:
        FAIL.append(name)


class _Proj:
    lat0 = 49.2613
    lon0 = -123.2501

    def __call__(self, lat, lon):
        return ((lon - self.lon0) * 73000.0,
                (lat - self.lat0) * 111000.0)

    def inverse(self, x, y):
        return (self.lat0 + y / 111000.0,
                self.lon0 + x / 73000.0)


def _noisy_paved():
    # 铺装带 x∈[0,20]；建筑压其东缘，§4 拟合后铺装
    # 按建筑回切产生 delta 小片，触发 §5 邻面回切。
    return box(0, -50, 20, 50)


def _run():
    areas = [
        ("campus", box(-100, -100, 100, 100)),
        ("paved", _noisy_paved()),
        # 候选：容器内、与铺装东缘重叠 2 m 条带
        ("forest_unknown", box(19, -10, 39, 10)),
        ("green_ground", box(19, 0, 39, 15)),
        ("open", box(19, -15, 39, 0)),
        ("garden", box(19, 40, 39, 48)),
    ]
    out, _b, _log = om._builtfix_final_pass(
        list(areas), [box(10, -5, 30, 5)], _Proj())
    return {k: p for k, p in out}


res = _run()
fu = res["forest_unknown"]
gg = res["green_ground"]
op = res["open"]
# 候选原 400 m²，与铺装重叠约 20-40 m²；存活部应
# 接近 360-380 m²，整面被 campus 切除则为 0。
check("forest_unknown survives campus recut",
      fu is not None and not fu.is_empty and fu.area > 200)
check("green_ground survives campus recut",
      gg is not None and not gg.is_empty and gg.area > 180)
check("open survives campus recut",
      op is not None and not op.is_empty and op.area > 180)
# 真硬面回切不放松：候选与新铺装重叠应≈0
pv = res["paved"]
check("paved overlap still recut",
      fu.intersection(pv).area < 1.0)
# 容器间隙不膨胀邻面：候选面积不得超过原面积
check("no campus gap inflation",
      fu.area <= 400.0 and gg.area <= 300.0
      and op.area <= 300.0)

if FAIL:
    print(f"FAIL {len(FAIL)}: {FAIL}")
    sys.exit(1)
print("builtfix campus container recut tests PASS")
