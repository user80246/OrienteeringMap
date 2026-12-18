# -*- coding: utf-8 -*-
"""v6.66 GPT 对齐轮回归（合成用例，无渲染）。

覆盖 GPT 8 裁定对齐清单：406 候选 only、provisional_405
独立账、证据细账（center_valid/象限/年代/90% 警戒）、
交付门五账唯一 ID 并集、NC-3 三级普查（不翻分类）、
草坪界黑线策略＋最小可辨识性、501 两档配置分离/
面积≠交通/505 恒 30%、封闭院落只审计、错误分类审计、
无损证明哈希。运行：
python regression/test_gpt_alignment_v666.py
"""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))

from shapely.geometry import box

import ground_identity as gi
import road_standard as rs

PASS = []


def check(name, cond):
    PASS.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name)


FRAME = box(-500, -500, 500, 500)

# ---- 1. 406 候选 only ----
areas = [("green_ground", box(0, 0, 40, 40)),
         ("veg_slow", box(0, 0, 40, 40)),
         ("green_ground", box(100, 0, 140, 40))]
a2, _c, st = gi.local_fallback_grading(areas, [], FRAME, 4000)
check("406 candidate drawn pending, not confirmed veg_slow",
      a2[0][0] == "veg_pending"
      and st["candidate_406_faces"] == 1
      and st["candidate_406_m2"] == 1600.0
      and "not" in st["candidate_406_trace"]["evidence"])
# 候选不计产出绿级：gate 产出绿只认 veg_slow 本体面
m_cand = gi.gate_metrics(
    a2, [], [], None, FRAME,
    expected_green_u=box(0, 0, 140, 40),
    evidence={"grading_status": "absent",
              "fallback_applied": True,
              "fallback_stats": st})
check("candidate 406 in veg-pending account, not produced",
      m_cand["candidate_406_faces"] == 1
      and m_cand["accounts"]["vegetation_pending"]
      ["candidate_406_faces"] == 1
      and m_cand["pending_share"] > 0)

# ---- 2. provisional_405 独立账＋默认路径分类 ----
check("default fill paths: venue/townhouse produce 401",
      gi.DEFAULT_FILL_PATHS[
          "venue_container_difference_fill"]["produces"]
      == "401"
      and gi.DEFAULT_FILL_PATHS[
          "townhouse_apartment_open_base"]["produces"]
      == "401"
      and gi.DEFAULT_FILL_PATHS[
          "container_405_without_woodland"]
      ["provisional_405"] is True)
m405 = gi.gate_metrics(
    [("forest", box(-500, -500, 0, 500)),      # 无林地身份
     ("forest", box(0, -500, 250, 500)),       # 有绿面重叠
     ("veg_slow", box(0, -500, 250, 500)),
     ("open", box(250, -500, 500, 500))],
    [], [], None, FRAME,
    evidence={"grading_status": "present",
              "fallback_applied": False,
              "default_fills": {
                  "venue_container_difference_fill":
                      {"faces": 3}}})
check("provisional vs confirmed 405 separate accounts",
      abs(m405["provisional_405_share"] - 0.5) < 1e-9
      and abs(m405["confirmed_405_share"] - 0.25) < 1e-9
      and abs(m405["provisional_405_ratio"]
              - 0.5 / 0.75) < 1e-3
      and m405["default405_share"]
      == m405["provisional_405_share"])
g405 = gi.delivery_gate(m405)
check("provisional ratio trial warning, not new failure",
      any("provisional_405_ratio" in w
          for w in g405["warnings"])
      and "试运行" in g405["threshold_status"])

# ---- 3. 证据细账 ----
det = gi.evidence_coverage_detail(
    box(340, -500, 500, 500), FRAME,
    vintage="2022 (test)", source="synthetic strip")
check("evidence detail: centre invalid, quadrant min 0",
      det["center_valid"] is False
      and det["quadrant_min_share"] == 0.0
      and det["spatial_representativeness"] == "poor"
      and det["warning_90"] is True
      and det["status"] == "absent")
det2 = gi.evidence_coverage_detail(FRAME, FRAME)
check("evidence detail: full cover, age unknown announced",
      det2["center_valid"] is True
      and det2["quadrant_min_share"] == 1.0
      and det2["warning_90"] is False
      and det2["evidence_age"]["vintage"] == "unknown"
      and det2["evidence_age"]["announced"] is True)
check("90% warning line between 50 start and 95 present",
      gi.EVIDENCE_ABSENT_SHARE == 0.50
      and gi.EVIDENCE_OVERALL_WARNING_SHARE == 0.90
      and gi.EVIDENCE_DEGRADED_SHARE == 0.95
      and gi.evidence_status(0.92) == "degraded")

# ---- 4. 交付门五账 ----
acc = m405["accounts"]
check("five accounts present with zh labels",
      [acc[k]["label_zh"] for k in (
          "ground_identity", "vegetation_pending",
          "classification_pending", "evidence_degradation",
          "rendering_residue")]
      == ["地面身份", "植被待勘", "分类待勘",
          "证据降级", "渲染残留"])
all_ids = [oid for v in acc.values()
           for oid in v["object_ids"]]
check("unique object ID union no double count",
      m405["accounts_union"]["object_count"]
      == len(set(all_ids))
      and m405["accounts_union"]["area_share"] is not None
      and m405["accounts_union"]["area_share"] <= 1.0)
check("veg_pending counted in unresolved + listed separately",
      m_cand["unresolved_share"] >= m_cand["pending_share"]
      and acc["vegetation_pending"]["share"]
      == m405["pending_share"])
check("thresholds labelled trial everywhere shown",
      "试运行" in m405["threshold_status"]
      and m405["stratified_output_ratios"]
      ["output_ratio_anomaly_line"] == 0.30
      and "试运行" in m405["spatial_concentration"]
      ["threshold_status"])
check("existing gate fields preserved (record 39 compat)",
      all(k in m405 for k in (
          "unidentified_share", "unresolved_share",
          "veg_produced_ratio", "lawn_produced_ratio",
          "default405_share", "pending_share",
          "thresholds", "fusion", "evidence")))
m_conc = gi.gate_metrics(
    [("veg_pending", box(0, 0, 500, 500)),
     ("open", box(-500, -500, 500, 0)),
     ("open", box(-500, 0, 0, 500))],
    [], [], None, FRAME,
    evidence={"grading_status": "present"})
check("spatial concentration: pending in one quadrant",
      m_conc["spatial_concentration"]["unresolved"]
      ["max_quadrant_share"] == 1.0)
check("stratified ratios per quadrant",
      m_cand["stratified_output_ratios"]
      ["vegetation_by_quadrant"] is not None)

# ---- 5. NC-3 三级普查（不翻分类）----
plans = [
    {"symbol": "505", "hw": "footway",
     "surface_class": "paved", "pieces": [[(0, 0), (30, 0)]]},
    {"symbol": "505", "hw": "footway",
     "surface_class": "unknown",
     "context_paved_prior": True,
     "pieces": [[(0, 0), (20, 0)]]},
    {"symbol": "505", "hw": "path",
     "surface_class": "unknown",
     "pieces": [[(0, 0), (10, 0)]]},
    {"symbol": "505", "hw": "path",
     "surface_class": "unpaved",
     "pieces": [[(0, 0), (5, 0)]]},
]
c = rs.census_plans(plans)
check("NC-3 three-tier census direct/inferred/no-evidence",
      c["nc3_tiers"]["direct_surface"]["m"] == 30
      and c["nc3_tiers"]["inferred"]["m"] == 20
      and c["nc3_tiers"]["no_evidence"]["m"] == 10
      and c["nc3_tiers"]["unpaved_evidence"]["m"] == 5)
check("NC-3 declaration mentions three tiers",
      "三级" in rs.declaration_lines(c)[1]
      and "直接 surface" in rs.declaration_lines(c)[1])

# ---- 6. 草坪界黑线 ----
check("lawn boundary omitted by default",
      gi.boundary_edge_policy("park", "open")
      ["draw_black"] is False
      and gi.boundary_edge_policy("open", "paved")
      ["draw_black"] is False)
check("olive/building/water/relief boundaries retained",
      all(gi.boundary_edge_policy(k, "park")["draw_black"]
          for k in ("garden", "residential", "building",
                    "water", "cliff")))
check("real edging single 501.1, no double-draw",
      gi.boundary_edge_policy("park", "paved",
                              real_edging=True)
      == {"draw_black": True, "symbol": "501.1",
          "reason": gi.boundary_edge_policy(
              "park", "paved", real_edging=True)["reason"]})
import orienteering_map as om
rec = gi.lawn_boundary_recognisable(om.PALETTES["sprint"])
check("minimum recognisability of lawn colour-block edge",
      rec["recognisable"] is True
      and rec["forest405"] >= 40 and rec["paved501"] >= 40)

# ---- 7. 501 两档配置分离 ----
check("area != traffic: huge parking stays light",
      rs.paved_area_tier(area_m2=10 ** 7) == "light"
      and rs.traffic_tier(None) == "light")
check("505 stays 30% even on heavy highway class",
      rs.band_fill("505", "motorway") == rs.PAVED_FILL_LIGHT
      and rs.census_plans(
          [{"symbol": "505", "hw": "motorway",
            "pieces": [[(0, 0), (10, 0)]]}])
      ["tier_len"] == {("505", "light"): 10.0})
with tempfile.TemporaryDirectory() as td:
    cfgp = os.path.join(td, "road-tier.json")
    with open(cfgp, "w") as f:
        json.dump({"heavy_highways": ["residential"]}, f)
    cfg = rs.load_tier_config(cfgp)
    check("region config overrides criterion table",
          rs.traffic_tier("residential", cfg) == "heavy"
          and rs.traffic_tier("primary", cfg) == "light"
          and "region config" in cfg["source"])
    check("missing region config falls back announced",
          "missing" in rs.load_tier_config(
              os.path.join(td, "nope.json"))["source"])
qe_cfg = rs.load_tier_config(os.path.join(
    os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))),
    "config", "qe", "road-tier.json"))
check("bundled QE region config = framework values",
      rs.traffic_tier("primary", qe_cfg) == "heavy"
      and qe_cfg["symbol_505_fill_tier"] == "light")

# ---- 8. 封闭院落只审计（四断言的机器侧）----
court = [("open", box(0, 0, 40, 40))]
walls = box(-5, -5, 45, 45).difference(box(0, 0, 40, 40))
cands, cst = gi.enclosed_garden_candidates(
    court, walls, road_u=box(0, 18, 40, 22))
check("courtyard with through-route not candidate "
      "(no cutting through-routes)",
      cst["faces"] == 0)
cands2, cst2 = gi.enclosed_garden_candidates(court, walls)
check("enclosed courtyard audit-only, kind unchanged",
      cst2["faces"] == 1 and court[0][0] == "open")

# ---- 9. 错误分类审计 ----
ma = gi.misclassification_audit(
    [("open", box(0, 0, 100, 100)),
     ("paved", box(50, 0, 150, 100)),
     ("garden", box(200, 0, 300, 100))],
    [], box(200, 40, 300, 60), FRAME,
    provisional_ids=[], forest_ids=[])
check("misclassification audit counts coloured-but-wrong",
      ma["lawn_over_paved_m2"] == 5000.0
      and ma["olive_over_road_m2"] == 2000.0
      and ma["untagged_405_faces"] == 0
      and ma["method"] and ma["evidence"])

# ---- 10. 无损证明 ----
lp1 = gi.lossless_proof(areas, [])
lp2 = gi.lossless_proof(list(reversed(areas)), [])
lp3 = gi.lossless_proof(
    [("veg_slow", box(0, 0, 40, 40))], [])
check("lossless proof hashes stable + identity-sensitive",
      lp1["geometry_hash"] == lp2["geometry_hash"]
      and lp1["identity_hash"] == lp2["identity_hash"]
      and lp1["geometry_hash"] != lp3["geometry_hash"]
      and lp1["object_total"] == 3
      and lp1["object_counts"]["green_ground"] == 2)

n_fail = sum(1 for _n, ok in PASS if not ok)
print(f"== {len(PASS) - n_fail}/{len(PASS)} PASS ==")
sys.exit(1 if n_fail else 0)
