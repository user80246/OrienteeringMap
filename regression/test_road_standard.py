# -*- coding: utf-8 -*-
"""v6.66 item15 道路规范回归（合成用例，无渲染）。

覆盖：501 交通量两档判据/填色/omap 足迹线（NC-5）、
505 恒30%、501.3 门槛与 omap 分流（NC-6）、NC-3
已知偏离普查与公告（不翻分类）、分类器语境推定字段、
计划字段透传。运行：python regression/test_road_standard.py
"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))

from shapely.geometry import box

import road_standard as rs

PASS = []


def check(name, cond):
    PASS.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name)


# ---- NC-5 两档判据 ----
check("heavy: primary/tertiary/link",
      rs.traffic_tier("primary") == "heavy"
      and rs.traffic_tier("tertiary") == "heavy"
      and rs.traffic_tier("primary_link") == "heavy"
      and rs.traffic_tier("motorway") == "heavy")
check("light: residential/service/footway/unknown/None",
      rs.traffic_tier("residential") == "light"
      and rs.traffic_tier("service") == "light"
      and rs.traffic_tier("footway") == "light"
      and rs.traffic_tier("whatever") == "light"
      and rs.traffic_tier(None) == "light")
check("501 fill two tiers, light = legacy constant",
      rs.band_fill("501", "primary") == rs.PAVED_FILL_HEAVY
      and rs.band_fill("501", "residential")
      == rs.PAVED_FILL_LIGHT == "#E9A877"
      and rs.PAVED_FILL_HEAVY != rs.PAVED_FILL_LIGHT)
check("505 fill stays 30% light, not heavy tier (GPT3)",
      rs.band_fill("505", "primary") == rs.PAVED_FILL_LIGHT
      and rs.band_fill("505", "footway")
      == rs.PAVED_FILL_LIGHT)
check("omap 501 codes heavy 501.19 / light 501.9",
      rs.omap_501_codes("secondary")[0] == "501.19"
      and rs.omap_501_codes("residential")[0] == "501.9")

# 重档色仍在仪器就近归类内（verify PAL paved 码 2：
# 距轻档色 max-abs ≤45 探针容差内，不误读他类）
def _rgb(h):
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))
_d = max(abs(a - b) for a, b in zip(
    _rgb(rs.PAVED_FILL_HEAVY), _rgb(rs.PAVED_FILL_LIGHT)))
check("heavy colour within instrument paved tolerance",
      _d <= 45)

# ---- NC-6 501.3 门槛 ----
check("501.3: 20x20m meets @4000",
      rs.meets_5013(box(0, 0, 20, 20), 4000))
check("501.3: 60x5m strip fails width @4000",
      not rs.meets_5013(box(0, 0, 60, 5), 4000))
check("501.3: 9x9m fails area @4000 (81<100)",
      not rs.meets_5013(box(0, 0, 9, 9), 4000))
check("501.3: scale-aware (20x20 fails @10000 area)",
      not rs.meets_5013(box(0, 0, 20, 20), 10000))
check("501.3: None/empty safe",
      not rs.meets_5013(None, 4000))

# ---- NC-3 普查与公告 ----
plans = [
    {"symbol": "501", "hw": "primary",
     "pieces": [[(0, 0), (100, 0)]]},
    {"symbol": "501", "hw": "residential",
     "pieces": [[(0, 0), (50, 0)]]},
    {"symbol": "505", "hw": "footway",
     "surface_class": "paved",
     "pieces": [[(0, 0), (30, 0)]]},
    {"symbol": "505", "hw": "footway",
     "surface_class": "unknown",
     "context_paved_prior": True,
     "pieces": [[(0, 0), (20, 0)]]},
    {"symbol": "505", "hw": "path",
     "surface_class": "unpaved",
     "pieces": [[(0, 0), (10, 0)]]},
    {"symbol": "506", "hw": "path",
     "pieces": [[(0, 0), (10, 0)]]},
]
c = rs.census_plans(plans)
check("census tier lengths",
      c["tier_len"]["501|heavy"] == 100
      and c["tier_len"]["501|light"] == 50
      and c["tier_len"]["505|light"] == 60)
check("census NC-3 paved505 separate from context",
      c["paved505_n"] == 1 and c["paved505_m"] == 30
      and c["context505_n"] == 1
      and c["context505_m"] == 20)
lines = rs.declaration_lines(c)
check("declaration announces tiers + NC-3 deviation",
      len(lines) == 2 and "两档" in lines[0]
      and "NC-3" in lines[1] and "1 段" in lines[1]
      and "30 m" in lines[1])
check("declaration zero-deviation still announced",
      "0 段" in rs.declaration_lines(
          rs.census_plans([]))[1])

# ---- 分类器字段：铺装 footway 改判 501（NC-3 已取消，v6.68 patch1；v6.70 更新本断言）＋账字段 ----
import generalisation as gen
recs = gen.build_road_records([
    {"highway": "footway", "surface": "asphalt"},
    {"highway": "footway", "near_building": True},
    {"highway": "footway", "surface": "dirt"},
    {"highway": "primary", "surface": "asphalt"},
], style="sprint")
check("NC-3 cancelled: paved footway is 501 (v6.68 patch1)",
      recs[0]["symbol"] == "501"
      and recs[0]["surface_class"] == "paved")
check("context prior flagged, dirt not",
      recs[1]["context_paved_prior"] is True
      and recs[2]["context_paved_prior"] is False)
roads = [("footway", [(0, 0), (30, 0)]),
         ("footway", [(0, 5), (20, 5)]),
         ("footway", [(0, 10), (10, 10)]),
         ("primary", [(0, 20), (100, 20)])]
plans2 = gen.analyse_road_network(
    recs, roads, [], [], "sprint", 4000)
check("plan carries surface/context fields",
      plans2[0]["surface_class"] == "paved"
      and plans2[1]["context_paved_prior"] is True
      and plans2[3]["hw"] == "primary")
c2 = rs.census_plans(plans2)
check("census over real plans (NC-3 cancelled: no paved505)",
      c2["paved505_m"] == 0 and c2["context505_m"] == 0
      and c2["tier_len"]["501|heavy"] == 100
      and c2["tier_len"]["501|light"] == 50)

# ---- omap 出口：501.3 分流＋档位足迹＋notes ----
import orienteering_map as om
import omap_export as ox
ctx = {
    "title": "item15 synthetic",
    "proj": om.Projector(49.24, -123.11),
    "lat": 49.24, "lon": -123.11,
    "scale": 4000, "style": "sprint", "interval": 2.0,
    "decl_deg": 0.0, "half_w": 200, "half_h": 200,
    "areas": [("paved", box(-60, -20, 0, 20)),
              # 达门槛散树铺装 60x10 → 501.3
              ("paved_trees", box(0, -20, 60, -10)),
              # 未达门槛窄条 60x5 → 并入 501
              ("paved_trees", box(-60, 20, 0, 25))],
    "canopy": [], "oob": [], "buildings": [],
    "roads": [], "road_levels": [],
    "road_pieces": [
        ("501", [(-100, 60), (100, 60)], False, "primary"),
        ("501", [(-100, 80), (100, 80)], False,
         "residential")],
    "waters_line": [], "barriers": [], "railways": [],
    "powerlines": [], "aerialways": [], "cliffs": [],
    "bridges": [], "points": [], "peaks": [],
    "contour_pack": {"lines": []}, "elev": None,
    "platform_edges": [], "parking_islands": [],
    "parking_detail": {}, "sea_fill": None,
    "unresolved_summary": {},
    "road_standard_note": "\n".join(lines),
}
with tempfile.TemporaryDirectory() as td:
    path, stats = ox.export_omap(
        os.path.join(td, "t.omap"), ctx)
    xml = open(path, encoding="utf-8").read()
check("omap 501.3 object for qualifying paved_trees",
      stats.get("area:paved_trees", {}).get("objects") == 1,
      )
check("omap small paved_trees merged into 501",
      stats.get("area:paved", {}).get("objects") == 1)
check("omap notes carry NC-3 declaration",
      "NC-3" in xml and "两档" in xml)
# 档位足迹：两条 501 路对象符号 id 不同（重/轻）
import xml.etree.ElementTree as ET
_NS = "{http://openorienteering.org/apps/mapper/xml/v2}"
_root = ET.fromstring(xml)
_code_of = {s.get("id"): s.get("code")
            for s in _root.iter(f"{_NS}symbol")}
_road_codes = []
for _o in _root.iter(f"{_NS}object"):
    _tags = [t.text for t in _o.iter(f"{_NS}t")]
    if "road:501" in _tags:
        _road_codes.append(_code_of.get(_o.get("symbol")))
check("omap road tier symbols 501.19 + 501.9",
      sorted(_road_codes) == ["501.19", "501.9"])

# ---- palette 接线 ----
pal = om.PALETTES["sprint"]
check("palette light unchanged, heavy present",
      pal["paved"] == pal["paved_trees"]
      == pal["road_fill"] == "#E9A877"
      and pal["paved_heavy"] == rs.PAVED_FILL_HEAVY)

n_fail = sum(1 for _n, ok in PASS if not ok)
print(f"\n{len(PASS) - n_fail}/{len(PASS)} PASS")
sys.exit(1 if n_fail else 0)
