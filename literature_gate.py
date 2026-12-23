# -*- coding: utf-8 -*-
"""文献引擎判级门（2026-12-20 接入生成器）。

Lijian 问：「文献方法在引擎外，生成器没用上。为什么不加进
判级门加进引擎生成器用上？」本模块把合并文献引擎
（merged_literature_engine，GPT 骨架 + Claude 部件，Finch
合并；系数 2026-12-19 成图反向校准冻结：density 0.60 /
slope 0.30 / roughness 0.50 / thresholds (0.20,0.60,0.70) /
AOA factor 1.6）接进生成器的未知面判级门
（lidar_lowband.infer_exposed_grades）。

接法（通用机制，不按地点分叉，系数冻结不调）：
1. 判级单元 = 27 m 块（小面整面），与放松判级同尺度；
   每块按 identity-frames v4 协议组 cell：
   low_veg_density = band/(band+gnd)（低带回波占到达低层
   回波份额，去冠层稀释；0.3-2 m 身体带代行 0.85-1.2 m
   子层，如实声明）、vegetation roughness =
   clip(1.5*std(逐 1 m 格 band/(band+gnd+1)),0,1)（过涂
   修复口径，DTM 粗糙度地形污染不用）、slope = DTM 坡度、
   canopy_occupancy = 3 m 格 maxh>=6 m 占比、
   occlusion = canopy*(1-min(1,地面密度/0.15))。
2. 连续速度比 speed = 1 - 0.60*density - 0.30*slope/90
   - 0.50*roughness（合并引擎 raw_speed，lambda=0 不做
   仿射增益），按 thresholds 落 405/406/408/410 档。
3. 能见度 visibility：无独立能见度证据，如实填 unknown，
   走合并引擎 conservative_variant —— 按 poor 变体落
   406/408（不伪造 407/409），visibility_assumed 面积
   单独记账，层级 candidate 不是 verified。407/409 须等
   真能见度证据（实勘/独立观测）才产生。
4. AOA/校准参照 = 本帧露头块（point_density>=3 且
   occlusion<=0.75）自参照域样本；2026-12-22 参照域扩到
   全帧冠层块（调用方传 reference_cells），不只未知面
   自身——未知面子集作参照会把本帧正常林地特征判超域
   （处理中丢失）。identity-frames v4 先例：
   predicted=observed=raw speed，只作适用域参照、不是
   训练标签；成图不作输入）。AOA 外/reject 块退浅蓝
   待勘（2026-12-21 Finch 意见、Lijian「着你的意见」）：
   超适用域的速度数不作落级证据，reject 原因逐项记账。
   速度档 405 只作 provisional 候选（forest_provisional
   浅蓝呈现、单列账），不进已确认白——ISSprOM 405 是
   典型开阔可跑林的身份断言，速度推断不是确认证据。
5. 封顶 408：速度档 410 降 408 落图并记账（410 仍须
   正面证据/实勘，与放松判级同口径）。
6. green_ground 身份下限 406 保留（正射已认植被地面）。

诚实边界：系数是 QE 成图反向校准的桌面值、未经实地
样段标定（M6 75 点未做）；能见度全 unknown，406/408
是保守变体不是能见度实测；AOA 自参照只查域外异常，
不证明迁移精度。
"""
from __future__ import annotations

import math

import numpy as np

import merged_literature_engine as _merged

# 冻结系数（合并引擎 Config 默认值即 2026-12-19 校准值；
# 此处显式写出，防默认值漂移时静默改口径）
GATE_CONFIG = {
    "density_penalty": 0.60,
    "slope_penalty": 0.30,
    "roughness_penalty": 0.50,
    "thresholds": (0.20, 0.60, 0.70),
    "aoa_threshold_factor": 1.6,
    "calibration_lambda": 0.0,
    "visibility_unknown_policy": "conservative_variant",
    "canopy_zero_green_gate": True,
}

SYMBOL_KIND = {"405": "forest", "406": "veg_slow",
               "407": "under_slow", "408": "veg_walk",
               "409": "under_fight", "410": "veg_fight"}
KIND_GRADE = {"forest": 405, "veg_slow": 406, "under_slow": 407,
              "veg_walk": 408, "under_fight": 409,
              "veg_fight": 410}


def _mask(grid, poly_en):
    """真北面 -> (mask, iy0, ix0) 1 m 格掩膜（同 unit_feats 口径）。"""
    from PIL import Image, ImageDraw
    from shapely.geometry import MultiPolygon, Polygon

    minx, miny, maxx, maxy = poly_en.bounds
    iy0, iy1, ix0, ix1 = grid._win1(minx, maxx, miny, maxy)
    if iy1 <= iy0 or ix1 <= ix0:
        return None, 0, 0
    w, h = ix1 - ix0, iy1 - iy0
    img = Image.new("1", (w, h), 0)
    dr = ImageDraw.Draw(img)
    g = grid.g_half

    def px(e, n):
        return (e + g - ix0, (g - n) - iy0)

    parts = (list(poly_en.geoms)
             if isinstance(poly_en, MultiPolygon) else [poly_en])
    for p in parts:
        if isinstance(p, Polygon) and not p.is_empty:
            dr.polygon([px(e, n) for e, n in p.exterior.coords],
                       fill=1)
            for ring in p.interiors:
                dr.polygon([px(e, n) for e, n in ring.coords],
                           fill=0)
    mask = np.asarray(img, dtype=bool)
    if not mask.any():
        return None, 0, 0
    return mask, iy0, ix0


def _slope_deg_grid(grid):
    """DTM3 坡度（度）格，缓存于 grid 对象。"""
    cached = getattr(grid, "_lit_slope_deg", None)
    if cached is not None:
        return cached
    if grid.dtm3 is None:
        return None
    dtm = np.where(grid.dtm3 > -900, grid.dtm3, np.nan)
    fill = float(np.nanmean(dtm)) if np.isfinite(dtm).any() else 0.0
    gy, gx = np.gradient(np.nan_to_num(dtm, nan=fill), grid.d_step)
    slope = np.degrees(np.arctan(np.hypot(gx, gy)))
    grid._lit_slope_deg = slope
    return slope


def aggregate_cell(grid, poly_en, cell_id, area_m2):
    """一块/一面（真北坐标）-> 合并引擎 cell dict；无采样返回 None。

    特征协议 = identity-frames v4（见模块头）。area_m2 为几何
    面积（记账口径），密度分母用掩膜格数（采样口径）。
    """
    mask, iy0, ix0 = _mask(grid, poly_en)
    if mask is None:
        return None
    h, w = mask.shape
    band = grid.band[iy0:iy0 + h, ix0:ix0 + w][mask].astype(float)
    tot = grid.tot[iy0:iy0 + h, ix0:ix0 + w][mask].astype(float)
    gnd = grid.gnd[iy0:iy0 + h, ix0:ix0 + w][mask].astype(float)
    ncells = float(mask.sum())
    nb, nt, ng = float(band.sum()), float(tot.sum()), float(gnd.sum())
    if nt <= 0 or (nb + ng) < 4:
        return None
    low = nb / (nb + ng)
    ground_occ = ng / (nb + ng)
    share_std = float(np.std(band / (band + gnd + 1.0)))
    rough_veg = min(1.0, 1.5 * share_std)
    # 冠层占据 + 坡度：3 m 格窗口（d_half/d_step 帧）
    canopy = 0.0
    slope_deg = 0.0
    if grid.maxh3 is not None or grid.dtm3 is not None:
        minx, miny, maxx, maxy = poly_en.bounds
        d, st = grid.d_half, grid.d_step
        j0 = max(0, int((minx + d) / st))
        j1 = min(int(2 * d / st), int((maxx + d) / st) + 1)
        i0 = max(0, int((d - maxy) / st))
        i1 = min(int(2 * d / st), int((d - miny) / st) + 1)
        if grid.maxh3 is not None and i1 > i0 and j1 > j0:
            mh = grid.maxh3[i0:i1, j0:j1]
            mh = mh[np.isfinite(mh) & (mh > -900)]
            if mh.size:
                canopy = float((mh >= 6.0).mean())
        slope_grid = _slope_deg_grid(grid)
        if slope_grid is not None and i1 > i0 and j1 > j0:
            sl = slope_grid[i0:i1, j0:j1]
            if sl.size:
                slope_deg = float(np.mean(sl))
    pdens = nt / ncells
    gdens = ng / ncells
    occlusion = min(1.0, max(0.0, canopy * (1.0 - min(1.0, gdens / 0.15))))
    cx, cy = poly_en.centroid.x, poly_en.centroid.y
    return {
        "id": str(cell_id),
        "area_m2": float(area_m2),
        "canopy_occupancy": min(1.0, canopy),
        "understory_occupancy": min(1.0, low),
        "ground_occupancy": min(1.0, ground_occ),
        "low_veg_density_085_120": min(1.0, low),
        "slope_deg": min(90.0, slope_deg),
        "roughness_m": rough_veg,
        "point_density": pdens,
        "occlusion_risk": occlusion,
        # 无独立能见度证据：unknown -> conservative_variant
        # 按 poor 落 406/408 并记 visibility_assumed，不伪造 good
        "visibility": "unknown",
        "identity": "forest",
        "_x": float(cx), "_y": float(cy),
        "_coverage": float((tot > 0).mean()),
        "_cells": int(ncells),
    }


def _reference_samples(cells):
    """AOA 自参照域样本（identity-frames v4 先例）：露头块
    predicted=observed=raw speed，只作适用域参照。"""
    cfg = _merged.Config(**GATE_CONFIG)
    exposed = [c for c in cells
               if c["point_density"] >= 3
               and c["occlusion_risk"] <= 0.75]
    exposed.sort(key=lambda c: c["low_veg_density_085_120"])
    if len(exposed) > 240:
        step = max(1, len(exposed) // 240)
        exposed = exposed[::step][:240]
    samples = []
    for c in exposed:
        pred = max(0.0, min(1.0,
                            1 - cfg.density_penalty
                            * c["low_veg_density_085_120"]
                            - cfg.slope_penalty * c["slope_deg"] / 90
                            - cfg.roughness_penalty * c["roughness_m"]))
        samples.append({
            "predicted_speed_ratio": pred,
            "observed_speed_ratio": pred,
            "block_id": f"{int(c['_x'] // 100)}:{int(c['_y'] // 100)}",
            "x": c["_x"], "y": c["_y"],
            "features": {
                "low_veg_density_085_120":
                    c["low_veg_density_085_120"],
                "slope_deg": c["slope_deg"],
                "roughness_m": c["roughness_m"],
            },
        })
    return samples


def _speed_band_symbol(speed, visibility="poor"):
    """速度比 -> 符号（合并引擎 M5 同口径，thresholds 冻结）。"""
    lo, mid, hi = GATE_CONFIG["thresholds"]
    if speed < lo:
        return "410"
    if speed < mid:
        return "409" if visibility == "good" else "408"
    if speed < hi:
        return "407" if visibility == "good" else "406"
    return "405"


def grade_cells(cells, reference_cells=None):
    """cells（aggregate_cell 产出）-> (results, stats)。

    results 与 cells 同序，每项 dict：kind（落图 kind，封顶
    408）、symbol（文献引擎符号）、speed_ratio、layer
    （verified/candidate/reject_fallback）、reject_reasons、
    visibility_assumed、uncertainty、aoa_di。
    reject 块按速度档落 candidate 级（放松裁定），原因记账。
    """
    if not cells:
        return [], {"cells": 0}
    clean = [{k: v for k, v in c.items() if not k.startswith("_")}
             for c in cells]
    payload = {"cells": clean,
               "calibration_samples": _reference_samples(reference_cells or cells),
               "config": dict(GATE_CONFIG)}
    res = _merged.run_engine(payload)
    by_id = {r["id"]: r for r in res["cells"]}
    layers = {}
    for lay, rows in (res.get("layers") or {}).items():
        for r in rows:
            layers[r["id"]] = lay
    out = []
    stats = {
        "engine": "merged_literature_engine (GPT skeleton + "
                  "Claude parts, Finch merged)",
        "config": {k: (list(v) if isinstance(v, tuple) else v)
                   for k, v in GATE_CONFIG.items()},
        "cells": len(cells),
        "reference_samples": len(payload["calibration_samples"]),
        "aoa_threshold": (res.get("aoa") or {}).get("threshold"),
        "visibility": "unknown (no independent evidence) -> "
                      "conservative poor variant 406/408, "
                      "candidate layer",
        "layer_m2": {},
        "symbol_m2": {},
        "reject_reason_m2": {},
        "visibility_assumed_m2": 0.0,
        "capped_410_to_408_m2": 0.0,
        "pending_reject_m2": 0.0,
        "provisional_405_m2": 0.0,
        "speed_ratio_area_weighted_mean": None,
    }
    speed_area = 0.0
    total_area = 0.0
    for c in cells:
        r = by_id[c["id"]]
        area = float(c["area_m2"])
        speed = r.get("calibrated_speed_ratio")
        if speed is None:
            speed = r.get("raw_speed_ratio") or 0.0
        symbol = r.get("symbol")
        reasons = list(r.get("reject_reasons") or [])
        layer = layers.get(c["id"], "candidate")
        pending = False
        if symbol in (None, "REJECT") or reasons:
            # 超域/reject：速度数不作证据，退浅蓝待勘。
            pending = True
            layer = "reject_pending"
            stats["pending_reject_m2"] += area
            symbol = "REJECT_PENDING"
        kind = "veg_pending" if pending else SYMBOL_KIND.get(symbol, "veg_slow")
        if kind == "forest":
            # 速度推断 405 != 已确认 405：provisional 单列。
            kind = "forest_provisional"
            stats["provisional_405_m2"] += area
        capped = False
        if kind == "veg_fight":
            kind = "veg_walk"          # 封顶 408，410 须正面证据
            capped = True
            stats["capped_410_to_408_m2"] += area
        if r.get("visibility_assumed_poor"):
            stats["visibility_assumed_m2"] += area
        stats["layer_m2"][layer] = stats["layer_m2"].get(layer, 0.0) + area
        stats["symbol_m2"][symbol] = \
            stats["symbol_m2"].get(symbol, 0.0) + area
        for reason in reasons:
            stats["reject_reason_m2"][reason] = \
                stats["reject_reason_m2"].get(reason, 0.0) + area
        speed_area += speed * area
        total_area += area
        out.append({
            "kind": kind,
            "symbol": symbol,
            "speed_ratio": round(float(speed), 4),
            "layer": layer,
            "reject_reasons": reasons,
            "visibility_assumed": bool(
                r.get("visibility_assumed_poor")),
            "uncertainty": r.get("uncertainty"),
            "aoa_di": r.get("aoa_di"),
            "capped_410": capped,
            "pending": pending,
            "provisional_405": kind == "forest_provisional",
        })
    if total_area > 0:
        stats["speed_ratio_area_weighted_mean"] = round(
            speed_area / total_area, 4)
    for key in ("layer_m2", "symbol_m2", "reject_reason_m2"):
        stats[key] = {k: round(v, 1)
                      for k, v in sorted(stats[key].items())}
    stats["visibility_assumed_m2"] = round(
        stats["visibility_assumed_m2"], 1)
    stats["capped_410_to_408_m2"] = round(
        stats["capped_410_to_408_m2"], 1)
    stats["pending_reject_m2"] = round(stats["pending_reject_m2"], 1)
    stats["provisional_405_m2"] = round(stats["provisional_405_m2"], 1)
    if stats["aoa_threshold"] is not None:
        stats["aoa_threshold"] = round(float(stats["aoa_threshold"]), 4)
    return out, stats
