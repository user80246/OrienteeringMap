# -*- coding: utf-8 -*-
"""回退→文献门顺序回归（2026-12-24 UBC 真绿诊断）。

病灶：local_fallback_grading 提前把 forest_unknown /
green_ground / planting_bed 改名 veg_pending/garden，
下游文献判级门只收 forest_unknown/green_ground，
provisional405 改标扫描把 veg_pending 重叠读作身份
已确认——候选在两道门之间丢失（UBC 文献门 faces_in=0）。
修复：生产管线 defer_to_literature_gate=True 保留源
kind，文献门判级、终局三门收口残余，与 QE 路径同序。

合成探针（无成图、无地点补丁、无阈值变更）：
1. defer 保留三类源 kind，deferred 账记数，旧转换键 0；
2. 非 defer 旧语义不变（直接待勘/橄榄）；
3. defer 后 forest 面（压 forest_unknown）可被
   relabel_provisional405_for_gate 改标进门；旧模式
   veg_pending 压盖则改标 0（病灶复现对照）；
4. 文献门缺席时终局三门（NC-1/green_ground_gate/
   planting_bed_gate）仍收口，不留 forest_unknown/
   可见 green_ground/弱床白面；
5. gate_metrics 对账账含 deferred 面数。
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))

from shapely.geometry import box

import ground_identity as gi

FRAME = box(-500, -500, 500, 500)
FAIL = []


def check(name, cond):
    print(("PASS " if cond else "FAIL ") + name)
    if not cond:
        FAIL.append(name)


def _areas():
    return [
        ("forest_unknown", box(0, 0, 100, 100)),
        ("green_ground", box(150, 0, 200, 50)),
        ("veg_slow", box(150, 0, 200, 50)),  # 灌木信号
        ("planting_bed", box(250, 0, 300, 10)),
        ("forest", box(0, 0, 100, 100)),  # 压 forest_unknown
    ]


# 1. defer 保留源 kind + 账
a2, _c, st = gi.local_fallback_grading(
    _areas(), [], FRAME, 4000,
    hard_u=box(-500, -500, 500, -400),
    defer_to_literature_gate=True)
kinds = [k for k, _ in a2]
check("defer keeps forest_unknown",
      kinds[0] == "forest_unknown")
check("defer keeps green_ground",
      kinds[1] == "green_ground")
check("bed split still runs under defer "
      "(campus bed filter would blunt-delete beds)",
      kinds[3] in ("garden", "veg_pending",
                   "planting_bed"))
check("deferred account counts",
      st["deferred_forest_unknown_faces"] == 1
      and st["deferred_green_ground_faces"] == 1
      and st["deferred_planting_bed_faces"] == 0
      and st["deferred_to_gate_faces"] == 2
      and st["deferred_to_gate_m2"] > 0)
check("defer old conversion keys zero",
      st["unknown_to_pending_faces"] == 0
      and st["green_to_pending_faces"] == 0
)
check("defer candidate 406 still evaluated",
      st["candidate_406_faces"] == 1
      and st["candidate_406_input_state"]
      == "candidates_found")

# 2. 非 defer 旧语义不变
a3, _c3, st3 = gi.local_fallback_grading(
    _areas(), [], FRAME, 4000,
    hard_u=box(-500, -500, 500, -400))
k3 = [k for k, _ in a3]
check("legacy fallback converts unknown/green to pending",
      k3[0] == "veg_pending" and k3[1] == "veg_pending"
      and st3["unknown_to_pending_faces"] == 1)

# 3. 改标扫描：defer 解锁，旧模式阻断（病灶对照）
a_rel, rel_st = gi.relabel_provisional405_for_gate(
    a2, [], frame_poly=FRAME)
check("defer: forest over forest_unknown relabelled "
      "for literature gate",
      rel_st["faces"] == 1
      and a_rel[4][0] == "forest_unknown")
_a_old, rel_old = gi.relabel_provisional405_for_gate(
    a3, [], frame_poly=FRAME)
check("legacy: veg_pending overlap blocks relabel "
      "(defect reproduced)",
      rel_old["faces"] == 0)

# 文献门输入 kind 集合与 defer 保留 kind 对齐
import lidar_lowband as lb
check("literature gate input kinds preserved by defer",
      set(lb._RELAX_KIND) == {"forest_unknown",
                              "green_ground"})

# 4. 文献门缺席：终局三门收口
a4, _c4, nc1 = gi.unknown_ground_pending(a2, [],
                                         frame_poly=FRAME)
check("NC-1 closes deferred forest_unknown",
      a4[0][0] == "veg_pending" and nc1["faces"] == 1)
a5, _c5, gg = gi.green_ground_gate(a4, [], [], FRAME,
                                   scale=4000)
_visible_gg = [k for k, _ in a5 if k == "green_ground"]
check("green_ground_gate closes visible residue",
      gg["faces_total"] == 1
      and gg["visible_residue_m2"] >= 0)
a6, bed_st = gi.planting_bed_gate(
    a5, [], [], None, FRAME)
check("planting_bed_gate closes any remaining bed",
      bed_st["confirmed_faces"]
      + bed_st["weak_pending_faces"]
      + bed_st["weak_claimed_faces"]
      == sum(1 for k, _ in a5
             if k == "planting_bed"))

# 5. 对账账含 deferred
m = gi.gate_metrics(
    [("veg_pending", box(0, 0, 100, 100)),
     ("open", box(-500, -500, 500, 0))],
    [], [], None, FRAME,
    evidence={"grading_status": "absent",
              "fallback_applied": True,
              "fallback_stats": st})
rec = m["fallback_reconciliation"]
check("reconciliation carries deferred faces",
      rec["fallback_deferred_to_gate_faces"] == 2
      and rec["fallback_unknown_to_pending_faces"] == 0)

# transfer: canopy candidates move to areas, QE identity
_ta, _tc, _tst = gi.transfer_gate_candidates(
    [("open", box(0, 0, 10, 10))],
    [("forest_unknown", box(20, 0, 70, 50)),
     ("green_ground", box(80, 0, 100, 20)),
     ("veg_slow", box(110, 0, 130, 20))])
check("transfer canopy candidates to areas",
      _tst["faces"] == 2 and len(_ta) == 3
      and [k for k, _ in _tc] == ["veg_slow"])
_ta2, _tc2, _tst2 = gi.transfer_gate_candidates(
    _ta, _tc)
check("transfer identity when no canopy candidates",
      _tst2["faces"] == 0 and _ta2 == _ta)

# 页脚文案 defer 模式不称已落待勘
note = gi.fallback_note_en(
    {"ortho_share": 0.7, "ortho_status": "degraded",
     "canopy_extent_share": 0.2,
     "fallback_stats": st}, stats=st)
check("footer note deferred wording",
      "deferred to literature gate" in note
      and "drawn as pending" not in note)

print("FAILURES:", FAIL if FAIL else "none")
sys.exit(1 if FAIL else 0)
