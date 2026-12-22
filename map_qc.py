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
  4. 渲染/指派一致性（v6.41）：几何预检登记带孔冠层面的
     填孔盖印暴露（矩阵面旗标），渲染后按 10 m 格采样比对
     指派分区与 PNG 图面等级，越阈值显式告警；植被等级
     面积主口径同步改为渲染分区（近似和降为对照存档）。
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
    "campus": ("501", "铺装面/建成区（校园等机构用地）"),
    "flowerbed": ("520", "花坛（禁入）"),
    "residential": ("520", "住宅地（短距离禁入）"),
    "construction": ("709", "施工区（临时禁入，紫斜纹）"),
    "roof": ("526", "屋顶/棚盖（轮廓）"),
    "track": ("≈505", "跑道环带（碎石面）"),
    "storage_tank": ("525≈", "储罐（轮廓）"),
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
    "fountain": ("540", "特殊地物 ○（喷泉）"),
    "cave": ("203", "山洞"), "landmark": ("539", "特殊地物 ×（人造地标）"),
}

VEG_KINDS = ("forest", "veg_slow", "under_slow", "veg_walk",
             "under_fight", "veg_fight")
VEG_LABEL = {"forest": "405 林地", "veg_slow": "406 慢行",
             "under_slow": "407 灌木慢行", "veg_walk": "408 难行",
             "under_fight": "409 灌木难行", "veg_fight": "410 不可通行"}
VEG_CODE = {"forest": "405", "veg_slow": "406", "under_slow": "407",
            "veg_walk": "408", "under_fight": "409", "veg_fight": "410"}

# ---------- 渲染/指派一致性（v6.41） ----------
# 审计（reference/render-assignment-audit-2026-11-17.md）定位：
# 渲染器只按外环填充带孔冠层面时，孔内先画的异级面被整片
# 盖印（矩阵面洗色）。v6.41 渲染已改复合路径保孔；本节把
# 审计口径产品化为每框例行检查：几何预检登记矩阵面与填孔
# 盖印暴露（风险登记），渲染后 10 m 格采样复核给实际裁决
# （总一致率 <97% / 单级 <90% / 单向流 >图框 1% 显式告警）。
_GRADE_CODE = {"open": 1, "park": 1, "forest": 2, "veg_slow": 3,
               "under_slow": 4, "veg_walk": 5, "under_fight": 6,
               "veg_fight": 7}
_CODE_KIND = {2: "forest", 3: "veg_slow", 4: "under_slow",
              5: "veg_walk", 6: "under_fight", 7: "veg_fight"}
_CODE_NAME = {1: "401", 2: "405", 3: "406", 4: "407", 5: "408",
              6: "409", 7: "410"}


def _assignment_grid(ctx, cell=10.0):
    """按渲染 z 语义合成指派分区（默认 10 m 格）：层级合同
    基底<待勘<植被<水<道路面<建筑（ground_identity
    LAYER_ZORDER）；每格取最上层
    绘制——植被等级记码 1–7、非植被面记压盖 occ。返回
    (grade, occ) 或 None（异常时整体跳过，质检不拦截）。"""
    try:
        import rasterio.features as _rf
        from rasterio.transform import from_origin as _fo
        from shapely.geometry import mapping as _smap
        hw, hh = float(ctx["half_w"]), float(ctx["half_h"])
        GW, GH = int(2 * hw / cell), int(2 * hh / cell)
        if GW <= 0 or GH <= 0:
            return None
        _tr = _fo(-hw, hh, cell, cell)
        grade = np.zeros((GH, GW), np.uint8)
        occ = np.zeros((GH, GW), bool)
        tmp = np.zeros((GH, GW), np.uint8)

        def _paint(poly, code):
            tmp[:] = 0
            try:
                _rf.rasterize([_smap(poly)], out=tmp,
                              transform=_tr, fill=0,
                              default_value=1)
            except Exception:
                return
            m = tmp > 0
            if not m.any():
                return
            if code:
                grade[m] = code
                occ[m] = False
            else:
                occ[m] = True

        # 出图顺序合同（2026-12-20 不得覆盖正确基底守卫）：
        # 基底<待勘<植被<水<道路面<建筑，同层低等级先画、
        # 高等级后画；几何已终局互斥差分，格指派与 PNG
        # 可见层同口径。canopy 用终局 canopy_draw（ctx["canopy"]），
        # 无则回落 canopy_records（旧调用方）。
        import ground_identity as _gi_qc
        faces = []
        for kind, poly in ctx.get("areas") or []:
            faces.append((kind, poly, 1))
        canopy = ctx.get("canopy")
        if canopy:
            for kind, poly in canopy:
                faces.append((kind, poly, 0))
        else:
            for rec in ctx.get("canopy_records") or []:
                faces.append((rec["kind"], rec["poly"], 0))
        for kind, poly, _src in sorted(
                faces,
                key=lambda f: (
                    _gi_qc.LAYER_ZORDER[_gi_qc.kind_layer(f[0])],
                    _gi_qc._KIND_SUBPRIORITY.get(f[0], 0),
                    f[2], -f[1].area)):
            if kind in _gi_qc.NO_FILL_KINDS:
                continue
            _paint(poly, _GRADE_CODE.get(kind, 0))
        for b in ctx.get("buildings") or []:
            _paint(b, 0)
        return grade, occ
    except Exception:
        return None


def _partition_m2(grade, occ):
    """指派格 → 分区面积（m²）：只计最上层为该等级的格
    （非植被压盖格剔除）。键为内部 kind（不含 401）。"""
    out = {}
    if grade is None:
        return out
    valid = (grade > 0) & ~occ
    for code, kind in _CODE_KIND.items():
        n = int((valid & (grade == code)).sum())
        if n:
            out[kind] = n * 100.0
    return out


def _render_precheck(ctx):
    """几何预检（不必渲染）：按冠层绘制顺序，对每张带孔
    冠层面算填孔盖印暴露＝（外环包络 − 本面）∩ 先画的异级
    植被面并集（下层 forest areas 计为最先画）；外环面积
    >25% 图框且带孔者记矩阵面旗标。v6.41 渲染已保孔，
    暴露≠实际盖印——本预检只登记风险面与暴露量，实际
    一致性以采样复核为准。返回 dict 或 None。"""
    try:
        from shapely.geometry import Polygon as _SPoly
        from shapely.geometry import box as _sbox
        hw, hh = float(ctx["half_w"]), float(ctx["half_h"])
        frame_area = 4.0 * hw * hh
        _fr = _sbox(-hw, -hh, hw, hh)

        def _clip(g):
            try:
                return g.intersection(_fr)
            except Exception:
                return g

        unions = {}

        def _add(kind, g):
            if g is None or g.is_empty:
                return
            unions[kind] = g if kind not in unions \
                else unions[kind].union(g)

        for kind, poly in ctx.get("areas") or []:
            if kind == "forest":
                _add("forest", _clip(poly))
        matrix = []
        holed = 0
        stamp_total = 0.0
        for idx, rec in enumerate(ctx.get("canopy_records") or []):
            poly = _clip(rec["poly"])
            if poly is None or poly.is_empty:
                continue
            kind = rec["kind"]
            parts = list(poly.geoms) \
                if poly.geom_type == "MultiPolygon" else [poly]
            for part in parts:
                if part.geom_type != "Polygon" \
                        or len(part.interiors) == 0:
                    continue
                holed += 1
                ext = _SPoly(part.exterior)
                hole_region = ext.difference(part)
                victims = None
                for k2, u2 in unions.items():
                    if k2 == kind:
                        continue
                    victims = u2 if victims is None \
                        else victims.union(u2)
                stamp = 0.0
                if victims is not None \
                        and not hole_region.is_empty:
                    try:
                        stamp = float(
                            hole_region.intersection(victims).area)
                    except Exception:
                        stamp = 0.0
                stamp_total += stamp
                if ext.area > 0.25 * frame_area:
                    matrix.append({
                        "kind": kind,
                        "code": VEG_CODE.get(kind, "-"),
                        "order": idx,
                        "holes": len(part.interiors),
                        "exterior_m2": round(ext.area),
                        "stamp_m2": round(stamp)})
            _add(kind, poly)
        return {"matrix_faces": matrix, "holed_faces": holed,
                "stamp_total_m2": round(stamp_total)}
    except Exception:
        return None


# PNG 像素锚点（与审计脚本同表，r106 成图实测色板）：name, rgb, 组
_RENDER_ANCH = [
    ("white", (255, 255, 255), "W"),
    ("pale", (205, 250, 190), "P"),
    ("mid", (96, 205, 64), "M"),
    ("deep", (18, 170, 34), "D"),
    ("yel", (250, 184, 52), "Y"),
    ("water", (4, 250, 252), "water"),
    ("paved", (233, 168, 119), "paved"),
    ("sand", (234, 210, 126), "sand"),
    ("track", (217, 185, 138), "track"),
    ("olive", (155, 185, 6), "olive"),
    ("bldg", (127, 127, 127), "bldg"),
    ("flower", (168, 92, 196), "purple"),
    ("course", (180, 0, 180), "purple"),
    ("contour", (172, 116, 58), "contour"),
    ("roadfill", (232, 167, 116), "paved"),
    ("northblue", (0, 158, 224), "water"),
    ("black", (0, 0, 0), "black"),
    ("marsh", (217, 236, 234), "marsh"),
    ("orchard", (242, 247, 228), "marsh"),
    ("scree", (220, 220, 220), "grey"),
    ("roof", (232, 232, 232), "grey"),
    ("barerock", (191, 191, 191), "grey"),
    ("darkgreen", (64, 100, 47), "darkgreen"),
]
_RENDER_GROUPS = ["W", "P", "M", "D", "Y", "water", "paved",
                   "sand", "track", "olive", "bldg", "purple",
                   "contour", "black", "marsh", "grey",
                   "darkgreen"]
_RENDER_GIDX = {g: i for i, g in enumerate(_RENDER_GROUPS)}
_RENDER_TAB = None


def _render_tab():
    """6 bit/通道量化 → 最近锚点组（L1 距 <100 才算命中）。"""
    global _RENDER_TAB
    if _RENDER_TAB is not None:
        return _RENDER_TAB
    av = np.array([a[1] for a in _RENDER_ANCH], float)
    ag = [a[2] for a in _RENDER_ANCH]
    tab = np.full(64 * 64 * 64, -1, np.int16)
    cents = (np.arange(64) * 4 + 2)
    R, G, B = np.meshgrid(cents, cents, cents, indexing="ij")
    C = np.stack([R.ravel(), G.ravel(), B.ravel()], 1).astype(float)
    for s in range(0, len(C), 32768):
        c = C[s:s + 32768]
        dd = np.abs(c[:, None, :] - av[None]).sum(-1)
        lab = dd.argmin(1)
        ok = dd.min(1) < 100
        tab[s:s + len(c)] = np.where(
            ok, [_RENDER_GIDX[ag[i]] for i in lab], -1)
    _RENDER_TAB = tab
    return tab


def _rendered_grid(png_path, half_w, half_h, cell=10.0):
    """PNG → 渲染等级格（默认 10 m，码同 _GRADE_CODE）：图框暗线
    定位、全格像素份额按 v6.40 色板锚点分类、纹理规则判
    407/409（与审计脚本同口径）。失败返回 None。"""
    try:
        from PIL import Image as _PILImage
        im_g = np.asarray(_PILImage.open(png_path).convert("L"),
                          dtype=np.int32)
        dark = im_g < 100
        rows = np.where(dark.mean(axis=1) > 0.5)[0]
        cols = np.where(dark.mean(axis=0) > 0.5)[0]
        if len(rows) == 0 or len(cols) == 0:
            return None
        x0, x1 = int(cols.min()), int(cols.max()) + 1
        y0, y1 = int(rows.min()), int(rows.max()) + 1
        im = np.asarray(_PILImage.open(png_path).convert("RGB"))[
            y0:y1, x0:x1]
        H, W = im.shape[:2]
        GW, GH = int(2 * half_w / cell), int(2 * half_h / cell)
        if GW <= 0 or GH <= 0 or W == 0 or H == 0:
            return None
        tab = _render_tab()
        b = ((im[:, :, 0].astype(np.int32) >> 2) << 12) | \
            ((im[:, :, 1].astype(np.int32) >> 2) << 6) | \
            (im[:, :, 2].astype(np.int32) >> 2)
        cls = tab[b.ravel()].reshape(H, W)
        colid = (np.arange(W) * GW // W)
        rowid = (np.arange(H) * GH // H)
        cell = (rowid[:, None] * GW + colid[None, :]).ravel()
        ng = len(_RENDER_GROUPS)
        flat = cls.ravel()
        comb = cell * (ng + 1) + np.where(flat < 0, ng, flat)
        bc = np.bincount(comb, minlength=GH * GW * (ng + 1))
        cnt = bc.reshape(GH * GW, ng + 1)
        tot = cnt.sum(1, keepdims=True).astype(float)
        sh = cnt / tot
        S = {g: sh[:, _RENDER_GIDX[g]].reshape(GH, GW)
             for g in _RENDER_GROUPS}
        W_, P_, M_, D_, Y_ = S["W"], S["P"], S["M"], S["D"], S["Y"]
        grid = np.zeros((GH, GW), np.uint8)
        r = (Y_ >= 0.45)
        grid[r] = 1
        r = (grid == 0) & (W_ >= 0.45) & (D_ >= 0.03) & \
            (D_ <= 0.45) & (P_ < 0.30) & (M_ < 0.30)
        grid[r] = 4
        r = (grid == 0) & (P_ >= 0.35) & (D_ >= 0.04) & (M_ < 0.30)
        grid[r] = 6
        r = (grid == 0) & (D_ >= 0.45)
        grid[r] = 7
        r = (grid == 0) & (M_ >= 0.45)
        grid[r] = 5
        r = (grid == 0) & (P_ >= 0.45)
        grid[r] = 3
        r = (grid == 0) & (W_ >= 0.55)
        grid[r] = 2
        return grid
    except Exception:
        return None


FINE_CELL = 2.5        # 细网格复核步长（m，v6.42）


def _fine_recheck(ctx, grade, occ, rg):
    """细网格复核（v6.42）：10 m 复核里指派≠渲染的格，逐格
    下钻到 2.5 m 子格重判——子格多数仍不一致 → 确认真不一
    致；子格多数一致 → 10 m 格是边界/抗锯齿边缘效应，不作
    渲染回归证据。返回 dict 或 None（无不一致格时为零值
    dict；细格构建失败返回 None，10 m 结论不受影响）。"""
    try:
        assign_ok = (grade > 0) & ~occ
        flagged = assign_ok & (rg > 0) & (grade != rg)
        n_flag = int(flagged.sum())
        if n_flag == 0:
            return {"step_m": FINE_CELL, "flagged_cells": 0,
                    "confirmed_cells": 0, "edge_cells": 0,
                    "unresolvable_cells": 0, "confirmed_m2": 0}
        fa = _assignment_grid(ctx, cell=FINE_CELL)
        if fa is None:
            return None
        fg, focc = fa
        frg = _rendered_grid(ctx.get("png_path"), ctx["half_w"],
                             ctx["half_h"], cell=FINE_CELL)
        if frg is None or frg.shape != fg.shape:
            return None
        k = int(round(10.0 / FINE_CELL))
        if fg.shape[0] < grade.shape[0] * k or \
                fg.shape[1] < grade.shape[1] * k:
            return None
        fok = (fg > 0) & ~focc
        confirmed = edge = unres = 0
        ii, jj = np.nonzero(flagged)
        for i, j in zip(ii, jj):
            sub_g = fg[i * k:(i + 1) * k, j * k:(j + 1) * k]
            sub_o = fok[i * k:(i + 1) * k, j * k:(j + 1) * k]
            sub_r = frg[i * k:(i + 1) * k, j * k:(j + 1) * k]
            comp = sub_o & (sub_r > 0)
            nc = int(comp.sum())
            if nc == 0:
                unres += 1
                continue
            agree_share = float((sub_g[comp] == sub_r[comp]).mean())
            if agree_share < 0.5:
                confirmed += 1
            else:
                edge += 1
        return {"step_m": FINE_CELL, "flagged_cells": n_flag,
                "confirmed_cells": confirmed, "edge_cells": edge,
                "unresolvable_cells": unres,
                "confirmed_m2": confirmed * 100}
    except Exception:
        return None


def _render_sampling(ctx, grade, occ):
    """渲染后采样复核：指派分区 vs PNG 采样逐格比对。
    分母口径：指派为最上层且渲染已判级的格（非植被压盖格
    剔除、单列）。返回 dict 或 None。"""
    png = ctx.get("png_path")
    if not png or grade is None:
        return None
    try:
        rg = _rendered_grid(png, ctx["half_w"], ctx["half_h"])
        if rg is None or rg.shape != grade.shape:
            return None
        assign_ok = (grade > 0) & ~occ
        both = assign_ok & (rg > 0)
        n_both = int(both.sum())
        if n_both == 0:
            return None
        agree = float((grade[both] == rg[both]).mean())
        per = {}
        for code in range(1, 8):
            m = assign_ok & (grade == code) & (rg > 0)
            tot = int(m.sum())
            if tot == 0:
                continue
            per[_CODE_NAME[code]] = {
                "cells": tot,
                "agree": round(float((rg[m] == code).mean()), 4),
                "assign_m2": int(
                    (assign_ok & (grade == code)).sum()) * 100}
        flows = []
        for c in range(1, 8):
            for d in range(1, 8):
                if c == d:
                    continue
                v = int((assign_ok & (grade == c)
                         & (rg == d)).sum())
                if v:
                    flows.append({"from": _CODE_NAME[c],
                                  "to": _CODE_NAME[d],
                                  "m2": v * 100})
        flows.sort(key=lambda f: -f["m2"])

        def _comp(g):
            return {_CODE_NAME[c]: int((g == c).sum()) * 100
                    for c in range(1, 8) if (g == c).any()}

        out = {"agree_total": round(agree, 4),
               "cells_both": n_both,
               "occluded_m2": int(occ.sum()) * 100,
               "per_grade": per, "flows": flows[:8],
               "assign_m2": _comp(np.where(assign_ok, grade, 0)),
               "render_m2": _comp(rg)}
        fine = _fine_recheck(ctx, grade, occ, rg)
        if fine is not None:
            out["fine_recheck"] = fine
        return out
    except Exception:
        return None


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
         f"顶部信息带「比例尺 1:{ctx['scale']}」+ 图内 0-300 m 比例尺条"),
        ("等高距标注", "有",
         f"顶部信息带标注等高距 {ctx['interval']:g} 米"),
        ("磁北线与北标", "有",
         f"磁北线（{ctx.get('north_color', '#009EE0')}）+ 图内"
         "右上角无框北标，均为程序固定绘制"),
        ("磁偏角注记", "有",
         f"顶部信息带「磁偏角 {ctx['decl_deg']:+.1f}°」（{ctx['decl_src']}）"),
        ("数据来源说明", "有",
         "页脚：© OpenStreetMap contributors (ODbL)；高程 "
         + ("HRDEM（NRCan LiDAR）" if ctx["elev_source"] == "hrdem"
            else "Copernicus DEM GLO-30" if ctx["elev_source"] == "glo30"
            else "SRTM via OpenTopoData")),
        ("高程精度等级", "有",
         "竞赛级（HRDEM 1 m LiDAR DTM）"
         if ctx["elev_source"] == "hrdem" else
         "地形示意级（30 m 级数据：等高线与地貌符号仅示意，"
         "不得作竞赛用图的地形依据）"),
        ("图纸尺寸", "有" if ctx.get("paper") else "未记录",
         (f"{ctx['paper']['sheet_mm'][0]}×"
          f"{ctx['paper']['sheet_mm'][1]} mm（最小标准纸 "
          f"{ctx['paper']['fit']}{ctx['paper']['orientation']}向；"
          "图纸随图幅推导、比例尺未为填页改动）")
         if ctx.get("paper") else "—"),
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
    # 植被等级面积构成：主口径 = 渲染分区（v6.41，10 m 格
    # 按渲染 z 语义合成指派分区、非植被压盖剔除，与图面
    # 构成一致）；跨层叠加近似和（OSM 面 + 林冠记录直接
    # 相加、重叠重复计入）降为对照口径 layersum 并列存
    # 档——审计实测近似和对 405 高估约 3.6 倍（对分区），
    # 不再静默当图面构成用。分区计算失败时回退近似和，
    # 并在 vegetation_grades_caliber 如实标注口径。
    veg_layersum = {}
    for kind, poly in ctx["areas"]:
        if kind in VEG_KINDS:
            veg_layersum[kind] = veg_layersum.get(kind, 0.0) \
                + _a(poly)
    canopy_total = 0.0
    for rec in ctx["canopy_records"]:
        veg_layersum[rec["kind"]] = \
            veg_layersum.get(rec["kind"], 0.0) + rec["area"]
        canopy_total += rec["area"]
    _grid_pair = _assignment_grid(ctx)
    _partition = _partition_m2(*_grid_pair) \
        if _grid_pair is not None else None
    if _partition is not None:
        veg_area = _partition
        _veg_caliber = ("渲染分区口径（10 m 格按绘制顺序合成、"
                        "非植被压盖剔除）")
    else:
        veg_area = veg_layersum
        _veg_caliber = ("跨层近似和口径（分区计算失败回退；"
                        "OSM 面与林冠记录跨层重叠未做扣除）")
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
    # ---------- 3a2. 植被先验点火率与语境（v6.39） ----------
    # 数据通道（已查清）：主流程组装的 ctx 不含 apply_vegdb 的
    # stats（orienteering_map.py 的 _qctx 未传 _veg_stats，本
    # 模块不改主流程）——但 ctx["canopy_records"] 正是
    # apply_vegdb 就地更新过的同一批记录对象，v6.39 起每条
    # 记录带 context / prior_ignited / cap_applied /
    # context_defaulted 字段，故点火率与三语境面数可由记录
    # 直接派生（通道 = canopy_records 记录字段）。若 ctx 另
    # 带 veg_stats（未来主流程接通时），优先用 stats 原值。
    # 两条通道都缺失时如实标注未接通，不臆造数字。
    _veg_prior = None
    _vs = ctx.get("veg_stats") or ctx.get("_veg_stats")
    _recs = ctx.get("canopy_records") or []
    if isinstance(_vs, dict) and _vs.get("stands"):
        _veg_prior = {
            "channel": "ctx.veg_stats（apply_vegdb stats 直传）",
            "ignition": int(_vs.get("ignition", 0)),
            "stands": int(_vs.get("stands", 0)),
            "ignition_rate": _vs.get("ignition_rate"),
            "context_counts": _vs.get("context_counts") or {},
            "context_defaulted": int(
                _vs.get("context_defaulted", 0)),
            "cap_applied": int(_vs.get("cap_applied", 0)),
            "gate_failures": _vs.get("gate_failures"),
        }
    elif _recs and any("context" in r for r in _recs):
        _ign = 0
        _ccounts = {}
        _cdef = _ccap = 0
        for _r in _recs:
            _ccounts[_r.get("context", "未分区")] = \
                _ccounts.get(_r.get("context", "未分区"), 0) + 1
            if "prior_ignited" in _r:
                _ign += 1 if _r.get("prior_ignited") else 0
            elif (_r.get("db") or {}).get("grade_min") is not None \
                    and not _r.get("field_override"):
                _ign += 1
            _cdef += 1 if _r.get("context_defaulted") else 0
            _ccap += 1 if _r.get("cap_applied") else 0
        _veg_prior = {
            "channel": "canopy_records 记录字段（context / "
                       "prior_ignited，apply_vegdb 就地写入）",
            "ignition": _ign, "stands": len(_recs),
            "ignition_rate": round(_ign / len(_recs), 4)
            if _recs else 0.0,
            "context_counts": _ccounts,
            "context_defaulted": _cdef, "cap_applied": _ccap,
            "gate_failures": None,
        }
    if _veg_prior is not None:
        _cc_str = "、".join(
            f"{k} {v} 面" for k, v in
            (_veg_prior["context_counts"] or {}).items())
        notes.append(
            f"植被先验点火率（v6.39）：{_veg_prior['ignition']}"
            f"/{_veg_prior['stands']} 面"
            f"（{_veg_prior['ignition_rate']:.0%}，任一先验点火"
            f"：库先验/BEC 链/地形部位/公园语境）；三语境面数："
            f"{_cc_str}；语境默认定级 "
            f"{_veg_prior['context_defaulted']} 面、408 断言封顶 "
            f"{_veg_prior['cap_applied']} 面（数据通道："
            f"{_veg_prior['channel']}）")
        if _veg_prior["ignition"] == 0 and _veg_prior["stands"]:
            warnings.append(
                "植被先验点火率为 0：先验未点火，定级仍由冠层"
                "结构顶替（v6.39 验收红线，见设计总纲第一节）")
    elif _recs:
        notes.append(
            "植被先验点火率（v6.39）：未接通——ctx 未提供 "
            "veg_stats 且 canopy_records 无 v6.39 语境字段，"
            "本报告不臆造点火率（接通方式：apply_vegdb 在记录"
            "上写入 context/prior_ignited 后重跑，或主流程把 "
            "_veg_stats 放入 mapqc 的 ctx）")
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
            f"路迹明显程度未知的小径链 {ctx['weak_paths_n']} 条"
            "（v6.37 按链合并、带机器预判）已列入核勘清单；"
            "图面按类别常态符号绘制（「疑似路径」符号级退役）")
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

    # ---------- 符号压盖（点符号落入建筑/水面内） ----------
    # 压盖 = 点符号与面符号在同一位置叠画，图面互相污染
    # （Lijian 2026-11-16 列为可读性治理项）。目标 0；非 0
    # 只告警不拦截（个别符号如建筑内泉眼属合法表达，由
    # 人工在编辑器取舍）。
    _overlap = None
    try:
        from shapely.geometry import Point as _QP2
        from shapely.ops import unary_union as _uu2
        _blds = ctx.get("buildings") or []
        _wats = [p for k, p in (ctx.get("areas") or [])
                 if k == "water"]
        _bu2 = _uu2(_blds) if _blds else None
        _wu2 = _uu2(_wats) if _wats else None
        _in_b = _in_w = 0
        _in_b_kinds = {}
        for _px3, _py3, _pk in (ctx.get("points") or []):
            _pt3 = _QP2(_px3, _py3)
            if _bu2 is not None and _bu2.contains(_pt3):
                _in_b += 1
                _in_b_kinds[_pk] = _in_b_kinds.get(_pk, 0) + 1
            elif _wu2 is not None and _wu2.contains(_pt3):
                _in_w += 1
        _overlap = {"points_in_buildings": _in_b,
                    "points_in_water": _in_w,
                    "in_building_kinds": _in_b_kinds}
        if _in_b or _in_w:
            warnings.append(
                f"点符号压盖：{_in_b} 个点符号落在建筑面内"
                f"（{_in_b_kinds}）、{_in_w} 个落在水面内"
                f"——符号叠画污染图面，建议编辑时取舍或移位")
    except Exception as _e:
        _overlap = {"error": f"{type(_e).__name__}: {_e}"}
        notes.append(
            f"点符号压盖检查未完成：{type(_e).__name__}: {_e}"
            "（该项未验证）")

    # ---------- 3e. 渲染/指派一致性（v6.41） ----------
    # 几何预检 = 风险登记（note 级）：矩阵面与填孔盖印暴露
    # 在渲染保孔后不再等于实际盖印，但面还在、暴露量还在，
    # 渲染一旦回归外环填充即按此量级洗色，故逐框登记。
    # 采样复核 = 实际裁决（warning 级）：阈值按审计口径
    # 总一致率 <97% / 单级 <90% / 单向流 >图框 1%。单级
    # 告警只对指派面积 ≥图框 1% 的等级启用——407/409 为
    # 薄面/纹理级，10 m 格采样极限低（审计实测其未判级
    # 主因是溪岸窄带混格、非盖印），逐级数字照常入表、
    # 由总一致率与单向流规则兜底，避免哨兵常鸣。
    _render_consistency = None
    _rc_err = None
    try:
        _pre = _render_precheck(ctx)
        try:
            _sampling = _render_sampling(
                ctx, _grid_pair[0], _grid_pair[1]) \
                if _grid_pair is not None else None
        except Exception as _e2:
            # 采样失败不得连坐几何预检，更不得静默（v6.42 修
            # 评审 P0：一致性检查异常被吞、报告假装通过）——
            # 记名进 JSON 并升为告警。
            _sampling = None
            _rc_err = f"sampling: {type(_e2).__name__}: {_e2}"
            warnings.append(
                f"渲染/指派采样复核未完成：{_rc_err}——该项"
                "未验证，不得视为通过")
        _render_consistency = {
            "geometry_precheck": _pre, "sampling": _sampling}
        if _pre is not None:
            _mf = _pre["matrix_faces"]
            if _mf:
                _mf_str = "；".join(
                    f"{f['code']}（序位 {f['order']}、孔 "
                    f"{f['holes']} 个、外环 "
                    f"{f['exterior_m2'] / 10000:.1f} ha、盖印暴露 "
                    f"{f['stamp_m2'] / 10000:.1f} ha）"
                    for f in _mf)
                notes.append(
                    f"渲染一致性几何预检（v6.41）：矩阵面 "
                    f"{len(_mf)} 张——{_mf_str}；带孔冠层面共 "
                    f"{_pre['holed_faces']} 张，填孔盖印暴露合计 "
                    f"{_pre['stamp_total_m2'] / 10000:.1f} ha"
                    "（渲染已按复合路径保孔，此为风险登记；"
                    "实际一致性以采样复核为准）")
            elif _pre["holed_faces"]:
                notes.append(
                    f"渲染一致性几何预检（v6.41）：带孔冠层面 "
                    f"{_pre['holed_faces']} 张、无矩阵面，填孔"
                    f"盖印暴露 "
                    f"{_pre['stamp_total_m2'] / 10000:.2f} ha"
                    "（渲染已保孔，风险登记）")
        if _sampling is not None:
            _sm = _sampling
            notes.append(
                f"渲染/指派采样复核（v6.41）：双判格 "
                f"{_sm['cells_both']} 个，总一致率 "
                f"{_sm['agree_total']:.1%}（阈值 97%）；非植被"
                f"压盖剔除 {_sm['occluded_m2'] / 10000:.1f} ha")
            _fr = _sm.get("fine_recheck")
            if _fr is not None and _fr.get("flagged_cells"):
                notes.append(
                    f"细网格复核（v6.42，{_fr['step_m']:g} m 子格）："
                    f"10 m 不一致 {_fr['flagged_cells']} 格中，"
                    f"确认真不一致 {_fr['confirmed_cells']} 格"
                    f"（{_fr['confirmed_m2'] / 10000:.2f} ha）、"
                    f"边缘效应 {_fr['edge_cells']} 格、细格不可判 "
                    f"{_fr['unresolvable_cells']} 格——边缘效应格"
                    "不作渲染回归证据")
            if _sm["agree_total"] < 0.97:
                warnings.append(
                    f"渲染/指派一致性异常：总一致率 "
                    f"{_sm['agree_total']:.1%} < 97%——图面等级"
                    "与定级分区不符（疑渲染盖印回归），请对照 "
                    "mapqc JSON 的 render_consistency 交叉表")
            for _nm, _ent in _sm["per_grade"].items():
                if _ent["assign_m2"] >= 0.01 * map_area \
                        and _ent["agree"] < 0.90:
                    warnings.append(
                        f"渲染/指派一致性异常：{_nm} 级一致率 "
                        f"{_ent['agree']:.1%} < 90%（指派 "
                        f"{_ent['assign_m2'] / 10000:.1f} ha）")
            for _fl in _sm["flows"]:
                if _fl["m2"] > 0.01 * map_area:
                    warnings.append(
                        f"渲染/指派单向错位流：指派 {_fl['from']} "
                        f"被渲染成 {_fl['to']} 共 "
                        f"{_fl['m2'] / 10000:.1f} ha（>图框 1%）"
                        "——疑单向盖印，请对照交叉表定位")
        elif ctx.get("png_path"):
            notes.append(
                "渲染/指派采样复核（v6.41）：未完成（PNG 缺失"
                "或采样失败），仅几何预检可用")
    except Exception as _e:
        _render_consistency = None
        _rc_err = f"{type(_e).__name__}: {_e}"
        warnings.append(
            f"渲染一致性检查未完成：{_rc_err}——几何预检/采样"
            "复核未能跑完，该项未验证，不得视为通过（原因记入"
            " mapqc JSON 的 render_consistency_error）")
    if _render_consistency is not None and _rc_err:
        _render_consistency["errors"] = _rc_err

    # ---------- 组装 ----------
    level_counts = {}
    if ctx.get("road_levels"):
        from collections import Counter as _Counter
        level_counts = dict(_Counter(ctx["road_levels"]))

    # ---------- 3c. 磁北线方向一致性（v6.40 数值断言）----
    # 不只声称构造保证：以磁偏角 δ 为真值方向数值验证——
    # 从图心沿真方位 δ（磁北向）走 100 m 的测地终点，经本
    # 图 Projector 投影后应落在图面正上方（偏离竖直 ≈0）；
    # 沿真北（方位 0）的终点投影方向应为 −δ。旋转符号错误
    # 会表现为 ≈2δ 的偏差。每框例行报告。
    _north = None
    try:
        if ctx.get("proj") is not None \
                and ctx.get("decl_deg") is not None:
            import math as _m2
            from pyproj import Geod as _Geod
            _g = _Geod(ellps="WGS84")
            _decl = float(ctx["decl_deg"])
            _x0, _y0 = ctx["proj"](ctx["lat"], ctx["lon"])
            # 量测距离取 100 m：500 m 弦向角会吃测地线曲率
            # 与投影收敛的伪差（Downtown 实测 0.058°，同期
            # 真北向角恰为 −δ 证明旋转本身无误），100 m 处
            # 伪差降至 ~0.01° 量级、不掩盖真误差（符号错误
            # 仍表现为 ≈2δ）。
            _lon2, _lat2, _ = _g.fwd(ctx["lon"], ctx["lat"],
                                     _decl, 100.0)
            _x1, _y1 = ctx["proj"](_lat2, _lon2)
            _ang_mag = abs(_m2.degrees(
                _m2.atan2(_x1 - _x0, _y1 - _y0)))
            _lon3, _lat3, _ = _g.fwd(ctx["lon"], ctx["lat"],
                                     0.0, 100.0)
            _x2, _y2 = ctx["proj"](_lat3, _lon3)
            _ang_true = _m2.degrees(_m2.atan2(_x2 - _x0,
                                              _y2 - _y0))
            # 判据口径（v6.40 实测修正）：旋转正确性看真北向
            # 等式——真北向投影角应恰为 −δ（符号错误会差
            # 2δ）。磁北向弦向偏离竖直的 ~0.06° 与量测距离
            # 无关，是 Projector 球面常数（kx/ky）的方向畸
            # 变（各框实测 0.057–0.058°，纸面 ≤0.1 mm 量
            # 级），单列报告、不作旋转误差。
            _rot_err = abs(_ang_true + _decl)
            _north = {
                "decl_deg": round(_decl, 3),
                "rotation_error_deg": round(_rot_err, 4),
                "magnetic_ray_dev_from_vertical_deg":
                    round(_ang_mag, 4),
                "projection_direction_distortion_deg":
                    round(_ang_mag, 4),
                "true_ray_angle_deg": round(_ang_true, 3),
                "true_ray_expected_deg": round(-_decl, 3)}
            if _rot_err > 0.01:
                warnings.append(
                    f"磁北线方向一致性异常：真北向投影角 "
                    f"{_ang_true:+.3f}° 与期望 {-_decl:+.3f}° 差 "
                    f"{_rot_err:.3f}°（阈值 0.01°）")
            else:
                notes.append(
                    f"磁北线方向一致性（v6.40 数值断言）：磁偏角 "
                    f"{_decl:+.2f}°，真北向投影角 "
                    f"{_ang_true:+.3f}°（期望 {-_decl:+.3f}°，"
                    f"旋转误差 {_rot_err:.4f}°）；磁北向偏离竖直 "
                    f"{_ang_mag:.3f}° 系投影常数方向畸变"
                    "（≤0.15°、纸面 ≤0.1 mm 量级），非旋转误差")
    except Exception as _e:
        notes.append(f"磁北线方向一致性未验（{_e}）")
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
        "vegetation_grades_layersum_m2": {
            k: round(v) for k, v in veg_layersum.items()},
        "vegetation_grades_caliber": _veg_caliber,
        "render_consistency": _render_consistency,
        "render_consistency_error": _rc_err,
        "vegetation_prior": _veg_prior,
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
        "symbol_overlap": _overlap,
        "north_consistency": _north,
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
    lines += ["", f"【植被定级构成】（{_veg_caliber}；跨层近似和"
              "对照值见 JSON 的 "
              "vegetation_grades_layersum_m2）"]
    if veg_total > 0:
        for kind in VEG_KINDS:
            if veg_area.get(kind):
                lines.append(
                    f"  {VEG_LABEL[kind]}：{veg_area[kind]:.0f} m²"
                    f"（占植被 {veg_area[kind] / veg_total:.0%}）")
    else:
        lines.append("  本图无植被面")
    if _veg_prior is not None:
        _cc_str = "、".join(
            f"{k} {v} 面" for k, v in
            (_veg_prior["context_counts"] or {}).items())
        lines.append(
            f"  先验点火（v6.39）：{_veg_prior['ignition']}/"
            f"{_veg_prior['stands']} 面"
            f"（点火率 {_veg_prior['ignition_rate']:.0%}）；"
            f"三语境：{_cc_str}；语境默认定级 "
            f"{_veg_prior['context_defaulted']} 面；408 断言"
            f"封顶 {_veg_prior['cap_applied']} 面")
        lines.append(f"  数据通道：{_veg_prior['channel']}")
    elif _recs:
        lines.append(
            "  先验点火（v6.39）：未接通（ctx 无 veg_stats 且"
            "林冠记录无语境字段，详见备注）")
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
    lines += ["", "【渲染/指派一致性】（v6.41，审计口径产品化："
              "几何预检登记风险、采样复核裁决）"]
    _rc = _render_consistency or {}
    _pre2 = _rc.get("geometry_precheck")
    _sm2 = _rc.get("sampling")
    if _pre2 is not None:
        if _pre2["matrix_faces"]:
            for _f2 in _pre2["matrix_faces"]:
                lines.append(
                    f"  矩阵面：{_f2['code']}（冠层序位 "
                    f"{_f2['order']}、孔 {_f2['holes']} 个、外环 "
                    f"{_f2['exterior_m2'] / 10000:.1f} ha、填孔"
                    f"盖印暴露 {_f2['stamp_m2'] / 10000:.1f} ha）")
        lines.append(
            f"  几何预检：带孔冠层面 {_pre2['holed_faces']} 张，"
            f"填孔盖印暴露合计 "
            f"{_pre2['stamp_total_m2'] / 10000:.1f} ha（渲染已"
            "按复合路径保孔，暴露为风险登记）")
    else:
        lines.append("  几何预检：未完成")
    if _sm2 is not None:
        lines.append(
            f"  采样复核：双判格 {_sm2['cells_both']} 个，总"
            f"一致率 {_sm2['agree_total']:.1%}（阈值 97%）；"
            f"非植被压盖剔除 "
            f"{_sm2['occluded_m2'] / 10000:.1f} ha")
        for _nm2, _ent2 in sorted(_sm2["per_grade"].items()):
            lines.append(
                f"    {_nm2}：一致率 {_ent2['agree']:.1%}"
                f"（指派 {_ent2['assign_m2'] / 10000:.1f} ha）")
        for _fl2 in _sm2["flows"][:3]:
            if _fl2["m2"] >= 3000:
                lines.append(
                    f"    错位流 {_fl2['from']}→{_fl2['to']}："
                    f"{_fl2['m2'] / 10000:.1f} ha")
    else:
        lines.append("  采样复核：未完成（PNG 缺失或采样失败）")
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
