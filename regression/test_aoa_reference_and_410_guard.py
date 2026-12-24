# -*- coding: utf-8 -*-
"""2026-12-23 评审阻断回归：AOA 参照 fail-closed +
410 双链 c3 守卫（合成数据，不跑全图）。

守五条：
1. frame 参照缺失/为空/生成失败/样本不足/开关非法
   -> AOA_REFERENCE_INVALID 全批 veg_pending＋具名账，
   禁止回退候选 cells 自参照；
2. legacy 明确子集参照可判级且 stats 明记模式/来源；
   frame 有效参照可判级且参照 cell/样本两数分列；
3. grading_chain 份额 410 须 share_c3>=0.10 佐证：
   有佐证保留 10、无佐证/NaN 封顶 8、缓坡真 410
   保留、陡坡无 c3 假 410 封顶；
4. 无 c3 数据走高度带等效换算且 caliber 明记同源；
   换算锚点与 lidar_lowband 逐字相等；
5. 文献门封顶后后续不升 410：终局平滑 veg_fight
   不扩张、崖下密灌合成跳过 lit_capped_410 标记面。

运行：python regression/test_aoa_reference_and_410_guard.py
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np
from shapely.geometry import box

import grading_chain as gc
import lidar_lowband as lb
import literature_gate as lg


def check(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name, extra)
    assert cond, name


def cell(i, low, rough=0.1, slope=5.0, canopy=0.8,
         pdens=20.0, occ=0.1, area=729.0):
    return {"id": str(i), "area_m2": area,
            "canopy_occupancy": canopy,
            "understory_occupancy": low,
            "ground_occupancy": 1 - low,
            "low_veg_density_085_120": low,
            "slope_deg": slope, "roughness_m": rough,
            "point_density": pdens, "occlusion_risk": occ,
            "visibility": "unknown", "identity": "forest",
            "_x": (i % 10) * 100.0, "_y": (i // 10) * 100.0,
            "_coverage": 1.0, "_cells": 729}


def ref_cells(n=40):
    # 全帧参照替身：低带密度/粗糙度有分布、跨多个
    # 100 m 空间块（AOA 空间块 CV 需 >=3 块）
    # 特征须逐个不同：重复特征跨块会使空间块 CV
    # DI 归零、阈值塌到 0（合成替身的假象，非守卫
    # 行为），故低带密度单调铺开、粗糙度错位分布。
    return [cell(1000 + i, 0.02 + 0.02 * i,
                 rough=0.03 + 0.01 * ((i * 3) % 17))
            for i in range(n)]


def main():
    os.environ.pop("ORIMAP_AOA_REFERENCE", None)
    cells = [cell(i, low)
             for i, low in enumerate([0.02, 0.5, 0.7])]

    # ---- 1. frame 参照无效：全批 pending、具名账 ----
    for name, kwargs in [
            ("frame missing reference", {}),
            ("frame empty reference",
             {"reference_cells": []}),
            ("frame generation failed",
             {"reference_cells": ref_cells(),
              "reference_error": "RuntimeError: boom"
                                 "（已生成 12 个整批作废）"}),
            ("frame samples insufficient",
             {"reference_cells": [cell(2000 + i, 0.3,
                                       pdens=1.0)
                                  for i in range(10)]}),
            ("unknown mode",
             {"reference_cells": ref_cells(),
              "reference_mode": "banana"}),
            ("degenerate reference",
             {"reference_cells": [cell(3000 + i, 0.3,
                                       rough=0.1)
                                  for i in range(10)]})]:
        out, stats = lg.grade_cells(cells, **kwargs)
        check(name + " -> invalid pending",
              stats["aoa_reference_status"]
              == "AOA_REFERENCE_INVALID"
              and all(o["kind"] == "veg_pending"
                      and o["pending"]
                      and o["reject_reasons"]
                      == ["AOA_REFERENCE_INVALID"]
                      and o["speed_ratio"] is None
                      for o in out),
              stats.get("aoa_reference_reason"))
        check(name + " -> area accounted",
              stats["pending_reject_m2"] == 3 * 729.0
              and stats["reject_reason_m2"]
              ["AOA_REFERENCE_INVALID"] == 3 * 729.0
              and stats["aoa_reference_mode"] in
              ("frame", "banana"))

    # 环境开关非法同样 fail-closed（不静默回默认）
    os.environ["ORIMAP_AOA_REFERENCE"] = "banana"
    try:
        out, stats = lg.grade_cells(
            cells, reference_cells=ref_cells())
    finally:
        os.environ.pop("ORIMAP_AOA_REFERENCE", None)
    check("env unknown -> invalid",
          stats["aoa_reference_status"]
          == "AOA_REFERENCE_INVALID"
          and stats["aoa_reference_env"] == "banana")

    # ---- 2. legacy / frame 有效参照 ----
    out, stats = lg.grade_cells(cells,
                                reference_mode="legacy")
    check("legacy grades on candidate subset",
          stats["aoa_reference_status"] == "OK"
          and stats["aoa_reference_mode"] == "legacy"
          and stats["aoa_reference_source"]
          == "candidate_cells_subset_legacy"
          and out[0]["kind"] == "forest_provisional",
          (stats["aoa_reference_source"],
           stats["reference_samples"]))
    out, stats = lg.grade_cells(
        cells, reference_cells=ref_cells(),
        reference_mode="legacy")
    check("legacy ignores frame cells, counted",
          stats["reference_cells_ignored"] == 40
          and stats["reference_cells"] == len(cells))

    os.environ["ORIMAP_AOA_REFERENCE"] = "legacy"
    try:
        _o, stats = lg.grade_cells(cells)
    finally:
        os.environ.pop("ORIMAP_AOA_REFERENCE", None)
    check("env legacy visible in stats",
          stats["aoa_reference_mode"] == "legacy"
          and stats["aoa_reference_env"] == "legacy")

    out, stats = lg.grade_cells(cells,
                                reference_cells=ref_cells())
    check("frame default grades with full-frame ref",
          stats["aoa_reference_status"] == "OK"
          and stats["aoa_reference_mode"] == "frame"
          and stats["reference_cells"] == 40
          and 3 <= stats["reference_samples"] <= 40
          and out[0]["kind"] == "forest_provisional",
          (stats["reference_cells"],
           stats["reference_samples"],
           stats["aoa_threshold"],
           stats["aoa_threshold_base"],
           stats["aoa_method"]))
    check("aoa base x factor = threshold",
          abs(stats["aoa_threshold_base"] * 1.6
              - stats["aoa_threshold"]) < 0.001)

    # ---- 3. 410 c3 守卫（合成格）----
    # 场景列：缓坡真 410（sL1 高＋c3 高）、陡坡假
    # 410（sL1 高＋c3 低）、c3 缺失 NaN、普通 408、
    # 恰在佐证门 0.10。
    sL1 = np.array([0.55, 0.55, 0.55, 0.20, 0.40])
    share_c3 = np.array([0.25, 0.02, np.nan, 0.30, 0.10])
    code, down = gc.code_from_share(sL1, share_c3)
    check("gentle-slope true 410 retained",
          code[0] == 10 and not down[0])
    check("steep-slope no-c3 410 capped to 408",
          code[1] == 8 and down[1])
    check("NaN share_c3 capped (no evidence)",
          code[2] == 8 and down[2])
    check("408 unchanged", code[3] == 8 and not down[3])
    check("share_c3 == 0.10 corroborates",
          code[4] == 10 and not down[4])
    # 降级记账口径：格数 = m²（1 m 格）
    check("downgraded cells counted",
          int(down.sum()) == 2)

    # ---- 4. 无 c3 数据：高度带等效换算＋明记 ----
    share, caliber = gc.share_c3eq(
        None, np.array([128.1, 39.4]), np.array([1000.0,
                                                 1000.0]))
    check("no-c3 caliber named",
          caliber == "height_band_c3eq_no_c3_data")
    check("hb anchors convert",
          abs(share[0] - 0.100) < 1e-9
          and abs(share[1] - 0.020) < 1e-9, share)
    share, caliber = gc.share_c3eq(
        np.array([25.0, 0.0]), np.array([55.0, 55.0]),
        np.array([100.0, 0.0]))
    check("c3 share direct, tot=0 no evidence",
          caliber == "c3" and share[0] == 0.25
          and share[1] == 0.0)
    check("anchors mirror lidar_lowband",
          gc.HB_TO_C3_ANCHORS == lb.HB_TO_C3_ANCHORS)
    check("0.10 mirrors GATE410_C3_HI",
          gc.C3_410_MIN_SHARE == lb.GATE410_C3_HI == 0.10)

    # ---- 5. 封顶后后续不升 410 ----
    # 终局平滑：veg_fight 环抱 veg_walk 岛，平滑场
    # 若把岛收缩即 fight 扩张——守卫须整组回退。
    fight = [("veg_fight", box(0, 0, 108, 40)),
             ("veg_fight", box(0, 68, 108, 108)),
             ("veg_fight", box(0, 40, 40, 68)),
             ("veg_fight", box(68, 40, 108, 68))]
    areas = fight + [("veg_walk", box(40, 40, 68, 68))]
    fight_old = sum(p.area for _k, p in fight)
    out_a, _can, st = lb.smooth_veg_partition(areas, [])
    fight_new = sum(p.area for k, p in out_a
                    if k == "veg_fight")
    check("smooth never grows veg_fight",
          fight_new <= fight_old + 1.0,
          (fight_old, fight_new,
           st["veg_fight_growth_blocked_components"],
           st["veg_fight_growth_blocked_m2"]))

    # 崖下密灌合成：未标记面可升（独立 c3 密灌
    # 证据），lit_capped_410 标记面跳过。
    dom = [box(0, 0, 20, 20)]
    rec_ok = [{"kind": "veg_walk", "poly": box(0, 0, 20, 20),
               "evidence": ""}]
    _add, st_ok = lb.apply_cliff_foot_floor(
        rec_ok, dom, dense_polys=dom)
    check("dense synthesis raises unmarked 408",
          rec_ok[0]["kind"] == "veg_fight"
          and st_ok.get("dense410") == 1)
    rec_cap = [{"kind": "veg_walk",
                "poly": box(0, 0, 20, 20),
                "evidence": "", "lit_capped_410": True}]
    _add, st_cap = lb.apply_cliff_foot_floor(
        rec_cap, dom, dense_polys=dom)
    check("lit-capped 408 not raised to 410",
          rec_cap[0]["kind"] == "veg_walk"
          and st_cap.get("lit_capped_410_skipped") == 1)

    # ---- 6. infer_exposed_grades 集成（合成格）----
    # frame_poly 缺失 -> AOA_REFERENCE_INVALID：候选面
    # pending、无采样面不借邻面 veg_walk 升格；同一
    # 输入 legacy 可判级、frame 给全帧参照可判级
    # （同输入 A/B 两路都通、账上模式可见）。
    n1 = 216
    _yy, _xx = np.mgrid[0:n1, 0:n1]
    grid = lb.LowBandGrid(
        49.24, -123.11, 73000.0, 111320.0, 1.0, 0.0,
        # 带内计数随位置变化：全帧参照样本须有特征
        # 分布（全同特征是退化参照，另有具名用例）
        band=2.0 + (_xx % 9) + (_yy % 5),
        tot=np.full((n1, n1), 20.0),
        gnd=np.full((n1, n1), 10.0),
        band_c3=np.full((n1, n1), 2.0),
        maxh3=np.full((72, 72), 10.0),
        dtm3=np.zeros((72, 72)),
        g_half=108.0, d_half=108.0, d_step=3.0,
        has_c3=True, source_note="synthetic")
    areas = [("forest_unknown", box(-54, -54, 0, 0)),
             ("forest_unknown", box(200, 200, 254, 254)),
             ("veg_walk", box(160, 200, 214, 254))]
    out_a, st, _polys = lb.infer_exposed_grades(
        list(areas), grid, frame_poly=None)
    check("infer frame_poly missing -> invalid pending",
          st["aoa_reference_status"]
          == "AOA_REFERENCE_INVALID"
          and st["aoa_reference_mode"] == "frame"
          and st["area_graded_m2"] == 0.0
          and st["area_pending_m2"] > 0.0,
          (st["aoa_reference_status"],
           st["area_pending_m2"],
           st.get("aoa_invalid_neighbor_fallback_disabled")))
    check("infer invalid: no neighbour borrowing",
          st.get("aoa_invalid_neighbor_fallback_disabled", 0)
          >= 1
          and not any(k == "veg_walk" and p.bounds[0] >= 200
                      for k, p in out_a))

    frame = box(-108, -108, 108, 108)
    _o, st_f, _p = lb.infer_exposed_grades(
        list(areas[:1]), grid, frame_poly=frame)
    check("infer frame reference grades",
          st_f["aoa_reference_status"] == "OK"
          and st_f["literature_gate"]
          ["reference_frame_cells"] > 0
          and st_f["literature_gate"]
          ["aoa_reference_mode"] == "frame",
          (st_f["literature_gate"]["reference_frame_cells"],
           st_f["literature_gate"]["reference_samples"]))
    os.environ["ORIMAP_AOA_REFERENCE"] = "legacy"
    try:
        _o, st_l, _p = lb.infer_exposed_grades(
            list(areas[:1]), grid, frame_poly=None)
    finally:
        os.environ.pop("ORIMAP_AOA_REFERENCE", None)
    check("infer legacy grades without frame",
          st_l["aoa_reference_status"] == "OK"
          and st_l["aoa_reference_mode"] == "legacy"
          and st_l["literature_gate"]
          ["reference_frame_cells"] == 0)

    # infer 封顶几何通道：grid 属性必被覆写（可空表）
    check("infer stashes capped polys on grid",
          isinstance(getattr(grid, "_lit_capped_410_polys",
                             None), list))
    # cliff_all 按封顶几何重叠打标：封顶面不升、
    # 未封顶面照升（monkeypatch 崖脚面生成，合成）
    class _FakeGrid:
        _cf_core_dense = [box(0, 0, 20, 20)]
        _cf_complex = None
        _lit_capped_410_polys = [box(0, 0, 20, 20)]
    _orig_faces = lb.cliff_foot_floor_faces
    lb.cliff_foot_floor_faces = lambda g: [box(0, 0, 20, 20)]
    try:
        _areas_out, _st_all = lb.apply_cliff_foot_floor_all(
            [], [("veg_walk", box(0, 0, 20, 20))], {},
            _FakeGrid())
        _areas_out2, _st_all2 = \
            lb.apply_cliff_foot_floor_all(
                [], [("veg_walk", box(30, 30, 50, 50))], {},
                _FakeGrid())
    finally:
        lb.cliff_foot_floor_faces = _orig_faces
    check("cliff_all capped face stays 408",
          _areas_out[0][0] == "veg_walk"
          and _st_all.get("lit_capped_410_faces_marked") == 1
          and _st_all.get("lit_capped_410_skipped") == 1,
          _st_all)
    check("cliff_all uncapped outside dom unchanged",
          _areas_out2[0][0] == "veg_walk"
          and _st_all2.get("lit_capped_410_faces_marked", 0)
          == 0)

    print("PASS test_aoa_reference_and_410_guard")


if __name__ == "__main__":
    main()
