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
import os
import re
import time
from pathlib import Path

import numpy as np
import shapely
from shapely.geometry import (LineString, Point, Polygon,
                               box as _shp_box)
from shapely.ops import unary_union

import governance as _gov
import kind_sets as _ks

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
    # 治理 G1（v6.66）：配对消费经 paired() 唯一入口。
    # prefix 契约——forest 口径 meta 只覆盖 organise 源面
    # 前缀、尾部派生面无证据记录是明示语义（main 消费前
    # validate_prefix/validate_carried 已按 style 裁决
    # strict/prefix）；此处守 meta 过长与同数异序换位，
    # 不许裸 zip 静默截断/错配佐证面。
    for (kind, poly), meta in _gov.paired(
            areas, area_meta, "grade_canopy_faces",
            contract="prefix"):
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
    # 治理 G1（v6.66）：同 grade_canopy_faces——prefix
    # 契约经 paired() 消费，meta 过长/换位具名报错，
    # 不裸 zip 静默丢尾部植被面记录。
    for (kind, poly), meta in _gov.paired(
            areas, area_meta, "osm_veg_records",
            contract="prefix"):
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
                   if k in ("paved", "residential") + _ks.CAMPUS_CONTAINER_KINDS]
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
            # 治理 G1（v6.66）：经 append_pair 同步追加。
            # 本函数只在 forest 口径调用、入参常为 prefix
            # （meta 短于 areas）；旧「两表各追加一条」把
            # 派生面 meta 错配到前缀后第一个旧面上、派生
            # 面反无 meta，且未打标使 validate_prefix
            # 放行、stamp 随即合法化。append_pair 先以
            # None 补齐前缀再追加，两表恢复 strict。
            areas, area_meta = _gov.append_pair(
                areas, area_meta, ("paved", sp), {
                    "evidence": "建筑密度推断建成区（100 m 格 ≥8 栋）",
                    "confidence": "low",
                    "key": "derived_builtup"},
                "forest_builtup 派生建成区面")
            derived_faces.append(sp)
    return areas, area_meta, kept, new_pts, derived_faces, inside_count


def public_road_lines(roads, road_meta):
    """公共通行线（紫区穿行规则用）：roads 与 road_meta 平行
    （organize 输出，投影米坐标）。access=private/no 的排除，
    其余带 highway 的道路/小径线都算公共通行证据（cutline
    是林间痕迹、不算通行路，排除）。"""
    from shapely.geometry import LineString as _LS
    out = []
    # 治理 G1（v6.66）：roads/road_meta 与 areas/area_meta
    # 同型平行表，同走 paired() strict 入口——裸 zip
    # 截断会静默丢公共通行线（穿行取消判据随之失真）。
    for (hw, coords), meta in _gov.paired(
            roads, road_meta, "public_road_lines"):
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
                          "marsh") + _ks.CAMPUS_CONTAINER_KINDS]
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
        # 治理 G1（v6.66）：经 append_pair 同步追加
        # （sprint 入参应为 strict；若为 prefix 则补齐
        # None 占位并公告，不把新 meta 错配旧面）。
        areas, area_meta = _gov.append_pair(
            areas, area_meta, ("residential", sp), {
                "evidence": "建筑密度推断住宅地（100 m 格 ≥8 栋）",
                "confidence": "low",
                "key": "derived_residential"},
            "infer_sprint_residential 推定住宅面")
        faces.append(sp)
    # v6.40：返回值加 cancelled_faces（被穿行规则取消的推定
    # 面几何）——取消的只是禁入紫，街区语境仍在：调用方把
    # 它们交给植被裁决作建成区语境（见 apply_vegdb 的
    # extra_built_polys），否则冠层会把住宅街区涂成连续绿。
    return areas, area_meta, faces, cancelled, cancelled_faces


# ---- v6.63 居民区 B 方案：街区闭合（Lijian 2026-12-10 解冻执行）----
# 成图先例（reference/residential-method.md，3 个正式比对支持 B）：
# 成图按道路围合的街区画禁入橄榄（520），花园/车道/私家绿地
# 一并填入；公共设施（学校、公园）挖出。OSM landuse=residential
# 是按地块的碎片，与成图的街区单位不匹配，是旧 A 方案漏填
# （Champlain Heights：成图整块橄榄、我方只 1.47% 紫、22 碎片）
# 的根因。B 以道路网切街区、逐块判住宅，再整块填橄榄。
# 联排/公寓区按 Champlain 配对口径分支：逐栋灰楼＋开敞底色，
# 不封橄榄（建筑几何判型，通用规则，不按地分叉）。
# 阈值均为 v6.63 暂定值（见 RELEASE-NOTES-v6.63.md），待三地
# 验收对照成图后校准；改动只改阈值常数，不改判型结构。
BLOCK_ROAD_BUFFER = 6.0        # 道路中心线外扩（m），切街区用
BLOCK_MIN_AREA = 500.0         # 小于此面积的切分块视为碎片，不成街区
BLOCK_SEED_SHARE = 0.25        # 种子住宅面占块面积 ≥25% → 该块为住宅街区
BLOCK_MIN_BUILDINGS = 8        # 密度路径：块内 ≥8 栋建筑（与 A 方案同口径）
BLOCK_MIN_FOOTPRINT_SHARE = 0.08  # 密度路径：建筑足迹占块面积 ≥8%
BLOCK_LARGE_AREA = 350.0       # 单栋足迹 ≥350 m² 视为排屋/大楼
BLOCK_LARGE_ELONG_AREA = 200.0    # 或足迹 ≥200 m² 且长宽比 ≥3（排屋条）
BLOCK_LARGE_ELONG = 3.0
BLOCK_LARGE_SHARE = 0.5        # 排屋/大楼足迹占比 ≥50% → 联排/公寓区，不封橄榄
BLOCK_MIN_FACE_AREA = 100.0    # 扣公共地后 <100 m² 的块面不落图
BLOCK_PUBLIC_KINDS = ("park", "water", "marsh", "paved") \
    + _ks.CAMPUS_CONTAINER_KINDS


def close_residential_blocks(areas, area_meta, buildings, road_lines,
                             frame_poly,
                             public_kinds=BLOCK_PUBLIC_KINDS):
    """B 方案街区闭合（v6.63）：以公共道路网切分街区，逐块判住宅，
    住宅街区整块填 520 橄榄（kind=residential）；联排/公寓区逐栋
    ＋开敞底色，返回其块面供判级链让位（不开橄榄）。

    areas/area_meta 平行（治理 G1：两表同步重建）；返回
    (areas, area_meta, stats, townhouse_blocks, cancelled_faces)：
    stats 为计数；townhouse_blocks 为联排/公寓块面（判级让位用，
    园内花园冠层不涂绿）；cancelled_faces 为未落入任何新块面
    的旧种子面（进 _res_ctx 作建成区语境，v6.40 口径）。"""
    from shapely.strtree import STRtree

    # 治理 G1（v6.66）：本函数按平行契约重建两表（见尾部
    # paired strict 消费）——入参失同步时重建会按短表
    # 静默截断尾面（破坏性丢失，不只是证据错位）。入口
    # 先验 strict，破裂即报错由调用方公告回落 A 方案，
    # 不带病重建。sprint 口径入参本应 strict（main 已
    # validate_carried＋三块同步重建）。
    _gov.check_pairing(areas, area_meta,
                       "close_residential_blocks 入口")
    _stats = {"seeds": 0, "seed_area_m2": 0.0, "blocks": 0,
              "block_area_m2": 0.0, "townhouse": 0,
              "townhouse_area_m2": 0.0, "cancelled_seeds": 0,
              "cancelled_area_m2": 0.0}
    _townhouse_blocks = []
    _cancelled = []
    _seeds = [(_k, _p) for (_k, _p) in areas if _k == "residential"]
    _stats["seeds"] = len(_seeds)
    if not _seeds and not buildings:
        return list(areas), list(area_meta), _stats, \
            _townhouse_blocks, _cancelled
    for _k, _p in _seeds:
        try:
            _stats["seed_area_m2"] += _p.area
        except Exception:
            pass
    # 公共地并集（从街区里挖出：公园、水体、沼泽、校园、铺装）
    _pub = [p for k, p in areas if k in public_kinds]
    try:
        _pub_u = unary_union(_pub) if _pub else None
    except Exception:
        _pub_u = None
    # 种子并集（判住宅用）
    try:
        _seed_u = unary_union([p for _k, p in _seeds]) \
            if _seeds else None
    except Exception:
        _seed_u = None
    # 道路网切街区：帧 − 缓冲后公共路中心线
    _road_geoms = []
    try:
        _fb = frame_poly.bounds
        for _ln in road_lines or []:
            try:
                _lb = _ln.bounds
                if _lb[2] < _fb[0] or _lb[0] > _fb[2] or \
                        _lb[3] < _fb[1] or _lb[1] > _fb[3]:
                    continue
                _road_geoms.append(_ln.buffer(BLOCK_ROAD_BUFFER))
            except Exception:
                continue
    except Exception:
        _road_geoms = []
    try:
        _road_u = unary_union(_road_geoms) if _road_geoms else None
    except Exception:
        _road_u = None
    try:
        _cut = frame_poly.difference(_road_u) \
            if _road_u is not None else frame_poly
    except Exception:
        _cut = frame_poly
    if _cut is None or _cut.is_empty:
        return list(areas), list(area_meta), _stats, \
            _townhouse_blocks, _cancelled
    _parts = list(_cut.geoms) \
        if _cut.geom_type == "MultiPolygon" else [_cut]
    # 建筑空间索引（按块查）
    _tree = None
    try:
        if buildings:
            _tree = STRtree(list(buildings))
    except Exception:
        _tree = None

    def _bldg_in_block(_b, _part):
        """建筑是否归属该块：质心在块内，或 ≥50% 足迹在块内。"""
        try:
            if _b.centroid.within(_part):
                return True
            return _b.intersection(_part).area >= 0.5 * _b.area
        except Exception:
            return False

    def _bldg_large(_b):
        """排屋/大楼判型：足迹 ≥350 m²，或 ≥200 m² 且长宽比 ≥3。"""
        try:
            _a = _b.area
            if _a >= BLOCK_LARGE_AREA:
                return True
            if _a >= BLOCK_LARGE_ELONG_AREA:
                _r = _b.minimum_rotated_rectangle
                _c = list(_r.exterior.coords)
                _sides = []
                for _i in range(4):
                    _x0, _y0 = _c[_i]
                    _x1, _y1 = _c[_i + 1]
                    _sides.append(math.hypot(_x1 - _x0, _y1 - _y0))
                _lo, _hi = min(_sides), max(_sides)
                if _lo > 0 and _hi / _lo >= BLOCK_LARGE_ELONG:
                    return True
            return False
        except Exception:
            return False

    _new_faces = []   # (geom, meta)
    for _part in _parts:
        try:
            if _part is None or _part.is_empty \
                    or _part.area < BLOCK_MIN_AREA:
                continue
            if not _part.is_valid:
                _part = _part.buffer(0)
                if _part is None or _part.is_empty \
                        or _part.area < BLOCK_MIN_AREA:
                    continue
        except Exception:
            continue
        # 种子占比
        _seed_share = 0.0
        try:
            if _seed_u is not None:
                _seed_share = _part.intersection(_seed_u).area \
                    / _part.area
        except Exception:
            pass
        # 块内建筑（索引粗查＋精查）
        _in = []
        try:
            _cands = []
            if _tree is not None:
                _cands = list(_tree.query(_part))
                # STRtree.query 在 shapely 2.x 返回索引、
                # 1.x 返回几何，两者都接。
                if _cands and isinstance(_cands[0], (int, np.integer)):
                    _cands = [buildings[_i] for _i in _cands]
            else:
                _cands = list(buildings)
            for _b in _cands:
                if _b is None:
                    continue
                try:
                    if _bldg_in_block(_b, _part):
                        _in.append(_b)
                except Exception:
                    continue
        except Exception:
            _in = []
        _n_b = len(_in)
        _fp = 0.0
        _lg = 0.0
        for _b in _in:
            try:
                _ba = _b.area
            except Exception:
                continue
            _fp += _ba
            if _bldg_large(_b):
                _lg += _ba
        _fp_share = _fp / _part.area if _part.area else 0.0
        _lg_share = _lg / _fp if _fp > 0 else 0.0
        # 判型分支（Champlain 配对口径）：排屋/大楼占比 ≥50%
        # → 联排/公寓区，不封橄榄；块面扣公共地后存入
        # townhouse_blocks（判级让位用——公园等公共地仍正常
        # 判级，只抑块内私家花园冠层）。
        if _lg_share >= BLOCK_LARGE_SHARE:
            _stats["townhouse"] += 1
            _tface = _part
            try:
                if _pub_u is not None:
                    _tface = _part.difference(_pub_u)
            except Exception:
                pass
            if _tface is not None and not _tface.is_empty:
                _tparts = list(_tface.geoms) \
                    if _tface.geom_type == "MultiPolygon" \
                    else [_tface]
                for _tp in _tparts:
                    try:
                        if _tp is None or _tp.is_empty \
                                or _tp.area < BLOCK_MIN_FACE_AREA:
                            continue
                        _townhouse_blocks.append(_tp)
                        _stats["townhouse_area_m2"] += _tp.area
                    except Exception:
                        continue
            continue
        _is_res = False
        if _seed_share >= BLOCK_SEED_SHARE:
            _is_res = True
        elif _n_b >= BLOCK_MIN_BUILDINGS \
                and _fp_share >= BLOCK_MIN_FOOTPRINT_SHARE:
            _is_res = True
        if not _is_res:
            continue
        # 扣公共地，落块面
        _face = _part
        try:
            if _pub_u is not None:
                _face = _part.difference(_pub_u)
        except Exception:
            pass
        if _face is None or _face.is_empty:
            continue
        _fparts = list(_face.geoms) \
            if _face.geom_type == "MultiPolygon" else [_face]
        for _fp2 in _fparts:
            try:
                if _fp2 is None or _fp2.is_empty \
                        or _fp2.area < BLOCK_MIN_FACE_AREA:
                    continue
                if not _fp2.is_valid:
                    _fp2 = _fp2.buffer(0)
                    if _fp2 is None or _fp2.is_empty \
                            or _fp2.area < BLOCK_MIN_FACE_AREA:
                        continue
                _new_faces.append((_fp2, {"kind": "residential",
                                           "source": "block_closure_v663",
                                           "confidence": "medium",
                                           "key": "block_residential"}))
                _stats["blocks"] += 1
                _stats["block_area_m2"] += _fp2.area
            except Exception:
                continue
    # 重建 areas/area_meta：去掉全部旧 residential 种子，追加新块面
    _new_u = None
    try:
        _new_u = unary_union([g for g, _m in _new_faces]) \
            if _new_faces else None
    except Exception:
        _new_u = None
    _out_areas, _out_meta = [], []
    # 治理 G1（v6.66）：重建消费经 paired() strict——
    # 入口已验，此处再守函数内部任何改动两表长度的路径，
    # 尾面不许被 zip 静默截断出图。
    for (_k, _p), _m in _gov.paired(
            areas, area_meta, "close_residential_blocks 重建"):
        if _k == "residential":
            # 未落入新块面的种子 → 取消面（进 _res_ctx）
            _cov = False
            try:
                if _new_u is not None:
                    _cov = _p.intersection(_new_u).area \
                        >= 0.5 * _p.area
            except Exception:
                _cov = False
            if not _cov:
                _cancelled.append(_p)
                _stats["cancelled_seeds"] += 1
                try:
                    _stats["cancelled_area_m2"] += _p.area
                except Exception:
                    pass
            continue
        _out_areas.append((_k, _p))
        _out_meta.append(_m)
    for _g, _m in _new_faces:
        _out_areas.append(("residential", _g))
        _out_meta.append(_m)
    return _out_areas, _out_meta, _stats, _townhouse_blocks, _cancelled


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
    # 平坦带——人工台地系统的骨架。2026-11-19 起口径改
    # 为落图＋核实（Lijian 裁定：影像/DTM 判读出的特征
    # 先生成、再由他实勘核实，不是不生成等他补绘）——
    # 调用方已把候选落图（铺装台面落面、地形台面落边
    # 线），本项语义为核实修边。
    for cand in bench_candidates:
        c = cand["poly"].centroid
        lat, lon = proj.inverse(c.x, c.y)
        if cand.get("drawn"):
            _grade = "台面已按 DTM 推断落图，请实勘核实"
            _reason = ("由 HRDEM DTM 推断的贴坎平坦带（人工"
                       "台地/梯田面），已在图上绘制（铺装者"
                       "落面、余者落边线）；请实勘核实台面"
                       "范围、坎线走向与台阶位置，属实则修"
                       "边定稿，误报则在编辑器删除")
        else:
            _grade = "台面候选（未落图：不在建成系统内或与" \
                     "铺装面重叠过高）"
            _reason = ("由 HRDEM DTM 推断的贴坎平坦带；按取"
                       "舍口径未落图（开阔地孤立平坦斑在奔跑"
                       "中不可辨，或已属既有平面内部）；如实"
                       "勘认为构成可辨台地，请在编辑器补绘")
        items.append({
            "type": "台面（DTM 推断）",
            "lat": round(lat, 5), "lon": round(lon, 5),
            "grade": _grade,
            "area_m2": round(cand["area"]),
            "confidence": "low", "priority": "普通",
            "evidence": cand["evidence"],
            "reason": _reason,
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



def normalise_survey_items(items):
    """核勘项字段补齐（fix3）：任一来源项缺 reason 等必填
    字段时以具名默认补齐并标记 _fields_filled，不许一项
    缺字段杀死整份清单＋质检（短台地唇段项缺 reason，
    write_survey KeyError 'reason'，四地全灭实证）。
    返回 (items, filled)——filled 为 [(type, [字段...])]，
    调用方公告；补齐文案明说原项未给，不冒充原作者说明。
    """
    filled = []
    for it in items or ():
        if not isinstance(it, dict):
            continue
        miss = []
        defaults = {
            "type": "未命名核勘项（原项未给类型）",
            "grade": "未定级（原项未给）",
            "evidence": "原项未给证据说明",
            "reason": "请实勘确认该处实际地物与图面画法"
                      "是否相符（原项未给待核实说明，"
                      "清单生成时补齐）",
            "priority": "普通",
            "confidence": "low",
        }
        for k, v in defaults.items():
            if not it.get(k):
                it[k] = v
                miss.append(k)
        for k, src in (("predicted", "grade"),
                       ("predict_basis", "evidence")):
            if not it.get(k):
                it[k] = it.get(src)
                miss.append(k)
        if miss:
            it["_fields_filled"] = miss
            filled.append((it.get("type"), miss))
    return items, filled


def write_survey(base, items, aggregated, header):
    """写 -survey.txt / -survey.json。header 含 title/lat/lon/
    scale/date。文件头注明用途：供实勘逐项核实。"""
    items, _filled = normalise_survey_items(items)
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


def _paved_footway_501_on():
    """v6.68 patch1 开关：城市铺装步道改判 501（NC-3 取消）。

    默认开；ORIMAP_PAVED_FOOTWAY_501=0 恢复 r101 口径
    （步行来源一律 505 线/带）。依据：Lijian 2026-12-17
    裁定「城市道路都是铺装面」＋ ISSprOM §4.5-505 定义
    （无平整硬表面）——505 只留确有未铺装证据者。"""
    return os.environ.get("ORIMAP_PAVED_FOOTWAY_501", "1") != "0"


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
        "upgraded": False, "corridor_line": False,
        "bridge_tag": meta.get("bridge") in ("yes", "viaduct"),
        "name": meta.get("name"),
        "oneway": meta.get("oneway"),
    }
    # 语境标记透传（v6.39 §十对账用）：orienteering_map 在
    # 定级前给 road_meta 打的 woodland_ctx / campus_ctx /
    # near_building 标记随记录带走，供 build_road_survey_
    # items 的「保留核查」人群对账（日志段数 vs 清单段数）。
    # NC-3 偏离账字段（v6.66 item15）：语境推定铺装＝无
    # 表面标签、靠近建筑/校园语境先验推定为铺装步道者；
    # 与 surface_class=="paved" 的实证铺装分开记账，公告
    # 时不混（road_standard.census_plans）。
    rec["context_paved_prior"] = bool(
        style == "sprint" and scls == "unknown"
        and (meta.get("near_building")
             or meta.get("campus_ctx"))
        and not meta.get("woodland_ctx")
        and hw in ("footway", "path"))
    rec["woodland_ctx"] = bool(meta.get("woodland_ctx"))
    rec["campus_ctx"] = bool(meta.get("campus_ctx"))
    rec["near_building"] = bool(meta.get("near_building"))
    rec["park_land"] = bool(meta.get("park_land"))
    rec["seg_len_m"] = meta.get("seg_len_m")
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
    _notes = []   # r101：附加注记（末尾统一并入 predict_basis；
                  # 旧写法在升级块直接 append，随后被预判三元组
                  # 的重建覆盖，注记恒丢失——实测教训）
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
        # r101（Lijian 2026-11-20 16:05 裁定「步道升级」）：
        # 步行来源（footway/path）段以线符号落图、不作车
        # 行带套边——升的是等级，不是画成带（r99 查实餐厅
        # 北之字步道 footway 41406088 被画成双黑边带、与
        # 成图线状读法不符）。车行来源段与带符号不动；
        # highway=pedestrian（步行街/广场，面状）仍走下方
        # 车辆支的 501，不在此列。
        _ped_src = hw in ("footway", "path")
        if is_vehicle_hw or hw == "pedestrian":
            # 全天候车行道/步行街 → 501 铺装面；慢行/维护差的
            # 未铺装车道（含 track）→ 505 黑棕带
            rec["symbol"] = "505" \
                if rec["vehicle"] == "slow_or_poor" else "501"
        else:
            if rec["distinctness"] == "indistinct":
                rec["symbol"] = "507"
            elif _ped_src and scls == "paved":
                rec["symbol"] = "501"
                _notes.append(
                    f"铺装表面证据 surface={surf} → 501"
                    "（含林地语境，证据压语境）")
            elif _ped_src and scls == "unknown" \
                    and meta.get("ortho_surface") in (
                        "paved", "unpaved") \
                    and (meta.get("ortho_exposed_frac") or 0) >= 0.25:
                # v6.68 修订（Lijian 2026-12-18）：林地/公园
                # 未知表面步道按正射露出来的部分确认——露段
                # 铺装→501、土面→505，不再一律城市默认或
                # 林地默认。遮挡段不作证据（露段占比门）。
                rec["symbol"] = "501" \
                    if meta["ortho_surface"] == "paved" else "505"
                _notes.append(
                    "正射露段确认表面（v6.68 修订）：露段占比 "
                    f"{meta.get('ortho_exposed_frac'):.0%}、"
                    f"露面={meta['ortho_surface']} → "
                    f"{rec['symbol']}")
            elif _ped_src and scls == "unknown" \
                    and meta.get("park_land") \
                    and not meta.get("campus_ctx") \
                    and not meta.get("near_building"):
                # v6.68 修订（Lijian 2026-12-17）：公园步道
                # 无表面证据按宽度分——≥1.8 m→501、<1.8 m
                # →505；未标宽度用正射横断面估算，不默认
                # 2.0 m。无估算（全遮挡）→505＋实勘注记，
                # 不以默认宽冒充铺装。
                _w_eff = w_tag if w_tag is not None \
                    else meta.get("ortho_width_m")
                if _w_eff is not None and _w_eff >= 1.8:
                    rec["symbol"] = "501"
                else:
                    rec["symbol"] = "505"
                _notes.append(
                    "公园步道宽度分流（v6.68 修订）：宽 "
                    + (f"{_w_eff:.1f} m（"
                       + ("width 标签" if w_tag is not None
                          else "正射横断面估算") + "）"
                       if _w_eff is not None
                       else "未标且正射无露段估算、待实勘")
                    + f" → {rec['symbol']}（1.8 m 门）")
            elif _paved_footway_501_on() and _ped_src \
                    and not meta.get("woodland_ctx") \
                    and scls != "unpaved" \
                    and meta.get("sac_scale") not in _ROUGH_SAC:
                # v6.68 patch1（NC-3 取消，Lijian 2026-12-17
                # 「城市道路都是铺装面」）：非林地语境的
                # footway/path 无未铺装证据者一律 501 铺装
                # 带，推翻 r101「步行来源不成带」在城市语
                # 境的适用；505 只留确有未铺装证据
                # （scls=="unpaved"）与林地语境步道。
                # trail_visibility 差证据（507）与 sac 险径
                # 证据在上方/此处保留，不被城市默认吞掉。
                rec["symbol"] = "501"
                _notes.append(
                    "城市铺装步道改判 501（v6.68 patch1，"
                    "NC-3 取消；表面"
                    + (f"证据 surface={surf}" if scls == "paved"
                       else "无标签、城市默认铺装")
                    + "）")
            elif scls == "paved" \
                    or (hw == "cycleway" and surf == "compacted") \
                    or ((meta.get("near_building")
                         or meta.get("campus_ctx"))
                        and not meta.get("woodland_ctx")
                        and scls != "unpaved"
                        and hw != "cycleway"):
                # 自行车道逐表面判（2026-11-25，GPT 裁定、
                # Lijian 授权，审计 R-C4 结案）：cycleway
                # 不吃建成语境先验——独立硬表面证据
                # （surface 铺装类，或 compacted 硬化砾
                # 石）才准 501；未铺装/无证据者落下方按
                # 实际形态走 505/506/507。共享铺装面上
                # 的 painted lane 不另立走廊（引擎本无
                # lane 分离通道，此条为口径确认）。
                # v6.49（路宽放大则，Lijian 2026-11-18 全
                # 图标注「所有的路都等比例放大、看看成图
                # 的路有多宽」）：建成/园艺语境的铺装步道
                # 按成图成带（501 带，带宽下限 1.3 mm
                # @1:4000）——推翻 v6.44 R6 的线符号口径：
                # QE 成图里花园/广场步道全是米色带（约
                # 1.0–1.3 mm），0.35 mm 黑线在成图上不存
                # 在。R6 当时据的是另一张成图的线状步道，
                # 本轮以 QE 成图＋用户标注为准。
                # r101 收窄：步行来源段不走此带——按上方裁
                # 定改判 505 线符号（render=line 在下方赋
                # 值）；非步行来源（cycleway 等）维持 501。
                if _ped_src:
                    rec["symbol"] = "505"
                    _notes.append("步道线符号（r101 裁定："
                                  "步行来源不成带）")
                else:
                    rec["symbol"] = "501"
                    if hw == "cycleway":
                        rec["cycleway_outcome"] = \
                            "501_independent_hard_surface"
                        _notes.append(
                            "自行车道逐表面判：独立硬表面证据"
                            f" surface={surf} → 501")
            elif surf in ("dirt", "ground", "earth") \
                    and w_tag is None and _ped_src:
                # 第十八轮（西坡 GPT 方法裁定步 2）：505
                # 带宽来自类默认（无 width 标签）且路面为
                # 松散自然土面（dirt/ground/earth）的小径
                # ——正射裸露段与 OSM surface 证据支持窄土
                # 径形态，按 506 小径线符号绘制，不成 505
                # 带。逐段证据门：surface 标签本身即逐段
                # 证据；gravel/pebblestone/compacted 等有
                # 路幅形态者不在此列、仍走 505 带口径；
                # 507 仍只认 trail_visibility 差证据（冠下
                # 遮挡不许降级），本条不产生 507。
                rec["symbol"] = "506"
                _notes.append(
                    "窄土径改判（R18 GPT步2）：surface="
                    f"{surf} 松散土面＋无 width 标签（505 "
                    "带宽原为类默认）→ 506")
            elif (w_tag is not None and w_tag < NARROW_PATH_MAX_M) \
                    or meta.get("sac_scale") in _ROUGH_SAC:
                rec["symbol"] = "506"
            else:
                # 未铺装主步道同样成带（505 黑棕带，成图
                # 口径）；只有 indistinct 小径走 507 线。
                rec["symbol"] = "505"
        if hw == "cycleway" and style != "forest" \
                and "cycleway_outcome" not in rec:
            rec["cycleway_outcome"] = \
                f"{rec['symbol']}_by_form_no_hard_surface"
            _notes.append(
                "自行车道逐表面判：无独立硬表面证据 → 按实"
                f"际形态 {rec['symbol']}（不升 501）")
        # 黑线符号口径（Lijian 2026-11-28 裁定「黑线
        # 按照标准来」，engine-landing 第九轮改基）：
        # 2026-11-19 的「一律普升一级」（507→506、
        # 506→505 无条件普升，2026-11-26 本体落地恢复）
        # 就此作废——黑线符号逐段按 ISSprOM Rev.6 定：
        # 路面性质（硬实铺装面 vs 无平滑硬面步道/车
        # 辙）＋宽度/可辨性决定 501/505/506/507 归属，
        # 即上方分类器按 surface/width/distinctness 证
        # 据给出的原符号直接落图，路名/用途/旧提级不
        # 单独定符号。此处不再有任何无条件改符工序；
        # rec["upgraded"] 恒 False（字段保留供旧账对
        # 读）。清单中以「普升」为通过依据的项自本轮
        # 起改基到本裁定（第九轮报告注明出处）。
        # 505 线绘通道退役（2026-11-25 合规批，审计
        # R-A1）：ISSprOM 505 是**带状符号**（黑边线
        # 0.12 mm×2＋棕 30% 填充、总宽最小 0.35 mm）；
        # v6.53/r101 把 0.35 mm 最小总宽误读为实线线
        # 宽、令步行来源 505 一律按 0.35 mm 黑实线绘
        # 制，属符号替换。自本批起 505 一律成带绘制
        # （render 恒不为 "line"），绘制端带几何走
        # ROAD_BAND_EDGE/ROAD_BAND_MIN 的条文值。植被
        # 走廊物理谓词 corridor_line 与显示解耦不变
        # （见下段）。
        if rec["symbol"] == "505" and not is_vehicle_hw \
                and scls == "unpaved":
            # r101 解耦：植被路径走廊半宽的「线型」谓词
            # 冻结在 v6.53 旧口径（未铺装线绘小径）——走
            # 廊建模的是路径的物理 tread 空隙，与显示符
            # 号无关；显示改线（上方 render 扩展）不得改
            # 变植被切割几何（r101 首渲实测：走廊随显示
            # 变窄 → 切簇级联翻掉 q7/q9 探针面）。
            rec["corridor_line"] = True
        if style != "forest" and _ped_src \
                and rec["symbol"] in ("505", "501") \
                and not rec.get("bridge_tag") \
                and meta.get("park_land") \
                and (meta.get("seg_len_m") or 0) >= 200.0:
            # 公园主路批量升级撤销（2026-11-25，GPT 裁
            # 定、Lijian 授权，审计 R-A3 结案）：r108 B
            # 的「步行来源∧公园陆域∧段长≥200 m 一律升
            # 501 带、宽按模型值 4.5 m」整批撤销——501
            # 断言的是铺装地面身份，图形升级裁定（普
            # 升/放大）只管表达、不许把未铺装步道改判
            # 铺装面。改逐段按表面证据分流（候选集不
            # 变：步行来源∧公园陆域∧段长 ≥200 m∧非桥
            # 段，即原 14 段/4,854 m 的判定域）：
            # ① 有光滑硬表面证据（surface 属铺装类，
            # 或 compacted 硬化砾石）→ 准 501；宽度只
            # 认 width 标签，无标签走下方类默认，不再
            # 赋 4.5 m 模型宽；
            # ② 有未铺装证据 → 505，宽度同上（无证据
            # 的宽度记未核，不以模型宽充实测走廊）；
            # ③ 无表面证据 → 505（无硬表面证明不得
            # 判铺装面），宽度未核。
            # 逐段结果与证据记入 main_road_outcome＋注
            # 记（predict_basis），渲染后可逐段对账。
            # 走廊物理不动（corridor_line 已按 505 口
            # 径定案于上方，r101 解耦保持）。
            if scls == "paved" or surf == "compacted":
                rec["symbol"] = "501"
                rec["render"] = None
                rec["main_road_outcome"] = \
                    "501_proven_hard_surface"
                _notes.append(
                    "公园主路逐段判（R-A3 改判）：光滑硬表"
                    f"面证据 surface={surf} → 501 准入；"
                    "宽度不赋模型值")
            elif scls == "unpaved":
                rec["main_road_outcome"] = "505_proven_unpaved"
                _notes.append(
                    "公园主路逐段判（R-A3 改判）：未铺装证"
                    f"据 surface={surf} → 505；批量升 501"
                    "撤销，宽度无证据记未核")
            elif _paved_footway_501_on() \
                    and not meta.get("woodland_ctx") \
                    and rec["symbol"] == "501":
                # v6.68 修订：公园主路无表面证据已由上方
                # 1.8 m 宽度分流定案（宽→501/窄→505），
                # 此处只记账不翻案；林地维持 R-A3 的 505。
                rec["symbol"] = "501"
                rec["render"] = None
                rec["main_road_outcome"] = \
                    "501_no_surface_evidence_city_default"
                _notes.append(
                    "公园主路逐段判（v6.68 patch1）：无表面"
                    "证据、非林地 → 501 城市默认铺装；宽度"
                    "不赋模型值")
            else:
                rec["symbol"] = "505"
                rec["main_road_outcome"] = \
                    "505_no_surface_evidence"
                _notes.append(
                    "公园主路逐段判（R-A3 改判）：无表面证"
                    "据 → 505（不得判铺装面）；批量升 501"
                    "撤销，宽度未核")
        if rec["symbol"] in ("501", "505") \
                and rec["width_m"] is None \
                and meta.get("ortho_width_m"):
            rec["width_m"] = float(meta["ortho_width_m"])
            rec["width_src"] = "imagery_estimate"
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
    if _notes:
        rec["predict_basis"] += "；" + "；".join(_notes)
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
    # 治理 G1（v6.66）：roads/road_meta 配对消费经
    # paired() strict，不裸 zip 静默截断候选段。
    for i, ((hw, cs), m) in enumerate(_gov.paired(
            roads, road_meta, "_consolidate_plazas")):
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
    # r90 自查（Lijian 红圈「两条路消失」）：微段网密
    # 集不等于广场——花园园路网的缓冲并集同样成
    # 「面」，旧版照删网内段、再任植被面盖住，整园
    # 路网连同穿越步道一起消失（QE 花园西口、东台
    # 地实证）。判据：候选面 ≥50% 压在非铺装地面
    # （花园/林地/草地/水面）上者不是广场、是绿地
    # 里的路网——整面驳回、段全保留。真广场的底是
    # 铺装，压盖率低。
    _ground = [p for k, p in areas
               if k in ("garden", "flowerbed", "forest",
                        "veg_slow", "veg_walk", "veg_fight",
                        "under_slow", "under_fight", "park",
                        "open", "water", "pitch_grass")]
    if _ground:
        _gu = unary_union(_ground)
        plazas = [_pg for _pg in plazas
                  if _pg.intersection(_gu).area
                  < 0.5 * _pg.area]
        if not plazas:
            return roads, road_meta, 0, 0, 0
    pu = unary_union(plazas)
    # 记录级连通判据（engine-landing 第五轮，F2 车行道
    # 例外）：旧口径只看面内长度份额 ≥0.85 即整段删——
    # 穿越广场的通路、尽端贴建筑的车行道、两端分属不
    # 同铺装系统的连接段都被当作平面内纹理吞掉（笔圈
    # 2 实证）。工作链定案口径：吸收只对「两端都在同
    # 一铺装系统内、且不与系统外路网相接」的纯内部段
    # 成立；其余整段保留（绘制期自有平面接缝处理）。
    _pu_parts = list(pu.geoms) if hasattr(pu, "geoms") \
        else [pu]
    _all_lines = {}
    for _j, (hw, cs) in enumerate(roads):
        if len(cs) >= 2:
            _all_lines[_j] = LineString(cs)
    _frac_cache = {}

    def _frac_of(j):
        if j not in _frac_cache:
            _gj = _all_lines[j]
            _frac_cache[j] = (_gj.intersection(pu).length
                              / _gj.length) if _gj.length else 0.0
        return _frac_cache[j]

    from shapely.geometry import Point as _PtP

    def _end_comp(pt):
        for _ci, _cp in enumerate(_pu_parts):
            if _cp.buffer(1.0).contains(_PtP(pt)):
                return _ci
        return -1

    def _end_connected_out(pt, self_i):
        # 端点接出的邻段若自身大幅离开铺装系统（面内份
        # 额 <0.85），该端点是系统的出入口——本段属通
        # 路/车行道而非纯内部纹理。网内邻段（同为高面
        # 内份额）不算接出。
        for _j, _og in _all_lines.items():
            if _j == self_i:
                continue
            if _og.distance(_PtP(pt)) <= 1.5 \
                    and _frac_of(_j) < PLAZA_DROP_FRAC:
                return True
        return False

    drop, clip = set(), {}
    for i in cand:
        g = lines[i]
        frac = g.intersection(pu).length / g.length if g.length else 0
        if frac >= PLAZA_DROP_FRAC:
            _c0 = _end_comp(g.coords[0])
            _c1 = _end_comp(g.coords[-1])
            _interior = _c0 >= 0 and _c0 == _c1 \
                and not _end_connected_out(g.coords[0], i) \
                and not _end_connected_out(g.coords[-1], i)
            if _interior:
                drop.add(i)
            # 非纯内部段整段保留（不裁、不删）
        elif frac >= PLAZA_CLIP_FRAC:
            rest = g.difference(pu)
            pieces = []
            if rest.geom_type == "LineString":
                pieces = [rest]
            elif rest.geom_type == "MultiLineString":
                pieces = list(rest.geoms)
            pieces = [p for p in pieces
                      if p.length >= PLAZA_KEEP_PIECE_M]
            if len(pieces) >= 2:
                # 穿越段：两端都在面外、整段保留（绘制
                # 期接缝处理负责面内读法）；旧口径只留
                # 最长一片、另一侧整段丢失
                pass
            elif pieces:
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
    if plazas:
        # 治理 G1（v6.66 审计登记）：本函数无 area_meta
        # 入参，广场面只能追加 areas 一侧——自此
        # area_meta 转 prefix 口径（尾面无 meta），下游
        # 配对消费须按 prefix/长度守卫读，不许裸 zip
        # 截断。根治需 prepare_roads 线程 area_meta
        # （调用方在 orienteering_map，另案路由）；在此
        # 先具名公告，不静默制造失同步。
        print(f"  治理 G1：_consolidate_plazas 追加 "
              f"{len(plazas)} 个广场面至 areas（无 "
              f"area_meta 入参，area_meta 自此为 prefix "
              f"口径，下游配对消费须守卫）")
    return out_r, out_m, len(plazas), len(drop), len(clip)


_TRACE_CACHE = None


def trace_roads(roads, stage):
    """里程追踪诊断（engine-landing 第七轮，env 门控常态零
    开销）：ORIMAP_TRACE_WAYS 指向 JSON [{name, pts(引擎坐
    标)}] 时，逐目标报告其采样点（2 m 间隔）被 roads 记录
    覆盖（≤2.5 m）的份额与最近记录的 highway 类。"""
    global _TRACE_CACHE
    import os as _os
    if not _os.environ.get("ORIMAP_TRACE_WAYS"):
        return
    if _TRACE_CACHE is None:
        try:
            with open(_os.environ["ORIMAP_TRACE_WAYS"]) as _f:
                _TRACE_CACHE = json.load(_f)
        except Exception:
            _TRACE_CACHE = []
    if not _TRACE_CACHE:
        return
    try:
        from shapely.geometry import LineString as _LS
        from shapely.geometry import Point as _Pt
        _lines = []
        for _hw, _cs in roads:
            if len(_cs) >= 2:
                _lines.append((_hw, _LS(_cs)))
        _nsteps = sum(1 for _hw, _ in _lines if _hw == "steps")
        for _t in _TRACE_CACHE:
            _pts = [tuple(_p) for _p in _t["pts"]]
            if len(_pts) < 2:
                continue
            _tl = _LS(_pts)
            _n = max(2, int(_tl.length / 2.0) + 1)
            _hit = 0
            _near_hw = {}
            for _i in range(_n):
                _p = _tl.interpolate(min(_i * 2.0, _tl.length))
                _bd, _bh = 1e9, None
                for _hw, _g in _lines:
                    _d = _g.distance(_p)
                    if _d < _bd:
                        _bd, _bh = _d, _hw
                if _bd <= 2.5:
                    _hit += 1
                    _near_hw[_bh] = _near_hw.get(_bh, 0) + 1
            print(f"  [TRACE {stage}] {_t['name']}: "
                  f"覆盖 {_hit}/{_n} "
                  f"({ _hit / max(1, _n):.2f}) 近邻类 {_near_hw} "
                  f"| steps 记录数 {_nsteps}、记录总数 {len(_lines)}")
    except Exception as _e:
        print(f"  [TRACE {stage}] 失败（{_e}）")


def prepare_roads(roads, road_meta, areas, style):
    """定级前几何预处理：台阶成段 + （sprint）广场综合。
    返回 (roads, road_meta, stats)；areas 就地追加广场面。"""
    # 治理 G1（v6.66）：roads/road_meta 索引配对消费
    # （_merge_steps 按索引取 meta）前先验 strict。
    _gov.check_pairing(roads, road_meta, "prepare_roads 入口")
    stats = {"steps_merged": 0, "plazas": 0,
             "plaza_dropped": 0, "plaza_clipped": 0}
    roads, road_meta, stats["steps_merged"] = \
        _merge_steps(roads, road_meta)
    trace_roads(roads, "S2a_after_merge_steps")
    if style == "sprint":
        (roads, road_meta, stats["plazas"],
         stats["plaza_dropped"], stats["plaza_clipped"]) = \
            _consolidate_plazas(roads, road_meta, areas)
    trace_roads(roads, "S2b_after_plazas")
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
        # 506/507 自本表移除（2026-11-26 本体落地轮）：
        # Lijian 定案画法——黑线不画虚线，506/507 在
        # sprint 口径改走 ROAD_LINE_W 实线（0.34 mm）。
        # 森林口径虚线表不动。
    },
}
ROAD_LINE_W = {"forest": {"503": 0.44},
               "sprint": {"506": 0.34, "507": 0.34}}
# 成带符号（套边 + 填充）：森林 502；短距离 501（铺装
# 面）/ 505（未铺装，黑棕组合）。边线宽 mm@基准。
ROAD_BAND_EDGE = {"forest": {"502": 0.14},
                  "sprint": {"501": 0.20, "505": 0.12}}
# 505 边线 2026-11-25 合规批回条文值 0.12 mm（审计
# R-A1/R-B1：ISSprOM §4.5-505 黑边线 0.12 mm×2）；501
# 边线 0.20 维持成图实测口径（R-B1 已声明偏差，不在本批）。
# 短距离边线 v6.40 按道路专研 R2 由 0.14 升至 0.2 mm 级：
# 成图边线实测 0.2–0.3 mm，0.14 边线＋浅填充使带面在黄
# 底上发飘（对比不足）；森林 502 边线维持 ISOM 规范 0.14。
# 成带符号纸面总宽下限（mm@基准）。v6.49 路宽放大则
# （Lijian 2026-11-18 全图标注）：全部符号宽度按成图实
# 测等比例 ×1.25（主路带 3.5 mm、步道带 1.0–1.3 mm
# @1:4000），本表与 ROAD_DASH/ROAD_LINE_W 同步放大。
ROAD_BAND_MIN = {"forest": {"502": 0.72},
                 "sprint": {"501": 0.60, "505": 0.59}}
# 修复流 D4（2026-11-30，Lijian 09:09 裁定）：道路带宽改按
# ISSprOM 条文宽度——501 边线 501.1 为 0.10 mm（条文值，
# 亦 2026-11-28「黑线按照标准来」裁定）、501 带总宽下限
# ＝最小宽 0.35 mm（IM）＋两边线 0.10×2 ＝ 0.55 mm（与
# 505 的 0.35 IM＋0.12×2＝0.59 同口径）。旧值 501 边线
# 0.20／带宽 0.60 为成图实测口径（R-B1 已声明偏差），
# 自生产撤出；ORIMAP_BAND_SPEC=0 仅供对照渲染复现旧表。
if os.environ.get("ORIMAP_BAND_SPEC", "1") != "0":
    ROAD_BAND_EDGE["sprint"]["501"] = 0.10
    ROAD_BAND_MIN["sprint"]["501"] = 0.55
# 505 总宽下限 2026-11-25 合规批2 更正：ISSprOM §505
# 图式（Rev.6 p.21 实图复核）——边线为**虚线**（划
# 2.0 mm／间隔 0.25 mm、线宽 0.12），0.35 mm 是**内
# 宽**下限（IM，标注于两边线内缘之间），故总外宽下
# 限 = 0.35 + 2×0.12 = 0.59 mm。合规批曾把 0.35 当
# 总宽用（内宽被压至 0.26、又被填充下限 0.3 mm 顶
# 成实测内宽 0.30／边线实效 0.10），本批改回 0.59，
# 绘制端边线按图式改虚线（见 orienteering_map 绘制
# 段 _draw_505_edges）。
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
                "print_min_mm": (
                    ROAD_BAND_MIN[style][sym] * sf
                    if sym in ROAD_BAND_MIN.get(style, {})
                    else (ROAD_LINE_W[style].get(sym)
                          if sym in ROAD_LINE_W.get(style, {})
                          else (ROAD_DASH[style][sym][0] * sf
                                if sym in ROAD_DASH.get(style, {})
                                else None))),
                "hw": roads[i][0],
                # NC-3/NC-5 公告账随计划走（v6.66 item15）：
                # 表面证据与语境推定分开，draw_map 普查
                # 终局 pieces 实长公告偏离量。
                "surface": rec.get("surface"),
                "surface_class": rec.get("surface_class"),
                "context_paved_prior": bool(
                    rec.get("context_paved_prior")),
                "as_line": rec.get("render") == "line",
                "corridor_line": bool(rec.get("corridor_line")),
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
# v6.63 建成区容差（Lijian 2026-12-10，平地等高线“面条”）：
# 平坦建成区（建筑＋铺装＋住宅面）的 DTM 微起伏是路拱/垫层、
# 不是地形——区内等高线用大容差简化，消除平地波浪线；区外
# 地形线不受影响。容差 1.0 mm 纸面 ≈ 5 m 地面（1:5000），
# 约当 HRDEM 原生格距量级；线段 ≥50% 落在建成区内才适用。
CONTOUR_BUILT_TOL_MM = 1.0
CONTOUR_BUILT_SHARE = 0.5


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
                        water_union=None, min_loop_area=None,
                        built_union=None):
    """等高线综合主入口（规则见本节头注）。

    elev：(xs, ys, grid) 原始高程；break_lines：[(coords,
    路面半宽 m)]，陡坡区等高线在这些线处断开让位。
    min_loop_area：闭合小圈保留门槛覆盖值（m²，v6.40）——
    短距离/公园框传 180（QE 复拆：50 m² 门槛放行了 53–100
    m² 的 DEM 微地形毛刺圈，成图同区无此等小圈）；林地框
    不传、维持 50（McCartney 基准护栏）。
    built_union：建成区并集（建筑＋铺装＋住宅面，投影米
    坐标，v6.63）——线段 ≥50% 落在区内时用建成区容差
    （CONTOUR_BUILT_TOL_MM）简化，消除平地“面条”；不传
    则不启用（旧口径）。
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
             "break_spacing_mm": None,
             "built_tol_lines": 0,
             "built_tol_mm": CONTOUR_BUILT_TOL_MM}
    emin, emax = float(np.nanmin(grid)), float(np.nanmax(grid))
    if emax - emin < interval:
        return {"lines": [], "stats": stats,
                "display_elev": (xs, ys, grid)}
    levels = np.arange(math.floor(emin / interval) * interval,
                       emax, interval)
    # 实际步长入账（第十轮补遗·等高距断言）：提线器实际
    # 使用的高程序列步长/首末级，供调用方与请求等高距、
    # 图头打印三方核对（不一致即中止，见 orienteering_map
    # 主流程断言）。
    stats["levels_step_m"] = float(levels[1] - levels[0]) \
        if len(levels) > 1 else None
    stats["levels_first_m"] = float(levels[0]) \
        if len(levels) else None
    stats["levels_last_m"] = float(levels[-1]) \
        if len(levels) else None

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
    # v6.63 建成区容差测试（向量化点在面内判定，逐线采样）
    _built_test = None
    if built_union is not None:
        try:
            from shapely import contains_xy as _cxy_b
            _built_test = _cxy_b
        except Exception:
            _built_test = None
    base_unions = {}
    for lv, segs in base.items():
        try:
            base_unions[lv] = unary_union(
                [LineString(s) for s in segs]) if segs else None
        except Exception:
            base_unions[lv] = None

    out_lines = []
    dev_samples = []

    def _loop_relief(seg, level):
        """闭合环内包高差（r103，乙组 7）：环内网格极值
        相对环高程的超出量。浅丘/浅洼（高差 < 半个等高
        距）在成图上不成环——(−35,255) 处实测：真浅丘
        隆起 ≈0.9 m < 2 m 等高距，成图不画，我方 DTM
        采样却跨过 86 m 线成小环。环面积 ≥2,500 m²
        的大地形不走此判（留给面积/周长门）。返回
        None 表示无法判读（保守保留）。"""
        try:
            _pg = Polygon(seg)
            if not _pg.is_valid or _pg.area <= 0 \
                    or _pg.area >= 2500.0:
                return None
            _fx = np.asarray(fxs, dtype=float)
            _fy = np.asarray(fys, dtype=float)
            _fG = np.asarray(fG, dtype=float)
            if _fx[0] > _fx[-1]:
                _fx = _fx[::-1]
                _fG = _fG[:, ::-1]
            if _fy[0] > _fy[-1]:
                _fy = _fy[::-1]
                _fG = _fG[::-1, :]
            _minx, _miny, _maxx, _maxy = _pg.bounds
            _ix = np.searchsorted(_fx, [_minx, _maxx])
            _iy = np.searchsorted(_fy, [_miny, _maxy])
            _xs = _fx[max(0, _ix[0]):_ix[1] + 1]
            _ys = _fy[max(0, _iy[0]):_iy[1] + 1]
            if _xs.size == 0 or _ys.size == 0:
                return None
            from shapely.geometry import Point as _Pt
            _vals = []
            _sub = _fG[max(0, _iy[0]):_iy[1] + 1,
                       max(0, _ix[0]):_ix[1] + 1]
            for _r in range(len(_ys)):
                for _c in range(len(_xs)):
                    _v = _sub[_r, _c]
                    if np.isfinite(_v) and _pg.contains(
                            _Pt(float(_xs[_c]),
                                float(_ys[_r]))):
                        _vals.append(float(_v))
            if len(_vals) < 3:
                return None
            _ctr = _pg.centroid
            _icx = int(np.argmin(np.abs(_fx - _ctr.x)))
            _icy = int(np.argmin(np.abs(_fy - _ctr.y)))
            _cv = float(_fG[_icy, _icx])
            if _cv >= level:
                return max(_vals) - level
            return level - min(_vals)
        except Exception:
            return None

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
            # v6.63 建成区容差：线段 ≥50% 落在建成区内 → 平坦
            # 建成区的 DTM 微起伏是路拱/垫层、不是地形，用大
            # 容差简化，消除平地“面条”；容差只增不减（取大
            # 者），偏离上限随容差联动（见 _cap_l）。
            if _built_test is not None and built_union is not None:
                try:
                    _samp = seg[::_step]
                    _bx = np.array([p[0] for p in _samp], dtype=float)
                    _by = np.array([p[1] for p in _samp], dtype=float)
                    _in_b = _built_test(built_union, _bx, _by)
                    if len(_in_b) and float(np.mean(_in_b)) \
                            >= CONTOUR_BUILT_SHARE:
                        _tol_l = max(_tol_l,
                                     CONTOUR_BUILT_TOL_MM * mm
                                     * scale_mult)
                        stats["built_tol_lines"] = \
                            stats.get("built_tol_lines", 0) + 1
                except Exception:
                    pass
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
                _rel = _loop_relief(seg, lv)
                if _rel is not None \
                        and _rel < 0.5 * interval:
                    stats["dropped_loops_relief"] = \
                        stats.get("dropped_loops_relief",
                                  0) + 1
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
    # 上限（≤ 成品整线总长的 35%），超限按形状价值排序
    # 取舍（修复批 6 代全局抬阈值），避免缓坡区虚线泛滥
    # 又不饿死补形段。提取用成品平滑网格，几何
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
                        # 浅丘不冠顶（r103 乙组 7 二轮）：
                        # 闭合辅助环同样过高差判——环内
                        # 隆起 < 半个等高距者，辅助线不
                        # 得凭空给浅丘戴冠（主线环已滤
                        # 后 (−80,275) 残留的正是 87 m
                        # 辅助环，丘顶仅高出零点几米）。
                        _relf = _loop_relief(_seg, _lv)
                        if _relf is not None and \
                                _relf < 0.5 * interval:
                            stats["form_dropped_relief"] = \
                                stats.get(
                                    "form_dropped_relief",
                                    0) + 1
                            continue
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
        # 形状价值排序（修复批 6，2026-11-19）：旧法超
        # 上限就全局抬间距阈值（QE 实测 2.6→5.6 mm），
        # 把缓坡上真正补形的线和陡坡边的噪声线一并饿
        # 死——成图的辅助线密度恰集中在形状读不出处
        # （C3 缓坡实证）。改法：基础阈值下全收，按
        # 转角密度（rad/m，形状信息量；闭合小圈另加
        # 权——小丘/浅洼整线画不出、全靠它）排序，贪
        # 心留到总长上限为止，低价值段整段让位。
        _tot0 = sum(_line_len(s) for s in _picked)
        if _tot0 > _share_cap * _full_len:
            def _shape_score(_seg):
                if len(_seg) < 3:
                    return 0.0
                _tot = 0.0
                for _a, _b, _c in zip(_seg, _seg[1:],
                                      _seg[2:]):
                    _v1 = (_b[0] - _a[0], _b[1] - _a[1])
                    _v2 = (_c[0] - _b[0], _c[1] - _b[1])
                    _n1 = math.hypot(*_v1)
                    _n2 = math.hypot(*_v2)
                    if _n1 < 1e-9 or _n2 < 1e-9:
                        continue
                    _cos = max(-1.0, min(1.0, (
                        _v1[0] * _v2[0] + _v1[1] * _v2[1])
                        / (_n1 * _n2)))
                    _tot += math.acos(_cos)
                _closed = len(_seg) >= 4 and math.dist(
                    _seg[0], _seg[-1]) < 1e-6
                return _tot / max(_line_len(_seg), 1.0) \
                    + (0.05 if _closed else 0.0)

            _picked.sort(key=_shape_score, reverse=True)
            _cap_len = _share_cap * _full_len
            _kept_s, _acc_len = [], 0.0
            for _seg in _picked:
                _L = _line_len(_seg)
                if _acc_len + _L <= _cap_len or not _kept_s:
                    _kept_s.append(_seg)
                    _acc_len += _L
            stats["form_dropped_shape"] = \
                len(_picked) - len(_kept_s)
            _picked = _kept_s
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
    # 治理 G1（v6.66）：road_meta 给出时按索引平行切分，
    # 先验 strict，不许短表索引错位/越界静默。
    if road_meta is not None:
        _gov.check_pairing(roads, road_meta,
                           "apply_step_runs 入口")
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
    items, _filled = normalise_survey_items(items)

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


def _right_angle_share(p):
    """边界顶点中近直角转角的占比。栅格提取的多边形满
    是直角（台阶边），矢量/手绘面很少——以此识别哪些
    面是栅格来源、需要自然化平滑，与坐标系朝向无关。"""
    import math as _m
    try:
        coords = list(p.exterior.coords)
    except Exception:
        return 0.0
    if len(coords) < 5:
        return 0.0
    n = 0
    tot = 0
    for i in range(1, len(coords) - 1):
        ax = coords[i][0] - coords[i - 1][0]
        ay = coords[i][1] - coords[i - 1][1]
        bx = coords[i + 1][0] - coords[i][0]
        by = coords[i + 1][1] - coords[i][1]
        la = _m.hypot(ax, ay)
        lb = _m.hypot(bx, by)
        if la < 1e-9 or lb < 1e-9:
            continue
        tot += 1
        if abs((ax * bx + ay * by) / (la * lb)) < 0.09:
            n += 1
    return n / tot if tot else 0.0


def _tiered_smooth_poly(q, step_m=9.0):
    """分档平滑单个多边形（与 smooth_canopy_faces 同口
    径的抽稀＋Chaikin 链，档位按 areas 面收紧：强档容
    差 1.2×step 压 30 m 窗口尺度的成块、漂移上限
    0.8×step；中档 0.8/0.6；柔档 0.4/0.4。小面
    （<400 m²）只走柔档，防被大容差抽稀吃掉。每档都
    过面积/漂移校验，不过自动降档，再不过保原面。"""
    tiers = ((1.2 * step_m, 0.8 * step_m, 0.08, 3),
             (0.8 * step_m, 0.6 * step_m, 0.06, 2),
             (0.4 * step_m, 0.4 * step_m, 0.05, 2))
    if q.area < 400.0:
        tiers = tiers[2:]
    for _tol, _cap, _atol, _rounds in tiers:
        _g = _smooth_one_poly(q, _tol, _cap,
                              area_tol=_atol, rounds=_rounds)
        if not _g.equals(q):
            return _g
    return q


def _mean_turn_deg(p):
    """边界顶点的平均绝对转角（度）。缓冲弧/圆盘类合
    成面的转角小而均匀（完美弧线），天然边界转角分
    布杂——以此识别「不正常半圆」类合成边界。"""
    import math as _m
    try:
        coords = list(p.exterior.coords)
    except Exception:
        return 99.0
    if len(coords) < 6:
        return 99.0
    tot = 0.0
    n = 0
    for i in range(1, len(coords) - 1):
        ax = coords[i][0] - coords[i - 1][0]
        ay = coords[i][1] - coords[i - 1][1]
        bx = coords[i + 1][0] - coords[i][0]
        by = coords[i + 1][1] - coords[i][1]
        la = _m.hypot(ax, ay)
        lb = _m.hypot(bx, by)
        if la < 1e-9 or lb < 1e-9:
            continue
        c = max(-1.0, min(1.0, (ax * bx + ay * by) / (la * lb)))
        tot += _m.degrees(_m.acos(c))
        n += 1
    return tot / n if n else 99.0


def _jitter_poly(q, amp=0.7):
    """给合成弧面加确定性的微扰（种子取面心，同图同
    结果）：顶点沿随机方向偏移 ≤amp 米，打破完美圆
    弧/正圆，再交分档平滑成自然曲线。无效则修补，
    修不好返回原面。"""
    import random as _rnd
    try:
        c = q.centroid
        rng = _rnd.Random(int(c.x * 7) * 1000003
                          + int(c.y * 7))
        ext = [(x + rng.uniform(-amp, amp),
                y + rng.uniform(-amp, amp))
               for x, y in q.exterior.coords[:-1]]
        if len(ext) < 3:
            return q
        g = Polygon(ext, [list(r.coords)
                          for r in q.interiors])
        if not g.is_valid:
            g = g.buffer(0)
        if g.is_empty or g.geom_type != "Polygon":
            return q
        if abs(g.area - q.area) > 0.12 * q.area:
            return q
        return g
    except Exception:
        return q


def smooth_raster_veg_faces(faces, step_m=9.0,
                            kinds=("forest", "veg_slow",
                                   "veg_walk", "veg_fight",
                                   "under_slow",
                                   "under_fight")):
    """植被面自然化（2026-11-19 Lijian 定案：植被边界
    不要锐角、不要小矩形台阶、平滑过渡）：对 (kind,
    poly) 列表中栅格来源的植被面做分档平滑；矢量来
    源的面（OSM 手绘边界、真直角地物）不碰。返回
    (新列表, 改动面数)。
    r78 加强（黄圈裁决：边缘棱角＋不正常半圆）：
    识别门由直角占比 ≥0.30 放宽到 ≥0.18（半平滑过
    的台阶面此前漏网）；另加合成弧门——顶点 ≥25 且
    平均转角 ≤14° 的光滑合成曲线（缓冲半圆/圆盘
    边）先微扰破弧再平滑。"""
    out = []
    changed = 0
    for k, p in faces:
        if k not in kinds or p is None or p.is_empty:
            out.append((k, p))
            continue
        try:
            parts = list(p.geoms) \
                if p.geom_type == "MultiPolygon" else [p]
            new_parts = []
            ch = False
            for q in parts:
                if q.is_empty:
                    continue
                _nv = len(list(q.exterior.coords))
                if _right_angle_share(q) >= 0.18:
                    g = _tiered_smooth_poly(q, step_m)
                    if not g.equals(q):
                        ch = True
                    new_parts.append(g)
                elif _nv >= 25 and _mean_turn_deg(q) <= 14.0:
                    g = _tiered_smooth_poly(_jitter_poly(q),
                                            step_m)
                    if not g.equals(q):
                        ch = True
                    new_parts.append(g)
                else:
                    new_parts.append(q)
            if not new_parts:
                out.append((k, p))
                continue
            newp = unary_union(new_parts) \
                if len(new_parts) > 1 else new_parts[0]
            if ch and not newp.is_empty:
                out.append((k, newp))
                changed += 1
            else:
                out.append((k, p))
        except Exception:
            out.append((k, p))
    return out, changed


def median_shape(poly, min_len=12.0, min_aspect=3.0):
    """隔离带形判据（2026-11-20 Lijian 定案：隔离带
    绿化不能按尺寸忽略——长条种植带面积小但属人工
    地物表达）：最小外接旋转矩形的长边 ≥min_len m
    且长宽比 ≥min_aspect 者判为带状（隔离带/分车
    带种植），各忽略/选画工序须豁免。"""
    try:
        if poly is None or poly.is_empty:
            return False
        rr = poly.minimum_rotated_rectangle
        cs = list(rr.exterior.coords)
        if len(cs) < 4:
            return False
        import math as _m
        sides = []
        for a, b in zip(cs, cs[1:]):
            sides.append(_m.hypot(b[0] - a[0],
                                  b[1] - a[1]))
        sides = [s for s in sides if s > 0.01]
        if len(sides) < 2:
            return False
        lo, sh = max(sides), min(sides)
        return lo >= min_len and lo / max(sh, 0.01) \
            >= min_aspect
    except Exception:
        return False


def _median_identity(u, paved_u, dividers_u, veh_u):
    """隔离带身份判据（r102，Lijian 2026-11-20 18:26
    裁定：「隔离带的绿植是不能跨越的」——分隔带栽植
    是密植屏障灌木，整带 410 下限，不走面积中位）：
    ① 带域 ≥50% 落在停车场分隔带域（organize 预扫的
       relation 内环，org_meta parking_dividers）内；或
    ② 带域长轴法向两侧都邻接车行面（铺装面∪车行道
       带）：外扩 6 m 环带与车行面的接触域按长轴分
       左右，两侧接触面积各 ≥max(带面积 10%, 20 m²)
       ——道路中央分隔带形态（两侧都是车行道）。
    只有一侧邻车行面的是路缘绿化带、不是隔离带。
    ②另有形状门：旋转矩形长 ≥40 m、均宽（面积/
    长）≤18 m、长宽比 ≥2.5——两条街之间的整块
    公园/林地（宽数十米）两侧也邻车行面，但那是
    街区、不是隔离带（r102 首渲实测：4,392 m² 林
    块与 4,543 m² 花园床簇被②误纳，加门排除；
    真分隔带宽数米至十余米、沿路延展）。均宽而
    非矩形短边：分隔带域常是分段链/L 形，矩形短
    边会把链宽误算成数十米（Cambie 主带 1,512 m²
    曾被短边口径误杀，二渲修正）。"""
    if u is None or u.is_empty:
        return False
    if dividers_u is not None:
        try:
            if u.intersection(dividers_u).area \
                    >= 0.5 * u.area:
                return True
        except Exception:
            pass
    if veh_u is None:
        return False
    try:
        _rr0 = u.minimum_rotated_rectangle
        _cs0 = list(_rr0.exterior.coords)
        _sd = [math.hypot(b[0] - a[0], b[1] - a[1])
               for a, b in zip(_cs0, _cs0[1:])]
        _sd = [s for s in _sd if s > 0.01]
        if len(_sd) < 2:
            return False
        _L0 = max(_sd)
        _W0 = u.area / max(_L0, 0.01)
        if _L0 < 40.0 or _W0 > 18.0 \
                or _L0 / max(_W0, 0.01) < 2.5:
            return False
    except Exception:
        return False
    try:
        ring = u.buffer(6.0).difference(u)
        contact = ring.intersection(veh_u)
        if contact is None or contact.is_empty:
            return False
        rr = u.minimum_rotated_rectangle
        cs = list(rr.exterior.coords)
        edges = []
        for a, b in zip(cs, cs[1:]):
            edges.append((math.hypot(b[0] - a[0],
                                     b[1] - a[1]), a, b))
        if not edges:
            return False
        edges.sort(reverse=True)
        _, _a, _b = edges[0]
        _ax = (_b[0] - _a[0], _b[1] - _a[1])
        _L = math.hypot(*_ax) or 1.0
        _ax = (_ax[0] / _L, _ax[1] / _L)
        _c0 = u.centroid
        _left = _right = 0.0
        for part in _polygonal_parts(contact):
            _cc = part.centroid
            _s = _ax[0] * (_cc.y - _c0.y) \
                - _ax[1] * (_cc.x - _c0.x)
            if _s >= 0:
                _left += part.area
            else:
                _right += part.area
        _need = max(0.10 * u.area, 20.0)
        return _left >= _need and _right >= _need
    except Exception:
        return False


def unify_green_belts(faces, paved_gap=4.0, join_gap=8.0,
                      min_group_area=250.0, slope_fn=None,
                      slope_thr=None, dividers_u=None,
                      veh_u=None, shrub_fn=None,
                      shrub_thr=0.20, protect_pts=None,
                      road_cut_u=None, protect_kinds=None):
    """绿化带整带认定（r97 定性层第一步；r98 第二步，
    2026-11-20 Lijian 定性总纲：「制图员整带按深绿
    判，是因为他先认出这是绿化带」——身份在先、定
    级在后）。在全部判级工序之后、收官修饰之前运
    行：把贴着铺装平面边缘的植被认成「一条带」整
    带定级成形，不许信号把整带切成条纹/白缝：
    ① 景观栽植带（带内景观面面积占多数）→ 整带
       橄榄（park）；
    ② 植被带 → 整带一色，级由带核心定（r98 改：
       被包围的接缝小面与缘带条不计入序数中位——
       r97 实证整带中位被 405/406 缝面拖浅一档）；
    ③ 建成综合体语境（r98 新增）：综合体包络（建
       筑＋铺装并集外扩 30 m、填洞）内、贴铺装边、
       成弧/成带的景观面与小碎植被面，按位置认景
       观带身份——组面积 ≥70% 落包络内且成员皆非
       林地大面者，整带橄榄（QE 山顶上圆：圆顶北
       弧带与餐厅床面在 r97 均未成带——弧带碎片不
       过带状门、床面类别不在候选内，身份只能由位
       置给出）；
    ④ 大面缘带条（r98 新增）：≥900 m² 的植被大
       面贴铺装边时，其 14 m 缘带条可作带成员（带
       身份由位置与贴边形态给出）——r97 实证停车
       场南带西段不是碎片而是大片林面的南缘，严
       格带状门整段落空。缘带条只入带域、不参与
       定级（其母面级是林内判读，不是缘的判读）。
    床带簇不在本函数内（r100 十诊改架构）：簇通
       道前置时消费面会整体搅乱带分组（九轮诊断
       实证），改由 unify_bed_clusters 在整带认定
       之后独立运行、只改色不改形。
    坡度加深（r100 B）：带域连通片按片形＋片均
       坡度加深一级（slope_fn/slope_thr 注入；作
       用域论证见 _deepen_part 注）。
    候选门（严格路）：带状（median_shape：长
    ≥12 m、长宽比 ≥3）、旋转矩形短边 2.5–26 m、
    距铺装面 ≤paved_gap m。带域只由候选面并集构
    成（不外扩、不闭合——闭合只许用于扣减掩膜，
    r74 通则）；带域从全部植被/景观面中差分后以
    单面回填。返回 (新列表, 统计 dict)。
    ORIMAP_BELT_DEBUG=1 时逐组打印诊断。"""
    _veg = ("forest", "veg_slow", "veg_walk",
            "veg_fight", "under_slow", "under_fight")
    _land = ("park", "island", "garden", "flowerbed")
    _ord = {"forest": 0, "veg_slow": 1, "under_slow": 1,
            "veg_walk": 2, "veg_fight": 3,
            "under_fight": 3}
    _kind_by_ord = {0: "forest", 1: "veg_slow",
                    2: "veg_walk", 3: "veg_fight"}
    stats = {"belts": 0, "olive": 0, "graded": 0,
             "faces_in": 0, "strips": 0, "context": 0,
             "olive_pos": 0, "slope_up": 0,
             "slope_skip": 0, "median": 0,
             "median_list": [], "shrub_up": 0,
             "shrub_skip": 0}
    _dbg = bool(os.environ.get("ORIMAP_BELT_DEBUG"))
    try:
        paved = [p for k, p in faces if k == "paved"
                 and p is not None and not p.is_empty]
        if not paved:
            return faces, stats
        paved_u = unary_union(paved)

        def _sides(p):
            rr = p.minimum_rotated_rectangle
            cs = list(rr.exterior.coords)
            ss = []
            for a, b in zip(cs, cs[1:]):
                ss.append(math.hypot(b[0] - a[0],
                                     b[1] - a[1]))
            return [s for s in ss if s > 0.01]

        # 建成综合体包络（r98 ③ 的包络构造前置，r100
        # 床带簇通道也要用）：建筑（roof）＋铺装并集
        # 外扩 30 m、逐片填洞。
        _env = None
        try:
            _hard = [p for k, p in faces
                     if k in ("paved", "roof")
                     and p is not None and not p.is_empty]
            if _hard:
                _hb = unary_union(_hard).buffer(30.0)
                _parts = list(_hb.geoms) \
                    if hasattr(_hb, "geoms") else [_hb]
                _env = unary_union(
                    [Polygon(g.exterior) for g in _parts
                     if not g.is_empty])
        except Exception:
            _env = None
        # 住宅语境域（r103 橄榄审计）：住宅块内的花园
        # 条带不是景观带——成图按住宅地（白）读，位
        # 置/景观认橄榄在住宅语境一律不火（QE 帧西
        # 侧住宅区 8 条误认实证）。
        _res_u = None
        try:
            _res = [p for k, p in faces
                    if k == "residential"
                    and p is not None and not p.is_empty]
            if _res:
                _res_u = unary_union(_res)
        except Exception:
            _res_u = None
        _used = set()
        # 定点插桩（r110，env ORIMAP_BELT_WATCH=<pkl
        # 路径>，内容 [(name, poly), ...]）：逐工序
        # dump 观察多边形内的 kind 覆盖与相交面清单，
        # 定位带阶重差分切散背书面/芯面的确切工序。
        # 无 env 时零开销、行为不变。
        _watch = []
        if os.environ.get("ORIMAP_BELT_WATCH"):
            try:
                import pickle as _pk_w
                with open(os.environ[
                        "ORIMAP_BELT_WATCH"], "rb") as _f:
                    _watch = _pk_w.load(_f)
            except Exception as _we:
                print(f"    [带插桩] 观察多边形加载失败"
                      f"（{_we}）")
                _watch = []

        def _watch_dump(_stage, _flist):
            if not _watch:
                return
            for _wn, _wp in _watch:
                _cov = {}
                _big = []
                for _k, _p in _flist:
                    if _p is None or _p.is_empty:
                        continue
                    try:
                        _ia = _p.intersection(_wp).area
                    except Exception:
                        continue
                    if _ia < 1.0:
                        continue
                    _cov[_k] = _cov.get(_k, 0.0) + _ia
                    if _ia >= 50.0:
                        _big.append((_k, round(_p.area),
                                     round(_ia)))
                print(f"    [带插桩·{_stage}] {_wn} "
                      f"覆盖 "
                      + " ".join(
                          f"{_k}:{_v:.0f}"
                          for _k, _v in sorted(
                              _cov.items(),
                              key=lambda kv: -kv[1]))
                      + f" | 大面 {_big}")
        _watch_dump("in", faces)

        def _slope_grade(_bk, _u):
            """组坡度采样（仅供带诊断打印，不再改
            级）：组级整域加深已废——r100 首渲实证
            误伤 q9（其实勘定值面是南带巨组的一个
            宽面连通片，整域加深把它一并推深）。
            现行加深作用域见回填处 _deepen_part。"""
            if slope_fn is None or slope_thr is None:
                return _bk, None
            try:
                return _bk, slope_fn(_u)
            except Exception:
                return _bk, None

        def _deepen_part(_bk, _q):
            """带域连通片坡度加深（r100 B，Lijian 2026-11-20
            15:15 裁定：通过性＝植被×坡度合成；作用域经三轮
            标定收定，片须带形且片均坡度 ≥slope_thr（0.22）
            → 加深一级，封顶 410；橄榄不加深）——r121 起默
            认关闭：该裁定已于 2026-11-21 被废止（执行规则表
            为准：坡度只触发核查，不加深等级）。
            ORIMAP_SLOPE_DEEPEN=1 可显式重开（A/B 复现用）。
            注意与位置认定里的坡度反向门区分：后者（坡陡则
            不认位置橄榄）合规，保留。"""
            import os as _os
            if _os.environ.get("ORIMAP_SLOPE_DEEPEN", "0") != "1":
                return _bk
            if _bk == "park" or _bk not in _ord \
                    or slope_fn is None \
                    or slope_thr is None:
                return _bk
            if _ord[_bk] >= 3:
                return _bk
            try:
                if not median_shape(_q, min_len=12.0,
                                    min_aspect=3.0):
                    return _bk
                _s = slope_fn(_q)
            except Exception:
                return _bk
            if _s is None:
                stats["slope_skip"] += 1
                return _bk
            if _s >= slope_thr:
                stats["slope_up"] += 1
                return _kind_by_ord[_ord[_bk] + 1]
            return _bk

        def _segment_floor(_bk, _q):
            """带片沿轴分段下限（r111 F4，B-05：带按
            25–30 m 分段定级）。整片均值两头误判：密
            段被稀释（D-V6 带内 410 碎裂、成图整读）
            与疏段被误抬（D-V7 南带东段整片 410、成
            图镶嵌）。r108 两版片内剖分净负的教训在
            作用域——无门剖分切碎 q9 宽面宿主；本版
            只剖已过带形门的片（宽面永不入），宿主
            片另由调用方 protect_pts 整片排除在先。
            切法：旋转矩形长轴按 27 m 切片，段均
            S27 ≥ shrub_thr → 该段下限（段命中隔离
            判据 → 橄榄）；段 <60 m² 随前段；下限
            碎片 <25 m² 归原级防 speck。采用条件：
            下限面积 ≥60 m² 且 ≤92% 片面积（全密/
            全疏回落整片逻辑）。"""
            try:
                _rr = _q.minimum_rotated_rectangle
                _rc = list(_rr.exterior.coords)
                if len(_rc) < 5:
                    return None
                _edges = []
                for _a, _b in zip(_rc, _rc[1:]):
                    _edges.append((math.hypot(
                        _b[0] - _a[0], _b[1] - _a[1]),
                        _a, _b))
                _edges.sort(key=lambda e: -e[0])
                _L, _a0, _a1 = _edges[0]
                if _L < 40.0:
                    return None
                _ux, _uy = ((_a1[0] - _a0[0]) / _L,
                            (_a1[1] - _a0[1]) / _L)
                _vx = _vy = None
                _W = 0.0
                for _len2, _b0, _b1 in _edges[1:]:
                    if _len2 <= 0.01 \
                            or _len2 >= _L - 1e-6:
                        continue
                    if math.hypot(_b0[0] - _a0[0],
                                  _b0[1] - _a0[1]) \
                            < 1e-6:
                        _vx, _vy = (
                            (_b1[0] - _b0[0]) / _len2,
                            (_b1[1] - _b0[1]) / _len2)
                        _W = _len2
                        break
                    if math.hypot(_b1[0] - _a0[0],
                                  _b1[1] - _a0[1]) \
                            < 1e-6:
                        _vx, _vy = (
                            (_b0[0] - _b1[0]) / _len2,
                            (_b0[1] - _b1[1]) / _len2)
                        _W = _len2
                        break
                if _vx is None:
                    return None
                _n = max(1, int(round(_L / 27.0)))
                _step = _L / _n
                _slices = []
                for _i in range(_n):
                    _t0 = _i * _step \
                        - (2.0 if _i == 0 else 0.0)
                    _t1 = (_i + 1) * _step \
                        + (2.0 if _i == _n - 1
                           else 0.0)
                    _corn = []
                    for _t, _w in ((_t0, -2.0),
                                   (_t1, -2.0),
                                   (_t1, _W + 2.0),
                                   (_t0, _W + 2.0)):
                        _corn.append((
                            _a0[0] + _ux * _t
                            + _vx * _w,
                            _a0[1] + _uy * _t
                            + _vy * _w))
                    _inter = _q.intersection(
                        Polygon(_corn))
                    if _inter is None \
                            or _inter.is_empty:
                        _slices.append(None)
                    else:
                        _slices.append(_inter)
                _dec = []
                _prev = False
                for _poly in _slices:
                    if _poly is None \
                            or _poly.area < 60.0:
                        _dec.append(_prev)
                        continue
                    _sv = shrub_fn(_poly)
                    _fl = (_sv is not None
                           and _sv >= shrub_thr)
                    _dec.append(_fl)
                    _prev = _fl
                _floor_parts, _base_parts = [], []
                for _poly, _fl in zip(_slices, _dec):
                    if _poly is None:
                        continue
                    for _part in _polygonal_parts(
                            _poly):
                        if _fl and _part.area >= 25.0:
                            _floor_parts.append(_part)
                        else:
                            _base_parts.append(_part)
                _fa = sum(p.area for p in _floor_parts)
                if _fa < 60.0 or _fa > 0.92 * _q.area:
                    _why = "low" if _fa < 60.0 \
                        else "full"
                    stats["seg_none_" + _why] = \
                        stats.get(
                            "seg_none_" + _why, 0) + 1
                    return None
                _res = []
                if _floor_parts:
                    _fu = unary_union(_floor_parts)
                    for _part in _polygonal_parts(_fu):
                        if _part.area < 10.0:
                            continue
                        if _median_identity(
                                _part, paved_u,
                                dividers_u, veh_u):
                            stats["iso_piece"] = \
                                stats.get(
                                    "iso_piece", 0) + 1
                            _res.append(
                                ("garden", _part))
                        else:
                            _res.append(
                                ("veg_fight", _part))
                if _base_parts:
                    _bu = unary_union(_base_parts)
                    for _part in _polygonal_parts(_bu):
                        if _part.area >= 10.0:
                            _res.append((_bk, _part))
                if not _res:
                    return None
                stats["seg_floor"] = stats.get(
                    "seg_floor", 0) + 1
                stats.setdefault(
                    "seg_list", []).append(
                    (round(_q.centroid.x),
                     round(_q.centroid.y),
                     round(_q.area), round(_fa)))
                return _res
            except Exception:
                return None

        def _shrub_apply(_bk, _q):
            """带域连通片灌木下限（r108，逐块误差台
            账＋证据采样实证：南带 fin 410 区 S27 均
            值 0.278、北带 0.499，fin 408 区仅
            0.086——密灌栽植带深绿与 r102 隔离带裁
            定同源）。返回 [(kind, poly), ...]：整片
            达标且带形 → 整片 veg_fight，否则原样。
            片内剖分两版实证净负已撤（见函数内注）；
            探针/裁决点宿主片由 refill 的
            protect_pts 整片保护。橄榄不抬；无采样
            跳过并计数。"""
            if _bk == "park" or _bk not in _ord \
                    or shrub_fn is None or _ord[_bk] >= 3:
                return [(_bk, _q)]
            try:
                _s = shrub_fn(_q)
            except Exception:
                return [(_bk, _q)]
            if _s is None:
                stats["shrub_skip"] += 1
                return [(_bk, _q)]
            _shape_ok = median_shape(
                _q, min_len=12.0, min_aspect=3.0)
            if not _shape_ok:
                # 缘林带形兜底（r109，南带主面实证）：
                # 弧形宽带片的旋转矩形被弧垂撑宽、长
                # 宽比过不了 3.0——带形改按「沿边长＋
                # 均宽＋贴边」判：长边 ≥60 m、均宽
                # （面积/长边）≤48 m、≥65% 面积在铺
                # 装 24 m 内。主面南带片即此形态。
                try:
                    _rr = _q.minimum_rotated_rectangle
                    _rc = list(_rr.exterior.coords)
                    _sd = [math.hypot(
                        b[0] - a[0], b[1] - a[1])
                        for a, b in zip(_rc, _rc[1:])]
                    _sd = [x for x in _sd if x > 0.01]
                    if len(_sd) >= 2:
                        _lo = max(_sd)
                        _shape_ok = (
                            _lo >= 60.0
                            and _q.area / _lo <= 48.0
                            and _q.intersection(
                                paved_u.buffer(24.0)).area
                            >= 0.65 * _q.area)
                except Exception:
                    _shape_ok = False
            if _shape_ok and _q.area >= 400.0 \
                    and os.environ.get(
                        "ORIMAP_R111_F4", "1") != "0":
                stats["seg_try"] = stats.get(
                    "seg_try", 0) + 1
                _seg = _segment_floor(_bk, _q)
                if _seg is not None:
                    return _seg
            if _s >= shrub_thr and _shape_ok:
                # 隔离身份翻橄榄（2026-11-21 裁定：
                # 认定隔离带就是橄榄绿）——片本身过
                # 隔离判据（分隔带域内/两侧车行夹持）
                # 者，表达改 ISSprOM 520 橄榄（kind
                # garden），不再实填 410；不可跨越的
                # 通过性语义不变。
                if _median_identity(_q, paved_u,
                                    dividers_u, veh_u):
                    stats["iso_piece"] = stats.get(
                        "iso_piece", 0) + 1
                    stats.setdefault(
                        "iso_list", []).append(
                        (round(_q.centroid.x),
                         round(_q.centroid.y),
                         round(_q.area), _bk))
                    return [("garden", _q)]
                stats["shrub_up"] += 1
                return [("veg_fight", _q)]
            # 片内剖分两版实证净负、定版不采用：无门
            # 剖分切碎 q9 宿主宽面（2,760.8→159.6
            # m²）；rim 区剖分仍使 q9 宿主面 −121.6
            # m²（下游差分连动）且 410→408 对不降
            # 反升。南带主面（6,633 m² veg_walk）四
            # 版均未翻——它不是带域连通片而是林分
            # 面，够不着是身份归属问题，记残差归林
            # 分/身份层。整片下限只管真带形片。
            return [(_bk, _q)]

        # cand 条目：(kind, poly, role)
        # role: frag 严格碎片 / strip 大面缘带条 /
        #       context 综合体语境面
        cand = []
        for k, p in faces:
            if p is None or p.is_empty:
                continue
            if k in _veg or k in ("park", "island"):
                if k == "park" and p.area > 4000.0:
                    continue
                if not median_shape(p, min_len=12.0,
                                    min_aspect=3.0):
                    continue
                sides = _sides(p)
                if len(sides) < 2:
                    continue
                if not (2.5 <= min(sides) <= 26.0):
                    continue
                if p.distance(paved_u) > paved_gap:
                    continue
                cand.append((k, p, "frag"))
                _used.add(id(p))
        # ④ 大面缘带条：≥700 m² 植被大面贴铺装边 →
        # 取其 16 m 缘带条作带成员（只入域、不定级）。
        # 距离门 8 m 而非 paved_gap：带与铺装面之间
        # 常隔一条环路（线、非面）——QE 停车场南带
        # 西段 r98 首渲实证：母面距铺装面 ~6 m、4 m
        # 门整段落空。带条仍只取母面内 ≤16 m 的部
        # 分，带域纪律不变。
        try:
            _edge_u = paved_u.buffer(16.0)
            for k, p in faces:
                if p is None or p.is_empty \
                        or id(p) in _used:
                    continue
                if k not in _veg or p.area < 700.0:
                    continue
                if p.distance(paved_u) > 8.0:
                    continue
                strip = p.intersection(_edge_u)
                if strip is None or strip.is_empty:
                    continue
                _parts = []
                for q in _polygonal_parts(strip):
                    if q.area < 120.0 \
                            or q.area > 0.5 * p.area:
                        continue
                    if not median_shape(
                            q, min_len=12.0,
                            min_aspect=2.5):
                        continue
                    _parts.append(q)
                # ⑤ 缘林面身份（r109，南带主面实证）：
                # 大面本身就是带体时，只切缘带条入域
                # 等于身份只认到一条边——主面（带阶
                # forest 8,580 m²）四版未翻的根源。证
                # 据链：面 ≥1,500 m²（林分尺度）＋缘
                # 带条占面 ≥45%（带体构成而非林缘擦
                # 边；首渲 18% 门把山顶西 stand（占
                # 0.36）也认了进来，其带域重差分把邻
                # 面 fin#114 山顶北缘 410 灌带 1,672
                # m² 吞回公园底——裁决背书区回归，
                # 三渲实证后收紧至南带主面实测值
                # 0.50 之下）＋沿边长 ≥60 m＋均宽
                # （面积/沿边长）≤48 m（带体而非林
                # 块）＋60 m 内锚得上 ≥1,000 m² 大铺
                # 装面（公园缘/广场缘的栽植带，非街
                # 侧野林）。过链者整面以 role=stand
                # 入组（带域仍由 30 m 限宽裁定，域外
                # 部分保留林分判读）；stand 与 strip
                # 同例不入核心中位（其林分级不是带
                # 级证据）。
                _is_stand = False
                if _parts and p.area >= 1500.0:
                    _strip_tot = sum(q.area
                                     for q in _parts)
                    _edge_len = 0.0
                    for q in _parts:
                        _sd = _sides(q)
                        if len(_sd) >= 2:
                            _edge_len = max(
                                _edge_len, max(_sd))
                    _anchored = False
                    try:
                        _maj = [g for g in
                                (list(paved_u.geoms)
                                 if hasattr(paved_u,
                                            "geoms")
                                 else [paved_u])
                                if g.area >= 1000.0]
                        _anchored = any(
                            p.centroid.distance(g)
                            <= 60.0 for g in _maj)
                    except Exception:
                        _anchored = False
                    if _strip_tot >= 0.45 * p.area \
                            and _edge_len >= 60.0 \
                            and p.area / max(
                                _edge_len, 1.0) <= 48.0 \
                            and _anchored:
                        _is_stand = True
                        cand.append((k, p, "stand"))
                        stats["stands"] = stats.get(
                            "stands", 0) + 1
                        stats.setdefault(
                            "stand_list", []).append(
                            (round(p.centroid.x),
                             round(p.centroid.y),
                             round(p.area),
                             round(_strip_tot
                                   / p.area, 2),
                             round(p.area
                                   / max(_edge_len,
                                         1.0), 1)))
                        _used.add(id(p))
                if not _is_stand:
                    for q in _parts:
                        cand.append((k, q, "strip"))
                        stats["strips"] += 1
                    # 只在真切出带条时才占位：一条没
                    # 切出带条的母面仍可走语境路
                    # （r98 三渲实证：964 m² 母面被空
                    # 占位堵死）。
                    if _parts:
                        _used.add(id(p))
        except Exception:
            pass
        # ③ 建成综合体包络：建筑（roof）＋铺装并集
        # 外扩 30 m、逐片填洞——围合区内的景观面按
        # 位置认身份（形状门放宽：长宽比 ≥1.6、短
        # 边 ≤30 m、距铺装 ≤14 m；景观小面 ≤300 m²
        # 免形状门）。
        # （包络 _env 已在函数前部构造，r100 前置。）
        if _env is not None:
            for k, p in faces:
                if p is None or p.is_empty \
                        or id(p) in _used:
                    continue
                if k not in _veg and k not in _land:
                    continue
                if k == "park" and p.area > 4000.0:
                    continue
                if p.area > 1600.0:
                    continue
                if k in _veg and p.area > 900.0:
                    continue
                if not _env.contains(p.centroid):
                    continue
                if p.distance(paved_u) > 12.0:
                    continue
                sides = _sides(p)
                if len(sides) < 2 or min(sides) > 30.0:
                    continue
                if not (k in _land and p.area <= 300.0):
                    if max(sides) / max(min(sides), 0.01) \
                            < 1.35:
                        continue
                cand.append((k, p, "context"))
                stats["context"] += 1
                _used.add(id(p))
        if _dbg and os.environ.get("ORIMAP_BELT_BOX"):
            # 框选诊断：ORIMAP_BELT_BOX=x0,x1,y0,y1
            # ——框内候选与未入选面逐一列出，定位断环。
            _bb = [float(v) for v in
                   os.environ["ORIMAP_BELT_BOX"].split(",")]
            _in = lambda p: _bb[0] <= p.centroid.x <= _bb[1] \
                and _bb[2] <= p.centroid.y <= _bb[3]
            _cand_ids = {id(p) for _, p, _ in cand}
            for k, p in faces:
                if p is None or p.is_empty or not _in(p):
                    continue
                _tag = "候选" if id(p) in _cand_ids \
                    else "未入选"
                print(f"    [带诊断·框] {_tag} {k} "
                      f"{p.area:.0f} m² 质心 "
                      f"{p.centroid.x:.0f},{p.centroid.y:.0f}")
            for k, p, role in cand:
                if _in(p) and id(p) not in {
                        id(q) for _, q in faces if q}:
                    print(f"    [带诊断·框] 候选({role}) "
                          f"{k} {p.area:.0f} m² 质心 "
                          f"{p.centroid.x:.0f},"
                          f"{p.centroid.y:.0f}")
        if not cand:
            return faces, stats
        # 间距分组（缓冲后连通者同组；语境面连接
        # 半径放宽到 6 m——弧带链节间距实测可达
        # 10 m 级）
        n = len(cand)
        parent = list(range(n))

        def _find(a):
            while parent[a] != a:
                parent[a] = parent[parent[a]]
                a = parent[a]
            return a

        buf = [p.buffer(6.0 if role == "context"
                        else join_gap / 2.0)
               for _, p, role in cand]
        for i in range(n):
            for j in range(i + 1, n):
                if buf[i].intersects(buf[j]):
                    ri, rj = _find(i), _find(j)
                    if ri != rj:
                        parent[ri] = rj
        groups = {}
        for i in range(n):
            groups.setdefault(_find(i), []).append(i)
        # 巨组拆分（r98 首渲实证：语境面＋缘带条的
        # 缓冲连通把停车场南带与南坡林地链成
        # 53,024 m² 一组——带是「一条边」的现象，
        # 链穿多条边就不再是一条带）：总面积
        # >8,000 m² 或包围盒对角 >300 m 的组，组
        # 内以小缓冲（1.5 m）就近再聚类——贴边成
        # 员多彼此相接、沿边成链，跨隙的远链在小
        # 缓冲下自然断开；再聚类后 ≤8,000 的子组
        # 成带，仍超限者放弃。（二版教训：按锚平
        # 面拆分行不通——无锚成员全帧同桶、贴边
        # 链按质心锚定会把整条带判给一个平面又整
        # 组超限，r98 四渲 9 个锚组被弃、南带正在
        # 其中。锚只保留给位置橄榄门与等级继承。）
        _major = [p for p in paved if p.area >= 1000.0]

        def _anchor(i):
            if not _major:
                return -1
            c = cand[i][1].centroid
            _bd, _bi = 60.0, -1
            for _mi, _mp in enumerate(_major):
                _d = c.distance(_mp)
                if _d < _bd:
                    _bd, _bi = _d, _mi
            return _bi

        def _recluster(idxs, radius=1.5):
            _par = {i: i for i in idxs}

            def _f(a):
                while _par[a] != a:
                    _par[a] = _par[_par[a]]
                    a = _par[a]
                return a

            _bf = {i: cand[i][1].buffer(radius)
                   for i in idxs}
            for _a in range(len(idxs)):
                for _b in range(_a + 1, len(idxs)):
                    _i, _j = idxs[_a], idxs[_b]
                    if _bf[_i].intersects(_bf[_j]):
                        _ri, _rj = _f(_i), _f(_j)
                        if _ri != _rj:
                            _par[_ri] = _rj
            _out = {}
            for i in idxs:
                _out.setdefault(_f(i), []).append(i)
            return list(_out.values())

        final_groups = []
        for idxs in groups.values():
            tot0 = sum(cand[i][1].area for i in idxs)
            _gu = unary_union([cand[i][1] for i in idxs])
            _diag = math.hypot(
                _gu.bounds[2] - _gu.bounds[0],
                _gu.bounds[3] - _gu.bounds[1])
            if tot0 <= 8000.0 and _diag <= 300.0:
                final_groups.append(idxs)
                continue
            # 先按锚平面分边（一条带只贴一个平面
            # 的边——r98 六渲实证：停车场南带与山
            # 顶南坡、东西两场边缘链成 25,777 m²
            # 一组，整组核心中位 forest，南带被判
            # 白等于没成带），每边内仍超限者再就近
            # 聚类；子组一律成带不放弃（带域另有
            # 30 m 限宽兜底，画到图上仍是贴边带）。
            _by_anchor = {}
            for i in idxs:
                _by_anchor.setdefault(_anchor(i),
                                      []).append(i)
            for _bucket in _by_anchor.values():
                _btot = sum(cand[i][1].area
                            for i in _bucket)
                if _btot <= 8000.0:
                    final_groups.append(_bucket)
                    continue
                for _sub in _recluster(_bucket):
                    final_groups.append(_sub)
                    _stot = sum(cand[i][1].area
                                for i in _sub)
                    if _stot > 8000.0 and _dbg:
                        print(f"    [带诊断] 分边子组 "
                              f"{_stot:.0f} m² 超限，"
                              f"仍成带（域限宽兜底）")
        # ── 护栏①：带合并逐连接段设门（r117 第一批，
        # Finch×ChatGPT 2026-11-22 收敛版；AB-r116 判
        # 定「保留＋收窄」的落码）──
        # 判定单位不是合并后的整带，而是「这次合并需
        # 要推定连续的那一段」：组内两候选面不直接相
        # 接、仅靠分组缓冲相连者＝一条新连接，逐条判。
        # 连接桥域＝两面凸包夹出的空隙（合并所推定连
        # 续的最小区域；首版以最近点连线为心、带宽两
        # 侧均分构桥，桥身必压铺装侧——否决 262 条多
        # 为此伪影，r117 首渲诊断后改凸包空隙）。
        #  · 两长边（桥域边界中不与两面边界重合的弦）
        #    各算「独立观测边缘支撑长度／该侧全长」：
        #    支撑＝侧弦采样点在容差内与独立测绘对象
        #    边界重合（铺装/水面/屋面/跑道面＋花坛/
        #    草地/林地/公园等测绘多边形边，即 paving
        #    edge / bed edge / maintenance line），且
        #    对象本体在边的另一侧（身份检查：边只证
        #    明对象到此为止，还须能定带体在边的哪一
        #    侧才算带体正证据；定级产物面——绿级面
        #    自身——的边界不算独立证据）。遮挡（无
        #    观测边缘）长度留在分母。两侧都 ≥2/3 才
        #    进自动合并候选（2/3 是本轮冻结的工程参
        #    数，不是规范值）。
        #  · 硬面几何横穿桥域 ≥1 m² → 否决该连接：
        #    保住通道、登记冲突。本函数输入内无中心
        #    线级证据，不据中心线切统一宽度假口。
        #  · 遮挡子段（轴向两侧皆无支撑、连续 ≥3 m）
        #    内含疑似开口/岔口/端点（硬面边界进入子
        #    桥域）→ 该连接分出另判：正式面不跨未证
        #    实的遮挡段合并。
        # 边缘容差按当地配准误差在看 fin 之前冻结：
        # QE 锚帧 r116 留出中位 2.02 m → 2.0 m（东叶
        # 6.7 m 只是该窗旁证，不是全图吸附半径）。
        # 逐连接决定记 stats["gate_segments"]；env
        # ORIMAP_BELT_GATE_LOG=<路径> 时另写 JSON。
        _GATE_TOL = 2.0
        _GATE_RATIO = 2.0 / 3.0
        _gate_log = []
        _gate_cnt = {"links": 0, "accept": 0,
                     "reject_ratio": 0, "veto_channel": 0,
                     "occluded_split": 0, "error": 0}
        try:
            _hard_fs = [p for k, p in faces
                        if k in ("paved", "water", "roof",
                                 "track")
                        and p is not None
                        and not p.is_empty]
            # 内部衔接判据用：输入植被面并集（桥面
            # 被既有植被面覆盖 ≥90% ⇒ 两候选本是同
            # 一植被连续面被管线碎片化，不跨通道、
            # 不主张新地面，免比率判）。
            _veg_cover_u = None
            try:
                _vcf = [p for k, p in faces
                        if (k in _veg or k in (
                            "garden", "flowerbed", "park",
                            "island", "bed_lav",
                            "bed_purple"))
                        and p is not None
                        and not p.is_empty]
                if _vcf:
                    _veg_cover_u = unary_union(_vcf)
            except Exception:
                _veg_cover_u = None
            if _veg_cover_u is None:
                stats["gate_cover_missing"] = 1
            _edge_fs = [p for k, p in faces
                        if k in ("paved", "water", "roof",
                                 "track", "garden",
                                 "flowerbed", "park", "island",
                                 "forest",
                                 "residential", "open",
                                 "pitch_grass", "pitch",
                                 "construction")
                        + _ks.CAMPUS_CONTAINER_KINDS
                        and p is not None
                        and not p.is_empty]
            if _hard_fs and _edge_fs:
                from shapely import STRtree as _STg
                from shapely.ops import \
                    nearest_points as _npg
                _ebnd = [p.boundary for p in _edge_fs]
                _etree = _STg(_ebnd)

                def _edge_ok(_sp, _cen):
                    """采样点支撑判定：容差内有独立对
                    象边界、且对象本体在与桥心相反的
                    一侧（带体与对象分居边界两侧）。"""
                    try:
                        for _hi in _etree.query(
                                _sp.buffer(
                                    _GATE_TOL + 0.6)):
                            _hf = _edge_fs[int(_hi)]
                            _b = _ebnd[int(_hi)]
                            if _b.distance(_sp) \
                                    > _GATE_TOL:
                                continue
                            if _hf.contains(_sp):
                                continue
                            _np = _npg(_b, _sp)[0]
                            _vx = _sp.x - _np.x
                            _vy = _sp.y - _np.y
                            _vl = math.hypot(_vx, _vy)
                            if _vl >= 1e-6:
                                _in = Point(
                                    _np.x - _vx / _vl
                                    * 0.4,
                                    _np.y - _vy / _vl
                                    * 0.4)
                            else:
                                # 采样点恰在边界上：以
                                # 桥心方向定内外
                                _cx = _cen[0] - _sp.x
                                _cy = _cen[1] - _sp.y
                                _cl = math.hypot(
                                    _cx, _cy)
                                if _cl < 1e-6:
                                    continue
                                _in = Point(
                                    _sp.x - _cx / _cl
                                    * 0.4,
                                    _sp.y - _cy / _cl
                                    * 0.4)
                            if _hf.contains(_in):
                                return True
                    except Exception:
                        return False
                    return False

                def _gate_link(_i, _j):
                    """单条新连接判定 → (outcome, rec)。
                    outcome: accept / reject_ratio /
                    veto_channel / occluded_split。"""
                    _A = cand[_i][1]
                    _B = cand[_j][1]
                    _pa, _pb = _npg(_A, _B)
                    _rec = {"i": _i, "j": _j,
                            "ki": cand[_i][0],
                            "kj": cand[_j][0],
                            "a": [round(_pa.x, 1),
                                  round(_pa.y, 1)],
                            "b": [round(_pb.x, 1),
                                  round(_pb.y, 1)],
                            "gap_m": round(
                                _pa.distance(_pb), 2)}
                    try:
                        _u = unary_union([_A, _B])
                        _gap = _u.convex_hull.difference(
                            _u)
                    except Exception:
                        _gap = None
                    if _gap is None or _gap.is_empty \
                            or _gap.area < 0.5:
                        _rec["outcome"] = "accept"
                        _rec["note"] = "no_gap_geometry"
                        return "accept", _rec
                    _gparts = [g for g in (
                        list(_gap.geoms)
                        if hasattr(_gap, "geoms")
                        else [_gap])
                        if g.geom_type == "Polygon"
                        and g.area >= 0.5]
                    if not _gparts:
                        _rec["outcome"] = "accept"
                        _rec["note"] = "no_gap_geometry"
                        return "accept", _rec
                    _gap = unary_union(_gparts)
                    _rec["gap_area_m2"] = round(
                        float(_gap.area), 1)
                    # 否决域＝连接走廊：两面互近端部
                    # （距对方面 ≤间隙+3 m 的部分）的
                    # 质心连线为轴、平均短边为宽的矩形
                    # 与凸包空隙的交——带体实际跨越间
                    # 隙所经的最小走廊（凸包空隙全域会
                    # 把两面侧方三角一并算入，首版实测
                    # 否决中位横穿 68.9 m² 多为侧三角压
                    # 铺装的伪影）。
                    _sd_a2 = _sides(_A)
                    _sd_b2 = _sides(_B)
                    _wa2 = min(_sd_a2) if _sd_a2 else 6.0
                    _wb2 = min(_sd_b2) if _sd_b2 else 6.0
                    _w2 = max(2.5, min(
                        26.0, 0.5 * (_wa2 + _wb2)))
                    _mA = _pa
                    _mB = _pb
                    try:
                        _nA = _A.intersection(
                            _B.buffer(
                                _pa.distance(_pb) + 3.0))
                        if not _nA.is_empty:
                            _mA = _nA.centroid
                        _nB = _B.intersection(
                            _A.buffer(
                                _pa.distance(_pb) + 3.0))
                        if not _nB.is_empty:
                            _mB = _nB.centroid
                    except Exception:
                        pass
                    _cdx = _mB.x - _mA.x
                    _cdy = _mB.y - _mA.y
                    _clen = max(math.hypot(_cdx, _cdy),
                                1e-6)
                    _cux, _cuy = _cdx / _clen, \
                        _cdy / _clen
                    _cvx, _cvy = -_cuy, _cux
                    _hw2 = _w2 / 2.0
                    _corr = Polygon([
                        (_mA.x + _cvx * _hw2,
                         _mA.y + _cvy * _hw2),
                        (_mB.x + _cvx * _hw2,
                         _mB.y + _cvy * _hw2),
                        (_mB.x - _cvx * _hw2,
                         _mB.y - _cvy * _hw2),
                        (_mA.x - _cvx * _hw2,
                         _mA.y - _cvy * _hw2)])
                    try:
                        _bridge = _gap.intersection(_corr)
                        if _bridge.is_empty:
                            _bridge = _corr
                    except Exception:
                        _bridge = _corr
                    # 硬面横穿走廊 → 通道否决；车行走
                    # 廊（veh_u：铺装∪车行道按实宽缓
                    # 冲，调用方注入）同列否决源但分开
                    # 记账——否决只是拒绝合并、不按缓
                    # 冲切口，不违「中心线不切假口」。
                    _xa = 0.0
                    try:
                        for _hf in _hard_fs:
                            if _bridge.intersects(_hf):
                                _xa += _bridge.intersection(
                                    _hf).area
                    except Exception:
                        _xa = 0.0
                    _xv = 0.0
                    if veh_u is not None:
                        try:
                            if _bridge.intersects(veh_u):
                                _xv = _bridge.intersection(
                                    veh_u).area
                        except Exception:
                            _xv = 0.0
                    _rec["hard_cross_m2"] = round(_xa, 2)
                    _rec["veh_cross_m2"] = round(_xv, 2)
                    if _xa >= 1.0 or _xv >= 1.0:
                        _rec["outcome"] = "veto_channel"
                        _rec["veto_src"] = (
                            "hard" if _xa >= 1.0
                            else "veh")
                        return "veto_channel", _rec
                    # 内部衔接豁免：桥面 ≥90% 已被输
                    # 入植被面覆盖 ⇒ 连接不跨任何地表
                    # 通道、带体不扩张到新地面，两候
                    # 选属同一植被连续面（被管线碎片
                    # 化），免长边支撑比判（比率判的
                    # 立法目的＝证明跨「间隙」的连接
                    # 是真对象边界相接；无间隙则无须
                    # 证明）。硬面否决已在上。
                    if _veg_cover_u is not None:
                        try:
                            _vc = _bridge.intersection(
                                _veg_cover_u).area
                        except Exception:
                            _vc = 0.0
                        _rec["bridge_veg_share"] = round(
                            _vc / max(_bridge.area,
                                      1e-9), 3)
                        if _rec["bridge_veg_share"] \
                                >= 0.90:
                            _rec["outcome"] = "accept"
                            _rec["note"] = "interior_join"
                            return "accept", _rec
                    # 轴：最近点对（横向并接时退化为
                    # 质心连线）
                    _ax, _ay = _pa.x, _pa.y
                    _bx, _by = _pb.x, _pb.y
                    if math.hypot(_bx - _ax,
                                  _by - _ay) < 0.5:
                        _ax, _ay = (_A.centroid.x,
                                    _A.centroid.y)
                        _bx, _by = (_B.centroid.x,
                                    _B.centroid.y)
                    _alen = max(math.hypot(
                        _bx - _ax, _by - _ay), 1e-6)
                    _ux, _uy = (_bx - _ax) / _alen, \
                        (_by - _ay) / _alen
                    _cen = (_gap.centroid.x,
                            _gap.centroid.y)
                    # 两长边：桥域边界扣除与 A/B 共
                    # 有的部分，按轴向叉积符号分侧
                    try:
                        _ch = _gap.boundary.difference(
                            _A.boundary).difference(
                            _B.boundary)
                    except Exception:
                        _ch = None
                    _side_segs = {1: [], -1: []}
                    if _ch is not None \
                            and not _ch.is_empty:
                        _lines = list(_ch.geoms) \
                            if hasattr(_ch, "geoms") \
                            else [_ch]
                        for _ln in _lines:
                            if _ln.geom_type \
                                    != "LineString" \
                                    or _ln.length < 0.3:
                                continue
                            _mx, _my = (
                                _ln.interpolate(
                                    0.5,
                                    normalized=True).x,
                                _ln.interpolate(
                                    0.5,
                                    normalized=True).y)
                            _sgn = 1 if (_ux
                                         * (_my - _ay)
                                         - _uy
                                         * (_mx - _ax)) \
                                >= 0 else -1
                            _side_segs[_sgn].append(_ln)
                    _ratios = {}
                    _sup_t = {1: [], -1: []}
                    for _sgn, _lns in _side_segs.items():
                        _tot = sum(ln.length
                                   for ln in _lns)
                        _sup = 0.0
                        for _ln in _lns:
                            _n = max(2, int(round(
                                _ln.length / 0.5)) + 1)
                            for _t in range(_n):
                                _pt = _ln.interpolate(
                                    _t / (_n - 1),
                                    normalized=True)
                                if _edge_ok(_pt, _cen):
                                    _sup += _ln.length \
                                        / (_n - 1)
                                    _tt = ((_pt.x - _ax)
                                           * _ux
                                           + (_pt.y - _ay)
                                           * _uy)
                                    _sup_t[_sgn].append(
                                        _tt)
                        _ratios[_sgn] = (
                            _sup / _tot) if _tot > 0 \
                            else 0.0
                    _rL = min(_ratios.get(1, 0.0), 1.0)
                    _rR = min(_ratios.get(-1, 0.0), 1.0)
                    _rec["ratio_left"] = round(_rL, 3)
                    _rec["ratio_right"] = round(_rR, 3)
                    # 遮挡子段：轴向逐站（0.5 m）两
                    # 侧 0.75 m 内皆无支撑采样
                    _all_t = sorted(_sup_t[1]
                                    + _sup_t[-1])
                    _occ_hit = False
                    _run0 = None
                    _stations = int(_alen / 0.5) + 1
                    for _si in range(_stations + 1):
                        _tt = _si * 0.5
                        _sup_any = any(
                            abs(_x - _tt) <= 0.75
                            for _x in _all_t)
                        if not _sup_any \
                                and _tt <= _alen:
                            if _run0 is None:
                                _run0 = _tt
                        else:
                            if _run0 is not None \
                                    and _tt - _run0 \
                                    >= 3.0:
                                # 子桥域：轴向该段 ×
                                # 桥域在该段的截面
                                _sx0 = _ax + _ux * _run0
                                _sy0 = _ay + _uy * _run0
                                _sx1 = _ax + _ux * _tt
                                _sy1 = _ay + _uy * _tt
                                _slab = Polygon([
                                    (_sx0 - _uy * 20.0,
                                     _sy0 + _ux * 20.0),
                                    (_sx1 - _uy * 20.0,
                                     _sy1 + _ux * 20.0),
                                    (_sx1 + _uy * 20.0,
                                     _sy1 - _ux * 20.0),
                                    (_sx0 + _uy * 20.0,
                                     _sy0 - _ux * 20.0)])
                                try:
                                    _sub = _gap.intersection(
                                        _slab)
                                except Exception:
                                    _sub = None
                                if _sub is not None \
                                        and not _sub.is_empty:
                                    try:
                                        for _hf in _hard_fs:
                                            if not _sub.intersects(
                                                    _hf.boundary):
                                                continue
                                            if _sub.intersection(
                                                    _hf).area \
                                                    >= 1.0:
                                                continue
                                            _occ_hit = True
                                            break
                                    except Exception:
                                        pass
                            _run0 = None
                        if _occ_hit:
                            break
                    if _occ_hit:
                        _rec["outcome"] = "occluded_split"
                        return "occluded_split", _rec
                    if _rL >= _GATE_RATIO \
                            and _rR >= _GATE_RATIO:
                        _rec["outcome"] = "accept"
                        return "accept", _rec
                    _rec["outcome"] = "reject_ratio"
                    return "reject_ratio", _rec

                def _gate_group(_idxs):
                    """组内连接门 → 接受连接的连通
                    分量表（被拒连接两侧不再同组）。"""
                    if len(_idxs) <= 1:
                        return [_idxs]
                    _edges = {i: set() for i in _idxs}
                    for _a in range(len(_idxs)):
                        for _b in range(_a + 1,
                                        len(_idxs)):
                            _i, _j = _idxs[_a], \
                                _idxs[_b]
                            if not buf[_i].intersects(
                                    buf[_j]):
                                continue
                            _dij = cand[_i][1].distance(
                                cand[_j][1])
                            if _dij <= 0.05:
                                _edges[_i].add(_j)
                                _edges[_j].add(_i)
                                continue
                            _gate_cnt["links"] += 1
                            _oc, _rec = _gate_link(
                                _i, _j)
                            _rec["group_size"] = \
                                len(_idxs)
                            _gate_log.append(_rec)
                            _gate_cnt[_oc] = \
                                _gate_cnt.get(_oc, 0) + 1
                            if _oc == "accept":
                                _edges[_i].add(_j)
                                _edges[_j].add(_i)
                    _seen = set()
                    _comps = []
                    for _i in _idxs:
                        if _i in _seen:
                            continue
                        _stack = [_i]
                        _comp = []
                        while _stack:
                            _u = _stack.pop()
                            if _u in _seen:
                                continue
                            _seen.add(_u)
                            _comp.append(_u)
                            _stack.extend(
                                _edges[_u] - _seen)
                        _comps.append(_comp)
                    return _comps

                _new_fg = []
                for _idxs in final_groups:
                    _new_fg.extend(_gate_group(_idxs))
                final_groups = _new_fg
        except Exception:
            _gate_cnt["error"] = 1
        stats["gate_links"] = _gate_cnt.get("links", 0)
        stats["gate_accept"] = _gate_cnt.get("accept", 0)
        stats["gate_reject_ratio"] = _gate_cnt.get(
            "reject_ratio", 0)
        stats["gate_veto_channel"] = _gate_cnt.get(
            "veto_channel", 0)
        stats["gate_occluded_split"] = _gate_cnt.get(
            "occluded_split", 0)
        stats["gate_error"] = _gate_cnt.get("error", 0)
        stats["gate_segments"] = _gate_log
        if os.environ.get("ORIMAP_BELT_GATE_LOG") \
                and _gate_log:
            try:
                with open(os.environ[
                        "ORIMAP_BELT_GATE_LOG"],
                        "w", encoding="utf-8") as _gf:
                    json.dump({"tol_m": _GATE_TOL,
                               "ratio": _GATE_RATIO,
                               "counts": _gate_cnt,
                               "segments": _gate_log},
                              _gf, ensure_ascii=False,
                              indent=1)
            except Exception:
                pass
        _graded = []
        for idxs in final_groups:
            tot = sum(cand[i][1].area for i in idxs)
            if tot < min_group_area:
                continue
            belt_u = unary_union([cand[i][1] for i in idxs])
            # 带域限宽：带是贴边现象，成员几何伸到
            # 距铺装 30 m 外的部分不入带域（只裁不
            # 扩，仍守带域⊆候选并集）。
            try:
                belt_u = belt_u.intersection(
                    paved_u.buffer(30.0))
            except Exception:
                pass
            if belt_u is None or belt_u.is_empty:
                continue
            land_a = sum(cand[i][1].area for i in idxs
                         if cand[i][0] in _land)
            _env_frac = 0.0
            if _env is not None:
                try:
                    _env_frac = belt_u.intersection(
                        _env).area / max(belt_u.area, 1.0)
                except Exception:
                    _env_frac = 0.0
            _res_frac = 0.0
            if _res_u is not None:
                try:
                    _res_frac = belt_u.intersection(
                        _res_u).area / max(belt_u.area, 1.0)
                except Exception:
                    _res_frac = 0.0
            if _res_frac >= 0.25:
                # 住宅语境：整组不认（成员保持原判，
                # 不追加带面）——r103 橄榄审计门。
                # 门槛 0.25：住宅条带半在路缘（不在
                # 住宅面内），0.5 门实测漏过；公园内
                # 带组住宅占比恒 0、不受影响。曾试
                # 「30 m 内 ≥2 ha 公园基底」语境门：
                # 基底早被差分切碎，带 99→31 误杀
                # 全园，废。
                stats["res_skip"] = stats.get(
                    "res_skip", 0) + 1
                continue
            _pos_slope_ok = True
            if slope_fn is not None:
                try:
                    _bs = slope_fn(belt_u)
                except Exception:
                    _bs = None
                if _bs is not None and _bs >= 0.22:
                    _pos_slope_ok = False
            # 灌木证据门（r110，fin#114 定点）：位置认
            # 橄榄的组域若整域 S27 达密灌线，读法是天
            # 然密灌带而非栽植床镶嵌——位置推断让位于
            # 灌木证据、落回核心定级（与坡度门同
            # doctrine：成图读绿不读橄榄的自然镶嵌不
            # 进位置橄榄）。r109 实证：山顶北缘组坡度
            # 门未拦（带均坡 <0.22），整域密灌的 L4
            # 背书灌带被位置橄榄整片吞掉（块内 410
            # cov 0.373→0.17）。
            _pos_shrub_ok = True
            if shrub_fn is not None:
                try:
                    _bsh = shrub_fn(belt_u)
                except Exception:
                    _bsh = None
                if _bsh is not None \
                        and _bsh >= shrub_thr:
                    _pos_shrub_ok = False
            _has_ctx = any(cand[i][2] == "context"
                           for i in idxs)
            _max_member = max(
                (cand[i][1].area for i in idxs
                 if cand[i][2] != "strip"),
                default=0.0)
            _level = 0
            # 组锚：最大成员的锚平面（位置认橄榄须
            # 锚得上大平面——r98 首渲实证：包络盖
            # 住大半个公园帧时，框边住区碎片也「在
            # 综合体内」，位置规则全图乱火；锚不上
            # 大平面的组只是普通贴边碎片）。
            _big_i = max(idxs,
                         key=lambda i: cand[i][1].area)
            _grp_anchor = _anchor(_big_i) if _major \
                else -1
            if land_a >= 0.5 * tot:
                bkind = "park"
                stats["olive"] += 1
                stats.setdefault("olive_list", []).append(
                    (round(belt_u.centroid.x),
                     round(belt_u.centroid.y),
                     round(tot),
                     round(land_a / max(tot, 1.0), 2),
                     "landscape"))
            elif _has_ctx and _env_frac >= 0.7 \
                    and _max_member < 1200.0 \
                    and tot <= 5000.0 \
                    and _grp_anchor >= 0 \
                    and _pos_slope_ok \
                    and _pos_shrub_ok:
                # 位置认身份：综合体围合区内的景观
                # 镶嵌（成弧/成带、无林地大面）整带
                # 按景观带画橄榄。坡度门（r103 橄榄
                # 审计）：栽植床坐落在平缓地面上；
                # 带均坡 ≥0.22 的是坡面自然镶嵌
                # （山顶北缘带/餐厅东坡实证：成图
                # 读绿不读橄榄），落回核心定级。
                # 灌木门（r110）：整域 S27 达密灌
                # 线者同理落回核心定级（见组定级
                # 前 _pos_shrub_ok 构造注）。
                bkind = "park"
                stats["olive"] += 1
                stats["olive_pos"] += 1
                stats.setdefault("olive_list", []).append(
                    (round(belt_u.centroid.x),
                     round(belt_u.centroid.y),
                     round(tot),
                     round(land_a / max(tot, 1.0), 2),
                     "position"))
            else:
                # 按带核心定级：核心＝非缘带条且面积
                # ≥ max(80, 组面积 8%) 的成员；接缝小
                # 面与缘带条不计入中位。
                _core_min = max(80.0, 0.08 * tot)
                core = [i for i in idxs
                        if cand[i][2] not in (
                            "strip", "stand")
                        and cand[i][1].area >= _core_min
                        and cand[i][0] in _ord]
                if not core:
                    core = [i for i in idxs
                            if cand[i][2] not in (
                                "strip", "stand")
                            and cand[i][0] in _ord]
                    _level = 1
                if not core:
                    core = [i for i in idxs
                            if cand[i][0] in _ord]
                    _level = 2
                if not core:
                    continue
                pairs = sorted(
                    (_ord[cand[i][0]], cand[i][1].area)
                    for i in core)
                va = sum(a for _, a in pairs)
                if va <= 0:
                    continue
                acc, med = 0.0, pairs[-1][0]
                for o, a in pairs:
                    acc += a
                    if acc >= 0.5 * va:
                        med = o
                        break
                bkind = _kind_by_ord[med]
                stats["graded"] += 1
            _bsl = None
            if bkind != "park":
                bkind, _bsl = _slope_grade(bkind, belt_u)
            if _dbg:
                _bc = belt_u.centroid
                print(f"    [带诊断] 组 {len(idxs)} 面 "
                      f"总 {tot:.0f} m² → {bkind}"
                      f"（景观占 {land_a / max(tot, 1):.2f}、"
                      f"包络内 {_env_frac:.2f}、坡度 "
                      f"{_bsl if _bsl is not None else -1:.2f}"
                      f"、质心 "
                      f"{_bc.x:.0f},{_bc.y:.0f}）")
            _graded.append({"kind": bkind, "u": belt_u,
                            "level": _level,
                            "anchor": _grp_anchor,
                            "mem": [cand[i][1] for i in idxs],
                            "c": belt_u.centroid})
            stats["belts"] += 1
            stats["faces_in"] += len(idxs)
        # 同边连续性（r98 七渲定位）：同一平面的
        # 一条边是一条带、一个性格——制图员不会因
        # 为带后林地判读不同就在同一条边上中途变
        # 色。同锚平面（anchor ≥0）、带域相距
        # ≤12 m 的植被带组之间，低级组向高级组看
        # 齐（QE 停车场南带：东段信号 408、西段被
        # 林内 405 母面拖白——带是栽植屏障带，整
        # 边一色）。橄榄组不参与。
        for _g in _graded:
            # 只救「被拖白」的组：看齐的病理只有一
            # 种——带被林内 405 母面拖成白色（forest
            # 组）。已有绿级的组不许再向上看齐：
            # r98 八渲实证无约束看齐把 q7 的 406 面
            # 整片抬成 410（11,546 m² 带面），「向高
            # 级看齐」会系统性抬级。组域 ≤6,000 m²
            # 才许看齐（大组自有性格、不靠邻带）。
            if _g["kind"] != "forest" \
                    or _g["anchor"] < 0 \
                    or _g["u"].area > 6000.0:
                continue
            _go = _ord.get(_g["kind"], 0)
            for _h in _graded:
                if _h is _g or _h["kind"] == "park" \
                        or _h["anchor"] != _g["anchor"]:
                    continue
                if _ord.get(_h["kind"], 0) <= _go:
                    continue
                if _g["u"].distance(_h["u"]) > 12.0:
                    continue
                if _dbg:
                    print(f"    [带诊断] 同边看齐 "
                          f"({_g['c'].x:.0f},{_g['c'].y:.0f})"
                          f" {_g['kind']}→{_h['kind']}"
                          f"（同锚邻带）")
                _g["kind"] = _h["kind"]
                _go = _ord[_g["kind"]]
                stats["aligned"] = \
                    stats.get("aligned", 0) + 1
        # 条带组等级继承（r98 二渲实证）：纯缘带条
        # 组（level 2，组内无任何判级面）按母面级
        # 落档等于把林内判读搬到林缘——QE 停车场
        # 南带西段正是此例（母面 405、带应随东段
        # 408）。同锚（或 150 m 内）有核心定级的
        # 植被带组时，整带继承其级；橄榄组不继承、
        # 不被继承。
        for _g in _graded:
            if _g["level"] < 2 or _g["kind"] == "park":
                continue
            _best, _bd = None, 150.0
            for _h in _graded:
                if _h is _g or _h["level"] >= 2 \
                        or _h["kind"] == "park":
                    continue
                if _h["anchor"] != _g["anchor"] \
                        and _g["c"].distance(_h["c"]) \
                        > 150.0:
                    continue
                _d = _g["c"].distance(_h["c"])
                if _d < _bd:
                    _best, _bd = _h, _d
            if _best is not None:
                if _dbg:
                    print(f"    [带诊断] 条带组 "
                          f"({_g['c'].x:.0f},{_g['c'].y:.0f})"
                          f" 继承 {_best['kind']}"
                          f"（同锚邻带核心定级）")
                _g["kind"] = _best["kind"]
                stats["inherited"] = \
                    stats.get("inherited", 0) + 1
        # 隔离带覆盖（r102，2026-11-20 18:26 裁
        # 定）：身份认出是隔离带（分隔带域内/两侧
        # 邻车行面）的组，整带直接给 410 下限——
        # 密植屏障灌木不可跨越，不走中位、不被浅
        # 级成员稀释；橄榄身份亦改判（栽植床读法
        # 对隔离带不适用）。在看齐/继承之后、回填
        # 之前执行，优先于一切带定级口径。
        for _g in _graded:
            if _median_identity(_g["u"], paved_u,
                                dividers_u, veh_u):
                _old_k = _g["kind"]
                # 2026-11-21 裁定：「认定隔离带就是
                # 橄榄绿」——隔离身份的表达改 ISSprOM
                # 520 橄榄（kind garden 绘 #9BB906），
                # 取代 r102 的 410 实填；不可跨越的通
                # 过性语义不变（橄榄即禁入表达）。
                _g["kind"] = "garden"
                stats["median"] += 1
                stats["median_list"].append(
                    (_g["c"].x, _g["c"].y,
                     _g["u"].area, _old_k))
                if _dbg:
                    print(f"    [带诊断·隔离带] "
                          f"({_g['c'].x:.0f},"
                          f"{_g['c'].y:.0f}) "
                          f"{_g['u'].area:.0f} m² "
                          f"{_old_k}→garden"
                          "（隔离带橄榄，2026-11-21"
                          " 裁定）")
        belt_us = [(_g["kind"], _g["u"], _g.get("mem", []))
                   for _g in _graded]
        if _watch:
            for _wn, _wp in _watch:
                for _bk, _bu, _mem in belt_us:
                    try:
                        _ia = _bu.intersection(_wp).area
                    except Exception:
                        continue
                    if _ia >= 20.0:
                        _memin = sum(
                            1 for _mp in _mem
                            if _mp.intersection(
                                _wp).area >= 50.0)
                        print(f"    [带插桩·组] {_wn} "
                              f"组 kind={_bk} 域交 "
                              f"{_ia:.0f} m² 成员 "
                              f"{len(_mem)}（交观察区"
                              f"≥50 m² 者 {_memin}）")
        # 芯面保形（r110，fin#114 定点）：410 族面
        # （veg_fight/under_fight）是强证据链产物
        # （L4 裁决盘、崖下密灌合成、伴生推定），
        # 非任何带组成员者，带域重差分不得切散、
        # 回填不得改色——带域先扣除芯面（protect_
        # pts 点保护的面级推广：受保护的不只是探
        # 针点，还有承载判级的芯面本体）。r109 实
        # 证：位置认橄榄组带域把背书灌带的
        # under_fight 386→100 m²、veg_fight
        # 145→0 m²。成员面不入盾（组的核心中位对
        # 其有管辖权）；带条是母面的切分、母面本
        # 身不算成员对象——盾扣的正是母面足迹，
        # 与带条足迹一致、无冲突。成员盾曾试扩
        # （组自判 410 时成员面入盾，r110b 实
        # 测）：保形面转身被镶嵌拆分按 SH15 重
        # 判、且带域几何扰动令橄榄缺失 +1,073
        # m²——fin114 cov 0.343→0.306、总缺失
        # 30,180→31,485，实测回退，已撤销。
        try:
            _mem_ids = {id(_mp) for _, _, _mem in belt_us
                        for _mp in _mem}
            _shield_ps = [
                p for k, p in faces
                if k in ("veg_fight", "under_fight")
                and p is not None and not p.is_empty
                and p.area >= 150.0
                and id(p) not in _mem_ids]
            if _shield_ps:
                _shield_u = unary_union(_shield_ps)

                def _carve(_bu):
                    if _bu is None or _bu.is_empty:
                        return _bu
                    try:
                        return _bu.difference(_shield_u)
                    except Exception:
                        return _bu

                belt_us = [(_bk, _carve(_bu), _mem)
                           for _bk, _bu, _mem in belt_us]
                stats["shield"] = len(_shield_ps)
                stats["shield_area"] = round(
                    float(_shield_u.area), 1)
        except Exception:
            pass
        # 车行路廊先行扣除（r117 护栏①配套，AB
        # 收窄 #1）：带域落定前先扣「已观测同层
        # 通道」——调用方注入的 road_cut_u＝铺装
        # 面∪车行道按引擎记录半宽（即成图实绘带
        # 宽、无 +1.5 余量、无臆造缓冲）。成员面
        # 几何本身跨线状车行道的（OSM 路是线不
        # 是面），合并门管不到，只能在域级扣除；
        # 步行线不入（线符号压面属正常制图，中
        # 心线不得切假口——只登记冲突，见门日志）。
        if road_cut_u is not None:
            try:
                _rc_tot = 0.0
                _bus2 = []
                for _bk, _bu, _mem in belt_us:
                    if _bu is None or _bu.is_empty:
                        _bus2.append((_bk, _bu, _mem))
                        continue
                    _d = _bu.difference(road_cut_u)
                    _rc_tot += _bu.area - _d.area
                    _bus2.append((_bk, _d, _mem))
                belt_us = _bus2
                stats["road_cut_m2"] = round(_rc_tot, 1)
            except Exception:
                pass
        if not belt_us:
            return faces, stats
        # 带域差分＋单面回填
        all_belt_u = unary_union([u for _, u, _ in belt_us])
        # 身份域回传（r102 终局拆簇豁免用：景观身份
        # 面不拆，只拆自然林地）。
        stats["domain"] = all_belt_u
        # 身份本体成员集回传（r112 ⑯包络口径拆分）：
        # 带组员面原集——与 domain（组并集经崖下盾刻
        # 减/铺装裁切的冻结形）分开，供质地通道只豁
        # 免真成员、不豁免包络内非成员面。
        try:
            _mem_ps = [_mp for _, _, _mem in belt_us
                       for _mp in _mem
                       if _mp is not None
                       and not _mp.is_empty]
            if _mem_ps:
                stats["member_u"] = unary_union(_mem_ps)
        except Exception:
            pass
        out = []
        for k, p in faces:
            if p is None or p.is_empty:
                out.append((k, p))
                continue
            if k in _veg or k in _land:
                try:
                    d = p.difference(all_belt_u)
                except Exception:
                    d = p
                for q in _polygonal_parts(d):
                    if q.area >= 30.0:
                        out.append((k, q))
            else:
                out.append((k, p))
        _watch_dump("diff", out)
        for bkind, belt_u, mem in belt_us:
            # 域片级回填（连通片整片落图）。坡度加
            # 深只在域片级触发（_deepen_part 的带形
            # ＋坡度双门）：成员片级回填试过——带域
            # 碎成小片后喂给床带簇通道、q9 点上小片
            # 被簇改色（r100 三渲实证），粒度细化与
            # 系统稳定性相冲，废。
            for q in _polygonal_parts(belt_u):
                if q.area >= 60.0:
                    # 探针/裁决点宿主片整片不碰：重剖分
                    # 改宿主面面积（r108 首版剖分把 q9
                    # 宿主面 2,760.8 切成 159.6 m²，探
                    # 针逐字守门破）。
                    if protect_pts and any(
                            q.contains(_pq)
                            for _pq in protect_pts):
                        # 裁决点宿主片整片保护的完整
                        # 语义（r117 补）：protect 点
                        # 是 L4 实勘裁决（最高可信
                        # 层），带组中位是推断——旧保
                        # 护只挡下限/剖分，组 kind 本
                        # 身仍可翻裁决点（护栏①分组
                        # 变化实证：q9 组重组后中位
                        # 408→410、与实勘冲突）。调
                        # 用方随 protect_pts 注入裁决
                        # 级表 protect_kinds 时，宿主
                        # 片按裁决级落图（仅判级类↔
                        # 判级类；身份类决定不在此
                        # 例）。无裁决级的保护点维持
                        # 旧行为。
                        _usek = bkind
                        if protect_kinds:
                            try:
                                _pq0 = next(
                                    _pq for _pq
                                    in protect_pts
                                    if q.contains(_pq))
                                _ek = protect_kinds.get(
                                    (round(_pq0.x, 1),
                                     round(_pq0.y, 1)))
                                _GV = ("forest",
                                       "veg_slow",
                                       "veg_walk",
                                       "veg_fight")
                                if _ek in _GV \
                                        and bkind in _GV \
                                        and _ek != bkind:
                                    _usek = _ek
                                    stats[
                                        "protect_kind_kept"
                                    ] = stats.get(
                                        "protect_kind_kept",
                                        0) + 1
                            except Exception:
                                pass
                        out.append((_usek, q))
                        continue
                    out.extend(_shrub_apply(
                        _deepen_part(bkind, q), q))
        _watch_dump("out", out)
        return out, stats
    except Exception:
        return faces, stats


def unify_bed_clusters(faces, slope_fn=None,
                       slope_thr=None, dividers_u=None,
                       veh_u=None, share_fn=None,
                       gate_slope_fn=None):
    """床带簇统合（r100 A，定性层语境通道；十诊定
    版架构）。r99 诊断：餐厅东坡＋南侧碎花是床带
    尺度的相邻镶嵌——逐面判级把同一片栽植床切成
    白/黄/绿棋盘，身份从未被认。本通道在整带认定
    （unify_green_belts）之后独立运行：
    架构（九轮诊断的教训）：① 簇通道前置消费面
    会整体搅乱带分组（带组构成逐轮漂移、q8/q9
    先后被带/簇域吞切）——必须后置、与带互不喂
    料；② 只改色不改形：成员面几何一律不动、只
    把 kind 统一为簇 kind——不差分、不回填、不
    切割任何邻面，探针面与裁决面天然安全；相邻
    同色面在图上即成片，床内真空隙（路/坪）保
    持原表达。
    成员：包络（建筑＋铺装外扩 30 m 填洞）内/
    紧邻（≤15 m）的植被/景观面，面积 25–
    1,200 m²（床带尺度；大面不改色）。连通：
    间隙 ≤12 m 直连（床内碎片间距实测多在
    6–12 m）＋同踩一张地板板面（forest
    1,200–15,000 m²）桥接；超限组（>6,000 m²
    或质心对角 >200 m）按质心递归中位分裂。
    身份：景观占 ≥50% → 橄榄；位置认橄榄（包
    络内 ≥70%、锚得上 ≥5,000 m² 铺装、景观占
    ≥15%）→ 橄榄；否则核心定级（面积加权序数
    中位、只计大成员），且定级簇须有床带证据
    ——≥2 个 ≤600 m² 的景观成员（栽植床的构成
    件；西林分裂片靠此出局：其景观占比来自整
    张大 park 面、无小景观件），并须锚得上大
    铺装或景观占 ≥25%。定级簇不做坡度加深
    （r100 B 作用域标定：加深只作用于带——两
    圆标定对象皆带；床带簇的级是栽植床综合读
    数、坡已含在身份里，main 恒传 slope_fn=
    None；函数保留形参以备作用域再裁）。
    返回 (新列表, 统计 dict)。"""
    _veg = ("forest", "veg_slow", "veg_walk",
            "veg_fight", "under_slow", "under_fight")
    _land = ("park", "island", "garden", "flowerbed")
    _ord = {"forest": 0, "veg_slow": 1, "under_slow": 1,
            "veg_walk": 2, "veg_fight": 3,
            "under_fight": 3}
    _kind_by_ord = {0: "forest", 1: "veg_slow",
                    2: "veg_walk", 3: "veg_fight"}
    stats = {"clusters": 0, "olive": 0, "graded": 0,
             "faces_in": 0, "recoloured": 0,
             "slope_up": 0, "slope_skip": 0,
             "median": 0, "median_list": []}
    _dom_parts = []
    _mem_parts = []
    _dbg = bool(os.environ.get("ORIMAP_BELT_DEBUG"))
    try:
        paved = [p for k, p in faces if k == "paved"
                 and p is not None and not p.is_empty]
        if not paved:
            return faces, stats
        _major = [p for p in paved if p.area >= 5000.0]
        _env = None
        try:
            _hard = [p for k, p in faces
                     if k in ("paved", "roof")
                     and p is not None and not p.is_empty]
            if _hard:
                _hb = unary_union(_hard).buffer(30.0)
                _parts = list(_hb.geoms) \
                    if hasattr(_hb, "geoms") else [_hb]
                _env = unary_union(
                    [Polygon(g.exterior) for g in _parts
                     if not g.is_empty])
        except Exception:
            _env = None
        if _env is None:
            return faces, stats
        # 住宅语境域（r103 橄榄审计，同带通道口径）。
        _res_u = None
        try:
            _res = [p for k, p in faces
                    if k == "residential"
                    and p is not None and not p.is_empty]
            if _res:
                _res_u = unary_union(_res)
        except Exception:
            _res_u = None
        _mem = []
        for _i, (k, p) in enumerate(faces):
            if p is None or p.is_empty:
                continue
            if k not in _veg and k not in _land:
                continue
            if p.area > 1200.0 or p.area < 25.0:
                continue
            _c = p.centroid
            if not _env.contains(_c) \
                    and p.distance(_env) > 15.0:
                continue
            _mem.append((_i, k, p))
        if len(_mem) < 3:
            return faces, stats

        def _conn(_items, _gap):
            _nn = len(_items)
            _par = list(range(_nn))

            def _fnd(a):
                while _par[a] != a:
                    _par[a] = _par[_par[a]]
                    a = _par[a]
                return a

            _bf = [p.buffer(_gap) for _, _, p in _items]
            for _i in range(_nn):
                for _j in range(_i + 1, _nn):
                    if _bf[_i].intersects(_bf[_j]):
                        _ri, _rj = _fnd(_i), _fnd(_j)
                        if _ri != _rj:
                            _par[_ri] = _rj
            _gg = {}
            for _i in range(_nn):
                _gg.setdefault(_fnd(_i), []).append(_i)
            return [[_items[i] for i in idxs]
                    for idxs in _gg.values()
                    if len(idxs) >= 3]

        _groups = _conn(_mem, 6.0)
        _box = os.environ.get("ORIMAP_BELT_BOX")
        if _box:
            _bx = [float(v) for v in _box.split(",")]

            def _inb(_p):
                return _bx[0] <= _p.centroid.x <= _bx[1] \
                    and _bx[2] <= _p.centroid.y <= _bx[3]

            print(f"    [簇盒诊断] 成员（盒内）: "
                  f"{[(k, round(p.area), round(p.centroid.x), round(p.centroid.y)) for _, k, p in _mem if _inb(p)]}")
            for _gi, _g in enumerate(_groups):
                if any(_inb(p) for _, _, p in _g):
                    print(f"    [簇盒诊断] 组{_gi}: "
                          f"{len(_g)} 面 "
                          f"{[(k, round(p.area), round(p.centroid.x), round(p.centroid.y)) for _, k, p in _g]}")
        # 地板桥：同踩一张地板板面的组并组（床带
        # 斑块散铺同地板，见 unify 头注同理）。
        _plates = [p for k, p in faces
                   if k == "forest"
                   and 1200.0 < p.area <= 15000.0
                   and _env.contains(p.centroid)]
        if _plates and len(_groups) > 1:
            _gp = list(range(len(_groups)))

            def _gf(a):
                while _gp[a] != a:
                    _gp[a] = _gp[_gp[a]]
                    a = _gp[a]
                return a

            for _pl in _plates:
                _plb = _pl.buffer(1.0)
                _hit = [gi for gi, g in enumerate(_groups)
                        if any(_plb.intersects(p)
                               for _, _, p in g)]
                for _h in _hit[1:]:
                    _ra, _rb = _gf(_hit[0]), _gf(_h)
                    if _ra != _rb:
                        _gp[_ra] = _rb
            _merged = {}
            for gi, g in enumerate(_groups):
                _merged.setdefault(_gf(gi), []).extend(g)
            _groups = [g for g in _merged.values()
                       if len(g) >= 3]

        def _split_fit(_items):
            _t0 = sum(p.area for _, _, p in _items)
            _xs = [p.centroid.x for _, _, p in _items]
            _ys = [p.centroid.y for _, _, p in _items]
            _dg0 = math.hypot(max(_xs) - min(_xs),
                              max(_ys) - min(_ys))
            if _t0 <= 6000.0 and _dg0 <= 200.0:
                return [_items]
            if len(_items) <= 1:
                return [_items]
            if max(_xs) - min(_xs) >= max(_ys) - min(_ys):
                _mid = sorted(_xs)[len(_xs) // 2]
                _a = [it for it in _items
                      if it[2].centroid.x <= _mid]
                _b = [it for it in _items
                      if it[2].centroid.x > _mid]
            else:
                _mid = sorted(_ys)[len(_ys) // 2]
                _a = [it for it in _items
                      if it[2].centroid.y <= _mid]
                _b = [it for it in _items
                      if it[2].centroid.y > _mid]
            if not _a or not _b:
                return [_items]
            return _split_fit(_a) + _split_fit(_b)

        _newkind = {}

        def _emit(_items):
            _tot = sum(p.area for _, _, p in _items)
            if _tot < 250.0 or _tot > 6000.0:
                return False
            _n_small = sum(1 for _, _, p in _items
                           if p.area < 150.0)
            _n_land = sum(1 for _, k, p in _items
                          if k in _land)
            if _n_small < 3 and _n_land < 2:
                # 碎花门：簇须确是镶嵌（小面成群）或
                # 含景观构成件；带后核心面多为中面回
                # 填、碎花不在计数里，故景观件数并列
                # 为据（dg12 盒诊断定版）。
                if _dbg and any(
                        -20 <= p.centroid.x <= 240
                        and -90 <= p.centroid.y <= 90
                        for _, _, p in _items):
                    print(f"    [簇诊断·弃] 碎花不足 "
                          f"{len(_items)} 面 总 {_tot:.0f} m²"
                          f"（质心 "
                          f"{_items[0][2].centroid.x:.0f},"
                          f"{_items[0][2].centroid.y:.0f}）")
                return False
            _u = unary_union([p for _, _, p in _items])
            if _u is None or _u.is_empty:
                return False
            try:
                _env_f = _u.intersection(_env).area \
                    / max(_u.area, 1.0)
            except Exception:
                _env_f = 0.0
            if _env_f < 0.5:
                return False
            if _res_u is not None:
                try:
                    if _u.intersection(_res_u).area \
                            >= 0.25 * _u.area:
                        # 住宅语境不认簇（r103 橄榄审计
                        # 门，门槛 0.25 同带通道）。
                        return False
                except Exception:
                    pass
            _pos_slope_ok = True
            if gate_slope_fn is not None:
                try:
                    _gs = gate_slope_fn(_u)
                except Exception:
                    _gs = None
                if _gs is not None and _gs >= 0.22:
                    _pos_slope_ok = False
            _land_a = sum(p.area for _, k, p in _items
                          if k in _land)
            _small_land = sum(
                1 for _, k, p in _items
                if k in _land and p.area <= 600.0)
            # 身份分流（2026-11-21 裁定）：床簇按身
            # 份分流——花坛（flowerbed 成员占景观面
            # 积过半）保持紫格不动：整簇不改色（紫
            # 格由 flowerbed 面与 restore_beds 通道
            # 承载，簇改色会把紫格面染绿/染橄榄）；
            # 栽植床/隔离性质 → 橄榄（下文各分支的
            # 橄榄目标 kind 统一为 garden＝ISSprOM
            # 520 实色 #9BB906；旧目标 park 实绘
            # 401 黄，与身份名实不符，r109 据裁定
            # 正名）。
            _fb_a = sum(p.area for _, k, p in _items
                        if k == "flowerbed")
            if _land_a > 0.0 and _fb_a >= 0.5 * _land_a:
                stats["flower_kept"] = stats.get(
                    "flower_kept", 0) + 1
                stats.setdefault(
                    "flower_list", []).append(
                    (round(_u.centroid.x),
                     round(_u.centroid.y),
                     round(_tot),
                     round(_fb_a / max(_land_a, 1.0),
                           2)))
                _dom_parts.append(_u)
                stats["clusters"] += 1
                return True
            _cc = _u.centroid
            _ad = min((_cc.distance(_mp)
                       for _mp in _major), default=1e9)
            _anch = _ad <= 60.0
            _sl = None
            if _land_a >= 0.5 * _tot:
                _bk = "garden"
                stats["olive"] += 1
                stats.setdefault("olive_list", []).append(
                    (round(_cc.x), round(_cc.y),
                     round(_tot),
                     round(_land_a / max(_tot, 1.0), 2),
                     "landscape"))
            elif _env_f >= 0.7 and _tot <= 5000.0 \
                    and _anch and _land_a >= 0.15 * _tot \
                    and _pos_slope_ok:
                # 坡度门同带通道（r103）：坡面镶嵌不
                # 认栽植床，落回核心定级＋低带封顶。
                _bk = "garden"
                stats["olive"] += 1
                stats.setdefault("olive_list", []).append(
                    (round(_cc.x), round(_cc.y),
                     round(_tot),
                     round(_land_a / max(_tot, 1.0), 2),
                     "position"))
            else:
                if _small_land < 2:
                    if _dbg:
                        print(f"    [簇诊断·弃] 床带证据不足"
                              f"（小景观件 {_small_land}）"
                              f" {len(_items)} 面 "
                              f"总 {_tot:.0f} m² 质心 "
                              f"{_cc.x:.0f},{_cc.y:.0f}")
                    return False
                if not _anch and _land_a < 0.25 * _tot:
                    if _dbg:
                        print(f"    [簇诊断·弃] 无锚且景观弱"
                              f" {len(_items)} 面 "
                              f"总 {_tot:.0f} m² 质心 "
                              f"{_cc.x:.0f},{_cc.y:.0f}")
                    return False
                _core_min = max(80.0, 0.08 * _tot)
                _core = [(k, p) for _, k, p in _items
                         if p.area >= _core_min
                         and k in _ord]
                if not _core:
                    _core = [(k, p) for _, k, p in _items
                             if k in _ord]
                if not _core:
                    return False
                _pairs = sorted((_ord[k], p.area)
                                for k, p in _core)
                _va = sum(a for _, a in _pairs)
                if _va <= 0:
                    return False
                _acc, _med = 0.0, _pairs[-1][0]
                for _o, _a in _pairs:
                    _acc += _a
                    if _acc >= 0.5 * _va:
                        _med = _o
                        break
                _bk = _kind_by_ord[_med]
                stats["graded"] += 1
                # 低带证据封顶（r103，乙组 8）：簇域
                # 浓点占比 <0.05（地面几乎无灌木实
                # 测）时，核心中位再深也封顶 406——
                # 餐厅东坡核心簇实测 S≈0.02 却被邻
                # 面拖成 408，成图该坡为浅绿（调色
                # 板差与定级差分开：此处只管定级）。
                if share_fn is not None \
                        and _bk in ("veg_walk",
                                    "veg_fight"):
                    try:
                        _sh = share_fn(_u)
                    except Exception:
                        _sh = None
                    stats.setdefault("share_seen", []).append(
                        (round(_cc.x), round(_cc.y), _bk,
                         None if _sh is None
                         else round(_sh, 3)))
                    if _sh is not None and _sh < 0.05:
                        stats.setdefault(
                            "share_cap_list", []).append(
                            (round(_cc.x), round(_cc.y),
                             _bk, round(_sh, 3)))
                        _bk = "veg_slow"
                        stats["share_cap"] = stats.get(
                            "share_cap", 0) + 1
                if slope_fn is not None \
                        and slope_thr is not None:
                    try:
                        _s = slope_fn(_u)
                    except Exception:
                        _s = None
                    if _s is None:
                        stats["slope_skip"] += 1
                    else:
                        _sl = _s
                        if _s >= slope_thr \
                                and _ord[_bk] < 3:
                            _bk = _kind_by_ord[_ord[_bk] + 1]
                            stats["slope_up"] += 1
            # 栽植身份橄榄（2026-11-21 裁定）：走核
            # 心定级到此的簇，其身份已经床带证据认
            # 定（≥2 小景观件＝栽植床构成件）——按
            # 裁定栽植床 → 橄榄，不再绿级实填。唯
            # 低带封顶者例外：share_fn 实测簇域浓点
            # 占比 <0.05（地面几乎无灌木）时身份是
            # 疏植地被、成图读浅绿，保留封顶级
            # （r103 乙组 8 证据优先于身份通则）。
            _capped = any(
                abs(_sx - round(_cc.x)) <= 1
                and abs(_sy - round(_cc.y)) <= 1
                for _sx, _sy, _, _ in stats.get(
                    "share_cap_list", []))
            # 构成门（r109 首渲实证）：定级分支的床带
            # 证据（≥2 小景观件）是为「整簇绿级统
            # 一」标定的弱身份，不足以支撑 520 禁入
            # 橄榄的强主张——公园 SW 缘林镶嵌簇
            # （3,985 m²、核心 forest、锚距 102 m、
            # 景观占 0.26）被误翻成橄榄（南区 olive
            # 过深 +4,004 几乎全出于此）。翻橄榄须
            # 床体构成达标：景观占 ≥25%（床是簇的
            # 构成而非点缀）＋锚得上大铺装（≤60 m，
            # 建成综合体栽植床贴硬地）＋总量
            # ≤3,000 m²（床带尺度）。不达标者保持
            # 核心定级（身份只支持绿级统一）。
            _plant_ok = _land_a >= 0.25 * _tot \
                and _anch and _tot <= 3000.0
            if not _capped and _plant_ok:
                stats.setdefault(
                    "planting_list", []).append(
                    (round(_cc.x), round(_cc.y),
                     round(_tot), _bk))
                _bk = "garden"
                stats["olive"] += 1
            # 隔离带覆盖（2026-11-21 裁定更新 r102
            # 表达）：簇域被认作隔离带（分隔带域内/
            # 两侧邻车行面）时整簇橄榄，优先于一切
            # 簇内定级（密植屏障不可跨越的语义由橄
            # 榄禁入表达承载）。
            if _median_identity(_u, None, dividers_u,
                                veh_u):
                if _bk != "garden":
                    stats["median_list"].append(
                        (_cc.x, _cc.y, _tot, _bk))
                _bk = "garden"
                stats["median"] += 1
                if _dbg:
                    print(f"    [簇诊断·隔离带] "
                          f"({_cc.x:.0f},{_cc.y:.0f}) "
                          f"{_tot:.0f} m² →garden"
                          "（隔离带橄榄，2026-11-21"
                          " 裁定）")
            _dom_parts.append(_u)
            # 身份本体成员集（r112 ⑯）：簇判作植被/
            # 床身份（非开敞地 park）时，其成员面是身
            # 份本体；判作 park 的景观成员只是包络填
            # 充，不入成员集。
            if _bk != "park":
                for _fi, _k0, _p0 in _items:
                    if _p0 is not None \
                            and not _p0.is_empty:
                        _mem_parts.append(_p0)
            for _fi, _k0, _p0 in _items:
                _newkind[_fi] = _bk
                stats["faces_in"] += 1
                if _bk != _k0:
                    stats["recoloured"] += 1
            stats["clusters"] += 1
            if _dbg:
                print(f"    [簇诊断] {len(_items)} 面 "
                      f"总 {_tot:.0f} m² → {_bk}"
                      f"（景观占 "
                      f"{_land_a / max(_tot, 1):.2f}、"
                      f"小景观件 {_small_land}、"
                      f"包络内 {_env_f:.2f}、锚距 "
                      f"{_ad:.0f}、坡度 "
                      f"{_sl if _sl is not None else -1:.2f}"
                      f"、质心 {_cc.x:.0f},{_cc.y:.0f}）")
            return True

        for _g in _groups:
            for _sub in _split_fit(_g):
                _emit(_sub)
        if _dom_parts:
            # 身份域回传（r102 终局拆簇豁免用）。
            stats["domain"] = unary_union(_dom_parts)
        if _mem_parts:
            # 身份本体成员集回传（r112 ⑯包络拆分用）。
            stats["member_u"] = unary_union(_mem_parts)
        if not _newkind:
            return faces, stats
        out = [(_newkind.get(_i, k), p)
               for _i, (k, p) in enumerate(faces)]
        return out, stats
    except Exception:
        return faces, stats


def final_sheet_split(faces, field_poly, exempt_u=None,
                      protect_u=None, min_area=900.0):
    """终局拆簇（r102，Lijian 2026-11-20 18:27 点名：
    「你的植被还是连成片」）。连片判据（2026-11-18
    定：植被永不画成连续整片、可穿行处必拆簇）此前
    只在管线中段（大面拆簇）执行一次，其成果被下游
    的统合/回填工序重新糊成整片——本工序在**最终
    植被几何**上再执行一遍（同 r74 基底重差分的教
    训：判定必须作用在最终几何上）。

    作用域**仅自然林地**：forest/veg_* 林分体面；
    景观身份（绿化带/床簇/隔离带——本轮 unify 已认
    身份者，exempt_u 覆盖 ≥50% 的面）豁免；含裁决/
    探针点（protect_u 相交）的面不拆（护栏）。

    切分口径与中段鞍部分割逐项一致：浓点占比场
    （field_poly(thr) 给出 >thr 域）鞍部切分；高场
    域须 ≥面 40% 才触发；高部 ≥120 m² 保级、低部
    ≥120 m² 降一级，低部大块（≥400 m²，源自
    veg_walk/veg_slow）直回 forest（405 林床）；
    <120 m² 的碎部保留原级（终局阶段其下没有 405
    垫底，丢弃会露纸白——与中段口径的唯一差异，
    差异原因在此注明）。断口沿低 share 走廊（鞍
    部），不造假路：切分只改 kind 归属、不动几何
    边界之外的任何元素。返回 (faces, stats)。"""
    stats = {"split": 0, "faces_out": 0, "exempt": 0,
             "protected": 0, "list": []}
    _SADDLE = {"veg_fight": (0.22, "veg_walk"),
               "veg_walk": (0.10, "veg_slow"),
               "veg_slow": (0.12, "forest")}
    if field_poly is None:
        return faces, stats
    out = []
    for _k, _p in faces:
        if _k not in _SADDLE or _p is None \
                or _p.is_empty or _p.area < min_area:
            out.append((_k, _p))
            continue
        if exempt_u is not None:
            try:
                if _p.intersection(exempt_u).area \
                        >= 0.5 * _p.area:
                    stats["exempt"] += 1
                    out.append((_k, _p))
                    continue
            except Exception:
                pass
        if protect_u is not None:
            try:
                if _p.intersection(protect_u).area > 1.0:
                    stats["protected"] += 1
                    out.append((_k, _p))
                    continue
            except Exception:
                pass
        _thr, _low = _SADDLE[_k]
        try:
            _hi = field_poly(_thr)
            _hip = _p.intersection(_hi) \
                if _hi is not None else None
        except Exception:
            _hip = None
        if _hip is None or _hip.is_empty \
                or _hip.area < 0.40 * _p.area:
            out.append((_k, _p))
            continue
        _lop = _p.difference(_hi)
        _emitted = []
        for _q in _polygonal_parts(_hip):
            if _q.area >= 120.0:
                _emitted.append((_k, _q))
        for _q in _polygonal_parts(_lop):
            if _q.area >= 400.0 and _k in (
                    "veg_walk", "veg_slow"):
                _emitted.append(("forest", _q))
            elif _q.area >= 120.0:
                _emitted.append((_low, _q))
            else:
                _emitted.append((_k, _q))
        if not _emitted:
            out.append((_k, _p))
            continue
        stats["split"] += 1
        stats["faces_out"] += len(_emitted)
        _cc = _p.centroid
        stats["list"].append(
            (_cc.x, _cc.y, _p.area, _k, len(_emitted)))
        out.extend(_emitted)
    return out, stats


def stand_mosaic_split(faces, field_poly, exempt_u=None,
                       protect_u=None, min_area=700.0,
                       slope_at=None):
    """林分内镶嵌分裂（r109，Lijian 2026-11-21 点名：
    「植被细化不能忽略。茂盛植被区细化不能忽略」＋
    细化则：内部差异化是强制的、粒度跟特征自然尺度
    走）。西坡实证（逐块台账＋场量测）：整片林分面被
    判 408/410 实填（过深 ~5k m²），而成图在同一林分
    内是镶嵌——密灌芯、浅级斑、林床空地按各自尺度
    分开画；既有工序只有整面判级（park_open_ground
    的 R3 灌木证据整面保留、终局拆簇的单场鞍部分
    割），没有「面内按证据场分带落级」的通道。本工
    序在最终几何上对自然林地大面（veg_walk/
    veg_fight ≥700 m²、非身份域、非探针/裁决面）按
    SH15 场（band_c3>0.28 的 15 m 窗占比，细于判级
    用的 27 m 场，配镶嵌粒度）分带：
      ≥0.45 密灌芯 → 保原级；0.28–0.45 → 至深
      veg_walk；0.15–0.28 → veg_slow；<0.15 →
      forest（冠下空地林床）。
    纪律：只许面内分化（原面被自身子片无缝铺满、
    不整面降级、不丢地）；子片 <150 m² 回原级
    （终局无垫底、免碎斑）；浅带（低于原级的子片）
    合计 <面 25% 不触发（均质密林分整面保留，免
    无谓碎化）。身份域豁免与探针保护同终局拆簇。
    返回 (faces, stats)。"""
    stats = {"split": 0, "faces_out": 0, "exempt": 0,
             "protected": 0, "list": []}
    if field_poly is None:
        return faces, stats
    try:
        _f15 = field_poly(0.15)
        _f28 = field_poly(0.28)
        _f45 = field_poly(0.45)
    except Exception:
        return faces, stats
    if _f15 is None:
        return faces, stats
    out = []
    for _k, _p in faces:
        if _k not in ("veg_walk", "veg_fight") \
                or _p is None or _p.is_empty \
                or _p.area < min_area:
            out.append((_k, _p))
            continue
        if exempt_u is not None:
            try:
                if _p.intersection(exempt_u).area \
                        >= 0.5 * _p.area:
                    stats["exempt"] += 1
                    out.append((_k, _p))
                    continue
            except Exception:
                pass
        if protect_u is not None:
            try:
                if _p.intersection(protect_u).area > 1.0:
                    stats["protected"] += 1
                    out.append((_k, _p))
                    continue
            except Exception:
                pass
        try:
            _a = _p.intersection(_f45) \
                if _f45 is not None else None
            _b = _p.intersection(_f28) \
                if _f28 is not None else None
            _c = _p.intersection(_f15)
            if _b is not None and _a is not None:
                _b = _b.difference(_a)
            _ab = _c
            if _b is not None:
                _ab = _ab.difference(_b)
            if _a is not None:
                _ab = _ab.difference(_a)
            _d = _p.difference(_f15)
        except Exception:
            out.append((_k, _p))
            continue
        _bands = [(_k, _a),
                  ("veg_walk" if _k == "veg_fight"
                   else _k, _b),
                  ("veg_slow", _ab),
                  ("forest", _d)]
        _lighter = 0.0
        for _bk, _bp in _bands:
            if _bp is None or _bp.is_empty:
                continue
            if _bk != _k:
                _lighter += _bp.area
        if _lighter < 0.25 * _p.area:
            out.append((_k, _p))
            continue
        # 主导核门（概括则，r109 二渲实证）：本级
        # 带（SH15 ≥0.45 密灌芯）占面 ≥60% 时，该
        # 面读作「实面＋边缘参差」——制图员的概括
        # 把边缘参差并入实面（餐厅东坡陡坡密灌面
        # fin 整片 410 实填即此例：内部场凹陷多为
        # 之字路走廊与冲沟，按场切开反成 +2,075
        # m² 缺失）。无主导核的混交面才做镶嵌
        # 分裂。带分布经 ORIMAP_R109_MOSAIC_DEBUG
        # 打印备查。
        _aa = _a.area if _a is not None else 0.0
        if os.environ.get("ORIMAP_R109_MOSAIC_DEBUG"):
            _fc = _p.centroid
            print(f"    [mosaic·带分布] ({_fc.x:.0f},"
                  f"{_fc.y:.0f}) {_k} {_p.area:.0f} m² "
                  f"A {_aa / _p.area:.2f} "
                  f"轻带 {_lighter / _p.area:.2f}")
        if _aa >= 0.60 * _p.area:
            out.append((_k, _p))
            continue
        # 陡坡合成门（坡度入判级则，2026-11-20）：
        # 面均坡 ≥0.21 的深级面，其等级是植被×坡
        # 度的合成产物——陡面上场里的浅凹（冲沟、
        # 之字路切）不构成可穿行线，制图员整面实
        # 填（餐厅东坡两面均坡 0.22/0.228、fin 整
        # 片 410，二渲按场切开成 +2,075 m² 缺失
        # 实证）；缓坡混交面（西坡诸面 0.18 上下）
        # 的内部浅斑才是真镶嵌。坡度只由调用方
        # 采样注入（slope_at(poly)->mean slope），
        # 无采样器时不设门（原行为）。
        if slope_at is not None:
            try:
                _ms_slope = slope_at(_p)
            except Exception:
                _ms_slope = None
            if _ms_slope is not None \
                    and _ms_slope >= 0.21:
                if os.environ.get(
                        "ORIMAP_R109_MOSAIC_DEBUG"):
                    _fc = _p.centroid
                    print(f"    [mosaic·陡坡合成跳过] "
                          f"({_fc.x:.0f},{_fc.y:.0f}) "
                          f"{_k} {_p.area:.0f} m² 均坡 "
                          f"{_ms_slope:.3f}")
                out.append((_k, _p))
                continue
        _by_kind = {}
        for _bk, _bp in _bands:
            if _bp is None or _bp.is_empty:
                continue
            for _q in _polygonal_parts(_bp):
                _tk = _bk if _q.area >= 150.0 else _k
                if _tk != _k:
                    # 宽度门（r109 首渲实证）：浅带子
                    # 片须有 ≥10 m 宽的实体（buffer
                    # (-5) 非空）——林间路径走廊在场
                    # 里留下的只是 3–6 m 宽的凹陷带，
                    # 沿路切开整面会把成图整片深绿
                    # （餐厅东坡 410 实面）切成缺失
                    # （REST 410 缺失 +2,075 实证）；
                    # 真镶嵌空地是面状斑块、非走廊。
                    # 粒度跟特征自然尺度走（细化则）。
                    try:
                        if _q.buffer(-5.0).is_empty:
                            _tk = _k
                    except Exception:
                        pass
                _by_kind.setdefault(_tk, []).append(_q)
        if len(_by_kind) == 1 and _k in _by_kind:
            out.append((_k, _p))
            continue
        _emitted = []
        for _tk, _qs in _by_kind.items():
            try:
                _u = unary_union(_qs)
            except Exception:
                _u = None
            if _u is None or _u.is_empty:
                _emitted.extend((_tk, q) for q in _qs)
                continue
            for _q in _polygonal_parts(_u):
                if _q.area >= 25.0:
                    _emitted.append((_tk, _q))
        if not _emitted:
            out.append((_k, _p))
            continue
        stats["split"] += 1
        stats["faces_out"] += len(_emitted)
        _cc = _p.centroid
        stats["list"].append(
            (_cc.x, _cc.y, _p.area, _k, len(_emitted)))
        out.extend(_emitted)
    return out, stats


def slope_composition(faces, slope_fn, ident_u=None,
                      protect_pts=None):
    """坡度合成扩域（r111 F2，B-08：通过性＝植被×坡
    度合成，Lijian 2026-11-20 15:15 裁定「陡坡植被
    面按坡度加深等级」——此前只在带域 _deepen_part
    与崖下带则的域内生效，域外植被面（东坡下降带
    D-V4：#129/#130 实测面坡 0.27 仍按植被单因子
    判级、较成图浅一级）够不着。本工序在身份层与
    镶嵌分裂之后、质地之前，对全部判级植被面统一
    合成：面均坡 ≥0.35 → 加深两级；≥0.22（带通道
    标定阈，≈12.4°）→ 加深一级；封顶 410。坡度只
    加深已有植被面、不凭空造绿（401/铺装不入列）。
    豁免：身份域（带/床簇，级内已含坡度或身份定
    级）覆盖 ≥50% 的面、含探针/裁决点的宿主面
    （L4 在先）、<60 m² 碎面。返回 (新列表, 统计)。
    """
    _ord = {"forest": 0, "veg_slow": 1,
            "under_slow": 1, "veg_walk": 2,
            "veg_fight": 3, "under_fight": 3}
    _kind_by_ord = {0: "forest", 1: "veg_slow",
                    2: "veg_walk", 3: "veg_fight"}
    _under = ("under_slow", "under_fight")
    stats = {"up": 0, "up2": 0, "area": 0.0,
             "list": []}
    out = []
    for k, p in faces:
        if k not in _ord or _ord[k] >= 3 \
                or p is None or p.is_empty \
                or p.area < 60.0:
            out.append((k, p))
            continue
        try:
            if protect_pts and any(
                    p.contains(_pt)
                    for _pt in protect_pts):
                out.append((k, p))
                continue
            if ident_u is not None \
                    and p.intersection(ident_u).area \
                    >= 0.5 * p.area:
                out.append((k, p))
                continue
            _s = slope_fn(p)
            if _s is None:
                out.append((k, p))
                continue
            _steps = 2 if _s >= 0.35 else (
                1 if _s >= 0.22 else 0)
            if not _steps:
                out.append((k, p))
                continue
            _no = min(3, _ord[k] + _steps)
            _nk = _kind_by_ord[_no]
            if k in _under:
                _nk = "under_fight" if _no >= 3 \
                    else "under_slow"
            stats["up"] += 1
            if _steps == 2:
                stats["up2"] += 1
            stats["area"] += p.area
            _c = p.centroid
            stats["list"].append(
                (round(_c.x), round(_c.y), k, _nk,
                 round(p.area), round(_s, 2)))
            out.append((_nk, p))
        except Exception:
            out.append((k, p))
    return out, stats


def split_face_mosaic(faces, grid, ident_u=None, protect_pts=None):
    """面内镶嵌剖分（r121，ITEM A）：大植被面按低+中带占用
    （0.3–2 m 低带＋2–6 m 中带）的面内双峰剖分——成图的西坡
    与南带是开敞/点/白/绿的镶嵌，我方按面均值整面定级是错因
    （r120 大 410 面面均 M 0.45–0.95，转换通道拒得没错；病在
    面内没有剖分。C2 台账：面均值门是约束、面内剖分未做）。

    规则（通用，非按图调参）：
    - 对象：面积 ≥1,200 m² 的判级植被面（forest/veg_*/under_*）；
      身份域覆盖 ≥50%、含探针/裁决点的宿主面豁免。
    - 占用场 occ：低带/中带计数格先二值化（有回波＝1）再 9 m
      窗占比、两带平均（r121 标定：原始计数 clip 是错口径，
      单点回波即算密；9 m 窗占比才是 v1.6 的 S 口径）。
      净 cell：occ < 0.15；密 cell：occ > 0.45。
    - 双峰门：净占比 ≥0.25 且密占比 ≥0.25；并在 27 m 平滑场
      上两占比仍 ≥0.20（边界跨窗宽稳定，否则不剖）。
    - 已知局限（r121 实测）：西坡成图开敞面的低带计数均值
      （10.8–14.4）高于真 410 面（5.8）——点云分不开草皮/
      树干杂波与阻行灌木，西坡镶嵌不能由本工序修，需正射
      影像画边（方案二，另立项）；本工序只在信号真双峰处
      生效。
    - 净部经 3×3 开运算、去 <150 m² 碎块后成面，按自身冠层
      密度 D（maxh3 ≥2 m 的 27 m 窗密度）重定级：D < 0.30 →
      park（开敞草地，树以真实树点表达），否则 forest（405，
      冠下空：低带与中带都空才成立）；密部保留原级。
    - 净部合计 <150 m² 或密余 <150 m² 时不剖、整面按 D 重定
      级（park/forest）或保持原级。
    返回 (新列表, 统计)。"""
    from scipy import ndimage as _ndi
    from rasterio.features import rasterize as _rasterize
    from rasterio.features import shapes as _rio_shapes
    from rasterio.transform import Affine as _Affine

    _VEG = ("forest", "veg_slow", "veg_walk", "veg_fight",
            "under_slow", "under_fight")
    stats = {"split": 0, "regrade": 0, "area_clean": 0.0,
             "area_dense": 0.0, "list": []}
    if grid is None:
        return list(faces), stats
    try:
        _gh = float(grid.g_half)
        _tr = _Affine(1.0, 0.0, -_gh, 0.0, -1.0, _gh)
        _W = int(round(2 * _gh))
        _low = np.asarray(grid.band, dtype=float)
        _mid = np.asarray(grid.band_c3, dtype=float)
        if _mid.shape != _low.shape:
            _mid = _ndi.zoom(_mid, (_low.shape[0] / _mid.shape[0],
                                     _low.shape[1] / _mid.shape[1]),
                              order=1)
        _l9 = _ndi.uniform_filter((_low > 0).astype(float),
                                  size=9, mode="nearest")
        _c9 = _ndi.uniform_filter((_mid > 0).astype(float),
                                  size=9, mode="nearest")
        _occ = (_l9 + _c9) / 2.0
        _occ9 = _ndi.uniform_filter(_occ, size=27, mode="nearest")
        _mh = np.asarray(grid.maxh3, dtype=float)
        _can = ((_mh >= 2.0) & (_mh > -900.0)).astype(float)
        _d3 = _ndi.uniform_filter(_can, size=9, mode="nearest")
        if _d3.shape != _low.shape:
            _d3 = _ndi.zoom(_d3, (_low.shape[0] / _d3.shape[0],
                                   _low.shape[1] / _d3.shape[1]),
                             order=1)
    except Exception as _e:
        stats["error"] = str(_e)
        return list(faces), stats

    def _parts(_g):
        if _g is None or _g.is_empty:
            return []
        if _g.geom_type == "Polygon":
            return [_g]
        return [p for p in getattr(_g, "geoms", [])
                if p.geom_type == "Polygon" and not p.is_empty]

    out = []
    for k, p in faces:
        if k not in _VEG or p is None or p.is_empty \
                or p.area < 1200.0:
            out.append((k, p))
            continue
        try:
            if ident_u is not None and not ident_u.is_empty \
                    and p.intersection(ident_u).area >= 0.5 * p.area:
                out.append((k, p))
                continue
            if protect_pts and any(p.contains(_pt)
                                   for _pt in protect_pts):
                out.append((k, p))
                continue
            _pe = grid.poly_to_en(p)
            _mask = _rasterize([(_pe, 1)], out_shape=(_W, _W),
                               transform=_tr, fill=0) > 0
            _n = int(_mask.sum())
            if _n < 1200:
                out.append((k, p))
                continue
            _clean = (_occ < 0.15) & _mask
            _dense = (_occ > 0.45) & _mask
            _cs, _ds = float(_clean.sum()) / _n, \
                float(_dense.sum()) / _n
            _clean9 = (_occ9 < 0.15) & _mask
            _dense9 = (_occ9 > 0.45) & _mask
            _cs9 = float(_clean9.sum()) / _n
            _ds9 = float(_dense9.sum()) / _n
            if not (_cs >= 0.25 and _ds >= 0.25
                    and _cs9 >= 0.20 and _ds9 >= 0.20):
                out.append((k, p))
                continue
            _op = _ndi.binary_opening(_clean,
                                      structure=np.ones((3, 3)))
            _lab, _nn = _ndi.label(_op)
            _clean_polys = []
            for _i in range(1, _nn + 1):
                _m = _lab == _i
                if int(_m.sum()) < 150:
                    continue
                for _geom, _val in _rio_shapes(
                        _m.astype(np.uint8), transform=_tr):
                    if _val != 1:
                        continue
                    _pg = Polygon(_geom["coordinates"][0])
                    if _pg.is_empty:
                        continue
                    _pg = grid.poly_to_xy(_pg)
                    if not _pg.is_valid:
                        _pg = _pg.buffer(0)
                    _pg = _pg.simplify(1.0,
                                        preserve_topology=True)
                    for _part in _parts(_pg):
                        if _part.area >= 150.0:
                            _clean_polys.append(_part)
            if not _clean_polys:
                out.append((k, p))
                continue
            _clean_u = unary_union(_clean_polys)
            _clean_area = _clean_u.area
            _rem = p.difference(_clean_u)
            _rem_parts = [q for q in _parts(_rem)
                          if q.area >= 25.0]
            # <25 m² 密余碎块并入净部（不留洞、不留碎面）
            _small = [q for q in _parts(_rem)
                      if q.area < 25.0]
            if _small:
                _clean_u = unary_union(
                    [_clean_u] + _small)
                _clean_area = _clean_u.area
                _clean_polys = [q for q in _parts(_clean_u)
                                if q.area >= 150.0]
            if _clean_area < 150.0 or \
                    sum(q.area for q in _rem_parts) < 150.0:
                # 不成剖分：整面按净部冠层重定级（仍是进步：
                # 整面本是错级）或保持。
                _dmean = float(_d3[_mask].mean()) \
                    if _n else 0.0
                if _clean_area >= 0.5 * p.area:
                    _nk = "park" if _dmean < 0.30 else "forest"
                    if _nk != k:
                        stats["regrade"] += 1
                        stats["list"].append(
                            (round(p.centroid.x),
                             round(p.centroid.y), k, _nk,
                             round(p.area), round(_cs, 2),
                             round(_dmean, 2)))
                        out.append((_nk, p))
                    else:
                        out.append((k, p))
                else:
                    out.append((k, p))
                continue
            # 净部逐块定级（面均 D）
            for _cp in _clean_polys:
                try:
                    _ce = grid.poly_to_en(_cp)
                    _cm = _rasterize([(_ce, 1)],
                                     out_shape=(_W, _W),
                                     transform=_tr, fill=0) > 0
                    _dm = float(_d3[_cm].mean()) \
                        if int(_cm.sum()) else 0.0
                except Exception:
                    _dm = 0.0
                _nk = "park" if _dm < 0.30 else "forest"
                out.append((_nk, _cp))
                stats["area_clean"] += _cp.area
            for _rp in _rem_parts:
                out.append((k, _rp))
                stats["area_dense"] += _rp.area
            stats["split"] += 1
            stats["list"].append(
                (round(p.centroid.x), round(p.centroid.y), k,
                 "split", round(p.area), round(_cs, 2),
                 round(_clean_area)))
        except Exception:
            out.append((k, p))
    return out, stats


def fence_gate(barriers, buildings, style,
               half_w=None, half_h=None,
               min_len=9.0, snap_tol=3.5):
    """栅栏长度门（T-5 裁定，2026-11-20，场地分规）。

    经验册 R1：栅栏最小长度 2.2 mm（1:4000 ≈ 9 m），
    短栅栏沿建筑延长或整类处置。但短距离与森林是
    两套场地（Lijian 2026-11-20 场地分野）：
    - sprint（城市公园）：栅栏是通行屏障，短段也关
      键——不设长度门、全画；仅对「两端都连着建筑/
      其他屏障」的短段（<9 m）做缺口补齐：端点各
      自吸附到 3.5 m 内的建筑面/屏障线，补上缺口。
    - forest（郊野）：栅栏是次要线状细节——<9 m
      者先试缺口补齐（两端可吸附），补不了的省略。
    框边裁切产生的碎段（端点贴图框边 1 m 内）是裁
    切假象、两场地都豁免。保护区围栏环省略在
    organize 阶段已先行（口径不变）。只处理
    barrier=fence，handrail/wall 等原样。返回
    (新 barriers, 统计 dict)。"""
    stats = {"fence": 0, "short": 0, "extended": 0,
             "dropped": 0}
    try:
        from shapely.ops import nearest_points
        fences = [(k, cs) for k, cs in barriers
                  if k == "fence" and len(cs) >= 2]
        if not fences:
            return barriers, stats
        stats["fence"] = len(fences)
        # 吸附目标：建筑面（源序号 -1）＋每条屏障线
        # （源序号＝其在 barriers 中的下标，吸附时排
        # 除自身——端点在自身线上距离恒 0，不排除就
        # 永远「吸附成功」却没补任何缺口）。
        targets = [(-1, b) for b in (buildings or [])
                   if b is not None and not b.is_empty]
        for _i, (k, cs) in enumerate(barriers):
            if len(cs) >= 2:
                targets.append((_i, LineString(cs)))

        def _seg_len(cs):
            return sum(math.hypot(b[0] - a[0], b[1] - a[1])
                       for a, b in zip(cs, cs[1:]))

        def _snap(pt, self_idx):
            """端点在 snap_tol 内、且与目标有真实缺口
            （≥0.3 m）的最近吸附点；无则 None。"""
            p = Point(pt)
            best, best_d = None, snap_tol
            for src_i, g in targets:
                if src_i == self_idx:
                    continue
                d = p.distance(g)
                if d < 0.3 or d > best_d:
                    continue
                q = nearest_points(p, g)[1]
                best, best_d = (q.x, q.y), d
            return best

        def _on_frame(pt):
            if half_w is None or half_h is None:
                return False
            return abs(abs(pt[0]) - half_w) <= 1.0 \
                or abs(abs(pt[1]) - half_h) <= 1.0

        out = []
        for _i, (k, cs) in enumerate(barriers):
            if k != "fence" or len(cs) < 2:
                out.append((k, cs))
                continue
            if _seg_len(cs) >= min_len:
                out.append((k, cs))
                continue
            stats["short"] += 1
            if _on_frame(cs[0]) or _on_frame(cs[-1]):
                out.append((k, cs))
                continue
            s0 = _snap(cs[0], _i)
            s1 = _snap(cs[-1], _i)
            if s0 is not None and s1 is not None:
                ncs = [s0] + list(cs[1:-1]) + [s1] \
                    if len(cs) > 2 else [s0, s1]
                out.append((k, ncs))
                stats["extended"] += 1
            elif style == "forest":
                stats["dropped"] += 1
            else:
                out.append((k, cs))
        return out, stats
    except Exception:
        return barriers, stats


def park_open_ground(faces, mean_fn, protect_u=None,
                     exempt_u=None, to_park=True,
                     open_u=None, turf_lock_u=None):
    """公园语境地面身份终局判读（r103，Lijian 2026-11-20
    18:28 点名「你的白色是原图的棕色」＋甲组 1）：公园里
    的地面默认是开阔地（401），林地身份必须挣得——既有
    管线以 OSM 林面∪冠层林分体为本体、再逐面判级，本体
    本身在公园里系统性过大：QE 帧东/东北开敞坡、池塘
    NW、采石坑西坡基质在成图皆为 401 黄底＋树点/树丛斑
    块，我方成整片白/绿。标定实证（r103）：成图判黄与
    判白两类采样点的冠层密度场 D27（0.76 vs 0.77）与低
    带密点占比 S27（0.173 vs 0.164）分布几乎重合——两
    场都分不开，制图员的区分来自地面身份（草坡/疏林草
    地 vs 林床），不在遥感结构场里。故本工序按身份口
    径落刀：公园语境、终局几何上，植被面除下述保留证
    据外一律退回开阔地（areas 改判 park；冠层记录直接
    撤下——其地面由 areas 层表达）：
      R1 裁决/探针保护域相交 >1 m²（L4 与探针面）；
      R2 身份域（带/床簇）覆盖 ≥50%（定性层已认）；
      R3 面均低带密点占比 S ≥0.30（地面灌木实证——
         成图在黄底上画的绿斑块正是这类）；
      R4 面均冠层密度 D ≥0.90 且 S ≥0.08 且面积
         ≥2,000 m²（密林核心）；
      R5 面均坡度 ≥0.30 且 D ≥0.70（陡岸/崖缘林，
         与崖下带则同族的位置证据）。
    mean_fn(poly) → (D, S, slope) 或 None（无格覆盖
    时返回 None → 保守保留，不动）。仅公园语境调用
    （main 以 not _wild 把关）；森林帧连片林分是常态，
    不适用。返回 (新列表, 统计 dict)。"""
    _veg = ("forest", "veg_slow", "veg_walk", "veg_fight",
            "under_slow", "under_fight")
    stats = {"dissolved": 0, "kept": 0, "area": 0.0,
             "list": [], "turf_polys": [],
             "turf_locked": 0}
    out = []
    _rescue = []
    # 林分连通护栏前移（r112 ⑲，承 r111 F7 同口径、
    # 不新造门）：F7 救援在消解后以「消解后保留集」
    # 为贴靠参考——林缘整缘同轮被消解时彼此都不是
    # 保留体，护栏系统性落空（D-V11 #198/#203/
    # #200 实测）。前移至地面判读作用域内、消解判
    # 定之前：贴靠参考集＝消解前全植被集的连通件，
    # 候选贴靠量＝所贴连通件面积减候选自身在该件
    # 内的面积（只计「别的植被体」）。判据三数与
    # F7 原样：候选 ≤800 m²、0.5 m 缓冲相交 ≥20
    # m²、所贴合计 ≥1,500 m² → 保留原 kind。L4
    # 裁决域（open_u）消解在主循环前段先行、不入
    # 本护栏候选（裁决在先，同 F7）。env 可关。
    _fwd_parts = []
    _fwd_tree = None
    if os.environ.get("ORIMAP_R112_FWD", "1") != "0":
        try:
            from shapely import STRtree as _STf
            _all_veg_u = unary_union(
                [p for k, p in faces
                 if k in _veg and p is not None
                 and not p.is_empty])
            if _all_veg_u is not None:
                _fwd_parts = _polygonal_parts(_all_veg_u)
                if _fwd_parts:
                    _fwd_tree = _STf(_fwd_parts)
        except Exception:
            _fwd_parts = []
            _fwd_tree = None

    def _fwd_guard(p):
        if _fwd_tree is None or p.area > 800.0:
            return False
        try:
            _pb = p.buffer(0.5)
            _tot = 0.0
            for _qi in _fwd_tree.query(_pb):
                _q = _fwd_parts[int(_qi)]
                if _pb.intersection(_q).area >= 20.0:
                    _tot += _q.area - p.intersection(
                        _q).area
            return _tot >= 1500.0
        except Exception:
            return False
    for k, p in faces:
        if k not in _veg or p is None or p.is_empty:
            out.append((k, p))
            continue
        try:
            if protect_u is not None \
                    and p.intersection(protect_u).area > 1.0:
                stats["kept"] += 1
                out.append((k, p))
                continue
            if open_u is not None \
                    and p.intersection(open_u).area \
                    >= 0.5 * p.area:
                # L4 地面身份裁决域（r103）：圈注裁决
                # 的开敞地面（采石碗西壁——场证据与成
                # 图身份冲突时以裁决为准，v1.6 L4 为
                # 判级链最终层）。压过身份域豁免（域
                # 内的带/簇是下游统合产物，身份裁决
                # 在先）。
                stats["dissolved"] += 1
                stats["area"] += p.area
                stats["verdict_open"] = stats.get(
                    "verdict_open", 0) + 1
                if to_park:
                    out.append(("park", p))
                continue
            if exempt_u is not None \
                    and p.intersection(exempt_u).area \
                    >= 0.5 * p.area:
                stats["kept"] += 1
                out.append((k, p))
                continue
            # 草坪硬锁（r121，Lijian 2026-11-22 20:36
            # 「树冠和草坪分不清吗？」）：地面工序先定
            # 的 turf（turf_lock_u，修复批5 收缩足迹
            # ＋降格面）一经认定，冠层/低带证据（R3/
            # R4/R5、连通护栏）不得在后续工序把它改回
            # 绿色等级——重叠 ≥50% 的面直接退回开阔地。
            # L4 裁决/探针保护与带/床身份在先，不受锁
            # 影响（裁决与身份高于地面层）。
            if turf_lock_u is not None \
                    and not turf_lock_u.is_empty \
                    and p.intersection(turf_lock_u).area \
                    >= 0.5 * p.area:
                stats["dissolved"] += 1
                stats["area"] += p.area
                stats["turf_locked"] = stats.get(
                    "turf_locked", 0) + 1
                stats["turf_polys"].append(p)
                if to_park:
                    out.append(("park", p))
                continue
            ms = mean_fn(p)
            if ms is None:
                stats["kept"] += 1
                out.append((k, p))
                continue
            _d, _s, _sl = ms[0], ms[1], ms[2]
            # 注：采石坑西坡曾试 TPI 碗壁判据（r103）：
            # 标定证伪——山顶北缘带 TPI 比采石坡更负
            # （rim 在山顶台地下方），窗口 21/35/51
            # 三档皆然，判据撤销，不留假规则。该坡
            # 的身份由 L4 裁决多边形承载（蓝圈裁决，
            # main 侧 verdict_open_u 传入）。
            # 形状门（r103 标定）：采石坑西坡与山顶北
            # 缘的场签名几乎重合（D 0.85/0.79、S
            # 0.44/0.49），成图一黄一深——分界在形
            # 状：rim 是贴等高线的窄带（均宽 ≈20
            # m），西坡是整面大斑（均宽 >40 m）。大
            # 而宽的整面（≥2,000 m² 且均宽 >26 m）
            # 是林分尺度的片，公园身份默认开敞地，
            # R3/R4 不得据灌木/密林证据整面保留
            # （与「植被永不画成连续整片」同源）。
            _mw = 2.0 * p.area / p.length \
                if p.length > 0 else 0.0
            _wide = p.area >= 2000.0 and _mw > 26.0
            keep = False
            if _s is not None and _s >= 0.30 \
                    and not _wide:
                keep = True
            elif _d is not None and _s is not None \
                    and _d >= 0.90 and _s >= 0.08 \
                    and p.area >= 2000.0 and not _wide:
                keep = True
            elif _sl is not None and _d is not None \
                    and _sl >= 0.30 and _d >= 0.70:
                keep = True
            if keep:
                stats["kept"] += 1
                out.append((k, p))
                continue
            if _fwd_guard(p):
                stats["kept"] += 1
                stats["fwd_kept"] = stats.get(
                    "fwd_kept", 0) + 1
                stats["fwd_kept_area"] = stats.get(
                    "fwd_kept_area", 0.0) + p.area
                _c = p.centroid
                stats.setdefault("fwd_list", []).append(
                    (round(_c.x), round(_c.y), k,
                     round(p.area)))
                out.append((k, p))
                continue
            stats["dissolved"] += 1
            stats["area"] += p.area
            stats["turf_polys"].append(p)
            _c = p.centroid
            stats["list"].append(
                (round(_c.x), round(_c.y), k,
                 round(p.area),
                 None if _d is None else round(_d, 2),
                 None if _s is None else round(_s, 3)))
            _oi = None
            if to_park:
                _oi = len(out)
                out.append(("park", p))
            _rescue.append((k, p, _oi))
        except Exception:
            out.append((k, p))
    # 林分连通护栏（r111 F7，B-02 守则：地面改判不得
    # 切断林分连通——r35 教训的终局版）：逐面判据会
    # 把贴在保留林分体边缘的窄条/小片（林缘带）误判
    # 开敞地（D-V11：西缘/NBAND/NE 林缘 406 面被改
    # 判 401 约 3,178 m²）。消解候选若面积 ≤800 m²
    # 且贴靠（0.5 m 缓冲相交 ≥20 m²）保留植被体、
    # 所贴保留体合计 ≥1,500 m² → 救援保留原 kind。
    # L4 裁决域（open_u）消解不在候选内（裁决在先、
    # 不得被护栏压过）；整片无保留面的连通体（碗/
    # 坡基质）无所贴靠、照旧消解。env 可关。
    if _rescue and os.environ.get(
            "ORIMAP_R111_F7", "1") != "0":
        try:
            from shapely import STRtree
            _kept_u = unary_union(
                [p for k, p in out
                 if k in _veg and p is not None
                 and not p.is_empty])
            _parts = _polygonal_parts(_kept_u) \
                if _kept_u is not None else []
            _tree = STRtree(_parts) if _parts else None
            if _tree is not None:
                for _k, _p, _oi in _rescue:
                    if _p.area > 800.0:
                        continue
                    _pb = _p.buffer(0.5)
                    _tot = 0.0
                    for _qi in _tree.query(_pb):
                        _q = _parts[int(_qi)]
                        if _pb.intersection(_q).area \
                                >= 20.0:
                            _tot += _q.area
                    if _tot >= 1500.0:
                        if _oi is not None:
                            out[_oi] = (_k, _p)
                        else:
                            out.append((_k, _p))
                        stats["dissolved"] -= 1
                        stats["area"] -= _p.area
                        stats["kept"] += 1
                        # 救援回绿的面不再是 turf：从锁并
                        # 集剔除（锁只含终局退地的几何）。
                        stats["turf_polys"] = [
                            _q for _q in
                            stats.get("turf_polys", [])
                            if _q is not _p]
                        stats["rescued"] = stats.get(
                            "rescued", 0) + 1
                        stats["rescued_area"] = \
                            stats.get("rescued_area",
                                      0.0) + _p.area
                        _c = _p.centroid
                        stats.setdefault(
                            "rescued_list", []).append(
                            (round(_c.x), round(_c.y),
                             _k, round(_p.area)))
        except Exception:
            pass
    return out, stats


def garden_overlay_recut(faces, garden_u, flowerbed_u,
                         protect_u=None):
    """园内床身份回切（r111 F5，B-04/B-12：栽植身份
    优先于通过性判级；林分体内部的床身份须在判级后
    回切出来）。r111 诊断实证：OSM 花园面（玫瑰园/
    大小采石场花园/布洛德尔温室）在我方终局几何里
    以 garden 身份完整存续——D-V8 的缺失不在花园多
    边形丢失，而在两处：(a) 林分本体还原/判级在花
    园面上叠覆了植被面（r109 台账：大采石场花园面
    上覆点屏/植被片），把园内床位读成绿；(b) 花园
    多边形之外的成景带（植物园西/北、山顶成景坡）
    OSM 无床位级身份源（实测：问题块上 flowerbed
    覆盖合计约 32 m²、帧内无 scrub 闭合面）——成
    图的橄榄床是制图员按路径围合的ornamental床，
    属其田野知识，本轮不以成图反推几何（防过拟
    合、守规则三源），记模型限度。本工序只做 (a)：
    植被/公园面 ≥80% 落在花园源面内且 <3,000 m²
    → 回判 garden；≥80% 落在花坛源面内 → 回判
    flowerbed。保护域（探针/裁决盘）相交面不碰。
    返回 (新列表, 统计 dict)。"""
    _veg = ("forest", "veg_slow", "veg_walk",
            "veg_fight", "under_slow", "under_fight",
            "park")
    stats = {"flips": 0, "area": 0.0, "list": []}
    out = []
    for k, p in faces:
        if k not in _veg or p is None or p.is_empty \
                or p.area >= 3000.0:
            out.append((k, p))
            continue
        try:
            if protect_u is not None \
                    and p.intersection(protect_u).area \
                    > 1.0:
                out.append((k, p))
                continue
            _nk = None
            if garden_u is not None \
                    and p.intersection(garden_u).area \
                    >= 0.8 * p.area:
                _nk = "garden"
            elif flowerbed_u is not None \
                    and p.intersection(
                        flowerbed_u).area \
                    >= 0.8 * p.area:
                _nk = "flowerbed"
            if _nk is not None and _nk != k:
                stats["flips"] += 1
                stats["area"] += p.area
                _c = p.centroid
                stats["list"].append(
                    (round(_c.x), round(_c.y), k, _nk,
                     round(p.area)))
                out.append((_nk, p))
                continue
        except Exception:
            pass
        out.append((k, p))
    return out, stats


def belt_consolidate(faces, belt_u):
    """带体收束（r103，甲组 2 之南带下缘）：整带认定后
    的带面下缘被拆簇/路径切口咬出白色锯齿（r102 遗
    留），成图是平滑实带。本工序对带身份域覆盖 ≥50%
    的植被面做形态闭运算（+2.2/−2.2，填 ≤4.4 m 凹
    口）＋轻平滑，并把带内浅级面（veg_slow）下限抬
    到 veg_walk——景观带是成带密植，下缘不留白齿、
    整带不留浅斑（隔离带 410 由其专属通道管辖，此处
    只抬一档下限）。面积漂移 >10% 的面回退原形。
    路径线符号在植被面之上绘制（zorder 5），闭运算
    封住的路径切口不影响路的读法——与成图「带实、
    路线压带」一致。返回 (新列表, 统计)。"""
    stats = {"closed": 0, "floored": 0}
    if belt_u is None or belt_u.is_empty:
        return faces, stats
    out = []
    for k, p in faces:
        if k not in ("forest", "veg_slow", "veg_walk",
                     "veg_fight") \
                or p is None or p.is_empty:
            out.append((k, p))
            continue
        try:
            if p.intersection(belt_u).area < 0.5 * p.area:
                out.append((k, p))
                continue
            q = p
            try:
                c = p.buffer(2.2)
                if c is not None and not c.is_empty:
                    c = c.buffer(-2.2)
                    if c is not None and not c.is_empty \
                            and c.is_valid \
                            and abs(c.area - p.area) \
                            <= 0.10 * p.area:
                        q = c
                        stats["closed"] += 1
            except Exception:
                q = p
            nk = k
            if k == "veg_slow":
                nk = "veg_walk"
                stats["floored"] += 1
            out.append((nk, q))
        except Exception:
            out.append((k, p))
    return out, stats


def parking_divider_rows(faces, sub_u, paved_u,
                         exempt_u=None, ring_cov=0.55):
    """停车场分车带栽植行定级（r103，甲组 3；r102 缺
    口）：铺装系统先按停车多边形拆出「停车子系统」
    （main 侧：parking_polys 外扩 20 m 的围裙带——
    栽植行本身不是铺装，子系统若再 ∩ 铺装，行面质
    心永远落不进，首渲 860 候选全灭实证），子系统
    内的分隔带栽植行按隔离带裁定（2026-11-20
    18:26）给 410。判据：景观/植被小面（25–800
    m²）、质心在子系统内、4 m 环带铺装覆盖
    ≥ring_cov（围边行只有内侧贴铺装，0.55；嵌在
    铺装内部的行环抱更高、同样过门）、且不在带/
    床簇身份域内（广场栽植床多已被床簇认走——
    r102 判据 B 误纳广场床的教训：无身份域豁免
    时，环抱判据分不开车行域与步行域）。返回
    (新列表, 统计)。"""
    stats = {"rows": 0, "list": [], "stage_size": 0,
             "stage_exempt": 0, "stage_sub": 0,
             "stage_ring": 0}
    if sub_u is None or sub_u.is_empty \
            or paved_u is None:
        stats["no_sub"] = 1
        return faces, stats
    _cand = ("park", "garden", "island", "forest",
             "veg_slow", "veg_walk", "veg_fight")
    out = []
    for k, p in faces:
        if k not in _cand or p is None or p.is_empty \
                or not (25.0 <= p.area <= 800.0):
            out.append((k, p))
            continue
        stats["stage_size"] += 1
        try:
            _c = p.centroid
            _watch = -130 <= _c.x <= 130 \
                and -235 <= _c.y <= -125
            if exempt_u is not None \
                    and p.intersection(exempt_u).area \
                    >= 0.5 * p.area:
                stats["stage_exempt"] += 1
                if _watch:
                    stats.setdefault("watch", []).append(
                        (round(_c.x), round(_c.y), k,
                         round(p.area), "exempt"))
                out.append((k, p))
                continue
            if not sub_u.contains(_c):
                stats["stage_sub"] += 1
                if _watch:
                    stats.setdefault("watch", []).append(
                        (round(_c.x), round(_c.y), k,
                         round(p.area), "outside"))
                out.append((k, p))
                continue
            ring = p.buffer(4.0).difference(p)
            if ring.area <= 0:
                out.append((k, p))
                continue
            cov = ring.intersection(paved_u).area \
                / ring.area
            if cov < ring_cov:
                stats["stage_ring"] += 1
                if _watch:
                    stats.setdefault("watch", []).append(
                        (round(_c.x), round(_c.y), k,
                         round(p.area),
                         f"ring {cov:.2f}"))
                out.append((k, p))
                continue
            if _watch:
                stats.setdefault("watch", []).append(
                    (round(_c.x), round(_c.y), k,
                     round(p.area), "CONVERT"))
            stats["rows"] += 1
            stats["list"].append(
                (round(_c.x), round(_c.y), k,
                 round(p.area), round(cov, 2)))
            # 2026-11-21 裁定：停车分车带＝隔离带，
            # 表达改橄榄（garden＝520），取代 r103
            # 的 410 实填；不可跨越语义不变。
            out.append(("garden", p))
        except Exception:
            out.append((k, p))
    return out, stats


def merge_divided_roads(records, roads, plans):
    """双幅路合并（r103，乙组 4；r121 宽隔离带豁免）：
    分幅车行道（同名、双向单行、中央分隔）整幅画一条
    501 带（外缘两条黑边、无中线）；我方逐幅成带＋
    两侧人行道/骑行道 505 虚线平行排布，读作铁路
    （Lijian 点名）。r121 修正：整幅口径只适用于窄
    隔离带——Cambie 实测隔离带净宽约 12–13 m 草地带树，
    成图画双带＋隔离带；净宽 ≥6 m 者豁免合并（见下）。
    本工序在绘制计划生成后运行：
    同名车行带记录两两测距（中位距 8–32 m、沿线
    ≥60% 采样点贴近对方），成对者以中分线＋总宽
    （两幅带宽＋幅间距）合成一条带计划；走廊（两
    幅带面并集外扩 1 m）内 ≥85% 落入的步行/骑行
    线记录一并吸收（人行道属路幅，成图不另画虚
    线）。合成记录 corridor_line=False（带物理口
    径，与 r101 解耦一致：走廊切割按带半宽走中分
    线，总覆盖与原两幅＋人行道走廊同量级）。
    返回 (records, roads, plans, stats)，三列表保
    持平行。"""
    stats = {"merged": 0, "absorbed": 0, "list": []}
    try:
        from shapely.geometry import LineString as _LS
        from shapely.ops import unary_union as _uu
        n = len(records)
        if n == 0 or len(roads) != n or len(plans) != n:
            return records, roads, plans, stats
        cand = []
        for i in range(n):
            r = records[i]
            pl = plans[i]
            if pl.get("symbol") not in ("501", "502"):
                continue
            if pl.get("as_line"):
                continue
            if not r.get("name"):
                continue
            # 分幅车行道在 OSM 几乎必为单行（双幅各行
            # 一向）——单行证据是第一判据：首渲实证无此
            # 门时普通双向街道的弯段/邻段被误配 26 对。
            if str(r.get("oneway") or "").lower() not in (
                    "yes", "true", "1"):
                continue
            if r.get("highway") not in (
                    "primary", "secondary", "tertiary",
                    "trunk", "residential", "unclassified",
                    "primary_link", "secondary_link",
                    "tertiary_link", "trunk_link"):
                continue
            if r.get("highway", "").endswith("_link"):
                continue
            g = _LS(roads[i][1]) if len(roads[i][1]) >= 2 \
                else None
            if g is not None:
                cand.append((i, g))
        pairs = []
        used = set()
        for a in range(len(cand)):
            i, gi = cand[a]
            if i in used:
                continue
            best = None
            for b in range(a + 1, len(cand)):
                j, gj = cand[b]
                if j in used:
                    continue
                if records[i].get("name") \
                        != records[j].get("name"):
                    continue
                try:
                    # 平行＋投影重叠判据：采样点到对方的
                    # 距离中位 8–32 m，且采样点在对方线
                    # 上的投影参数跨度 ≥45%（接续段投影
                    # 挤在一端、弯道弦投影短——皆出局）；
                    # 两线长度比 ≥0.45。
                    if min(gi.length, gj.length) \
                            < 0.45 * max(gi.length,
                                         gj.length):
                        continue
                    ds, ts = [], []
                    for t in (0.08, 0.2, 0.32, 0.44, 0.5,
                              0.56, 0.68, 0.8, 0.92):
                        pt = gi.interpolate(t,
                                            normalized=True)
                        ds.append(pt.distance(gj))
                        ts.append(gj.project(
                            pt, normalized=True))
                    near = sum(1 for d in ds if d <= 35.0)
                    med = sorted(ds)[len(ds) // 2]
                    span = max(ts) - min(ts)
                    if near >= 6 and 8.0 <= med <= 32.0 \
                            and span >= 0.45:
                        if best is None or med < best[1]:
                            best = (j, med, gj)
                except Exception:
                    continue
            if best is not None:
                j, med, gj = best
                used.add(i)
                used.add(j)
                pairs.append((i, j, med))
        if not pairs:
            return records, roads, plans, stats
        drop = set()
        merged_entries = {}
        corridor_us = []
        for i, j, med in pairs:
            gi = _LS(roads[i][1])
            gj = _LS(roads[j][1])
            if gi.length < gj.length:
                gi, gj = gj, gi
                i, j = j, i
            wi = float(plans[i].get("width_m") or 7.0)
            wj = float(plans[j].get("width_m") or 7.0)
            total_w = wi / 2.0 + wj / 2.0 + med
            # 宽隔离带豁免（r121，成图实测）：隔离带净宽
            # ＝中线距 − 两幅半宽之和；Cambie 约 12–13 m
            # 草隔离带带树，成图画双带＋隔离带，不画整幅
            # 一条带——r103「整幅一条带」的前提是误读，
            # 只适用于窄隔离带。净宽 ≥6 m 者跳过合并与
            # 走廊吸收，两幅各画各的带。
            _gap = med - (wi + wj) / 2.0
            if _gap >= 6.0:
                stats.setdefault("wide_median", []).append(
                    (records[i].get("name"),
                     round(gi.centroid.x), round(gi.centroid.y),
                     round(_gap, 1)))
                continue
            # 中分线：长幅每 5 m 采样，取与短幅最近点
            # 的中点，平滑后成线。
            mid = []
            steps = max(2, int(gi.length // 5.0))
            for s in range(steps + 1):
                pt = gi.interpolate(s / steps,
                                    normalized=True)
                from shapely.ops import nearest_points \
                    as _np2
                q = _np2(gj, pt)[0]
                mid.append(((pt.x + q.x) / 2.0,
                            (pt.y + q.y) / 2.0))
            if len(mid) < 2:
                continue
            corr = _uu([gi.buffer(wi / 2.0),
                        gj.buffer(wj / 2.0)])
            corridor_us.append(corr)
            rec = dict(records[i])
            rec["corridor_line"] = False
            rec["width_m"] = total_w
            # break_half_m 必须随计划带全（analyse 口
            # 径：带半宽＋边线余量）——缺此键曾让等高
            # 线综合整段 KeyError 回退原始绘制（r103
            # v1–v7 实证：注记避让与小圈高差过滤随之
            # 失效）。
            _marg = max(
                float(plans[i].get("break_half_m") or 0.4)
                - wi / 2.0,
                float(plans[j].get("break_half_m") or 0.4)
                - wj / 2.0, 0.4)
            plan = {"symbol": plans[i]["symbol"],
                    "pieces": [mid],
                    "offsets": [None],
                    "width_m": total_w,
                    "as_line": False,
                    "hw": records[i].get("highway"),
                    "corridor_line": False,
                    "break_half_m": total_w / 2.0 + _marg}
            merged_entries[i] = (
                rec, (roads[i][0], mid), plan)
            drop.add(j)
            stats["merged"] += 1
            _c = corr.centroid
            stats["list"].append(
                (records[i].get("name"),
                 round(_c.x), round(_c.y),
                 round(total_w, 1)))
        if corridor_us:
            corr_u = _uu(corridor_us).buffer(1.0)
            for i in range(n):
                if i in drop or i in merged_entries:
                    continue
                if records[i].get("highway") not in (
                        "footway", "cycleway", "path"):
                    continue
                try:
                    g = _LS(roads[i][1])
                    if g.length > 0 and \
                            g.intersection(corr_u).length \
                            >= 0.85 * g.length:
                        drop.add(i)
                        stats["absorbed"] += 1
                except Exception:
                    continue
        if not merged_entries:
            return records, roads, plans, stats
        nr, nw, np_ = [], [], []
        for i in range(n):
            if i in drop:
                continue
            if i in merged_entries:
                _r, _w, _p = merged_entries[i]
                nr.append(_r)
                nw.append(_w)
                np_.append(_p)
            else:
                nr.append(records[i])
                nw.append(roads[i])
                np_.append(plans[i])
        return nr, nw, np_, stats
    except Exception:
        return records, roads, plans, stats


def absorb_roadside_lines(records, roads, plans):
    """路侧步行线吸收（r104）：505 线符号段若 ≥85%
    落在 501 车行带走廊内，它是路幅的人行道/贴边
    碎段——成图口径：街道只画一条带，人行道不另
    画线（QE 成图住宅街与 Cambie 走廊实证；r103
    双幅合并的走廊吸收是其特例，本工序推广到全部
    501 带）。贴带平行线在图上读作路边伴线/碎线，
    是「乱七八糟的黑色细线」来源之一（QE 帧实测：
    505 线 138 段中点距 501 带中线 <7 m、合计约
    6.8 km）。走廊半宽取绘制口径：max(break_half_m,
    成带地面半宽)＋2 m——成带地面宽须复刻 draw 的
    _band_geom（max(标签宽, 规范下限 2.4 m, 车行地
    板宽 _BAND_FLOOR_501×4 m)，地板宽表与
    orienteering_map._BAND_FLOOR_501 同步维护）；
    首版走廊只用 break_half_m 时实测仅吸收 38 段
    351 m 碎段、长人行道（贴绘制带缘外 1–3 m）整
    批漏网。横穿段主体在走廊外、整段保留（路口连
    接照旧）；公园路旁独立步道偏移大于走廊半宽、
    不受影响；桥面段（crossing=bridge）不吸收。
    返回 (records, roads, plans, stats)，三列表
    保持平行。"""
    stats = {"absorbed": 0, "length": 0.0, "list": []}
    # 车行带地板宽（mm@1:4000 → 地面 m = ×4），与
    # orienteering_map._BAND_FLOOR_501 同步。
    _FLOOR_501 = {"motorway": 3.8, "trunk": 3.8,
                  "primary": 3.5, "secondary": 3.0,
                  "tertiary": 2.5, "residential": 2.0,
                  "unclassified": 2.0, "living_street": 1.9,
                  "service": 1.5, "pedestrian": 1.2,
                  "footway": 0.6, "path": 0.6,
                  "cycleway": 0.8, "track": 1.5}
    try:
        from shapely.geometry import LineString as _LS
        from shapely.ops import unary_union as _uu
        n = len(records)
        if n == 0 or len(roads) != n or len(plans) != n:
            return records, roads, plans, stats
        corrs = []
        for i in range(n):
            pl = plans[i]
            if pl.get("symbol") != "501" or pl.get("as_line"):
                continue
            _gw = float(pl.get("width_m") or 3.0)
            _fl = _FLOOR_501.get(pl.get("hw") or "")
            if _fl:
                _gw = max(_gw, _fl * 4.0)
            _gw = max(_gw, 2.4)
            half = max(float(pl.get("break_half_m") or 0.0),
                       _gw / 2.0) + 2.0
            for _pc in pl.get("pieces") or []:
                if len(_pc) >= 2:
                    try:
                        corrs.append(_LS(_pc).buffer(half))
                    except Exception:
                        continue
        if not corrs:
            return records, roads, plans, stats
        corr_u = _uu(corrs)
        drop = set()
        for i in range(n):
            pl = plans[i]
            if pl.get("symbol") != "505" \
                    or not pl.get("as_line"):
                continue
            if records[i].get("crossing") == "bridge":
                continue
            try:
                g = _LS(roads[i][1])
                if g.length > 0 and \
                        g.intersection(corr_u).length \
                        >= 0.85 * g.length:
                    drop.add(i)
                    stats["absorbed"] += 1
                    stats["length"] += g.length
                    if len(stats["list"]) < 40:
                        _c = g.centroid
                        stats["list"].append(
                            (records[i].get("highway"),
                             round(g.length),
                             round(_c.x), round(_c.y)))
            except Exception:
                continue
        if not drop:
            return records, roads, plans, stats
        nr = [records[i] for i in range(n) if i not in drop]
        nw = [roads[i] for i in range(n) if i not in drop]
        np_ = [plans[i] for i in range(n) if i not in drop]
        return nr, nw, np_, stats
    except Exception:
        return records, roads, plans, stats


# 收官撤碎门（2026-11-25 合规批，审计 V-B3）：按符号
# 分层取 ISSprOM 最小面积——410（veg_fight）5 m²、408
# （veg_walk）8 m²、406（veg_slow）16 m²；405（forest）
# 与 407/409 线纹下层（under_*）用条文 405 开口一般层
# 16 m²。旧一刀切 40 m² 会整面撤除 5–40 m² 的合法小
# 面（408/410 尤甚），自本批废止；drop_below 参数只作
# 表外类别的兜底。
_DROP_MIN_BY_KIND = {"veg_fight": 5.0, "veg_walk": 8.0,
                     "veg_slow": 16.0, "forest": 16.0,
                     "under_slow": 16.0, "under_fight": 16.0}

# 405 开口分档（2026-11-25 合规批2，GPT 复查项）：ISSprOM
# 对 405 白色开口的最小面积随包围色分档——一般 16 m²、
# 在 408（veg_walk）或 401（open）内 8 m²、在 410
# （veg_fight）内 5 m²。包围判定取「填洞后足迹覆盖候选
# ≥90%」的面（开口嵌在包围面孔洞内、与包围面本体不重
# 叠，故不用交集判）。under_fight（409 下层）按其深绿
# 语义同 410 档；其余包围（406/水面/铺装等）回一般档。
_OPENING_MIN_TIER = {"veg_fight": 5.0, "under_fight": 5.0,
                     "veg_walk": 8.0, "open": 8.0}


def _filled_footprint(q):
    """面填洞后的足迹（MultiPolygon 逐部取外环）。"""
    try:
        if q.geom_type == "Polygon":
            return Polygon(q.exterior)
        if q.geom_type == "MultiPolygon":
            return unary_union(
                [Polygon(part.exterior) for part in q.geoms])
    except Exception:
        return None
    return None


def _opening_min_for(p, all_faces):
    """405 候选 p 的开口分档最小面积 → (min_area, 包围类)。

    包围 = 填洞足迹覆盖 p 达 90% 的面（取覆盖最大者）；
    无包围回一般档 (16, None)。"""
    best_k, best_cov = None, 0.0
    for k2, q in all_faces:
        if q is p or q is None or q.is_empty:
            continue
        fq = _filled_footprint(q)
        if fq is None or fq.is_empty:
            continue
        try:
            cov = fq.intersection(p).area / p.area \
                if p.area else 0.0
        except Exception:
            continue
        if cov > best_cov:
            best_cov, best_k = cov, k2
    if best_cov >= 0.9 and best_k is not None:
        return _OPENING_MIN_TIER.get(best_k, 16.0), best_k
    return 16.0, None


def refine_veg_finish(faces, path_u=None,
                      merge_below=150.0, merge_gap=6.0,
                      drop_below=40.0,
                      smooth_min_vertices=25):
    """植被收官修饰（2026-11-20 Lijian 定案：「这就
    是你 AI 应该出马的地方」——绿植覆盖画出来必须
    经综合判断修饰：边缘平滑过渡、零碎斑块归成小
    簇、几棵树的量画成一小片，图面美观、不杂乱、
    不零碎。制图员经验同向：最小成图尺寸二值化、
    同类斑块就近归并、边界按手绘曲线收拾）：
    ① 归簇：同类小面（<merge_below m²）与
    merge_gap 内的同类邻面以细颈归并成一簇（颈
    不压路径走廊、不压其它植被面——走廊与镶嵌
    优先于归并；只并同类，裁决/分级边界不动）；
    ② 撤碎：孤立极小面（<drop_below m² 且
    merge_gap 内无任何植被邻居）低于最小成图尺
    度（1:4000 下约 1.5 mm 见方），撤除；
    【T-1 登记，2026-11-20】drop_below=40 是收官
    工序门（只撤「孤立无邻」碎面、带状面豁免），
    不是图面最小面积规则——最小面积分层表见
    CARTOGRAPHY-CHECKLIST「最小面积分表（T-1）」：
    物理下限按比例尺换算、实务下限分场地。本门
    数值（40）介于短距离实务（≈10–18）与森林实
    务（64）之间、经 r94 QE 目视定案，维持待议；
    【2026-11-25 合规批结案】T-1 待议了结：撤碎门改
    按符号分层取条文最小面积（_DROP_MIN_BY_KIND：
    410→5、408→8、406→16 m²），40 m² 一刀切废止；
    【2026-11-25 合规批2】405（forest）改按包围色分
    档（_OPENING_MIN_TIER：嵌 410→5、嵌 408/401→8、
    一般→16，见 _opening_min_for），旧「有植被邻居
    即全留」否决对 forest 停用；
    ③ 圆角收边：其余植被面中顶点密者（外环
    ≥smooth_min_vertices 点，多为栅格/影像来
    源）过一遍温和圆角（_smooth_one_poly 小容
    差、面积校验在内）；顶点稀疏的矢量手绘面不
    触发、原样保留。
    返回 (新列表, {"merged": n, "dropped": n,
    "smoothed": n})。只动植被类面，其余原样。"""
    _veg = ("forest", "veg_slow", "veg_walk",
            "veg_fight", "under_slow", "under_fight")
    stats = {"merged": 0, "dropped": 0, "smoothed": 0}
    work = [[k, p] for k, p in faces
            if k in _veg and p is not None
            and not p.is_empty]
    rest = [(k, p) for k, p in faces if k not in _veg]
    if not work:
        return faces, stats
    try:
        _all_u = unary_union([p for _k, p in work])
    except Exception:
        _all_u = None
    # ①② 归簇与撤碎：按面积升序处理小面（候选全量
    # 扫描——小面数量有限，精确距离判定优先于速度）
    alive = [True] * len(work)
    order = sorted(range(len(work)),
                   key=lambda i: work[i][1].area)
    for i in order:
        k, p = work[i]
        if not alive[i] or p.area >= merge_below:
            continue
        best, best_d = None, None
        any_veg_near = False
        for j, (k2, p2) in enumerate(work):
            if j == i or not alive[j]:
                continue
            try:
                d = p.distance(p2)
            except Exception:
                continue
            if d <= merge_gap:
                any_veg_near = True
                if k2 == k and (best is None or d < best_d
                                or (d == best_d
                                    and p2.area
                                    > work[best][1].area)):
                    best, best_d = j, d
        if best is None:
            if k == "forest":
                # 405 开口按包围色分档（合规批2）：嵌
                # 在 410/408/401 内的开口用 5/8/8 m²
                # 档，一般 16 m²；不再用「有植被邻居
                # 即全留」的旧否决（亚档开口会被无限
                # 期保留），也不再把 401 包围的开口按
                # 16 m² 误撤。隔离带形豁免维持。
                _omin, _surr = _opening_min_for(p, faces)
                if p.area < _omin and not median_shape(p):
                    alive[i] = False
                    stats["dropped"] += 1
                    _dbk = stats.setdefault(
                        "dropped_by_kind", {})
                    _dbk[k] = _dbk.get(k, 0) + 1
                    stats["dropped_area"] = \
                        stats.get("dropped_area", 0.0) + p.area
                    _ot = stats.setdefault(
                        "dropped_opening_by_tier", {})
                    _okey = f"{_omin:.0f}/{_surr or 'general'}"
                    _ot[_okey] = _ot.get(_okey, 0) + 1
                continue
            if p.area < _DROP_MIN_BY_KIND.get(k, drop_below) \
                    and not any_veg_near \
                    and not median_shape(p):
                # 隔离带形（长条种植）不按尺寸忽略
                # （2026-11-20 定案），其余孤立极小
                # 面才撤。
                alive[i] = False
                stats["dropped"] += 1
                _dbk = stats.setdefault("dropped_by_kind", {})
                _dbk[k] = _dbk.get(k, 0) + 1
                stats["dropped_area"] = \
                    stats.get("dropped_area", 0.0) + p.area
            continue
        k2, p2 = work[best]
        try:
            g = merge_gap / 2.0 + 0.5
            merged = p.buffer(g).union(p2.buffer(g)) \
                .buffer(-g)
            parts = _polygonal_parts(merged)
            if not parts:
                continue
            merged = max(parts, key=lambda q: q.area)
            if merged.area > 1.5 * (p.area + p2.area):
                continue
            bridge = merged.difference(p).difference(p2)
            if path_u is not None and not bridge.is_empty \
                    and bridge.intersection(path_u).area \
                    > 1.0:
                continue
            if _all_u is not None and not bridge.is_empty \
                    and bridge.intersection(_all_u).area \
                    > 1.0:
                continue
            if not merged.is_valid or merged.is_empty:
                continue
        except Exception:
            continue
        work[best][1] = merged
        alive[i] = False
        stats["merged"] += 1
    out_veg = []
    for (k, p), a in zip(work, alive):
        if a:
            out_veg.append((k, p))
    # ①.5 隔离带加宽（经验册 V8②：可逾越窄绿带宽
    # 度不足最小面宽时夸大到最小色块独立成面，不
    # 按原宽画）：隔离带形且宽 <2 m 者对称加宽到
    # 2 m，加宽部分不得压路径走廊（path_u 扣减）。
    _n_wide = 0
    _wide_out = []
    for k, p in out_veg:
        try:
            if median_shape(p):
                _cs = list(
                    p.minimum_rotated_rectangle
                    .exterior.coords)
                _ss = []
                for _a, _b in zip(_cs, _cs[1:]):
                    _ss.append((( _b[0] - _a[0]) ** 2
                                + (_b[1] - _a[1]) ** 2)
                               ** 0.5)
                _ss = [s for s in _ss if s > 0.01]
                if len(_ss) >= 2:
                    _wid = p.area / max(_ss)
                    if _wid < 2.0:
                        _g = p.buffer((2.0 - _wid) / 2.0)
                        if path_u is not None:
                            _g = _g.difference(path_u)
                        _ps = _polygonal_parts(_g)
                        if _ps:
                            _g = max(_ps,
                                     key=lambda q: q.area)
                            if _g.area >= p.area:
                                _wide_out.append((k, _g))
                                _n_wide += 1
                                continue
        except Exception:
            pass
        _wide_out.append((k, p))
    out_veg = _wide_out
    stats["widened"] = _n_wide
    # ③ 圆角收边（顶点密的面）
    fin = []
    for k, p in out_veg:
        try:
            parts = _polygonal_parts(p)
            new_parts = []
            ch = False
            for q in parts:
                if len(list(q.exterior.coords)) \
                        >= smooth_min_vertices:
                    s = _smooth_one_poly(q, 0.8, 1.6,
                                         area_tol=0.04,
                                         rounds=2)
                    if s is not None and not s.is_empty:
                        new_parts.append(s)
                        if s is not q:
                            ch = True
                        continue
                new_parts.append(q)
            if new_parts:
                for _np in new_parts:
                    fin.append((k, _np))
                if ch:
                    stats["smoothed"] += 1
                continue
        except Exception:
            pass
        fin.append((k, p))
    return rest + fin, stats


def absorb_enclosed_patches(faces, paved_u=None, env_u=None,
                            max_area=200.0, share_min=0.90,
                            ctx_dist=40.0, win_r=12.0,
                            maj_min=0.65, fabric_min=0.50):
    """景观带碎花吸收（r99，Lijian 2026-11-20 三度点名
    餐厅门口绿植带杂乱）。两条通道，均为「定性在先」
    的终局几何版：床带的身份先于内部碎片的判读信号。
    通道一（内嵌吸收）：小面被单一其他植被/景观类几
    乎完全包围（边界共享 ≥share_min）时并入包围类。
    护栏：面积 <max_area、栅格规则形（直角顶点占比
    ≥0.18，与自然化平滑同门）、质心距铺装 ≤ctx_dist。
    通道二（床尺度多数决，r99 诊断轮实测后立）：餐厅
    门口的碎花不是嵌套结构，而是床带尺度的相邻镶嵌
    ——绿级面/黄面/无面空隙并排成棋盘（实测 23 个候
    选与单一类的边界共享多为 0.00–0.36，且自然化平
    滑已把直角签名磨掉、通道一无从触发）。口径：小
    面落在建成综合体包络（铺装∪建筑外扩 30 m，与
    r98 定性层语境通道同源）内，且其 win_r 邻域内植
    被/景观织物覆盖 ≥fabric_min（织物内部、非边缘
    面）、单一其他类占织物 ≥maj_min、且与该类实际
    相邻（边界共享 >0.05）时，并入该主导类。
    两通道共同护栏：包围/主导类不含 forest——白面作
    主导方时，被围/被盖的正是要保护的林内空地等自
    然镶嵌；候选限植被/景观类、面积 <max_area。
    返回 (faces, stats)。"""
    from shapely.ops import unary_union as _uu
    PATCH = {"forest", "park", "open", "veg_slow", "veg_walk",
             "veg_fight", "under_slow", "under_fight",
             "garden", "island", "flowerbed"}
    SURROUND = {"park", "open", "island", "garden",
                "flowerbed", "veg_slow", "veg_walk",
                "veg_fight", "under_slow", "under_fight"}
    stats = {"absorbed": 0, "area": 0.0, "pairs": {},
             "absorbed2": 0, "pairs2": {}}
    if paved_u is None or paved_u.is_empty:
        return faces, stats

    def _kind_unions(fs):
        ku = {}
        for k in SURROUND:
            _ps = []
            for _kk, _p in fs:
                if _kk == k:
                    _ps.extend(_polygonal_parts(_p))
            if _ps:
                try:
                    ku[k] = _uu(_ps)
                except Exception:
                    pass
        return ku

    def _merge_into(out, q, k_patch, best_k):
        """把斑块部件 q 并入相邻的 best_k 面；成功返回
        新的 out，失败（无相邻面/斑块不在册）返回 None。"""
        patch_j = None
        for j, (k2, p2) in enumerate(out):
            if k2 == k_patch and any(
                    r.equals(q) for r in _polygonal_parts(p2)):
                patch_j = j
                break
        if patch_j is None:
            return None
        merged = q
        hit_idx = []
        for j, (k2, p2) in enumerate(out):
            if k2 != best_k:
                continue
            try:
                if p2.distance(q) < 0.05:
                    hit_idx.append(j)
            except Exception:
                continue
        if not hit_idx:
            return None
        for j in hit_idx:
            try:
                merged = merged.union(out[j][1])
            except Exception:
                pass
        merged_parts = _polygonal_parts(merged)
        if not merged_parts:
            return None
        new_out = []
        for j, (k2, p2) in enumerate(out):
            if j in hit_idx:
                continue
            if j == patch_j:
                for r in _polygonal_parts(p2):
                    if not r.equals(q):
                        new_out.append((k2, r))
                continue
            new_out.append((k2, p2))
        for mp in merged_parts:
            new_out.append((best_k, mp))
        return new_out

    out = list(faces)
    diag = []
    # ---------- 通道一：内嵌吸收 ----------
    kind_u = _kind_unions(out)
    if kind_u:
        cand = [(k, p) for k, p in faces
                if k in PATCH and p.area < max_area]
        for k, p in cand:
            for q in _polygonal_parts(p):
                if q.area >= max_area:
                    continue
                _ra = _right_angle_share(q)
                try:
                    _pd = q.centroid.distance(paved_u)
                except Exception:
                    _pd = 1e9
                per = q.length
                best_k, best_share = None, 0.0
                if per > 0:
                    for kk, ku in kind_u.items():
                        if kk == k:
                            continue
                        try:
                            sh = q.boundary.intersection(
                                ku.boundary).length / per
                        except Exception:
                            continue
                        if sh > best_share:
                            best_k, best_share = kk, sh
                _verdict = "absorb"
                if _ra < 0.18:
                    _verdict = "not-regular"
                elif _pd > ctx_dist:
                    _verdict = "far-from-paved"
                elif best_k is None or best_share < share_min:
                    _verdict = "not-surrounded"
                diag.append({
                    "ch": 1, "k": k, "a": round(q.area, 1),
                    "c": [round(q.centroid.x, 1),
                          round(q.centroid.y, 1)],
                    "ra": round(_ra, 2), "pd": round(_pd, 1),
                    "bk": best_k, "bs": round(best_share, 2),
                    "v": _verdict})
                if _verdict != "absorb":
                    continue
                new_out = _merge_into(out, q, k, best_k)
                if new_out is None:
                    continue
                out = new_out
                stats["absorbed"] += 1
                stats["area"] += q.area
                _pk = f"{k}->{best_k}"
                stats["pairs"][_pk] = \
                    stats["pairs"].get(_pk, 0) + 1
    # ---------- 通道二：床尺度多数决 ----------
    if env_u is not None and not env_u.is_empty:
        kind_u = _kind_unions(out)
        fabric_u = None
        try:
            _fab = []
            for _kk, _p in out:
                if _kk in PATCH or _kk in SURROUND:
                    _fab.extend(_polygonal_parts(_p))
            if _fab:
                fabric_u = _uu(_fab)
        except Exception:
            fabric_u = None
        if kind_u and fabric_u is not None:
            cand = [(k, p) for k, p in list(out)
                    if k in PATCH and p.area < max_area]
            for k, p in cand:
                for q in _polygonal_parts(p):
                    if q.area >= max_area:
                        continue
                    try:
                        if not env_u.covers(q.centroid):
                            continue
                        W = q.buffer(win_r)
                        fab = W.intersection(fabric_u).area
                        if fab < fabric_min * W.area:
                            continue
                        best_k, best_cov = None, 0.0
                        for kk, ku in kind_u.items():
                            if kk == k:
                                continue
                            cov = W.intersection(ku).area
                            if cov > best_cov:
                                best_k, best_cov = kk, cov
                        if best_k is None \
                                or best_cov < maj_min * fab:
                            diag.append({
                                "ch": 2, "k": k,
                                "a": round(q.area, 1),
                                "c": [round(q.centroid.x, 1),
                                      round(q.centroid.y, 1)],
                                "bk": best_k,
                                "bs": round(best_cov
                                            / max(fab, 1e-9), 2),
                                "v": "no-majority"})
                            continue
                        per = q.length
                        _touch = 0.0
                        if per > 0:
                            try:
                                _touch = q.boundary.intersection(
                                    kind_u[best_k].boundary
                                ).length / per
                            except Exception:
                                _touch = 0.0
                        if _touch <= 0.05:
                            diag.append({
                                "ch": 2, "k": k,
                                "a": round(q.area, 1),
                                "c": [round(q.centroid.x, 1),
                                      round(q.centroid.y, 1)],
                                "bk": best_k,
                                "bs": round(best_cov
                                            / max(fab, 1e-9), 2),
                                "v": "majority-not-adjacent"})
                            continue
                    except Exception:
                        continue
                    new_out = _merge_into(out, q, k, best_k)
                    if new_out is None:
                        continue
                    out = new_out
                    stats["absorbed2"] += 1
                    stats["area"] += q.area
                    _pk = f"{k}->{best_k}"
                    stats["pairs2"][_pk] = \
                        stats["pairs2"].get(_pk, 0) + 1
                    diag.append({
                        "ch": 2, "k": k, "a": round(q.area, 1),
                        "c": [round(q.centroid.x, 1),
                              round(q.centroid.y, 1)],
                        "bk": best_k,
                        "bs": round(best_cov / max(fab, 1e-9), 2),
                        "v": "absorb"})
    stats["diag"] = diag
    return out, stats


def absorb_tiny_open_fragments(faces, tiny_below=150.0, share_min=0.70,
                               drop_below=12.5):
    """黄三角残片吸收（v6.63，KEW 诊断钉死，终局收尾一环）：
    开敞地（401）残片的两种去向。

    机理（KEW 诊断钉死）：organise 的 OSM open 四边形（全是
    矩形，如 landuse=grass 181×14 m）被正射身份覆盖差分切割
    后的残片（实测 142.5/76.2/51.5 m²，角锐边直）；判级链不产
    401（台账 lawn401 0），backfill 与身份层草坪碎片两假说已
    排除。残片不是真草坪，是切割伪差。收官修饰（refine）只动
    植被面、absorb_enclosed_patches 只管建成包络内碎花，
    两者都够不着坡面/沼泽的黄三角。
    去向（同工序、同一套门值，不单列“三角”规则）：
    ① 贴边残片：外 3 m 光环内单一植被类覆盖 ≥share_min，
    归入该植被类（惯性判断——小片取周边条件）；
    ② 孤立小残片：无植被类达 share_min 且面积 <drop_below
    （401 符号最小面积，约 12.5 m² @1:5000），撤除（不留
    亚最小面）。
    护栏：只动 kind=open 且面积 <tiny_below 的面；包围方
    须为植被类（forest/veg_slow/veg_walk/veg_fight/under_*），
    且碎片外 3 m 光环内该类覆盖 ≥share_min；多类包围、
    框缘碎片、铺装/水面旁碎片一律不动（不猜）。
    返回 (新列表, {"absorbed": n, "dropped": n, "area": m2,
    "dropped_area": m2, "pairs": {...}})。
    只动 open 碎片与被并入的植被面，其余原样。"""
    _veg = ("forest", "veg_slow", "veg_walk", "veg_fight",
            "under_slow", "under_fight")
    stats = {"absorbed": 0, "dropped": 0, "area": 0.0,
             "dropped_area": 0.0, "pairs": {}}
    if not faces:
        return list(faces), stats
    # 植被类并集（按类，用于光环覆盖判定）
    _ku = {}
    try:
        for _k in _veg:
            _ps = []
            for _kk, _p in faces:
                if _kk == _k and _p is not None \
                        and not _p.is_empty:
                    _ps.extend(_polygonal_parts(_p))
            if _ps:
                _ku[_k] = unary_union(_ps)
    except Exception:
        pass
    if not _ku:
        return list(faces), stats
    out = list(faces)
    # 按面积升序处理小 open 面（先小后大）
    _cands = sorted(
        [i for i, (k, p) in enumerate(out)
         if k == "open" and p is not None and not p.is_empty
         and p.area < tiny_below],
        key=lambda i: out[i][1].area)
    _removed = set()
    for _i in _cands:
        if _i in _removed:
            continue
        _k, _p = out[_i]
        # 碎片外 3 m 光环（buffer − 本体）= 直接周边；光环
        # 内单一植被类覆盖 ≥share_min 即判包围（与面是镶嵌
        # 还是套叠无关——光环只看周边，不看本体）。
        try:
            _halo = _p.buffer(3.0).difference(_p)
            if _halo is None or _halo.is_empty:
                continue
            _halo_a = _halo.area
            if _halo_a <= 0:
                continue
        except Exception:
            continue
        _best_k, _best_share = None, 0.0
        for _vk, _vu in _ku.items():
            try:
                _cov = _halo.intersection(_vu).area
            except Exception:
                _cov = 0.0
            _share = _cov / _halo_a
            if _share > _best_share:
                _best_k, _best_share = _vk, _share
        if _best_k is None or _best_share < share_min:
            # ② 孤立小残片：面积 <drop_below 即撤除（401 符号
            # 最小面积，约 12.5 m² @1:5000，不留亚最小面）
            if _p.area < drop_below:
                _removed.add(_i)
                stats["dropped"] += 1
                stats["dropped_area"] += _p.area
            continue
        # 并入该类：找相邻的该类面（距离 <0.05），逐个并入；
        # 若无单面可并（并集有交但无单面相邻），只改 kind
        # （同色相邻、边界不可见），不强行几何合并。
        _merged = False
        _new_geom = _p
        _hit = []
        for _j, (_k2, _p2) in enumerate(out):
            if _j in _removed or _k2 != _best_k:
                continue
            try:
                if _p2.distance(_p) < 0.05:
                    _hit.append(_j)
            except Exception:
                continue
        if _hit:
            try:
                for _j in _hit:
                    _new_geom = _new_geom.union(out[_j][1])
                _first = _hit[0]
                out[_first] = (_best_k, _new_geom)
                for _j in _hit[1:]:
                    _removed.add(_j)
                _removed.add(_i)
                _merged = True
            except Exception:
                _merged = False
        if not _merged:
            out[_i] = (_best_k, _p)
        # 更新该类并集（后续碎片的共享判定含本次吸收）
        try:
            _ku[_best_k] = unary_union([_ku[_best_k], _p])
        except Exception:
            pass
        stats["absorbed"] += 1
        stats["area"] += _p.area
        _pk = f"open->{_best_k}"
        stats["pairs"][_pk] = stats["pairs"].get(_pk, 0) + 1
    if _removed:
        out = [(k, p) for _i, (k, p) in enumerate(out)
               if _i not in _removed]
    return out, stats


def final_finish(areas, canopy_draw, path_u=None, scale=5000,
                 merge_below=150.0, merge_gap=6.0,
                 drop_below=40.0):
    """终局收尾（v6.63，KEW 诊断钉死）：收尾统一成一道终局
    工序，放在绘图之前、全部产面步骤之后（判级链、backfill、
    clip 救援、campus 过滤之后），一次过处理 areas 与
    canopy_draw 两张表。

    根因（KEW 诊断钉死）：收尾工序排在产面工序之前，碎面
    生出来之后再也没有收尾工序管它们——正射身份覆盖落
    739 面、判级链落 3230 面（forest 282、veg_slow 768、
    veg_walk 630、veg_fight 1183 条，条目数＝部件数）、
    canopy_draw 的 veg_walk 由 179 条涨到 803 条，全都绕
    过 refine（refine 只接 areas、且跑在判级链之前）；可见
    的 408 绿主要来自 canopy_draw（P5 时 804,141 m²，areas
    的 veg_walk 仅 29,750 m²），而 refine 不接 canopy_draw。
    终局收尾一次过：
    ① refine 归簇/撤碎（areas＋canopy_draw 同门值）；
    ② 边界平滑（smooth_raster_veg_faces，areas＋canopy_draw）；
    ③ 黄三角残片吸收（absorb_tiny_open_fragments，areas：
    贴边残片归入邻植被，孤立小残片按 401 最小面积撤除，
    401 最小面积由 scale 换算，0.5 mm² 纸面 × scale²）。
    同一套门值（归簇 merge_below/merge_gap、撤碎按符号分层
    410→5、408→8、406→16，见 refine 内 _DROP_MIN_BY_KIND），
    不按地点分叉。任一子步失败只跳过该子步、不中断生成。
    返回 (areas, canopy_draw, stats)。stats 按子步分列
    （refine_areas/refine_canopy/smooth_areas/smooth_canopy/
    absorb），供日志与验收对照。"""
    stats = {"refine_areas": {}, "refine_canopy": {},
             "smooth_areas": {}, "smooth_canopy": {},
             "absorb": {}}
    # ① refine 归簇/撤碎：areas 与 canopy_draw 同门值
    try:
        areas, _st = refine_veg_finish(
            areas, path_u, merge_below=merge_below,
            merge_gap=merge_gap, drop_below=drop_below)
        stats["refine_areas"] = _st
    except Exception as _e:
        stats["refine_areas"] = {"error": str(_e)}
    try:
        canopy_draw, _st = refine_veg_finish(
            canopy_draw, path_u, merge_below=merge_below,
            merge_gap=merge_gap, drop_below=drop_below)
        stats["refine_canopy"] = _st
    except Exception as _e:
        stats["refine_canopy"] = {"error": str(_e)}
    # ② 边界平滑：areas 与 canopy_draw
    try:
        areas, _st = smooth_raster_veg_faces(areas)
        stats["smooth_areas"] = _st
    except Exception as _e:
        stats["smooth_areas"] = {"error": str(_e)}
    try:
        canopy_draw, _st = smooth_raster_veg_faces(canopy_draw)
        stats["smooth_canopy"] = _st
    except Exception as _e:
        stats["smooth_canopy"] = {"error": str(_e)}
    # ③ 黄三角残片吸收（areas）：401 最小面积由 scale 换算
    try:
        _open_drop = 0.5 * (float(scale) / 1000.0) ** 2
        areas, _st = absorb_tiny_open_fragments(
            areas, tiny_below=merge_below, drop_below=_open_drop)
        stats["absorb"] = _st
    except Exception as _e:
        stats["absorb"] = {"error": str(_e)}
    return areas, canopy_draw, stats


def unify_paved_systems(faces, touch_tol=0.5, clean_r=1.0,
                        area_tol=0.02, min_part=20.0,
                        small_sys=200.0):
    """终局铺装系统并集（r99，Lijian 2026-11-20 三度点
    名「道路融合平面还没好」）：融合/吸收各工序此前只
    并填充、且逐面判定——相接的铺装面在图上仍各自成
    面、路带压面成线。此工序落在最终几何上：全部铺
    装面（kind == "paved"：501 平面＋已融合路带＋停车
    场面＋平台面）按连通系统（间距 ≤touch_tol 视为相
    接）做真几何并集，并集面即落图面；轮廓做开闭运
    算清理（半径 clean_r：先开去 <2 m 舌片、后闭填
    <2 m 凹口），单系统面积漂移 >area_tol 回退原始
    并集并计数；小系统（<small_sys）不清理、整保。
    返回 (faces, union_geom, stats)；union_geom 为清
    理后全部系统的并集，供道路裁线与内部线删除。"""
    from shapely.ops import unary_union as _uu
    stats = {"systems": 0, "faces_in": 0, "faces_out": 0,
             "cleaned": 0, "fallback": 0, "sliver_area": 0.0}
    paved_parts = []
    rest = []
    for k, p in faces:
        if k == "paved":
            stats["faces_in"] += 1
            paved_parts.extend(_polygonal_parts(p))
        else:
            rest.append((k, p))
    if not paved_parts:
        return faces, None, stats
    # 连通分组（union-find，间距 ≤ touch_tol 相接）
    n = len(paved_parts)
    parent = list(range(n))

    def _find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    try:
        from shapely import STRtree as _STRt
        _tree = _STRt([p.buffer(touch_tol) for p in paved_parts])
        for i, p in enumerate(paved_parts):
            for j in _tree.query(p.buffer(touch_tol)):
                j = int(j)
                if j > i:
                    ri, rj = _find(i), _find(j)
                    if ri != rj:
                        parent[ri] = rj
    except Exception:
        for i in range(n):
            for j in range(i + 1, n):
                if paved_parts[i].distance(
                        paved_parts[j]) <= touch_tol:
                    ri, rj = _find(i), _find(j)
                    if ri != rj:
                        parent[ri] = rj
    groups = {}
    for i in range(n):
        groups.setdefault(_find(i), []).append(paved_parts[i])
    new_paved = []
    for _root, parts in groups.items():
        try:
            u = _uu(parts)
        except Exception:
            u = parts[0]
            for _p in parts[1:]:
                try:
                    u = u.union(_p)
                except Exception:
                    pass
        stats["systems"] += 1
        cleaned = u
        if u.area >= small_sys:
            # r103（乙组 9）：大系统（≥20,000 m²）清理
            # 半径放宽到 1.4 m，护栏改「面积漂移 ≤3%
            # 且 Hausdorff 位移 ≤3.5 m」双门——依据：
            # 广场南缘成图为平滑弧线，r99 的 2% 平门
            # 使清理整轮回退、南缘波浪原样保留（同窗
            # 对照 cmp-R103-PLAZAS 在案）；位移门保证
            # 放宽只吃波浪、不动真边界。
            _cr = clean_r
            _tol = area_tol
            if u.area >= 20000.0:
                _cr = 1.4
                _tol = 0.03
            try:
                c = u.buffer(-_cr)
                if c is not None and not c.is_empty:
                    c = c.buffer(2 * _cr).buffer(-_cr)
                    _ok = c is not None and not c.is_empty \
                        and c.is_valid \
                        and abs(c.area - u.area) \
                        <= _tol * u.area
                    if _ok and _cr > clean_r:
                        try:
                            _ok = c.hausdorff_distance(u) \
                                <= 3.5
                        except Exception:
                            _ok = False
                    if _ok:
                        cleaned = c
                        stats["cleaned"] += 1
                    else:
                        stats["fallback"] += 1
                else:
                    stats["fallback"] += 1
            except Exception:
                stats["fallback"] += 1
        parts_out = _polygonal_parts(cleaned)
        if u.area >= small_sys:
            big = [q for q in parts_out if q.area >= min_part]
            if big:
                stats["sliver_area"] += sum(
                    q.area for q in parts_out if q.area < min_part)
                parts_out = big
            elif parts_out:
                parts_out = [max(parts_out,
                                 key=lambda q: q.area)]
        for q in parts_out:
            new_paved.append(("paved", q))
            stats["faces_out"] += 1
    union_geom = None
    try:
        union_geom = _uu([p for _k, p in new_paved])
    except Exception:
        union_geom = None
    # 新铺装面插回首个铺装面的原位置，保持大致次序
    out = []
    inserted = False
    for k, p in faces:
        if k == "paved":
            if not inserted:
                out.extend(new_paved)
                inserted = True
            continue
        out.append((k, p))
    if not inserted:
        out = rest + new_paved
    return out, union_geom, stats


def clip_road_plans(plans, union_u, stub_m=2.0, min_len=1.5,
                    protect_lines=None):
    """道路绘制计划按铺装系统并集裁线（r99）：绘制几
    何的真相在 road_plans 的 pieces 里——吸收工序删的
    是 roads 记录，被豁免留下的带符号路（缘边豁免/通
    路豁免）整段在平面内时，绘制段对「全在面内」的
    piece 没有处理分支、整带连套边压在平面上（圆盘
    环路/西进口/南下行路读作独立道路的根因）。此工
    序对最终并集裁 pieces：整段在并集内者删除；穿界
    者只保留界外段，并在切口沿原线向界内延伸
    stub_m 米短桩——绘制段既有接缝处理（_split_
    plane）会把短桩以平面色齐平填充、套边在界线收
    住。offsets 按来源 piece 继承，保持与 pieces 平
    行。返回 stats。"""
    from shapely.geometry import LineString as _LS
    stats = {"touched": 0, "dropped": 0, "kept_parts": 0}
    if union_u is None or union_u.is_empty:
        return stats
    try:
        eroded = union_u.buffer(-stub_m)
        if eroded is None or eroded.is_empty:
            eroded = union_u
    except Exception:
        eroded = union_u

    def _line_parts(g):
        if g is None or g.is_empty:
            return []
        if g.geom_type == "LineString":
            return [g] if len(g.coords) >= 2 else []
        return [q for q in g.geoms
                if q.geom_type == "LineString"
                and len(q.coords) >= 2]

    for plan in plans:
        # 台阶 532 豁免（engine-landing 第七轮，GPT 裁定
        # 28 落地）：台阶是平台间级差的连接本体，其
        # pieces 位于铺装并集内正是常态（广场/停车场
        # 边缘台阶）——按带符号路的裁剪口径整段删除
        # 后，级差在图上消失（圆顶北台阶组 574/576/
        # 579 记录在、计划被裁空实测）。台阶不走平面
        # 裁剪。
        if plan.get("symbol") == "532":
            continue
        pieces = plan.get("pieces") or []
        # 独立路廊保护（engine-landing 第七轮 A 项补修，
        # Lijian 2026-11-27 正射裁定）：命中保护线
        # （西线/东线）的 piece 整段保留——路廊的带身
        # 位于铺装并集内是其常态（停车场外围车道/广
        # 场旁车行道），按面内裁剪整段删除后路廊只剩
        # 平面色（r7run1 实测两线剖面廊成立采样仅
        # 2/135、4/133）。
        if protect_lines:
            _prot = False
            for _pc0 in pieces:
                if len(_pc0) < 2:
                    continue
                _pl0 = _LS([tuple(c) for c in _pc0])
                if not _pl0.length:
                    continue
                _nn = max(2, int(_pl0.length / 2) + 1)
                for _cl0 in protect_lines:
                    _hh0 = 0
                    for _ii0 in range(_nn):
                        _pp0 = _pl0.interpolate(
                            _pl0.length * _ii0 / (_nn - 1))
                        if _pp0.distance(_cl0) <= 2.5:
                            _hh0 += 1
                    if _hh0 / _nn >= 0.8:
                        _prot = True
                        break
                if _prot:
                    break
            if _prot:
                continue
        if not pieces:
            continue
        offs = plan.get("offsets")
        new_pieces, new_offs = [], []
        changed = False
        for idx, pc in enumerate(pieces):
            off = offs[idx] if offs and idx < len(offs) else 0.0
            if len(pc) < 2:
                new_pieces.append(pc)
                new_offs.append(off)
                continue
            try:
                L = _LS([tuple(c) for c in pc])
                if not L.intersects(union_u):
                    new_pieces.append(pc)
                    new_offs.append(off)
                    continue
                changed = True
                stats["touched"] += 1
                kept = []
                for part in _line_parts(L.difference(eroded)):
                    try:
                        out_len = part.difference(
                            union_u).length
                    except Exception:
                        out_len = part.length
                    if out_len >= min_len:
                        kept.append(part)
                # 被裁几何留档（第九轮 P0-1 救援工序的
                # 输入）：裁剪时点的覆盖集不含判级链/正
                # 射身份面（其落图在本工序之后），位于
                # 基底铺装面（山顶大面/街区面）之上的贯
                # 通路 piece 会在此被整段删除、终图被后
                # 落的植被面压盖（R3/R4/R5 实测）。删去
                # 部分逐段记入 plan["_clip_removed"]，
                # 主流程在全部面终局后按终局覆盖复核、
                # 可见面非铺装者恢复（见 orienteering_
                # map 主流程「裁线救援」）。
                try:
                    _kept_u = unary_union(kept) if kept \
                        else None
                    _rem = L if _kept_u is None else \
                        L.difference(_kept_u)
                    for _rp in _line_parts(_rem):
                        if _rp.length >= min_len:
                            plan.setdefault(
                                "_clip_removed", []).append(
                                ([tuple(c) for c in
                                  _rp.coords], off))
                            stats["removed_m"] = stats.get(
                                "removed_m", 0.0) + _rp.length
                except Exception:
                    pass
                if not kept:
                    stats["dropped"] += 1
                    continue
                for part in kept:
                    new_pieces.append(
                        [tuple(c) for c in part.coords])
                    new_offs.append(off)
                    stats["kept_parts"] += 1
            except Exception:
                new_pieces.append(pc)
                new_offs.append(off)
        if changed:
            plan["pieces"] = new_pieces
            if offs is not None:
                plan["offsets"] = new_offs
    return stats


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
             "hint_ignition": 0,
             "ignition": 0, "ignition_rate": 0.0,
             "context_counts": {"公园": 0, "城市": 0, "郊野": 0},
             "context_defaulted": 0, "cap_applied": 0}
    # 修复流 E1 开关（见候选组装处）：文献先验定级路径
    _VEGDB_GRADE_ON = os.environ.get(
        "ORIMAP_VEGDB_GRADE", "0") != "0"
    # ---- 语境并集（逐面分区用；areas 实际 kind 名）----
    _BUILT_KINDS = {"residential", "commercial", "retail",
                    "industrial", "paved", "education",
                    "institutional"} | set(_ks.CAMPUS_CONTAINER_KINDS)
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
        # v6.58 甲2：植被库缺失不得静默——先验整段失效须
        # 大声公告（与床体瓦片缺陷同型：随包数据缺失静默
        # 降级）；行为不变（全部转实勘待核），仅补明示。
        print("  ⚠ 综合：植被库 vegetation.db 不可用——植被"
              "先验整段未落，全部林分转实勘待核（数据缺失，"
              "非无先验）")
        stats["db_available"] = False
        stats["db_missing"] = True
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
                          "sand") + _ks.CAMPUS_CONTAINER_KINDS]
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
        # 修复流 E1（2026-11-30，Lijian 09:09 裁定）：
        # vegetation.db 文献先验（grade_priors，生态文献
        # 汇编）降为候选提示——DB 候选（db=True）不再进入定
        # 级决策集（sel/takeover/_asserts/点火计数），只记
        # 入 r["db"] 候选与实勘预判；代码内先验（地形部位/
        # 公园语境，数据源为自家 HRDEM 与结构指标）不在
        # E1 范围、照常参与。ORIMAP_VEGDB_GRADE=1 仅供对
        # 照渲染复现旧口径。
        _hint_db = [cd for cd in cands if cd.get("db")]
        if _hint_db and not _VEGDB_GRADE_ON:
            cands = [cd for cd in cands if not cd.get("db")]
            stats["hint_ignition"] += 1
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
        _hint_sel = None
        if sel is None and _hint_db and not _VEGDB_GRADE_ON:
            _hint_sel = min(
                _hint_db,
                key=lambda cd: _grade_steps_apart(
                    code, cd["lo"], cd["hi"]))
        r["db"] = {
            "grade_min": sel["lo"] if sel else (
                _hint_sel["lo"] if _hint_sel else None),
            "grade_max": sel["hi"] if sel else (
                _hint_sel["hi"] if _hint_sel else None),
            "confidence": sel["conf"] if sel else (
                _hint_sel["conf"] if _hint_sel else "none"),
            "evidence_chain": _chains + ([
                "文献先验候选（修复流 E1：不参与定级）："
                + "；".join(_hint_sel["chain"])]
                if _hint_sel else []),
            "survey_doubt": True,
            "doubt_reason": ("" if sel else (
                "文献先验候选仅作提示（修复流 E1）"
                if _hint_sel else
                "no prior or chain matched")),
        }
        if _hint_sel is not None:
            r["prior_hint"] = True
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
            + f"，图面定级 {final}"
            + (f"；文献先验候选 {_hint_sel['lo']}–"
               f"{_hint_sel['hi']}（修复流 E1：候选提示，"
               "不参与定级）" if _hint_sel else ""))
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


def hard_surface_veg_cut(faces, hard_u, min_cut=25.0,
                         min_part=5.0):
    """r114-A 硬面优先切割：植被判级面不得压盖已观测硬表面。

    依据：模型库总纲「保护关系」＋C-05——观测几何（OSM 铺装/
    水面/建筑）优先于推断几何（LiDAR/冠层证据判级面）。圆顶东
    侧实证：2,515 m² veg_fight 面压盖山顶广场铺装面与水池北岸，
    把圆顶→水池的直达追迹封口（r114-A 诊断）。只切深侵入：
    单面交叠 ≥min_cut m² 才动（边缘擦碰属配准噪声级、保留）；
    切后 <min_part 的残片丢弃（硬面上的碎屑）。作用域限判级
    植被类；身份面（garden/flowerbed）走身份轨自有通道、不在此
    切（C-03 的床间通道由床几何本身处理）。返回 (faces, stats)。
    """
    VEGK = {"forest", "veg_slow", "veg_walk", "veg_fight",
            "under_slow", "under_fight"}
    stats = {"cut_faces": 0, "cut_area": 0.0, "gone": 0,
             "list": []}
    if hard_u is None or getattr(hard_u, "is_empty", True):
        return faces, stats
    out = []
    for k, p in faces:
        if k not in VEGK or p is None or p.is_empty:
            out.append((k, p))
            continue
        try:
            inter = p.intersection(hard_u)
            ia = float(inter.area) if inter is not None else 0.0
        except Exception:
            out.append((k, p))
            continue
        if ia < min_cut:
            out.append((k, p))
            continue
        try:
            rest = p.difference(hard_u)
        except Exception:
            out.append((k, p))
            continue
        stats["cut_faces"] += 1
        stats["cut_area"] += ia
        c = p.centroid
        stats["list"].append((round(c.x), round(c.y), k,
                              round(float(p.area)),
                              round(ia)))
        parts = [q for q in _polygonal_parts(rest)
                 if q.area >= min_part]
        if not parts:
            stats["gone"] += 1
            continue
        for q in parts:
            out.append((k, q))
    return out, stats


def belt_fringe_absorb(faces, belt_u, max_area=400.0,
                       hug_share=0.40, hug_dist=8.0):
    """带缘林片并入带体（r114-B，条纹三段诊断定点）：整带
    认定（unify_green_belts）落图后，带域南缘外侧常残留
    一列与带域贴边的 forest 碎片（南带实测 6 片 106–255
    m²、与带域距离 0、域内占比 0）——它们是林分体在带
    域差分后的缘条，与带面阶梯南缘交错成白色齿列（成
    图同处是带面直抵路缘的平滑实带）。判据（同时）：
    ①forest 面面积 ≤max_area；②与带域相接（距离 0）；
    ③面内 ≥hug_share 落在带域 hug_dist 缓冲内（贴带
    缘条、非向外延伸的林体——大林体/成图真白斑由此
    保护）。命中者并入最近的带面（≥50% 落带域的植被
    判级面）几何、随其 kind；无带面可并时改判
    veg_fight。返回 (faces, stats)。"""
    stats = {"absorbed": 0, "area": 0.0, "list": []}
    if belt_u is None or getattr(belt_u, "is_empty", True):
        return faces, stats
    try:
        hug_u = belt_u.buffer(hug_dist)
    except Exception:
        return faces, stats
    belt_idx = []
    for i, (k, p) in enumerate(faces):
        if k in ("veg_fight", "veg_walk", "veg_slow") \
                and p is not None and not p.is_empty:
            try:
                if p.intersection(belt_u).area >= 0.5 * p.area:
                    belt_idx.append(i)
            except Exception:
                pass
    if not belt_idx:
        return faces, stats
    out = list(faces)
    grown = {}
    for i, (k, p) in enumerate(faces):
        if k != "forest" or p is None or p.is_empty \
                or p.area > max_area:
            continue
        try:
            if p.distance(belt_u) > 0.01:
                continue
            if p.intersection(hug_u).area < hug_share * p.area:
                continue
            # 并入最近的带面
            best, bd = None, None
            for bi in belt_idx:
                bp = grown.get(bi, out[bi][1])
                d = p.distance(bp)
                if bd is None or d < bd:
                    best, bd = bi, d
            c = p.centroid
            stats["absorbed"] += 1
            stats["area"] += float(p.area)
            stats["list"].append((round(c.x), round(c.y),
                                  round(float(p.area))))
            if best is not None and bd is not None \
                    and bd <= 2.0:
                bk, bp = out[best]
                grown[best] = bp.union(p)
                out[best] = (bk, grown[best])
                out[i] = (None, None)
            else:
                out[i] = ("veg_fight", p)
        except Exception:
            continue
    out = [(k, p) for k, p in out if k is not None
           and p is not None and not p.is_empty]
    return out, stats


def deep_grade_evidence_gate(faces, grid, ident_u=None,
                             protect_pts=(),
                             lm_max=0.10, gnd_min=2.0,
                             tot_min=4.0):
    """深级证据门（r114-B，执行规则表 B-06/07/08 落码）：
    408/410（veg_walk/veg_fight/under_fight）落判后逐面
    复核其自身足迹内的林下证据——低带（0.3–2 m）＋中带
    （2–6 m）回波占总回波份额 lm。坡度、崖下位置、冠层
    与面均外溢只能触发核查或产生候选，不能单独支撑深
    级（Lijian 2026-11-21 执行规则表）。判火条件（同
    时）：①地面采样充分（gnd ≥gnd_min 格均、tot ≥
    tot_min 格均——激光确实看到了地面，「无回波」是
    真空而非遮挡；采样不足者不判、留待核查/B-11 出口）
    ②lm < lm_max（林下近空）。命中者封顶到 406 级
    （veg_slow/under_slow）——只撤深绿、不替地面层定
    身份（401/405 之分仍归 V-3 地面判读）。
    豁免（与 slope_composition 同口径）：身份域（带/
    床簇）覆盖 ≥50% 的面（身份轨定级、按段证据）、含
    裁决/探针点的宿主面（L4 现场记录在先，冲突裁决
    序：带日期的现场记录定标签）、<60 m² 碎面。
    grid 无中带数组（旧 npz）时整门静默并在统计里声
    明 no_mid——不许以低带单带冒充低+中带证据。
    返回 (faces, stats)。"""
    _cap = {"veg_walk": "veg_slow",
            "veg_fight": "veg_slow",
            "under_fight": "under_slow"}
    stats = {"capped": 0, "area": 0.0, "list": [],
             "no_mid": 0, "checked": 0, "unsampled": 0}
    if grid is None or not getattr(grid, "has_mid", False):
        stats["no_mid"] = 1
        return faces, stats
    out = []
    for k, p in faces:
        if k not in _cap or p is None or p.is_empty \
                or p.area < 60.0:
            out.append((k, p))
            continue
        try:
            if protect_pts and any(
                    p.contains(_pt) for _pt in protect_pts):
                out.append((k, p))
                continue
            if ident_u is not None \
                    and p.intersection(ident_u).area \
                    >= 0.5 * p.area:
                out.append((k, p))
                continue
            st = grid.face_band_stats(grid.poly_to_en(p))
            if st is None or not st["cells"] \
                    or st["mid"] is None:
                out.append((k, p))
                continue
            stats["checked"] += 1
            cells = float(st["cells"])
            gnd_d = st["gnd"] / cells
            tot_d = st["tot"] / cells
            if gnd_d < gnd_min or tot_d < tot_min:
                stats["unsampled"] += 1
                out.append((k, p))
                continue
            lm = (st["band"] + st["mid"]) / st["tot"] \
                if st["tot"] > 0 else 0.0
            if lm < lm_max:
                nk = _cap[k]
                stats["capped"] += 1
                stats["area"] += float(p.area)
                c = p.centroid
                stats["list"].append(
                    (round(c.x), round(c.y), k, nk,
                     round(float(p.area)), round(lm, 3),
                     round(gnd_d, 1)))
                out.append((nk, p))
                continue
            out.append((k, p))
        except Exception:
            out.append((k, p))
    return out, stats
