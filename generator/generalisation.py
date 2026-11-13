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
from pathlib import Path

import numpy as np
import shapely
from shapely.geometry import LineString, Polygon, box as _shp_box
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
            "mean_height": height, "priority": priority,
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
            "area": float(poly.area), "mean_frac": None,
            "priority": "普通",
        })
    return records


def forest_builtup(areas, area_meta, buildings, feature_pts):
    """林地图式（1:10000）的建成区画法（v6.19）。

    问题：居民区在 OSM 里逐栋有建筑，1:10000 林地图照短距离
    画法逐栋上图 → 满图黑点、不可读（McCartney 对照实测）。
    林地图式口径：建成区只画底色 + 主路网，大地物保留。

    判定（写死）：
    - 建成区范围 = OSM paved 面（landuse=residential 等的
      classify 结果）∪ 建筑密度推定面（100 m 格内 ≥8 栋建筑
      的格、外扩 15 m 粘合）——后者补 OSM 没标 landuse 的小区；
    - 建成区内面积 <400 m² 的建筑抑制不画（≥400 m² 的学校、
      大型建筑是导航地物，保留）；
    - 推定面以 paved 类别追加进 areas（渲染为建成区底色），
      并进核勘清单（低可信）；落在建成区内的「建筑角」候选
      特征点一并去掉，免得路线把点设在图上不存在的建筑上。
    返回 (areas, area_meta, buildings, feature_pts,
          derived_faces, suppressed_count)。
    """
    paved_parts = [p for k, p in areas if k in ("paved", "residential")]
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
    kept, suppressed = [], 0
    for b in buildings:
        try:
            inside = builtup.contains(b.centroid)
        except Exception:
            inside = False
        if inside and b.area < BUILTUP_KEEP_AREA:
            suppressed += 1
        else:
            kept.append(b)
    new_pts = []
    for x, y, desc in feature_pts:
        if desc.startswith("建筑"):
            try:
                from shapely.geometry import Point as _Pt
                if builtup.contains(_Pt(x, y)):
                    continue
            except Exception:
                pass
        new_pts.append((x, y, desc))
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
    return areas, area_meta, kept, new_pts, derived_faces, suppressed


def infer_sprint_residential(areas, area_meta, buildings):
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
    返回 (areas, area_meta, faces)。
    """
    if not buildings:
        return areas, area_meta, []
    counts = {}
    for b in buildings:
        c = b.centroid
        key = (math.floor(c.x / BUILTUP_CELL),
               math.floor(c.y / BUILTUP_CELL))
        counts[key] = counts.get(key, 0) + 1
    hot = [(i, j) for (i, j), n in counts.items()
           if n >= BUILTUP_MIN_BUILDINGS]
    if not hot:
        return areas, area_meta, []
    try:
        derived = unary_union([
            _shp_box(i * BUILTUP_CELL, j * BUILTUP_CELL,
                     (i + 1) * BUILTUP_CELL, (j + 1) * BUILTUP_CELL)
            for i, j in hot]).buffer(BUILTUP_BUFFER)
        if not derived.is_valid:
            derived = derived.buffer(0)
        cover = [p for k, p in areas
                 if k in ("residential", "paved", "park", "water",
                          "marsh")]
        if cover:
            derived = derived.difference(unary_union(cover))
            if not derived.is_valid:
                derived = derived.buffer(0)
    except Exception:
        return areas, area_meta, []
    if derived is None or derived.is_empty:
        return areas, area_meta, []
    subs = list(derived.geoms) if hasattr(derived, "geoms") \
        and derived.geom_type == "MultiPolygon" else [derived]
    faces = []
    for sp in subs:
        if sp.is_empty or sp.area < 500:
            continue
        areas = areas + [("residential", sp)]
        area_meta = area_meta + [{
            "evidence": "建筑密度推断住宅地（100 m 格 ≥8 栋）",
            "confidence": "low", "key": "derived_residential"}]
        faces.append(sp)
    return areas, area_meta, faces


def build_survey_items(canopy_records, weak_roads, landform_pts,
                       derived_faces, proj, rock_candidates=(),
                       suspect_areas=()):
    """汇总核勘清单条目（只记录、不改图面）。

    canopy_records：grade_canopy_faces 的输出（全部低可信）；
    weak_roads：[(road_meta, coords)]——六级分类⑥疑似路径
    （OSM 小径但无 surface/width/trail_visibility 任一标签，
    organise 标记 weak，口径与 v6.19 一致、不重复计数）；
    landform_pts：DEM 推测的地形特征 (x, y, 描述[, 全周判读
    verdict])——带 verdict 时按 IOF 全周口径区分小丘/山嘴、
    凹地/浅洼（v6.23）；
    derived_faces：建筑密度推定的建成区面；
    rock_candidates：extract_rock_candidates 的输出（v6.20，
    DTM 坡度/曲率推断的岩石/峭壁候选，未绘制为符号）。
    返回 (items, aggregated)：小于 SURVEY_MIN_FACE_AREA 的
    林冠碎面不逐项列，汇总进 aggregated。
    """
    items = []
    small_n, small_area = 0, 0.0
    for r in canopy_records:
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
    for meta, coords in weak_roads:
        if len(coords) < 2:
            continue
        length = sum(math.dist(a, b)
                     for a, b in zip(coords, coords[1:]))
        if length < 30:
            continue
        mx, my = coords[len(coords) // 2]
        lat, lon = proj.inverse(mx, my)
        items.append({
            "type": "疑似路径（⑥级，弱标签）",
            "lat": round(lat, 5), "lon": round(lon, 5),
            "grade": "道路六级分类 ⑥疑似路径"
                     f"（highway={meta.get('highway', 'path')}）",
            "length_m": round(length),
            "confidence": "low", "priority": "普通",
            "evidence": "OSM 仅有 highway 类别，无 surface / width "
                        "/ trail_visibility 标签",
            "reason": "宽度、路面与清晰度未核实；请实勘确认是否"
                      "存在、是否可通行",
        })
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
    items.sort(key=lambda it: (it["priority"] != "高",
                               it["type"]))
    aggregated = {"small_canopy_faces": small_n,
                  "small_canopy_area_m2": round(small_area)}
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
# 道路与小径六级分类（v6.20，用户优先级表 P1）
# ============================================================
# 背景（评审第五节）：不能仅凭 OSM 的 highway 标签判断路径的
# 宽度、清晰度与可通行性——同一条 highway=path 可能是公园大道
# 也可能是荆棘里的兽径。六级分类按「导航可读性 + 证据强度」
# 给每段路定级，图面线型按 ISOM/ISSprOM 既有体系分级表达
# （线型表在 orienteering_map.LEVEL_STYLE），⑥级（无证据的
# 疑似路径）同时进核勘清单——与 organise 的 weak 标记同口径
# （小径类且无 surface/width/trail_visibility 任一标签），
# 与 v6.19 的弱标签小径项是同一批，不重复计数。
#
# 定级规则（写死，顺序即优先级，先命中先算）：
#   1. disused/abandoned=yes，或 access=no/private → ⑤
#      （已知受限/废弃，证据强于下位规则）；
#   2. 汽车道路类 highway（motorway…living_street）→ ①；
#   3. trail_visibility=bad/horrible/no → ④（绘图者明示难辨）；
#   4. weak（小径类无 surface/width/trail_visibility 任一
#      标签）→ ⑥；
#   5. pedestrian，或 width ≥2 m → ②；
#   6. track：tracktype=grade4/grade5 → ④，其余 → ②
#      （track 本义即车辆土路，宽阔步道级）；
#   7. sac_scale 为高山级（mountain_hiking 及以上）→ ④；
#   8. 其余小径 → ③。
# 注意 tracktype/sac_scale 不在 weak 的证据集内（与 v6.19
# 清单口径严格一致）：只有 tracktype 而别无标签的 track
# 仍是⑥——清单合并口径优先于分类直觉，此点如实记录。

ROAD_LEVEL_CN = {1: "①汽车道路", 2: "②宽阔步道", 3: "③普通小径",
                 4: "④不明显的小径", 5: "⑤可能无法通行",
                 6: "⑥疑似路径（待核勘）"}
_VEHICLE_HW = {"motorway", "trunk", "primary", "secondary",
               "tertiary", "residential", "unclassified",
               "service", "living_street"}
_ROUGH_SAC = {"mountain_hiking", "demanding_mountain_hiking",
              "alpine_hiking", "demanding_alpine_hiking",
              "difficult_alpine_hiking"}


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


def classify_road_level(meta):
    """单段道路的六级定级（规则见本节头注，顺序即优先级）。"""
    hw = (meta or {}).get("highway")
    if not hw:
        return 3
    if meta.get("disused") in ("yes", "true") \
            or meta.get("abandoned") in ("yes", "true"):
        return 5
    if meta.get("access") in ("no", "private"):
        return 5
    if hw in _VEHICLE_HW:
        return 1
    if meta.get("trail_visibility") in ("bad", "horrible", "no"):
        return 4
    if meta.get("weak"):
        return 6
    if hw == "pedestrian":
        return 2
    w = _parse_width(meta.get("width"))
    if w is not None and w >= 2.0:
        return 2
    if hw == "track":
        return 4 if meta.get("tracktype") in ("grade4", "grade5") \
            else 2
    if meta.get("sac_scale") in _ROUGH_SAC:
        return 4
    return 3


def classify_road_levels(road_meta):
    """与 roads 平行的 road_meta 列表 → 六级等级列表（同序）。"""
    return [classify_road_level(m) for m in road_meta]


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
                        water_union=None):
    """等高线综合主入口（规则见本节头注）。

    elev：(xs, ys, grid) 原始高程；break_lines：[(coords,
    路面半宽 m)]，陡坡区等高线在这些线处断开让位。
    """
    xs = np.asarray(elev[0], dtype=float)
    ys = np.asarray(elev[1], dtype=float)
    grid = np.asarray(elev[2], dtype=float)
    mm = scale / 1000.0                    # 1 mm 纸面 = 地面米数
    stats = {"lines_before": 0, "lines_after": 0,
             "length_before_m": 0.0, "length_after_m": 0.0,
             "dropped_loops": 0, "dropped_frags": 0,
             "breaks": 0, "break_removed_m": 0.0, "fallbacks": 0,
             "dev_mean_m": None, "dev_p95_m": None,
             "dev_max_m": None, "dev_over_cap_share": None,
             "retained_share": None,
             "dev_cap_mm": CONTOUR_DEV_CAP_MM,
             "tol_mm": CONTOUR_TOL_MM}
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
                         < CONTOUR_BREAK_SPACING_MM)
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
            if closed:
                try:
                    a = Polygon(seg).area
                except Exception:
                    a = 0.0
                if a < CONTOUR_MIN_LOOP_AREA \
                        or L0 < CONTOUR_MIN_LOOP_PERIM:
                    stats["dropped_loops"] += 1
                    continue
            elif L0 < CONTOUR_MIN_SEG_LEN:
                stats["dropped_frags"] += 1
                continue
            # 抽稀（Douglas-Peucker）；失败/塌缩回退原线
            coords = seg
            try:
                simp = LineString(seg).simplify(tol)
                if simp.geom_type == "LineString" \
                        and not simp.is_empty \
                        and len(simp.coords) >= 2:
                    coords = [(float(x), float(y))
                              for x, y in simp.coords]
                    if closed and coords[0] != coords[-1]:
                        coords.append(coords[0])
            except Exception:
                coords = seg
            if _line_len(coords) < CONTOUR_MIN_SEG_LEN and not closed:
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
                if len(d) and float(d.max()) > cap and bsegs:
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
                    if Polygon(seg).area < CONTOUR_MIN_LOOP_AREA:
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
        _thr = 2.6
        _picked = _select(_thr)
        while sum(_line_len(s) for s in _picked) \
                > FORM_MAX_SHARE * _full_len and _thr < 4.0:
            _thr += 0.5
            _picked = _select(_thr)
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
        for key in ("mean_frac", "mean_shrub", "mean_height"):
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
