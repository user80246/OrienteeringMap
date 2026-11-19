# -*- coding: utf-8 -*-
"""
制图综合与可信度建模（generalisation）—— v6.19 新增的独立阶段。

引擎架构（v6.19 定版，见 README）：
    取数（OSM / HRDEM）→ 综合与质检（本模块 + map_qc）→ 渲染

背景（2026-11-10 McCartney Creek 同地点对比，用户评审定为 P0）：
旧管线「数据有什么就画什么」——HRDEM 林冠覆盖率被直接当成
可通行性：覆盖率 ≥85% 一律 410。BC 针叶林覆盖率天然 ≥85%，
于是整片北林区塌成单一深绿（实测绿色像素 98%、几乎全 410），
丢失全部可跑性信息。用户定调的四层分离：

    土地覆盖类型 / 植被密度 / 实际可通行性 / 数据可信度

必须分开建模；**没有通行性证据的森林不得推定绿色等级**，
默认白色 405；覆盖率只是密度证据之一。本模块即该规则的
实现：林冠推断定级设保守上限、410 必须有佐证、每个植被面
带 confidence 与 evidence、薄证据地物进核勘清单（-survey）。

可信度口径：本系统没有任何实地核勘数据，故最高只给
medium（OSM 显式标注）；遥感推断一律 low。
"""

import json
import math
import re
import time
from pathlib import Path

import numpy as np
import shapely
from shapely.geometry import (LineString, Point, Polygon,
                               box as _shp_box)
from shapely.ops import unary_union

# 植被类别 → ISOM 代码（405 白 / 406 慢行 / 407 灌木慢行 /
# 408 难行 / 409 灌木难行 / 410 不可通行）
VEG_ISOM = {"forest": 405, "veg_slow": 406, "under_slow": 407,
            "veg_walk": 408, "under_fight": 409, "veg_fight": 410}
VEG_CN = {"forest": "林地 405（易跑）", "veg_slow": "植被 406（慢行）",
          "under_slow": "灌木 407（慢行）",
          "veg_walk": "植被 408（难行）",
          "under_fight": "灌木 409（难行）",
          "veg_fight": "植被 410（不可通行）"}

# 能为林冠 410 候选作佐证的 OSM 证据键（classify_area_evidence 产出）：
# 灌木+dense、林地 density=dense —— 都是绘图者显式标的密林类标签。
CORROBORATION_KEYS = {"osm_scrub_dense", "osm_density_dense"}

# 林冠 410 规则推定的门槛（写死，README 同步）：分级格覆盖率
# ≥97%（fetch_canopy 的 3 级候选）、连片面积 ≥2 公顷、且无任何
# 道路/小径穿过。三条全满足才许推定 410，且仍标低可信、进
# 核勘清单优先核实。
RULE410_MIN_AREA = 20000.0        # m²

# 核勘清单逐项列出的林冠面面积下限；更小的碎面只汇总计数。
SURVEY_MIN_FACE_AREA = 1000.0     # m²

# 林地图式建成区画法（forest_builtup）的判定阈值（写死）：
BUILTUP_CELL = 100.0              # 建筑密度统计格（米）
BUILTUP_MIN_BUILDINGS = 8         # 格内 ≥8 栋 → 推定建成区
BUILTUP_BUFFER = 15.0             # 推定面外扩（米，粘合相邻格）
BUILTUP_KEEP_AREA = 400.0         # ≥400 m² 的建筑保留（学校等大地物）


def grade_canopy_faces(canopy_faces, areas, area_meta, line_coords):
    """给林冠推断面定级（保守口径），返回植被记录列表。

    canopy_faces：fetch_canopy 的 [(候选类别, 面, meta)]，meta
    含 mean_frac（面内平均覆盖率）、mean_shrub（灌木层占比）、
    mean_height（平均冠高）与 cell_grade（分级格代码 1–6）。
    候选类别由 v6.22 三场结构定级表给出（覆盖率 C / 灌木 S /
    冠高 H，详见 fetch_canopy docstring）。

    定级规则（v6.19 定版，v6.22 沿用）：
    - 405/406/407/408/409 候选照候选定级（遥感结构是密度/结构
      证据，定级到 409 为止）；
    - 410 候选必须有佐证，二选一：
      (a) 与 OSM 显式密林标签面（灌木+dense / 林地 density=
          dense）重叠 ≥ max(100 m², 本面 5%)；
      (b) 规则推定：覆盖率 ≥97%（3 级候选）且面积 ≥2 ha 且
          无任何道路/小径穿过。
      两者皆无 → 降为 408（保守上限），理由记入 evidence。
    - 全部林冠面 confidence = low（遥感推断、无实地证据）。
    """
    corr_parts = []
    for (kind, poly), meta in zip(areas, area_meta):
        if meta and meta.get("key") in CORROBORATION_KEYS:
            corr_parts.append(poly)
    corr_union = unary_union(corr_parts) if corr_parts else None
    lines_union = None
    if line_coords:
        try:
            lines_union = unary_union(
                [LineString(c) for c in line_coords if len(c) >= 2])
        except Exception:
            lines_union = None
    records = []
    for cand_kind, poly, meta in canopy_faces:
        frac = float((meta or {}).get("mean_frac", 0.0))
        shrub = float((meta or {}).get("mean_shrub", 0.0))
        height = float((meta or {}).get("mean_height", 0.0))
        wet = float((meta or {}).get("mean_wet", 0.0))
        cell = int((meta or {}).get("cell_grade", 0))
        area = float(poly.area)
        kind = cand_kind
        priority = "普通"
        ev = (f"HRDEM 林冠结构推断（面内平均：覆盖率 {frac:.0%}、"
              f"灌木层 {shrub:.0%}、冠高 {height:.0f} m、"
              f"相对地势 {wet:+.0f} m；"
              f"遥感密度/结构证据，无实地通行性证据）")
        if cand_kind == "veg_fight":
            corr_area = 0.0
            if corr_union is not None:
                try:
                    corr_area = float(poly.intersection(corr_union).area)
                except Exception:
                    corr_area = 0.0
            crossed = False
            if lines_union is not None:
                try:
                    crossed = bool(lines_union.intersects(poly))
                except Exception:
                    crossed = False
            if corr_area >= max(100.0, 0.05 * area):
                ev += "；410 佐证：与 OSM 显式密林标签面重叠 " \
                      f"{corr_area:.0f} m²"
            elif cell >= 3 and area >= RULE410_MIN_AREA and not crossed:
                ev += ("；410 规则推定：覆盖率 ≥97% 且连片 "
                       f"{area / 10000:.1f} ha 且无道路/小径穿过")
                priority = "高"
            else:
                kind = "veg_walk"
                ev += "；410 候选缺佐证，按保守上限降为 408"
        records.append({
            "kind": kind, "poly": poly, "source": "canopy",
            "confidence": "low", "evidence": ev,
            "area": area, "mean_frac": frac, "mean_shrub": shrub,
            "mean_height": height, "mean_wet": wet,
            "priority": priority,
        })
    return records


def osm_veg_records(areas, area_meta):
    """OSM 植被面的记录（定级来自 classify_area，证据来自
    classify_area_evidence）。无证据的林地在 classify 阶段已
    按默认 405 处理，evidence 里写明是默认而非实测。"""
    records = []
    for (kind, poly), meta in zip(areas, area_meta):
        if kind not in VEG_ISOM:
            continue
        meta = meta or {}
        records.append({
            "kind": kind, "poly": poly, "source": "osm",
            "confidence": meta.get("confidence", "medium"),
            "evidence": meta.get("evidence", "OSM 测绘"),
            "key": meta.get("key"),
            "area": float(poly.area), "mean_frac": None,
            "priority": "普通",
        })
    return records


def forest_builtup(areas, area_meta, buildings, feature_pts):
    """林地图式（1:10000）的建成区画法（v6.19）。

    历史问题（v6.19）：居民区在 OSM 里逐栋有建筑，1:10000
    林地图照短距离画法逐栋上图 → 满图黑点、不可读
    （McCartney 对照实测），当时口径为建成区只画底色 +
    主路网、抑制逐栋建筑。

    **现行口径（Lijian 2026-11-16 22:31 定）：林地框里的
    住宅也逐栋画**——抑制取消：建成区内建筑一律逐栋上图，
    「建筑角」候选特征点保留（图上真有这栋建筑）。建成区
    范围判定与推定面不变：推定面仍以 paved 类别追加进
    areas（建成区底色），并进核勘清单（低可信）。

    返回 (areas, area_meta, buildings, feature_pts,
          derived_faces, inside_count)——inside_count 为落在
    建成区内、已逐栋绘制的建筑数（台账用）。
    """
    paved_parts = [p for k, p in areas
                   if k in ("paved", "residential", "campus")]
    seed = unary_union(paved_parts) if paved_parts else None
    derived = None
    if buildings:
        counts = {}
        for b in buildings:
            c = b.centroid
            key = (math.floor(c.x / BUILTUP_CELL),
                   math.floor(c.y / BUILTUP_CELL))
            counts[key] = counts.get(key, 0) + 1
        hot = [(i, j) for (i, j), n in counts.items()
               if n >= BUILTUP_MIN_BUILDINGS]
        if hot:
            try:
                derived = unary_union([
                    _shp_box(i * BUILTUP_CELL, j * BUILTUP_CELL,
                             (i + 1) * BUILTUP_CELL,
                             (j + 1) * BUILTUP_CELL)
                    for i, j in hot]).buffer(BUILTUP_BUFFER)
                if not derived.is_valid:
                    derived = derived.buffer(0)
            except Exception:
                derived = None
    parts = [g for g in (seed, derived) if g is not None
             and not g.is_empty]
    if not parts:
        return areas, area_meta, buildings, feature_pts, [], 0
    builtup = unary_union(parts)
    kept, inside_count = [], 0
    for b in buildings:
        try:
            if builtup.contains(b.centroid):
                inside_count += 1
        except Exception:
            pass
        kept.append(b)
    new_pts = list(feature_pts)
    derived_faces = []
    if derived is not None and not derived.is_empty:
        subs = list(derived.geoms) if hasattr(derived, "geoms") \
            and derived.geom_type == "MultiPolygon" else [derived]
        for sp in subs:
            if sp.is_empty or sp.area < 500:
                continue
            areas = areas + [("paved", sp)]
            area_meta = area_meta + [{
                "evidence": "建筑密度推断建成区（100 m 格 ≥8 栋）",
                "confidence": "low", "key": "derived_builtup"}]
            derived_faces.append(sp)
    return areas, area_meta, kept, new_pts, derived_faces, inside_count


def public_road_lines(roads, road_meta):
    """公共通行线（紫区穿行规则用）：roads 与 road_meta 平行
    （organize 输出，投影米坐标）。access=private/no 的排除，
    其余带 highway 的道路/小径线都算公共通行证据（cutline
    是林间痕迹、不算通行路，排除）。"""
    from shapely.geometry import LineString as _LS
    out = []
    for (hw, coords), meta in zip(roads, road_meta):
        if not hw or hw == "cutline":
            continue
        if (meta or {}).get("access") in ("private", "no"):
            continue
        try:
            if coords and len(coords) >= 2:
                out.append(_LS(coords))
        except Exception:
            continue
    return out


def through_crossing_len(face, road_lines):
    """公共线穿过面内部的总长（米）：面内缩 2 m 后求交——
    沿边贴行的路不算穿行；面小到内缩为空时返回 0（保守：
    不取消）。Lijian 2026-11-16 规则：建筑群内部有路穿行
    的住宅面不画禁入紫。"""
    try:
        inner = face.buffer(-2.0)
        if inner is None or inner.is_empty:
            return 0.0
        ib = inner.bounds
        total = 0.0
        for ln in road_lines:
            lb = ln.bounds
            if lb[2] < ib[0] or lb[0] > ib[2] \
                    or lb[3] < ib[1] or lb[1] > ib[3]:
                continue
            try:
                total += inner.intersection(ln).length
            except Exception:
                continue
        return total
    except Exception:
        return 0.0


def infer_sprint_residential(areas, area_meta, buildings,
                             road_lines=None):
    """短距离式样的住宅地补面（v6.33，Grousewoods 盲考）。

    OSM 的 landuse=residential 覆盖常年不足（Grousewoods 框
    实测仅 3.9%），未被盖住的地块会被林冠刷成可跑绿——私有
    住宅地读成林地。短距离口径：建筑密度推定住宅面（与
    forest_builtup 同参数：100 m 格 ≥8 栋、+15 m 粘合），
    减去既有 residential、paved 与公园/水体等公共面后以
    residential 类别追加（渲染为禁入紫），并进核勘清单
    （低可信）。公共面让位是硬规则：公园内的建筑群（温室、
    亭台）密度再高也不是住宅地（QE 公园山顶实测误报）。
    与林地式样的区别：不抑制建筑——短距离逐栋上图。

    穿行取消（Lijian 2026-11-16 20:15 定，2026-11-16 晚
    落地）：推定面内部有公共道路/小径穿行（内缩 2 m 后交
    长 ≥15 m）的不画禁入紫、不立项——建筑群中间有路的地
    块按地面实况绘制；无穿行证据的推定面照旧涂紫并进核
    勘清单。road_lines 由 public_road_lines 给出（可缺省）。
    返回 (areas, area_meta, faces, cancelled_count)。
    """
    if not buildings:
        return areas, area_meta, [], 0, []
    counts = {}
    for b in buildings:
        c = b.centroid
        key = (math.floor(c.x / BUILTUP_CELL),
               math.floor(c.y / BUILTUP_CELL))
        counts[key] = counts.get(key, 0) + 1
    hot = [(i, j) for (i, j), n in counts.items()
           if n >= BUILTUP_MIN_BUILDINGS]
    if not hot:
        return areas, area_meta, [], 0, []
    try:
        derived = unary_union([
            _shp_box(i * BUILTUP_CELL, j * BUILTUP_CELL,
                     (i + 1) * BUILTUP_CELL, (j + 1) * BUILTUP_CELL)
            for i, j in hot]).buffer(BUILTUP_BUFFER)
        if not derived.is_valid:
            derived = derived.buffer(0)
        cover = [p for k, p in areas
                 if k in ("residential", "paved", "park", "water",
                          "marsh", "campus")]
        if cover:
            derived = derived.difference(unary_union(cover))
            if not derived.is_valid:
                derived = derived.buffer(0)
    except Exception:
        return areas, area_meta, [], 0, []
    if derived is None or derived.is_empty:
        return areas, area_meta, [], 0, []
    subs = list(derived.geoms) if hasattr(derived, "geoms") \
        and derived.geom_type == "MultiPolygon" else [derived]
    faces, cancelled, cancelled_faces = [], 0, []
    for sp in subs:
        if sp.is_empty or sp.area < 500:
            continue
        if road_lines and through_crossing_len(sp, road_lines) \
                >= 15.0:
            cancelled += 1
            cancelled_faces.append(sp)
            continue
        areas = areas + [("residential", sp)]
        area_meta = area_meta + [{
            "evidence": "建筑密度推断住宅地（100 m 格 ≥8 栋）",
            "confidence": "low", "key": "derived_residential"}]
        faces.append(sp)
    # v6.40：返回值加 cancelled_faces（被穿行规则取消的推定
    # 面几何）——取消的只是禁入紫，街区语境仍在：调用方把
    # 它们交给植被裁决作建成区语境（见 apply_vegdb 的
    # extra_built_polys），否则冠层会把住宅街区涂成连续绿。
    return areas, area_meta, faces, cancelled, cancelled_faces


def build_survey_items(canopy_records, landform_pts,
                       derived_faces, proj, rock_candidates=(),
                       suspect_areas=(), purple_faces=(),
                       bank_candidates=(), road_items=(),
                       veg_extra_items=(), wetland_faces=(),
                       construction_faces=(),
                       bench_candidates=()):
    """汇总核勘清单条目（只记录、不改图面）。

    v6.37 自动化优先口径（Lijian 2026-11-16 定盘）：机器
    先判一切可判者，本清单只收数据真正定不了的问题。每项
    强制带 predicted（机器预判）+ confidence（置信度）+
    predict_basis（预判依据）三元组。

    canopy_records：grade_canopy_faces + apply_vegdb 的输
    出——只有 survey_emit 为真的面才立项（实勘覆盖的面不
    勘覆盖、无证据默认白均不立项）；立项面为冲突/库门未
    过两类，预判与依据在记录上；
    road_items：build_road_survey_items 的预建项（明显程
    度未知的径路链，存在性与明显程度同问）；
    veg_extra_items：apply_vegdb 的预建项（OSM 默认白 ×
    林缘先验冲突）；
    landform_pts：DEM 推测的地形特征 (x, y, 描述[, 全周判读
    verdict])——带 verdict 时按 IOF 全周口径区分小丘/山嘴、
    凹地/浅洼（v6.23）；
    derived_faces：建筑密度推定的建成区面；
    rock_candidates：extract_rock_candidates 的输出（v6.20，
    DTM 坡度/曲率推断的岩石/峭壁候选，未绘制为符号）；
    purple_faces（v6.36）：[(poly, 来源)]——图上涂成禁入紫
    的住宅地面，逐块生成「推断紫区核对」项（紫区核对准则：
    紫是推断不是事实，实勘确认可进入即取消紫、恢复真实
    地面类别；Lijian 2026-11-16 定盘）；
    bank_candidates（v6.36）：extract_bank_candidates 的
    输出——DTM 推断的土坎/台地边候选；
    wetland_faces（v6.39 §十，可选、默认空）：[(poly,
    area_m2, 来源)]——整面落图的大面湿地，逐面生成「湿
    地范围核对」项（阈值过滤在调用方，本函数只管立项）；
    construction_faces（v6.39 §十，可选、默认空）：
    [(poly, area_m2)]——施工地块，逐块生成「施工扰动核
    对」项（v1.4 遗留 g「扰动未定」语义）。
    返回 (items, aggregated)：小于 SURVEY_MIN_FACE_AREA 的
    待核林冠碎面不逐项列，汇总进 aggregated。同坐标条目
    在返回前合并（v6.36：保留最高优先级项，其余项类别并
    入备注）。
    """
    items = []
    small_n, small_area = 0, 0.0
    for r in canopy_records:
        if r.get("survey_emit") is False:
            continue
        if r["area"] < SURVEY_MIN_FACE_AREA:
            small_n += 1
            small_area += r["area"]
            continue
        c = r["poly"].centroid
        lat, lon = proj.inverse(c.x, c.y)
        _reason = ("定级仅凭遥感林冠结构（覆盖率/灌木层/冠高），"
                   "无实地通行性证据；请实勘确认可跑性等级")
        _item = {
            "type": "植被定级（林冠推断）",
            "lat": round(lat, 5), "lon": round(lon, 5),
            "grade": VEG_CN[r["kind"]],
            "area_m2": round(r["area"]),
            "confidence": r["confidence"],
            "priority": r["priority"],
            "evidence": r["evidence"],
            "reason": _reason,
            # v6.37 预判三元组：立项面为植被库冲突/库门未
            # 过两类，预判与依据由 apply_vegdb 写在记录上；
            # 未走库裁决的记录（库不可用）回退结构定级。
            "predicted": r.get("predicted")
                         or f"{VEG_CN[r['kind']]}（结构定级）",
            "predict_basis": r.get("predict_basis")
                             or r["evidence"],
        }
        # 时效标记（v6.23，群内共识借鉴）：幼龄/低冠或灌木混杂的
        # 408 面变化快——采伐迹地与幼林数年内可滑向难行（410）。
        if r.get("source") == "canopy" and r["kind"] == "veg_walk":
            _mh = r.get("mean_height")
            _ms = r.get("mean_shrub") or 0.0
            if _mh is not None and (_mh < 18 or _ms >= 0.25):
                _item["timeliness"] = "变化快：重要赛事前 1–2 个月复核"
                _item["reason"] = (
                    _reason + "；时效：本面为幼龄/低冠（或灌木"
                    "混杂）林分，变化快，重要赛事前 1–2 个月需"
                    "复核本面等级")
        # 荆棘判读题（v6.24，借鉴 Orienteering Mappers Int.
        # 群内判读口径）：灌木型面实勘时先答高度与选线两问，
        # 再决定是否改判「开阔地+409」组合——灌木高度三档
        # （及腰/及肩/2 米以上）是遥感给不出的关键证据。
        _ms2 = r.get("mean_shrub") or 0.0
        if r["kind"] in ("under_slow", "under_fight",
                         "veg_fight") or _ms2 >= 0.25:
            _item["reason"] = (
                _item["reason"] + "；荆棘判读题：现场看灌木"
                "高度（及腰 / 及肩 / 2 米以上）与是否影响选线"
                "——仅贴地荆棘且不挡线，可改判「开阔地 + 409」"
                "组合；及肩以上或挡线，维持现级或升 410；请把"
                "高度档与选线影响记回")
        items.append(_item)
    # 道路核查项与植被库冲突项（v6.37，预建项直接并入）
    items.extend(road_items)
    items.extend(veg_extra_items)
    for cand in rock_candidates:
        c = cand["poly"].centroid
        lat, lon = proj.inverse(c.x, c.y)
        items.append({
            "type": "岩石/峭壁候选（DTM 推断）",
            "lat": round(lat, 5), "lon": round(lon, 5),
            "grade": "候选峭壁/岩壁（未绘制为符号）",
            "area_m2": round(cand["area"]),
            "peak_slope_deg": round(cand["peak_slope"]),
            "relief_m": round(cand["relief"], 1),
            "confidence": "low", "priority": cand["priority"],
            "evidence": cand["evidence"],
            "reason": "由 HRDEM DTM 坡度/曲率推断的陡崖候选，"
                      "未在图上绘制为已验证峭壁符号；请实勘确认"
                      "是否为岩石/峭壁及其范围与走向",
        })
    for pt in landform_pts:
        x, y, desc = pt[0], pt[1], pt[2]
        verdict = pt[3] if len(pt) > 3 else None
        lat, lon = proj.inverse(x, y)
        if verdict is None:
            items.append({
                "type": "地形特征（高程推测）",
                "lat": round(lat, 5), "lon": round(lon, 5),
                "grade": desc,
                "confidence": "low", "priority": "普通",
                "evidence": "DEM 局部极值推测",
                "reason": "由高程模型推测的小丘/凹地，未实地确认",
            })
            continue
        _side = verdict["min_side_m"]
        _pm = verdict["prom_min"]
        if desc == "小丘" and verdict["ok"]:
            grade = "小丘"
            reason = (f"DEM 全周判读：八个方向最浅一面突出 "
                      f"{_side:.1f} m（≥{_pm:.0f} m，合 IOF 109 "
                      f"全周口径）；仍属高程推测，实勘请绕行一周"
                      f"复核四面突出量后再描绘/设点")
        elif desc == "小丘":
            grade = "山嘴/山肩（未达小丘全周标准）"
            reason = (f"DEM 全周判读：最浅一面仅突出 {_side:.1f} m"
                      f"（<{_pm:.0f} m）——小丘（109）须四面突出 "
                      f"≥1 m，本点判为山嘴/山肩，不按小丘描绘或"
                      f"设点；实勘请绕行一周确认")
        elif verdict["ok"]:
            grade = "凹地"
            reason = (f"DEM 全周判读：八个方向最浅一面低陷 "
                      f"{_side:.1f} m（≥{_pm:.0f} m，全周口径）；"
                      f"仍属高程推测，实勘请绕行一周复核后再"
                      f"描绘/设点")
        else:
            grade = "浅洼（未达凹地全周标准）"
            reason = (f"DEM 全周判读：最浅一面仅低陷 {_side:.1f} m"
                      f"（<{_pm:.0f} m）——凹地须四面低陷达标，"
                      f"本点判为浅洼，不按凹地描绘或设点；实勘"
                      f"请绕行一周确认")
        items.append({
            "type": "地形特征（高程推测）",
            "lat": round(lat, 5), "lon": round(lon, 5),
            "grade": grade,
            "confidence": "low", "priority": "普通",
            "evidence": f"DEM 局部极值 + 全周判读（最浅面 "
                        f"{_side:.1f} m，门槛 {_pm:.0f} m）",
            "reason": reason,
        })
    for sp in derived_faces:
        c = sp.centroid
        lat, lon = proj.inverse(c.x, c.y)
        items.append({
            "type": "建成区范围（密度推断）",
            "lat": round(lat, 5), "lon": round(lon, 5),
            "grade": "建成区底色",
            "area_m2": round(sp.area),
            "confidence": "low", "priority": "普通",
            "evidence": "建筑密度推断（100 m 格 ≥8 栋），OSM 无 "
                        "landuse 标注",
            "reason": "建成区边界为推断，请实勘核对范围",
        })
    # 疑似禁区候选（v6.25）：大块未标注开阔用地。生成端无据
    # 判禁区（OSM 无 access/名称），只列入明细请实勘确认；
    # 调用方已按「林冠覆盖 ≥20% 的野外场景」过滤（农田区
    # 全图皆农田时不刷屏），此处再按面积取前 8 块。
    for poly, lu in sorted(suspect_areas,
                           key=lambda t: -t[0].area)[:8]:
        c = poly.centroid
        lat, lon = proj.inverse(c.x, c.y)
        if lu == "private":
            # v6.28：access=private/customers 的土地/休闲面
            # ——图上按普通地面绘制，只请实勘确认是否禁入。
            items.append({
                "type": "私有地（access=private，未判禁区）",
                "lat": round(lat, 5), "lon": round(lon, 5),
                "grade": "图上按普通地面绘制（未涂禁区紫）",
                "area_m2": round(poly.area),
                "confidence": "low", "priority": "中",
                "evidence": f"OSM 标 access=private/customers，"
                            f"面积 {poly.area / 10000:.1f} ha",
                "reason": "私有标注在 OSM 里是常态（学校、医院、"
                          "停车场几乎全带），GVOC 成品图对这类"
                          "地面按普通地物绘制、不涂禁区；请实勘"
                          "确认：若赛事时禁行，在编辑器"
                          "里改判禁区面",
            })
            continue
        items.append({
            "type": "疑似禁区/私有地（未标注用地）",
            "lat": round(lat, 5), "lon": round(lon, 5),
            "grade": "图上按开阔地绘制（OSM 无出入标注）",
            "area_m2": round(poly.area),
            "confidence": "low", "priority": "高",
            "evidence": f"OSM 仅标 {lu}，面积 "
                        f"{poly.area / 10000:.1f} ha，无名称、"
                        f"无 access 标注",
            "reason": "大块未标注用地可能是私有地或禁区"
                      "（Silver Valley 成品图的禁区正是这类"
                      "地块）；请实勘确认：若禁行，在编辑器"
                      "按禁区补绘（森林 709 / 短距离 520）；"
                      "若可通行，注明实际用途",
        })
    # 推断紫区核对（v6.36，Lijian 2026-11-16 准则）：图上
    # 每一块禁入紫（ISSprOM 520）逐块入清单——紫是推断不是
    # 事实。UBC 实勘实证：Thunderbird 庭院被紫覆盖却可自由
    # 通过、且旧版根本没生成核对项。来源分两类：建筑密度
    # 推断的住宅紫（优先级高）与 OSM landuse=residential
    # 直标的住宅紫（优先级普通，仍须逐块确认禁入是否属实）。
    for sp, src in purple_faces:
        if sp is None or sp.is_empty:
            continue
        # v6.39 §六（直标紫同规入册）：MultiPolygon 面（关
        # 系型直标住宅面常见）逐子面立项——旧口径整面只立
        # 1 项、坐标取整体质心，质心可落在面外或非紫处，
        # 按图块核对时整块漏项（BCCH 教训：OSM 直标住宅面
        # 整块涂紫 67,583 m²，东南大块内无项可核）。子面
        # 坐标取 representative_point（保证落在该块紫面
        # 内）、面积按子面计、类型按来源分「直标紫区核对」
        # 与「推断紫区核对」；<100 m² 的碎子面不单独立项
        # （并入同面其余子面的核对范围），整面皆碎时取最
        # 大子面立 1 项，不许整面无声消失。
        _parts = list(sp.geoms) \
            if sp.geom_type == "MultiPolygon" else [sp]
        _parts = [p for p in _parts
                  if p is not None and not p.is_empty]
        _big = [p for p in _parts if p.area >= 100.0]
        if not _big and _parts:
            _big = [max(_parts, key=lambda p: p.area)]
        _direct = "直标" in src
        _inferred = "推断" in src
        # 碎片取消类来源（v6.39 §六对齐）：高密建成区推断
        # 紫碎片未达最小片幅、已取消涂紫且未落图——这类面
        # 仍须入册核对，但文案不得按「图上已涂紫」生成，
        # 须写明取消口径与未落图事实（调用方以来源标记含
        # 「碎片取消」传入，orienteering_map 侧 _purple_
        # cancelled 数据接线）。
        _cancelled = "碎片取消" in src
        for _part in _big:
            _rp = _part.representative_point()
            lat, lon = proj.inverse(_rp.x, _rp.y)
            if _cancelled:
                items.append({
                    "type": "直标紫区核对" if _direct
                            else "推断紫区核对",
                    "lat": round(lat, 5), "lon": round(lon, 5),
                    "grade": "推断紫碎片已取消涂紫（未落图）",
                    "area_m2": round(_part.area),
                    "confidence": "low",
                    "priority": "普通",
                    "evidence": (f"{src}，面积 "
                                 f"{_part.area / 10000:.2f} ha；"
                                 "碎片未达高密区最小片幅口径，"
                                 "已取消涂紫、未落图"),
                    "predicted": "可进入（碎片取消后按实际地面"
                                 "绘制，未涂紫）",
                    "predict_basis": "高密建成区推断紫最小片幅"
                                     "口径：小碎片紫多为噪点，"
                                     "取消涂紫、转入册核对",
                    "reason": "推断紫碎片已按高密区最小片幅口"
                              "径取消涂紫、未落图，请实勘确认"
                              "该处是否可进入：若确认禁入，在"
                              "编辑器按禁区（520）补绘；若可进"
                              "入，维持现状按实际地面绘制",
                })
                continue
            items.append({
                "type": "直标紫区核对" if _direct
                        else "推断紫区核对",
                "lat": round(lat, 5), "lon": round(lon, 5),
                "grade": "图上按禁入紫（520）绘制",
                "area_m2": round(_part.area),
                "confidence": "low" if _inferred else "medium",
                "priority": "高" if _inferred else "普通",
                "evidence": (f"{src}，面积 "
                             f"{_part.area / 10000:.2f} ha；"
                             "紫区来自推断/标注，未经实地确认禁入"),
                "reason": "请实勘确认本块是否真的禁止进入：若可"
                          "进入，紫取消、按实际地面（草地/硬地/"
                          "林地）恢复绘制；只有确认禁入才保留紫",
            })
    # 土坎候选（v6.36，S1；v6.39 文案对齐）：DTM 推断的
    # 窄带陡边（台地边/梯田坎/路堑边）——低可信地貌同进
    # 同出：图面已撤除 104 试绘、只进清单（与岩石/峭壁候
    # 选同口径），文案不得再称已试绘；实勘确认后再由编
    # 辑器补绘。
    for cand in bank_candidates:
        c = cand["poly"].centroid
        lat, lon = proj.inverse(c.x, c.y)
        items.append({
            "type": "土坎候选（DTM 推断）",
            "lat": round(lat, 5), "lon": round(lon, 5),
            "grade": "候选土坎（未绘制，仅列入核勘清单待实勘确认）",
            "area_m2": round(cand["area"]),
            "relief_m": round(cand["relief"], 1),
            "confidence": "low", "priority": "普通",
            "evidence": cand["evidence"],
            "reason": "由 HRDEM DTM 坡度推断的窄带陡边（台地"
                      "边/梯田坎/路堑边候选），未在图上绘制为"
                      "土坎符号；请实勘确认是否为土坎及其走"
                      "向、坎高，确认后再在编辑器按 104 补绘",
        })
    # 台面/台地候选（v6.47，QE 复刻对照）：DTM 推断的贴坎
    # 平坦带——人工台地系统的骨架，图面不落图（同进同出
    # 口径）、只立项；实勘确认台面范围与坎线走向后在编辑
    # 器补绘。
    for cand in bench_candidates:
        c = cand["poly"].centroid
        lat, lon = proj.inverse(c.x, c.y)
        items.append({
            "type": "台面候选（DTM 推断）",
            "lat": round(lat, 5), "lon": round(lon, 5),
            "grade": "候选台面（未绘制，仅列入核勘清单待实勘确认）",
            "area_m2": round(cand["area"]),
            "confidence": "low", "priority": "普通",
            "evidence": cand["evidence"],
            "reason": "由 HRDEM DTM 推断的贴坎平坦带（人工"
                      "台地/梯田面候选），未在图上绘制；请"
                      "实勘确认台面范围、坎线走向与台阶位"
                      "置，确认后在编辑器补绘台面与台阶",
        })
    # 大面存疑自动立项（v6.39 §十＋§五/§六衔接）：阈值过
    # 滤在调用方（orienteering_map 接线），本函数只管立
    # 项。wetland_faces 给 (poly, area_m2, 来源)——Trout
    # Lake 教训：10,084 m² swamp 面整面落图却 0 核勘项；
    # 湿地边界与季节性水位桌面不可判，整面存疑必须有项，
    # 预判三元组随项给出。
    for _wf in wetland_faces:
        _poly = _wf[0]
        if _poly is None or _poly.is_empty:
            continue
        _area = float(_wf[1]) if len(_wf) > 1 and _wf[1] \
            else float(_poly.area)
        _src = str(_wf[2]) if len(_wf) > 2 and _wf[2] \
            else "OSM 湿地标注"
        _rp = _poly.representative_point()
        lat, lon = proj.inverse(_rp.x, _rp.y)
        items.append({
            "type": "湿地范围核对",
            "lat": round(lat, 5), "lon": round(lon, 5),
            "grade": "图上按湿地/沼泽绘制（整面落图）",
            "area_m2": round(_area),
            "confidence": "low",
            "priority": "高" if _area >= 5000 else "普通",
            "evidence": f"{_src}，面积 {_area / 10000:.2f} ha",
            "predicted": "湿地范围与图面一致（整面存疑预判）",
            "predict_basis": f"{_src}；湿地边界、季节性水位与"
                             "可通行性桌面数据不可判",
            "reason": "请实勘核对湿地实际范围与边界：常年积水"
                      "（沼泽 308）／季节性湿地（310）／开放水"
                      "面的分界，以及赛事时段的可通行性；图面"
                      "整面按湿地绘制未经实地确认",
        })
    # construction_faces 给 (poly, area_m2)——v1.4 遗留
    # (g) 施工地块扰动标记的清单侧：图面标「扰动未定」，
    # 施工范围、扰动程度与可否进入桌面不可判，逐块立项。
    for _cf in construction_faces:
        _poly = _cf[0]
        if _poly is None or _poly.is_empty:
            continue
        _area = float(_cf[1]) if len(_cf) > 1 and _cf[1] \
            else float(_poly.area)
        _rp = _poly.representative_point()
        lat, lon = proj.inverse(_rp.x, _rp.y)
        items.append({
            "type": "施工扰动核对",
            "lat": round(lat, 5), "lon": round(lon, 5),
            "grade": "图上按施工地块绘制（扰动未定）",
            "area_m2": round(_area),
            "confidence": "low", "priority": "普通",
            "evidence": f"OSM landuse=construction 标注，面积 "
                        f"{_area / 10000:.2f} ha",
            "predicted": "施工扰动区（扰动未定，通行性不可判）",
            "predict_basis": "OSM landuse=construction 标注；"
                             "施工进度、扰动范围与可否进入桌面"
                             "数据不可判",
            "reason": "请实勘确认施工实际范围与状态：是否仍在"
                      "施工、地面扰动程度、赛事时段可否进入／"
                      "通行；已完工或可进入的，按实际地面类别"
                      "改绘",
        })
    # 预判三元组兜底（v6.37）：未显式给预判的项，机器预判
    # 即图面现行画法（grade 字段），依据即 evidence 字段。
    for it in items:
        it.setdefault("predicted", it.get("grade"))
        it.setdefault("predict_basis", it.get("evidence"))
    # predict_basis 数据年份（v6.39 §十，v1.4 遗留 f）：凡
    # 依据不含四位年份者，统一追加一句溯源后缀——OSM 证
    # 据注「OSM <运行年份> 年实时抓取」（OSM 为生成时实
    # 时抓取口径，年份取运行当天）；结构/高程证据注
    # HRDEM；植被库证据链等自带年份者（basis 已含四位年
    # 份）不重复追加。幂等：后缀带「溯源：」标记，二次进
    # 入直接跳过；后缀一句以内，不撑爆 basis。
    _yr = time.strftime("%Y")
    for it in items:
        _b = it.get("predict_basis")
        if not _b or "溯源：" in _b \
                or re.search(r"(19|20)\d{2}", _b):
            continue
        if "HRDEM" in _b or "DTM" in _b or "DEM" in _b \
                or "高程" in _b:
            it["predict_basis"] = _b + "（溯源：高程证据 HRDEM）"
        else:
            it["predict_basis"] = \
                _b + f"（溯源：OSM {_yr} 年实时抓取）"
    items.sort(key=lambda it: (it["priority"] != "高",
                               it["type"]))
    # 同坐标合并（v6.36）：同一多边形/同一点被多条规则各
    # 生成一项时（实勘端曾出现同点堆叠多项），按 (lat, lon)
    # 合并——保留排序最前（优先级最高）的一项，其余项的
    # 类别并入其 reason，合并数记入 merged 字段。
    _merged_items = []
    _by_coord = {}
    for it in items:
        _key = (it["lat"], it["lon"])
        if _key in _by_coord:
            _keep = _by_coord[_key]
            _keep["merged"] = _keep.get("merged", 0) + 1
            _keep["reason"] = (_keep["reason"]
                                + f"；同点合并项：{it['type']}")
            continue
        _by_coord[_key] = it
        _merged_items.append(it)
    items = _merged_items
    aggregated = {"small_canopy_faces": small_n,
                  "small_canopy_area_m2": round(small_area)}
    # 道路对账（v6.39 §十）：build_road_survey_items 的人
    # 群去向计数随 road_items 的 reconciliation 属性到
    # 达，并入 aggregated——日志叙述的保留核查段数与清
    # 单道路项段数在此对账（road_ctx_retained_segments
    # = resolved + attested + too_short + emitted，且
    # emitted 与 road_survey_segments 相等）。旧调用方直
    # 接传普通 list 时按项内 segments_n 字段兜底汇总。
    _recon = getattr(road_items, "reconciliation", None)
    if _recon:
        aggregated.update(_recon)
    elif road_items:
        aggregated["road_survey_chains"] = len(road_items)
        aggregated["road_survey_segments"] = sum(
            it.get("segments_n", 0) for it in road_items)
    return items, aggregated


def write_survey(base, items, aggregated, header):
    """写 -survey.txt / -survey.json。header 含 title/lat/lon/
    scale/date。文件头注明用途：供实勘逐项核实。"""
    base = Path(base)
    lines = [
        "核勘清单（SURVEY LIST）——供实地核勘逐项核实",
        f"地图：{header['title']}　中心 {header['lat']:.5f}, "
        f"{header['lon']:.5f}　比例尺 1:{header['scale']}　"
        f"生成 {header['date']}",
        "",
        "用途：下列地物由公开数据或遥感推断得出，证据薄弱、未经",
        "实地核实。它们在图上按现行规则绘制（或以推定范围绘制），",
        "实勘时请逐项确认、修正或删除，确认结果回编辑器修订。",
    ]
    for _note in header.get("notes") or []:
        lines.append(f"注：{_note}")
    lines += [
        f"共 {len(items)} 项逐项列出"
        + (f"；另有小面积林冠推断面 "
           f"{aggregated['small_canopy_faces']} 个（合计 "
           f"{aggregated['small_canopy_area_m2']} m²）未逐项列出。"
           if aggregated.get("small_canopy_faces") else "。"),
        "",
    ]
    for i, it in enumerate(items, 1):
        head = f"[{i}] {it['type']}　{it['lat']:.5f}, {it['lon']:.5f}"
        if it["priority"] == "高":
            head += "　★优先核实"
        lines.append(head)
        det = f"    定级/类别：{it['grade']}"
        if it.get("area_m2"):
            det += f"；面积 {it['area_m2']} m²"
        if it.get("length_m"):
            det += f"；长度 {it['length_m']} m"
        if it.get("peak_slope_deg"):
            det += f"；峰值坡度 {it['peak_slope_deg']}°" \
                   f"；落差 {it['relief_m']} m"
        lines.append(det)
        lines.append(f"    证据：{it['evidence']}")
        if it.get("predicted"):
            lines.append(f"    机器预判：{it['predicted']}"
                         f"（置信度 {it.get('confidence', 'low')}）")
        if it.get("predict_basis"):
            lines.append(f"    预判依据：{it['predict_basis']}")
        lines.append(f"    待核实：{it['reason']}")
    # base 形如 .../xxx-survey（无后缀），直接拼后缀
    txt_path = Path(str(base) + ".txt")
    json_path = Path(str(base) + ".json")
    txt_path.write_text("\n".join(lines), encoding="utf-8")
    json_path.write_text(json.dumps({
        "map": {"title": header["title"], "lat": header["lat"],
                "lon": header["lon"], "scale": header["scale"],
                "date": header["date"]},
        "purpose": "供实地核勘逐项核实（低可信地物清单）",
        "notes": header.get("notes") or [],
        "items": items, "aggregated": aggregated,
    }, ensure_ascii=False, indent=1), encoding="utf-8")
    return txt_path, json_path


# ============================================================
# 道路双轴分类 + 连接语法 + 绘制计划（v6.37）
# ============================================================
# 规范来源：Lijian 2026-11-16 晚亲授 ISOM 2017-2 Rev.6
# （2024）第 30–32 页口径，全文存
# reference/isom-roads-2017-2-rev6-notes.md。要点：
# - 道路符号同时表达两个轴：**类型/车辆通行条件 × 实地
#   辨认明显程度**，禁止只按宽度分类；
# - 尺寸是 1:15000 基准图上的图面毫米（短距离 ISSprOM 基
#   准 1:4000），其他比例尺按放大系数换算（1:10000 林地
#   ×1.5）；只有 502 按地面宽度依比例（有最小符号宽度）；
# - 森林（ISOM）与短距离（ISSprOM）是两套符号系统，同号
#   不同符（如 505），代码与审计表严格分开；
# - 507 只表达「已核实的路迹不明显」，**不得**用作「数据
#   未核实」的编码——未核实进核勘清单，不换符号冒充已知
#   （v6.36 偏差 2 的修正）；「疑似路径」符号类自本版废除；
# - 连接语法：清晰路口虚线划段在交点接上、不明显路口不
#   接；小桥过溪一划居中跨水；无桥过溪符号在水道处断开。
#
# 数据模型（Lijian 2026-11-16 建议）：每条道路记录六个
# 字段——实际宽度 / 路面材质 / 车辆通行条件 / 路迹明显
# 程度 / 路口清晰程度 / 桥梁及过溪情况。前三者可由数据
# 部分判定；明显程度与路口清晰程度是**地面属性**，无证
# 据时记 unknown 并进核勘清单（机器预判 + 置信度 + 依据
# 随项给出），不许凭数据里有线就断言。
#
# 自动化优先（Lijian 2026-11-16 定盘）：机器先判一切可
# 判者，核勘项只留给数据真正定不了的问题——低可信/冲突
# 预判、消失候选、推断紫区、未知明显程度、植被库门未过。

ROAD_LEVEL_CN = {1: "①汽车道路", 2: "②宽阔步道", 3: "③普通小径",
                 4: "④不明显的小径", 5: "⑤可能无法通行",
                 6: "⑥疑似路径（待核勘）"}
_VEHICLE_HW = {"motorway", "trunk", "primary", "secondary",
               "tertiary", "residential", "unclassified",
               "service", "living_street"}
_ROUGH_SAC = {"mountain_hiking", "demanding_mountain_hiking",
              "alpine_hiking", "demanding_alpine_hiking",
              "difficult_alpine_hiking"}

# 符号中文名（审计与日志用；两套系统分开列）
ROAD_SYMBOL_CN = {
    "forest": {"502": "502 宽道路", "503": "503 道路",
               "504": "504 车行土路", "505": "505 步道",
               "506": "506 小径", "507": "507 不明显小径",
               "508": "508 林间通道/线状痕迹",
               "532": "532 台阶"},
    "sprint": {"501": "501 铺装面", "505": "505 未铺装步道/车道",
               "506": "506 小径", "507": "507 不明显小径",
               "532": "532 台阶"},
}

# 车行道类别默认地面宽（米）：与 orienteering_map.
# ROAD_GROUND_W_M 同值（本模块不能反向 import 主程序，
# 两处须同步）。width 标签缺失时（覆盖率约 0.2%）按类别
# 典型值建模——是建模值不是实测，审计表注明。
_VEHICLE_DEFAULT_W = {"motorway": 11.0, "trunk": 11.0,
                      "primary": 8.5, "secondary": 7.5,
                      "tertiary": 6.5, "residential": 5.5,
                      "unclassified": 5.5, "service": 3.5,
                      "living_street": 5.0, "pedestrian": 4.0,
                      "track": 3.0}
# 步道类默认地面宽（米，仅短距离成带符号 501/505 用）
_PATH_DEFAULT_W = {"footway": 2.0, "path": 2.0, "cycleway": 3.0,
                   "bridleway": 3.0, "track": 3.0}


def _parse_width(v):
    """OSM width 标签 → 米（容忍 '2.5' / '2 m' / '250 cm'）。"""
    if v is None:
        return None
    try:
        tok = str(v).strip().split()[0].replace(",", ".")
        w = float(tok)
    except (ValueError, IndexError):
        return None
    if str(v).strip().endswith("cm"):
        w /= 100.0
    return w


# 标准步道宽度锚点（Lijian 2026-11-16 实测口径）：标准人行
# 步道宽 71 英寸 ≈ 1.80 m。≥2.2 m 为明显宽于标准（大径
# 证据）；<1.0 m 为明显窄于标准（小径证据）。
STANDARD_PATH_WIDTH_M = 1.80    # 71 英寸（Lijian, 2026-11-16）
WIDE_PATH_MIN_M = 2.2           # 锚点 +0.4 m：明显宽于标准
NARROW_PATH_MAX_M = 1.0         # 明显窄于标准（约 1 m 以下）

# surface 铺装/未铺装集合（OSM surface 取值）
PAVED_SURFACES = {"paved", "asphalt", "concrete", "paving_stones",
                  "sett", "cobblestone", "unhewn_cobblestone",
                  "bricks", "brick", "metal", "wood", "tiles",
                  "concrete:plates", "concrete:lanes"}
UNPAVED_SURFACES = {"unpaved", "dirt", "earth", "ground", "grass",
                    "gravel", "fine_gravel", "sand", "mud",
                    "compacted", "crushed_limestone", "pebblestone",
                    "rock", "woodchips", "salt"}


def _surface_class(surf):
    if surf in PAVED_SURFACES:
        return "paved"
    if surf in UNPAVED_SURFACES:
        return "unpaved"
    return "unknown"


def _classify_one_road(meta, style):
    """单段道路 → 双轴记录（六字段 + 符号 + 预判三元组）。

    v6.39 §四：车辆通行条件轴吃 surface＋tracktype 双路
    证据定 504/503（详见下方车辆通行条件轴处注释）。

    符号判定（写死，顺序即优先级）：
    森林（ISOM）：车行道按车辆条件分 502（宽 >5 m 且全天
    候）/ 503（全天候）/ 504（慢行或维护差，含 track）；
    步道按大小分 505（常态/大）/ 506（有小证据），明显程
    度有 trail_visibility 差证据时改判 507（唯一允许的
    507 来源）；cutline → 508。
    短距离（ISSprOM）：铺装（含车行道、pedestrian、铺装
    步道、近建筑无反证）→ 501 面；未铺装车道/步道 →
    505 黑棕带；小径 → 506；不明显（有证据）→ 507。
    access/disused 受限不是符号：按地面实况符号绘制，
    restricted 标记另记（通行性由禁区面与核勘承载）。
    """
    hw = meta.get("highway")
    surf = str(meta.get("surface") or "").strip().lower() or None
    scls = _surface_class(surf)
    w_tag = _parse_width(meta.get("width"))
    vis = meta.get("trail_visibility")
    restricted = bool(
        meta.get("disused") in ("yes", "true")
        or meta.get("abandoned") in ("yes", "true")
        or meta.get("access") in ("no", "private"))
    rec = {
        "highway": hw, "surface": surf, "surface_class": scls,
        "width_m": None, "width_src": "unknown",
        "vehicle": "unknown", "distinctness": "unknown",
        "distinctness_src": None, "restricted": restricted,
        "junction_clarity": "unknown", "crossing": "none",
        "crossings_n": {"bridge": 0, "ford": 0},
        "symbol": None, "legacy_level": None,
        "predicted": None, "confidence": "low",
        "predict_basis": None, "render": None,
        "bridge_tag": meta.get("bridge") in ("yes", "viaduct"),
        "name": meta.get("name"),
    }
    # 语境标记透传（v6.39 §十对账用）：orienteering_map 在
    # 定级前给 road_meta 打的 woodland_ctx / campus_ctx /
    # near_building 标记随记录带走，供 build_road_survey_
    # items 的「保留核查」人群对账（日志段数 vs 清单段数）。
    rec["woodland_ctx"] = bool(meta.get("woodland_ctx"))
    rec["campus_ctx"] = bool(meta.get("campus_ctx"))
    rec["near_building"] = bool(meta.get("near_building"))
    if hw == "steps":
        rec.update(symbol="532", vehicle="none",
                   distinctness="distinct",
                   distinctness_src="台阶为硬质工程地物")
        rec["legacy_level"] = _legacy_level(rec, style)
        return rec
    if hw == "cutline":
        rec.update(symbol="508" if style == "forest" else "506",
                   vehicle="none", width_m=w_tag,
                   width_src="tag" if w_tag else "unknown",
                   distinctness="distinct",
                   distinctness_src="cutline 本身即线状痕迹（508 定义）")
        rec["legacy_level"] = _legacy_level(rec, style)
        return rec

    is_vehicle_hw = hw in _VEHICLE_HW or hw == "track"
    # ---- 车辆通行条件轴 ----
    if is_vehicle_hw:
        # v6.39 §四（504 证据门）：surface 与 tracktype 双路
        # 证据共同定车辆条件，不再只认一路——旧口径 track
        # 只看 tracktype（surface 在案不用）、非 track 车行
        # 类只看 surface（tracktype grade2–5 在案不用），
        # Lynn 框林道族 68% 段带 surface/tracktype 证据却未
        # 被采用、Trailway 一族被画成 503 粗实线（504 全框
        # 仅 91 段）。新口径：未铺装证据任一命中（surface
        # 经 _surface_class 判 unpaved，或 tracktype
        # grade2–5）→ slow_or_poor（森林 504 虚线车行土路
        # ／短距离 505）；铺装证据任一命中（surface 铺装或
        # tracktype grade1）→ all_weather（503，宽面 502）；
        # 两路皆无证据时按类默认（track 默认慢行、其余车
        # 行类默认全天候，沿旧口径）。证据冲突时（铺装面
        # × grade≥2 等）按未铺装侧定级：504 定义含「维护
        # 差」，tracktype 等级本身即维护状态的直证。
        _tt = str(meta.get("tracktype") or "").strip().lower() \
            or None
        if scls == "unpaved" or _tt in ("grade2", "grade3",
                                        "grade4", "grade5"):
            rec["vehicle"] = "slow_or_poor"
        elif scls == "paved" or _tt == "grade1":
            rec["vehicle"] = "all_weather"
        elif hw == "track":
            rec["vehicle"] = "slow_or_poor"
        else:
            rec["vehicle"] = "all_weather"
        rec["distinctness"] = "distinct"
        rec["distinctness_src"] = "车行道为工程地物，路迹不成问题"
    else:
        rec["vehicle"] = "none"
    # ---- 宽度字段 ----
    if w_tag is not None:
        rec["width_m"], rec["width_src"] = w_tag, "tag"
    elif is_vehicle_hw:
        rec["width_m"] = _VEHICLE_DEFAULT_W.get(hw, 5.5)
        rec["width_src"] = "class_default"
    # ---- 明显程度轴（步道类）----
    if not is_vehicle_hw:
        if vis in ("bad", "horrible", "no"):
            rec["distinctness"] = "indistinct"
            rec["distinctness_src"] = \
                f"OSM trail_visibility={vis}（绘图者明示难辨）"
        elif vis in ("excellent", "good", "intermediate"):
            rec["distinctness"] = "distinct"
            rec["distinctness_src"] = f"OSM trail_visibility={vis}"
        elif meta.get("name"):
            rec["distinctness"] = "distinct"
            rec["distinctness_src"] = "OSM 命名路线（已建径路）"
        elif style == "sprint" and (scls == "paved"
                                    or ((meta.get("near_building")
                                         or meta.get("campus_ctx"))
                                        and not meta.get(
                                            "woodland_ctx"))):
            rec["distinctness"] = "distinct"
            rec["distinctness_src"] = \
                "短距离铺装/近建筑/建成开敞语境（校园标准步道先验）"
    # ---- 符号 ----
    if style == "forest":
        if is_vehicle_hw:
            if rec["vehicle"] == "all_weather" \
                    and (rec["width_m"] or 0) > 5.0:
                rec["symbol"] = "502"
            elif rec["vehicle"] == "all_weather":
                rec["symbol"] = "503"
            else:
                rec["symbol"] = "504"
        elif hw == "pedestrian":
            rec["symbol"] = "505"
        else:
            if rec["distinctness"] == "indistinct":
                rec["symbol"] = "507"
            elif (w_tag is not None and w_tag < NARROW_PATH_MAX_M) \
                    or meta.get("sac_scale") in _ROUGH_SAC:
                rec["symbol"] = "506"
            else:
                rec["symbol"] = "505"
    else:  # sprint（ISSprOM，另一套符号）
        if is_vehicle_hw or hw == "pedestrian":
            # 全天候车行道/步行街 → 501 铺装面；慢行/维护差的
            # 未铺装车道（含 track）→ 505 黑棕带
            rec["symbol"] = "505" \
                if rec["vehicle"] == "slow_or_poor" else "501"
        else:
            if rec["distinctness"] == "indistinct":
                rec["symbol"] = "507"
            elif scls == "paved" or ((meta.get("near_building")
                                      or meta.get("campus_ctx"))
                                     and not meta.get("woodland_ctx")
                                     and scls != "unpaved"):
                # v6.49（路宽放大则，Lijian 2026-11-18 全
                # 图标注「所有的路都等比例放大、看看成图
                # 的路有多宽」）：建成/园艺语境的铺装步道
                # 按成图成带（501 带，带宽下限 1.3 mm
                # @1:4000）——推翻 v6.44 R6 的线符号口径：
                # QE 成图里花园/广场步道全是米色带（约
                # 1.0–1.3 mm），0.35 mm 黑线在成图上不存
                # 在。R6 当时据的是另一张成图的线状步道，
                # 本轮以 QE 成图＋用户标注为准。
                rec["symbol"] = "501"
            elif (w_tag is not None and w_tag < NARROW_PATH_MAX_M) \
                    or meta.get("sac_scale") in _ROUGH_SAC:
                rec["symbol"] = "506"
            else:
                # 未铺装主步道同样成带（505 黑棕带，成图
                # 口径）；只有 indistinct 小径走 507 线。
                rec["symbol"] = "505"
        if rec["symbol"] == "505" and not is_vehicle_hw \
                and scls == "unpaved":
            # v6.53（QE 临摹二轮，Lijian 2026-11-19「道
            # 路的细节一点没改」）：未铺装步道（dirt/
            # gravel/compacted 等）按 ISSprOM 505 **线符
            # 号**绘制（0.35 mm 黑实线），不做黑棕带——
            # v6.44 R6 的 as_line 通道一直在，但 render
            # 字段从无人赋值、通道恒关，v6.49 又把未铺
            # 装主步道改成带，公园土路与铺装路在图上再
            # 无区别。铺装步道仍走 501 带、车行慢行道
            # （track 等）仍成带，不动。
            rec["render"] = "line"
        if rec["symbol"] in ("501", "505") \
                and rec["width_m"] is None:
            rec["width_m"] = _PATH_DEFAULT_W.get(hw, 2.0)
            rec["width_src"] = "class_default"
    # ---- 预判三元组（审计/核勘共用）----
    _cn = ROAD_SYMBOL_CN[style].get(rec["symbol"], rec["symbol"])
    rec["predicted"] = f"{_cn}（双轴定级）"
    _ev = []
    if rec["width_src"] == "tag":
        _ev.append(f"width 标签 {rec['width_m']} m")
    if scls != "unknown":
        _ev.append(f"surface={surf}（{scls}）")
    _tt_ev = str(meta.get("tracktype") or "").strip().lower() \
        or None
    if _tt_ev:
        _ev.append(f"tracktype={_tt_ev}")
    if rec["distinctness_src"]:
        _ev.append(rec["distinctness_src"])
    rec["predict_basis"] = "；".join(_ev) if _ev else \
        "仅 highway 类别与几何（薄证据）"
    rec["confidence"] = "medium" if _ev else "low"
    rec["legacy_level"] = _legacy_level(rec, style)
    return rec


def _legacy_level(rec, style):
    """双轴符号 → 旧六级序号（仅供 .omap 回退映射与质检
    计数连续性；图面不再按六级取线型）。"""
    if rec.get("restricted"):
        return 5
    if style == "forest":
        return {"502": 1, "503": 1, "504": 2, "505": 3,
                "506": 4, "507": 4, "508": 4,
                "532": 3}.get(rec.get("symbol"), 3)
    return {"501": 1, "505": 3, "506": 4, "507": 4,
            "532": 3}.get(rec.get("symbol"), 3)


def build_road_records(road_meta, style=None):
    """与 roads 平行的 road_meta 列表 → 双轴道路记录列表。"""
    return [_classify_one_road(m or {}, style or "forest")
            for m in road_meta]


# ------------------------------------------------------------------
# v6.44 道路几何预处理（QE 红圈对照 R4 广场综合 / R7 台阶成
# 段）：必须在 build_road_records 之前调用。台阶段合并成段；
# 短距离口径下把铺装步道微段网综合为单一铺装面（501），内
# 部线删除、穿越段在面缘收口。特殊地物保留总则：台阶、桥、
# 隧道段永不被综合吞掉。
# ------------------------------------------------------------------
PLAZA_BUFFER_M = 2.2
PLAZA_SEED_MAX_LEN = 40.0
PLAZA_MIN_AREA = 350.0
PLAZA_MIN_SEGS = 6
PLAZA_MAX_MEAN_LEN = 35.0
PLAZA_DROP_FRAC = 0.85
PLAZA_CLIP_FRAC = 0.15
PLAZA_KEEP_PIECE_M = 8.0
_PLAZA_HW = ("footway", "path", "cycleway", "pedestrian")


def _polygonal_parts(geom):
    from shapely.geometry import (GeometryCollection,
                                  MultiPolygon, Polygon)
    if isinstance(geom, Polygon):
        return [geom] if not geom.is_empty else []
    if isinstance(geom, (MultiPolygon, GeometryCollection)):
        out = []
        for g in geom.geoms:
            out.extend(_polygonal_parts(g))
        return out
    return []


def _merge_steps(roads, road_meta):
    """共线台阶段链式合并（R7）：端点重合（0.6 m 容差）或
    端点间隙 ≤3 m（平台短接）且接头方向夹角 <30° 的 steps
    段并成一段，横杠得以成段连续绘制。链从首段向头尾双向
    生长（只向尾生长会漏掉「后段先被占用」的接头——实测
    教训）。返回 (roads, road_meta, 合并掉的段数)。"""
    def _key(p):
        return (round(p[0] / 0.6), round(p[1] / 0.6))

    def _dir(p, q):
        v = (q[0] - p[0], q[1] - p[1])
        n = math.hypot(*v)
        return (v[0] / n, v[1] / n) if n > 1e-9 else (0.0, 0.0)

    idx = [i for i, (hw, cs) in enumerate(roads)
           if hw == "steps" and len(cs) >= 2]
    if len(idx) < 2:
        return roads, road_meta, 0
    by_end = {}
    for i in idx:
        cs = roads[i][1]
        by_end.setdefault(_key(cs[0]), []).append((i, 0))
        by_end.setdefault(_key(cs[-1]), []).append((i, 1))
    ends_of = {i: (roads[i][1][0], roads[i][1][-1]) for i in idx}

    def _candidates_at(pt, used):
        """在 pt 处可接的未用段：[(j, 段坐标_以pt为起点)]."""
        out = []
        seen = set()
        for (j, end) in by_end.get(_key(pt), []):
            if j in used or j in seen:
                continue
            seen.add(j)
            cs = list(roads[j][1])
            if end == 1:
                cs = cs[::-1]
            out.append((j, cs))
        if out:
            return out
        # 间隙桥接：端点在 3 m 内、方向一致的段
        for j in idx:
            if j in used or j in seen:
                continue
            for end in (0, 1):
                ep = ends_of[j][end]
                gap = math.dist(pt, ep)
                if gap <= 3.0:
                    cs = list(roads[j][1])
                    if end == 1:
                        cs = cs[::-1]
                    out.append((j, cs))
                    seen.add(j)
                    break
        return out

    used = set()
    merged_at = {}
    dropped = set()
    n_merged = 0
    for start in idx:
        if start in used:
            continue
        used.add(start)
        chain = list(roads[start][1])
        metas = [road_meta[start] or {}]
        # 向链尾生长
        while True:
            d0 = _dir(chain[-2], chain[-1])
            nxt = None
            for (j, cs) in _candidates_at(chain[-1], used):
                d1 = _dir(cs[0], cs[1])
                if d0[0] * d1[0] + d0[1] * d1[1] > 0.866:
                    nxt = (j, cs)
                    break
            if nxt is None:
                break
            j, cs = nxt
            used.add(j)
            dropped.add(j)
            n_merged += 1
            chain.extend(cs[1:])
            metas.append(road_meta[j] or {})
        # 向链头生长（候选段以其尾接链头）
        while True:
            d_out = _dir(chain[0], chain[1])
            nxt = None
            for (j, cs) in _candidates_at(chain[0], used):
                # cs 以链头为起点（行进方向离开链头）；需要
                # 的是行进方向进入链头与 d_out 一致，即候
                # 选段反向后接在链头之前。
                d_in = _dir(cs[1], cs[0])
                if d_in[0] * d_out[0] + d_in[1] * d_out[1] > 0.866:
                    nxt = (j, cs)
                    break
            if nxt is None:
                break
            j, cs = nxt
            used.add(j)
            dropped.add(j)
            n_merged += 1
            chain = list(reversed(cs))[:-1] + chain
            metas.append(road_meta[j] or {})
        if len(metas) > 1:
            base = dict(metas[0])
            ws = [_parse_width(m.get("width")) for m in metas]
            ws = [w for w in ws if w]
            if ws:
                base["width"] = max(ws)
            if any(m.get("handrail") == "yes" for m in metas):
                base["handrail"] = "yes"
            merged_at[start] = (chain, base)
    if not n_merged:
        return roads, road_meta, 0
    out_r, out_m = [], []
    for i, (hw, cs) in enumerate(roads):
        if i in dropped:
            continue
        if i in merged_at:
            chain, base = merged_at[i]
            out_r.append((hw, chain))
            out_m.append(base)
        else:
            out_r.append((hw, cs))
            out_m.append(road_meta[i])
    return out_r, out_m, n_merged


def _consolidate_plazas(roads, road_meta, areas):
    """广场综合（R4，仅 sprint）：铺装步道微段网（短段密
    集、互相连接）→ 单一 paved 面；网内段删除，穿越段裁到
    面外部分（≥8 m 才保留）。返回 (roads, road_meta, 广场
    数, 删段数, 裁段数)，广场面就地追加进 areas。"""
    from shapely.geometry import LineString
    from shapely.ops import unary_union
    cand = []
    for i, ((hw, cs), m) in enumerate(zip(roads, road_meta)):
        m = m or {}
        if hw not in _PLAZA_HW or len(cs) < 2:
            continue
        if m.get("bridge") in ("yes", "viaduct"):
            continue
        if _surface_class(m.get("surface")) != "paved":
            continue
        cand.append(i)
    if len(cand) < PLAZA_MIN_SEGS:
        return roads, road_meta, 0, 0, 0
    lines = {i: LineString(roads[i][1]) for i in cand}
    # 种子只用短段：长步道（>40 m）会把整个公园的路网缓冲
    # 连成一片、淹没真正的面（实测教训）；面由短段密网定
    # 形，长段只参与后续的删/裁判定。
    seed = [g for g in lines.values()
            if g.length <= PLAZA_SEED_MAX_LEN]
    if len(seed) < PLAZA_MIN_SEGS:
        return roads, road_meta, 0, 0, 0
    union = unary_union([g.buffer(PLAZA_BUFFER_M)
                         for g in seed])
    plazas = []
    for part in _polygonal_parts(union):
        if part.area < PLAZA_MIN_AREA:
            continue
        web = [i for i in cand
               if lines[i].intersection(part).length
               >= 0.6 * lines[i].length]
        if len(web) < PLAZA_MIN_SEGS:
            continue
        mean_len = sum(lines[i].length for i in web) / len(web)
        if mean_len > PLAZA_MAX_MEAN_LEN:
            continue
        plazas.append(part)
    if not plazas:
        return roads, road_meta, 0, 0, 0
    waters = [p for k, p in areas if k == "water"]
    if waters:
        wu = unary_union(waters)
        plazas = [q for pg in plazas
                  for q in _polygonal_parts(pg.difference(wu))
                  if q.area >= PLAZA_MIN_AREA * 0.5]
    if not plazas:
        return roads, road_meta, 0, 0, 0
    pu = unary_union(plazas)
    drop, clip = set(), {}
    for i in cand:
        g = lines[i]
        frac = g.intersection(pu).length / g.length if g.length else 0
        if frac >= PLAZA_DROP_FRAC:
            drop.add(i)
        elif frac >= PLAZA_CLIP_FRAC:
            rest = g.difference(pu)
            pieces = []
            if rest.geom_type == "LineString":
                pieces = [rest]
            elif rest.geom_type == "MultiLineString":
                pieces = list(rest.geoms)
            pieces = [p for p in pieces
                      if p.length >= PLAZA_KEEP_PIECE_M]
            if pieces:
                best = max(pieces, key=lambda p: p.length)
                clip[i] = [tuple(pt) for pt in best.coords]
            else:
                drop.add(i)
    out_r, out_m = [], []
    for i, (hw, cs) in enumerate(roads):
        if i in drop:
            continue
        out_r.append((hw, clip.get(i, cs)))
        out_m.append(road_meta[i])
    for pg in plazas:
        areas.append(("paved", pg))
    return out_r, out_m, len(plazas), len(drop), len(clip)


def prepare_roads(roads, road_meta, areas, style):
    """定级前几何预处理：台阶成段 + （sprint）广场综合。
    返回 (roads, road_meta, stats)；areas 就地追加广场面。"""
    stats = {"steps_merged": 0, "plazas": 0,
             "plaza_dropped": 0, "plaza_clipped": 0}
    roads, road_meta, stats["steps_merged"] = \
        _merge_steps(roads, road_meta)
    if style == "sprint":
        (roads, road_meta, stats["plazas"],
         stats["plaza_dropped"], stats["plaza_clipped"]) = \
            _consolidate_plazas(roads, road_meta, areas)
    return roads, road_meta, stats


def classify_road_level(meta, style=None):
    """（兼容）旧六级单段定级 → 由双轴记录派生。"""
    return _classify_one_road(meta or {},
                              style or "forest")["legacy_level"]


def classify_road_levels(road_meta, style=None):
    """（兼容）旧六级列表 → 由双轴记录派生。"""
    return [r["legacy_level"]
            for r in build_road_records(road_meta, style=style)]


# ------------------------------------------------------------
# 连接语法与绘制计划（v6.37）
# ------------------------------------------------------------
# 基准图面虚线参数（mm，@基准比例尺）：森林 ISOM 基准
# 1:15000、短距离 ISSprOM 基准 1:4000（506/507 短距离参
# 数出 2026-11-14 规格审计 R30；507 两式均为「成组双划」：
# 一对短划 + 长间隔的成组型式，单线绘制——v6.36 的双偏
# 移线画法系误读，本版改正）。508 的虚线参数规范未给数
# 值（Lijian 口述表只说「专用细虚线」），此处取细线长划
# （0.18 / 划 2.0 / 间隔 0.5）与 506 拉开读感，属实现选
# 择、审计表具名。
ROAD_DASH = {
    "forest": {  # sym: (线宽 mm, [划, 间隔, ...] mm)
        "504": (0.44, (3.0, 0.25)),
        "505": (0.31, (2.0, 0.25)),
        "506": (0.23, (1.0, 0.25)),
        "507": (0.23, (1.0, 0.25, 1.0, 1.0)),
        "508": (0.23, (2.0, 0.5)),
    },
    "sprint": {
        "506": (0.34, (1.5, 0.37)),
        "507": (0.34, (1.5, 0.37, 1.5, 1.5)),
    },
}
ROAD_LINE_W = {"forest": {"503": 0.44},
               "sprint": {}}
# 成带符号（套边 + 填充）：森林 502；短距离 501（铺装
# 面）/ 505（未铺装，黑棕组合）。边线宽 mm@基准。
ROAD_BAND_EDGE = {"forest": {"502": 0.14},
                  "sprint": {"501": 0.20, "505": 0.20}}
# 短距离边线 v6.40 按道路专研 R2 由 0.14 升至 0.2 mm 级：
# 成图边线实测 0.2–0.3 mm，0.14 边线＋浅填充使带面在黄
# 底上发飘（对比不足）；森林 502 边线维持 ISOM 规范 0.14。
# 成带符号纸面总宽下限（mm@基准）。v6.49 路宽放大则
# （Lijian 2026-11-18 全图标注）：全部符号宽度按成图实
# 测等比例 ×1.25（主路带 3.5 mm、步道带 1.0–1.3 mm
# @1:4000），本表与 ROAD_DASH/ROAD_LINE_W 同步放大。
ROAD_BAND_MIN = {"forest": {"502": 0.72},
                 "sprint": {"501": 0.60, "505": 0.55}}
# sprint 带下限 v6.50 复测更正：v6.49 按「花园路 1.0–1.3
# mm」整体 ×1.25 是量错了对象（那是广场主带）——QE 成图
# 花园路实测 ≈0.57–0.64 mm，带过宽会把 OSM 中心线自带的
# 弯曲（约 5 m 节点距）吞掉、形状读不出来（Lijian
# 2026-11-18 19:05「红圈里面的道路形状不够详细」）。
# 改回成图口径 0.60/0.55；车行地板宽（_BAND_FLOOR_501，
# 环路 1.95 mm 口径）不动。
# 水道符号纸面线宽（mm@基准，与渲染器水系口径一致）：
# 304 大水道 / 305 小水道 / 306 间歇水道
_WATER_LW_MM = {"304": 0.30, "305": 0.18, "306": 0.18}
_WATER_LW_MM_SPRINT = {"304": 0.30, "305": 0.21, "306": 0.21}


def _cut_polyline(coords, cuts):
    """按弧长区间 cuts=[(a, b), ...]（地面米）从折线中挖
    掉，返回 [(piece_coords, piece_start_arc), ...]。"""
    if len(coords) < 2:
        return [(coords, 0.0)]
    # 顶点弧长
    arcs = [0.0]
    for a, b in zip(coords, coords[1:]):
        arcs.append(arcs[-1] + math.dist(a, b))
    total = arcs[-1]
    # 保留区间 = [0, total] 减 cuts
    keep = [(0.0, total)]
    for a, b in sorted(cuts):
        nxt = []
        for s, e in keep:
            if b <= s or a >= e:
                nxt.append((s, e))
                continue
            if a > s:
                nxt.append((s, a))
            if b < e:
                nxt.append((b, e))
        keep = nxt

    def _pt_at(s):
        if s <= 0:
            return coords[0]
        if s >= total:
            return coords[-1]
        for i in range(1, len(arcs)):
            if arcs[i] >= s:
                t = (s - arcs[i - 1]) / max(arcs[i] - arcs[i - 1],
                                            1e-9)
                a, b = coords[i - 1], coords[i]
                return (a[0] + t * (b[0] - a[0]),
                        a[1] + t * (b[1] - a[1]))
        return coords[-1]

    pieces = []
    for s, e in keep:
        if e - s < 0.5:
            continue
        pts = [_pt_at(s)]
        for i, a in enumerate(arcs):
            if s < a < e:
                pts.append(coords[i])
        pts.append(_pt_at(e))
        if len(pts) >= 2:
            pieces.append((pts, s))
    return pieces


def analyse_road_network(records, roads, waters_line, bridges,
                         style, scale):
    """路口清晰程度 + 过溪/桥分析，并生成绘制计划。

    records/roads 平行；waters_line 为 [(coords, 间歇, 级
    别)]；bridges 为桥段坐标列表（organize 已把带 bridge
    标签的路段几何另存一份）。就地填充每条记录的
    junction_clarity / crossing / crossings_n，返回与
    roads 平行的 plans：{symbol, pieces:[coords], offsets:
    [lw 单位相位偏移或 None], width_m, break_half_m}。

    相位约定（2026-11-16 实测标定）：matplotlib 虚线序列
    值以线宽为单位，纸面弧长 s 处的相位 = (s + offset_mm)
    mod 周期；offset_mm = offset_lw × 线宽 mm。划段居中
    于锚点 s_a ⇔ offset_mm ≡ 划长/2 − s_a；间隔居中 ⇔
    offset_mm ≡ 划长 + 间隔/2 − s_a（均以纸面 mm 计）。
    """
    _mm = scale / 1000.0            # 1 纸面 mm = 地面 _mm 米
    _ref = 4000 if style == "sprint" else 15000
    sf = max(1.0, _ref / scale)
    geoms = []
    for _h, cs in roads:
        geoms.append(LineString(cs) if len(cs) >= 2 else None)
    # ---- 路口节点（端点重合，0.5 m 格）----
    # v6.39 §四增补（QE 路口虚线未接合根因）：旧口径只登
    # 记 way 端点，T 形路口（一线端点落在另一线内部顶点
    # 上）不成节点——QE 框实测端点节点 166 个、T 形漏检
    # 147 个、303 条道路记录中 68 条 junction_clarity=
    # unknown；被穿越的线在交点处也没有相位锚点，虚线划
    # 段接不上。新口径：内部顶点一并登记（interior_hits：
    # 节点键 → [(段号, 弧长 m)]），他线端点命中的内部顶
    # 点同样成节点，节点成员 = 端点段 ∪ 被命中的内部段；
    # 被穿越线在该弧长处按既有锚点机制加相位锚点（下方
    # 锚点段）。仅内部顶点彼此重合、无任何端点命中者不
    # 成节点（那是共线分段点，不是路口）。
    def _nkey(p):
        return (round(p[0] * 2) / 2, round(p[1] * 2) / 2)
    node_segs = {}
    interior_hits = {}
    for i, g in enumerate(geoms):
        if g is None:
            continue
        cs = roads[i][1]
        for p in (cs[0], cs[-1]):
            node_segs.setdefault(_nkey(p), set()).add(i)
        _arc = 0.0
        for _vi in range(1, len(cs) - 1):
            _arc += math.dist(cs[_vi - 1], cs[_vi])
            interior_hits.setdefault(_nkey(cs[_vi]), []).append(
                (i, _arc))
    node_members = {}
    for k, segs in node_segs.items():
        _mem = set(segs)
        for (j, _a) in interior_hits.get(k, ()):
            if any(e != j for e in segs):
                _mem.add(j)
        if len(_mem) >= 2:
            node_members[k] = _mem
    node_clarity = {}
    for k, segs in node_members.items():
        ind = any(records[j]["distinctness"] == "indistinct"
                  for j in segs
                  if records[j]["symbol"] in ("505", "506", "507"))
        node_clarity[k] = "indistinct" if ind else "clear"
    # 每段的内部节点（弧长口径）：段号 → [(弧长 m, 清晰度)]
    seg_interior_nodes = {}
    for k, hits in interior_hits.items():
        if k not in node_clarity:
            continue
        _end_segs = node_segs.get(k, set())
        for (j, _a) in hits:
            if any(e != j for e in _end_segs):
                seg_interior_nodes.setdefault(j, []).append(
                    (_a, node_clarity[k]))
    for i, rec in enumerate(records):
        cs = roads[i][1]
        if len(cs) < 2:
            continue
        vals = [node_clarity[_nkey(p)] for p in (cs[0], cs[-1])
                if _nkey(p) in node_clarity]
        vals += [c for _a, c in seg_interior_nodes.get(i, ())]
        if vals:
            rec["junction_clarity"] = "indistinct" \
                if "indistinct" in vals else "clear"
    # ---- 过溪/桥 ----
    water_geoms = []
    for cs, _interm, wcls in waters_line:
        if len(cs) >= 2:
            water_geoms.append((LineString(cs), wcls))
    bridge_geoms = [LineString(cs) for cs in bridges if len(cs) >= 2]
    try:
        from shapely import STRtree as _STRtree
        _tree = _STRtree([g for g, _c in water_geoms]) \
            if water_geoms else None
    except Exception:
        _tree = None
    _wlw = _WATER_LW_MM_SPRINT if style == "sprint" else _WATER_LW_MM
    plans = []
    for i, rec in enumerate(records):
        g = geoms[i]
        cs = roads[i][1]
        sym = rec["symbol"]
        plan = {"symbol": sym, "pieces": [cs], "offsets": None,
                "width_m": rec["width_m"],
                "hw": roads[i][0],
                "as_line": rec.get("render") == "line",
                "break_half_m": max(0.4, 0.3 * _mm)}
        if sym in ROAD_BAND_EDGE[style] and not plan["as_line"]:
            _gw = rec["width_m"] or 3.0
            plan["break_half_m"] = max(0.4, _gw / 2.0 + 0.25 * _mm)
        plans.append(plan)
        if g is None:
            continue
        # 交叉点（弧长 + 水道级别）
        crossings = []
        if _tree is not None:
            cand = _tree.query(g, predicate="intersects")
            cand = [water_geoms[int(j)] for j in cand]
        else:
            cand = [(wg, wc) for wg, wc in water_geoms
                    if g.intersects(wg)]
        for wg, wcls in cand:
            try:
                inter = g.intersection(wg)
            except Exception:
                continue
            pts = []
            if inter.is_empty:
                continue
            if inter.geom_type == "Point":
                pts = [inter]
            elif hasattr(inter, "geoms"):
                pts = [p for p in inter.geoms
                       if p.geom_type == "Point"]
            for p in pts:
                crossings.append((float(g.project(p)), wcls, p))
        cuts = []
        anchors = []      # (纸面 mm 弧长, "dash"|"gap")
        L = float(g.length)
        for s_g, wcls, p in crossings:
            is_bridge = bool(rec["bridge_tag"]) or any(
                bg.distance(p) <= 6.0 for bg in bridge_geoms)
            if is_bridge:
                rec["crossings_n"]["bridge"] += 1
                anchors.append((s_g / _mm, "dash"))
            else:
                rec["crossings_n"]["ford"] += 1
                _half_paper = _wlw.get(wcls, 0.18) * sf / 2.0 \
                    + 0.15
                if sym in ROAD_BAND_EDGE[style]:
                    _tot = max((rec["width_m"] or 3.0) / _mm,
                               ROAD_BAND_MIN[style][sym] * sf)
                    _half_paper += _tot / 2.0
                elif sym in ROAD_DASH[style]:
                    _half_paper += ROAD_DASH[style][sym][0] * sf / 2.0
                elif sym in ROAD_LINE_W[style]:
                    _half_paper += ROAD_LINE_W[style][sym] * sf / 2.0
                cuts.append((s_g - _half_paper * _mm,
                             s_g + _half_paper * _mm))
        rec["crossing"] = (
            "bridge+ford" if rec["crossings_n"]["bridge"]
            and rec["crossings_n"]["ford"]
            else "bridge" if rec["crossings_n"]["bridge"]
            else "ford" if rec["crossings_n"]["ford"] else "none")
        # 路口锚点（虚线符号才需要相位）
        if sym in ROAD_DASH[style]:
            for p, is_start in ((cs[0], True), (cs[-1], False)):
                cl = node_clarity.get(_nkey(p))
                if cl == "clear":
                    anchors.append(((0.0 if is_start else L) / _mm,
                                    "dash"))
                elif cl == "indistinct":
                    anchors.append(((0.0 if is_start else L) / _mm,
                                    "gap"))
            # T 形路口内部锚点（v6.39）：被他线端点命中的
            # 内部顶点处同样接合——清晰路口划段居中、不明
            # 显路口间隔居中，与端点锚点同机制（多锚点在
            # 下方按相邻锚点中点分片、逐片对相位）。
            for _a_g2, _cl2 in seg_interior_nodes.get(i, ()):
                anchors.append((_a_g2 / _mm,
                                "dash" if _cl2 == "clear"
                                else "gap"))
        pieces = _cut_polyline(cs, cuts) if cuts else [(cs, 0.0)]
        if sym in ROAD_DASH[style] and len(anchors) >= 2:
            # 多锚点（如两端都是清晰路口）：在相邻锚点中点
            # 处分片，每片只对自己的锚点对相位——两端划段
            # 都能接到路口，中段留一道型式接缝（手工图同
            # 然）。锚点弧长为纸面 mm，换回地面米分片。
            _a_g = sorted(a * _mm for a, _k in anchors)
            _splits = [(_a_g[i] + _a_g[i + 1]) / 2.0
                       for i in range(len(_a_g) - 1)]
            _new_pieces = []
            for pc, st in pieces:
                _new_pieces.extend(
                    _split_piece_at(pc, st, _splits))
            pieces = _new_pieces
        plan["pieces"] = [pc for pc, _s in pieces]
        if sym in ROAD_DASH[style]:
            lw_mm, dash_seq = ROAD_DASH[style][sym]
            lw_p = lw_mm * sf
            on_p = dash_seq[0] * sf
            period = sum(dash_seq) * sf
            gap_p = dash_seq[1] * sf if len(dash_seq) > 1 else 0.0
            offs = []
            for pc, start_g in pieces:
                s0_p, s1_p = start_g / _mm, \
                    (start_g + _piece_len(pc)) / _mm
                cand = [(a, k) for a, k in anchors
                        if s0_p - 1e-6 <= a <= s1_p + 1e-6]
                if not cand:
                    # 无锚点片：相位自段首连续（全局 offset 0
                    # 的局部化 = 段首弧长），过溪断口两侧型
                    # 式衔接如未断开
                    offs.append((s0_p % period) / lw_p)
                    continue
                mid = (s0_p + s1_p) / 2.0
                a, kind = min(cand, key=lambda t: abs(t[0] - mid))
                # 锚点弧长 a 为全段口径；局部 offset 须加
                # 片段起始弧长 s0_p（phase(u) = u + off，
                # u = s − s0_p）
                if kind == "dash":
                    off_mm = on_p / 2.0 - a + s0_p
                else:
                    off_mm = on_p + gap_p / 2.0 - a + s0_p
                offs.append((off_mm % period) / lw_p)
            plan["offsets"] = offs
    return plans


def _piece_len(coords):
    return sum(math.dist(a, b)
               for a, b in zip(coords, coords[1:]))


def _split_piece_at(coords, start_g, splits_g):
    """把一片折线在全段弧长 splits_g（地面米）处直切，
    返回 [(piece_coords, piece_start_g), ...]。"""
    arcs = [start_g]
    for a, b in zip(coords, coords[1:]):
        arcs.append(arcs[-1] + math.dist(a, b))
    total = arcs[-1]
    bounds = [start_g] + sorted(s for s in splits_g
                                 if start_g < s < total) + [total]

    def _pt_at(s):
        for i in range(1, len(arcs)):
            if arcs[i] >= s:
                t = (s - arcs[i - 1]) / max(arcs[i] - arcs[i - 1],
                                            1e-9)
                a, b = coords[i - 1], coords[i]
                return (a[0] + t * (b[0] - a[0]),
                        a[1] + t * (b[1] - a[1]))
        return coords[-1]

    out = []
    for s, e in zip(bounds, bounds[1:]):
        if e - s < 0.5:
            continue
        pts = [_pt_at(s)]
        for i, a in enumerate(arcs):
            if s < a < e:
                pts.append(coords[i])
        pts.append(_pt_at(e))
        if len(pts) >= 2:
            out.append((pts, s))
    return out or [(coords, start_g)]


class RoadSurveyItems(list):
    """build_road_survey_items 的返回类型（v6.39 §十）：
    普通 list 语义（调用方 len()/extend()/迭代不受影响），
    另带 reconciliation 对账字典——道路人群的去向计数，
    供 build_survey_items 并入 aggregated 对账字段。"""

    reconciliation = None


def build_road_survey_items(records, roads, proj):
    """道路核查项（自动化优先口径）：只为「明显程度未知
    且语境不能定案」的步道段生成，按连通链合并成项（一条
    径路一项，不逐段刷屏）。每项带机器预判（predicted）
    + 置信度 + 预判依据（predict_basis），并带 segments_n
    （本链段数）与 ctx_segments_n（其中林地语境段数）。

    短距离铺装/近建筑段已在分类时以语境定案 distinct，
    不在此列；有 trail_visibility/名称证据者已定案。
    存在性与明显程度同问：无任何佐证标签的链，预判为
    「存在且明显」，实勘一次答两问。

    v6.39 §十「疑问必落项」对账：Sumas 教训——日志叙述
    「林地语境小径 213 段保留核查」，清单道路项仅 3 项，
    疑问停在日志、数字对不上。根因不在合并：213 是语境
    标记人群（woodland_ctx 的 PATH_CLASSES 段），本函数
    旧口径只收「明显程度未知＋零佐证标签＋≥30 m」的段，
    其余去向（证据已定案／标签已 attest／过短）全部静
    默。本版把人群内每段的去向显式计数（funnel），随返
    回值（RoadSurveyItems.reconciliation）交给
    build_survey_items 并入 aggregated：人群总数 =
    resolved + attested + too_short + emitted，日志段数
    与清单道路项段数（items 的 segments_n 合计）可核对。
    """
    # 人群定义：funnel_all = 符号 505/506/507 的步道段
    # （清单道路项的候选全集）；funnel_ctx = 林地语境保
    # 留核查人群（woodland_ctx 且 highway ∈ PATH_CLASSES，
    # 与 orienteering_map 日志「林地语境小径段 N 段」同
    # 定义——PATH_CLASSES 在主程序，本处按同值镜像）。
    _PATH_SYMS = ("505", "506", "507")
    _PATH_HW = ("path", "footway", "cycleway", "bridleway",
                "track", "steps")
    funnel_all = {"population": 0, "resolved": 0,
                  "attested": 0, "too_short": 0, "emitted": 0}
    funnel_ctx = {"population": 0, "resolved": 0,
                  "attested": 0, "too_short": 0, "emitted": 0}
    cand = []
    for i, rec in enumerate(records):
        _in_all = rec["symbol"] in _PATH_SYMS
        _in_ctx = bool(rec.get("woodland_ctx")) \
            and rec.get("highway") in _PATH_HW
        if not _in_all and not _in_ctx:
            continue
        if rec["distinctness"] != "unknown":
            _outcome = "resolved"
        # 有 surface 或 width 标签者：mapper 已 attest 路迹
        # 存在与形态，明显程度按常态先验定案，不立项（与
        # v6.36「弱标签」同集口径：证据标签全无才立项）
        elif rec.get("surface") or rec.get("width_src") == "tag":
            _outcome = "attested"
        else:
            cs = roads[i][1]
            if len(cs) < 2 or _piece_len(cs) < 30:
                _outcome = "too_short"
            else:
                _outcome = "emitted"
                cand.append(i)
        if _in_all:
            funnel_all["population"] += 1
            funnel_all[_outcome] += 1
        if _in_ctx:
            funnel_ctx["population"] += 1
            funnel_ctx[_outcome] += 1
    # 连通链（端点 0.5 m 格重合即连通，union-find）
    parent = {i: i for i in cand}

    def _find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def _nkey(p):
        return (round(p[0] * 2) / 2, round(p[1] * 2) / 2)
    by_node = {}
    for i in cand:
        for p in (roads[i][1][0], roads[i][1][-1]):
            by_node.setdefault(_nkey(p), []).append(i)
    for _k, idxs in by_node.items():
        for j in idxs[1:]:
            ra, rb = _find(idxs[0]), _find(j)
            if ra != rb:
                parent[ra] = rb
    chains = {}
    for i in cand:
        chains.setdefault(_find(i), []).append(i)
    items = []
    for _root, idxs in chains.items():
        total = sum(_piece_len(roads[i][1]) for i in idxs)
        longest = max(idxs, key=lambda i: _piece_len(roads[i][1]))
        cs = roads[longest][1]
        mx, my = cs[len(cs) // 2]
        lat, lon = proj.inverse(mx, my)
        syms = sorted({records[i]["symbol"] for i in idxs})
        bare = all(not records[i]["predict_basis"]
                   or "薄证据" in (records[i]["predict_basis"] or "")
                   for i in idxs)
        items.append({
            "type": "道路核查（存在性＋路迹明显程度）",
            "lat": round(lat, 5), "lon": round(lon, 5),
            "grade": f"图上按 {'/'.join(syms)} 绘制的径路链"
                     f"（{len(idxs)} 段、合计 {total:.0f} m）",
            "segments_n": len(idxs),
            "ctx_segments_n": sum(
                1 for i in idxs if records[i].get("woodland_ctx")),
            "length_m": round(total),
            "confidence": "low", "priority": "普通",
            "predicted": "存在，且路迹明显（按常态先验绘制）",
            "predict_basis": "OSM 仅有 highway 类别与几何，"
                             "无 surface/width/trail_visibility "
                             "证据；明显程度是地面属性、数据不"
                             "可判（ISOM Rev.6 规范口径）",
            "evidence": "OSM 路径几何（绘图者测绘），但无任何"
                        "路面/宽度/可见度标签",
            "reason": "请实勘一次答两问：①径路是否真实存在"
                      "（不存在→删除候选）；②路迹是否明显"
                      "——明显则维持现符号，不明显改判 507。"
                      + ("本链各段无任何佐证标签，存在性亦未"
                         "核实。" if bare else ""),
        })
    _out = RoadSurveyItems(items)
    _out.reconciliation = {
        "road_survey_chains": len(items),
        "road_survey_segments": sum(
            it.get("segments_n", 0) for it in items),
        "road_path_segments": funnel_all["population"],
        "road_path_resolved": funnel_all["resolved"],
        "road_path_attested": funnel_all["attested"],
        "road_path_too_short": funnel_all["too_short"],
        "road_path_emitted": funnel_all["emitted"],
        "road_ctx_retained_segments": funnel_ctx["population"],
        "road_ctx_resolved": funnel_ctx["resolved"],
        "road_ctx_attested": funnel_ctx["attested"],
        "road_ctx_too_short": funnel_ctx["too_short"],
        "road_ctx_emitted": funnel_ctx["emitted"],
    }
    return _out

# ============================================================
# 等高线综合（v6.20，用户优先级表 P1「地形综合」）
# ============================================================
# 做四件事，全部在综合层（渲染器只画定稿的线）：
# 1. 保形平滑：在现行显示网格（双线性加密 ×4 + 高斯 σ=2 格，
#    与 v6.19 的 _smooth_grid 同口径）之上再加一档小 σ 高斯
#    （0.12 mm 纸面），抹掉 DEM 采样噪声级的小抖动；
# 2. 抽稀：对提取出的等高线逐条做 Douglas-Peucker（容差
#    0.10 mm 纸面）；每条成品线逐点量与基线（v6.19 口径显示
#    网格提取的原始线）的偏离，超上限（0.30 mm 纸面）的线
#    整条回退为基线线——平滑不许把真实地貌挪位，靠量测
#    钉死而不是靠感觉；
# 3. 碎线抑制：极小闭合圈（面积 <50 m² 或周长 <20 m）与
#    过短开放碎线（<8 m）剔除并计数——这类圈线在纸面小于
#    可辨尺寸，只是噪声；山脊/沟谷/山包/凹地的结构性线条
#    远大于阈值，不受影响；
# 4. 陡坡避让：仅在等高线本身已极密的陡坡区（线间距
#    <0.60 mm 纸面），等高线在穿过道路处断开让位（净空 =
#    路面半宽 + 0.25 mm 纸面），断后保留段 ≥12 m；平缓区
#    不动（道路套边本身已压住等高线）。
# 5. 坡度/比例尺收紧（v6.39 §八）：成品网格附加平滑改
#    坡度加权混合（陡坡大 σ）；逐线 DP 容差、偏离上限
#    与碎线门槛随线位间距（坡度）与比例尺因子放大；断开
#    间距阈值同口径放大；辅助等高线在竞赛尺度与陡坡区
#    提高入选门槛、压低总长上限。温和区（间距 ≥1.5 mm、
#    1:10000）与旧口径一致，护 McCartney 基准。
# 返回 {"lines": [(level, coords)], "stats": {...},
#       "display_elev": (xs, ys, 最终显示网格)}；display_elev
# 供 map_qc 按图面口径复算等高线密区占比。

CONTOUR_TOL_MM = 0.10          # DP 抽稀容差（纸面 mm）
CONTOUR_DEV_CAP_MM = 0.30      # 成品线偏离基线上限（纸面 mm）
CONTOUR_MIN_LOOP_AREA = 50.0   # 闭合圈保留的最小面积（m²）
CONTOUR_MIN_LOOP_PERIM = 20.0  # 闭合圈保留的最小周长（m）
CONTOUR_MIN_SEG_LEN = 8.0      # 开放线保留的最小长度（m）
CONTOUR_BREAK_SPACING_MM = 0.60  # 陡坡判定：等高线间距小于此值
CONTOUR_BREAK_CLEAR_MM = 0.25    # 断开净空（纸面 mm，另加路面半宽）
CONTOUR_BREAK_MIN_LEN = 12.0     # 断开后保留段最小长度（m）
CONTOUR_EXTRA_SMOOTH_MM = 0.12   # 显示网格附加高斯 σ（纸面 mm）
# v6.39 §八（比例尺综合）：综合强度随坡度与比例尺收紧
# （三票 Burnaby/Lynn/Sumas；Sumas 旧口径综合率仅 0.7%、
# 89.8 km/km²，陡坡 5 m 线并成棕带）。坡度因子按线位图
# 面间距计（spacing mm，间距小 = 坡陡）：间距 ≥1.5 mm 不
# 加码（温和区与旧口径一致，护 McCartney 基准 ±10%），
# 间距 →0 时因子 →3（容差/碎线门槛同步放大，偏离上限随
# 容差联动，见 generalise_contours 内注）。
CONTOUR_SLOPE_TOL_MAX = 3.5      # 陡坡综合倍率上限
CONTOUR_SLOPE_REF_MM = 1.8       # 容差坡度因子起算间距（mm 纸面）
CONTOUR_SMOOTH_REF_MM = 1.5      # 平滑权重起算间距（mm 纸面）
CONTOUR_STEEP_SMOOTH_MM = 0.85   # 陡坡附加平滑 σ（mm 纸面）


def _gauss1d(G, sigma_cells):
    """可分离高斯平滑（与主程序同法：反射填充 + 卷积）。"""
    if sigma_cells <= 0:
        return G
    r = max(1, int(sigma_cells * 3))
    k = np.exp(-0.5 * (np.arange(-r, r + 1) / sigma_cells) ** 2)
    k /= k.sum()
    G = np.pad(G, r, mode="reflect")
    G = np.apply_along_axis(lambda m: np.convolve(m, k, mode="valid"),
                            1, G)
    G = np.apply_along_axis(lambda m: np.convolve(m, k, mode="valid"),
                            0, G)
    return G


def _display_grid(xs, ys, grid, extra_sigma_m):
    """显示网格：双线性加密 ×4 + 高斯 σ=2 格（与主程序
    _smooth_grid 同口径，保证基线 = v6.19 实际绘制的线），
    再叠加 σ=extra_sigma_m（地面米）的保形平滑。"""
    ny, nx = grid.shape
    gx = np.linspace(0, nx - 1, (nx - 1) * 4 + 1)
    gy = np.linspace(0, ny - 1, (ny - 1) * 4 + 1)
    x0 = np.floor(gx).astype(int)
    x1 = np.minimum(x0 + 1, nx - 1)
    fx = gx - x0
    y0 = np.floor(gy).astype(int)
    y1 = np.minimum(y0 + 1, ny - 1)
    fy = gy - y0
    top = grid[np.ix_(y0, x0)] * (1 - fx) + grid[np.ix_(y0, x1)] * fx
    bot = grid[np.ix_(y1, x0)] * (1 - fx) + grid[np.ix_(y1, x1)] * fx
    G = top * (1 - fy)[:, None] + bot * fy[:, None]
    G = _gauss1d(G, 2.0)
    if extra_sigma_m > 0:
        cell = (xs[-1] - xs[0]) / max(1, G.shape[1] - 1)
        G = _gauss1d(G, extra_sigma_m / cell)
    return (np.linspace(xs[0], xs[-1], G.shape[1]),
            np.linspace(ys[0], ys[-1], G.shape[0]), G)


def _mask_water_grid(xs, ys, grid, water_union):
    """水面下网格点置 NaN（与 draw_map 现行口径一致：等高线
    不穿水）。返回新数组，不改入参。"""
    if water_union is None:
        return grid
    try:
        from shapely import contains_xy as _cxy
        gx, gy = np.meshgrid(xs, ys)
        inw = _cxy(water_union, gx, gy)
        if inw.any():
            grid = grid.copy()
            grid[inw] = np.nan
    except Exception:
        pass
    return grid


def _extract_level_lines(xs, ys, grid, levels):
    """用 matplotlib 的等高线引擎把网格提成线几何（不渲染）：
    返回 {level: [coords, ...]}。"""
    from matplotlib.figure import Figure
    fig = Figure(figsize=(2, 2))
    ax = fig.add_subplot(111)
    cs = ax.contour(xs, ys, grid, levels=levels)
    out = {}
    try:
        allsegs = cs.allsegs
        for li, level in enumerate(cs.levels):
            out[float(level)] = [
                [(float(x), float(y)) for x, y in arr]
                for arr in allsegs[li] if len(arr) >= 2]
    except Exception:
        # allsegs 不可用时逐层提取（慢但稳）
        for level in levels:
            cs1 = ax.contour(xs, ys, grid, levels=[level])
            out[float(level)] = [
                [(float(x), float(y)) for x, y in arr]
                for arr in cs1.allsegs[0] if len(arr) >= 2]
    return out


def _line_len(coords):
    return sum(math.dist(a, b) for a, b in zip(coords, coords[1:]))


def _dist_to_union(pts, union):
    """点列到线并集的距离（shapely 向量化）。"""
    if union is None or not len(pts):
        return np.zeros(0)
    arr = np.array([shapely.geometry.Point(x, y) for x, y in pts],
                   dtype=object)
    return np.asarray(shapely.distance(arr, union), dtype=float)


def generalise_contours(elev, interval, scale, break_lines,
                        water_union=None, min_loop_area=None):
    """等高线综合主入口（规则见本节头注）。

    elev：(xs, ys, grid) 原始高程；break_lines：[(coords,
    路面半宽 m)]，陡坡区等高线在这些线处断开让位。
    min_loop_area：闭合小圈保留门槛覆盖值（m²，v6.40）——
    短距离/公园框传 180（QE 复拆：50 m² 门槛放行了 53–100
    m² 的 DEM 微地形毛刺圈，成图同区无此等小圈）；林地框
    不传、维持 50（McCartney 基准护栏）。
    """
    _loop_base = CONTOUR_MIN_LOOP_AREA if min_loop_area is None \
        else float(min_loop_area)
    xs = np.asarray(elev[0], dtype=float)
    ys = np.asarray(elev[1], dtype=float)
    grid = np.asarray(elev[2], dtype=float)
    mm = scale / 1000.0                    # 1 mm 纸面 = 地面米数
    # 比例尺因子（v6.39 §八）：地面容差本已随 mm 换算放大，
    # 纸面容差再叠 sqrt(scale/10000) 倍率——1:15000 比
    # 1:10000 更强综合、1:10000 与旧口径持平（护基准）、
    # 短距离略收，钳制 [0.8, 1.6]。
    scale_mult = min(1.6, max(0.8, math.sqrt(scale / 10000.0)))
    stats = {"lines_before": 0, "lines_after": 0,
             "length_before_m": 0.0, "length_after_m": 0.0,
             "dropped_loops": 0, "dropped_frags": 0,
             "breaks": 0, "break_removed_m": 0.0, "fallbacks": 0,
             "dev_mean_m": None, "dev_p95_m": None,
             "dev_max_m": None, "dev_over_cap_share": None,
             "retained_share": None,
             "dev_cap_mm": CONTOUR_DEV_CAP_MM,
             "tol_mm": CONTOUR_TOL_MM,
             "scale_mult": round(scale_mult, 3),
             "steep_cell_share": None,
             "break_spacing_mm": None}
    emin, emax = float(np.nanmin(grid)), float(np.nanmax(grid))
    if emax - emin < interval:
        return {"lines": [], "stats": stats,
                "display_elev": (xs, ys, grid)}
    levels = np.arange(math.floor(emin / interval) * interval,
                       emax, interval)

    # 陡坡判定场：原始网格坡度 → 等高线图面间距（mm）
    gfill = np.nan_to_num(grid, nan=float(np.nanmean(grid)))
    gy, gx = np.gradient(gfill, float(ys[1] - ys[0]),
                         float(xs[1] - xs[0]))
    slope = np.hypot(gx, gy)
    with np.errstate(divide="ignore", invalid="ignore"):
        spacing_grid = np.where(slope > 1e-6,
                                interval / slope * 1000.0 / scale,
                                np.inf)
    # D3 修复（2026-11-16 故障排查）：平坦格 spacing=inf 在双线性
    # 插值里 inf×0=NaN（北京框必现 RuntimeWarning）。以大有限值
    # 封顶，语义不变：平坦处等高线间距视为不受约束。
    spacing_grid = np.minimum(spacing_grid, 1e6)

    def spacing_at(x, y):
        fx = (x - xs[0]) / (xs[-1] - xs[0]) * (len(xs) - 1)
        fy = (y - ys[0]) / (ys[-1] - ys[0]) * (len(ys) - 1)
        i0 = min(max(int(math.floor(fx)), 0), len(xs) - 2)
        j0 = min(max(int(math.floor(fy)), 0), len(ys) - 2)
        tx, ty = fx - i0, fy - j0
        return float(
            spacing_grid[j0, i0] * (1 - tx) * (1 - ty)
            + spacing_grid[j0, i0 + 1] * tx * (1 - ty)
            + spacing_grid[j0 + 1, i0] * (1 - tx) * ty
            + spacing_grid[j0 + 1, i0 + 1] * tx * ty)

    # 基线（v6.19 口径）与成品（+附加平滑）两套线
    bxs, bys, bG = _display_grid(xs, ys, grid, 0.0)
    fxs, fys, fG = _display_grid(
        xs, ys, grid, CONTOUR_EXTRA_SMOOTH_MM * mm)
    # 成品网格坡度加权平滑（v6.39 §八）：附加平滑由固定小
    # σ 改为坡度加权混合——缓坡区沿用 0.12 mm 小 σ（地貌
    # 保真、护基准框），陡坡区渐入大 σ（再 +0.85 mm，约
    # 当 HRDEM 原生格距量级）抹掉 DEM 噪声级抖动与栅格锯
    # 齿，陡坡总长随之实质下降。权重由原始网格图面间距
    # 场重采样到显示网格后计算：间距 ≥1.5 mm 权重 0、
    # ≤0.5 mm 权重 1。陡格占比（间距 <1.0 mm）记入
    # stats，供断开阈值与辅助线收紧共用。失败时保持固定
    # σ 成品网格（旧口径）。
    try:
        _bxs2, _bys2, _fG_big = _display_grid(
            xs, ys, grid,
            (CONTOUR_EXTRA_SMOOTH_MM + CONTOUR_STEEP_SMOOTH_MM)
            * mm)
        _gx = np.linspace(0, len(xs) - 1, len(fxs))
        _gy = np.linspace(0, len(ys) - 1, len(fys))
        _x0 = np.floor(_gx).astype(int)
        _x1 = np.minimum(_x0 + 1, len(xs) - 1)
        _tx = _gx - _x0
        _y0 = np.floor(_gy).astype(int)
        _y1 = np.minimum(_y0 + 1, len(ys) - 1)
        _ty = _gy - _y0
        _sp_d = (
            spacing_grid[np.ix_(_y0, _x0)]
            * (1 - _tx)[None, :] * (1 - _ty)[:, None]
            + spacing_grid[np.ix_(_y0, _x1)]
            * _tx[None, :] * (1 - _ty)[:, None]
            + spacing_grid[np.ix_(_y1, _x0)]
            * (1 - _tx)[None, :] * _ty[:, None]
            + spacing_grid[np.ix_(_y1, _x1)]
            * _tx[None, :] * _ty[:, None])
        _w = np.clip((CONTOUR_SMOOTH_REF_MM - _sp_d) / 1.0,
                     0.0, 1.0)
        fG = fG * (1.0 - _w) + _fG_big * _w
        stats["steep_cell_share"] = round(
            float((_sp_d < 1.0).mean()), 4)
    except Exception:
        pass
    base = _extract_level_lines(
        bxs, bys, _mask_water_grid(bxs, bys, bG, water_union), levels)
    raw_fin = _extract_level_lines(
        fxs, fys, _mask_water_grid(fxs, fys, fG, water_union), levels)
    for segs in base.values():
        stats["lines_before"] += len(segs)
        stats["length_before_m"] += sum(_line_len(s) for s in segs)

    # 陡坡避让掩膜（栅格化到成品显示网格，与 fetch_canopy 同
    # 行序约定：栅格行 0 = 北，先翻转再取）
    break_mask = None
    if break_lines:
        try:
            from rasterio.features import rasterize as _rasterize
            from rasterio.transform import Affine as _Affine
            bufs = []
            clear = CONTOUR_BREAK_CLEAR_MM * mm
            for coords, halfw in break_lines:
                if len(coords) >= 2:
                    bufs.append(LineString(coords).buffer(
                        halfw + clear))
            if bufs:
                bunion = unary_union(bufs)
                dx = float(fxs[1] - fxs[0])
                dy = float(fys[1] - fys[0])
                tr = _Affine(dx, 0.0, fxs[0] - dx / 2, 0.0, -dy,
                             fys[-1] + dy / 2)
                m = _rasterize([(bunion, 1)],
                               out_shape=(len(fys), len(fxs)),
                               transform=tr, fill=0)
                break_mask = (m[::-1, :] > 0)
        except Exception:
            break_mask = None

    # 断开间距阈值（v6.39 §八）：随比例尺因子放大，陡坡主
    # 导图幅（陡格占比 >30%）再 ×1.25——断开让位区随坡度
    # 与比例尺收紧的口径与抽稀一致；1:10000 温和图幅与旧
    # 口径 0.60 mm 持平。
    _break_thr_mm = CONTOUR_BREAK_SPACING_MM * scale_mult
    if (stats.get("steep_cell_share") or 0) > 0.30:
        _break_thr_mm *= 1.25
    stats["break_spacing_mm"] = round(_break_thr_mm, 3)

    def vertex_marks(coords):
        """逐顶点标「陡坡且在道路净空内」——这些点要被断开。"""
        if break_mask is None:
            return [False] * len(coords)
        dx = float(fxs[1] - fxs[0])
        dy = float(fys[1] - fys[0])
        marks = []
        for (x, y) in coords:
            i = min(max(int(round((x - fxs[0]) / dx)), 0),
                    len(fxs) - 1)
            j = min(max(int(round((y - fys[0]) / dy)), 0),
                    len(fys) - 1)
            marks.append(bool(break_mask[j, i])
                         and spacing_at(x, y)
                         < _break_thr_mm)
        return marks

    def apply_breaks(coords, closed):
        """按 marks 切线：返回 (保留段列表, 断开处数, 移除长度)。"""
        marks = vertex_marks(coords)
        if not any(marks):
            return [coords], 0, 0.0
        pts, mk = list(coords), list(marks)
        if closed and len(pts) > 1 and pts[0] == pts[-1]:
            pts, mk = pts[:-1], mk[:-1]
            i0 = mk.index(True)
            pts = pts[i0:] + pts[:i0]
            mk = mk[i0:] + mk[:i0]
        runs, cur, gaps = [], [], 0
        removed = 0.0
        prev_marked = False
        for p, m in zip(pts, mk):
            if m:
                if cur and len(cur) >= 2:
                    runs.append(cur)
                elif cur:
                    removed += _line_len(cur + [p])
                cur = []
                if not prev_marked:
                    gaps += 1
                prev_marked = True
            else:
                cur.append(p)
                prev_marked = False
        if len(cur) >= 2:
            runs.append(cur)
        kept = [r for r in runs
                if _line_len(r) >= CONTOUR_BREAK_MIN_LEN]
        removed = _line_len(coords) - sum(_line_len(r) for r in kept)
        return kept, gaps, max(0.0, removed)

    tol = CONTOUR_TOL_MM * mm
    cap = CONTOUR_DEV_CAP_MM * mm
    base_unions = {}
    for lv, segs in base.items():
        try:
            base_unions[lv] = unary_union(
                [LineString(s) for s in segs]) if segs else None
        except Exception:
            base_unions[lv] = None

    out_lines = []
    dev_samples = []
    for lv in levels:
        lv = float(lv)
        bsegs = base.get(lv, [])
        for seg in raw_fin.get(lv, []):
            closed = len(seg) >= 4 \
                and math.dist(seg[0], seg[-1]) < 1e-9
            L0 = _line_len(seg)
            # 线位坡度因子（v6.39 §八）：顶点图面间距（抽样
            # ≤25 点）中位数 → 本线综合倍率：间距 ≥1.8 mm
            # 倍率 1（旧口径，护温和地形），间距 →0 倍率
            # →CONTOUR_SLOPE_TOL_MAX。本线 DP 容差 = 基础容
            # 差 × 比例尺因子 × 坡度倍率；偏离上限随综合强
            # 度联动：max(基础 cap, 2.5×本线容差, 本线间距
            # 地面值的 40%（钳制 ≤3×基础 cap）)——上限不联
            # 动则陡坡平滑线整条回退基线、综合失效（首轮实
            # 测 Sumas 仅降 0.8% 的主因之一）；陡坡区平滑位
            # 移以「不越过相邻线间距的四成」为界，与成图综
            # 合口径一致。碎线/小圈门槛同乘坡度倍率（陡坡
            # 区纸面不可辨的小圈小段先行抑制）。
            _step = max(1, len(seg) // 24)
            _sps = [spacing_at(x, y) for x, y in seg[::_step]]
            _s_med = float(np.median(_sps)) if _sps else 9.9
            _smult = 1.0 + (CONTOUR_SLOPE_TOL_MAX - 1.0) * min(
                1.0, max(0.0, (CONTOUR_SLOPE_REF_MM - _s_med)
                         / CONTOUR_SLOPE_REF_MM))
            _tol_l = tol * scale_mult * _smult
            _cap_l = max(cap, 2.5 * _tol_l,
                         min(0.4 * _s_med * mm, 3.0 * cap))
            _min_loop_area = _loop_base * _smult
            _min_loop_perim = CONTOUR_MIN_LOOP_PERIM * _smult
            _min_seg_len = CONTOUR_MIN_SEG_LEN * _smult
            if closed:
                try:
                    a = Polygon(seg).area
                except Exception:
                    a = 0.0
                if a < _min_loop_area \
                        or L0 < _min_loop_perim:
                    stats["dropped_loops"] += 1
                    continue
            elif L0 < _min_seg_len:
                stats["dropped_frags"] += 1
                continue
            # 抽稀（Douglas-Peucker）；失败/塌缩回退原线
            coords = seg
            try:
                simp = LineString(seg).simplify(_tol_l)
                if simp.geom_type == "LineString" \
                        and not simp.is_empty \
                        and len(simp.coords) >= 2:
                    coords = [(float(x), float(y))
                              for x, y in simp.coords]
                    if closed and coords[0] != coords[-1]:
                        coords.append(coords[0])
            except Exception:
                coords = seg
            if _line_len(coords) < _min_seg_len and not closed:
                stats["dropped_frags"] += 1
                continue
            pieces, gaps, removed = apply_breaks(coords, closed)
            stats["breaks"] += gaps
            stats["break_removed_m"] += removed
            bunion = base_unions.get(lv)
            for piece in pieces:
                if len(piece) < 2:
                    continue
                d = _dist_to_union(piece, bunion) \
                    if bunion is not None else np.zeros(0)
                if len(d) and float(d.max()) > _cap_l and bsegs:
                    # 整条回退为基线线（同层质心最近者），保证
                    # 成品线不把真实地貌挪出上限
                    cen = LineString(piece).centroid
                    best = min(
                        bsegs,
                        key=lambda s: LineString(s).centroid
                        .distance(cen))
                    piece = [(float(x), float(y)) for x, y in best]
                    stats["fallbacks"] += 1
                    d = _dist_to_union(piece, bunion)
                if len(d):
                    dev_samples.append(d)
                out_lines.append((lv, piece))
                stats["length_after_m"] += _line_len(piece)
    stats["lines_after"] = len(out_lines)

    if dev_samples:
        all_d = np.concatenate(dev_samples)
        stats["dev_mean_m"] = round(float(all_d.mean()), 2)
        stats["dev_p95_m"] = round(float(np.percentile(all_d, 95)), 2)
        stats["dev_max_m"] = round(float(all_d.max()), 2)
        stats["dev_over_cap_share"] = round(
            float((all_d > cap).mean()), 4)

    # 基线保留对应率：基线顶点（剔除注定被删的微型线与陡坡
    # 断开区顶点）中，落在成品线 cap 以内的比例——量化「综合
    # 后还剩多少真实线位」，与偏离统计互为表里。
    fin_unions = {}
    for lv in {lv for lv, _c in out_lines}:
        try:
            fin_unions[lv] = unary_union(
                [LineString(c) for l2, c in out_lines if l2 == lv])
        except Exception:
            fin_unions[lv] = None
    num = den = 0
    for lv, segs in base.items():
        fu = fin_unions.get(lv)
        if fu is None:
            continue
        for seg in segs:
            closed = len(seg) >= 4 \
                and math.dist(seg[0], seg[-1]) < 1e-9
            if closed:
                try:
                    if Polygon(seg).area < _loop_base:
                        continue
                except Exception:
                    pass
            elif _line_len(seg) < CONTOUR_MIN_SEG_LEN:
                continue
            mk = vertex_marks(seg)
            verts = [p for p, m in zip(seg, mk) if not m]
            if not verts:
                continue
            d = _dist_to_union(verts, fu)
            if len(d):
                den += len(d)
                num += int((d <= cap).sum())
    if den:
        stats["retained_share"] = round(num / den, 4)
    stats["length_before_m"] = round(stats["length_before_m"])
    stats["length_after_m"] = round(stats["length_after_m"])
    stats["break_removed_m"] = round(stats["break_removed_m"])

    # ===== 辅助等高线（v6.26，ISOM 103）=====
    # 半距虚线只在「整线间距宽、地形形状读不出」处补形：
    # 从成品显示网格提半距层（level + interval/2），逐段按
    # 原始网格的图面间距场筛——间距 ≥ 阈值的段才保留（陡
    # 处整线已密、加半线纯属添乱）；闭合小圈（不足一个等
    # 高距的小丘/浅洼，整线根本画不出）整圈保留。总长设
    # 上限（≤ 成品整线总长的 35%），超了就抬高间距阈值
    # 再筛，避免缓坡区虚线泛滥。提取用成品平滑网格，几何
    # 与整线同源；抽稀容差同整线。
    form_lines = []
    try:
        _f_grid = _mask_water_grid(fxs, fys, fG, water_union)
        _half = [float(lv) + interval / 2.0 for lv in levels
                 if float(lv) + interval / 2.0 < emax]
        _raw_half = _extract_level_lines(fxs, fys, _f_grid,
                                         _half) if _half else {}
        _tol = CONTOUR_TOL_MM * mm
        _full_len = max(1.0, stats["length_after_m"])

        def _select(thr_mm):
            picked = []
            for _lv, _segs in _raw_half.items():
                for _seg in _segs:
                    if len(_seg) < 2:
                        continue
                    _closed = len(_seg) >= 4 and math.dist(
                        _seg[0], _seg[-1]) < 1e-6
                    _sp = [spacing_at(x, y) for x, y in _seg]
                    if _closed:
                        if _line_len(_seg) / mm >= 2.0 and \
                                sum(1 for s in _sp if s >= thr_mm) \
                                >= 0.6 * len(_sp):
                            picked.append(_seg)
                        continue
                    runs, cur = [], []
                    for _pt, _s in zip(_seg, _sp):
                        if _s >= thr_mm:
                            cur.append(_pt)
                        else:
                            if len(cur) >= 2:
                                runs.append(cur)
                            cur = []
                    if len(cur) >= 2:
                        runs.append(cur)
                    for _run in runs:
                        if _line_len(_run) / mm >= 4.0:
                            picked.append(_run)
            return picked

        # 起始阈值 2.6 mm（首版 2.0 实测过密：McCartney
        # 77 km、占整线 32%，缓坡几乎全覆盖——制图员的辅
        # 助线是选择性补形而非半距全层；收紧后与总长上限
        # 25% 共同限幅）
        # v6.39 §八：竞赛尺度与陡坡区大幅收紧——1:10000 起
        # 起始阈值 ×1.25 并随比例尺因子上抬（1:10000 约
        # 3.3 mm、1:15000 约 4.0 mm；短距离维持 2.6 mm）；
        # 陡坡主导图幅（陡格占比 >30%）再 +0.7 mm 且总长
        # 上限由 25% 压到 12%（陡坡区整线已密，半距虚线
        # 只许在真正读不出形状的缓坡补形；Lynn 185 km 无
        # 对应物虚线为戒）。阈值上探上限同步放宽到 6.0。
        _thr = 2.6
        if scale >= 10000:
            _thr = 2.6 * 1.25 * scale_mult
        _share_cap = FORM_MAX_SHARE
        if (stats.get("steep_cell_share") or 0) > 0.30:
            _thr += 0.7
            _share_cap = 0.12
        stats["form_share_cap"] = _share_cap
        _picked = _select(_thr)
        while sum(_line_len(s) for s in _picked) \
                > _share_cap * _full_len and _thr < 6.0:
            _thr += 0.5
            _picked = _select(_thr)
        # 平坦区抑制（v6.40，Camosun 复拆 §8）：bog 等平坦
        # 区辅助线总长反超等高线本体（实测 23.4 km vs
        # 19.4 km）——局部高差（段中点 ±50 m 窗口）不足 1
        # 个等高距的区域，半距线不携带地形信息、纯噪声，
        # 整段抑制并计数。
        _flat_drop, _flat_len = 0, 0.0
        if _picked:
            _fx = np.asarray(fxs, dtype=float)
            _fy = np.asarray(fys, dtype=float)
            _fG2 = np.asarray(fG, dtype=float)
            if _fx[0] > _fx[-1]:
                _fx = _fx[::-1]
                _fG2 = _fG2[:, ::-1]
            if _fy[0] > _fy[-1]:
                _fy = _fy[::-1]
                _fG2 = _fG2[::-1, :]
            _kept_p = []
            for _seg in _picked:
                _mx, _my = _seg[len(_seg) // 2]
                _ix = np.searchsorted(_fx, [_mx - 50.0,
                                            _mx + 50.0])
                _iy = np.searchsorted(_fy, [_my - 50.0,
                                            _my + 50.0])
                _win = _fG2[max(0, _iy[0]):_iy[1] + 1,
                            max(0, _ix[0]):_ix[1] + 1]
                if _win.size and np.isfinite(_win).any():
                    _rel = float(np.nanmax(_win)
                                 - np.nanmin(_win))
                else:
                    _rel = interval
                if _rel < interval:
                    _flat_drop += 1
                    _flat_len += _line_len(_seg)
                    continue
                _kept_p.append(_seg)
            _picked = _kept_p
        stats["form_dropped_flat"] = _flat_drop
        stats["form_dropped_flat_m"] = round(_flat_len)
        for _seg in _picked:
            try:
                _simp = LineString(_seg).simplify(
                    _tol, preserve_topology=False)
                _coords = [(float(x), float(y))
                           for x, y in _simp.coords]
            except Exception:
                _coords = _seg
            if len(_coords) >= 2:
                form_lines.append(_coords)
        stats["form_lines"] = len(form_lines)
        stats["form_length_m"] = round(
            sum(_line_len(s) for s in form_lines))
        stats["form_spacing_mm"] = _thr
    except Exception:
        stats["form_lines"] = 0
        stats["form_length_m"] = 0
    return {"lines": out_lines, "form_lines": form_lines,
            "stats": stats, "display_elev": (fxs, fys, fG)}


# ============================================================
# 岩石/峭壁候选提取（v6.20，用户优先级表 P1）
# ============================================================
# 用 HRDEM DTM 的坡度 + 曲率找陡崖/岩壁候选：坡度 ≥45° 的
# 连通域、经面积/落差/峰值过滤。口径必须诚实：DTM 是地面
# 模型，4 m 采样 + 平滑后，真实峭壁的坡度会被摊低（McCartney
# 实测 OSM 已标峭壁线上的 DTM 坡度中位数仅约 28°——那些是
# 溪岸小崖），本提取找的是「陡得异常、值得去看」的区域，
# 与 OSM 峭壁是两个种群、互为补充。候选**只进核勘清单**，
# 绝不直接画成已验证峭壁符号（用户定调：无法确定的地物进
# 清单）；OSM 已有的 cliff/rock 照旧绘制（那是有来源的）。
# 无 HRDEM（SRTM 回退）时调用方跳过本提取并在清单文件头
# 注明——SRTM 90 m 级数据算坡度没有意义。
#
# 阈值（写死，McCartney 实测校定，见 README v6.20）：
ROCK_SLOPE_MIN = 45.0      # 候选掩膜坡度下限（度）
ROCK_MIN_AREA = 60.0       # 组分最小面积（m²）
ROCK_MIN_RELIEF = 4.0      # 组分最小落差 p95−p5（m）
ROCK_PEAK_MIN = 55.0       # 组分保留：峰值坡度 ≥此值，或面积够大
ROCK_BIG_AREA = 300.0      # 组分保留：面积 ≥此值（且峰值达掩膜线）
ROCK_PRIORITY_PEAK = 60.0  # 优先核实：峰值坡度 ≥此值，或面积够大
ROCK_PRIORITY_AREA = 1000.0
ROCK_CONV_LAP = -0.01      # 凸破格判定：拉普拉斯 < 此值（1/m）


def extract_rock_candidates(xs, ys, dtm):
    """从细采样 DTM（地面米坐标）提取岩石/峭壁候选。

    返回 [{poly, area, peak_slope, mean_slope, relief,
    conv_frac, priority, evidence}]，按面积降序。
    """
    xs = np.asarray(xs, dtype=float)
    ys = np.asarray(ys, dtype=float)
    g = np.asarray(dtm, dtype=float)
    if g.size == 0 or np.isnan(g).all():
        return []
    g = np.nan_to_num(g, nan=float(np.nanmean(g)))
    sx = float(xs[1] - xs[0])
    sy = float(ys[1] - ys[0])
    gs = _gauss1d(g, 1.0)                     # σ=1 格抑噪
    gy, gx = np.gradient(gs, sy, sx)
    slope = np.degrees(np.arctan(np.hypot(gx, gy)))
    lap = (np.gradient(gx, sx, axis=1)
           + np.gradient(gy, sy, axis=0))
    try:
        from rasterio.features import shapes as _rio_shapes
        from rasterio.features import rasterize as _rio_rasterize
        from rasterio.transform import Affine as _Affine
    except Exception:
        return []
    ny, nx = g.shape
    tr = _Affine(sx, 0.0, xs[0] - sx / 2, 0.0, -sy, ys[-1] + sy / 2)
    mask = (slope[::-1, :] >= ROCK_SLOPE_MIN).astype(np.int32)
    if not mask.any():
        return []
    slope_f = slope[::-1, :]
    g_f = gs[::-1, :]
    lap_f = lap[::-1, :]
    out = []
    for geom, val in _rio_shapes(mask, mask=mask > 0, transform=tr):
        p = shapely.geometry.shape(geom)
        if p.is_empty:
            continue
        area = float(p.area)
        if area < ROCK_MIN_AREA:
            continue
        m = _rio_rasterize([(p, 1)], out_shape=(ny, nx),
                           transform=tr, fill=0) > 0
        if not m.any():
            continue
        peak = float(slope_f[m].max())
        relief = float(np.percentile(g_f[m], 95)
                       - np.percentile(g_f[m], 5))
        if relief < ROCK_MIN_RELIEF:
            continue
        if peak < ROCK_PEAK_MIN and area < ROCK_BIG_AREA:
            continue
        conv = float((lap_f[m] < ROCK_CONV_LAP).mean())
        priority = "高" if (peak >= ROCK_PRIORITY_PEAK
                            or area >= ROCK_PRIORITY_AREA) else "普通"
        out.append({
            "poly": p, "area": area, "peak_slope": peak,
            "mean_slope": float(slope_f[m].mean()),
            "relief": relief, "conv_frac": conv,
            "priority": priority,
            "evidence": (
                f"HRDEM DTM 坡度推断：峰值坡度 {peak:.0f}°、"
                f"平均 {float(slope_f[m].mean()):.0f}°、"
                f"落差 {relief:.0f} m、凸破格占比 {conv:.0%}"),
        })
    out.sort(key=lambda c: -c["area"])
    return out


# ---------- 土坎候选（v6.36，S1） ----------
# 与岩石候选同源（HRDEM 细网格 DTM），判据不同：坡度陡但
# 落差小（0.4–4 m）、形状细长的窄带——台地边、梯田坎、路
# 堑/沟边。岩石候选要「高落差大块」，土坎要「低落差长条」。
# 命中者只进核勘清单核实（DTM 推断、低可信；v6.39 起低
# 可信地貌同进同出——图面撤除 104 试绘，实勘确认后由编
# 辑器补绘；line 字段保留供补绘与主程序端定向使用）。
# 坎顶线取最小外接矩形长轴中心线；下坡侧由 DTM 梯度在
# 主程序端判定后定向。
BANK_SLOPE_MIN = 24.0        # 窄带陡边坡度下限（度）
BANK_MIN_AREA = 8.0          # m²
BANK_MIN_RELIEF = 0.4        # 坎高下限（m）
BANK_MAX_RELIEF = 4.0        # 坎高上限（m，再高归岩石候选）
BANK_MIN_ASPECT = 3.5        # 最小外接矩形长宽比
BANK_MAX_WIDTH = 14.0        # 窄带宽上限（m）


def extract_bank_candidates(xs, ys, dtm):
    """从细采样 DTM 提取土坎候选。

    返回 [{poly, area, relief, peak_slope, length_m, line,
    evidence}]，line 为坎顶线两端点 [(x, y), (x, y)]，
    按面积降序。
    """
    xs = np.asarray(xs, dtype=float)
    ys = np.asarray(ys, dtype=float)
    g = np.asarray(dtm, dtype=float)
    if g.size == 0 or np.isnan(g).all():
        return []
    g = np.nan_to_num(g, nan=float(np.nanmean(g)))
    sx = float(xs[1] - xs[0])
    sy = float(ys[1] - ys[0])
    gs = _gauss1d(g, 1.0)
    gy, gx = np.gradient(gs, sy, sx)
    slope = np.degrees(np.arctan(np.hypot(gx, gy)))
    try:
        from rasterio.features import shapes as _rio_shapes
        from rasterio.features import rasterize as _rio_rasterize
        from rasterio.transform import Affine as _Affine
    except Exception:
        return []
    ny, nx = g.shape
    tr = _Affine(sx, 0.0, xs[0] - sx / 2, 0.0, -sy, ys[-1] + sy / 2)
    mask = (slope[::-1, :] >= BANK_SLOPE_MIN).astype(np.int32)
    if not mask.any():
        return []
    slope_f = slope[::-1, :]
    g_f = gs[::-1, :]
    out = []
    for geom, val in _rio_shapes(mask, mask=mask > 0, transform=tr):
        p = shapely.geometry.shape(geom)
        if p.is_empty or p.area < BANK_MIN_AREA:
            continue
        m = _rio_rasterize([(p, 1)], out_shape=(ny, nx),
                           transform=tr, fill=0) > 0
        if not m.any():
            continue
        relief = float(np.percentile(g_f[m], 95)
                       - np.percentile(g_f[m], 5))
        if not (BANK_MIN_RELIEF <= relief <= BANK_MAX_RELIEF):
            continue
        rect = p.minimum_rotated_rectangle
        rc = list(rect.exterior.coords)[:4]
        edges = [math.dist(rc[i], rc[(i + 1) % 4]) for i in range(4)]
        long_e = max(edges[0], edges[1])
        short_e = min(edges[0], edges[1])
        if short_e <= 0 or long_e / short_e < BANK_MIN_ASPECT \
                or short_e > BANK_MAX_WIDTH:
            continue
        # 坎顶线：外接矩形两条短边的中点连线（长轴中心线）
        if edges[0] <= edges[1]:
            m1 = ((rc[0][0] + rc[1][0]) / 2, (rc[0][1] + rc[1][1]) / 2)
            m2 = ((rc[2][0] + rc[3][0]) / 2, (rc[2][1] + rc[3][1]) / 2)
        else:
            m1 = ((rc[1][0] + rc[2][0]) / 2, (rc[1][1] + rc[2][1]) / 2)
            m2 = ((rc[3][0] + rc[0][0]) / 2, (rc[3][1] + rc[0][1]) / 2)
        peak = float(slope_f[m].max())
        out.append({
            "poly": p, "area": float(p.area), "relief": relief,
            "peak_slope": peak, "length_m": float(long_e),
            "line": [m1, m2],
            "evidence": (
                f"HRDEM DTM 坡度推断：窄带陡边，峰值坡度 "
                f"{peak:.0f}°、坎高约 {relief:.1f} m、长约 "
                f"{long_e:.0f} m（台地边/梯田坎/路堑边候选）"),
        })
    out.sort(key=lambda c: -c["area"])
    return out


# ---------- 台面候选 + 陡径判台阶（v6.47，QE 复刻对照） ----------
# Lijian 2026-11-18 定：平面与台阶是当前致命短板。原型在
# QE 采石场实测（1 m 采样）：台面 = 坡度 ≤0.15 的平坦格
# 且 12 m 内有 ≥0.40 陡坎格——提取带与 GVOC 成图的台地
# 带逐条贴合（环带、东坎下台面、南弧台面均命中）；2 m
# 采样下窄台面（2–5 m 宽）被平滑吞掉，故细网格步长须
# ≤2 m。台面只进核勘清单、不落图（v6.39 地貌同进同出
# 口径：DTM 推断地貌不试绘）；台阶则不同——径路本身是
# OSM 实线、只改符号，且须过「攀坎」硬门（陡段 4 m 内
# 有陡坎格）才落图，未过门者只立项。
BENCH_FLAT_MAX = 0.15        # 台面坡度上限（rise/run）
BENCH_BANK_MIN = 0.40        # 陡坎坡度下限（rise/run）
BENCH_NEAR_M = 12.0          # 台面须贴坎的距离
BENCH_MIN_AREA = 60.0        # m²
STEP_GRADE_MIN = 0.30        # 陡径坡度下限（rise/run）
STEP_RUN_MIN_M = 5.0         # 陡段最短长度
STEP_BANK_NEAR_M = 4.0       # 落图硬门：陡段贴坎距离


def extract_bench_candidates(xs, ys, dtm):
    """细采样 DTM 提取台面/台地候选。返回 [{poly, area,
    evidence}]，按面积降序；只供核勘立项。"""
    xs = np.asarray(xs, dtype=float)
    ys = np.asarray(ys, dtype=float)
    g = np.asarray(dtm, dtype=float)
    if g.size == 0 or np.isnan(g).all():
        return []
    g = np.nan_to_num(g, nan=float(np.nanmean(g)))
    sx = float(xs[1] - xs[0])
    sy = float(ys[1] - ys[0])
    gy, gx = np.gradient(g, sy, sx)
    slope = np.hypot(gx, gy)
    from scipy import ndimage as _ndi
    bank = slope >= BENCH_BANK_MIN
    if not bank.any():
        return []
    dist = _ndi.distance_transform_edt(~bank,
                                       sampling=(sy, sx))
    bench = (slope <= BENCH_FLAT_MAX) & (dist <= BENCH_NEAR_M)
    try:
        from rasterio.features import shapes as _rio_shapes
        from rasterio.transform import Affine as _Affine
    except Exception:
        return []
    tr = _Affine(sx, 0.0, xs[0] - sx / 2, 0.0, -sy,
                 ys[-1] + sy / 2)
    mask = bench[::-1, :].astype(np.int32)
    out = []
    for geom, val in _rio_shapes(mask, mask=mask > 0,
                                 transform=tr):
        p = shapely.geometry.shape(geom)
        if p.is_empty or p.area < BENCH_MIN_AREA:
            continue
        out.append({
            "poly": p, "area": float(p.area),
            "evidence": (
                "HRDEM DTM 推断：贴陡坎的平坦带（坡度 "
                f"≤{BENCH_FLAT_MAX:.2f}、{BENCH_NEAR_M:.0f} m "
                f"内有 ≥{BENCH_BANK_MIN:.2f} 陡坎），面积 "
                f"{p.area:.0f} m²——人工台地/梯田面候选"),
        })
    out.sort(key=lambda c: -c["area"])
    return out


PLANE_FLAT_MAX = 0.12        # 大平面坡度上限（rise/run）
PLANE_MIN_AREA = 800.0       # m²


def extract_planes(xs, ys, dtm, min_area=None):
    """细采样 DTM 提取大平面（台地顶/广场基面候选）。

    返回 [{poly, area}] 按面积降序。是否按铺装面落图由
    调用方结合建成语境判定（建筑/既有铺装），本函数只
    管地形事实：坡度 ≤0.12 的连通平坦面 ≥min_area m²
    （默认 PLANE_MIN_AREA；建成台阶平台可下调——喷泉花
    园逐级小平台约 300 m² 级，v6.49）。多边形经 buffer
    开闭运算抹掉栅格台阶边。
    """
    xs = np.asarray(xs, dtype=float)
    ys = np.asarray(ys, dtype=float)
    g = np.asarray(dtm, dtype=float)
    if g.size == 0 or np.isnan(g).all():
        return []
    g = np.nan_to_num(g, nan=float(np.nanmean(g)))
    sx = float(xs[1] - xs[0])
    sy = float(ys[1] - ys[0])
    gy, gx = np.gradient(g, sy, sx)
    slope = np.hypot(gx, gy)
    try:
        from rasterio.features import shapes as _rio_shapes
        from rasterio.transform import Affine as _Affine
    except Exception:
        return []
    tr = _Affine(sx, 0.0, xs[0] - sx / 2, 0.0, -sy,
                 ys[-1] + sy / 2)
    # 先腐蚀 1 格再连通：缓坡草坪会把整座公园的平坦面经
    # 窄颈连成一片（QE 首版实测巨型面吞掉全园路网），
    # 腐蚀切断窄颈、保住各自独立的平面；多边形后以
    # buffer 补回腐蚀量。
    from scipy import ndimage as _ndi
    flat = (slope <= PLANE_FLAT_MAX)
    flat = _ndi.binary_erosion(flat, structure=np.ones((3, 3)))
    mask = flat[::-1, :].astype(np.int32)
    out = []
    for geom, val in _rio_shapes(mask, mask=mask > 0,
                                 transform=tr):
        p = shapely.geometry.shape(geom)
        if p.is_empty or p.area < (min_area or PLANE_MIN_AREA):
            continue
        p = p.buffer(max(sx, sy), join_style=1)
        p = p.buffer(1.2, join_style=1).buffer(-1.2,
                                               join_style=1)
        if p.is_empty or p.area < PLANE_MIN_AREA:
            continue
        out.append({"poly": p, "area": float(p.area)})
    out.sort(key=lambda c: -c["area"])
    return out


def _dtm_bilinear(xs, ys, g, x, y):
    sx = float(xs[1] - xs[0])
    sy = float(ys[1] - ys[0])
    fx = (x - xs[0]) / sx
    fy = (y - ys[0]) / sy
    ix, iy = int(fx), int(fy)
    if ix < 0 or iy < 0 or ix >= len(xs) - 1 or iy >= len(ys) - 1:
        return None
    tx, ty = fx - ix, fy - iy
    return float(g[iy, ix] * (1 - tx) * (1 - ty)
                 + g[iy, ix + 1] * tx * (1 - ty)
                 + g[iy + 1, ix] * (1 - tx) * ty
                 + g[iy + 1, ix + 1] * tx * ty)


def infer_step_runs(roads, xs, ys, dtm):
    """沿 footway/path 径路按细 DTM 坡度找陡段。

    返回 (runs, weak)：runs = [(road_idx, 子段坐标, 长 m,
    最大坡度)] 过攀坎硬门、可落图；weak 同构、未过门、
    只立项。子段坐标为原径路加密（2 m）点列的子列。
    """
    xs = np.asarray(xs, dtype=float)
    ys = np.asarray(ys, dtype=float)
    g = np.asarray(dtm, dtype=float)
    if g.size == 0 or np.isnan(g).all():
        return [], []
    g = np.nan_to_num(g, nan=float(np.nanmean(g)))
    sx = float(xs[1] - xs[0])
    sy = float(ys[1] - ys[0])
    gy, gx = np.gradient(g, sy, sx)
    slope = np.hypot(gx, gy)
    from scipy import ndimage as _ndi
    bank = slope >= BENCH_BANK_MIN
    dist_bank = _ndi.distance_transform_edt(
        ~bank, sampling=(sy, sx)) if bank.any() else None

    def bank_near(x, y):
        if dist_bank is None:
            return False
        v = _dtm_bilinear(xs, ys, dist_bank, x, y)
        return v is not None and v <= STEP_BANK_NEAR_M

    runs, weak = [], []
    for ri, (hw, coords) in enumerate(roads):
        if hw not in ("footway", "path") or len(coords) < 2:
            continue
        dense = []
        for i in range(len(coords) - 1):
            (x0, y0), (x1, y1) = coords[i], coords[i + 1]
            L = math.hypot(x1 - x0, y1 - y0)
            for s in np.arange(0, L, 2.0):
                dense.append((x0 + (x1 - x0) * s / L,
                              y0 + (y1 - y0) * s / L))
        dense.append(coords[-1])
        zs = [_dtm_bilinear(xs, ys, g, x, y) for x, y in dense]
        cur = []

        def _flush():
            if len(cur) >= 3:
                pts = [dense[j] for j in cur]
                length = sum(
                    math.dist(pts[k], pts[k + 1])
                    for k in range(len(pts) - 1))
                if length >= STEP_RUN_MIN_M:
                    mx = max(_gr[j] for j in cur)
                    ent = (ri, pts, length, mx)
                    if any(bank_near(x, y) for x, y in pts):
                        runs.append(ent)
                    else:
                        weak.append(ent)
            cur.clear()

        _gr = {}
        for i, (x, y) in enumerate(dense):
            j0, j1 = max(0, i - 1), min(len(dense) - 1, i + 1)
            if zs[j0] is None or zs[j1] is None:
                _flush()
                continue
            d = math.dist(dense[j0], dense[j1])
            gr = abs(zs[j1] - zs[j0]) / d if d >= 2 else 0.0
            _gr[i] = gr
            if gr >= STEP_GRADE_MIN:
                cur.append(i)
            else:
                _flush()
        _flush()
        # 第二遍（v6.48 合并批次，台阶补全）：短连接径整段
        # 判台阶——台面与台面之间的连接小径全长 2.5–12 m、
        # 两端高差 ≥1.2 m、且贴坎者，第一遍的「陡段 ≥5 m」
        # 会把这种全段即台阶的短径漏掉（成图西梯的连接段
        # 多属此类）。整段入 runs（点列 = 全段加密点）。
        _wlen = sum(math.dist(dense[k], dense[k + 1])
                    for k in range(len(dense) - 1))
        if 2.5 <= _wlen <= 12.0 and zs[0] is not None \
                and zs[-1] is not None \
                and abs(zs[-1] - zs[0]) >= 1.2 \
                and any(bank_near(x, y) for x, y in dense):
            runs.append((ri, list(dense), _wlen,
                         abs(zs[-1] - zs[0]) / _wlen))
    return runs, weak


def apply_step_runs(roads, runs, road_meta=None):
    """把过门陡段从原径路中切出、改记为 steps 条目。

    按 road_idx 分组，用该路的加密点列重建：陡段点列 →
    ("steps", pts)，其余 → 原类别。road_meta 给出时平行
    切分（steps 子段的 meta 复制母段并改 highway=steps）。
    返回新 roads，或 (roads, road_meta)。
    """
    by_road = {}
    for ri, pts, _len, _mx in runs:
        by_road.setdefault(ri, []).append(pts)
    if not by_road:
        return (roads, road_meta) if road_meta is not None \
            else roads
    out, out_m = [], []
    for ri, (hw, coords) in enumerate(roads):
        if ri not in by_road or len(coords) < 2:
            out.append((hw, coords))
            if road_meta is not None:
                out_m.append(road_meta[ri])
            continue
        dense = []
        for i in range(len(coords) - 1):
            (x0, y0), (x1, y1) = coords[i], coords[i + 1]
            L = math.hypot(x1 - x0, y1 - y0)
            for s in np.arange(0, L, 2.0):
                dense.append((x0 + (x1 - x0) * s / L,
                              y0 + (y1 - y0) * s / L))
        dense.append(coords[-1])
        step_pts = set()
        for pts in by_road[ri]:
            for p in pts:
                step_pts.add((round(p[0], 1), round(p[1], 1)))
        cur, cur_is_step = [], None

        def _emit(is_step, pts):
            out.append(("steps" if is_step else hw, list(pts)))
            if road_meta is not None:
                m = dict(road_meta[ri])
                if is_step:
                    m["highway"] = "steps"
                    m["inferred_steps"] = True
                out_m.append(m)

        for p in dense:
            is_step = (round(p[0], 1), round(p[1], 1)) in step_pts
            if cur_is_step is None or is_step == cur_is_step:
                cur.append(p)
            else:
                if len(cur) >= 2:
                    _emit(cur_is_step, cur)
                cur = [cur[-1], p] if cur else [p]
            cur_is_step = is_step
        if len(cur) >= 2:
            _emit(cur_is_step, cur)
    if road_meta is not None:
        return out, out_m
    return out


# ---------- 禁区走廊（v6.24） ----------
# 立项见 reference/oob-corridor-item.md：虚线小径穿越禁区时
# 两侧各留 0.4 mm 白走廊（ISOM 明文，Orienteering Mappers
# Int. 群内实务印证）。做法在数据层：把小径类线（path /
# footway / cycleway / bridleway / steps——图面虚线符号）
# 两侧「线半宽 + 0.4 mm」的缓冲带从禁区面里减掉，渲染与
# .omap 导出共用减后的几何。走廊半宽统一取 0.55 mm 图面
# （各小径线半宽 0.09–0.13 mm + 0.4 mm 净距，误差 ≤0.04
# mm）。宽幅道路（实线、套边 zorder 在禁区之上）不处理。
CORRIDOR_PATH_HIGHWAYS = {"path", "footway", "cycleway",
                          "bridleway", "steps"}
CORRIDOR_HALF_MM = 0.55


def cut_oob_corridors(oob_polys, roads, mm):
    """roads：[(highway, coords)]（organize 口径）。返回
    (新禁区面列表, 穿越处数)。穿越处数按（小径线 × 禁区面）
    相交对计数。几何异常时回退原面并少计，不抛错——出图
    优先（本函数的失败模式是「没留走廊」，与旧行为一致）。"""
    if not oob_polys:
        return list(oob_polys), 0
    lines = []
    for hw, coords in roads:
        if hw in CORRIDOR_PATH_HIGHWAYS and len(coords) >= 2:
            try:
                lines.append(LineString(coords))
            except Exception:
                continue
    if not lines:
        return list(oob_polys), 0
    half = CORRIDOR_HALF_MM * mm
    corridors = [ln.buffer(half, cap_style=1, join_style=1)
                 for ln in lines]
    out = []
    crossings = 0
    for poly in oob_polys:
        try:
            hit = [c for c, ln in zip(corridors, lines)
                   if ln.intersects(poly)]
            if not hit:
                out.append(poly)
                continue
            crossings += len(hit)
            cut = poly
            for c in hit:
                cut = cut.difference(c)
            if cut.is_empty:
                continue
            if not cut.is_valid:
                cut = cut.buffer(0)
            out.extend([cut] if cut.geom_type == "Polygon"
                       else list(cut.geoms))
        except Exception:
            out.append(poly)
    return out, crossings


# ---------- 实勘明细表格（v6.24） ----------
def write_survey_table(base, items, aggregated, header,
                       candidates=(), course_rows=(),
                       cand_total=None):
    """写 -survey-table.html：可打印的实勘明细表格（用户
    2026-11-11 定：出图必出明细）。第一部分逐项列出程序
    持有疑问的地物（与核勘清单同集），带空白「实勘结论 /
    照片编号」列；第二部分是设点决定区——实勘时现场确定
    起点/终点/检查点：已设线路逐点列出供位置核实，未设线
    路时列出候选特征点供现场选定。candidates/course_rows
    由调用方备好经纬度，本函数只排版。
    candidates：[(lat, lon, 特征说明, 来源)]
    course_rows：[(角色, lat, lon, 说明)]（角色如 起点 /
    检查点 101 / 终点）"""
    import html as _html

    def e(s):
        return _html.escape(str(s))

    def gmap(lat, lon):
        return (f"https://www.google.com/maps?q={lat:.5f},"
                f"{lon:.5f}")

    rows1 = []
    for i, it in enumerate(items, 1):
        judge = e(it["grade"])
        if it.get("area_m2"):
            judge += f"<br>面积 {it['area_m2']} m²"
        if it.get("length_m"):
            judge += f"<br>长度 {it['length_m']} m"
        if it.get("timeliness"):
            judge += f"<br>{e(it['timeliness'])}"
        pri = "★优先" if it["priority"] == "高" else ""
        rows1.append(
            f"<tr><td>{i}</td><td>{e(it['type'])}</td>"
            f"<td><a href=\"{gmap(it['lat'], it['lon'])}\">"
            f"{it['lat']:.5f},<br>{it['lon']:.5f}</a></td>"
            f"<td>{judge}</td><td>{e(it['evidence'])}</td>"
            f"<td>{e(it['reason'])}</td><td>{pri}</td>"
            f"<td class=\"blank\"></td>"
            f"<td class=\"blank\"></td></tr>")
    agg_note = ""
    if aggregated.get("small_canopy_faces"):
        agg_note = (f"<p class=\"note\">另有小面积林冠推断面 "
                    f"{aggregated['small_canopy_faces']} 个"
                    f"（合计 {aggregated['small_canopy_area_m2']}"
                    f" m²）未逐项列出，口径与核勘清单一致。</p>")

    sec2 = ""
    if course_rows:
        trs = "".join(
            f"<tr><td>{i}</td><td>{e(r[0])}</td>"
            f"<td><a href=\"{gmap(r[1], r[2])}\">"
            f"{r[1]:.5f},<br>{r[2]:.5f}</a></td>"
            f"<td>{e(r[3])}</td><td class=\"blank\"></td>"
            f"<td class=\"blank\"></td></tr>"
            for i, r in enumerate(course_rows, 1))
        sec2 += (f"<h2>二、已设点位核实（起点 / 检查点 / 终点）"
                 f"</h2><table><tr><th>#</th><th>角色</th>"
                 f"<th>坐标</th><th>点位特征</th>"
                 f"<th>位置核实（准 / 需移位→新坐标）</th>"
                 f"<th>照片编号</th></tr>{trs}</table>")
    if candidates:
        trs = "".join(
            f"<tr><td>{i}</td><td>{e(c[2])}</td>"
            f"<td><a href=\"{gmap(c[0], c[1])}\">"
            f"{c[0]:.5f},<br>{c[1]:.5f}</a></td>"
            f"<td>{e(c[3])}</td><td class=\"blank\"></td>"
            f"<td class=\"blank\"></td></tr>"
            for i, c in enumerate(candidates, 1))
        _cap_note = (f"（共 {cand_total} 个，表列前 "
                     f"{len(candidates)} 个）"
                     if cand_total and cand_total > len(candidates)
                     else "")
        sec2 += (f"<h2>{'三' if course_rows else '二'}、"
                 f"设点候选（现场选定起点 / 终点 / 检查点）"
                 f"{_cap_note}</h2>"
                 f"<table><tr><th>#</th><th>候选特征</th>"
                 f"<th>坐标</th><th>来源</th>"
                 f"<th>用途决定（▲起点 / ◎终点 / 检查点编号"
                 f" / 不用）</th><th>备注</th></tr>"
                 f"{trs}</table>")

    doc = f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>实勘明细表 - {e(header['title'])}</title>
<style>
body {{ font-family: "Noto Sans CJK SC", sans-serif; margin: 16px;
       color: #111; }}
h1 {{ font-size: 17px; margin: 0 0 4px; }}
h2 {{ font-size: 14px; margin: 18px 0 6px; }}
.meta, .note {{ font-size: 11.5px; color: #444; }}
table {{ border-collapse: collapse; width: 100%;
        font-size: 11px; table-layout: fixed; }}
th, td {{ border: 1px solid #888; padding: 3px 4px;
          vertical-align: top; word-break: break-word; }}
th {{ background: #eee; }}
td.blank {{ min-width: 92px; height: 22px; }}
a {{ color: #0645ad; text-decoration: none; }}
@media print {{ body {{ margin: 6mm; }} a {{ color: #111; }} }}
</style></head><body>
<h1>实勘明细表</h1>
<p class="meta">地图：{e(header['title'])}　中心
{header['lat']:.5f}, {header['lon']:.5f}　比例尺
1:{header['scale']}　生成 {e(header['date'])}<br>
用法：本表列出程序持有疑问、未经实地核实的全部条目。现场
逐项核对，把结论与照片编号填入空格；回来对着编辑器逐项
修图、设点。坐标可点开地图导航。</p>
<h2>一、疑问明细（共 {len(items)} 项）</h2>
<table><colgroup><col style="width:3%"><col style="width:10%">
<col style="width:11%"><col style="width:13%">
<col style="width:16%"><col style="width:25%">
<col style="width:5%"><col style="width:10%">
<col style="width:7%"></colgroup>
<tr><th>#</th><th>类型</th><th>坐标</th><th>我的判断</th>
<th>证据</th><th>疑问点 · 待核实</th><th>优先</th>
<th>实勘结论</th><th>照片编号</th></tr>
{''.join(rows1)}</table>
{agg_note}
{sec2}
</body></html>"""
    path = Path(str(base) + ".html")
    path.write_text(doc, encoding="utf-8")
    return str(path)


# ---------- 植被碎面合并（v6.25） ----------
# v6.24 量化哨兵实测：同级植被面间距 <0.4 mm（图上）的对数
# 在 McCartney 达 84 对——林冠网格面彼此贴近又不相接，图
# 上粘连误读。本步在定级之后、绘制之前做形态学闭合：
# 同 kind 面先外扩 g/2 求并集、再内缩 g/2（g = 0.4 mm 图
# 面），间距 <g 的同级面连成一片；闭合造成的跨 kind 重叠
# 按 kind 总面积降序裁决（大者先占）。其后仍小于 0.55
# mm²（图上）的孤立碎面，并入共享边界最长的相邻植被面
# （改从该面等级）；无相邻面则保留（可能是真实小块地）。
# 记录的 mean_* 按成分面面积加权，evidence 标注合并来源。
# 只处理林冠推断记录（网格碎面来源）；OSM 实测面不动。
VEG_MERGE_MAX_RECORDS = 1500


def _chaikin_ring(coords, keep=0.25):
    """闭合环 Chaikin 切角一轮（保形轻平滑）。"""
    pts = [tuple(c) for c in coords]
    if len(pts) >= 2 and pts[0] == pts[-1]:
        pts = pts[:-1]
    if len(pts) < 4:
        return None
    out = []
    n = len(pts)
    for i in range(n):
        ax_, ay_ = pts[i]
        bx_, by_ = pts[(i + 1) % n]
        out.append((ax_ + keep * (bx_ - ax_),
                    ay_ + keep * (by_ - ay_)))
        out.append((ax_ + (1 - keep) * (bx_ - ax_),
                    ay_ + (1 - keep) * (by_ - ay_)))
    out.append(out[0])
    return out


def _smooth_one_poly(q, tol, cap, area_tol=0.05, rounds=2):
    """单面平滑：抽稀去阶梯 → Chaikin 多轮 → 漂移/面积校
    验，不过回退抽稀结果、再不过回退原面。"""
    try:
        simp = q.simplify(tol, preserve_topology=True)
    except Exception:
        return q
    if simp is None or simp.is_empty:
        return q
    if simp.geom_type == "MultiPolygon":
        parts = [p for p in simp.geoms if not p.is_empty]
        if not parts:
            return q
        simp = max(parts, key=lambda p: p.area)
    if simp.geom_type != "Polygon":
        return q
    cand = simp
    try:
        cur = simp
        for _round in range(rounds):
            shell = _chaikin_ring(list(cur.exterior.coords))
            if shell is None:
                break
            holes = []
            ok = True
            for ring in cur.interiors:
                hr = _chaikin_ring(list(ring.coords))
                if hr is None:
                    ok = False
                    break
                holes.append(hr)
            if not ok:
                break
            nxt = Polygon(shell, holes)
            if not nxt.is_valid:
                nxt = nxt.buffer(0)
            if nxt.is_empty or nxt.geom_type != "Polygon":
                break
            cur = nxt
        cand = cur
    except Exception:
        cand = simp
    for g in (cand, simp):
        try:
            if g.is_empty or not g.is_valid:
                continue
            if abs(g.area - q.area) > area_tol * max(q.area, 1.0):
                continue
            if g.hausdorff_distance(q) > cap:
                continue
            return g
        except Exception:
            continue
    return q


def smooth_canopy_faces(records, mm, step_m=9.0):
    """冠层面边界矢量综合（v6.40，Camosun 复拆 §1）：栅格
    提取的植被面边界是 9 m 格元阶梯（实测轴向段占 58%，
    手绘面仅 5%），成图为平滑曲线。两级处理：强档抽稀
    容差 1.6×step——块状不只来自 9 m 台阶，结构场 30 m
    滑动窗使区域轮廓在 30 m 尺度同样成块，容差须达窗
    口尺度才压得平（0.9×step 实测轴向占比 0.75→0.60，
    仍偏高）；漂移上限 2.2×step、面积变化 ≤10%、Chaikin
    三轮；强档不过回退中档（1.0×step 容差恰好吃掉成对
    台阶——纯阶梯在小容差下无点可删、柔档实为空转，
    1.35×step 漂移、8%、两轮），再不过回退柔档
    （0.4/0.65×step、5%、两轮），仍不过保原面。就地
    更新 records，返回计数。"""
    tiers = ((1.6 * step_m, 2.2 * step_m, 0.10, 3),
             (1.0 * step_m, 1.35 * step_m, 0.08, 2),
             (0.4 * step_m, 0.65 * step_m, 0.05, 2))
    changed = 0
    for r in records:
        p = r.get("poly")
        if p is None or p.is_empty:
            continue
        try:
            parts = list(p.geoms) if p.geom_type == "MultiPolygon" \
                else [p]

            def _tiered(q):
                for _tol, _cap, _atol, _rounds in tiers:
                    _g = _smooth_one_poly(q, _tol, _cap,
                                          area_tol=_atol,
                                          rounds=_rounds)
                    if not _g.equals(q):
                        return _g
                return q
            out = [_tiered(q) for q in parts if not q.is_empty]
            if not out:
                continue
            newp = unary_union(out) if len(out) > 1 else out[0]
            if newp is not p and not newp.is_empty \
                    and newp.geom_type in ("Polygon", "MultiPolygon"):
                r["poly"] = newp
                changed += 1
        except Exception:
            continue
    return {"faces": changed}


def carve_powerline_corridors(records, line_coords_list,
                              half_width=10.0):
    """【v6.40 晚段停用】电力线走廊固定带宽切面——Camosun
    复拆 §5 判定走廊清理带属实勘知识（OSM 无走廊面），凭
    线宽臆造带面越过数据上限，主流程已改立核勘疑问项、
    不再调用本函数；保留备查。
    电力线走廊成面（v6.40，Camosun 对子取证）：成图把电
    力线走廊画成亮绿清理带（线状参照物），旧版只有黑色刻
    度线压在均匀绿面上。落码：走廊带（线两侧各 half_width
    米）从植被记录面中切出，原面其余部分定级不变；切出的
    带插入为 406 级（veg_slow）亮绿面记录（键集复制自被切
    记录、survey_emit=False 不另立项），黑线随后照常叠绘。
    就地更新 records，返回 (切出面数， 带面积 m²)。"""
    bands = []
    for cs in line_coords_list or ():
        if cs and len(cs) >= 2:
            try:
                bands.append(LineString(cs).buffer(
                    half_width, cap_style=2))
            except Exception:
                pass
    if not bands:
        return {"faces": 0, "area": 0.0}
    try:
        band_u = unary_union(bands)
    except Exception:
        return {"faces": 0, "area": 0.0}
    new_recs = []
    carea = 0.0
    keep = []
    for r in records:
        p = r.get("poly")
        if p is None or p.is_empty:
            keep.append(r)
            continue
        try:
            inter = p.intersection(band_u)
        except Exception:
            keep.append(r)
            continue
        if inter.is_empty or inter.area < 50.0:
            keep.append(r)
            continue
        try:
            rest = p.difference(band_u)
        except Exception:
            keep.append(r)
            continue
        if not rest.is_empty:
            r["poly"] = rest
            if "area" in r:
                r["area"] = float(rest.area)
            keep.append(r)
        pieces = list(inter.geoms) if hasattr(inter, "geoms") \
            else [inter]
        for piece in pieces:
            if piece.is_empty or piece.area < 50.0:
                continue
            nr = dict(r)
            nr.update({
                "kind": "veg_slow", "poly": piece,
                "source": "corridor",
                "evidence": "电力线走廊清理带（v6.40：走廊下"
                            "植被清理、成图亮绿带画法）",
                "key": "powerline_corridor",
                "area": float(piece.area),
                "survey_emit": False})
            new_recs.append(nr)
            carea += piece.area
    records[:] = keep + new_recs
    return {"faces": len(new_recs), "area": carea}


def merge_veg_fragments(records, mm):
    """records：grade_canopy_faces 的输出；mm：1 图上 mm
    对应的地面米数。返回 (新记录列表, stats 或 None)。"""
    if not records or len(records) > VEG_MERGE_MAX_RECORDS:
        return records, None
    from shapely.strtree import STRtree as _STRTree
    gap = 0.4 * mm                 # 同级闭合间距（地面米）
    tiny = 0.55 * mm * mm          # 碎面阈值（地面 m²）
    by_kind = {}
    for i, r in enumerate(records):
        by_kind.setdefault(r["kind"], []).append(i)
    order = sorted(by_kind,
                   key=lambda k: -sum(records[i]["area"]
                                      for i in by_kind[k]))
    claimed = None
    final = []                     # (kind, poly)
    for kind in order:
        polys = [records[i]["poly"] for i in by_kind[kind]]
        try:
            if len(polys) >= 2:
                closed = unary_union(
                    [p.buffer(gap / 2.0) for p in polys]
                ).buffer(-gap / 2.0)
            else:
                closed = polys[0]
            if claimed is not None and not closed.is_empty:
                closed = closed.difference(claimed)
            if closed.is_empty:
                continue
            pieces = ([closed] if closed.geom_type == "Polygon"
                      else list(closed.geoms))
            for pc in pieces:
                if pc.area >= 1.0:
                    final.append((kind, pc))
                    claimed = pc if claimed is None \
                        else unary_union([claimed, pc])
        except Exception:
            for p in polys:
                final.append((kind, p))
    # 碎面并入：小于 tiny 的面并入共享边界最长的相邻面
    absorbed = 0
    changed = True
    while changed:
        changed = False
        for idx, (kind, poly) in enumerate(final):
            if poly.area >= tiny:
                continue
            best, best_len = -1, 0.0
            for j, (_k2, p2) in enumerate(final):
                if j == idx:
                    continue
                try:
                    inter = poly.boundary.intersection(
                        p2.buffer(gap))
                    shared = inter.length \
                        if hasattr(inter, "length") else 0.0
                except Exception:
                    shared = 0.0
                if shared > best_len:
                    best, best_len = j, shared
            if best >= 0:
                k2, p2 = final[best]
                final[best] = (k2, unary_union([p2, poly]))
                final.pop(idx)
                absorbed += 1
                changed = True
                break
    # 重建记录：成分按原记录与新面的相交面积认定
    tree = _STRTree([r["poly"] for r in records])
    out = []
    merged_faces = 0
    for kind, poly in final:
        cand = [(records[int(i)], int(i)) for i in tree.query(poly)
                if records[int(i)]["poly"].intersects(poly)]
        same = [(r, i) for r, i in cand if r["kind"] == kind] \
            or cand
        base = max((r for r, _i in same), key=lambda r: r["area"])
        rec = dict(base)
        rec["kind"] = kind
        rec["poly"] = poly
        rec["area"] = float(poly.area)
        tot = sum(r["area"] for r, _i in same) or poly.area
        for key in ("mean_frac", "mean_shrub", "mean_height",
                    "mean_wet"):
            vals = [(r.get(key), r["area"]) for r, _i in same
                    if r.get(key) is not None]
            if vals:
                rec[key] = (sum(v * a for v, a in vals)
                            / sum(a for _v, a in vals))
        if len(same) > 1:
            merged_faces += 1
            rec["evidence"] = (base["evidence"]
                               + f"；碎面合并：{len(same)} 面合一"
                               "（v6.25 同级闭合/碎面并入）")
        # 绘制顺序锚点：取最大成分面在输入列表中的位置（见
        # 函数尾注——合并不得改变原有遮挡关系）
        _bi = max(same, key=lambda ri: ri[0]["area"])[1]
        out.append((_bi, rec))
    # 按锚点恢复输入顺序：渲染按记录顺序逐面绘制（外轮廓
    # 填充、后画盖先画），林冠面彼此重叠，顺序即遮挡关系；
    # v6.22 的图面配色是在 grade_canopy_faces 的输出顺序
    # 下标定的，合并若按 kind 重排会翻转遮挡（实测白色可
    # 见占比 19%→29%），故输出必须回到成分面的原位置序。
    out.sort(key=lambda t: t[0])
    out = [rec for _bi, rec in out]
    stats = {"before": len(records), "after": len(out),
             "merged_faces": merged_faces, "absorbed": absorbed}
    return out, stats


# 辅助等高线总长上限（占成品整线总长，v6.26；首版 0.35
# 实测过密，收紧为 0.25）
FORM_MAX_SHARE = 0.25


# ============================================================
# 植被边界「油入水」平滑（v6.27 A/B 对照，借鉴 Orienteering
# Mappers Int. 群内 AI 栅格转矢量帖：边界用表面张力平滑）
# ============================================================
# 林冠面来自栅格分类，边界带网格台阶（1 m 格 = 1:5000 下
# 0.2 mm），大比例尺下「发方」。表面张力平滑的矢量等价：
# 对每个环做迭代拉普拉斯平滑（顶点朝邻点均值移动），尖角
# 先被磨圆、长边几乎不动，如油膜在水面张开。两道护栏：
# ①面积守恒——平滑后面积漂移 >2% 时以质心为心缩放还原；
# ②拓扑安全——结果无效/自交则回退原环。只动林冠推断面。

def _laplacian_ring(coords, lam, iters):
    pts = [tuple(p) for p in coords]
    if len(pts) > 1 and pts[0] == pts[-1]:
        pts = pts[:-1]
    n = len(pts)
    if n < 4:
        return None
    for _ in range(iters):
        new = []
        for i in range(n):
            x0, y0 = pts[i - 1]
            x1, y1 = pts[i]
            x2, y2 = pts[(i + 1) % n]
            mx, my = (x0 + x2) / 2.0, (y0 + y2) / 2.0
            new.append((x1 + (mx - x1) * lam,
                        y1 + (my - y1) * lam))
        pts = new
    pts.append(pts[0])
    return pts


def smooth_faces_oil(records, iters=3, lam=0.35):
    """对 source == "canopy" 的记录面做表面张力平滑。
    返回 (records, stats)。"""
    changed = fallback = 0
    len_before = len_after = 0.0
    area_before = area_after = 0.0
    for r in records:
        if r.get("source") != "canopy":
            continue
        poly = r["poly"]
        parts = list(poly.geoms) if hasattr(poly, "geoms") \
            else [poly]
        new_parts = []
        ok_all = True
        for p in parts:
            len_before += p.exterior.length
            area_before += p.area
            rings = [_laplacian_ring(list(p.exterior.coords),
                                     lam, iters)]
            holes = [_laplacian_ring(list(h.coords), lam, iters)
                     for h in p.interiors]
            if rings[0] is None or any(h is None for h in holes):
                ok_all = False
                break
            try:
                np_ = Polygon(rings[0], holes=holes)
                if not np_.is_valid or np_.is_empty:
                    np_ = np_.buffer(0)
                if not np_.is_valid or np_.is_empty \
                        or np_.geom_type != "Polygon":
                    ok_all = False
                    break
                # 面积守恒：漂移 >2% 以质心缩放还原
                drift = (np_.area - p.area) / p.area if p.area \
                    else 0.0
                if abs(drift) > 0.02:
                    from shapely.affinity import scale as _scale
                    f = math.sqrt(p.area / np_.area) \
                        if np_.area > 0 else 1.0
                    c = np_.centroid
                    np_ = _scale(np_, xfact=f, yfact=f,
                                 origin=(c.x, c.y))
                    if not np_.is_valid or np_.is_empty:
                        ok_all = False
                        break
                new_parts.append(np_)
                len_after += np_.exterior.length
                area_after += np_.area
            except Exception:
                ok_all = False
                break
        if ok_all and new_parts:
            from shapely.ops import unary_union as _uu
            r["poly"] = _uu(new_parts) if len(new_parts) > 1 \
                else new_parts[0]
            changed += 1
        else:
            fallback += 1
            for p in parts:
                len_after += p.exterior.length
                area_after += p.area
    stats = {"faces": changed, "fallback": fallback,
             "boundary_len_before": round(len_before),
             "boundary_len_after": round(len_after),
             "area_drift_share": round(
                 (area_after - area_before) / area_before, 4)
             if area_before else 0.0}
    return records, stats


# ============================================================
# 植被知识库接线（v6.37，Workstream B）
# ============================================================
# 按 vegetation-db/SCHEMA.md 的查询契约把知识库接进生成：
# 每个林冠分级面先组装语境（BEC 链 / 物种×长法先验 /
# 结构证据），查库得（等级先验 + 置信度 + 证据链），再与
# HRDEM 结构定级（L3）裁决：
# - 实勘样本（field_samples）是最新的层，覆盖一切先验
#   （金样本逐点覆盖；UBC 图幅总判定按其声明范围覆盖全
#   幅植被面，证据等级 surveyor-generalized 单独标注）；
# - 先验与结构定级相差 ≤1 级 = 一致 → 保留结构级；但按
#   22:52 规则单一证据定级仍进核勘清单（v6.37 修订：旧
#   「一致即定案不立项」口径已被该规则取代）；
# - 相差 ≥2 级 = 冲突 → 核勘项；**v6.39 起图面改从先验**
#   （取先验区间内距结构级最近值），不再让冠层默认顶替；
# - ≥408 断言须灌木层证据或覆盖该级的先验，否则封顶 406；
#   城市语境冠层单证据面默认 405（v6.39，09:28 规矩推广）；
# - 无先验、无语境规则且结构定级为绿色（≥406，郊野）→
#   植被库门未过（gate_failures 新口径）→ 核勘项；
# - 无匹配且结构定级 405 → 无证据默认白，不立项（白色
#   是保守默认、未作任何断言；灌木矛盾面除外，仍立项）。
# 双证据门（契约原文）：仅凭生境（L2）的结果封顶 low 且
# 必带 doubt。林缘黑莓链只用于 OSM 默认白小面（见函数内
# 第 3 段）；BEC 链在 v6.39 起作为断言先验参与裁决（链本身
# 仍为 low 置信、命中面一律入册待实勘终局）。

import sqlite3 as _sqlite3

_VEGDB_CONN = None
_VEG_GRADE_ORDER = [405, 406, 407, 408, 409, 410, 411]
# 知识库区域门（SCHEMA 已知缺口 14：物种表只适用于海岸
# BC 的 CWHdm/CWHxm1/CDFmm）：图心落在不列颠哥伦比亚低
# 地海岸带才启用 BEC 语境，其余地区不查库（结构定级照
# 旧口径，但绿色断言按「库门未过」处理——区域外无库可
# 查时以 region_outside 标记区分，不重复立项，见下）。
_VEGDB_LON = (-123.35, -122.85)
_VEGDB_LAT = (49.15, 49.40)
# UBC 图幅总判定（field_samples 的 batch 行）的声明范围
# 以该图幅图心为锚：新图图心距锚 ≤300 m 视为同一图幅。
_UBC_BATCH_ANCHOR = (49.2606, -123.2460)


def _vegdb_connect():
    global _VEGDB_CONN
    if _VEGDB_CONN is not None:
        return _VEGDB_CONN
    for cand in (Path(__file__).with_name("vegetation-db")
                 / "vegetation.db",
                 Path(__file__).resolve().parent / "vegetation-db"
                 / "vegetation.db"):
        try:
            if cand.exists():
                _VEGDB_CONN = _sqlite3.connect(str(cand))
                _VEGDB_CONN.row_factory = _sqlite3.Row
                return _VEGDB_CONN
        except Exception:
            continue
    return None


def vegdb_lookup(con, *, subzone=None, site_series=None,
                 canopy=None, understory=None, species_form=None):
    """SCHEMA 查询契约的实现（与 vegetation-db/verify_db.py
    的参考实现同语义）：返回 {grade_min, grade_max,
    confidence, evidence_chain, survey_doubt, doubt_reason}。"""
    chain_evidence = []

    def prior_for(term):
        if not term:
            return None
        rows = con.execute(
            "SELECT * FROM grade_priors WHERE subject LIKE ? "
            "AND grade_min IS NOT NULL",
            (f"%{term}%",)).fetchall()
        return rows[0] if rows else None

    if species_form:
        row = prior_for(species_form)
        if row:
            return {
                "grade_min": row["grade_min"],
                "grade_max": row["grade_max"],
                "confidence": row["confidence"],
                "evidence_chain": [
                    f"grade_priors[{row['subject']}] "
                    f"basis={row['evidence_basis']}"],
                "survey_doubt": row["confidence"] == "low",
                "doubt_reason": ("low-confidence prior"
                                 if row["confidence"] == "low"
                                 else ""),
            }
    chain = None
    if subzone and site_series:
        chain = con.execute(
            "SELECT * FROM bec_chains WHERE subzone LIKE ? "
            "AND site_series=? AND expected_understory != ''",
            (f"%{subzone}%", site_series)).fetchone()
    if chain is None and canopy:
        chain = con.execute(
            "SELECT * FROM bec_chains WHERE canopy_context LIKE ? "
            "AND expected_understory != ''",
            (f"%{canopy}%",)).fetchone()
    if chain is not None:
        chain_evidence.append(
            f"bec_chains[{chain['subzone']} "
            f"{chain['site_series']} {chain['series_name']}] "
            f"-> {chain['expected_understory']}")
        if chain["grade_min"] is not None:
            return {
                "grade_min": chain["grade_min"],
                "grade_max": chain["grade_max"],
                "confidence": chain["confidence"],
                "evidence_chain": chain_evidence,
                "survey_doubt": True,
                "doubt_reason": "double-evidence gate: habitat "
                                "(L2) only, density unknown "
                                "until L3/L4 evidence",
            }
        if understory or chain["expected_understory"]:
            row = prior_for(
                understory
                or chain["expected_understory"].split(" ")[0])
            if row:
                chain_evidence.append(
                    f"grade_priors[{row['subject']}] "
                    f"basis={row['evidence_basis']}")
                return {
                    "grade_min": row["grade_min"],
                    "grade_max": row["grade_max"],
                    "confidence": "low",
                    "evidence_chain": chain_evidence,
                    "survey_doubt": True,
                    "doubt_reason": "double-evidence gate: "
                                    "habitat (L2) only, density "
                                    "unknown until L3/L4 "
                                    "evidence",
                }
        return {
            "grade_min": None, "grade_max": None,
            "confidence": "low",
            "evidence_chain": chain_evidence,
            "survey_doubt": True,
            "doubt_reason": "chain matched but no grade is "
                            "stated in the sources for it",
        }
    return {
        "grade_min": None, "grade_max": None,
        "confidence": "none", "evidence_chain": chain_evidence,
        "survey_doubt": True,
        "doubt_reason": "no prior or chain matched — no "
                        "evidence, field judgement required",
    }


def _grade_steps_apart(code, lo, hi):
    """定级 code 与先验区间 [lo, hi] 的级距（区间内 = 0）。"""
    try:
        i = _VEG_GRADE_ORDER.index(int(code))
        a = _VEG_GRADE_ORDER.index(int(lo))
        b = _VEG_GRADE_ORDER.index(int(hi))
    except (ValueError, TypeError):
        return 99
    if a <= i <= b:
        return 0
    return min(abs(i - a), abs(i - b))


def apply_vegdb(canopy_records, osm_records, areas, proj,
                line_coords=(), extra_built_polys=()):
    """植被库裁决 v6.39（就地更新 canopy_records，返回
    (stats, extra_items)）。

    v6.39 重做（规格：reference/v639-design-summary-2026-11-17.md
    第一节）——旧版只组装两个极窄候选（成年抬冠 / 灌木通则），
    绝大多数面「无先验匹配」被库门拦下、由冠层结构定级顶替。
    本版三步：

    1) 语境分区（逐面）：质心在 park 并集内 →「公园」；质心在
       建成区并集内或质心距其 ≤60 m →「城市」；否则「郊野」。
       建成区 kind 以 areas 实际类别为准（classify_area 的产
       出里建成类只有 residential / campus / paved 三种实名，
       commercial/retail/industrial/education/institutional 在
       classify 阶段已分别归入 paved / campus，故并集取实名
       集合，另保留任务书列名以防未来新增同名 kind）。
       语境记入 r["context"]，计数记入 stats.context_counts。
    2) 先验组装扩展：除原两条物种×长法先验外，调用 BEC 链
       （Douglas-fir+hemlock dry/poor → 406–408；Sitka spruce
       floodplain → 408；western hemlock zonal 无 grade、只作
       证据链补充不单独定级），并组装代码内先验——郊野地形
       部位先验（山脊成熟林 405 / 谷底汇水 408 / 低冠密幼林
       408–410，evidence_chain 注明「地形部位先验（v6.39）」
       + 数据来源 HRDEM）与公园语境先验（低灌木低覆盖 → 405）。
    3) 定级断言规则（核心裁决变更）：
       - 先验命中且与结构级相差 ≥2 级 → 图面等级改从先验
         （取先验区间内距结构级最近值），不再让冠层默认顶替；
         相差 ≤1 级保留结构级（settled 口径不变）。
       - ≥408 的断言必须有灌木层证据（mean_shrub ≥0.35）或
         一条覆盖该等级的先验或实勘证据；仅凭冠层结构的定级
         封顶 406（stats.cap_applied 计数）。
       - 城市语境冠层单证据面（无先验、无灌木层证据）默认
         405（Lijian 2026-11-17 09:28 规矩由校园推广至一般
         建成区），不立项（同 white_no_match 口径）；灌木证据
         /先验推翻城市默认的面必须入册（survey_emit=True）。
       - 实勘 gold/batch 覆盖最先执行，逻辑不变。

    入册口径（22:52 规则）不变：单证据/低置信定级仍
    survey_emit=True 并写 predicted / predict_basis。
    stats 新增 ignition / ignition_rate / context_counts /
    context_defaulted / cap_applied；旧键保留，gate_failures
    语义改为「无先验、无语境规则、仅冠层结构定级（绿色）」
    的面数（操作化：无先验点火、语境为郊野、最终 ≥406）。
    extra_items：OSM 无证据默认白林地与林缘黑莓链先验冲突
    的核查项（预建项 dict，交 build_survey_items 并入）。
    每条 canopy 记录新增字段：db、survey_emit、predicted /
    predict_basis、field_override、context、prior_ignited、
    cap_applied、context_defaulted。
    """
    stats = {"stands": len(canopy_records), "db_available": False,
             "field_gold": 0, "field_batch": 0, "settled": 0,
             "conflicts": 0, "gate_failures": 0,
             "white_no_match": 0, "region_outside": 0,
             "osm_conflicts": 0, "single_source": 0,
             "white_shrub_conflict": 0,
             "ignition": 0, "ignition_rate": 0.0,
             "context_counts": {"公园": 0, "城市": 0, "郊野": 0},
             "context_defaulted": 0, "cap_applied": 0}
    # ---- 语境并集（逐面分区用；areas 实际 kind 名）----
    _BUILT_KINDS = {"residential", "commercial", "retail",
                    "industrial", "campus", "paved", "education",
                    "institutional"}
    park_union = built_union = water_union = None
    open_union = None
    try:
        _pp = [p for k, p in areas if k == "park"]
        park_union = unary_union(_pp) if _pp else None
    except Exception:
        park_union = None
    try:
        # 开阔面证据并集（v6.40，Camosun 复拆 §4）：OSM 开
        # 阔地（401，pitch/草地等地表覆盖面）本身即「地面
        # 开阔」的测绘断言，冠层投影不得无证据地覆盖它。
        _op = [p for k, p in areas if k == "open"]
        open_union = unary_union(_op) if _op else None
    except Exception:
        open_union = None
    try:
        _bp = [p for k, p in areas if k in _BUILT_KINDS]
        # v6.40：extra_built_polys = 被取消涂紫的住宅面（穿行/
        # 否决/碎片）——紫取消后它们已不在 areas 里，但街区
        # 语境仍在，必须进建成区并集，否则其上冠层被误判
        # 郊野语境、按结构涂成连续绿（评审第 3 条根因）。
        _bp += [p for p in (extra_built_polys or ())
                if p is not None and not p.is_empty]
        built_union = unary_union(_bp) if _bp else None
    except Exception:
        built_union = None
    try:
        _wp = [p for k, p in areas if k == "water"]
        water_union = unary_union(_wp) if _wp else None
    except Exception:
        water_union = None

    def _context_for(poly):
        try:
            c = poly.centroid
            if park_union is not None and park_union.covers(c):
                return "公园"
            if built_union is not None and (
                    built_union.covers(c)
                    or float(c.distance(built_union)) <= 60.0):
                return "城市"
        except Exception:
            pass
        return "郊野"

    for r in canopy_records:
        r["context"] = _context_for(r["poly"])
        stats["context_counts"][r["context"]] += 1
        r["prior_ignited"] = False
        r["cap_applied"] = False
        r["context_defaulted"] = False
        if r.get("mean_wet") is None:
            r["mean_wet"] = 0.0
    con = _vegdb_connect()
    if con is None:
        for r in canopy_records:
            r["survey_emit"] = True
        return stats, []
    stats["db_available"] = True
    lat0, lon0 = proj.lat0, proj.lon0
    in_region = _VEGDB_LON[0] <= lon0 <= _VEGDB_LON[1] \
        and _VEGDB_LAT[0] <= lat0 <= _VEGDB_LAT[1]
    subzone = "CWHdm" if in_region else None
    # ---- 实勘样本（field_samples）----
    gold_pts = []           # (x, y, field_grade, sample_id)
    batch_active = False
    try:
        for row in con.execute("SELECT * FROM field_samples"):
            if row["lat"] is not None and row["lon"] is not None \
                    and "gold" in (row["evidence_class"] or ""):
                gx, gy = proj(float(row["lat"]),
                              float(row["lon"]))
                gold_pts.append((gx, gy, int(row["field_grade"]),
                                 row["sample_id"]))
            if row["sample_id"].startswith("batch") \
                    and abs(lat0 - _UBC_BATCH_ANCHOR[0]) < 0.003 \
                    and abs(lon0 - _UBC_BATCH_ANCHOR[1]) < 0.003:
                batch_active = True
    except Exception:
        gold_pts, batch_active = [], False
    # ---- 库查询缓存（同一术语结果与面无关，查一次）----
    _db_cache = {}

    def _lookup(**kw):
        key = tuple(sorted(kw.items()))
        if key not in _db_cache:
            try:
                _db_cache[key] = vegdb_lookup(con, **kw)
            except Exception:
                _db_cache[key] = {"grade_min": None,
                                  "grade_max": None,
                                  "confidence": "none",
                                  "evidence_chain": [],
                                  "survey_doubt": True,
                                  "doubt_reason": "lookup failed"}
        return _db_cache[key]

    # western hemlock zonal 链无 grade：只取证据链作补充，
    # 永不进候选、永不单独定级（任务书口径）。
    zonal_chain = []
    if subzone:
        _z = _lookup(canopy="western hemlock zonal")
        zonal_chain = list(_z.get("evidence_chain") or [])
    # ---- 林缘语境（距开阔面/道路 ≤60 m，林缘深度规则）----
    open_union = None
    try:
        parts = [p for k, p in areas
                 if k in ("open", "park", "paved", "water",
                          "sand", "campus")]
        if line_coords:
            parts = parts + [LineString(c).buffer(1.0)
                             for c in line_coords if len(c) >= 2]
        if parts:
            open_union = unary_union(parts)
    except Exception:
        open_union = None

    def _is_edge(poly):
        if open_union is None:
            return False
        try:
            return float(poly.distance(open_union)) <= 60.0
        except Exception:
            return False

    kind_by_code = {v: k for k, v in VEG_ISOM.items()}
    extra_items = []
    # 实勘金样本归属（v6.48 合并批次收紧）：旧口径「质心
    # 距样本 ≤150 m 的面全翻」——QE 落库后覆盖 57 面、把
    # 邻近林分一并拖翻（深绿命中 40.8%→21.9%、405 误报
    # 4.1%→11.0% 的主因）。新口径：样本只覆盖**包含该点
    # 的那个面**；点不落在任何冠层面上时（样本打在园床
    # 等非冠层面），退而覆盖距点 ≤25 m 的最近面；再远
    # 不覆盖。一面被多样本命中时取距点最近者。
    _gold_assign = {}
    for gx, gy, ggrade, sid in gold_pts:
        _best, _best_d = None, None
        for _ri, _rr in enumerate(canopy_records):
            try:
                if _rr["poly"].covers(Point(gx, gy)):
                    _d = 0.0
                else:
                    _d = float(_rr["poly"].distance(
                        Point(gx, gy)))
                    if _d > 25.0:
                        continue
            except Exception:
                continue
            if _best_d is None or _d < _best_d:
                _best, _best_d = _ri, _d
        if _best is not None:
            if _best not in _gold_assign or \
                    _best_d < _gold_assign[_best][2]:
                _gold_assign[_best] = (ggrade, sid, _best_d)
    for _ri, r in enumerate(canopy_records):
        r["field_override"] = None
        code = VEG_ISOM[r["kind"]]
        c = r["poly"].centroid
        # 1) 实勘覆盖（最新层，永不被先验覆盖）
        _gold = None
        if _ri in _gold_assign:
            _ggrade, _sid, _gd = _gold_assign[_ri]
            _gold = (_ggrade, _sid)
        if _gold is not None:
            ggrade, sid = _gold
            r["kind"] = kind_by_code[ggrade]
            r["field_override"] = "gold"
            r["confidence"] = "medium"
            r["db"] = {
                "grade_min": ggrade, "grade_max": ggrade,
                "confidence": "medium",
                "evidence_chain": [
                    f"field_samples[{sid}]（gold：逐项实地判"
                    f"读 {ggrade}，覆盖发电机先验）"],
                "survey_doubt": False, "doubt_reason": ""}
            r["evidence"] += f"；实勘金样本 {sid} 覆盖 → {ggrade}"
            r["survey_emit"] = False
            stats["field_gold"] += 1
            continue
        if batch_active:
            r["kind"] = kind_by_code[405]
            r["field_override"] = "batch"
            r["confidence"] = "medium"
            r["db"] = {
                "grade_min": 405, "grade_max": 405,
                "confidence": "medium",
                "evidence_chain": [
                    "field_samples[batch-determination-"
                    "2026-11-16]（surveyor-generalized：UBC "
                    "图幅总判定『绿地为可奔跑通过』，范围 = 本"
                    "图幅全部未判植被项）"],
                "survey_doubt": False, "doubt_reason": ""}
            r["evidence"] += "；实勘总判定覆盖（2026-11-16 " \
                             "UBC 实勘，surveyor-generalized）" \
                             "→ 405"
            r["survey_emit"] = False
            stats["field_batch"] += 1
            continue
        # 2) 组装先验候选（v6.39 扩展点火面）
        _h = float(r.get("mean_height") or 0.0)
        _s = float(r.get("mean_shrub") or 0.0)
        _f = float(r.get("mean_frac") or 0.0)
        _wet = float(r.get("mean_wet") or 0.0)
        _ctx = r["context"]
        cands = []          # {src, lo, hi, conf, chain, db}

        def _add_db(src, res):
            if res and res.get("grade_min") is not None:
                cands.append({
                    "src": src, "lo": int(res["grade_min"]),
                    "hi": int(res["grade_max"]),
                    "conf": res.get("confidence", "low"),
                    "chain": list(res.get("evidence_chain") or []),
                    "db": True})

        def _add_code(src, lo, hi, chain_text):
            cands.append({"src": src, "lo": lo, "hi": hi,
                          "conf": "low", "chain": [chain_text],
                          "db": False})

        _db_hit = False
        if subzone:
            if _h >= 24 and _s <= 0.10 and _f >= 0.70:
                _add_db("form", _lookup(species_form="成年抬冠"))
            if _s >= 0.60:
                _add_db("shrub", _lookup(species_form="灌木类通则"))
            if _h >= 16 and 0.10 < _s <= 0.45:
                _add_db("bec_df", _lookup(
                    canopy="Douglas-fir + hemlock, dry/poor"))
            _near_water = _wet <= -3.0
            if not _near_water and water_union is not None:
                try:
                    _near_water = float(
                        r["poly"].distance(water_union)) <= 30.0
                except Exception:
                    _near_water = False
            if _near_water:
                _add_db("bec_ss", _lookup(
                    canopy="Sitka spruce floodplain"))
            _db_hit = any(cd["db"] for cd in cands)
        # 地形部位先验（郊野；代码内先验，Sumas 候选 1）
        if _ctx == "郊野":
            if _wet >= 3.0 and _h >= 20 and _s <= 0.25:
                _add_code(
                    "terrain_ridge", 405, 405,
                    "地形部位先验（v6.39）：山脊/高位成熟林 → "
                    f"405（mean_wet {_wet:+.1f} m ≥+3、冠高 "
                    f"{_h:.0f} m ≥20、灌木层 {_s:.0%} ≤25%）；"
                    "数据来源 HRDEM（相对地势/冠高/灌木层）")
            if _wet <= -3.0:
                _add_code(
                    "terrain_valley", 408, 408,
                    "地形部位先验（v6.39）：谷底/汇水部位 → "
                    f"408（mean_wet {_wet:+.1f} m ≤−3；三叶莓"
                    "（salmonberry）湿地链佐证：湿、富氮部位"
                    "林下三叶莓密丛 408）；数据来源 HRDEM"
                    "（相对地势）+ BEC 伴生链")
            if 4.0 <= _h <= 14.0 and _f >= 0.75 and _s >= 0.30:
                _add_code(
                    "terrain_young", 408, 410,
                    "地形部位先验（v6.39）：低冠密幼林 → "
                    f"408–410（冠高 {_h:.0f} m ∈[4,14]、覆盖"
                    f"率 {_f:.0%} ≥75%、灌木层 {_s:.0%} ≥30%；"
                    "云杉幼龄/开阔先验，采伐迹地/扰动再生代理）；"
                    "数据来源 HRDEM（冠高/覆盖率/灌木层）")
        # 公园语境先验：低灌木低覆盖 → 405（林内空地/散树
        # 草坪口径），禁止全园单一回退档；s ≥0.50 时保留
        # 408 级断言资格（灌木层证据本身已构成推翻依据，
        # 不另造等级，见下方断言规则）。
        _park_ctx = False
        if _ctx == "公园" and _s < 0.20 and _f < 0.70:
            _add_code(
                "park_open", 405, 405,
                "公园语境先验（v6.39）：公园内低灌木低覆盖面 "
                f"→ 405（灌木层 {_s:.0%} <20%、覆盖率 "
                f"{_f:.0%} <70%；林内空地/散树草坪口径，禁止"
                "全园单一回退档）")
            _park_ctx = True
        if cands:
            stats["ignition"] += 1
            r["prior_ignited"] = True
        if not _db_hit and not in_region:
            stats["region_outside"] += 1
        # 3) 裁决：选距结构级最近的先验（同距按组装顺序）
        sel = None
        apart = None
        for cd in cands:
            _ap = _grade_steps_apart(code, cd["lo"], cd["hi"])
            if apart is None or _ap < apart:
                sel, apart = cd, _ap
        shrub_ev = _s >= 0.35

        def _asserts(grade):
            return any(cd["lo"] <= grade <= cd["hi"]
                       for cd in cands)

        final = code
        takeover = False
        if sel is not None and apart >= 2:
            # 先验与结构相差 ≥2 级：图面改从先验，取区间内
            # 距结构级最近值（v6.39 核心变更，不再顶替回退）
            final = sel["lo"] if code < sel["lo"] else sel["hi"]
            takeover = True
            stats["conflicts"] += 1
        elif sel is not None:
            stats["settled"] += 1
            if sel["src"] in ("form", "shrub"):
                # 同源（冠层指标触发）不算双证据（规则 6）
                stats["single_source"] += 1
        # 城市语境默认：冠层单证据（无先验断言覆盖 406+、
        # 无灌木证据）→ 405。v6.40 强化：旧条件要求「完全
        # 无先验候选」，有弱先验（不覆盖 406）时默认不点
        # 火、再被断言封顶留 406——建成区照样绿洗（Camosun
        # 学校操场窗实测）。现口径：先验断言覆盖 ≥406 才
        # 算有据，余者一律默认 405（09:28 定规：推翻只认
        # 灌木层/实勘证据）。
        urban_defaulted = False
        if _ctx == "城市" and not shrub_ev and not _asserts(406):
            final = 405
            urban_defaulted = True
        # 开阔面证据规则（v6.40，Camosun 复拆 §4）：冠层面
        # 过半压在 OSM 开阔地（401 面）上、无灌木证据、无
        # 覆盖现级的先验断言 → 开阔面本身即证据，定 405。
        open_defaulted = False
        if not shrub_ev and not _asserts(final) \
                and open_union is not None:
            try:
                _ov = r["poly"].intersection(open_union).area
            except Exception:
                _ov = 0.0
            if r["poly"].area > 0 and _ov >= 0.5 * r["poly"].area:
                final = 405
                open_defaulted = True
                stats["open_defaulted"] = \
                    stats.get("open_defaulted", 0) + 1
        # 408 断言规则：≥408 须灌木证据或覆盖该级的先验
        capped = False
        if final >= 408 and not shrub_ev and not _asserts(final):
            final = 406
            capped = True
            r["cap_applied"] = True
            stats["cap_applied"] += 1
        # 公园语境先验定案 405 计语境默认（与城市默认同册）
        park_defaulted = bool(_park_ctx and final == 405
                              and not urban_defaulted)
        if urban_defaulted or park_defaulted or open_defaulted:
            r["context_defaulted"] = True
            stats["context_defaulted"] += 1
        if final != code and final in kind_by_code:
            r["kind"] = kind_by_code[final]
        _chains = []
        for cd in cands:
            _chains.extend(cd["chain"])
        if zonal_chain:
            _chains = _chains + ["证据链补充（无 grade，不单独"
                                 "定级）：" + zonal_chain[0]] \
                if zonal_chain else _chains
        _chain_str = "；".join(_chains)
        r["db"] = {
            "grade_min": sel["lo"] if sel else None,
            "grade_max": sel["hi"] if sel else None,
            "confidence": sel["conf"] if sel else "none",
            "evidence_chain": _chains,
            "survey_doubt": True,
            "doubt_reason": ("" if sel else
                             "no prior or chain matched"),
        }
        r["evidence"] += (
            f"；植被库裁决 v6.39：语境={_ctx}，结构定级 {code}"
            + (f"，先验 {sel['lo']}–{sel['hi']}（{sel['src']}，"
               f"相差 {apart} 级）" if sel else "，无先验点火")
            + (f"，图面改从先验 → {final}" if takeover else "")
            + ("，城市语境冠层单证据默认 → 405"
               if urban_defaulted else "")
            + ("，开阔面证据（过半压 OSM 开阔地、无灌木/"
               "先验证据）→ 405" if open_defaulted else "")
            + ("，≥408 无灌木/先验证据，断言封顶 → 406"
               if capped else "")
            + f"，图面定级 {final}")
        # 4) 入册口径（22:52 不变）与预判三元组
        if urban_defaulted:
            # 城市默认 405 不立项（同 white_no_match 口径）；
            # s ≥0.35 的面有灌木证据、不走本分支（见下方
            # 判白矛盾分支），仍立项。
            r["survey_emit"] = False
            r["predicted"] = "405（城市语境默认）"
            r["predict_basis"] = (
                "城市语境（质心在建成区并集内或距其 ≤60 m）且"
                "冠层单证据（无先验点火、灌木层 <0.35）：按 "
                "Lijian 2026-11-17 09:28 规矩推广，城市大冠"
                "默认 405；不立项（同无先验默认白口径）")
            stats["white_no_match"] += 1
        elif open_defaulted:
            # 开阔面证据默认 405 不立项（同城市默认口径）
            r["survey_emit"] = False
            r["predicted"] = "405（开阔面证据默认）"
            r["predict_basis"] = (
                "冠层面过半压在 OSM 开阔地（401 面）上且无"
                "灌木层证据、无覆盖该级的先验断言：开阔面"
                "本身即开阔证据（Camosun 复拆 §4 规则，"
                "v6.40），冠层投影不定级；不立项")
            stats["white_no_match"] += 1
        elif final == 405 and not cands:
            if shrub_ev:
                r["survey_emit"] = True
                r["predicted"] = "405（结构判白，待核）"
                r["predict_basis"] = (
                    "冠层结构判 405（可奔跑），但灌木层信号偏"
                    "高（≥0.35），与判白矛盾；无匹配先验——"
                    "颜色有顾虑，实勘终局（Lijian 2026-11-16："
                    "有顾虑必入清单）")
                stats["white_shrub_conflict"] += 1
            else:
                r["survey_emit"] = False
                stats["white_no_match"] += 1
        else:
            r["survey_emit"] = True
            if takeover:
                r["predicted"] = (
                    f"{sel['lo']}–{sel['hi']}（先验定级，"
                    "v6.39 图面已改从先验）")
                r["predict_basis"] = (
                    f"先验与结构定级 {code} 相差 {apart} 级"
                    f"（≥2 级）：按 v6.39 裁决图面改从先验，"
                    f"取区间内距结构级最近值 {final}。证据链："
                    f"{_chain_str}；结构证据：{r['evidence']}")
            elif capped:
                r["predicted"] = f"{final}（408 断言规则封顶）"
                r["predict_basis"] = (
                    f"结构定级 {code} ≥408，但无灌木层证据"
                    f"（{_s:.0%} <35%）且无覆盖该等级的先验"
                    "断言：按 v6.39 断言规则封顶 406，单一冠层"
                    "证据定级入清单待实勘"
                    + (f"；已有先验（不覆盖 {code}）："
                       f"{_chain_str}" if _chain_str else
                       "；无先验点火"))
                if _ctx == "郊野" and not cands:
                    stats["gate_failures"] += 1
            elif sel is not None:
                r["predicted"] = f"{final}（结构定级，先验一致）"
                r["predict_basis"] = (
                    f"结构定级 {final} 与先验 {sel['lo']}–"
                    f"{sel['hi']} 相差 {apart} 级（≤1），保留"
                    "结构级；先验多由冠层指标触发、与结构同源"
                    "或为 L2 链——单一证据定级必入清单"
                    f"（Lijian 22:52）。证据链：{_chain_str}")
                r["confidence"] = "low"
            elif _ctx == "城市":
                # 灌木证据推翻城市默认 405：推翻须入册（本分支
                # 即入册），图面按结构级（≥408 时灌木证据同时
                # 满足断言规则）。
                r["predicted"] = (
                    f"{final}（灌木层证据推翻城市默认）")
                r["predict_basis"] = (
                    f"城市语境本默认 405，但灌木层 {_s:.0%} "
                    "≥35% 构成推翻证据（Lijian 09:28 规矩：仅"
                    "灌木证据/先验可推翻）：图面按结构定级 "
                    f"{final}，推翻入册待实勘确认；无先验点火")
            elif _ctx == "公园":
                r["predicted"] = f"{final}（公园语境结构定级）"
                r["predict_basis"] = (
                    "公园语境按林分结构分异定级（不适用城市大"
                    "冠默认、不许全园单一回退档）；无先验点火，"
                    f"灌木层 {_s:.0%}、覆盖率 {_f:.0%}、相对"
                    f"地势 {_wet:+.1f} m，单一证据入清单")
            else:
                r["predicted"] = f"{final}（HRDEM 结构定级）"
                r["predict_basis"] = (
                    "结构定级仅凭遥感林冠结构；无先验点火、无"
                    "语境规则适用（郊野），绿色断言未经第二证"
                    "据核对（v6.39 库门未过口径）")
                if final >= 406:
                    stats["gate_failures"] += 1
    # 3) OSM 无证据默认白林地 × 林缘链先验（只查林缘黑莓
    #    链这一条可由几何定案的 L2 链）。实勘总判定激活时
    #    整段跳过：总判定范围 = 本图幅全部未判植被项，
    #    OSM 默认白林地同在其内，不再另立冲突项。
    if subzone and not batch_active:
        for rec in osm_records:
            if rec.get("key") != "osm_forest_plain":
                continue
            if not _is_edge(rec["poly"]):
                continue
            # 只问边缘主导的小面：大面林地的内部不是林缘
            # 生境，林缘链先验不适用于整面（v6.37 首测有
            # 28.8 km² 的公园林地被误立项）
            if rec["area"] >= 5000:
                continue
            res = vegdb_lookup(con, canopy="开阔边缘")
            if res["grade_min"] is None:
                continue
            cc = rec["poly"].centroid
            lat, lon = proj.inverse(cc.x, cc.y)
            extra_items.append({
                "type": "植被定级（默认白 × 植被库先验冲突）",
                "lat": round(lat, 5), "lon": round(lon, 5),
                "grade": "林地 405（无证据默认白）",
                "area_m2": round(rec["area"]),
                "confidence": "low", "priority": "普通",
                "predicted": (f"{res['grade_min']}–"
                              f"{res['grade_max']}（植被库先验）"),
                "predict_basis": "；".join(res["evidence_chain"])
                                 + "；本地块距开阔边缘 ≤60 m，"
                                   "OSM 仅有林地边界、无密度/"
                                   "通行性标注（默认 405）",
                "evidence": rec["evidence"],
                "reason": "默认白与林缘黑莓链先验冲突：林缘"
                          "开阔地带喜马拉雅黑莓可成 410 荆棘"
                          "带；请实勘林缘 30–60 m 带内的实际"
                          "通行性后定级",
            })
            stats["osm_conflicts"] += 1
    if stats["stands"]:
        stats["ignition_rate"] = round(
            stats["ignition"] / stats["stands"], 4)
    return stats, extra_items
