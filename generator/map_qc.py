# -*- coding: utf-8 -*-
"""
地图级质量检查（map QC）—— v6.19 新增，产物 -mapqc.txt/.json。

与 course_audit（路线一致性，v6.14）分工：course_audit 查
路线本身，本模块查整张地图：
  1. 必要元素核对：比例尺、等高距、磁北线/北标、磁偏角注记、
     数据来源、生成日期等是否齐全（逐项核对绘制参数）；
  2. 符号使用清单：本图实际绘制的 ISOM/ISSprOM 符号代码与
     计数（由渲染器内部类别归并，个别代码为近似对应）；
  3. 明显冲突/失衡告警：等高线极密区占比、410 占比过高、
     单一植被等级主导、低可信植被覆盖过大等。
只报告、不拦截出图（与 course_audit 同口径）。
"""

import json
from pathlib import Path

import numpy as np

# 内部类别 → (ISOM/ISSprOM 代码, 名称)。代码按 ISOM 2017-2 /
# ISSprOM 2019-2 归并；标「≈」者为近似对应（渲染器简化符号）。
AREA_SYMBOLS = {
    "forest": ("405", "林地（易跑）"),
    "veg_slow": ("406", "植被·慢行"),
    "under_slow": ("407", "灌木·慢行"),
    "veg_walk": ("408", "植被·难行"),
    "under_fight": ("409", "灌木·难行"),
    "veg_fight": ("410", "植被·不可通行"),
    "open": ("401", "开阔地"),
    "park": ("402", "开阔地（公园草坪）"),
    "orchard": ("413/414", "果园/葡萄园"),
    "sand": ("210", "砂地"),
    "scree": ("209", "碎石地"),
    "bare_rock": ("211", "裸岩"),
    "marsh": ("308", "沼泽"),
    "water": ("301", "水体"),
    "paved": ("501", "铺装面/建成区"),
    "residential": ("520", "住宅地（短距离禁入）"),
}
ROAD_SYMBOLS = {
    "motorway": ("502", "高速公路"), "trunk": ("502", "干道"),
    "primary": ("503", "主要道路"), "secondary": ("503", "道路"),
    "tertiary": ("503", "道路"),
    "residential": ("503", "道路"),
    "unclassified": ("503", "道路"), "service": ("504", "服务路"),
    "living_street": ("504", "服务路"),
    "pedestrian": ("504", "步行区道路"), "track": ("504", "土路/车辙道"),
    "path": ("505/506", "小径"), "footway": ("505/506", "小径"),
    "cycleway": ("506", "小径"), "bridleway": ("506", "小径"),
    "steps": ("506", "台阶"),
}
POINT_SYMBOLS = {
    "tree": ("417", "显著独立树"), "rock": ("204", "巨石"),
    "spring": ("303≈", "泉/水穴"), "water_tower": ("514≈", "水塔"),
    "tower": ("514≈", "高塔"), "bench": ("-", "长凳（简化点符号）"),
    "drinking_water": ("-", "饮水点（简化点符号）"),
    "picnic_table": ("-", "野餐桌（简化点符号）"),
    "fountain": ("-", "喷泉（简化点符号）"),
    "cave": ("203", "山洞"), "landmark": ("-", "人造地标（简化符号）"),
}

VEG_KINDS = ("forest", "veg_slow", "under_slow", "veg_walk",
             "under_fight", "veg_fight")
VEG_LABEL = {"forest": "405 林地", "veg_slow": "406 慢行",
             "under_slow": "407 灌木慢行", "veg_walk": "408 难行",
             "under_fight": "409 灌木难行", "veg_fight": "410 不可通行"}
VEG_CODE = {"forest": "405", "veg_slow": "406", "under_slow": "407",
            "veg_walk": "408", "under_fight": "409", "veg_fight": "410"}


def _contour_crowding(elev, interval, scale):
    """等高线极密区占比：由高程网格梯度估算相邻等高线的图面
    间距——坡度越陡间距越小，间距 <0.35 mm 即线条在纸上糊成
    一片。返回 (极密占比, 说明)。仅作质检启发式，非图式判定。"""
    try:
        xs, ys, grid = elev
        g = np.nan_to_num(np.asarray(grid, dtype=float),
                          nan=float(np.nanmean(grid)))
        dx = float(xs[1] - xs[0]) if len(xs) > 1 else 1.0
        dy = float(ys[1] - ys[0]) if len(ys) > 1 else 1.0
        gy, gx = np.gradient(g, dy, dx)
        slope = np.hypot(gx, gy)              # 升/米
        with np.errstate(divide="ignore", invalid="ignore"):
            spacing_m = np.where(slope > 1e-6, interval / slope,
                                 np.inf)
        paper_mm = spacing_m * 1000.0 / scale
        crowded = float((paper_mm < 0.35).mean())
        return crowded, ("等高线图面间距 <0.35 mm 的区域占全图 "
                         f"{crowded:.1%}（坡度推算）")
    except Exception as e:
        return None, f"等高线密度估算失败（{e}）"


def build_map_qc(ctx):
    """ctx 为主流程组装的上下文字典。返回 (报告文本, 数据字典)。"""
    warnings = []
    notes = []
    map_area = 4.0 * ctx["half_w"] * ctx["half_h"]

    # 面积口径修正：OSM 大多边形常远超图框（如整片森林关系），
    # 面积统计一律按图框裁剪后计算，否则图外面积会污染占比
    # 与告警（如 405 面积虚增至图幅的数倍）。
    from shapely.geometry import box as _qbox
    _frame = _qbox(-ctx["half_w"], -ctx["half_h"],
                   ctx["half_w"], ctx["half_h"])

    def _a(poly):
        try:
            return float(poly.intersection(_frame).area)
        except Exception:
            return float(poly.area)

    # ---------- 1. 必要元素核对 ----------
    elements = [
        ("比例尺标注", "有",
         f"侧栏「比例尺 1:{ctx['scale']}」+ 图内 0-300 m 比例尺条"),
        ("等高距标注", "有",
         f"侧栏标注等高距 {ctx['interval']:g} 米"),
        ("磁北线与北标", "有",
         f"磁北线（{ctx.get('north_color', '#E30613')}）+ 图内"
         "右上角无框北标，均为程序固定绘制"),
        ("磁偏角注记", "有",
         f"侧栏「磁偏角 {ctx['decl_deg']:+.1f}°」（{ctx['decl_src']}）"),
        ("数据来源说明", "有",
         "页脚：© OpenStreetMap contributors (ODbL)；高程 "
         + ("HRDEM（NRCan LiDAR）" if ctx["elev_source"] == "hrdem"
            else "SRTM via OpenTopoData")),
        ("生成日期", "有", ctx["date"]),
        ("图面标题", "按定版省略",
         "v6.3 用户定版：图面不印标题/图例/说明表，标题由文件"
         "名与网页面板承载"),
        ("检查点说明表", "有" if ctx["has_course"] else "不适用",
         "图形说明表为独立附件" if ctx["has_course"]
         else "底图模式无路线"),
    ]

    # ---------- 2. 符号使用清单 ----------
    symbols = {}

    def _add(code, name, count, area=None):
        if count <= 0:
            return
        key = f"{code} {name}"
        ent = symbols.setdefault(key, {"count": 0, "area_m2": 0.0})
        ent["count"] += count
        if area:
            ent["area_m2"] += float(area)

    for kind, poly in ctx["areas"]:
        code, name = AREA_SYMBOLS.get(kind, ("-", kind))
        _add(code, name, 1, _a(poly))
    for rec in ctx["canopy_records"]:
        code, name = AREA_SYMBOLS[rec["kind"]]
        _add(code, name, 1, rec["area"])
    for hw, _coords in ctx["roads"]:
        code, name = ROAD_SYMBOLS.get(hw, ("503", "道路"))
        _add(code, name, 1)
    _add("305/306", "溪流/水道", len(ctx["waters_line"]))
    _add("201", "峭壁", len(ctx["cliffs"]))
    _add("-", "铁路", len(ctx["railways"]))
    _add("509/510", "输电线", len(ctx["powerlines"]))
    _add("-", "索道", len(ctx["aerialways"]))
    _add("519/522", "墙/栅栏", len(ctx["barriers"]))
    _add("521", "建筑", ctx["buildings_n"])
    for _x, _y, kind in ctx["points"]:
        code, name = POINT_SYMBOLS.get(kind, ("-", kind))
        _add(code, name, 1)
    _add("-", "山顶注记", ctx["peaks_n"])
    _add("709", "禁区（紫色）", ctx["oob_n"])
    _xs, _ys, _grid = ctx["elev"]
    _emin, _emax = float(np.nanmin(_grid)), float(np.nanmax(_grid))
    n_levels = int(max(0, (_emax - _emin) // ctx["interval"]))
    _add("101/102", "等高线/计曲线", n_levels)

    # ---------- 3. 冲突/失衡告警 ----------
    # 植被等级面积构成（OSM 面 + 林冠记录，跨层重叠按近似口径）
    veg_area = {}
    for kind, poly in ctx["areas"]:
        if kind in VEG_KINDS:
            veg_area[kind] = veg_area.get(kind, 0.0) + _a(poly)
    canopy_total = 0.0
    for rec in ctx["canopy_records"]:
        veg_area[rec["kind"]] = veg_area.get(rec["kind"], 0.0) \
            + rec["area"]
        canopy_total += rec["area"]
    veg_total = sum(veg_area.values())
    fight_area = veg_area.get("veg_fight", 0.0)
    if veg_total > 0:
        share410 = fight_area / veg_total
        if share410 > 0.30:
            warnings.append(
                f"410（不可通行）占植被总面积 {share410:.0%}，偏高；"
                "请结合核勘清单确认是否为真实密林")
        dom_kind, dom_area = max(veg_area.items(),
                                 key=lambda kv: kv[1])
        if dom_area / veg_total > 0.70:
            warnings.append(
                f"植被定级单一化：{VEG_CODE[dom_kind]} 一级占植被"
                f"总面积 {dom_area / veg_total:.0%}；分级应有梯度"
                "（v6.19 植被规则的目标即此项）")
    if canopy_total / map_area > 0.25:
        notes.append(
            f"低可信植被（林冠推断）覆盖图面 "
            f"{canopy_total / map_area:.0%}，已逐项列入核勘清单")
    crowded, crowded_desc = _contour_crowding(
        ctx["elev"], ctx["interval"], ctx["scale"])
    # v6.20：图面口径——综合后实际绘制的等高线来自显示网格，
    # 密区占比另按显示网格复算（与原始地形口径并列，后者
    # 保证与 v6.19 及更早版本的报告可比）。
    drawn_crowded = None
    if ctx.get("contour_display_elev"):
        drawn_crowded, _dd = _contour_crowding(
            ctx["contour_display_elev"], ctx["interval"],
            ctx["scale"])
    eff_crowded = drawn_crowded if drawn_crowded is not None \
        else crowded
    if eff_crowded is not None and eff_crowded > 0.15:
        warnings.append(
            f"等高线极密区占全图 {eff_crowded:.0%}：陡坡处等高线"
            "在纸面间距 <0.35 mm，可能糊成一片（已施加地形综合）")
    if ctx.get("weak_paths_n"):
        notes.append(
            f"弱标签小径（六级⑥疑似路径）{ctx['weak_paths_n']} 条"
            "已列入核勘清单")
    cstats = ctx.get("contour_stats")
    if cstats and cstats.get("form_lines"):
        notes.append(
            f"辅助等高线（v6.26，ISOM 103）："
            f"{cstats['form_lines']} 段、总长 "
            f"{cstats.get('form_length_m')} m——半距虚线仅在"
            f"整线图面间距 ≥ {cstats.get('form_spacing_mm')} mm"
            f" 的缓坡处补形，陡坡不加")
    if cstats:
        notes.append(
            f"等高线综合（v6.20）：总长 "
            f"{cstats['length_before_m']} → "
            f"{cstats['length_after_m']} m；抽稀偏离均值 "
            f"{cstats['dev_mean_m']} m / p95 {cstats['dev_p95_m']} m"
            f" / 最大 {cstats['dev_max_m']} m（上限 "
            f"{cstats['dev_cap_mm']} mm 纸面），超限回退 "
            f"{cstats['fallbacks']} 条；剔除小闭合圈 "
            f"{cstats['dropped_loops']}、碎线 "
            f"{cstats['dropped_frags']}；陡坡避让断开 "
            f"{cstats['breaks']} 处；基线保留对应率 "
            f"{cstats['retained_share']}")
    if ctx.get("rock_candidates_n"):
        notes.append(
            f"岩石/峭壁候选 {ctx['rock_candidates_n']} 处（DTM "
            "坡度推断）已列入核勘清单，未绘制为已验证符号")

    # ---------- 3b. 建筑填充一致性 ----------
    # 同类地物（建筑）应只有一种填充。渲染口径：有效几何
    # 与修复后几何都按建筑色填充；唯有几何无效且无法修复
    # 的图斑会在图面露底（底色透出，底图为白色时即呈
    # 「白色建筑」），与其余建筑不一致——计数告警。
    fills = ctx.get("building_fills") or {}
    fill_normal = int(fills.get("normal", 0))
    fill_repaired = int(fills.get("repaired", 0))
    fill_dropped = int(fills.get("dropped", 0))
    fill_filled = fill_normal + fill_repaired
    if fill_dropped > 0:
        warnings.append(
            f"建筑填充不一致：{fill_dropped} 栋建筑几何无效"
            f"且无法修复，图面将露底（底色透出，可能呈白色），"
            f"与其余 {fill_filled} 栋的建筑色填充不一致；"
            "请核对原始数据几何，或在编辑器中修复")
    if fill_repaired > 0:
        notes.append(
            f"{fill_repaired} 栋建筑几何无效，已在渲染时自动"
            "修复（make_valid）后按建筑色绘制，填充一致")

    # ---------- 3c. 量化阈值哨兵（v6.24，advisory 只报告） ----------
    # 制图实务硬指标（借鉴 Orienteering Mappers Int. 群内
    # 口径）：绿面图上最小面积 0.55 mm²、同色面间距下限
    # 0.4 mm。纸面换算：1 图上 mm = scale/1000 米。哨兵只报
    # 告不拦截；计算异常时整块跳过（质检不得阻断出图）。
    _mm = ctx["scale"] / 1000.0
    try:
        _faces = []          # (kind, poly, area_m2)
        for kind, poly in ctx["areas"]:
            if kind in VEG_KINDS:
                _faces.append((kind, poly, _a(poly)))
        for rec in ctx["canopy_records"]:
            _faces.append((rec["kind"], rec["poly"],
                           float(rec["area"])))
        _tiny_n = sum(1 for _k, _p, _ar in _faces
                      if 0 < _ar / (_mm * _mm) < 0.55)
        if _tiny_n:
            warnings.append(
                f"植被碎面：{_tiny_n} 个植被面图上面积小于 "
                f"0.55 mm²（最小可辨面积），建议合并入相邻"
                f"同级面或删除（实勘明细表可逐项对照）")
        try:
            from shapely.strtree import STRtree as _STRTree
            _gap_m = 0.4 * _mm
            _by_kind = {}
            for _k, _p, _ar in _faces:
                _by_kind.setdefault(_k, []).append(_p)
            _gap_pairs = 0
            for _k, _polys in _by_kind.items():
                if len(_polys) < 2:
                    continue
                _tree = _STRTree(_polys)
                for _i, _p in enumerate(_polys):
                    for _j in _tree.query(_p.buffer(_gap_m)):
                        if int(_j) <= _i:
                            continue
                        _d = _p.distance(_polys[int(_j)])
                        if 0 < _d < _gap_m:
                            _gap_pairs += 1
            if _gap_pairs:
                warnings.append(
                    f"同色植被面间距过近：{_gap_pairs} 对同级"
                    f"面间距不足 0.4 mm（图上），易粘连误读；"
                    f"建议合并、拉开，或实勘确认确为两面")
        except Exception:
            pass
    except Exception:
        pass
    if ctx.get("oob_corridors"):
        notes.append(
            f"禁区走廊：{ctx['oob_corridors']} 处小径穿越禁区，"
            f"已按两侧各 0.4 mm 留白走廊（v6.24，ISOM 明文）")
    _vm = ctx.get("veg_merge")
    if _vm and _vm.get("after") != _vm.get("before"):
        notes.append(
            f"植被碎面合并（v6.25）：林冠面 "
            f"{_vm['before']} → {_vm['after']} 个（同级间距 "
            f"<0.4 mm 闭合、碎面并入 {_vm['absorbed']} 个）；"
            f"上方碎面/间距哨兵为合并后口径")

    # ---------- 3d. 符号间距哨兵（v6.29，advisory 只报告） ----------
    # 借鉴 Orienteering Mappers Int. 的最小间距 QC 口径（借鉴
    # 清单最后一项）：点符号之间图上间距下限 0.4 mm（与 3c
    # 同色面间距同口径）；点符号距等高线下限 0.25 mm——再近
    # 符号与线条在图上粘连成一团。只统计最终入图的点符号
    # （ctx points 已是选画后口径）与最终入图等高线。只报告
    # 不拦截；异常整块跳过。
    _spacing = None
    try:
        from shapely.geometry import Point as _SPt
        from shapely.geometry import LineString as _SLS
        from shapely.strtree import STRtree as _STRTree3
        _pts = []
        for _rec in ctx.get("points") or []:
            try:
                _pts.append((float(_rec[0]), float(_rec[1]),
                             str(_rec[2])))
            except Exception:
                continue
        _pp_gap = 0.4 * _mm
        _pc_gap = 0.25 * _mm
        _pp_pairs = 0
        _pp_kinds: dict = {}
        if len(_pts) >= 2:
            _geoms = [_SPt(x, y) for x, y, _k in _pts]
            _ptree = _STRTree3(_geoms)
            for _i, _g in enumerate(_geoms):
                for _j in _ptree.query(_g.buffer(_pp_gap)):
                    if int(_j) <= _i:
                        continue
                    if 0 < _g.distance(_geoms[int(_j)]) < _pp_gap:
                        _pp_pairs += 1
                        _kk = "↔".join(sorted(
                            [_pts[_i][2], _pts[int(_j)][2]]))
                        _pp_kinds[_kk] = _pp_kinds.get(_kk, 0) + 1
        _pc_hits = 0
        _pc_kinds: dict = {}
        _lines = []
        for _lv, _coords in ctx.get("contour_lines") or []:
            try:
                if _coords and len(_coords) >= 2:
                    _lines.append(_SLS([(float(a), float(b))
                                         for a, b in _coords]))
            except Exception:
                continue
        if _pts and _lines:
            _ltree = _STRTree3(_lines)
            for _x, _y, _k in _pts:
                _g = _SPt(_x, _y)
                for _j in _ltree.query(_g.buffer(_pc_gap)):
                    if _g.distance(_lines[int(_j)]) < _pc_gap:
                        _pc_hits += 1
                        _pc_kinds[_k] = _pc_kinds.get(_k, 0) + 1
                        break
        _spacing = {
            "point_point_pairs": _pp_pairs,
            "point_point_kinds": _pp_kinds,
            "point_contour_hits": _pc_hits,
            "point_contour_kinds": _pc_kinds,
            "thresholds_mm": {"point_point": 0.4,
                              "point_contour": 0.25},
        }
        if _pp_pairs:
            _top = "、".join(
                f"{k} {v} 对" for k, v in sorted(
                    _pp_kinds.items(), key=lambda kv: -kv[1])[:3])
            warnings.append(
                f"点符号间距过近：{_pp_pairs} 对点符号图上间距"
                f"不足 0.4 mm（{_top}），易粘连误读；建议编辑"
                f"时移开次要符号或取舍")
        if _pc_hits:
            _top = "、".join(
                f"{k} {v} 个" for k, v in sorted(
                    _pc_kinds.items(), key=lambda kv: -kv[1])[:3])
            warnings.append(
                f"点符号贴等高线：{_pc_hits} 个点符号距等高线"
                f"不足 0.25 mm（{_top}），符号与线条易粘连；"
                f"建议编辑时微移符号，或断线让位")
    except Exception:
        _spacing = None

    # ---------- 组装 ----------
    level_counts = {}
    if ctx.get("road_levels"):
        from collections import Counter as _Counter
        level_counts = dict(_Counter(ctx["road_levels"]))
    data = {
        "map": {"title": ctx["title"], "lat": ctx["lat"],
                "lon": ctx["lon"], "scale": ctx["scale"],
                "interval": ctx["interval"], "style": ctx["style"],
                "date": ctx["date"]},
        "elements": [{"name": n, "status": s, "detail": d}
                     for n, s, d in elements],
        "symbols": {k: {"count": v["count"],
                        "area_m2": round(v["area_m2"])}
                    for k, v in sorted(symbols.items())},
        "vegetation_grades_m2": {k: round(v)
                                 for k, v in veg_area.items()},
        "contour_crowding": (None if crowded is None
                             else round(crowded, 4)),
        "contour_crowding_drawn": (None if drawn_crowded is None
                                   else round(drawn_crowded, 4)),
        "contour_generalisation": cstats,
        "road_level_counts": (
            {str(k): v for k, v in sorted(level_counts.items())}
            if level_counts else None),
        "building_fills": {"filled_normal": fill_normal,
                           "filled_repaired": fill_repaired,
                           "exposed_dropped": fill_dropped},
        "symbol_spacing": _spacing,
        "warnings": warnings, "notes": notes,
    }
    lines = [
        "地图质量检查（MAP QC）——只报告，不拦截出图",
        f"地图：{ctx['title']}　中心 {ctx['lat']:.5f}, "
        f"{ctx['lon']:.5f}　比例尺 1:{ctx['scale']}　"
        f"等高距 {ctx['interval']:g} 米　图式 {ctx['style']}　"
        f"生成 {ctx['date']}",
        "",
        "【必要元素核对】",
    ]
    for n, s, d in elements:
        lines.append(f"  {n}：{s}（{d}）")
    lines += ["", "【符号使用清单】（本图实际绘制，代码按 "
              "ISOM 2017-2 / ISSprOM 2019-2 归并，个别为近似对应）"]
    for k, v in sorted(symbols.items()):
        extra = f"，面积 {v['area_m2']:.0f} m²" if v["area_m2"] else ""
        lines.append(f"  {k}：{v['count']} 处{extra}")
    lines += ["", "【植被定级构成】（OSM 面与林冠记录合并近似口径，"
              "跨层重叠未做并集扣除）"]
    if veg_total > 0:
        for kind in VEG_KINDS:
            if veg_area.get(kind):
                lines.append(
                    f"  {VEG_LABEL[kind]}：{veg_area[kind]:.0f} m²"
                    f"（占植被 {veg_area[kind] / veg_total:.0%}）")
    else:
        lines.append("  本图无植被面")
    if level_counts:
        from generalisation import ROAD_LEVEL_CN as _RLCN
        lines += ["", "【道路与小径六级分类】（v6.20，定级规则"
                  "见 README；计数为图框裁剪后段数）"]
        for k in sorted(level_counts):
            lines.append(f"  {_RLCN[k]}：{level_counts[k]} 段")
    lines += ["", "【建筑填充一致性】（同类地物应只有一种填充）"]
    if fill_filled + fill_dropped > 0:
        lines.append(
            f"  建筑色填充：{fill_filled} 栋（正常几何 "
            f"{fill_normal}、无效几何修复后绘制 {fill_repaired}）")
        lines.append(
            f"  露底（几何无效且无法修复）：{fill_dropped} 栋")
        lines.append(
            "  结论：" + ("不一致——见告警" if fill_dropped > 0
                           else "一致"))
    else:
        lines.append("  本图无建筑")
    lines += ["", "【告警】"]
    if warnings:
        for w in warnings:
            lines.append(f"  [警告] {w}")
    else:
        lines.append("  无")
    lines += ["", "【备注】"]
    for n_ in notes:
        lines.append(f"  · {n_}")
    lines.append(f"  · {crowded_desc}（原始地形口径）")
    if drawn_crowded is not None:
        lines.append(
            f"  · 等高线图面间距 <0.35 mm 的区域占全图 "
            f"{drawn_crowded:.1%}（综合后显示网格口径，即实际"
            "绘制线的密度）")
    lines.append("  · 本报告与 -survey.txt（核勘清单）、-audit.txt"
                 "（路线一致性）分工：本报告查整图，audit 查路线。")
    return "\n".join(lines), data


def write_map_qc(base, ctx):
    """写 -mapqc.txt / -mapqc.json，返回 (txt_path, json_path)。"""
    text, data = build_map_qc(ctx)
    txt_path = Path(str(base) + ".txt")
    json_path = Path(str(base) + ".json")
    txt_path.write_text(text, encoding="utf-8")
    json_path.write_text(json.dumps(data, ensure_ascii=False,
                                    indent=1), encoding="utf-8")
    return txt_path, json_path
