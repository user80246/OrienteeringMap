# -*- coding: utf-8 -*-
"""v6.66 验收异常修复轮回归（合成用例，无渲染）。

覆盖六项异常的机制修复：
1. 裁定地面被未知/待勘抹除（T01 401 覆盖归零）；
2. 融合交口内腔墨（无效面毒死裁切并集＋case/fill 定义）；
3. 回退登记（PROC_STATES 缺 skipped 杀死回退）；
4. 页脚折行阅读序＋融合失败原因进页脚；
5. 计时 total 印累计秒；
6. 无身份审计（无效面毒死已认领并集→100%；待勘分账）。
运行：python regression/test_fix_round_v666.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))

from shapely.geometry import LineString, Polygon, box
from shapely.ops import unary_union

import governance as gov
import ground_identity as gi
import paved_fusion as pf

PASS = []


def check(name, cond):
    PASS.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name)


# 自交环（bowtie）：管线无效面的最小形态
BOW = Polygon([(0, 0), (10, 10), (10, 0), (0, 10)])
check("bowtie is invalid", not BOW.is_valid)

# ---- 6. 无身份审计：无效面不毒死并集，待勘分账 ----
FRAME = box(-500, -500, 500, 500)
areas = [("forest", box(-500, -500, 0, 500)),
         ("veg_pending", box(0, -500, 400, 500)),
         ("open", BOW)]          # 无效面在已认领集内
audit = gi.unidentified_ground_audit(areas, [], [], None, FRAME)
check("audit not 100% with invalid claimed face",
      audit["share"] < 0.2)
check("audit pending not unidentified",
      abs(audit["share"] - 0.10) < 0.01)   # 只剩 x 400..500 白
m = gi.gate_metrics(areas, [], [], None, FRAME,
                    evidence={"grading_status": "absent",
                              "fallback_applied": True})
check("pending_share separate ~40%",
      abs(m["pending_share"] - 0.40) < 0.01)
check("unidentified excludes pending",
      abs(m["unidentified_share"] - 0.10) < 0.01)
g = gi.delivery_gate(m)
check("gate unresolved wording distinguishes pending",
      any("disclosed pending-survey" in f
          for f in g["failures"]))
check("gate fallback applied no absent failure",
      not any("without local fallback" in f
              for f in g["failures"]))

# campus 默认填充：已认领集含无效面时不填满容器
campus_areas = [("campus", box(-500, -500, 500, 500)),
                ("paved", box(-500, -500, 0, 500)),
                ("open", BOW)]
faces, st = gi.campus_ground_default_faces(
    campus_areas, [], [], None, FRAME)
check("campus fill only unclaimed half",
      abs(st["area_m2"] - 500000) < 2000)

# ---- 3. 回退登记：skipped 是合法工序状态 ----
reg = gov.ProcRegistry()
try:
    reg.set("grading_chain", "skipped", "异地整链跳过")
    reg.set("local_fallback_grading", "changed", "406 3 面")
    _ok = reg.states["grading_chain"]["state"] == "skipped"
except AssertionError:
    _ok = False
check("proc registry accepts skipped", _ok)
# 引擎源码里全部 PROCS.set 状态字面量都在登记表内
import re
_src = open(os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "orienteering_map.py"),
    encoding="utf-8").read()
_states_used = set(re.findall(
    r'PROCS\.set\(\s*"[^"]+",\s*"([a-z-]+)"', _src))
_states_used |= set(re.findall(
    r'PROCS\.set\(\s*\n?\s*"[^"]+",\s*\n?\s*"([a-z-]+)"', _src))
check("all PROCS.set states registered",
      _states_used <= set(gov.PROC_STATES))

# ---- 2. 融合：无效邻居面不毒死 505 裁切 ----
# 505 东西向路径穿 501 南北向路；501 带面人为做成无效环
road_fill = Polygon([(-3, -30), (3, -30), (3, 30), (-3, 30),
                     (-3, -30), (3, 30), (3, -30), (-3, 30)])
specs = [{"coords": [(-30, 0), (30, 0)], "dist_m": 0.94,
          "own_idx": 1, "exempt_plane": False, "tag": "p"}]
own_fill = LineString([(-30, 0), (30, 0)]).buffer(
    0.7, cap_style=2, join_style=1)
res, st = pf.clip_505_edges(specs, [road_fill, own_fill], None)
lines = [g for r in res for g in r["lines"]]
fill_u = pf._union([road_fill, own_fill])
check("505 clip survives invalid neighbour surf",
      pf._deep_part(lines, fill_u) <= 2.0
      and st["edge_removed_m"] > 5.0)
# 可见铺装：覆盖集含无效面时衬底仍被扣
vis = pf.visible_paved(
    [("paved", box(0, 0, 100, 100)),
     ("open", Polygon([(0, 0), (50, 50), (50, 0), (0, 50)]))],
    [])
check("visible paved subtracts invalid cover",
      vis["plane_vis"] is not None
      and vis["stats"]["visible_area_m2"] < 10000)
# 闭口端点：线符号穿平面切分后无深置端点（平面含无效环）
plane = Polygon([(0, 0), (40, 40), (40, 0), (0, 40),
                 (0, 40), (40, 40), (40, 0), (0, 0)])
segs = pf.split_coords_outside([(-10, 20), (50, 20)], plane)
ink = [LineString(s) for s in segs if len(s) >= 2]
aud = pf.audit_ink(ink, pf._valid_geom(plane))
check("mouth endpoints not deep after split",
      aud["mouth_closed_n"] == 0)

# ---- 1. 裁定地面恢复/切除（纯几何层）----
import orienteering_map as om
ref = box(0, 0, 20, 20)
faces = [("forest_unknown", box(1, 1, 19, 19)),
         ("veg_pending", box(15, 15, 40, 40)),
         ("park", box(-5, -5, 25, 25))]
# 同对象判据在 verdict pass 内；此处验切除层对抹除家族
cut, cst = om._cut_faces_by_verdict_refs(
    faces, [ref],
    kinds=tuple(k for k in om._VERDICT_ERASE_KINDS
                if k != "park"),
    keep_slots=True)
check("erase kinds cut by verdict ref",
      cut[0][1].is_empty or cut[0][1].area < 1.0)
check("park base never cut", cut[2][1].area == faces[2][1].area)
check("compatible park kinds",
      "open" in om._VERDICT_COMPATIBLE["park"]
      and "forest_unknown"
      not in om._VERDICT_COMPATIBLE["park"])

# ---- 4. 页脚折行阅读序 ----
measure = lambda t, fs: len(t) * fs * 0.16   # noqa: E731
lines = ["main " + "word " * 30,
         "Unresolved areas: 3 faces pending verification.",
         "Delivery gate: FAIL (unidentified ground 14.0% "
         "> 10%; road-platform fusion residual) - working "
         "map, not for competition."]
lay = om._footer_layout(lines, 254, 335, measure,
                        bar_right_mm=83)
# 按基线自上而下读：每条逻辑行的词序必须连贯
by_base = sorted(lay, key=lambda x: -x[2])
joined = " ".join(t for t, _fs, _b in by_base)
check("footer wrapped gate line reads in order",
      joined.index("Delivery gate") <
      joined.index("fusion residual") <
      joined.index("not for competition"))
check("footer main line below gate line",
      joined.index("not for competition") <
      joined.index("main"))
check("footer no segment overflows left",
      all(measure(t, fs) <= 0.99 * 254 - 2.5 + 0.01
          for t, fs, _b in lay))

# ---- 5. 计时 total ----
tl = om._timing_line([
    {"stage": "draw_map_render_save", "seconds": 107.0,
     "total_seconds": 3670.0},
    {"stage": "total", "seconds": 4.0,
     "total_seconds": 3687.0}])
check("timing total prints cumulative", tl.endswith("total 3687"))

print(f"== fix-round: {sum(1 for _n, ok in PASS if ok)}"
      f"/{len(PASS)} PASS ==")
sys.exit(0 if all(ok for _n, ok in PASS) else 1)
