# -*- coding: utf-8 -*-
"""v6.66 fix2 回归：裁定地面被硬地面面占住（item33 复发）。

真实失效形态（qe-out2 离线实测，见 v666-work/fix2/
REPORT.md）：T01 正身份裁定 garden→park，终局 areas
里既无 garden 面也无 park 面，参照地面整块被
kind=paved 的平台分量面占住（113.7 m²、67% 落在
392 m² 参照内、质心在参照内），另有小块
forest_unknown 碎片。旧通道只恢复/切除身份断言+
未知家族，paved 够不着，碎片改判又记 applied——
PNG 读铺装、omap 401 覆盖 0.0037。

本测试以同形态合成场景走裁定应用核心
_apply_identity_verdicts（真实通道逻辑，非 helper
单测）：正裁定须同对象改判 paved 分量、切除其余
地面断言、覆盖不足补 ruled 面，ruled 符号（park→
401）在 areas 层保留；植被级/结构面不误伤；未决
裁定不强制落符号。
运行：python regression/test_fix2_v666.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))

from shapely.geometry import box
from shapely.ops import unary_union

import omap_export as oe
import orienteering_map as om

PASS = []


def check(name, cond):
    PASS.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name)


def entry(eid, match, ruled, ref):
    return {"id": eid, "match_kind": match,
            "ruled_kind": ruled, "geom_proj": ref}


def compat_cov(areas, ref, compat):
    parts = [p.intersection(ref) for k, p in areas
             if k in compat and p is not None
             and not p.is_empty and p.intersects(ref)]
    return (unary_union(parts).area / ref.area
            if parts else 0.0)


# ---- 主场景：T01 形态 ----
# 参照 20×30；paved 分量 16×20=320，200（62.5%）在
# 参照内、质心在参照内（同 T01 67%）；forest_unknown
# 碎片；veg_walk 植被级压参照北段；大广场 paved 面
# 只擦参照南缘（质心在外、多数在外）；roof 面多数
# 在参照内（结构豁免）；既有 park 小面。
ref = box(0, 0, 20, 30)
comp = box(2, -8, 18, 12)
areas = [
    ("paved", comp),
    ("forest_unknown", box(1, 20, 4, 23)),
    ("veg_walk", box(0, 18, 20, 30)),
    ("paved", box(-40, -40, 40, 2)),
    ("roof", box(14, 22, 19, 29)),
    ("park", box(-10, 10, 2, 20)),
]
logs = []
res = om._apply_identity_verdicts(
    areas, [entry("V1", "garden", "park", ref)],
    logs.append)
kinds = [k for k, _p in areas]
check("paved component reclassified to park",
      areas[0][0] == "park")
check("component 401 coverage >=0.8 (item33 form)",
      compat_cov(areas, comp,
                 om._VERDICT_COMPATIBLE["park"]) >= 0.8)
check("park exports as 401",
      oe.AREA_CODES["park"] == ["401"])
check("no paved overlap left in ref",
      all(p.intersection(ref).area < 0.01
          for k, p in areas
          if k in ("paved", "paved_trees")
          and p is not None and not p.is_empty))
check("large plaza not renamed, only cut",
      areas[3][0] == "paved"
      and areas[3][1].area > 1000)
check("veg grade layer untouched",
      areas[2][0] == "veg_walk"
      and abs(areas[2][1].area - 240) < 0.01)
check("roof structural exempt",
      areas[4][0] == "roof"
      and abs(areas[4][1].area - 35) < 0.01)
check("ref compat coverage >=0.85 after pass",
      compat_cov(areas, ref,
                 om._VERDICT_COMPATIBLE["park"]) >= 0.85)
check("materialized counted + logged",
      res["materialized"] == 1
      and any("补面" in m for m in logs))
check("reclassified counted + logged",
      res["reclassified"] >= 1
      and any("同对象改判" in m for m in logs))
check("applied not via fragments alone",
      res["applied"] == 1 and res["coverage"]["V1"]
      >= 0.85)

# ---- 对象整块消失：只剩大广场压参照 ----
ref2 = box(100, 0, 120, 20)
areas2 = [("paved", box(60, -40, 160, 40)),
          ("forest_unknown", box(101, 1, 103, 3))]
res2 = om._apply_identity_verdicts(
    areas2, [entry("V2", "garden", "park", ref2)],
    lambda m: None)
check("vanished object materializes ruled face",
      res2["materialized"] == 1
      and compat_cov(areas2, ref2, ("park",)) >= 0.99)
check("plaza cut by ref, not renamed",
      areas2[0][0] == "paved"
      and areas2[0][1].intersection(ref2).area < 0.01)

# ---- 已满足：park 全覆盖不补面不改判 ----
ref3 = box(200, 0, 220, 20)
areas3 = [("park", box(195, -5, 225, 25))]
n3 = len(areas3)
res3 = om._apply_identity_verdicts(
    areas3, [entry("V3", "garden", "park", ref3)],
    lambda m: None)
check("satisfied positive verdict adds nothing",
      len(areas3) == n3 and res3["materialized"] == 0
      and res3["reclassified"] == 0)

# ---- 未决裁定不强制：paved 多数面不改判不补面 ----
ref4 = box(300, 0, 320, 30)
areas4 = [("paved", box(302, -8, 318, 12))]
res4 = om._apply_identity_verdicts(
    areas4,
    [entry("V4", "garden", "garden_unconfirmed",
           ref4)],
    lambda m: None)
check("unconfirmed verdict does not force symbol",
      areas4[0][0] == "paved" and len(areas4) == 1
      and res4["materialized"] == 0
      and res4["reclassified"] == 0)

# ---- 520 正裁定：park 多数面改判 garden ----
ref5 = box(400, 0, 420, 30)
areas5 = [("park", box(402, -8, 418, 12)),
          ("veg_blocked", box(400, 20, 420, 30))]
res5 = om._apply_identity_verdicts(
    areas5, [entry("V5", "garden", "garden", ref5)],
    lambda m: None)
check("positive 520 verdict reclassifies park face",
      areas5[0][0] == "garden"
      and compat_cov(areas5, ref5, ("garden",))
      >= 0.85)
check("veg_blocked hedge layer untouched",
      areas5[1][0] == "veg_blocked")

print(f"== fix2: {sum(1 for _n, ok in PASS if ok)}"
      f"/{len(PASS)} PASS ==")
sys.exit(0 if all(ok for _n, ok in PASS) else 1)
