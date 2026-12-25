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
   参照域 fail-closed（2026-12-23 评审阻断修复）：
   ORIMAP_AOA_REFERENCE=frame（默认，全帧冠层块参照）
   /legacy（旧口径：未知面候选 cell 子集参照，样本
   上限 240，供同输入 A/B）；开关与来源逐 run 进
   stats。frame 模式参照缺失/为空/生成失败/露头样本
   不足，或开关值非法时，具名状态
   AOA_REFERENCE_INVALID，全部候选保持 veg_pending
   并带 reason、面积进 reject 账——禁止
   reference_cells or cells 静默回退自参照（旧代码
   参照生成一失败就换回未知面子集，账上看不见，
   AOA 阈值在无人知晓时换了参照分布）。不抛异常的
   理由：调用链（infer_exposed_grades→终局综合）对
   异常是「整门跳过＋公告」，会丢掉逐面 pending 账
   与参照状态；返回 pending 结果则面积守恒、状态
   进 evidence 账、图面浅蓝待勘，三者都不静默。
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
import os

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

# AOA 参照域开关与 fail-closed 状态（2026-12-23）。
# legacy = 旧口径未知面候选子集参照（_reference_samples
# 上限 240）；frame = 全帧冠层块参照（调用方传
# reference_cells，样本仍经同一露头过滤＋240 上限
# 步进抽样——679 是参照 cell 数、不是样本数，stats
# 两数分列）。默认 frame。
# 参数非独立标定（五项清单4，2026-12-23 补对照）：
# factor 1.6 源于 QE 成图 sweep、200㎡/canopy≥0.2 为
# 扩域工程过滤值，三者均非独立标定值，不得对外宣称
# 通用已验证参数。
# A+C（Lijian 2026-12-24 裁定，AOA-抽样裁定材料）：
# A 定义——参照域=全部露头冠层瓦片（frame 模式池，
# 200㎡/canopy≥0.2 工程过滤维持登记不变）；C 实现——
# low_veg 五分位分层、层内按 roughness 等距、固定
# 240 样本（每层 48），池≤240 全取。旧整数 step 抽样
# 系统性排除高 low_veg 瓦片且池大小锯齿不连续
# （N=479→480 reject 跳变），本批废弃。系数全冻结：
# 速度档、factor 1.6、200/0.2 均不调；1.6 的标定
# 基础（截断样本 regime）已随抽样改变，新 regime 下
# 未验证，须独立样本重估——reject 变小不等于判得对。
AOA_SAMPLING_METHOD = (
    "low_quintile5_roughness_equidistant48_"
    "endpoint_anchored_fixed240")
AOA_SAMPLING_METHOD_ALL = "all_exposed_pool_le240"
AOA_SAMPLE_TARGET = 240
AOA_STRATA = 5
AOA_REFERENCE_ENV = "ORIMAP_AOA_REFERENCE"
AOA_REFERENCE_MODES = ("legacy", "frame")
AOA_REFERENCE_INVALID = "AOA_REFERENCE_INVALID"
# 合并引擎 min_calibration_samples=3 且 aoa_setup 需
# >=2 样本才有阈值；露头过滤后不足 3 即参照无效，
# 不许引擎以 CALIBRATION_INSUFFICIENT 之名把整批
# 判 reject 后再被误读为「超域」——原因必须具名到
# 参照本身。
MIN_REFERENCE_SAMPLES = 3


def aoa_reference_mode(explicit=None):
    """(mode, error)：explicit 优先，其次环境开关，缺省
    frame。非法值返回 (原值小写, 具名错误)，不静默
    回退默认——打错开关与没设开关必须可区分。"""
    raw = explicit
    if raw is None:
        raw = os.environ.get(AOA_REFERENCE_ENV)
    if raw is None or str(raw).strip() == "":
        return "frame", None
    mode = str(raw).strip().lower()
    if mode not in AOA_REFERENCE_MODES:
        return mode, (f"{AOA_REFERENCE_ENV}={raw!r} 非法"
                      f"（只许 legacy|frame）")
    return mode, None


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


def _equidistant_indices(m, k):
    """m 个已排序元素等距取 k 个下标（k>=m 全取）。
    下标 round(i*(m-1)/(k-1))，含首尾、确定性、无随机；
    m>k 时步长>1，下标互不重复。"""
    if k >= m:
        return list(range(m))
    if k <= 1:
        return [0] if m else []
    return [round(i * (m - 1) / (k - 1)) for i in range(k)]


def _strata_quotas(sizes, target=AOA_SAMPLE_TARGET):
    """各层名额（冻结规则，2026-12-24）：基准每层
    target//层数（240/5=48）；某层不足基准时全取该层，
    缺额按层序轮转（0→1→…→4→0…）逐个补给仍有未取
    容量的层，直到补满 target 或全池取尽。确定性、
    无随机。五分位按计数切分时池>240 各层恒>=48，
    缺额分支是防御性冻结规则（层构成异常时行为已定，
    不临场决定），合成测试直接覆盖本函数。"""
    n = len(sizes)
    base = target // n
    quotas = [min(base, m) for m in sizes]
    # target 不能被层数整除的余数同样按层序轮转发放
    # （240/5 无余数，此行只为规则完备）。
    deficit = target - sum(quotas)
    i = 0
    while deficit > 0 and any(quotas[j] < sizes[j]
                              for j in range(n)):
        j = i % n
        if quotas[j] < sizes[j]:
            quotas[j] += 1
            deficit -= 1
        i += 1
    return quotas


def _select_reference_cells(cells):
    """A+C 选样：露头过滤（point_density>=3 且
    occlusion<=0.75，不变）后的池即参照域（A）；
    池<=240 全取；池>240 按 low_veg 升序计数五分位
    切层（层界下标 s*N//5，层大小差至多 1），层内按
    roughness 升序等距取 48 并锚定层 low 端点（C）。排序键带 (low,
    roughness, _x, _y) 全序 tie-break，输入顺序不影响
    结果；确定性、无随机。返回 (selected, meta)。"""
    exposed = [c for c in cells
               if c["point_density"] >= 3
               and c["occlusion_risk"] <= 0.75]
    exposed.sort(key=lambda c: (
        c["low_veg_density_085_120"], c["roughness_m"],
        c.get("_x", 0.0), c.get("_y", 0.0)))
    pool_low = [c["low_veg_density_085_120"]
                for c in exposed]
    meta = {
        "aoa_sampling_method": AOA_SAMPLING_METHOD_ALL,
        "reference_pool_cells": len(cells),
        "reference_exposed_pool": len(exposed),
        "reference_pool_low_min":
            (min(pool_low) if pool_low else None),
        "reference_pool_low_max":
            (max(pool_low) if pool_low else None),
        "aoa_sampling_strata_sizes": None,
        "aoa_sampling_strata_quotas": None,
    }
    if len(exposed) <= AOA_SAMPLE_TARGET:
        selected = exposed
    else:
        n = len(exposed)
        bands = [exposed[s * n // AOA_STRATA:
                          (s + 1) * n // AOA_STRATA]
                 for s in range(AOA_STRATA)]
        quotas = _strata_quotas([len(b) for b in bands])
        selected = []
        for band, quota in zip(bands, quotas):
            ordered = sorted(band, key=lambda c: (
                c["roughness_m"],
                c["low_veg_density_085_120"],
                c.get("_x", 0.0), c.get("_y", 0.0)))
            picks = [ordered[i] for i in
                     _equidistant_indices(len(ordered),
                                          quota)]
            # 层端点锚定：层内 roughness 等距本身不保证
            # 样本 low 恰达层界（roughness 极值格的 low
            # 未必是层极值），样本 low 覆盖全程须是结构
            # 保证而非数据巧合（QE 实池恰好重合、合成
            # 不相关池不重合）。层 low 最小/最大格若未
            # 入选，替换 roughness 名次最近的入选格
            # （并列取靠前者），名额不变、仍近等距。
            # QE dump 量化：base 0.1379->0.1351、reject
            # cell 口径不变（882.6㎡，含封顶口径见报告）。
            if quota >= 2 and len(band) > quota:
                rank = {id(c): i
                        for i, c in enumerate(ordered)}
                for extreme in (band[0], band[-1]):
                    if all(c is not extreme
                           for c in picks):
                        j = min(
                            range(len(picks)),
                            key=lambda t: (
                                abs(rank[id(picks[t])]
                                    - rank[id(extreme)]),
                                t))
                        picks[j] = extreme
            selected.extend(picks)
        meta["aoa_sampling_method"] = AOA_SAMPLING_METHOD
        meta["aoa_sampling_strata_sizes"] = \
            [len(b) for b in bands]
        meta["aoa_sampling_strata_quotas"] = quotas
    sel_low = [c["low_veg_density_085_120"]
               for c in selected]
    meta["reference_samples"] = len(selected)
    meta["reference_sample_low_min"] = \
        (min(sel_low) if sel_low else None)
    meta["reference_sample_low_max"] = \
        (max(sel_low) if sel_low else None)
    return selected, meta


def _reference_samples(cells, return_meta=False):
    """AOA 自参照域样本（identity-frames v4 先例）：露头块
    predicted=observed=raw speed，只作适用域参照。
    选样走 A+C（_select_reference_cells）；return_meta
    时附带抽样账（方法标识/池量/样本 low 覆盖）。"""
    cfg = _merged.Config(**GATE_CONFIG)
    exposed, meta = _select_reference_cells(cells)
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
    if return_meta:
        return samples, meta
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


def _reference_invalid_result(cells, mode, reason,
                              reference_cells_n, samples_n):
    """参照无效：全部候选 pending＋具名账（fail-closed）。

    速度数不产出（speed_ratio=None）：没有参照域就没有
    适用域判定，速度档不作任何落级证据。面积全进
    pending/reject 账，守恒可查。
    """
    total = round(sum(float(c["area_m2"]) for c in cells), 1)
    out = [{
        "kind": "veg_pending",
        "symbol": "REJECT_PENDING",
        "speed_ratio": None,
        "layer": "reject_pending",
        "reject_reasons": [AOA_REFERENCE_INVALID],
        "visibility_assumed": False,
        "uncertainty": None,
        "aoa_di": None,
        "capped_410": False,
        "pending": True,
        "provisional_405": False,
        "aoa_reference_status": AOA_REFERENCE_INVALID,
        "aoa_reference_reason": reason,
    } for _c in cells]
    stats = {
        "engine": "merged_literature_engine (GPT skeleton + "
                  "Claude parts, Finch merged)",
        "config": {k: (list(v) if isinstance(v, tuple) else v)
                   for k, v in GATE_CONFIG.items()},
        "cells": len(cells),
        "aoa_reference_mode": mode,
        "aoa_reference_env": os.environ.get(AOA_REFERENCE_ENV),
        "aoa_reference_status": AOA_REFERENCE_INVALID,
        "aoa_reference_reason": reason,
        "aoa_reference_source": None,
        "reference_cells": reference_cells_n,
        "reference_samples": samples_n,
        "aoa_threshold": None,
        "aoa_threshold_factor":
            GATE_CONFIG["aoa_threshold_factor"],
        "visibility": "not graded (AOA reference invalid)",
        "layer_m2": {"reject_pending": total},
        "symbol_m2": {"REJECT_PENDING": total},
        "reject_reason_m2": {AOA_REFERENCE_INVALID: total},
        "visibility_assumed_m2": 0.0,
        "capped_410_to_408_m2": 0.0,
        "pending_reject_m2": total,
        "provisional_405_m2": 0.0,
        "speed_ratio_area_weighted_mean": None,
    }
    return out, stats


def grade_cells(cells, reference_cells=None,
                reference_mode=None, reference_error=None):
    """cells（aggregate_cell 产出）-> (results, stats)。

    results 与 cells 同序，每项 dict：kind（落图 kind，封顶
    408）、symbol（文献引擎符号）、speed_ratio、layer
    （verified/candidate/reject_fallback）、reject_reasons、
    visibility_assumed、uncertainty、aoa_di。
    reject/超域块退浅蓝待勘（veg_pending），原因记账。

    参照域（2026-12-23 fail-closed）：reference_mode
    缺省读 ORIMAP_AOA_REFERENCE，缺省 frame。
    frame 须调用方传全帧 reference_cells；缺失/为空/
    reference_error（生成失败）/露头样本 <3 一律
    AOA_REFERENCE_INVALID 全批 pending，禁止回退
    cells 自参照。legacy 明确以候选 cells 子集为参照
    （旧口径，A/B 用），传入的 reference_cells 忽略
    并在 stats 明记忽略数。开关、来源、参照 cell 数
    与样本数逐 run 进 stats。
    """
    mode, mode_error = aoa_reference_mode(reference_mode)
    _dump=os.environ.get("ORIMAP_DUMP_CELLS")
    if _dump:
        try:
            import json as _json, hashlib as _hl
            _payload={"cells":cells,"reference_cells":reference_cells}
            _txt=_json.dumps(_payload,sort_keys=True,default=str)
            with open(_dump,"w") as _f: _f.write(_txt)
            print(f"  AOA cells dump: {_dump} sha256={_hl.sha256(_txt.encode()).hexdigest()[:16]} cells={len(cells)} ref={len(reference_cells or [])}")
        except Exception as _e:
            print(f"  AOA cells dump FAILED: {_e}")
    if not cells:
        return [], {"cells": 0,
                    "aoa_reference_mode": mode,
                    "aoa_reference_env":
                        os.environ.get(AOA_REFERENCE_ENV),
                    "aoa_reference_status":
                        "NO_CANDIDATE_CELLS",
                    "reference_cells":
                        len(reference_cells or []),
                    "reference_samples": 0}
    invalid = mode_error
    if invalid is None and mode == "frame":
        if reference_error:
            invalid = (f"frame 参照生成失败：{reference_error}")
        elif not reference_cells:
            invalid = ("frame 模式 reference_cells 缺失/为空"
                       "（禁止回退候选 cells 自参照）")
    if mode == "legacy":
        source_cells = cells
        source = "candidate_cells_subset_legacy"
    else:
        source_cells = reference_cells or []
        source = "full_frame_canopy_cells"
    if invalid:
        samples, sample_meta = [], None
    else:
        samples, sample_meta = _reference_samples(
            source_cells, return_meta=True)
    if invalid is None and len(samples) < MIN_REFERENCE_SAMPLES:
        invalid = (f"参照露头样本 {len(samples)} < "
                   f"{MIN_REFERENCE_SAMPLES}（参照 cell "
                   f"{len(source_cells)} 个，point_density>=3 "
                   f"且 occlusion<=0.75 过滤后不足）")
    if invalid is None:
        # 退化参照：样本特征全同则 AOA 距离归一化分母
        # dbar=0，合并引擎 aoa_setup 除零崩溃、上游整
        # 门跳过——同样具名 invalid，不许崩溃冒充公告。
        _lows = [s["features"]["low_veg_density_085_120"]
                 for s in samples]
        _roughs = [s["features"]["roughness_m"]
                   for s in samples]
        if (max(_lows) - min(_lows) <= 1e-12
                and max(_roughs) - min(_roughs) <= 1e-12):
            invalid = ("参照样本特征零方差（low_veg_density "
                       "与 roughness 全同，AOA 距离无从"
                       "归一化）")
    if invalid is not None:
        _out, _stats = _reference_invalid_result(
            cells, mode, invalid,
            len(reference_cells or []), len(samples))
        if sample_meta:
            _stats.update(sample_meta)
        return _out, _stats
    clean = [{k: v for k, v in c.items() if not k.startswith("_")}
             for c in cells]
    payload = {"cells": clean,
               "calibration_samples": samples,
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
        "aoa_reference_mode": mode,
        "aoa_reference_env": os.environ.get(AOA_REFERENCE_ENV),
        "aoa_reference_status": "OK",
        "aoa_reference_reason": None,
        "aoa_reference_source": source,
        "reference_cells": len(source_cells),
        "reference_cells_ignored":
            (len(reference_cells or [])
             if mode == "legacy" else 0),
        "reference_samples": len(payload["calibration_samples"]),
        # A+C 抽样账：方法标识、参照池量（过滤前/露头后）、
        # 样本与池的 low 覆盖上下限、层大小/名额。base 见
        # aoa_threshold_base，样本量 reference_samples。
        **(sample_meta or {}),
        "aoa_threshold": (res.get("aoa") or {}).get("threshold"),
        # 底阈值出自参照分布（空间块 CV DI q95，见合并
        # 引擎 aoa_setup）；1.6 是成图扫描选的放宽倍数，
        # 不是参照分布推出的——两数分列，A/B 时可查
        # 参照域变化只动底阈值、倍数冻结未重导。
        "aoa_threshold_base": (
            (res.get("aoa") or {}).get("threshold")
            / GATE_CONFIG["aoa_threshold_factor"]
            if (res.get("aoa") or {}).get("threshold")
            is not None else None),
        "aoa_threshold_factor":
            GATE_CONFIG["aoa_threshold_factor"],
        "aoa_method": (res.get("aoa") or {}).get("method"),
        "aoa_n_blocks": (res.get("aoa") or {}).get("n_blocks"),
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
    if stats["aoa_threshold_base"] is not None:
        stats["aoa_threshold_base"] = round(
            float(stats["aoa_threshold_base"]), 4)
    return out, stats
