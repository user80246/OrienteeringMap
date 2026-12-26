# -*- coding: utf-8 -*-
"""身份落位假床切候选回流回归（2026-12-25 UBC 上游账）。

病灶：正射身份层落位在 defer/文献门之前以全部身份面
差分切软面，forest_unknown 候选并集 13,809.3→5,260.4 m²
（−8,548.9，planting_bed 覆盖 7,968.6）。planting_bed
落位时未确认：下游带体确认→garden、弱床→待勘、campus
容器床过滤撤假床（UBC 撤 191 面/26,672 m²）——假床撤除
时被切候选几何已不存在，无从回流文献门。另带体确认
硬地含 campus 容器：容器内床与容器缓冲重叠恒真，窄形
假床凭形态转 garden 逃床过滤。

修复（通用机制）：候选 forest_unknown/green_ground 只被
park/green_ground 身份切，不被未确认 planting_bed 切；
床下游重判后终局互斥划分仲裁（garden/planting_bed 压
判级绿，待勘床让判级绿，假床撤除露判级绿）。带体确认
硬地去 campus（同 planting_belt_indices 姊妹口径）。

合成探针（无成图、无地点补丁、无阈值变更）：
1. 候选在床下保留、账记 preserved；park 照旧切候选；
2. 非候选软面（forest）照旧被床切；paved 照旧被床切；
3. 终局仲裁：garden 压判级绿、veg_pending 床让判级绿；
4. 容器内窄床无真硬地夹持不确认（planting_bed_gate
   不转 garden），贴铺装窄床照旧确认。
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))

from shapely.geometry import box

import ground_identity as gi

FAIL = []


def check(name, cond):
    print(("PASS " if cond else "FAIL ") + name)
    if not cond:
        FAIL.append(name)


def _area(areas, kind):
    return sum(p.area for k, p in areas if k == kind)


# 1+2 身份落位裁切
areas = [
    ("forest_unknown", box(0, 0, 40, 40)),      # 1600
    ("green_ground", box(50, 0, 70, 20)),       # 400
    ("forest", box(0, 50, 40, 90)),             # 1600
    ("paved", box(50, 50, 90, 90)),             # 1600
]
identity = [
    ("planting_bed", box(10, 10, 30, 30)),      # 压 fu 400
    ("planting_bed", box(55, 5, 65, 15)),       # 压 gg 100
    ("planting_bed", box(10, 60, 30, 80)),      # 压 forest 400
    ("planting_bed", box(60, 60, 80, 80)),      # 压 paved 400
    ("park", box(0, 0, 10, 40)),                # 切 fu 400
]
out, st = gi.cut_areas_by_identity_overlay(areas, identity)
check("fu preserved under bed, cut by park only "
      "(1600-400=1200)",
      abs(_area(out, "forest_unknown") - 1200.0) < 0.5)
check("gg preserved under bed (400)",
      abs(_area(out, "green_ground") - 400.0) < 0.5)
check("forest still cut by bed (1600-400=1200)",
      abs(_area(out, "forest") - 1200.0) < 0.5)
check("paved still cut by bed (1600-400=1200)",
      abs(_area(out, "paved") - 1200.0) < 0.5)
check("preserved account 2 faces / 500 m2",
      st["candidate_preserved_faces"] == 2
      and abs(st["candidate_preserved_m2"] - 500.0) < 0.5)

# 3 终局仲裁：确认床 garden 压判级绿；弱床转待勘让绿
frame = box(-100, -100, 200, 200)
a1, _c1, _s1 = gi.final_exclusive_partition(
    [("garden", box(10, 10, 30, 30)),
     ("veg_slow", box(0, 0, 40, 40))], [],
    buildings=[], frame_poly=frame)
check("confirmed garden claims over graded green "
      "(veg_slow 1600-400=1200)",
      abs(_area(a1, "veg_slow") - 1200.0) < 0.5
      and abs(_area(a1, "garden") - 400.0) < 0.5)
a2, _c2, _s2 = gi.final_exclusive_partition(
    [("veg_pending", box(10, 10, 30, 30)),
     ("veg_slow", box(0, 0, 40, 40))], [],
    buildings=[], frame_poly=frame)
check("pending (weak/false) bed yields to graded green "
      "(veg_slow 1600)",
      abs(_area(a2, "veg_slow") - 1600.0) < 0.5)

# 4 带体确认硬地去 campus：容器内窄床不确认，贴铺装确认
belt = box(0, 0, 40, 4)          # 窄长条 160 m2
campus_only = [("campus", box(-100, -100, 100, 100)),
               ("planting_bed", belt)]
o3, s3 = gi.planting_bed_gate(campus_only, [], [], None, frame)
check("belt inside campus container alone not confirmed",
      s3["confirmed_faces"] == 0
      and _area(o3, "garden") == 0.0)
paved_adj = [("campus", box(-100, -100, 100, 100)),
             ("paved", box(-10, -10, 50, 0)),
             ("paved", box(-10, 4, 50, 14)),
             ("planting_bed", belt)]
o4, s4 = gi.planting_bed_gate(paved_adj, [], [], None, frame)
check("belt clamped by real paved still confirmed",
      s4["confirmed_faces"] == 1
      and abs(_area(o4, "garden") - 160.0) < 0.5)

# 5 第二机制真实调用点守卫（Claude 变异测试 2026-12-26：
# 原内联硬地构造还原 campus 后回归仍全绿）。走 main 回退
# 路径同序：om._belt_hard_union(areas, buildings) 构造
# hard_u -> gi.local_fallback_grading(defer=True)。
# 把 campus 加回 _belt_hard_union 硬地集，本节须变红。
import orienteering_map as om

_hard5 = om._belt_hard_union(campus_only, [])
_o5, _c5, _s5 = gi.local_fallback_grading(
    list(campus_only), [], frame, 4000, hard_u=_hard5,
    defer_to_literature_gate=True)
check("fallback call-site: campus-only belt not garden",
      _area(_o5, "garden") == 0.0
      and _s5["bed_to_olive_faces"] == 0)
_hard6 = om._belt_hard_union(paved_adj, [])
_o6, _c6, _s6 = gi.local_fallback_grading(
    list(paved_adj), [], frame, 4000, hard_u=_hard6,
    defer_to_literature_gate=True)
check("fallback call-site: paved-clamped belt garden",
      _s6["bed_to_olive_faces"] == 1
      and abs(_area(_o6, "garden") - 160.0) < 0.5)
check("belt hard union excludes campus container",
      _hard5 is None or _hard5.area == 0.0)

print("FAILURES:", FAIL if FAIL else "none")
sys.exit(1 if FAIL else 0)
