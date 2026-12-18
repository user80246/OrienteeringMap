# -*- coding: utf-8 -*-
"""v6.66 item14 地面/植被规范回归（合成用例，无渲染）。

覆盖：证据覆盖语义（部分覆盖≠全覆盖、格外信号=未知）、
本地回退判级（406/待勘/402 分流、不洗白）、NC-1 未知待勘、
校园栽植带形态橄榄、封闭院落候选审计、联排开敞底、
交付门校准（QE 形态 pass、UBC/BCCH 修前形态 fail）。
运行：python regression/test_ground_standard.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))

import numpy as np
from shapely.geometry import box

import ground_identity as gi

PASS = []


def check(name, cond):
    PASS.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name)


FRAME = box(-500, -500, 500, 500)          # 100 ha 图框

# ---- 证据覆盖语义 ----
check("coverage none=unknown",
      gi.evidence_status(None) == "unknown"
      and gi.coverage_share(None, FRAME) is None)
check("coverage 16% absent (BCCH形态)",
      gi.evidence_status(0.166) == "absent")
check("coverage 70% degraded",
      gi.evidence_status(0.70) == "degraded")
check("coverage 99% present (QE形态)",
      gi.evidence_status(0.993) == "present")
check("coverage_share strip",
      abs(gi.coverage_share(box(340, -500, 500, 500),
                            FRAME) - 0.16) < 1e-9)


class _FakeGrid:
    """低带格替身：tot 只在东侧 16% 有数据（BCCH 形态）。"""

    def __init__(self):
        self.g_half = 500.0
        self.tot = np.zeros((1000, 1000))
        self.tot[:, 840:] = 5.0
        self.band = np.zeros((1000, 1000))
        self.gnd = np.zeros((1000, 1000))
        self.band_c3 = np.zeros((1000, 1000))
        self.has_c3 = True
        self.mid = None
        self.has_mid = False

    def poly_to_xy(self, poly):
        return poly

    def poly_to_en(self, poly):
        return poly

    def share_grid9(self):
        share = np.full((112, 112), np.nan)
        share[:, 94:] = 0.0
        return share, True, 9, (-500.0, 500.0)


share, _foot = gi.lowband_coverage(_FakeGrid(), FRAME)
check("lowband footprint share ~16% not box 100%",
      share is not None and 0.14 < share < 0.18)

import lidar_lowband as lb
check("signal out-of-footprint = None (unknown not 0)",
      lb.signal_coverage(_FakeGrid(),
                         box(-400, -50, -300, 50), 0.028)
      is None)
check("signal in-footprint no signal = 0.0 (measured)",
      lb.signal_coverage(_FakeGrid(),
                         box(380, -50, 480, 50), 0.028) == 0.0)

# ---- 402 门槛（ISSprOM §4.4-402 纸面尺寸）----
check("402 meets 20x20 @4000", gi.meets_402(
    box(0, 0, 20, 20), 4000))
check("402 fails small 5x5 @4000", not gi.meets_402(
    box(0, 0, 5, 5), 4000))
check("402 fails narrow 100x4 @4000", not gi.meets_402(
    box(0, 0, 100, 4), 4000))
check("402 scale-aware 20x20 @5000 width ok area ok",
      gi.meets_402(box(0, 0, 20, 20), 5000))

# ---- 本地回退判级 ----
areas = [
    ("green_ground", box(0, 0, 40, 40)),       # 灌木信号重叠
    ("green_ground", box(100, 0, 140, 40)),    # 无信号
    ("veg_slow", box(0, 0, 40, 40)),           # 灌木证据
    ("park", box(200, 0, 260, 60)),            # 草坪+散树冠
    ("forest", box(210, 10, 240, 40)),         # 冠层重叠 25%
    ("forest_unknown", box(300, 0, 360, 60)),
    ("forest", box(-400, -400, -200, -200)),   # 林地 405 不转蓝
]
a2, c2, st = gi.local_fallback_grading(areas, [], FRAME, 4000)
kinds = [k for k, _ in a2]
check("fallback green+shrub -> 406 candidate pending (GPT6)",
      kinds[0] == "veg_pending"
      and st["candidate_406_faces"] == 1)
check("fallback green no signal -> pending not white",
      kinds[1] == "veg_pending")
check("fallback lawn+scattered canopy -> 402",
      kinds[3] == "open_trees")
check("fallback forest_unknown -> pending",
      kinds[5] == "veg_pending")
check("fallback forest 405 kept (KEW形态不整片转蓝)",
      kinds[6] == "forest")

# ---- NC-1 全域待勘 ----
a3, _c3, st3 = gi.unknown_ground_pending(
    [("forest_unknown", box(0, 0, 10, 10)),
     ("forest", box(20, 0, 30, 10))], [])
check("NC-1 forest_unknown -> veg_pending",
      a3[0][0] == "veg_pending" and a3[1][0] == "forest"
      and st3["faces"] == 1)

# ---- 校园栽植带形态橄榄 ----
venue = box(-500, -500, 500, 500)
hard = box(-500, -500, 500, -460)     # 南侧铺装带
belt_areas = [
    ("green_ground", box(-100, -462, 100, -458)),  # 窄长贴硬地
    ("green_ground", box(-100, 0, 100, 60)),       # 大块非带
    ("park", box(-100, -462, 100, -458)),          # 草坪不走通道
]
idx, bst = gi.planting_belt_indices(belt_areas, venue, hard)
check("planting belt morphology -> garden candidate",
      idx == [0] and bst["faces"] == 1)
idx2, _ = gi.planting_belt_indices(
    belt_areas, venue, hard,
    parking_u=box(-500, -500, 500, -400))
check("planting belt in parking excluded", idx2 == [])
check("planting belt inert without venue (QE)",
      gi.planting_belt_indices(belt_areas, None, hard)[0]
      == [])

# ---- 封闭院落候选（只审计）----
court = [("open", box(0, 0, 40, 40)),
         ("open", box(200, 200, 240, 240))]
walls = box(-5, -5, 45, 45).difference(box(0, 0, 40, 40))
cands, cst = gi.enclosed_garden_candidates(court, walls)
check("enclosed courtyard candidate audited",
      cst["faces"] == 1 and cands[0][0] == 0)

# ---- 联排开敞底 ----
th_faces, th_st = gi.townhouse_open_fill_faces(
    [box(0, 0, 100, 100)],
    [("paved", box(0, 0, 100, 20))], [],
    [box(10, 30, 30, 50)], None, FRAME)
check("townhouse open fill only vacuum",
      th_st["area_m2"] == 10000 - 2000 - 400
      and th_st["faces"] >= 1)

# ---- 交付门校准 ----
def gate_case(unid, unres, e_share, g_share, l_share,
              y_share, fusion_alarm=False, grading="present",
              fallback=False):
    m = {
        "unidentified_share": unid,
        "unresolved_share": unres,
        "expected_green_share": e_share,
        "produced_green_share": g_share,
        "veg_produced_ratio": (None if not e_share
                               else g_share / e_share),
        "expected_lawn_share": l_share,
        "produced_lawn_share": y_share,
        "lawn_produced_ratio": (None if not l_share
                                else y_share / l_share),
        "fusion": {"alarm": fusion_alarm},
        "evidence": {"grading_status": grading,
                     "fallback_applied": fallback},
        "default405_share": 0.0,
        "thresholds": dict(gi.GATE_THRESHOLDS),
    }
    return gi.delivery_gate(m)


qe = gate_case(0.03, 0.07, 0.21, 0.10, 0.10, 0.35)
check("gate QE形态 pass", qe["pass"])
ubc_pre = gate_case(0.40, 0.06, 0.30, 0.003, 0.02, 0.017,
                    grading="absent", fallback=False)
check("gate UBC修前形态 fail (白40%+绿缺席+判级缺席)",
      not ubc_pre["pass"] and len(ubc_pre["failures"]) >= 3
      and "working map" in ubc_pre["note_en"])
bcch_pre = gate_case(0.367, 0.02, 0.25, 0.003, 0.10, 0.001,
                     grading="absent", fallback=False)
check("gate BCCH修前形态 fail", not bcch_pre["pass"])
bcch_post = gate_case(0.05, 0.12, 0.25, 0.08, 0.10, 0.09,
                      grading="absent", fallback=True)
check("gate 回退后形态 pass (缺席有回退不判fail)",
      bcch_post["pass"])
fus = gate_case(0.03, 0.07, 0.21, 0.10, 0.10, 0.35,
                fusion_alarm=True)
check("gate fusion residual fail", not fus["pass"])

# gate_metrics 端到端合成
mets = gi.gate_metrics(
    [("open", box(-500, -500, 0, 500)),
     ("veg_slow", box(0, -500, 250, 500))],
    [], [], None, FRAME,
    expected_green_u=box(0, -500, 500, 500),
    expected_lawn_u=box(-500, -500, 0, 500),
    fusion={"alarm": False},
    evidence={"grading_status": "present",
              "fallback_applied": False})
check("gate_metrics ratios",
      abs(mets["veg_produced_ratio"] - 0.5) < 1e-9
      and abs(mets["lawn_produced_ratio"] - 1.0) < 1e-9
      and mets["unidentified_share"] == 0.25)

n_fail = sum(1 for _n, ok in PASS if not ok)
print(f"== {len(PASS) - n_fail}/{len(PASS)} PASS ==")
sys.exit(1 if n_fail else 0)
