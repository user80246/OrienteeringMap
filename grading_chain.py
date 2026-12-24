# -*- coding: utf-8 -*-
"""定案植被判级链 —— 引擎本体移植（2026-11-26 第三轮落地）。

把工作链（test-output/full-map-2026-11-26/full_pipeline.py 与
reverse-look/classify_full.py）验证定案的整套判级落进生成器
本体，替代引擎原有的原始低带像素判级。口径逐项复刻工作链，
差异只在下文「移植适配」清单内、逐项明示：

顺序（Lijian 定案）：草坪先行定地面身份 → ≥6 m 连通树冠（真实
冠幅、≥3 棵成片、单树排除）定林地外轮廓 → 林地内 3×5 m 窗脉冲
口径判级（穿透脉冲 ≥100 且落点覆盖 ≥60% 才许落档；0.3–2 m 主
判）→ 405/406/408/410，证据不足落待勘浅蓝 → 惯性同化 ≤9 m² →
整片众数综合 → ≤25 m² 就近靠色 → 断崖面 410 → 面规整收官。

数据（全部走引擎本体通路，不复制工作链判级格成品）：
- M1 点云格 lidar_data/cloud2022-qe-m1.npz（生产零点）；
- 脉冲格 lidar_data/cloud2022-qe-ppen.npz（引擎侧数据产品，
  由 test-output/engine-landing-2026-11-26/build_ppen.py 自
  M1 生产点云存储按工作链 pulses_full/full_halves 同口径现算，
  与工作链数据格逐格全等——是数据层，不是判级成品）；
- 地面身份/道路/建筑/铺装/床体：引擎本次运行自身的 areas、
  buildings、roads 记录（实况 OSM 经引擎分类器），栅格化到
  stage 帧 1230×1230 @1 m 格上现算。

移植适配（与工作链的口径差异，逐项明示）：
A1 草坪身份：工作链用正射 identity.npz 草类；引擎无此产品，
   改用引擎自身证据——草坪类面（park/open/pitch_grass）＋
   公园面内未被任何非草坪面/保留面/床体认领的开敞地默认草坪
   （2026-11-26 园内灰白默认草坪裁定；铺装证据归铺装、林地
   单元内部开敞地并入林片由 U 单元划分承接）。
A2 保留面 RESERVED：工作链 = 道路＋建筑；引擎移植把铺装面
   与水面一并纳入（任务口径「格内清铺装」：判级格不在铺装/
   水面下落档，引擎自身铺装/水面照常绘制）。
A3 床体掩膜：工作链用床体入口 grades_fresh.npz；引擎移植用
   引擎自身 areas 中的 planting_bed/flowerbed 面栅格化。
A4 gap24 已核开口：按工作链 stage A 同配方（W1 内非障碍斑
   之间的已核间隙）在引擎自身 W1/道路/低带格上现算；工作链
   断言 24 个/16,324 格，移植以实算值为准并记账（道路格来源
   不同，计数可有小差）。
A5 西窗钉版：不做（工作链 stage E 把西窗钉到 pendsnap 定版；
   引擎移植全幅现算，差异在对账表里单列）。
A6 U01 地点裁定：不在本模块（引擎裁定层 ruling-faces 承接）。
A7 几何桥：引擎 XY ↔ stage 帧经 proj.inverse/正投影＋stage
   锚常数（KXb=111319.9·cos(49.2417°)、KYb=111319.9，与
   classify_full 同常数）；LiDAR 格按 stage 帧原生索引。

产出：判级面（引擎 XY 多边形，kind 映射 405→forest、
406→veg_slow、408→veg_walk、410→veg_fight、待勘→veg_pending、
草坪→open）＋覆盖并集（供调用方把引擎旧植被在覆盖域内差分
让位）＋逐阶段台账。
"""
import heapq
import json
import math
import os
import time
from collections import Counter

import numpy as np
import shapely as _sh
from PIL import Image, ImageDraw
from scipy import ndimage
from scipy.spatial import cKDTree
from shapely.geometry import MultiPolygon, Polygon
from shapely.ops import unary_union
from skimage import measure

NF = 1230
WIN = (slice(400, 700), slice(160, 510))
EXT = (slice(185, 1045), slice(65, 1165))
ONES3 = np.ones((3, 3), bool)
CROSS = np.array([[0, 1, 0], [1, 1, 1], [0, 1, 0]], bool)
GREEN = (6, 8, 10)
RANK = {5: 1, 6: 2, 8: 3, 10: 4}
CNAME = {-1: "reserved", 0: "open_other", 1: "lawn401", 5: "405",
         6: "406", 8: "408", 9: "pending", 10: "410"}
CODELIST = [-1, 0, 1, 5, 6, 8, 9, 10]
KIND_OF = {1: "open", 5: "forest", 6: "veg_slow", 8: "veg_walk",
           9: "veg_pending", 10: "veg_fight"}

# ---- 410 双链守卫（2026-12-23 评审阻断修复）----
# 病灶：本链逐格码 sL1=band/tot>0.32 直接出 10
# （410/veg_fight），文献门却封顶 408（410 须正面
# 证据）——双链标准不一，西坡陡坡 band/tot 被坡面
# 几何抬高（地面回波稀、带内回波占比虚高）时整片
# 误判 410（2,896 m² vs 成图 ~4 m²）。守卫：份额
# 阈值产生的 410 须有 class-3 低植被份额
# share_c3=band_c3/tot >= 0.10 正面佐证，否则封顶
# 8（408/veg_walk）并记账 downgraded_410_no_c3。
# 断崖阶段 E 的 410 是地形证据（坡度>=50°，Lijian
# 「断崖听我的」），不在本守卫内；后续同化/众数/
# 靠色只传播已佐证或断崖 410，不新造无佐证 410 源。
#
# 0.10 出处（如实）：既有 GATE410_C3_HI
# （lidar_lowband.py，v1.6 定值），源头
# lowband-city2022-rerun-2026-11-17 §五：KEW 9 m
# 格级 lb_share_c3 保守切点（真 405 误报 0.10 时
# 召回 0.584），标签是 KEW 成图等级——即成图标签
# 校准的候选门高置信值，不是实地标定值；本守卫
# 复用它作佐证门，来源不干净、尺度亦不同（9 m
# 格级 vs 本链 1 m 格/3x5 窗汇集），登记待实勘
# 样段重标，不得宣称独立验证。取高置信档而非
# 入选档 0.06 的理由：410 是最重级断言，佐证门
# 应取既有定值的决定性档，与文献门封顶口径对齐。
C3_410_MIN_SHARE = 0.10
# 高度带份额 -> c3 等效份额锚点：镜像
# lidar_lowband.HB_TO_C3_ANCHORS（2026-12-20 冻结，
# QE+KEW 双口径重叠地面分位等价）。本模块不 import
# lidar_lowband（保持判级链独立可跑），回归测试
# 断言两表逐字相等防漂移。无 c3 数据时按此换算
# 口径判佐证——注意此时佐证与 sL1 同源（高度带
# 自证），守卫实际不独立，ledger caliber 明记
# height_band_c3eq_no_c3_data，不冒充 c3 佐证。
HB_TO_C3_ANCHORS = ((0.0, 0.0), (0.0394, 0.020),
                    (0.0494, 0.028), (0.0707, 0.045),
                    (0.0822, 0.055), (0.1281, 0.100))


def hb_share_to_c3eq(share):
    """高度带 lb_share -> c3 等效份额（分段线性，
    锚点外按末段斜率外推；标量或 ndarray）。"""
    xs = [a for a, _ in HB_TO_C3_ANCHORS]
    ys = [b for _, b in HB_TO_C3_ANCHORS]
    slope = (ys[-1] - ys[-2]) / (xs[-1] - xs[-2])
    arr = np.asarray(share, dtype=float)
    out = np.interp(np.nan_to_num(arr, nan=0.0), xs, ys)
    out = np.where(arr > xs[-1],
                   ys[-1] + (arr - xs[-1]) * slope, out)
    out = np.where(np.isnan(arr), np.nan, out)
    return float(out) if np.ndim(share) == 0 else out


def share_c3eq(band_c3, band_hb, tot):
    """(share_c3 等效份额数组, caliber)。

    band_c3 可用（厂商 class 3 计数格，与 band 同帧
    同形）时 share_c3=band_c3/tot，caliber='c3'；
    无 c3 数据时以高度带份额 band_hb/tot 经锚点换算
    c3 等效，caliber 明记同源自证。tot<=0 处份额 0
    （无采样不作佐证）。
    """
    tot = np.asarray(tot, dtype=float)
    if band_c3 is not None:
        num = np.asarray(band_c3, dtype=float)
        return (np.where(tot > 0,
                         num / np.maximum(tot, 1.0), 0.0),
                "c3")
    hb = np.where(tot > 0,
                  np.asarray(band_hb, dtype=float)
                  / np.maximum(tot, 1.0), 0.0)
    return hb_share_to_c3eq(hb), \
        "height_band_c3eq_no_c3_data"


def cap_410_without_c3(codes, share_c3eq_arr,
                       min_share=C3_410_MIN_SHARE):
    """码数组中无 c3 佐证的 10 封顶 8。

    返回 (新码数组, 降级掩膜)。share 为 NaN/负/缺失
    一律无佐证（证据缺席不放行最重级）。
    """
    codes = np.asarray(codes)
    share = np.asarray(share_c3eq_arr, dtype=float)
    downgraded = (codes == 10) & ~(share >= min_share)
    out = np.where(downgraded, 8, codes)
    return out.astype(codes.dtype, copy=False), downgraded


def guard410_status(caliber):
    """410 守卫是否真正应用（2026-12-23 五项清单1）。

    caliber='c3'（厂商 class-3 计数）时守卫独立应用；
    无 c3 时高度带换算与判级份额同源，且 410 触发份额
    >0.32 换算后约 0.288、远高于佐证门 0.10，守卫实际
    永不降级——必须显式标注 guard_not_applied，禁止把
    「跑过守卫代码」冒充「守卫已生效」。守卫目前只作用
    于本判级链（QE 链，STAGE_LAT0/LON0 写死 QE 帧）；
    UBC 等未走本链的地点通用性未验证。"""
    applied = (caliber == "c3")
    return {
        "guard_applied": applied,
        "guard_not_applied": not applied,
        "guard_not_applied_reason": None if applied else
            "no_c3_data_height_band_conversion_same_source_"
            "never_downgrades",
        "guard_scope": "grading_chain_only_QE_frame; "
                       "sites not running this chain "
                       "(e.g. UBC local fallback) are "
                       "NOT guard-verified",
    }


def code_from_share(share, share_c3eq_arr=None):
    """低带份额 -> 逐格码 5/6/8/10（0.03/0.15/0.32
    阶梯），10 经 c3 守卫封顶。返回 (码, 降级掩膜)；
    share_c3eq_arr=None 时不守卫（仅供对照，生产
    路径必须传）。"""
    share = np.asarray(share, dtype=float)
    code = np.where(share <= 0.03, 5, np.where(
        share <= 0.15, 6, np.where(
            share <= 0.32, 8, 10))).astype(np.uint8)
    if share_c3eq_arr is None:
        return code, np.zeros(code.shape, bool)
    return cap_410_without_c3(code, share_c3eq_arr)
STAGE_LAT0, STAGE_LON0 = 49.2417, -123.1120
KXB = 111319.9 * math.cos(math.radians(STAGE_LAT0))
KYB = 111319.9
ROAD_WIDTH = {"primary": 11, "primary_link": 9, "tertiary": 9,
              "residential": 7, "service": 5, "pedestrian": 3,
              "footway": 3, "path": 3, "cycleway": 3, "steps": 2,
              "track": 3}
LAWN_KINDS = {"park", "open", "pitch_grass", "open_trees"}  # 402 散树草坪同属草坪地面（item14）
PAVED_KINDS = {"paved", "paved_trees", "track", "roof",  # v6.62：campus 容器非铺装
               "construction", "building"}
BED_KINDS = {"planting_bed", "flowerbed"}


def _areas_of(G):
    return {CNAME[c]: int((G == c).sum()) for c in CODELIST}


def _boxsum(F, wr, wc):
    ar, br = wr // 2, wr - 1 - wr // 2
    ac, bc = wc // 2, wc - 1 - wc // 2
    P = np.zeros((F.shape[0] + 1, F.shape[1] + 1), np.float64)
    P[1:, 1:] = np.cumsum(np.cumsum(F, 0), 1)
    R, C = F.shape
    r0 = np.clip(np.arange(R) - ar, 0, R)
    r1 = np.clip(np.arange(R) + br + 1, 0, R)
    c0 = np.clip(np.arange(C) - ac, 0, C)
    c1 = np.clip(np.arange(C) + bc + 1, 0, C)
    return (P[np.ix_(r1, c1)] - P[np.ix_(r0, c1)]
            - P[np.ix_(r1, c0)] + P[np.ix_(r0, c0)])


def _chaikin(xy, iters=2):
    xy = np.asarray(xy, float)
    for _ in range(iters):
        Q = 0.75 * xy + 0.25 * np.roll(xy, -1, axis=0)
        R = 0.25 * xy + 0.75 * np.roll(xy, -1, axis=0)
        out = np.empty((2 * len(xy), 2))
        out[0::2], out[1::2] = Q, R
        xy = out
    return xy


class _Bridge:
    """引擎 XY ↔ stage 帧 EN 互转（经纬度桥）。"""

    def __init__(self, proj):
        self.proj = proj

    def xy_to_en(self, x, y):
        lat, lon = self.proj.inverse(x, y)
        return ((lon - STAGE_LON0) * KXB, (lat - STAGE_LAT0) * KYB)

    def en_to_xy(self, e, n):
        lat = STAGE_LAT0 + n / KYB
        lon = STAGE_LON0 + e / KXB
        return self.proj(lat, lon)

    def poly_to_en(self, poly):
        parts = []
        for p in _poly_parts(poly):
            ext = [self.xy_to_en(x, y) for x, y in p.exterior.coords]
            holes = [[self.xy_to_en(x, y) for x, y in r.coords]
                     for r in p.interiors]
            try:
                q = Polygon(ext, holes)
            except Exception:
                continue
            if q.is_valid and not q.is_empty:
                parts.append(q)
            elif not q.is_empty:
                q = q.buffer(0)
                parts.extend(_poly_parts(q))
        if not parts:
            return None
        return parts[0] if len(parts) == 1 else MultiPolygon(parts)

    def poly_to_xy(self, poly):
        parts = []
        for p in _poly_parts(poly):
            ext = [self.en_to_xy(e, n) for e, n in p.exterior.coords]
            holes = [[self.en_to_xy(e, n) for e, n in r.coords]
                     for r in p.interiors]
            try:
                q = Polygon(ext, holes)
            except Exception:
                continue
            if not q.is_empty:
                parts.append(q if q.is_valid else q.buffer(0))
        if not parts:
            return None
        return parts[0] if len(parts) == 1 else MultiPolygon(parts)


def _poly_parts(poly):
    if poly is None or poly.is_empty:
        return []
    if isinstance(poly, Polygon):
        return [poly]
    out = []
    for g in getattr(poly, "geoms", []):
        out.extend(_poly_parts(g))
    return out


def _raster_polys(polys_en):
    """stage EN 多边形列表 → 1230 格 bool（外环填、内环挖）。"""
    img = Image.new("1", (NF, NF), 0)
    dr = ImageDraw.Draw(img)
    for poly in polys_en:
        for p in _poly_parts(poly):
            pts = [(e + 615.0, 615.0 - n)
                   for e, n in p.exterior.coords]
            if len(pts) >= 3:
                dr.polygon(pts, fill=1)
            for ring in p.interiors:
                pts = [(e + 615.0, 615.0 - n)
                       for e, n in ring.coords]
                if len(pts) >= 3:
                    dr.polygon(pts, fill=0)
    return np.asarray(img, dtype=bool)


def _raster_lines(lines_en):
    """[(pts_en, width_m)] → bool 格（2× 超采样、≥半数命中）。"""
    SS = 2
    img = Image.new("1", (NF * SS, NF * SS), 0)
    dr = ImageDraw.Draw(img)
    for pts, w in lines_en:
        pp = [((e + 615.0) * SS, (615.0 - n) * SS) for e, n in pts]
        if len(pp) >= 2:
            dr.line(pp, fill=1, width=max(1, int(round(w * SS))))
    big = np.asarray(img, bool).reshape(NF, SS, NF, SS)
    return big.sum(axis=(1, 3)) >= 2


def compute(proj, areas, buildings, roads, road_widths, lidar_dir,
            log=print, identity_faces=None,
            campus_frame_share=None):
    """跑完整判级链。数据缺失/不覆盖时返回 None 并经 log 公告
    （不静默降级）。成功返回 dict(faces, coverage_xy, grid,
    grid_preH, ledger)。grid_preH 为阶段 H 前快照（v6.64
    item-09，供生产 grading.npz 落盘 G_preH）。"""
    t0 = time.time()

    def lg(*a):
        log("  [判级链]", *a, "| %.0fs" % (time.time() - t0))

    m1_path = os.path.join(lidar_dir, "cloud2022-qe-m1.npz")
    pp_path = os.path.join(lidar_dir, "cloud2022-qe-ppen.npz")
    if not os.path.exists(m1_path):
        log(f"  [判级链] 未落：M1 点云格缺失（{m1_path}）——引擎"
            "旧判级保留，缺失已公告不静默降级")
        return None
    if not os.path.exists(pp_path):
        log(f"  [判级链] 未落：脉冲格缺失（{pp_path}）——请先运行"
            " build_ppen.py 构建引擎脉冲数据格；引擎旧判级保留")
        return None
    mz = np.load(m1_path)
    pg = np.load(pp_path)
    band = mz["band"].astype(np.float64)
    mid = mz["mid"].astype(np.float64)
    tot = mz["tot"].astype(np.float64)
    gnd = mz["gnd"].astype(np.float64)
    # 410 c3 守卫数据（2026-12-23）：M1 npz 本就带
    # band_c3（class 3 计数，1230 格同帧），旧链未
    # 加载。缺键/形不合时 band_c3=None，守卫走高度
    # 带等效换算并在 ledger 明记 caliber，不静默。
    band_c3 = None
    _c3_note = None
    if "band_c3" in mz.files:
        _bc3 = mz["band_c3"].astype(np.float64)
        if _bc3.shape == band.shape:
            band_c3 = _bc3
        else:
            _c3_note = (f"band_c3 形 {_bc3.shape} 与 band "
                        f"{band.shape} 不合，作无 c3 数据")
    else:
        _c3_note = "M1 npz 无 band_c3 键，作无 c3 数据"
    maxh = mz["maxh"].astype(np.float64)
    PPEN = pg["PPEN"].astype(np.float64)
    PEN1 = (pg["PPEN"] > 0).astype(np.float64)
    HV = {k: pg[k].astype(np.float64) for k in
          ("BAND_h0", "BAND_h1", "TOT_h0", "TOT_h1",
           "PPEN_h0", "PPEN_h1")}
    bridge = _Bridge(proj)
    led = {"adaptations": ["A1 lawn identity (engine evidence + "
                           "park default)", "A2 RESERVED incl. "
                           "paved+water", "A3 bed mask from engine "
                           "areas", "A4 gap24 recomputed in-engine",
                           "A5 no west pin", "A6 U01 via ruling "
                           "layer", "A7 latlon bridge constants"]}

    # ---------- 引擎几何 → stage 帧掩膜 ----------
    by_kind = {}
    for kind, poly in areas:
        by_kind.setdefault(kind, []).append(poly)
    en_cache = {}

    def mask_of(kinds, extra_polys=()):
        polys = []
        # 定序（第十轮补遗·种子钉死）：kinds 多为字符串集
        # 合（LAWN/PAVED/BED_KINDS 与 NONLAWN 集合差），其
        # 迭代序随进程哈希种子漂移；_raster_polys 逐面先
        # 填外环再挖内环，重叠/嵌洞处后画者覆盖先画者——
        # 迭代序即落格胜负，必须与哈希种子无关地定序。
        for k in sorted(kinds, key=str):
            for p in by_kind.get(k, []):
                key = id(p)
                if key not in en_cache:
                    en_cache[key] = bridge.poly_to_en(p)
                if en_cache[key] is not None:
                    polys.append(en_cache[key])
        for p in extra_polys:
            q = bridge.poly_to_en(p)
            if q is not None:
                polys.append(q)
        return _raster_polys(polys) if polys else \
            np.zeros((NF, NF), bool)

    ROAD = np.zeros((NF, NF), bool)
    rlines = []
    for (hw, coords), w in zip(roads, road_widths or
                               [None] * len(roads)):
        if hw not in ROAD_WIDTH:
            continue
        pts = [bridge.xy_to_en(x, y) for x, y in coords]
        if len(pts) >= 2:
            rlines.append((pts, float(w) if w else
                           float(ROAD_WIDTH[hw])))
    if rlines:
        ROAD = _raster_lines(rlines)
    BLD = mask_of((), buildings)
    WATER = mask_of({"water"})
    PAVED = mask_of(PAVED_KINDS)
    BED = mask_of(BED_KINDS)
    PARK = mask_of({"park"})
    # v6.66 item6 场地容器同口径：campus 容器构成场地
    # 主体（占格 ≥5%，与 ground_identity 场地门同阈值）
    # 时并入 PARK 场地掩膜——LAWN 草坪身份与阶段 F
    # 园内未认领开敞地默认草坪对校园同法成立，不再
    # 只认 park（UBC 大片白根因之一）。小块 campus
    # 嵌街区不启用；QE campus 约占格 1%，掩膜不变、
    # 判级逐格不变（验收复核）。
    _campus_mask = mask_of({"campus"})
    _campus_cells = int(_campus_mask.sum())
    # v6.66 item14 分母统一：5% 场地门只认图框口径
    # （campus∩图框/图框，ground_identity.campus_venue
    # 同一数），不再用判级格口径——同一「5%」两个分母
    # 在异地结论相反（BCCH：图框口径场地主体、格口径
    # 只剩东窄条必然惰性，item13 §2.2）。调用方未传
    # 图框占比时回退格口径并明示（旧调用兼容）。
    if campus_frame_share is not None:
        _campus_venue = campus_frame_share >= 0.05
        _campus_basis = ("图框口径 %.1f%%"
                         % (100.0 * campus_frame_share))
    else:
        _campus_venue = _campus_cells >= 0.05 * NF * NF
        _campus_basis = ("格口径 %.1f%%（未传图框占比，"
                         "回退旧口径）"
                         % (100.0 * _campus_cells / (NF * NF)))
    if _campus_venue and _campus_cells:
        PARK = PARK | _campus_mask
        lg("场地掩膜：campus 容器", _campus_cells,
           "格（%s）并入公园场地口径，草坪默认"
           "同法（v6.66 item6/14）" % _campus_basis)
    elif _campus_cells:
        lg("场地掩膜：campus 容器", _campus_cells,
           "格（%s）未达场地门 5%%，不并入" % _campus_basis)
    LAWN_KIND = mask_of(LAWN_KINDS)
    NONLAWN = mask_of(set(by_kind) - LAWN_KINDS)
    RESERVED = ROAD | BLD | WATER | PAVED
    # 正射铺装裙边扩展（engine-landing 第五轮）：引擎铺装
    # 面（OSM 场界）常比实地铺装窄——停车场西裙、餐厅露
    # 台等铺装裙边被判级压上绿级（清单 02/11/24 的格级
    # 残差）。CoV 正射分类的 PAVED 格若与既有预留格
    # 3 格内相邻（同一铺装系统的裙边），并入 RESERVED：
    # 只认正射铺装证据＋相邻性，不凭空扩面；床/建筑/
    # 水面不让。身份层不可用时跳过并公告，不静默。
    try:
        import ortho_identity as _oi_mod
        _oi = _oi_mod.OrthoIdentity(proj, 615, 615, log=lg)
        if _oi.ok:
            _pv = (_oi.cls == _oi_mod.PAVED)
            _si = np.round(614.5 - _oi.EY[_pv]).astype(int)
            _sj = np.round(_oi.EX[_pv] + 614.5).astype(int)
            _ok = (_si >= 0) & (_si < NF) & (_sj >= 0) & (_sj < NF)
            _ortho_paved = np.zeros((NF, NF), bool)
            _ortho_paved[_si[_ok], _sj[_ok]] = True
            _adj = ndimage.binary_dilation(
                RESERVED, structure=ONES3, iterations=3)
            _apron = _ortho_paved & _adj & ~RESERVED & ~BED \
                & ~BLD & ~WATER
            if _apron.any():
                lg("正射铺装裙边并入预留", int(_apron.sum()),
                   "格（场界外扩的实地铺装）")
                RESERVED = RESERVED | _apron
                led.setdefault("masks_extra", {})[
                    "ortho_paved_apron"] = int(_apron.sum())
    except Exception as _oe:
        lg("正射铺装裙边扩展跳过（", _oe, "）")
    LAWN = LAWN_KIND | (PARK & ~NONLAWN & ~RESERVED & ~BED)
    # 身份草坪地面（第五轮两修）：地面身份门只认正射
    # 身份层的 park 面（草坪证据来自影像：冠下能看见
    # 草地才成立）——引擎 areas 的 park 底面遍布全园
    # （林地多以冠层层表达、areas 无林地面），LAWN/
    # LAWN&~NONLAWN 两版口径先后误剔 206,472 /
    # 127,965 格林地。identity_faces 由 main 传入（纠
    # 错覆盖落定的身份面）；缺省时门不启用。
    ID_PARK = np.zeros((NF, NF), bool)
    if identity_faces:
        _idp = []
        for _k, _p in identity_faces:
            if _k != "park" or _p is None or _p.is_empty:
                continue
            _q = bridge.poly_to_en(_p)
            if _q is not None:
                _idp.append(_q)
        if _idp:
            ID_PARK = _raster_polys(_idp)
    led.setdefault("masks_extra", {})["identity_park"] = int(
        ID_PARK.sum())
    led["masks"] = {"road": int(ROAD.sum()), "bld": int(BLD.sum()),
                    "water": int(WATER.sum()),
                    "paved": int(PAVED.sum()), "bed": int(BED.sum()),
                    "park": int(PARK.sum()),
                    "lawn_total": int(LAWN.sum())}
    lg("掩膜：道路", int(ROAD.sum()), "建筑", int(BLD.sum()),
       "铺装", int(PAVED.sum()), "草坪身份", int(LAWN.sum()))

    # ---------- 树顶 / 冠圆 W1 / CODE1（classify_full 同码） ----
    can3 = maxh >= 6.0
    mxf = ndimage.maximum_filter(maxh, size=5, mode="nearest")
    pys, pxs = np.where((maxh == mxf) & can3)
    _ord = np.argsort(-maxh[pys, pxs])
    pys, pxs = pys[_ord], pxs[_ord]
    occ = np.zeros((430, 430), bool)
    _keep = []
    for _y, _x in zip(pys, pxs):
        if occ[max(0, _y - 1):_y + 2, max(0, _x - 1):_x + 2].any():
            continue
        occ[_y, _x] = True
        _keep.append((_y, _x))
    tops = np.array(_keep)
    te = 3 * tops[:, 1] - 645 + 1.5
    tn = 645 - 3 * tops[:, 0] - 1.5
    tree = cKDTree(np.stack([te, tn], 1))
    _cys, _cxs = np.where(can3)
    _ce = 3 * _cxs - 645 + 1.5
    _cn = 645 - 3 * _cys - 1.5
    _, _near = tree.query(np.stack([_ce, _cn], 1), k=1)
    _cnt = np.bincount(_near, minlength=len(te)).astype(float)
    cr = np.clip(np.sqrt(np.maximum(_cnt, 1.0) * 9.0 / math.pi),
                 2.5, 13.0)
    _par = list(range(len(te)))

    def _find(a):
        while _par[a] != a:
            _par[a] = _par[_par[a]]
            a = _par[a]
        return a

    for _i, _j in tree.query_pairs(r=27.0):
        _d = math.hypot(te[_i] - te[_j], tn[_i] - tn[_j])
        if _d <= cr[_i] + cr[_j] + 0.5:
            _ri, _rj = _find(_i), _find(_j)
            if _ri != _rj:
                _par[_ri] = _rj
    _sizes = {}
    for _i in range(len(te)):
        _sizes[_find(_i)] = _sizes.get(_find(_i), 0) + 1
    inforest = np.array([_sizes[_find(i)] >= 3
                         for i in range(len(te))])
    W1 = np.zeros((NF, NF), bool)
    for _i in np.where(inforest)[0]:
        _cx, _cy, _r = te[_i], tn[_i], cr[_i]
        ix0 = int(max(0, math.floor(_cx - _r + 614.5)))
        ix1 = int(min(1229, math.ceil(_cx + _r + 614.5)))
        iy0 = int(max(0, math.floor(614.5 - _cy - _r)))
        iy1 = int(min(1229, math.ceil(614.5 - _cy + _r)))
        if ix1 < ix0 or iy1 < iy0:
            continue
        _yy, _xx = np.mgrid[iy0:iy1 + 1, ix0:ix1 + 1]
        _ee = _xx - 615 + 0.5
        _nn = 615 - _yy - 0.5
        W1[iy0:iy1 + 1, ix0:ix1 + 1] |= \
            (_ee - _cx) ** 2 + (_nn - _cy) ** 2 <= _r * _r
    lg("树顶", len(te), "成林", int(inforest.sum()),
       "W1", int(W1.sum()))

    with np.errstate(invalid="ignore", divide="ignore"):
        sL1 = np.where(tot > 0, band / np.maximum(tot, 1), 0.0)
        s6 = np.where(tot > 0, (band + mid) / np.maximum(tot, 1),
                      0.0)
    suff1 = (band + gnd) >= 4.0
    # 410 c3 守卫（逐格口径）：sL1>0.32 出 10 须
    # share_c3>=0.10 佐证，否则封顶 8。林外 s6
    # （低+中带）出 10 同守卫——同一最重级断言、
    # 同一佐证标准，不留林外后门。降级掩膜留账，
    # 有效降级数在窗口重判后合并记（见 guard410_c3）。
    _share_c3_cell, _c3_caliber = share_c3eq(
        band_c3, band, tot)
    _c_in_raw, _down_in = code_from_share(
        sL1, _share_c3_cell)
    CODE1 = np.zeros((NF, NF), np.uint8)
    c_in = np.where(~suff1, 9, _c_in_raw)
    CODE1[W1] = c_in[W1]
    outm = ~W1 & ~LAWN
    c_out = np.where(tot < 10, 9, np.where(
        s6 <= 0.03, 0, np.where(s6 <= 0.15, 6,
                                np.where(s6 <= 0.32, 8, 10))))
    c_out, _down_out = cap_410_without_c3(
        c_out.astype(np.uint8), _share_c3_cell)
    CODE1[outm] = c_out[outm]
    codes5 = [5, 6, 8, 9, 10]
    cnt_arr = np.stack([ndimage.uniform_filter(
        (CODE1 == cd).astype(np.float32), size=3, mode="nearest")
        for cd in codes5])
    CODE1 = np.where(CODE1 > 0, np.array(codes5, np.uint8)
                     [np.argmax(cnt_arr, 0)], 0).astype(np.uint8)
    led["code1"] = {cd: int((CODE1 == cd).sum()) for cd in codes5}

    # ---------- 已核开口（gap）现算（自 stage A 前移） ----
    # engine-landing 第五轮：开口格必须在窗口重判之前
    # 定出——开口是林冠内的通行空地，其 3×5 窗脉冲汇集
    # 若与周围林分同单元，开口格会被林分的高低带占用
    # 拉高判级（清单 08：链开口内引擎判级高于链 3,158
    # 格的根因）。开口自成汇集单元（OBJ=4），只与开口
    # 格互相汇集：窗内证据干净（低带空、脉冲足）才给
    # 低级，证据不足落待勘——与链 gap24 的保护语义一致。
    band_w = band[WIN]
    tot_w = tot[WIN]
    with np.errstate(invalid="ignore", divide="ignore"):
        SLf = np.where(tot_w > 0, band_w / np.maximum(tot_w, 1), 0.0)
    W1o = W1[WIN]
    ROADo = ROAD[WIN]
    patch_m = W1o & (SLf >= 0.15) & (tot_w >= 6)
    plab, np_ = ndimage.label(patch_m, structure=ONES3)
    psz = ndimage.sum(patch_m, plab, range(1, np_ + 1)) \
        if np_ else np.array([])
    patch_m = np.isin(plab, np.where(psz >= 8)[0] + 1)
    plab, np_ = ndimage.label(patch_m, structure=ONES3)
    gap_m = W1o & ~patch_m & ~ROADo
    glab_w, ng = ndimage.label(gap_m, structure=ONES3)
    gap_ids = []
    for gid in range(1, ng + 1):
        gm = glab_w == gid
        if gm.sum() < 10:
            continue
        adjp = np.unique(plab[ndimage.binary_dilation(
            gm, structure=CROSS) & patch_m])
        if len(adjp[adjp > 0]) >= 2:
            gap_ids.append(gid)
    gap24 = np.zeros((NF, NF), bool)
    glab = np.zeros((NF, NF), np.int32)
    gap24[WIN] = np.isin(glab_w, gap_ids)
    glab[WIN] = glab_w
    led["gap_openings"] = {"n": len(gap_ids),
                           "cells": int(gap24.sum()),
                           "chain_reference": "24 / 16324"}
    lg("已核开口（现算）", len(gap_ids), "个 /",
       int(gap24.sum()), "格（链参考 24 / 16324）")

    # ---------- 窗口重判（3×5、OBJ 单元、严线） ----------
    # OBJ 优先级（第五轮）：草坪地面身份优先于冠层
    # （地面定身份在先——草坪地上的树冠不成立林分，
    # 2026-11-23 定案）；开口自成单元（OBJ=4，见上）。
    OBJ = np.full((NF, NF), 3, np.int8)
    OBJ[W1] = 1
    OBJ[ID_PARK] = 2
    OBJ[ROAD] = 0

    def pooled(F):
        out = np.zeros_like(F)
        for o in range(5):
            m = (OBJ == o)
            if m.any():
                out[m] = _boxsum(F * m, 5, 3)[m]
        return out

    NCp = pooled(np.ones((NF, NF)))
    BPp = pooled(band)
    TPp = pooled(tot)
    PPp = pooled(PPEN)
    CVp = pooled(PEN1)
    with np.errstate(invalid="ignore", divide="ignore"):
        SLp = np.where(TPp > 0, BPp / np.maximum(TPp, 1), 0.0)
        COVf = CVp / np.maximum(NCp, 1)
    # 窗口口径 c3 佐证：与 SLp 同一 3x5 OBJ 汇集窗
    # （判级单元与佐证单元同尺度）；无 c3 数据时
    # SLp 经锚点换算 c3 等效（同源自证，账明记）。
    if band_c3 is not None:
        _share_c3_pool = np.where(
            TPp > 0,
            pooled(band_c3) / np.maximum(TPp, 1), 0.0)
    else:
        _share_c3_pool = hb_share_to_c3eq(SLp)
    GSTRUCT, _down_pool = code_from_share(
        SLp, _share_c3_pool)
    suff = (PPp >= 100) & (COVf >= 0.60)
    g = np.where(suff, GSTRUCT, 9).astype(np.uint8)
    MAIN = CODE1.copy()
    MAIN[W1] = g[W1]
    led["main_west_core"] = {
        cd: int((MAIN[WIN] == cd).sum()) for cd in codes5}
    lg("窗口重判毕，西窗 MAIN",
       {cd: int((MAIN[WIN] == cd).sum()) for cd in codes5})
    # 410 c3 守卫记账：有效降级 = 真正改变 MAIN 的
    # 格（W1 内窗口重判 suff 格＋林外 CODE1 格）；
    # 逐格 CODE1 林内降级会被窗口重判覆盖，单列
    # 不并入有效数，防双计。1 格 = 1 m²。
    _down_eff = ((_down_pool & W1 & suff)
                 | (_down_out & outm & (tot >= 10)))
    _retained410 = int((MAIN == 10).sum())
    _gstat = guard410_status(_c3_caliber)
    _guard_not_applied_mask = (MAIN == 10) \
        if _gstat["guard_not_applied"] \
        else np.zeros(MAIN.shape, bool)
    led["guard410_c3"] = {
        **_gstat,
        "guard_not_applied_410_cells_main":
            int(_guard_not_applied_mask.sum()),
        "guard_not_applied_410_m2_main":
            float(_guard_not_applied_mask.sum()),
        "rule": "share-threshold 410 (sL1/SLp/s6>0.32) "
                "requires share_c3>=0.10 corroboration, "
                "else cap 408; cliff stage E exempt "
                "(terrain evidence)",
        "caliber": _c3_caliber,
        "c3_data_note": _c3_note,
        "min_share_c3": C3_410_MIN_SHARE,
        "min_share_source": "GATE410_C3_HI v1.6; "
                            "lowband-city2022-rerun-"
                            "2026-11-17 KEW 9m cells, "
                            "finished-map labels "
                            "(not field-calibrated)",
        "downgraded_410_no_c3_cells": int(_down_eff.sum()),
        "downgraded_410_no_c3_m2": float(_down_eff.sum()),
        "downgraded_window_cells":
            int((_down_pool & W1 & suff).sum()),
        "downgraded_outside_forest_cells":
            int((_down_out & outm & (tot >= 10)).sum()),
        "downgraded_code1_inside_forest_cells_raw":
            int((_down_in & W1 & suff1).sum()),
        "retained_410_cells_main": _retained410,
    }
    if _gstat["guard_not_applied"]:
        lg("410 c3 守卫未应用（guard_not_applied，",
           _c3_caliber, "）：无 c3 数据、高度带换算同源"
           "永不降级，MAIN 保留 410", _retained410,
           "格全部标 guard_not_applied，不得称已守")
    else:
        lg("410 c3 守卫（", _c3_caliber, "）：无佐证降级",
           int(_down_eff.sum()), "格→408，MAIN 保留 410",
           _retained410, "格")
    # 逐格溯源（engine-landing 第七轮）：记录每格现级的
    # 最后写入阶段，供判级争议逐格归因（不影响判级本
    # 身）。码：1 窗口实测 CODE1/MAIN、2 身份门 D、3 阶
    # 段 A 基座、4 阶段 B 同化、5 阶段 C 众数、6 阶段 D
    # 靠色、7 阶段 E 断崖、8 阶段 F 回填、9 先验 406。
    PROV = np.where(np.isin(MAIN, (5, 6, 8, 9, 10)),
                    1, 0).astype(np.int16)

    # ---------- 冠层体林地 Wn_face（westcanopy 法） ----------
    lab3, n3 = ndimage.label(can3, structure=ONES3)
    tl = lab3[tops[:, 0], tops[:, 1]]
    cnt3 = np.bincount(tl, minlength=n3 + 1)
    kept_ids = np.where(cnt3 >= 3)[0]
    kept_ids = kept_ids[kept_ids > 0]
    kept3 = np.isin(lab3, kept_ids)
    A = np.repeat(np.repeat(kept3, 3, axis=0), 3, axis=1)
    canopy_full = A[30:1260, 30:1260]
    Wn = canopy_full & ~ROAD
    labp, nlab = ndimage.label(Wn, structure=ONES3)
    sizes = ndimage.sum(Wn, labp, range(1, nlab + 1)) \
        if nlab else np.array([])
    polys = []
    skip_n = skip_a = 0
    for i in range(1, nlab + 1):
        m = (labp == i)
        a = int(m.sum())
        if a < 9:
            skip_n += 1
            skip_a += a
            continue
        contours = measure.find_contours(m.astype(float), 0.5,
                                         fully_connected="high")
        rings = []
        for cc in contours:
            if len(cc) < 8:
                continue
            xy = np.stack([cc[:, 1], cc[:, 0]], axis=1)
            rings.append((abs(Polygon(xy).area), xy))
        if not rings:
            skip_n += 1
            skip_a += a
            continue
        rings.sort(key=lambda t: -t[0])
        p = Polygon(rings[0][1]).simplify(0.8)
        if p.is_empty or p.geom_type != "Polygon":
            skip_n += 1
            skip_a += a
            continue
        ext = _chaikin(np.asarray(p.exterior.coords)[:-1], 2)
        hs = []
        for ring in p.interiors:
            hh = _chaikin(np.asarray(ring.coords)[:-1], 2)
            if Polygon(hh).area >= 9.0:
                hs.append(hh)
        polys.append((ext, hs))
    SSr = 3
    img = Image.new("1", (NF * SSr, NF * SSr), 0)
    dr = ImageDraw.Draw(img)
    for ext, hs in polys:
        dr.polygon([tuple(q * SSr) for q in ext], fill=1)
        for hh in hs:
            dr.polygon([tuple(q * SSr) for q in hh], fill=0)
    big = np.asarray(img, bool).reshape(NF, SSr, NF, SSr)
    Wn_face = (big.sum(axis=(1, 3)) >= 5) & ~ROAD
    led["woodland"] = {"comps": int(n3), "kept": int(len(kept_ids)),
                       "raw_Wn": int(Wn.sum()),
                       "face": int(Wn_face.sum()),
                       "skipped_m2": int(skip_a)}
    lg("林地外轮廓 Wn_face", int(Wn_face.sum()), "m²")

    # 地面身份门（engine-landing 第五轮；2026-11-23 定
    # 案「林分须林床地面＋三棵连冠，缺一不可」＋疏林定
    # 界「草坪地面上的树不成立林分」）：Wn_face 与草坪
    # 地面身份重叠处不成立林地——冠下地面是草坪的，林
    # 地判级无从谈起（成图作 402 疏林/草坪）。r4 红圈对
    # 账实证：圆顶北弧 410 片 51% 压草坪、清单 26 两处
    # 确认草坪单元内嵌白片，根源都在 W1/Wn 形成未查地
    # 面身份。被门剔出的格 D 归 0、经 conv_lawn 落草坪。
    # 门的第二证据（第五轮三修）：身份层作用域外的疏
    # 林草坪（东侧运动场旁草坪单元等）身份层够不着，
    # 改用结构证据补门——草坪身份面（LAWN：park/open
    # 地面且无更高身份认领）之上冠层不连续（15 m 窗
    # W1 占比 <0.45）处同样不成立分（402 疏林地面）。
    # 闭合林分的 W1 占比近 1、天然过不了此门（两修版
    # 本 LAWN&~NONLAWN 全量作门误剔 127,965 格的教训
    # 在此收口：门只对「冠层稀疏」开）。
    # 注：结构代理补门两版均实测泛滥（LAWN&~NONLAWN
    # 127,965 格、LAWN&W1frac<0.45 93,676 格），已撤
    # ——门只认正射身份证据本体（ID_PARK）；身份层够
    # 不着的草坪单元如实记账，不冒充证据。
    _wn_lawn = Wn_face & ID_PARK
    if _wn_lawn.any():
        Wn_face = Wn_face & ~ID_PARK
        led["woodland"]["lawn_gate_removed"] = int(
            _wn_lawn.sum())
        lg("林地地面身份门：草坪地面剔出林地",
           int(_wn_lawn.sum()), "格")

    D = MAIN.copy()
    out_cells = W1 & ~Wn_face
    D[out_cells] = 0
    PROV[D != MAIN] = 2

    # ---------- 阶段 A 等价：基座/单元/开口/断崖 ----------
    G0 = D.astype(np.int16).copy()
    conv_lawn = (D == 0) & LAWN
    G0[conv_lawn] = 1
    G0[RESERVED] = -1
    PROV[G0 != D] = 3
    U = np.full((NF, NF), 3, np.int8)
    U[LAWN] = 2
    U[Wn_face] = 1
    U[RESERVED] = 0
    # gap24 已核开口已在窗口重判前现算（开口自成汇集
    # 单元，见窗口段注），此处直接复用 gap24/glab。
    # 断崖掩膜（M1 DTM 3 m 格坡度 ≥50°）
    DTM = mz["dtm"].astype(np.float64)
    gy3, gx3 = np.gradient(DTM, 3.0)
    slope_deg = np.degrees(np.arctan(np.hypot(gx3, gy3)))
    mask3 = slope_deg >= 50.0
    E_c = np.arange(NF) - 614.5
    N_c = 614.5 - np.arange(NF)
    ix3 = np.floor((E_c + 645.0) / 3.0).astype(int)
    iy3 = np.floor((645.0 - N_c) / 3.0).astype(int)
    CLIFF = mask3[iy3[:, None], ix3[None, :]]
    led["stageA"] = {"areas_full": _areas_of(G0),
                     "areas_extent": _areas_of(G0[EXT]),
                     "cliff_cells": int(CLIFF.sum())}

    # ---------- 阶段 B：惯性同化 ≤9（严口径，full_pipeline 同码）
    G1 = _stage_B(G0, U, gap24, BED, lg)
    PROV[G1 != G0] = 4
    led["stageB"] = {"areas_full": _areas_of(G1),
                     "areas_extent": _areas_of(G1[EXT])}
    # ---------- 阶段 C：整片众数综合（同码） ----------
    G2 = _stage_C(G1, U, RESERVED, gap24, glab, BED, W1, LAWN,
                  ROAD, HV, lg)
    PROV[G2 != G1] = 5
    led["stageC"] = {"areas_full": _areas_of(G2),
                     "areas_extent": _areas_of(G2[EXT])}
    # ---------- 阶段 D：≤25 m² 就近靠色（同码） ----------
    G3, _stD_wg = _stage_D(G2, RESERVED, gap24, BED, CLIFF, lg,
                           suff=suff)
    PROV[G3 != G2] = 6
    led["stageD"] = {"areas_full": _areas_of(G3),
                     "areas_extent": _areas_of(G3[EXT])}
    # v6.64 478 白门守关台账（与 478 登记格逐格对账用）。
    led["stageD_whitegate_kept"] = _stD_wg
    # ---------- 阶段 E：断崖改判（无西窗钉版，A5） ----------
    PROT_ALL = RESERVED | gap24 | BED
    regrade = CLIFF & np.isin(G3, (5, 6, 8)) & ~PROT_ALL
    G4 = G3.copy()
    G4[regrade] = 10
    PROV[regrade] = 7
    led["stageE"] = {"cliff_regraded": int(regrade.sum()),
                     "areas_full": _areas_of(G4),
                     "areas_extent": _areas_of(G4[EXT])}
    lg("断崖改判", int(regrade.sum()), "格 → 410")

    # ---------- 阶段 F：0 类孔洞回填（定案分流 v3） ----------
    # KIND_OF 不含 0（open_other）→ 公园内 0 类分量无面、
    # 图面露白（2026-11-26 圈1 实证：222 格白洞，成图
    # 为草坪）。两版实测教训：v1 众数（≤5,000 格）把
    # 35,104 格拖成 410；v2（≤300 格＋环判级 ≥60%）
    # 仍有约 5,400 格属「众数份额 ≤0.6 的混合环」被
    # 强行归 410（圈1 白洞即此型：环 410 75/草坪 46/
    # 预留 64）。Lijian 惯性则的原话是「周边都是一种
    # 状况」——众数须占环 ≥70% 才算一种状况。定版：
    # ① ≤300 格、环判级 ≥60% 且众数份额 ≥70% →
    #    环众数（真包围孔洞的惯性回填）；
    # ② 否则：公园内（≥90%）＋林地外轮廓外
    #    （∩Wn_face ≤10%）＋身份层未认领
    #    （∩green_ground ≤10%）→ 草坪（2026-11-26
    #    11:11 园内未认领开敞地默认草坪定案）；
    # ③ 其余不动：身份面已认领处由身份面自己落图，
    #    园外背景与大片开敞地保留 0 类（身份属 403
    #    级议题，不在此冒充）。
    G5 = G4.copy()
    _hole = (G5 == 0)
    _hlab, _hn = ndimage.label(_hole, structure=ONES3)
    _idveg = mask_of({"green_ground"})
    _f_lawn = _f_mode = _f_cells = 0
    if _hn:
        _hsz = ndimage.sum(_hole, _hlab, range(1, _hn + 1))
        _objs = ndimage.find_objects(_hlab)
        for _j in range(1, _hn + 1):
            _a = int(_hsz[_j - 1])
            _sl = _objs[_j - 1]
            _r0, _r1 = max(_sl[0].start - 3, 0), \
                min(_sl[0].stop + 3, NF)
            _c0, _c1 = max(_sl[1].start - 3, 0), \
                min(_sl[1].stop + 3, NF)
            _cm = (_hlab[_r0:_r1, _c0:_c1] == _j)
            _done = False
            if _a <= 300:
                _ring = ndimage.binary_dilation(
                    _cm, structure=ONES3, iterations=2) & ~_cm
                _rv = G5[_r0:_r1, _c0:_c1][_ring]
                if len(_rv):
                    _grades = _rv[np.isin(
                        _rv, (1, 5, 6, 8, 9, 10))]
                    if len(_grades) >= 0.6 * len(_rv) \
                            and len(_grades) >= 8:
                        _vals, _cnts = np.unique(
                            _grades, return_counts=True)
                        _k = int(np.argmax(_cnts))
                        if _cnts[_k] >= 0.7 * len(_grades):
                            G5[_r0:_r1, _c0:_c1][_cm] = \
                                int(_vals[_k])
                            _f_mode += 1
                            _f_cells += _a
                            _done = True
            if _done:
                continue
            _inpark = float(PARK[_r0:_r1, _c0:_c1][_cm].mean())
            _inwn = float(Wn_face[_r0:_r1, _c0:_c1][_cm].mean())
            _inidv = float(_idveg[_r0:_r1, _c0:_c1][_cm].mean())
            if _inpark >= 0.9 and _inwn <= 0.1 \
                    and _inidv <= 0.1:
                G5[_r0:_r1, _c0:_c1][_cm] = 1
                _f_lawn += 1
                _f_cells += _a
    PROV[G5 != G4] = 8
    led["stageF"] = {"lawn_default_components": _f_lawn,
                     "mode_filled_components": _f_mode,
                     "filled_cells": _f_cells}
    lg("阶段F 孔洞回填：草坪定案", _f_lawn, "分量、众数",
       _f_mode, "分量 / 共", _f_cells, "格")
    G4 = G5

    # ---------- 伴生推定（B-11 先验级，第五轮任务 3） ----
    # 身份已立的林分面（Wn_face）内、冠层闭合（3×5 窗
    # 冠层占比 ≥0.75）处，激光看不见林床：低带读数不可
    # 信——「空」不许判 405（2026-11-19 闭合冠层定案）、
    # 采样不足本落待勘。按本地群落先验（闭合林分林下伴
    # 生灌木普遍存在），此类格给**默认 406 先验级**并
    # 逐格记 PRIOR 标记（台账＋npz 可查、仍在核查清单
    # 上）；405 与 410 永不由先验给出。作用域严格三条：
    # 林分内＋冠层闭合＋脉冲严线未过（suff=False）且现
    # 级为待勘 9，或现级 5 系 CODE1 低占用捷径
    # （~suff1 且 sL1≤0.03 的不可信白）。实测级（窗口
    # 严线判出者）一律不动。
    PRIOR = np.zeros((NF, NF), bool)
    _can_frac = ndimage.uniform_filter(
        W1.astype(np.float32), size=(5, 3), mode="nearest")
    _closed = _can_frac >= 0.75
    _short5 = W1 & ~suff1 & (sL1 <= 0.03)
    # 开口（gap24）本体不是闭合冠层地面——冠在其周围
    # 而非其上，先验不适用于无冠开口格（第五轮实测：
    # 先验是清单 08 开口内等级增量的主源之一）。但开
    # 口多边形把带内冠下地面也圈了进来（西坡带 650
    # 待勘格中 468 格在 gap24 内、且多在冠下）——排除
    # 只限 gap24 ∩ 无冠（~W1），冠下格仍归伴生推定。
    _prior_t = Wn_face & _closed & ~suff & ~(gap24 & ~W1) & (
        (G4 == 9) | (_short5 & (G4 == 5)))
    # 第二十四轮（2026-11-30，Lijian 总则「所有的输入都要
    # 根据自己的后台数据／成图只能对比用」）：伴生推定先验
    # 层自生产判级链断开——开关 ORIMAP_PRIOR406 默认关
    # （=0）；代码与候选格计算保留，置 =1 可复现旧口径供
    # 对照渲染。关闭时候选格保持原级（待勘 9／不可信白 5
    # 不再转 406），PRIOR 全 False，台账记 candidates 数。
    _prior_on = os.environ.get("ORIMAP_PRIOR406", "0") != "0"
    if _prior_on and _prior_t.any():
        PRIOR = _prior_t
        G4 = G4.copy()
        G4[_prior_t] = 6
        PROV[_prior_t] = 9
    led["prior406"] = {
        "cells": int(PRIOR.sum()),
        "candidates": int(_prior_t.sum()),
        "enabled": bool(_prior_on),
        "rule": "B-11 伴生推定：林分内＋冠层闭合（窗冠层"
                "占比≥0.75）＋严线未过 → 默认 406 先验级"
                "（标记 PRIOR，仍在核查清单）；405/410 "
                "永不由先验给出；第二十四轮起默认断开"
                "（ORIMAP_PRIOR406=1 仅供对照渲染）"}
    lg("伴生推定（先验级 406）", int(PRIOR.sum()), "格",
       "（开关", "开" if _prior_on else "关·第二十四轮断开",
       "，候选", int(_prior_t.sum()), "格）")

    # ---------- 阶段 G（第十四轮修复包 4/5）：待勘开敞语
    # 境剔除＋最小面积同化 ----------
    # 第 4 项（多画自查 §2，Lijian 2026-11-29 批）：待勘
    # 浅蓝只许在「林地证据不足」语境——自查逐格量出的
    # 开敞语境待勘 405 格（邻域林地占比 <30%）删除并回
    # 归地面身份；清单已按审计格网真实足迹换算为链格
    # 索引（侧车 datasets/pending-open/），命中即删；
    # 混合语境（30–60%）格不在清单、不动、留待判。
    # 第 5 项（同批 §3＋2026-11-26 惯性则）：同符号连
    # 通分量低于规范最小面积（401/405/408 8 m²、406
    # 16 m²、410 5 m²）者按周边基质同化——分量外 2 格
    # 环内多数类（不含自身）接管；<2 m² 与 ≥2 m² 同一
    # 操作（自查口径前者「删/并入周边」、后者「同
    # 化」）。两遍扫描收口（同化后新生的亚最小分量再
    # 处理一遍）。保护：BED/gap24 格不改判（床体/开口
    # 口径优先）、断崖面 410 分量（CLIFF 相交者）不改
    # 判（2026-11-26 断崖裁定）；改判格同步清 PRIOR。
    # 层面积上限：同化只把格改给紧邻环的多数类、不新
    # 造层，改判量以被同化分量为界，不越地面单元。
    _g14 = {"pending_open_removed": 0,
            "pending_open_kept_nosuff": 0,
            "pending_open_clusters": 0,
            "assim_comps": 0, "assim_cells": 0,
            "assim_lt2_comps": 0, "assim_ge2_comps": 0,
            "assim_pass2_cells": 0,
            # v6.64 478 白门守关台账（阶段 G 最小面积同化）。
            "whitegate_kept_cells": 0, "whitegate_kept_comps": 0}
    try:
        # (a) 开敞待勘删除——清单驱动（第二版）：多画
        # 自查逐格量出的开敞语境待勘 405 格已按审计格
        # 网真实像素足迹换算为链格索引，存侧车
        # datasets/pending-open/；命中格内的待勘回归
        # 地面身份。第一版按链内邻域占比现算判据：实
        # 测只清审计格约半数（链内林地掩膜≠成图面邻
        # 域），且混合格被误清 13 格——改以批准清单为
        # 准，混合/林地语境格不在清单内、绝不动。
        _po_dir14 = os.path.join(
            os.path.dirname(os.path.abspath(__file__)),
            "datasets", "pending-open")
        _po_files14 = sorted(os.listdir(_po_dir14)) \
            if os.path.isdir(_po_dir14) else []
        for _fn14 in _po_files14:
            if not _fn14.endswith(".json"):
                continue
            _po14 = json.load(open(os.path.join(
                _po_dir14, _fn14), encoding="utf-8"))
            _anch14 = _po14.get("anchor") or [0, 0]
            if (abs(_anch14[0] - proj.lat0) * 111319.9 > 150
                    or abs(_anch14[1] - proj.lon0)
                    * 111319.9
                    * math.cos(math.radians(proj.lat0))
                    > 150):
                continue
            _g14["pending_open_clusters"] = int(
                _po14.get("n_label_cells") or 0)
            for _rc14 in _po14.get("cells_rc") or []:
                _r14, _c14 = int(_rc14[0]), int(_rc14[1])
                if G4[_r14, _c14] == 9:
                    # v6.65 证据门（item-09 调查）：删除待勘
                    # 须开敞证据充分（suff：3×5 窗脉冲汇集
                    # 严线，同白门 suff 口径）。清单足迹展开
                    # 曾把闭合林地待勘误删（穿透中位 0.043
                    # 的 1,476 格）——无证据不删、保留待勘
                    # 并计数明示。通用规则，与地点无关。
                    if not suff[_r14, _c14]:
                        _g14["pending_open_kept_nosuff"] += 1
                        continue
                    G4[_r14, _c14] = 1 if LAWN[_r14, _c14] \
                        else 0
                    PROV[_r14, _c14] = 11
                    _g14["pending_open_removed"] += 1
        if not _g14["pending_open_clusters"]:
            lg("阶段 G：⚠ 开敞待勘清单侧车未命中"
               "（datasets/pending-open/），第 4 项未执行")
        _MINA14 = {1: 8, 5: 8, 6: 16, 8: 8, 10: 5}
        _PROT14 = BED | gap24
        _NF14 = G4.shape[0]
        for _pass14 in range(2):
            _changed14 = False
            for _code14, _min14 in _MINA14.items():
                _m14 = (G4 == _code14)
                if not _m14.any():
                    continue
                _lab14, _n14 = ndimage.label(_m14,
                                             structure=ONES3)
                if not _n14:
                    continue
                _sz14 = ndimage.sum(
                    _m14, _lab14, range(1, _n14 + 1))
                _objs14 = ndimage.find_objects(_lab14)
                for _j14 in range(1, _n14 + 1):
                    if _sz14[_j14 - 1] >= _min14:
                        continue
                    _sl14 = _objs14[_j14 - 1]
                    _r0 = max(_sl14[0].start - 2, 0)
                    _r1 = min(_sl14[0].stop + 2, _NF14)
                    _c0 = max(_sl14[1].start - 2, 0)
                    _c1 = min(_sl14[1].stop + 2, _NF14)
                    _win14 = (slice(_r0, _r1),
                              slice(_c0, _c1))
                    _comp14 = (_lab14[_win14] == _j14)
                    if (_comp14 & _PROT14[_win14]).any():
                        continue
                    if _code14 == 10 and \
                            (_comp14 & CLIFF[_win14]).any():
                        continue
                    _ring14 = ndimage.binary_dilation(
                        _comp14, structure=ONES3,
                        iterations=2) & ~_comp14
                    _rc14 = G4[_win14][_ring14]
                    _rc14 = _rc14[_rc14 != _code14]
                    if _rc14.size == 0:
                        continue
                    _vals14, _cts14 = np.unique(
                        _rc14, return_counts=True)
                    _tgt14 = _vals14[int(
                        np.argmax(_cts14))]
                    _sub_g14 = G4[_win14]
                    # v6.64 478 白门守关（与阶段 D 同规则）：
                    # 目标 405 须分量全格 suff，否则保留原级；
                    # 只在第 0 遍计数（第 1 遍重拦同一分量
                    # 不重复计）。
                    if _tgt14 == 5 and not bool(
                            suff[_win14][_comp14].all()):
                        if _pass14 == 0:
                            _g14["whitegate_kept_cells"] += int(
                                _comp14.sum())
                            _g14["whitegate_kept_comps"] += 1
                        continue
                    _sub_g14[_comp14] = _tgt14
                    _sub_p14 = PROV[_win14]
                    _sub_p14[_comp14] = 10
                    _sub_pr14 = PRIOR[_win14]
                    _sub_pr14[_comp14] = False
                    _changed14 = True
                    if _pass14 == 0:
                        _g14["assim_comps"] += 1
                        _g14["assim_cells"] += int(
                            _comp14.sum())
                        if _sz14[_j14 - 1] < 2:
                            _g14["assim_lt2_comps"] += 1
                        else:
                            _g14["assim_ge2_comps"] += 1
                    else:
                        _g14["assim_pass2_cells"] += int(
                            _comp14.sum())
            if not _changed14:
                break
    except Exception as _ge14:
        lg(f"阶段 G 跳过（{_ge14}）", 0, "")
    led["stageG_r14"] = _g14
    lg("阶段 G：开敞待勘剔除（簇）",
       _g14["pending_open_clusters"], "簇")
    lg("阶段 G：开敞待勘剔除", _g14["pending_open_removed"],
       "格（证据门保留待勘",
       _g14["pending_open_kept_nosuff"], "格）")
    lg("阶段 G：最小面积同化", _g14["assim_cells"], "格")
    lg("阶段 G：最小面积同化白门保留",
       _g14["whitegate_kept_cells"], "格 /",
       _g14["whitegate_kept_comps"], "分量")

    # ---------- 阶段 H（第十八轮，西坡 GPT 方法裁定步 0/3）：
    # 默认露底收口。步 0 反查（冻结 r17，窗口 E −335..−135、
    # N −65..165）实证：图面白格 7,779 中 G=0 无面露底
    # 2,843 格为最大宗——G=0 不产面、纸面透出成无证据白，
    # 既非 405 亦非待勘。按 GPT 步 3 口径逐格追底：林地
    # 身份（Wn_face）内且通行未定者 → 待勘 9（成面浅蓝）；
    # 公园内、林地身份外者 → 草坪 1（2026-11-26 园内未认
    # 领开敞地默认草坪裁定）。RESERVED（路/建筑/水/铺装掩
    # 膜）、gap24 已核开口、BED 床体一律不动（开口则）；
    # 本阶段不产生任何新通行性判级（5/6/8/10 零新增），
    # PROV 记 12。
    # 作用域：第十八轮只裁西坡窗口——收进判级链既有西窗
    # WIN（本轮窗口 E −335..−135、N −65..165 完整落在
    # WIN 内）；全幅生效版实测待勘 +50,884 格、与冻结工作
    # 链待勘参照对账翻掉清单第 09 项，故本轮不全幅推开，
    # 全幅推广留待参照口径更新后另轮。
    # 第二十一轮：作用域开关 ORIMAP_STAGE_H_SCOPE——win（默认，
    # 第十八轮生产口径，逐格不变）／full（全幅）／off（整段不
    # 路由，等价 H 前状态）。除作用域外规则一字不动。
    # ORIMAP_DIAG_DUMP 给定时在 H 执行前落阶段快照（G/PRIOR/
    # PROV 与 H 的输入掩膜），纯诊断、不改任何输出。
    _scope18 = os.environ.get("ORIMAP_STAGE_H_SCOPE", "win")
    if os.environ.get("ORIMAP_DIAG_DUMP"):
        np.savez_compressed(
            os.environ["ORIMAP_DIAG_DUMP"],
            G_pre=G4, PRIOR_pre=PRIOR, PROV_pre=PROV,
            Wn_face=Wn_face, RESERVED=RESERVED, gap24=gap24,
            BED=BED, PARK=PARK)
    # v6.64 item-09：H 前快照 G_preH（H 改动之前的 G4，即原通道
    # 终局前状态；H 本身只动 G==0 行）。随 compute() 返回
    # grid_preH，供生产 grading.npz 落盘——写盘处在
    # orienteering_map.py 的 _sv_gc 组装（另案接线，见报告）；
    # 仪器 09(ii) 读 npz 的 G_preH，缺失时记 FAIL、不回退终局格。
    G_preH = G4.copy()
    led["stageH_pre_pending_cells"] = int((G_preH[EXT] == 9).sum())
    led["stageH_pre_pending_frame"] = (
        "EXT rect (185:1045, 65:1165)；仪器 09(ii) 在 EXTM 图体"
        "有效掩膜内重算，两数口径差为图体外格")
    _win18 = np.zeros((NF, NF), bool)
    if _scope18 == "full":
        _win18[:] = True
    elif _scope18 == "win":
        _win18[WIN] = True
    _zero18 = (G4 == 0) & ~RESERVED & ~gap24 & ~BED & _win18
    # v6.65 证据门（item-09 调查，7.3 已证）：G=0 有两种成因
    # ——无读数（真未定）与读数为空地（可测开敞格）。林内
    # G=0 只在采样不充分（~suff，白门同口径）时路由待勘；
    # suff 格按窗口结构判级（GSTRUCT 低带份额分档，与 MAIN
    # 同规则）成面承接露底，不误报待勘。旧法无条件路由：
    # 新增待勘 2,059 格中 86% 可测、新增精度 12.8%。通用
    # 规则：待勘的进出都须证据（与阶段 G 删除门、白门同源）。
    _pend18 = _zero18 & Wn_face & ~suff
    _graded18 = _zero18 & Wn_face & suff
    _lawn18 = _zero18 & ~Wn_face & PARK
    if _pend18.any() or _lawn18.any() or _graded18.any():
        G4 = G4.copy()
        G4[_pend18] = 9
        G4[_graded18] = GSTRUCT[_graded18]
        G4[_lawn18] = 1
        PROV[_pend18 | _lawn18 | _graded18] = 12
        PRIOR = PRIOR & ~_pend18
    led["stageH_r18"] = {"to_pending": int(_pend18.sum()),
                         "to_graded_suff": int(_graded18.sum()),
                         "to_lawn": int(_lawn18.sum()),
                         "scope": _scope18,
                         "rule": "R18 GPT步0/3＋v6.65 证据门：G=0露底"
                                 "按林地身份分流（林内采样不充分→"
                                 "待勘9／林内可测→窗口结构判级／"
                                 "园内林外→草坪1）；RESERVED/gap24/"
                                 "BED 不动"}
    lg("阶段 H：露底收口 待勘", int(_pend18.sum()),
       "格／可测判级", int(_graded18.sum()),
       "格／草坪", int(_lawn18.sum()), "格")

    # ---------- 面化（收官：分量轮廓→简化→Chaikin，漂移守卫
    # ＋第十九轮覆盖忠实修复，见 _coverage_repair） --
    faces = []
    coverage_parts = []
    face_stats = {}
    covfix_stats = {}
    for code, kind in KIND_OF.items():
        m = (G4 == code)
        if not m.any():
            continue
        lab, nb = ndimage.label(m, structure=ONES3)
        sizes = ndimage.sum(m, lab, range(1, nb + 1)) \
            if nb else np.array([])
        made = 0
        cells_made = 0
        cst = {}
        for j in range(1, nb + 1):
            cm = (lab == j)
            a = int(sizes[j - 1])
            # 外国格守卫输入：分量 bbox±3 格内、非本分量
            # 且异类码的格心（同类他分量不算外国）；已核
            # 开口格心单列（不论其码）
            _ys, _xs = np.where(cm)
            _r0 = max(int(_ys.min()) - 3, 0)
            _r1 = min(int(_ys.max()) + 4, NF)
            _c0 = max(int(_xs.min()) - 3, 0)
            _c1 = min(int(_xs.max()) + 4, NF)
            _subG = G4[_r0:_r1, _c0:_c1]
            _subcm = cm[_r0:_r1, _c0:_c1]
            _fm = (~_subcm) & (_subG != code)
            _fr, _fc = np.where(_fm)
            if len(_fr):
                _fpts = np.stack([_fc + _c0 - 614.5,
                                  614.5 - (_fr + _r0)], axis=1)
                _foreign = (_fpts, _subG[_fm])
            else:
                _foreign = (np.zeros((0, 2)), np.zeros(0, int))
            _gm = (~_subcm) & gap24[_r0:_r1, _c0:_c1]
            _gr, _gc2 = np.where(_gm)
            _gap_pts = (np.stack([_gc2 + _c0 - 614.5,
                                  614.5 - (_gr + _r0)], axis=1)
                        if len(_gr) else np.zeros((0, 2)))
            poly_en = _comp_poly(cm, a, stats=cst,
                                 foreign=_foreign,
                                 gap_pts=_gap_pts)
            if poly_en is None:
                continue
            poly_xy = bridge.poly_to_xy(poly_en)
            if poly_xy is None or poly_xy.is_empty:
                continue
            faces.append((kind, poly_xy))
            made += 1
            cells_made += a
        # 差分覆盖域＝源格并集（第十九轮根治②）：身份面
        # 按格并集裁切，不再按平滑多边形——缩进环带里不
        # 再有垫底色存活。逐类整掩膜建一次（游程矩形）。
        cu_en = _cell_union_poly(m)
        if cu_en is not None:
            cu_xy = bridge.poly_to_xy(cu_en)
            if cu_xy is not None and not cu_xy.is_empty:
                coverage_parts.append(cu_xy)
        if cst:
            cst["cov_before_rate"] = round(
                cst.get("cov_before", 0) / max(1, cst.get("cells", 1)), 4)
            cst["cov_after_rate"] = round(
                cst.get("cov_after", 0) / max(1, cst.get("cells", 1)), 4)
            covfix_stats[CNAME[code]] = cst
        face_stats[CNAME[code]] = {"components": int(nb),
                                   "faces": made,
                                   "cells": int(m.sum()),
                                   "cells_in_faces": cells_made}
    coverage = unary_union(coverage_parts) if coverage_parts else None
    led["faces"] = face_stats
    _rev_by_code = {}
    _gap_b = _gap_a = _f_after = _f_cut = 0
    for _v in covfix_stats.values():
        for _cd, _n in _v.get("foreign_new_by_code",
                              {}).items():
            _rev_by_code[_cd] = _rev_by_code.get(_cd, 0) + _n
        _gap_b += _v.get("gap_new_before_cut", 0)
        _gap_a += _v.get("gap_new_after_cut", 0)
        _f_after += _v.get("foreign_new_after_cut", 0)
        _f_cut += _v.get("foreign_cut_cells", 0)
    led["coverage_fix_r19"] = {
        "rule": "平滑面必须盖住源格并集（判据＝源格中心落入"
                "面内）；差分覆盖域改源格并集；容差 "
                "GROW=2.6 m／TOL=0.35 m 先定后用；修复不得"
                "越出自家格并集（加容差）——相对旧候选新盖"
                "住的异类格心／已核开口格心按整格切除",
        "per_class": covfix_stats,
        "reverse_check": {
            "foreign_new_by_code_before_cut": _rev_by_code,
            "foreign_cut_cells": _f_cut,
            "foreign_new_after_cut": _f_after,
            "gap24_new_before_cut": _gap_b,
            "gap24_new_after_cut": _gap_a}}
    lg("覆盖忠实修复：", {k: (v.get("cov_before_rate"),
                              v.get("cov_after_rate"))
                          for k, v in covfix_stats.items()})
    lg("反向检查（新盖异类格心切除后）：", _f_after,
       "／开口：", _gap_a)
    led["final"] = {"areas_full": _areas_of(G4),
                    "areas_extent": _areas_of(G4[EXT])}
    lg("面化毕：", {k: v["faces"] for k, v in face_stats.items()})
    # 身份垫底面源格掩膜（green_ground；供 verify 逐类
    # 面格覆盖率量测身份面——其源是 areas 身份面栅格化，
    # 与判级格同帧同格口径）。
    try:
        _idg = mask_of({"green_ground"})
    except Exception:
        _idg = None
    return {"faces": faces, "coverage_xy": coverage, "grid": G4,
            "grid_preH": G_preH, "prior": PRIOR, "prov": PROV,
            "ledger": led, "identity_ground_mask": _idg,
            "guard410_not_applied_mask":
                _guard_not_applied_mask}


def residual_faces(areas, extra_polys, grid, proj):
    """残格回填（engine-landing 第五轮，任务 4d）：判级
    格有定级、但面表（含建筑/冠层面）在该格无任何覆
    盖的格——两步差分交界处的小孔（第三轮遗留 1,592
    格口径）与被切碎丢失的小面。按格级逐格补面（面
    化口径同主面化），只补图幅内（EXT 窗）且级∈
    {1,5,6,8,9,10} 的格。返回 (faces, cells)。"""
    from PIL import Image as _Im, ImageDraw as _IDr
    bridge = _Bridge(proj)
    img = _Im.new("1", (NF, NF), 0)
    dr = _IDr.Draw(img)

    def _burn(poly_xy):
        try:
            p_en = bridge.poly_to_en(poly_xy)
        except Exception:
            return
        if p_en is None or p_en.is_empty:
            return
        parts = list(p_en.geoms) if hasattr(p_en, "geoms") \
            else [p_en]
        for q in parts:
            if q.geom_type != "Polygon" or q.is_empty:
                continue
            ext = [(x + 614.5, 614.5 - y)
                   for x, y in q.exterior.coords]
            if len(ext) >= 3:
                dr.polygon(ext, fill=1)
            for ring in q.interiors:
                hole = [(x + 614.5, 614.5 - y)
                        for x, y in ring.coords]
                if len(hole) >= 3:
                    dr.polygon(hole, fill=0)

    for _k, _p in areas:
        if _p is not None and not _p.is_empty:
            _burn(_p)
    for _p in extra_polys or ():
        if _p is not None and not _p.is_empty:
            _burn(_p)
    cov = np.asarray(img, bool)
    body = np.zeros((NF, NF), bool)
    body[EXT] = True
    holes = body & ~cov & np.isin(grid, (1, 5, 6, 8, 9, 10))
    faces = []
    total = int(holes.sum())
    if total:
        for code, kind in KIND_OF.items():
            m = holes & (grid == code)
            if not m.any():
                continue
            lab, nb = ndimage.label(m, structure=ONES3)
            sizes = ndimage.sum(m, lab, range(1, nb + 1)) \
                if nb else np.array([])
            for j in range(1, nb + 1):
                cm = (lab == j)
                poly_en = _comp_poly(cm, int(sizes[j - 1]))
                if poly_en is None:
                    continue
                poly_xy = bridge.poly_to_xy(poly_en)
                if poly_xy is None or poly_xy.is_empty:
                    continue
                faces.append((kind, poly_xy))
    return faces, total


def _comp_poly(cm, area_cells, stats=None, foreign=None,
               gap_pts=None):
    """分量掩膜 → stage EN 多边形（格坐标→EN：E=c−614.5,
    N=614.5−r）。≥9 m² 走 simplify 0.8＋Chaikin×2＋漂移守卫；
    小分量原样轮廓（数据纪律：不丢格）。候选一律再过
    _coverage_repair（第十九轮覆盖忠实根治）：平滑面必须
    盖住源格并集（判据＝源格中心落入面内）。foreign/
    gap_pts 为外国格守卫输入（见 _coverage_repair）。"""
    ys, xs = np.where(cm)
    r0, r1 = max(ys.min() - 1, 0), min(ys.max() + 2, NF)
    c0, c1 = max(xs.min() - 1, 0), min(xs.max() + 2, NF)
    sub = cm[r0:r1, c0:c1]
    contours = measure.find_contours(sub.astype(float), 0.5,
                                     fully_connected="high")
    rings = []
    for cc in contours:
        if len(cc) < 4:
            continue
        xy = np.stack([cc[:, 1] + c0, cc[:, 0] + r0], axis=1)
        rings.append((abs(Polygon(xy).area), xy))
    if not rings:
        return None
    rings.sort(key=lambda t: -t[0])
    ext_g = rings[0][1]
    holes_g = [xy for a, xy in rings[1:] if a >= 9.0]

    def to_en(xy):
        return np.stack([xy[:, 0] - 614.5, 614.5 - xy[:, 1]], axis=1)

    cand = None
    if area_cells >= 9:
        p = Polygon(ext_g).simplify(0.8)
        if not p.is_empty and p.geom_type == "Polygon":
            ext = _chaikin(np.asarray(p.exterior.coords)[:-1], 2)
            hs = []
            for ring in p.interiors:
                hh = _chaikin(np.asarray(ring.coords)[:-1], 2)
                if Polygon(hh).area >= 9.0:
                    hs.append(to_en(hh))
            c2 = Polygon(to_en(ext), hs)
            if c2.is_valid and abs(c2.area - area_cells) <= \
                    max(6.0, 0.10 * area_cells):
                cand = c2
    if cand is None:
        try:
            raw = Polygon(to_en(ext_g),
                          [to_en(h) for h in holes_g])
            if not raw.is_empty:
                cand = raw
        except Exception:
            return None
    if cand is None:
        return None
    return _coverage_repair(cand, cm, stats, foreign=foreign,
                            gap_pts=gap_pts)


# ---------- 覆盖忠实（第十九轮根治，Lijian 2026-11-29
# 改令「不要堆屎，要彻底解决问题」） ----------
# 根因（r18 诊断实证）：平滑把多边形系统性缩进源格并集
# 1–2 m，身份差分又按这套缩进轮廓裁切——任何面压在异
# 色垫底上都露出一圈 1–2 m 垫底色环（待勘压浅绿垫底只
# 是最显眼一例）。本节为全类共用的成面机制，不给任何
# 单类开小灶：①每张面平滑后必须仍盖住源格并集（判据
# ＝源格中心落入面内）；②边界仍是自然曲线，但骑在格
# 并集外缘上、不许系统性内缩。覆盖与平滑冲突时覆盖优
# 先：平滑只在覆盖约束内做（回收后轻圆角、收口裁回格
# 并集微外扩带）。
_COV_GROW = 2.6   # 回收带宽 m（诊断实测环带最大内侵
                  # 2.2 m，留 0.4 m 余量；先定后用）
_COV_TOL = 0.35   # 格并集微外扩容差 m（外溢封顶）


def _cell_union_poly(cm):
    """分量掩膜 → 精确格并集多边形（stage EN；逐行游程
    矩形并集）。格 (r,c) → E∈[c−615, c−614]、
    N∈[614−r, 615−r]，格心 (c−614.5, 614.5−r)。"""
    rects = []
    rows = np.where(cm.any(axis=1))[0]
    for r in rows:
        row = cm[r]
        d = np.diff(row.astype(np.int8))
        starts = list(np.where(d == 1)[0] + 1)
        ends = list(np.where(d == -1)[0])
        if row[0]:
            starts = [0] + starts
        if row[-1]:
            ends = ends + [len(row) - 1]
        y0, y1 = 614.0 - int(r), 615.0 - int(r)
        for s, e in zip(starts, ends):
            rects.append(Polygon([(s - 615.0, y0),
                                  (e - 614.0, y0),
                                  (e - 614.0, y1),
                                  (s - 615.0, y1)]))
    if not rects:
        return None
    return unary_union(rects)


def _centres_en(cm):
    ys, xs = np.where(cm)
    return np.stack([xs - 614.5, 614.5 - ys], axis=1)


def _cov_mask(poly, pts):
    if poly is None or poly.is_empty or not len(pts):
        return np.zeros(len(pts), bool)
    try:
        return _sh.contains(poly, _sh.points(pts))
    except Exception:
        return np.zeros(len(pts), bool)


def _cov_mask_c(poly, pts):
    """covers 口径（边界也算盖住）——外国格守卫专用，
    比 contains 严：格心压线即算新压盖、须切除。"""
    if poly is None or poly.is_empty or not len(pts):
        return np.zeros(len(pts), bool)
    try:
        return _sh.covers(poly, _sh.points(pts))
    except Exception:
        return np.zeros(len(pts), bool)


def _coverage_repair(cand, cm, stats=None, foreign=None,
                     gap_pts=None):
    """平滑候选 → 覆盖忠实面（stage EN）。步骤：格并集
    ∩候选外扩 _COV_GROW 带回收缩进环带 → Chaikin×1 轻
    圆角（覆盖不低于回收后才采用）→ 裁回格并集微外扩
    _COV_TOL 带（外溢封顶、孔洞格心不被吞）→ 残格圆盘
    补丁（同裁进外扩带）→ 外国格守卫（GPT 第十八轮审阅
    加严：修复只解决内缩、不许外扩占地——相对旧候选新
    盖住的异类格心、已核开口格心一律按其整格方块切除，
    切后复检须为 0；方块互不相交，切除不伤自家格心）。
    foreign=(异类格心 EN 数组, 其 G4 码数组)；gap_pts=
    已核开口格心 EN 数组。任一步失败回退到上一步结果；
    全程失败返回原候选并在 stats 记 fallback。"""
    pts = _centres_en(cm)
    cov0 = _cov_mask(cand, pts)
    if stats is not None:
        stats["comps"] = stats.get("comps", 0) + 1
        stats["cells"] = stats.get("cells", 0) + int(len(pts))
        stats["cov_before"] = stats.get("cov_before", 0) \
            + int(cov0.sum())
    try:
        cellu = _cell_union_poly(cm)
        if cellu is None or cellu.is_empty:
            return cand
        band = cellu.buffer(_COV_TOL)
        base = cand
        if not base.is_valid:
            base = base.buffer(0)
        try:
            rep = unary_union(
                [base, cellu.intersection(base.buffer(_COV_GROW))])
        except Exception:
            base = unary_union(
                [q.buffer(0) for q in _poly_parts(base)])
            rep = unary_union(
                [base, cellu.intersection(base.buffer(_COV_GROW))])
        # Chaikin×1 轻圆角：只圆回收台阶，覆盖不降才用
        try:
            parts = []
            for q in _poly_parts(rep):
                ext = _chaikin(np.asarray(q.exterior.coords)[:-1], 1)
                if len(ext) < 3:
                    parts.append(q)
                    continue
                hs = []
                ok_h = True
                for ring in q.interiors:
                    hh = _chaikin(np.asarray(ring.coords)[:-1], 1)
                    if len(hh) >= 3:
                        hs.append(hh)
                    else:
                        ok_h = False
                if not ok_h:
                    parts.append(q)
                    continue
                p2 = Polygon(ext, hs)
                if not p2.is_valid:
                    p2 = p2.buffer(0)
                if not p2.is_empty:
                    parts.append(p2)
            if parts:
                rep2 = unary_union(parts)
                if int(_cov_mask(rep2, pts).sum()) >= \
                        int(_cov_mask(rep, pts).sum()):
                    rep = rep2
                elif stats is not None:
                    stats["chaikin_rejected"] = \
                        stats.get("chaikin_rejected", 0) + 1
        except Exception:
            pass
        # 收口：裁回格并集微外扩带（外溢封顶）
        try:
            rep = rep.intersection(band)
            if not rep.is_valid:
                rep = rep.buffer(0)
        except Exception:
            pass
        cov = _cov_mask(rep, pts)
        miss = pts[~cov]
        if len(miss):
            if stats is not None:
                stats["discs"] = stats.get("discs", 0) \
                    + int(len(miss))
            discs = unary_union(
                [_sh.Point(float(x), float(y)).buffer(
                    0.8, resolution=4) for x, y in miss])
            rep = unary_union([rep, discs.intersection(band)])
            cov = _cov_mask(rep, pts)
        # 外国格守卫：相对旧候选新盖住的异类格心／已核
        # 开口格心，按整格方块切除，切后复检
        try:
            cut_pts = []
            fpts = fcodes = None
            new_f = new_g = None
            if foreign is not None and len(foreign[0]):
                fpts, fcodes = foreign
                new_f = _cov_mask_c(rep, fpts) \
                    & ~_cov_mask_c(cand, fpts)
                if new_f.any():
                    cut_pts.append(fpts[new_f])
                    if stats is not None:
                        d = stats.setdefault(
                            "foreign_new_by_code", {})
                        for cd in np.unique(fcodes[new_f]):
                            d[str(int(cd))] = d.get(
                                str(int(cd)), 0) + int(
                                (fcodes[new_f] == cd).sum())
            if gap_pts is not None and len(gap_pts):
                new_g = _cov_mask_c(rep, gap_pts) \
                    & ~_cov_mask_c(cand, gap_pts)
                if new_g.any():
                    cut_pts.append(gap_pts[new_g])
                    if stats is not None:
                        stats["gap_new_before_cut"] = \
                            stats.get("gap_new_before_cut", 0) \
                            + int(new_g.sum())
            if cut_pts:
                cp = np.concatenate(cut_pts)
                sq = unary_union([
                    Polygon([(x - 0.5, y - 0.5), (x + 0.5, y - 0.5),
                             (x + 0.5, y + 0.5), (x - 0.5, y + 0.5)])
                    for x, y in cp])
                rep = rep.difference(sq)
                if not rep.is_valid:
                    rep = rep.buffer(0)
                cov = _cov_mask(rep, pts)
                if stats is not None:
                    stats["foreign_cut_cells"] = stats.get(
                        "foreign_cut_cells", 0) + int(len(cp))
                    if fpts is not None:
                        stats["foreign_new_after_cut"] = \
                            stats.get("foreign_new_after_cut", 0) \
                            + int((_cov_mask_c(rep, fpts)
                                   & ~_cov_mask_c(cand, fpts)).sum())
                    if gap_pts is not None and len(gap_pts):
                        stats["gap_new_after_cut"] = stats.get(
                            "gap_new_after_cut", 0) + int(
                            (_cov_mask_c(rep, gap_pts)
                             & ~_cov_mask_c(cand, gap_pts)).sum())
        except Exception:
            pass
        if stats is not None:
            stats["cov_after"] = stats.get("cov_after", 0) \
                + int(cov.sum())
            stats["miss"] = stats.get("miss", 0) \
                + int((~cov).sum())
        if rep is None or rep.is_empty:
            if stats is not None:
                stats["fallback"] = stats.get("fallback", 0) + 1
            return cand
        return rep
    except Exception:
        if stats is not None:
            stats["fallback"] = stats.get("fallback", 0) + 1
        return cand


def _stage_B(G0, U, gap24, bed, lg):
    """full_pipeline stage_B 同码（输入输出改内存直传）。"""
    CID = np.zeros((NF, NF), np.int32)
    comps = []
    nxt = 0
    for g in (5, 6, 8, 10):
        lb, nb = ndimage.label(G0 == g, structure=ONES3)
        for j in range(1, nb + 1):
            nxt += 1
            m = lb == j
            CID[m] = nxt
            comps.append((nxt, g, int(m.sum())))
    sizes = np.zeros(nxt + 1, int)
    cgrade = np.zeros(nxt + 1, int)
    for cid, g, n in comps:
        sizes[cid] = n
        cgrade[cid] = g
    CBI = {c: i for i, c in enumerate(CODELIST)}
    per = np.zeros(nxt + 1, np.uint16)
    dia = np.zeros(nxt + 1, np.uint16)
    BIT = np.zeros(12, np.uint16)
    for c, i in CBI.items():
        BIT[c + 1] = np.uint16(1 << i)

    def accum_pairs(A1, B1, acc):
        m = (CID[A1] > 0) & (CID[A1] != CID[B1])
        src = CID[A1][m]
        cls = G0[B1][m]
        np.bitwise_or.at(acc, src, BIT[cls + 1])

    accum_pairs((slice(None, -1), slice(None)),
                (slice(1, None), slice(None)), per)
    accum_pairs((slice(1, None), slice(None)),
                (slice(None, -1), slice(None)), per)
    accum_pairs((slice(None), slice(None, -1)),
                (slice(None), slice(1, None)), per)
    accum_pairs((slice(None), slice(1, None)),
                (slice(None), slice(None, -1)), per)
    accum_pairs((slice(None, -1), slice(None, -1)),
                (slice(1, None), slice(1, None)), dia)
    accum_pairs((slice(1, None), slice(1, None)),
                (slice(None, -1), slice(None, -1)), dia)
    accum_pairs((slice(None, -1), slice(1, None)),
                (slice(1, None), slice(None, -1)), dia)
    accum_pairs((slice(1, None), slice(None, -1)),
                (slice(None, -1), slice(1, None)), dia)

    def comp_overlap(mask):
        return np.bincount(CID[mask], minlength=nxt + 1)

    ov_lawn = comp_overlap((U == 2))
    ov_bed = comp_overlap(bed)
    ov_gap = comp_overlap(gap24)
    adj_gap = np.zeros(nxt + 1, bool)
    dil4 = ndimage.binary_dilation(gap24, structure=CROSS)
    dil8 = ndimage.binary_dilation(gap24, structure=ONES3)
    adj_gap |= comp_overlap(dil4 & ~gap24) > 0
    adj_gap |= comp_overlap(dil8 & ~gap24) > 0
    border = np.zeros(nxt + 1, bool)
    for sl in ((slice(0, 1), slice(None)),
               (slice(-1, None), slice(None)),
               (slice(None), slice(0, 1)),
               (slice(None), slice(-1, None))):
        ids = np.unique(CID[sl])
        border[ids[ids > 0]] = True
    dia_gap = comp_overlap(dil8 & ~dil4 & ~gap24) > 0
    G1 = G0.copy()
    used = []
    n_cand = 0
    for cid, g, n in comps:
        if g == 10:
            continue
        n_cand += 1
        pbits = per[cid]
        pclasses = [c for c in CODELIST if pbits >> CBI[c] & 1]
        reasons = []
        if border[cid]:
            reasons.append("border")
        if any(v in (-1, 0, 1, 9) for v in pclasses):
            reasons.append("exit-class")
        softer = [v for v in pclasses
                  if v in RANK and RANK[v] < RANK[g]]
        if softer:
            reasons.append("softer-neighbour")
        harder = [v for v in pclasses
                  if v in RANK and RANK[v] > RANK[g]]
        if len(harder) > 1:
            reasons.append("two-harder")
        if ov_lawn[cid] > 0:
            reasons.append("lawn-cell")
        if ov_bed[cid] > 0:
            reasons.append("bed-cell")
        if ov_gap[cid] > 0:
            reasons.append("gap-overlap")
        elif adj_gap[cid]:
            reasons.append("gap-adjacent")
        target = harder[0] if len(harder) == 1 else None
        if target is not None and not reasons:
            dbits = dia[cid]
            dclasses = [c for c in CODELIST if dbits >> CBI[c] & 1]
            esc = [v for v in dclasses
                   if v in (-1, 0, 1)
                   or (v in RANK and RANK[v] < RANK[g])]
            if esc or dia_gap[cid]:
                continue
            if n <= 9:
                used.append((cid, g, target, n))
    for cid, g, target, n in used:
        G1[CID == cid] = target
    lg("阶段B 同化 ≤9：", len(used), "斑 /",
       int(sum(u[3] for u in used)), "m²（候选", n_cand, "）")
    return G1


def _stage_C(G1, U, RESERVED, gap24, glab, bed, W1, LAWN, ROAD,
             HV, lg):
    """full_pipeline stage_C 同码（分半格改由 ppen 数据格供）。"""
    OBJ = np.full((NF, NF), 3, np.int32)
    OBJ[LAWN] = 2
    OBJ[W1] = 1
    OBJ[ROAD] = 0

    def pooled(F):
        out = np.zeros_like(F)
        for u in range(4):
            m = OBJ == u
            out[m] = _boxsum(np.where(m, F, 0.0), 5, 3)[m]
        return out

    def ladder(s):
        return np.select([s <= 0.03, s <= 0.15, s <= 0.32],
                         [5, 6, 8], 10).astype(np.int16)

    HALF_G = []
    ONESF = np.ones((NF, NF))
    for hf in (0, 1):
        BPp = pooled(HV[f"BAND_h{hf}"])
        TPp = pooled(HV[f"TOT_h{hf}"])
        PPp = pooled(HV[f"PPEN_h{hf}"])
        CVp = pooled((HV[f"PPEN_h{hf}"] > 0).astype(np.float64))
        NCp = pooled(ONESF)
        with np.errstate(invalid="ignore", divide="ignore"):
            SLp = np.where(TPp > 0, BPp / np.maximum(TPp, 1), 0.0)
            CVf = np.where(NCp > 0, CVp / np.maximum(NCp, 1), 0.0)
        suff = (PPp >= 100) & (CVf >= 0.60)
        HALF_G.append(np.where(suff, ladder(SLp), 9)
                      .astype(np.int16).ravel())
    BAR = RESERVED | gap24 | bed | (G1 == 9) | (U != 1)
    ZONE = (U == 1) & np.isin(G1, GREEN) & ~BAR
    zlab, nz = ndimage.label(ZONE, structure=CROSS)
    cnt = {g: _boxsum(np.isin(G1, (g,)).astype(np.float64), 5, 3)
           for g in GREEN}
    tot_w = sum(cnt.values())
    with np.errstate(invalid="ignore", divide="ignore"):
        PROF = {g: np.where(tot_w > 0,
                            cnt[g] / np.maximum(tot_w, 1), 0.0)
                for g in GREEN}
    patch_id = np.zeros((NF, NF), np.int32)
    patches = []
    npid = 0
    comp_cells_total = {}
    for comp in range(1, nz + 1):
        cm = zlab == comp
        comp_cells_total[comp] = int(cm.sum())
        for g in GREEN:
            lb, nb = ndimage.label(cm & (G1 == g), structure=CROSS)
            for j in range(1, nb + 1):
                npid += 1
                m = lb == j
                patch_id[m] = npid
                idx = np.where(m.ravel())[0]
                pv = np.stack([PROF[gg][m] for gg in GREEN], axis=1)
                patches.append({"pid": npid, "comp": comp,
                                "grade": g, "idx": idx,
                                "cells": int(len(idx)),
                                "prof": pv.sum(axis=0),
                                "pmin": pv.min(axis=0),
                                "pmax": pv.max(axis=0)})
    patch_by_id = {p["pid"]: p for p in patches}
    comp_patches = {}
    for p in patches:
        comp_patches.setdefault(p["comp"], []).append(p["pid"])
    padj = {p["pid"]: set() for p in patches}
    for (Aa, Bb) in ((patch_id[:, :-1], patch_id[:, 1:]),
                     (patch_id[:-1, :], patch_id[1:, :])):
        m = (Aa > 0) & (Bb > 0) & (Aa != Bb)
        for a, b in zip(Aa[m].tolist(), Bb[m].tolist()):
            padj[a].add(b)
            padj[b].add(a)

    def is_bridge(p):
        ys, xs = p["idx"] // NF, p["idx"] % NF
        if min(ys.max() - ys.min() + 1, xs.max() - xs.min() + 1) > 1:
            return False
        rest = [q for q in comp_patches[p["comp"]] if q != p["pid"]]
        if not rest:
            return False
        seen, groups = set(), []
        restset = set(rest)
        for q in rest:
            if q in seen:
                continue
            stack, cells = [q], 0
            seen.add(q)
            while stack:
                x = stack.pop()
                cells += patch_by_id[x]["cells"]
                for y in padj[x] & restset:
                    if y not in seen:
                        seen.add(y)
                        stack.append(y)
            groups.append(cells)
        return len([c for c in groups if c >= 10]) >= 2

    bridge_pids = {p["pid"] for p in patches if is_bridge(p)}
    TAU, SPAN = 0.30, 0.60
    REG, adj = {}, {}
    for p in patches:
        i = p["pid"]
        REG[i] = {"patches": [i], "cells": p["cells"],
                  "comp": p["comp"], "sumV": p["prof"].copy(),
                  "pmin": p["pmin"].copy(), "pmax": p["pmax"].copy(),
                  "bridge": i in bridge_pids,
                  "counts": Counter({p["grade"]: p["cells"]})}
        adj[i] = set()
    PAIRS = {}
    for a, nbrs in padj.items():
        for b in nbrs:
            if a < b:
                PAIRS[(a, b)] = PAIRS.get((a, b), 0) + 1
    for (a, b) in PAIRS:
        adj[a].add(b)
        adj[b].add(a)
    alive = set(REG.keys())
    next_rid = npid + 1

    def reg_prof(R):
        return R["sumV"] / max(R["cells"], 1)

    def pair_key(X, Y):
        return (X, Y) if X < Y else (Y, X)

    def try_push(heap, X, Y, tie):
        if X not in alive or Y not in alive or X == Y:
            return
        RX, RY = REG[X], REG[Y]
        if RX["comp"] != RY["comp"] or RX["bridge"] or RY["bridge"]:
            return
        if pair_key(X, Y) not in PAIRS:
            return
        d = float(np.max(np.abs(reg_prof(RX) - reg_prof(RY))))
        if d <= TAU:
            tie[0] += 1
            heapq.heappush(heap, (d, tie[0], X, Y))

    heap, tie = [], [0]
    for (a, b) in list(PAIRS.keys()):
        try_push(heap, a, b, tie)
    merges = 0
    while heap:
        d, _, X, Y = heapq.heappop(heap)
        if X not in alive or Y not in alive or X == Y:
            continue
        RX, RY = REG[X], REG[Y]
        if RX["comp"] != RY["comp"] or RX["bridge"] or RY["bridge"]:
            continue
        if pair_key(X, Y) not in PAIRS:
            continue
        dc = float(np.max(np.abs(reg_prof(RX) - reg_prof(RY))))
        if abs(dc - d) > 1e-9:
            try_push(heap, X, Y, tie)
            continue
        if dc > TAU:
            continue
        pmin = np.minimum(RX["pmin"], RY["pmin"])
        pmax = np.maximum(RX["pmax"], RY["pmax"])
        if float(np.max(pmax - pmin)) > SPAN:
            continue
        T = next_rid
        next_rid += 1
        REG[T] = {"patches": RX["patches"] + RY["patches"],
                  "cells": RX["cells"] + RY["cells"],
                  "comp": RX["comp"],
                  "sumV": RX["sumV"] + RY["sumV"], "pmin": pmin,
                  "pmax": pmax, "bridge": False,
                  "counts": RX["counts"] + RY["counts"]}
        neigh = (adj[X] | adj[Y]) - {X, Y}
        for Z in neigh:
            rows = 0
            for Wd in (X, Y):
                k = pair_key(Wd, Z)
                if k in PAIRS:
                    rows += PAIRS.pop(k)
            PAIRS[pair_key(T, Z)] = rows
        PAIRS.pop(pair_key(X, Y), None)
        adj[T] = set(neigh)
        for Z in neigh:
            adj[Z].discard(X)
            adj[Z].discard(Y)
            adj[Z].add(T)
        del adj[X], adj[Y]
        alive.discard(X)
        alive.discard(Y)
        alive.add(T)
        merges += 1
        for Z in neigh:
            try_push(heap, T, Z, tie)
    region_id = np.zeros((NF, NF), np.int32)
    region_cells = {}
    for rid in alive:
        idx = np.concatenate([patch_by_id[p]["idx"]
                              for p in REG[rid]["patches"]])
        region_cells[rid] = idx
        region_id.ravel()[idx] = rid
    comp_grades = {}
    for comp, pids in comp_patches.items():
        comp_grades[comp] = {patch_by_id[p]["grade"] for p in pids}
    multi_comps = {c for c, gs in comp_grades.items()
                   if len(gs) >= 2}
    gap_masks = {}
    for gid in np.unique(glab[gap24]):
        gap_masks[int(gid)] = np.where((glab == gid).ravel())[0]
    Gf0 = G1.ravel()

    def half_mode(idx):
        out = []
        for h in (0, 1):
            vals = HALF_G[h][idx]
            vals = vals[np.isin(vals, GREEN)]
            if len(vals) == 0:
                out.append(None)
            else:
                out.append(int(Counter(vals.tolist())
                               .most_common(1)[0][0]))
        return out

    def gate(counts, idx):
        tot = sum(counts.values())
        if tot == 0:
            return None, 0.0, [None, None]
        mode, mc = Counter(counts).most_common(1)[0]
        share = mc / tot
        hm = half_mode(idx)
        ok = share >= 0.60 and hm[0] == mode and hm[1] == mode
        return (mode if ok else None), share, hm

    def band_check(idx, counts):
        plur = Counter(counts).most_common(1)[0][0]
        ys, xs = idx // NF, idx % NF
        r0 = max(int(ys.min()) - 2, 0)
        r1 = min(int(ys.max()) + 3, NF)
        c0 = max(int(xs.min()) - 2, 0)
        c1 = min(int(xs.max()) + 3, NF)
        sub = np.zeros((r1 - r0, c1 - c0), bool)
        sub[ys - r0, xs - c0] = True
        Gsub = G1[r0:r1, c0:c1]
        glab_sub = glab[r0:r1, c0:c1]
        gap_sub = gap24[r0:r1, c0:c1]
        up = np.zeros_like(sub)
        up[1:, :] = sub[:-1, :]
        dn = np.zeros_like(sub)
        dn[:-1, :] = sub[1:, :]
        lf = np.zeros_like(sub)
        lf[:, 1:] = sub[:, :-1]
        rt = np.zeros_like(sub)
        rt[:, :-1] = sub[:, 1:]
        side = {"N": sub & ~up, "S": sub & ~dn,
                "W": sub & ~lf, "E": sub & ~rt}
        preserved = []
        for g in [g for g in counts if g != plur]:
            gm = sub & (Gsub == g)
            lb, nb = ndimage.label(gm, structure=CROSS)
            for j in range(1, nb + 1):
                cm = lb == j
                cyy, cxx = np.where(cm)
                cidx = (cyy + r0) * NF + (cxx + c0)
                hh = cyy.max() - cyy.min() + 1
                ww = cxx.max() - cxx.min() + 1
                band_like = min(hh, ww) <= 4 and max(hh, ww) >= 12
                touch = {s for s, sm in side.items() if (cm & sm).any()}
                crosses = ({"N", "S"} <= touch
                           or {"E", "W"} <= touch)
                adj_gaps = set(np.unique(
                    glab_sub[ndimage.binary_dilation(
                        cm, structure=CROSS) & gap_sub]).tolist()) - {0}
                gap_edge = len(adj_gaps) >= 1 and len(touch) >= 1
                seal = False
                for gid in adj_gaps:
                    gidx = gap_masks[int(gid)]
                    f_now = float(np.isin(Gf0[gidx], GREEN).mean())
                    if f_now >= 0.5:
                        continue
                    gv = Gf0[gidx].copy()
                    pos = np.searchsorted(gidx, cidx)
                    hit = (pos < len(gidx))
                    hit[hit] &= (gidx[pos[hit]] == cidx[hit])
                    gv[pos[hit]] = plur
                    if float(np.isin(gv, GREEN).mean()) >= 0.5:
                        seal = True
                if (band_like and (crosses or len(adj_gaps) >= 2
                                   or gap_edge)) or seal:
                    preserved.append(cidx)
        if preserved:
            return np.concatenate(preserved)
        return np.array([], dtype=np.int64)

    G_out = G1.copy()
    Gf_out = G_out.ravel()
    n_pass = n_split = n_undecided = n_mode410 = 0
    painted_cells = 0
    for rid in sorted(alive):
        R = REG[rid]
        if R["comp"] not in multi_comps:
            continue
        idx = region_cells[rid]
        counts = {g: int((Gf0[idx] == g).sum()) for g in GREEN}
        counts = {g: n for g, n in counts.items() if n > 0}
        pres_idx = band_check(idx, counts)
        pres_set = set(pres_idx.tolist())
        pool = np.array([i for i in idx if i not in pres_set],
                        dtype=np.int64)
        pool_counts = {g: int((Gf0[pool] == g).sum()) for g in GREEN}
        pool_counts = {g: n for g, n in pool_counts.items() if n > 0}
        mode, share, hm = gate(pool_counts, pool)
        if mode is not None and mode == 410:
            n_mode410 += 1
        elif mode is not None:
            Gf_out[pool] = mode
            painted_cells += int(len(pool))
            n_pass += 1
        else:
            split_done = False
            if len(pool) >= 20:
                py, px = pool // NF, pool % NF
                for coords in (py, px):
                    med = np.median(coords)
                    sa, sb = pool[coords <= med], pool[coords > med]
                    if len(sa) < 10 or len(sb) < 10:
                        continue
                    ca = {g: int((Gf0[sa] == g).sum()) for g in GREEN}
                    cb = {g: int((Gf0[sb] == g).sum()) for g in GREEN}
                    ca = {g: n for g, n in ca.items() if n > 0}
                    cb = {g: n for g, n in cb.items() if n > 0}
                    ma, sha, hma = gate(ca, sa)
                    mb, shb, hmb = gate(cb, sb)
                    if ma and mb and ma != mb and ma != 410 \
                            and mb != 410:
                        Gf_out[sa] = ma
                        Gf_out[sb] = mb
                        painted_cells += int(len(sa) + len(sb))
                        n_split += 1
                        split_done = True
                        break
            if not split_done:
                n_undecided += 1
    lg("阶段C 众数：整片", n_pass, "拆片", n_split,
       "未定", n_undecided, "众数410单列", n_mode410,
       "落判格", painted_cells)
    return G_out


def _stage_D(G2, RESERVED, gap24, bed, CLIFF, lg, suff=None):
    """full_pipeline stage_D 同码。

    v6.64 478 白门守关（GPT ledger-review，Lijian 2026-12-10「都做」）：
    同化准备把任一格改判为 405（code 5）时，该格所在分量须全格有
    白门完整证据 suff=(PPp>=100)&(COVf>=0.60)（判级链 :511 同口径）；
    缺证据者保留原级（不改判、不改待勘）。分量级守关，不逐格拆分。
    口径差披露：GPT 文本写“待勘变 405”，实测 478 格是 6→5（406→405）；
    本规则按一般形式落（任一类→405 皆须白门证据），“待勘”只是其一
    子情形。88 格同化草坪单列，不进本补丁。
    返回 (G, stats)，stats 含 whitegate_kept_cells／whitegate_kept_comps。
    suff 为 None 时（旧调用／对照）守关跳过并记日志告警，不静默放行。
    """
    VEG = (5, 6, 8, 10)
    PART = (0, 1, 5, 6, 8, 9, 10)
    cliff_veg = CLIFF & np.isin(G2, VEG)
    FROZEN = RESERVED | gap24 | bed | cliff_veg
    if suff is None:
        lg("阶段D 靠色白门守关：⚠ 未传 suff，守关跳过"
           "（旧调用／对照渲染）")

    def comp_labels(G):
        cid = np.zeros(G.shape, np.int32)
        info = []
        nxt = 0
        for cls in PART:
            lb, nb = ndimage.label(G == cls, structure=CROSS)
            for j in range(1, nb + 1):
                nxt += 1
                m = lb == j
                cid[m] = nxt
                info.append((nxt, cls, int(m.sum())))
        return cid, info

    G = G2.copy()
    events = 0
    cells = 0
    _wg_cells = 0
    _wg_comps = 0
    _wg_seen = set()
    # 补丁3 条目4：已判 406/408/410 小分量不得仅凭颜色被邻居
    # 多数改判 open_other/lawn401（证据守卫；开关关）。
    import os as _os_gg
    _gg_on = _os_gg.environ.get(
        "ORIMAP_STAGE_D_GREEN_GUARD", "1").strip().lower() \
        not in ("0", "false", "off", "no")
    _gg_cells = 0
    _gg_comps = 0
    _gg_seen = set()
    # fix5 QE 绿簇推断（Lijian：有限数据推未知区域）：守卫只保护「成簇」的绿——
    # 分量周围 (2R+1)² 窗内、分量以外的绿格占比 ≥ 阈值（判断值，格数口径，
    # ORIMAP_STAGE_D_CLUSTER_MIN 可调）；孤立小分量不再无差别保留，
    # 按邻接语境多数身份归并（走原靠色路径），逐分量留溯源记录。
    _gc_R = 3
    _gc_W2 = float((2 * _gc_R + 1) ** 2)
    try:
        _gc_min = float(os.environ.get("ORIMAP_STAGE_D_CLUSTER_MIN", "0.12"))
    except ValueError:
        _gc_min = 0.12
    _gc_kept = {"comps": 0, "cells": 0}
    _gc_merged = {"comps": 0, "cells": 0}
    _gc_merged_seen = set()
    _gc_trace = []
    cidx = {c: k for k, c in enumerate(CODELIST)}
    for it in range(200):
        cid, info = comp_labels(G)
        ncomp = len(info)
        sizes = np.zeros(ncomp + 1, int)
        cclass = np.zeros(ncomp + 1, int)
        for i, cls, n in info:
            sizes[i] = n
            cclass[i] = cls
        frozen_in = np.bincount(
            cid.ravel(), weights=FROZEN.ravel().astype(float),
            minlength=ncomp + 1)
        if _gg_on:
            _isg = np.isin(G, GREEN).astype(np.float32)
            _dens = ndimage.uniform_filter(
                _isg, size=2 * _gc_R + 1, mode="constant")
            _dm = np.bincount(cid.ravel(), weights=_dens.ravel(),
                              minlength=ncomp + 1) / np.maximum(sizes, 1)
            _dens_ex = np.maximum(0.0, _dm * _gc_W2 - sizes) / _gc_W2
            _uu, _fi = np.unique(cid.ravel(), return_index=True)
            _first = np.zeros(ncomp + 1, np.int64)
            _first[_uu] = _fi
        srcs, dsts = [], []
        for (Aa, Bb) in ((cid[:, :-1], cid[:, 1:]),
                         (cid[:-1, :], cid[1:, :])):
            m = (Aa > 0) & (Bb > 0) & (Aa != Bb)
            srcs.append(Aa[m])
            dsts.append(Bb[m])
            srcs.append(Bb[m])
            dsts.append(Aa[m])
        src = np.concatenate(srcs)
        dst = np.concatenate(dsts)
        key = src.astype(np.int64) * (ncomp + 1) + dst
        uk, uc = np.unique(key, return_counts=True)
        usrc = (uk // (ncomp + 1)).astype(int)
        udst = (uk % (ncomp + 1)).astype(int)
        edge_cnt = np.zeros((ncomp + 1, len(CODELIST)), int)
        np.add.at(edge_cnt,
                  (usrc, [cidx[int(cclass[d])] for d in udst]), uc)
        maxadj = {}
        frozen_adj = set()
        for s, d, cn_ in zip(usrc.tolist(), udst.tolist(),
                             uc.tolist()):
            kk = (s, int(cclass[d]))
            if sizes[d] > maxadj.get(kk, 0):
                maxadj[kk] = int(sizes[d])
            if frozen_in[d] > 0:
                frozen_adj.add(kk)
        change = {}
        for i, cls, n in info:
            if n > 25 or frozen_in[i] > 0:
                continue
            row = edge_cnt[i].copy()
            row[cidx[cls]] = 0
            row[cidx[-1]] = 0
            tot = int(row.sum())
            if tot == 0:
                continue
            k = int(np.argmax(row))
            if row[k] * 2 < tot:
                continue
            tgt = CODELIST[k]
            if maxadj.get((i, int(tgt)), 0) <= 25 \
                    and (i, int(tgt)) not in frozen_adj:
                continue
            # v6.64 478 白门守关：目标 405 须分量全格 suff，
            # 否则保留原级（计入 whitegate_kept，不改判）。
            if tgt == 5 and suff is not None:
                if not bool(suff[cid == i].all()):
                    # 台账按分量去重（v6.65：旧法逐轮重计，
                    # 47,824 格膨胀数，真实约 1.5k 格）。
                    _k = int(np.flatnonzero(
                        (cid == i).ravel())[0])
                    if _k not in _wg_seen:
                        _wg_seen.add(_k)
                        _wg_cells += int(n)
                        _wg_comps += 1
                    continue
            if _gg_on and int(cls) in (6, 8, 10) \
                    and tgt in (0, 1):
                _k = int(_first[i])
                _d = float(_dens_ex[i])
                if _d >= _gc_min:
                    if _k not in _gg_seen:
                        _gg_seen.add(_k)
                        _gg_cells += int(n)
                        _gg_comps += 1
                        _gc_kept["comps"] += 1
                        _gc_kept["cells"] += int(n)
                        if len(_gc_trace) < 300:
                            _gc_trace.append(
                                {"first_cell": _k, "class": int(cls),
                                 "cells": int(n), "cluster_density":
                                 round(_d, 3), "decision": "kept_clustered"})
                    continue
                if _k not in _gc_merged_seen:
                    _gc_merged_seen.add(_k)
                    _gc_merged["comps"] += 1
                    _gc_merged["cells"] += int(n)
                    if len(_gc_trace) < 300:
                        _gc_trace.append(
                            {"first_cell": _k, "class": int(cls),
                             "cells": int(n), "cluster_density":
                             round(_d, 3),
                             "decision": "merged_by_context_majority",
                             "to": CNAME.get(int(tgt))})
            change[i] = tgt
        if not change:
            break
        for i, tgt in change.items():
            G[cid == i] = tgt
            events += 1
            cells += int(sizes[i])
    lg("阶段D 靠色：", events, "个分量 /", cells, "m²")
    lg("阶段D 靠色白门保留：", _wg_cells, "格 /", _wg_comps, "分量")
    lg("阶段D 绿级守卫保留（不靠色改判 open/lawn）：",
       _gg_cells, "格 /", _gg_comps, "分量")
    return G, {"whitegate_kept_cells": int(_wg_cells),
               "whitegate_kept_comps": int(_wg_comps),
               "green_guard_kept_cells": int(_gg_cells),
               "green_guard_kept_comps": int(_gg_comps),
               "green_cluster_min_density": _gc_min,
               "green_cluster_kept": dict(_gc_kept),
               "green_isolated_merged": dict(_gc_merged),
               "green_guard_grid_shape": [int(G.shape[0]), int(G.shape[1])],
               "green_guard_trace": _gc_trace}
