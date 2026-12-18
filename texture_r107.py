# -*- coding: utf-8 -*-
"""r107 质地通道（r106 合并轮第二部分，Lijian 2026-11-21
批准立项）：r105 五法实验的实证结论——我方与成图的最大
差距不在形状/参数/颜色，而在**质地类别缺失**：成图用
402 点屏＋浅绿质地表达的大片开阔林地（fin「406 桶」
REST 13.0/WEST 16.0/NBAND 9.7，其中点屏 10.3/10.0/5.0），
我方各版只有 0.5–1.3。本模块在全部终局工序之后、落图
之前由 orienteering_map.main 调用（默认开，环境变量
ORIMAP_TEX402 / ORIMAP_TEXMOSAIC / ORIMAP_BEDRESTORE /
ORIMAP_SPECK =0 可分别关停作 A/B）：

1. **402 点屏场**（仅 sprint 场地）：成片开阔林地按真实
   树位证据成屏——证据＝CoV 公共树清单＋冠层记录＋OSM
   树点（30 m 支撑域）×冠层密度场（散树带 0.05–0.55）×
   低带灌木证据（S27<0.20，地面干净）；分量 ≥900 m²
   （M3 的 402 最小面口径）才成场。点阵为规范量级
   （点 Ø0.5 mm、距 4.5 m 地面≈1.1 mm，成图描摹实测
   NN 3.7–5.4 m 中位带），不用 hatch 叠印（r105 教训）。
   让位口径（按成图读法）：场内 veg_slow/veg_walk 实填
   面撤实填、回落 401 底＋点屏（v6.28 公园草坪冠层降级
   的成片版）；forest 白底面保留白底＋点屏（开阔林地）；
   park/open 底不变只叠点。守 v6.40 撒点废止令本旨：
   无树位证据处不产生点屏。**转换 v2（迭代二）**：场外
   的密冠层 406/408 面（D27≥0.55 ∧ 低带均值 M27<0.55，
   门值由成图对读实测分布定）降浅绿＋面内布点——成图
   对密冠层压干净地面的读法即浅绿斑块＋树点；M27≥0.55
   的真灌木地面一律保留原级（证据本体不动）。
2. **花园镶嵌质地**：garden 大面（≥900 m²）不再整片
   橄榄实填——按冠层密度场（D27≥0.35）在面内分出
   ≥150 m² 的浅绿（406）种植块，其余留橄榄；域外形与
   总域不变（带/床连续性不回退，r100/r103 成果优先）。
3. **床补画**（QE 锚帧限定，L4 式定点补画）：台账
   D6 旧判「不落图」被 2026-11-21 点名推翻——花坛本就
   要落图。以 trace v2 实测床区矢量为位置参照逐片审计
   （覆盖率 ≥50% 视为已有），缺失者按床形补：浅紫底床
   走 bed_lav 类、橙底床走 flowerbed 类。【2026-11-25
   合规批 V-A3】画法改判：床一律以 ISSprOM 520 橄榄
   落图（绘制端 orienteering_map 已改），紫格（709 赛
   事符号）退出常设底图——本节只恢复几何，类名沿革
   保留（bed_lav/flowerbed 均为 520 绘制）。
4. **小色斑清理**（终局）：孤立小面积（<40 m²，与 r94
   收官撤碎门同值——本轮口径以本条为准）异色斑，被单
   一他类环绕 ≥90% 者并入环绕类（只改色不改形）。只
   动植被/地面类；带/簇身份域 ≥50% 豁免；含探针点的
   面与裁决盘周边一律保护；人工/特殊地物永不入选。

共同守门：含任一探针点的面整面豁免一切手术（探针栈
逐字保全）；新面/点一律减身份域、裁决盘、铺装/水面/
建筑与路径走廊。
"""
import os

import numpy as np
from scipy import ndimage
from scipy.spatial import cKDTree
from shapely.geometry import Point, Polygon
from shapely.ops import unary_union
from rasterio.features import rasterize, shapes
from rasterio.transform import Affine

import veg_exp_r105 as _vx

_parts = _vx._parts

PROBE_POINTS = [(-73.0, 48.0), (-246.0, 46.0), (-263.0, -85.0),
                (-149.0, -145.0), (-58.0, -201.0), (-55.0, 55.0),
                (-57.0, 152.0), (163.0, 101.0), (62.0, 88.0),
                (45.0, 55.0), (35.0, 115.0)]
QE_LAT, QE_LON = 49.24211, -123.11240

DOT_SPACING = 3.0        # m（2026-11-25 合规批 V-B1 回条文值：
                         # ISSprOM 402 点距 0.75 mm CC @1:4000
                         # ＝3.0 m；旧 4.5 为成图实测口径，已废）
DOT_MIN_FIELD = 100.0    # m²（2026-11-25 合规批 V-B2 回条文值：
                         # ISSprOM 402 最小面积 6.25 mm²＝100 m²；
                         # r113 的 300 为成图签名口径，与符号资格
                         # 脱钩后废止；env 仍可回退作 A/B）
DOT_MIN_PART = 100.0     # m²（切割后场片下限，同上：低于条文最
                         # 小面积的场片不独立成 402）
import os as _os_r113
DOT_MIN_FIELD = float(_os_r113.environ.get("ORIMAP_R113_FIELD",
                                           DOT_MIN_FIELD))
DOT_MIN_PART = float(_os_r113.environ.get("ORIMAP_R113_PART",
                                          DOT_MIN_PART))
SPECK_MAX = 40.0         # m²（与 r94 收官门同值，本轮为准）

# trace v2 实测床区（帧坐标 m；fill 为成图实测底色 RGB）
# BEDS（r121 重提）：四处床多边形由 labels_v3 class 16 簇
# 在 r116 配准帧下重提（extract_beds.py）；旧表为 r116 前
# 旧配准帧描摹，四处位置全错（bed1 偏 ~45 m、bed2 偏 ~59 m，
# 与成图紫网簇零重叠）、填色亦错（仅 bed1 为淡紫），已废止。
# 新表面积 3328 m² ≈ 簇像素 3196 m²。仅 QE 帧生效（见 restore_beds）。
BEDS = [
    {'fill': [244, 208, 245], 'area': 1794.8, 'centroid': [-179.7, 103.1],
     'coords': [[-171.0, 77.2], [-179.0, 79.8], [-191.0, 78.2], [-206.2, 110.5], [-198.5, 118.8], [-170.0, 131.8], [-155.8, 103.5], [-163.2, 83.5], [-171.0, 77.2]]},
    {'fill': [244, 208, 245], 'area': 1018.7, 'centroid': [-192.9, -14.1],
     'coords': [[-194.0, -40.8], [-200.0, -34.2], [-208.5, -33.8], [-217.5, -28.8], [-219.2, -22.0], [-217.8, -16.5], [-211.5, -15.2], [-208.2, -10.0], [-211.8, -2.0], [-208.5, 2.2], [-204.0, 0.8], [-195.8, 6.0], [-192.0, 18.2], [-187.5, 21.2], [-186.8, 14.5], [-179.5, 13.8], [-177.0, 7.8], [-161.5, 3.8], [-153.0, 6.8], [-148.2, 3.0], [-153.5, -0.8], [-167.5, -0.8], [-174.0, 5.8], [-181.5, 5.8], [-187.0, 10.8], [-192.5, 9.2], [-196.2, -3.5], [-211.2, -18.5], [-210.2, -23.5], [-205.5, -25.8], [-190.5, -16.8], [-180.8, -18.5], [-181.2, -23.5], [-177.8, -26.0], [-184.8, -31.0], [-184.2, -37.5], [-194.0, -40.8]]},
    {'fill': [244, 208, 245], 'area': 291.2, 'centroid': [35.4, 31.3],
     'coords': [[19.0, 12.8], [20.8, 23.5], [28.5, 24.2], [33.8, 29.0], [34.2, 44.5], [39.5, 47.2], [46.2, 40.5], [41.8, 34.0], [44.8, 26.0], [24.0, 18.8], [19.0, 12.8]]},
    {'fill': [244, 208, 245], 'area': 223.5, 'centroid': [-36.1, 4.8],
     'coords': [[-27.5, -6.2], [-43.2, 1.5], [-45.0, 18.2], [-40.2, 17.5], [-38.5, 10.2], [-25.2, 3.5], [-27.5, -6.2]]},
]

_VEG = ("forest", "veg_slow", "veg_walk", "veg_fight",
        "under_slow", "under_fight")


def _probe_hit(p):
    for x, y in PROBE_POINTS:
        try:
            if p.contains(Point(x, y)):
                return True
        except Exception:
            continue
    return False


def _fields(grid):
    """(D1, S1, mean_of)：1 m EN 格上的冠层密度（27 m 窗）
    与低带灌木占比（27 格窗），口径同 veg_exp._face_means_ds；
    mean_of(p_xy, arr) 为逐面场均值采样器。"""
    _d, _s, _m = _vx._face_means_ds([], grid)
    return _d, _s, _m


def _en_transform(grid):
    gh = grid.g_half
    return Affine(1.0, 0.0, -gh, 0.0, -1.0, gh), int(round(2 * gh))


# ---------------- 1. 402 点屏场 ----------------

def dot_screen(areas, canopy, points, grid, ident_u, protect_u,
               blockers_u, path_u, contour_pack, cov_xy,
               park_body_u=None, park_nbr_u=None,
               golf_u=None, belt_u=None, clu_u=None,
               member_u=None, turf_lock_u=None):
    stats = {"fields": 0, "field_area": 0.0, "converted": 0,
             "conv_area": 0.0, "dots": 0}

    # 草坪硬锁（r121）：锁内（地面层判定的 turf）不得
    # 整面转点屏/改色；v3/v4b 面内分出未逐块守卫（见
    # 下终点按点过滤兜底）。
    def _turf_locked(p):
        try:
            return (turf_lock_u is not None
                    and not turf_lock_u.is_empty
                    and p is not None and not p.is_empty
                    and p.intersection(turf_lock_u).area
                    >= 0.5 * p.area)
        except Exception:
            return False

    # 草坪硬锁·先溶已撤（r121 修正二）：先溶用「与已退
    # 地面几何重叠 ≥50%」二次审判 park_open_ground 已判
    # 过的面，误溶草地基质里的真灌木斑块（NE 4 面 406
    # 被溶，门数 NE 0.401→0.460）——OSM 草地是粗基质，
    # 斑块仍是 406。锁的面级执法只在 park_open_ground
    # 内（旁路），质地侧只滤点（下），不再溶面。
    if grid is None:
        print("  [r107 点屏] 无低带格，跳过（证据缺失不臆造）")
        return areas, canopy, points, stats
    D1, S1, mean_of = _fields(grid)
    tr, W = _en_transform(grid)

    # 舞台：可成屏地面（park/open/forest/406/408 面并集）
    stage_ps = []
    for lst in (areas, canopy):
        for k, p in lst:
            if k in ("park", "open", "forest", "veg_slow",
                     "veg_walk") and p is not None \
                    and not p.is_empty:
                stage_ps.append(p)
    if not stage_ps:
        return areas, canopy, points, stats
    stage = unary_union(stage_ps)
    try:
        sm = rasterize([(grid.poly_to_en(stage), 1)],
                       out_shape=(W, W), transform=tr, fill=0) > 0
    except Exception:
        return areas, canopy, points, stats

    # 语境门（r109 定版，organize 主体留存）：402 点
    # 屏是公园场地表达、帧外住宅/街道语境不应成场
    # （r108 实测多余点屏 ~15k m² 帧外）。r108 两版
    # 基质实证失败（最大 park 片锚点——organize 后
    # park 面已碎片化、最大片落在公园外；帧心播种＋
    # 20 m 桥接洪泛——跨街漏进邻园且不铺满林坡）。
    # r109 正解：organize 在源面未切时留存主体公园
    # 边界（org_meta park_body：源 park 面并集含帧心
    # 的连通分量），本门以主体＋8 m 容差裁舞台掩膜；
    # 帧外住宅区不在主体内、不得撒点（住宅冻结域本
    # 身不碰、只关点屏）。无主体（源数据无 park 面）
    # 时不设门并明示。ORIMAP_R109_PARKGATE=0 关门
    # （A/B 复现用）。r110 分层：邻园并入准入语境、
    # 高尔夫另立草坪规则（见下两段）。
    # 语境分层（r110，残差⑪定版）：主体之外分三层
    # ——邻园（主体之外的公园分量）同属公园性绿地，
    # 与主体同等待遇（可成场、由 D/S 证据门按其自
    # 身绿地性质判）；住宅/街道语境仍禁（不在任一
    # 公园性语境内即不成场，住宅冻结域本身不碰）。
    _ctx_ps = [u for u in (park_body_u, park_nbr_u)
               if u is not None and not u.is_empty]
    if _ctx_ps and os.environ.get(
            "ORIMAP_R109_PARKGATE", "1") != "0":
        try:
            _bm = rasterize(
                [(grid.poly_to_en(
                    unary_union(_ctx_ps).buffer(8.0)), 1)],
                out_shape=(W, W), transform=tr,
                fill=0) > 0
            _before = int(sm.sum())
            sm &= _bm
            print(f"  [r109 点屏] 公园语境门：舞台 "
                  f"{_before} → {int(sm.sum())} 格"
                  f"（主体 "
                  f"{park_body_u.area if park_body_u is not None else 0:.0f}"
                  f" m²＋邻园 "
                  f"{park_nbr_u.area if park_nbr_u is not None else 0:.0f}"
                  f" m²，＋8 m 容差，住宅/街道语境"
                  f"不成场）")
        except Exception:
            print("  [r109 点屏] 主体语境门栅格化失败，"
                  "不设门")
    elif not _ctx_ps:
        print("  [r109 点屏] 无主体公园边界（源数据无"
              " park 面），语境门不设——如实记录")

    # 高尔夫语境（r110）：球场是精养草坪用地，其自
    # 身性质是球道/果岭草坪——402 点屏是疏林开阔地
    # 表达、不适用于草坪本体（成图球场内读开阔地＋
    # 单株树，树点由 points 层自有表达、不受本门影
    # 响）；球场内的林地角（林分/冠层面）按林地性
    # 质仍可成场。ORIMAP_R110_GOLFGATE=0 关门。
    if golf_u is not None and not golf_u.is_empty \
            and os.environ.get(
                "ORIMAP_R110_GOLFGATE", "1") != "0":
        try:
            _gm = rasterize(
                [(grid.poly_to_en(golf_u), 1)],
                out_shape=(W, W), transform=tr,
                fill=0) > 0
            if _gm.any():
                _wood_ps = [p for _lst in (areas, canopy)
                            for k, p in _lst
                            if k in ("forest", "veg_slow",
                                     "veg_walk", "veg_fight",
                                     "under_slow",
                                     "under_fight")
                            and p is not None
                            and not p.is_empty]
                _wm = np.zeros_like(_gm)
                if _wood_ps:
                    _wm = rasterize(
                        [(grid.poly_to_en(
                            unary_union(_wood_ps)), 1)],
                        out_shape=(W, W), transform=tr,
                        fill=0) > 0
                _before = int(sm.sum())
                sm &= (~_gm | _wm)
                print(f"  [r110 点屏] 高尔夫语境：球场"
                      f"内草坪不成场（林地角保留），"
                      f"舞台 {_before} → "
                      f"{int(sm.sum())} 格")
        except Exception:
            print("  [r110 点屏] 高尔夫语境门栅格化"
                  "失败，不设门")

    # S9 密灌排除曾试（9 m 窗 S≥0.30 不成场）：采石
    # 场崖下带 410→scr 1,225 m² 虽消，西坡点屏缺失
    # 827→2,727 m² 反涨（S9 在西坡林缘碎场）——净
    # 负，r108 定版不采用，采石场带记残差（崖下带
    # 宽度＋场覆盖，归崖下通道域）。

    # 树位支撑：CoV 树位＋冠层记录质心＋OSM 树点，30 m 域
    tree_xy = list(cov_xy or [])
    for k, p in canopy:
        if p is not None and not p.is_empty:
            c = p.centroid
            tree_xy.append((c.x, c.y))
    for x, y, k in (points or []):
        if k in ("tree", "tree_dot"):
            tree_xy.append((x, y))
    if not tree_xy:
        print("  [r107 点屏] 无树位证据，跳过（守撒点废止令）")
        return areas, canopy, points, stats
    tp = np.zeros((W, W), dtype=bool)
    gh = grid.g_half
    for x, y in tree_xy:
        try:
            # r113 修复：poly_to_en 对 Point 返回空 MultiPolygon
            # （_polygonal_parts 只收多边形），旧代码 .x 抛错被
            # except 吞掉——tp 恒空、树位支撑自 r107 起从未生效，
            # support 实际只剩 D1≥0.12 一支。改用 to_en 直转。
            cx, cy = grid.to_en(x, y)
        except Exception:
            continue
        j = int(cx + gh)
        i = int(gh - cy)
        if 0 <= i < W and 0 <= j < W:
            tp[i, j] = True
    dist = ndimage.distance_transform_edt(~tp)
    # r113 A/B：tp 复活后 OR 支使 support 只扩不缩（场 26,278→
    # 36,752 m²、dots→401 像素差 +4,811）——support 的语义是
    # 「树位证据支撑」，应为 AND（近树 ∧ 有冠层）：场只在真
    # 树簇附近成形。ORIMAP_R113_SUPPORT=or 回 r113 首版。
    if os.environ.get("ORIMAP_R113_SUPPORT", "and") == "or":
        support = (dist <= 30.0) | (D1 >= 0.12)
    else:
        support = (dist <= 30.0) & (D1 >= 0.12)
    # r113 诊断：树簇密度场（31 m 窗内树位数）落盘供离线标定
    _TD31 = ndimage.uniform_filter(tp.astype(float), size=31,
                                   mode="nearest") * 31.0 * 31.0
    if os.environ.get("ORIMAP_R113_DIAG"):
        np.savez_compressed(
            os.environ["ORIMAP_R113_DIAG"], tp=tp, TD31=_TD31,
            D1=D1, S1=S1)
        print("  [r113 点屏] 诊断场已落盘（tp/TD31/D1/S1）")

    # r108 门重标定（逐块误差台账＋证据采样实测分离：
    # fin 点屏区 D 中位 0.588／S 0.10；我方多余点屏
    # （草坪／场馆边／帧缘）D 0.25–0.35／S 0.01–0.05。
    # 旧门 D 下限 0.05 放草坪、上限 0.55 挡真林地、
    # S 无下限放无灌草坪）→ D∈[0.30,0.85) ∧
    # S∈[0.035,0.30)。ORIMAP_R108_DOTGATE=0 回旧门。
    if os.environ.get("ORIMAP_R108_DOTGATE", "1") != "0":
        mask = sm & (D1 >= 0.30) & (D1 < 0.85) \
            & (S1 >= 0.035) & (S1 < 0.30) & support
    else:
        mask = sm & (D1 >= 0.05) & (D1 < 0.55) \
            & (S1 < 0.20) & support
    # M 场（r111 F3，B-09 质地诊断）：像元级实测——
    # D/S 全局无分离（fin 点屏 vs fin 408 中位几乎
    # 重合），但林内局部 M（band_c3 的 27 m 均值，
    # 林下连续度）有分离：西林 fin 408 像元 M 中位
    # 0.52 vs 同区 fin 点屏 0.17；东坡点屏 0.15。
    # 3 m 冠块粒度同轮实测无分离（全帧冠层 3 m 格
    # 连成一片），不采用。M 的作用域经 r111 首渲标
    # 定修正：掩膜级 M 门（场整体不成形）殃及 fin
    # 406/408 块的场覆盖（缺失 +1,292 主因）——定
    # 版作用域在手术/布点级：M 高的 408 宿主面整
    # 面保护（见 _mhigh_u），场本身照常成形。掩膜
    # 级门保留 env（默认关）备查。
    _M1 = None
    _mthr = float(os.environ.get(
        "ORIMAP_R111_MTHR", "0.34"))
    if os.environ.get("ORIMAP_R111_MGATE", "0") != "0" \
            or os.environ.get(
                "ORIMAP_R111_F3S", "1") != "0":
        try:
            _M3 = ndimage.uniform_filter(
                np.clip(np.asarray(
                    grid.band_c3, dtype=float), 0, 1.5),
                size=27, mode="nearest")
            _ee = -gh + (np.arange(W) + 0.5)
            _nn = gh - (np.arange(W) + 0.5)
            _ci = np.clip((_ee + grid.d_half)
                          / grid.d_step - 0.5,
                          0, _M3.shape[1] - 1)
            _ri = np.clip((grid.d_half - _nn)
                          / grid.d_step - 0.5,
                          0, _M3.shape[0] - 1)
            _R, _C = np.meshgrid(_ri, _ci,
                                 indexing="ij")
            _M1 = ndimage.map_coordinates(
                _M3, [_R, _C], order=1, mode="nearest")
        except Exception as _me:
            print(f"  [r111 点屏] M 场计算失败"
                  f"（{_me}），F3 不设门")
            _M1 = None
    if _M1 is not None and os.environ.get(
            "ORIMAP_R111_MGATE", "0") != "0":
        _mb = int(mask.sum())
        mask &= _M1 < _mthr
        print(f"  [r111 点屏] M 掩膜门 <{_mthr}：场 "
              f"{_mb} → {int(mask.sum())} 格"
              f"（非定版作用域，env 备查）")
    # 稀疏点屏支（r111 F6，B-09）：fin 有一族点屏
    # 块冠层稀疏（块均 D 0.17–0.26、S 0.06–0.09，
    # 主门 D≥0.30 够不着，如 #277/#326），但其签
    # 名与 r108 标定的草坪假场（D 0.25–0.35／S
    # 0.01–0.05、无近树）不同：S 有灌木底且 20 m
    # 内有真树位。副门：D∈[0.15,0.30) ∧ S∈[0.06,
    # 0.30) ∧ 树位距 ≤20 m（严于主门 30 m 支撑）。
    if os.environ.get("ORIMAP_R111_SPARSE", "1") != "0":
        _sp = sm & (D1 >= 0.15) & (D1 < 0.30) \
            & (S1 >= 0.06) & (S1 < 0.30) \
            & (dist <= 20.0)
        if _sp.any():
            print(f"  [r111 点屏] 稀疏支副门："
                  f"＋{int(_sp.sum())} 格候选"
                  f"（F6，成场后按分量门过滤）")
            mask |= _sp
    mask = ndimage.binary_closing(mask, structure=np.ones((3, 3)))
    mask = _vx._fill_small_holes(mask, 400)
    comp, n = ndimage.label(mask, structure=np.ones((3, 3)))
    if n == 0:
        print("  [r107 点屏] 无达标分量")
        return areas, canopy, points, stats
    sizes = ndimage.sum(mask, comp, range(1, n + 1))
    keep_ids = [i + 1 for i in range(n) if sizes[i] >= DOT_MIN_FIELD]
    if not keep_ids:
        print("  [r107 点屏] 无达标分量")
        return areas, canopy, points, stats
    fmask = np.isin(comp, keep_ids)

    # 分量 → xy 多边形（轻平滑），再减身份/保护/阻挡/路径
    cut_u = None
    cuts = [u for u in (ident_u, protect_u, blockers_u)
            if u is not None and not u.is_empty]
    if path_u is not None and not path_u.is_empty:
        cuts.append(path_u.buffer(1.5))
    # 花园/花坛面不入点屏场（自有质地/格网通道）
    gd = [p for k, p in areas
          if k in ("garden", "flowerbed", "bed_lav")
          and p is not None and not p.is_empty]
    if gd:
        cuts.append(unary_union(gd))
    if cuts:
        cut_u = unary_union(cuts)
    from generalisation import _smooth_one_poly
    field_polys = []
    code_img = fmask.astype(np.int16)
    for geom, _val in shapes(code_img, mask=code_img > 0,
                             transform=tr):
        from shapely.geometry import shape as _shape
        pe = _shape(geom)
        for part in _parts(pe):
            if part.area < DOT_MIN_FIELD * 0.6:
                continue
            sm2 = _smooth_one_poly(part, 1.2, 3.5,
                                   area_tol=0.12, rounds=2)
            if sm2 is None or sm2.is_empty:
                sm2 = part
            for q in _parts(sm2):
                pxy = grid.poly_to_xy(q)
                for r in _parts(pxy):
                    if not r.is_valid or r.is_empty:
                        continue
                    try:
                        if cut_u is not None:
                            r = r.difference(cut_u)
                    except Exception:
                        continue
                    for rr in _parts(r):
                        if rr.area >= DOT_MIN_PART:
                            field_polys.append(rr)
    if not field_polys:
        print("  [r107 点屏] 分量切割后无场片")
        return areas, canopy, points, stats
    stats["fields"] = len(field_polys)
    stats["field_area"] = float(sum(p.area for p in field_polys))

    # 转换 v2（r106 迭代二，成图对读实测定门）：密冠层压
    # 干净地面者，成图读作浅绿斑块＋树点而非 408 实填
    # （REST 实测：我方 408 区 D27 中位 0.87–1.00，fin
    # 在那里 45–57% 是 401＋浅绿/点）。406/408 面满足
    # D27≥0.55（密冠层）∧ M27<0.55（低带均值低于 408 决
    # 定带；fin 对读 401 区中位 0.30、410 区 1.05）∧ 与
    # park/open 地面交叠 ≥25%，且非探针/身份/裁决/崖下
    # 带面 → 408 降浅绿、面域登记布点（表达让位，等级
    # 证据本体不动：M27≥0.55 者一律保留原级）。
    conv_polys = []
    conv_ids = set()
    if os.environ.get("ORIMAP_TEXCONV", "1") != "0":
        M1 = ndimage.uniform_filter(
            np.clip(np.asarray(grid.band_c3, dtype=float),
                    0, 1.5), size=27, mode="nearest")
        if M1.shape != D1.shape:
            M1 = ndimage.zoom(
                M1, (D1.shape[0] / M1.shape[0],
                     D1.shape[1] / M1.shape[1]), order=1)
        bank_ps = [p for k, p in areas if k == "bank"
                   and p is not None and not p.is_empty]
        bank_u = unary_union(bank_ps).buffer(3.0) \
            if bank_ps else None

        def _convert(lst):
            out = []
            for k, p in lst:
                if k not in ("veg_slow", "veg_walk") \
                        or p is None or p.is_empty \
                        or p.area < 200.0 or _probe_hit(p):
                    out.append((k, p))
                    continue
                try:
                    if ident_u is not None \
                            and not ident_u.is_empty and \
                            p.intersection(ident_u).area \
                            > 0.10 * p.area:
                        out.append((k, p))
                        continue
                    if protect_u is not None \
                            and not protect_u.is_empty and \
                            p.intersection(protect_u).area \
                            > 0.02 * p.area:
                        out.append((k, p))
                        continue
                    if bank_u is not None \
                            and p.intersects(bank_u):
                        out.append((k, p))
                        continue
                    if p.intersection(stage).area \
                            < 0.25 * p.area:
                        out.append((k, p))
                        continue
                    dm = mean_of(p, D1)
                    mm = mean_of(p, M1)
                except Exception:
                    out.append((k, p))
                    continue
                if dm is not None and mm is not None \
                        and dm >= 0.55 and mm < 0.55:
                    conv_polys.append(p)
                    conv_ids.add(id(p))
                    stats["convfaces"] = \
                        stats.get("convfaces", 0) + 1
                    stats["convfaces_area"] = \
                        stats.get("convfaces_area", 0.0) \
                        + float(p.area)
                    out.append(("veg_slow", p))
                else:
                    out.append((k, p))
            return out

        areas = _convert(areas)
        canopy = _convert(canopy)
        if conv_polys:
            print(f"  [r107 转换] 密冠层干净地面 "
                  f"{stats['convfaces']} 面/"
                  f"{stats['convfaces_area']:.0f} m² → "
                  f"浅绿＋点屏（D27≥0.55 ∧ M27<0.55）")

        # 转换 v4（r111 F1，B-09/B-02 东坡型成场通
        # 道）：v2/v3 只收 406/408 面——餐厅东坡型
        # （D-V1：fin 点屏 1,990 m²、我方整面 410
        # 实填）的主机是 veg_fight：其 410 来自坡
        # 度/位置合成而非林下密灌本体，像元实测该
        # 区 M 中位 0.15、S 0.11（林下不连续、地面
        # 疏朗），制图员读作散树开阔地。本通道对
        # veg_fight 面加严门：M27<0.30 ∧
        # D27∈[0.30,0.90) → 转浅绿＋点屏（机制
        # 同 v2：整面转、面域登记布点；S 门经两渲
        # 实测不分离已弃，见 _convert4 内注）。护栏：身
        # 份域/保护域/陡岸同 v2；崖下下限域（下限
        # 域∪密灌 15 m 缓冲∪rim 复合体）覆盖
        # ≥50% 的面不转——崖下 410 是位置＋密灌双
        # 证据的本体表达、非表达层可让位者。
        if os.environ.get("ORIMAP_R111_F1", "1") != "0":
            # 身份护栏口径（r112 ⑯包络拆分）：v4/v4b
            # 的身份豁免只认「身份本体成员集」member_u
            # （带组员面∪床簇植被/床种成员面）——冻结
            # 身份域（组并集/簇域）是包络：包络内的非
            # 成员林分/地面面不再被豁免挡下，照常进
            # D/M 采样判读。member_u 缺失（旧统计）
            # 时回退 ident_u 全域口径。r107 边界本意
            # 不变：质地不压身份本体——豁免本体保留，
            # 只拆包络。
            _ident_g = member_u if member_u is not None \
                else ident_u
            _ctx4 = None
            try:
                _cps = [u for u in (
                    park_body_u, park_nbr_u)
                    if u is not None and not u.is_empty]
                if _cps:
                    _ctx4 = unary_union(_cps)
            except Exception:
                _ctx4 = None
            _floor_u = None
            try:
                import lidar_lowband as _lb4
                _fp, _si, _dp = \
                    _lb4.cliff_foot_floor_faces(grid)
                _fus = [p for p in (_fp or [])
                        if p is not None
                        and not p.is_empty]
                if _dp:
                    _fus.append(unary_union(
                        [p.buffer(15.0) for p in _dp
                         if p is not None
                         and not p.is_empty]))
                _cx = getattr(grid, "_cf_complex",
                              None)
                if _cx is not None \
                        and not _cx.is_empty:
                    _fus.append(_cx)
                if _fus:
                    _floor_u = unary_union(_fus)
            except Exception:
                _floor_u = None

            _diag112 = os.environ.get(
                "ORIMAP_R112_DIAG", "0") != "0"

            def _convert4(lst):
                out = []
                for k, p in lst:
                    if k != "veg_fight" \
                            or p is None or p.is_empty \
                            or p.area < 200.0 \
                            or _probe_hit(p):
                        out.append((k, p))
                        continue
                    try:
                        _fi = (p.intersection(_ident_g).area
                               / p.area) if (
                                _ident_g is not None
                                and not _ident_g.is_empty) \
                            else 0.0
                        _fp = (p.intersection(protect_u).area
                               / p.area) if (
                                protect_u is not None
                                and not protect_u.is_empty) \
                            else 0.0
                        _fb = bool(bank_u is not None
                                   and p.intersects(bank_u))
                        _ff = (p.intersection(_floor_u).area
                               / p.area) if (
                                _floor_u is not None) \
                            else 0.0
                        if _diag112:
                            _c4 = p.centroid
                            _fbe = (p.intersection(
                                belt_u).area / p.area) if (
                                belt_u is not None
                                and not belt_u.is_empty) \
                                else 0.0
                            _fcl = (p.intersection(
                                clu_u).area / p.area) if (
                                clu_u is not None
                                and not clu_u.is_empty) \
                                else 0.0
                            _fme = (p.intersection(
                                _ident_g).area / p.area) if (
                                _ident_g is not None
                                and not _ident_g.is_empty) \
                                else 0.0
                            print(f"  [r112v4] "
                                  f"({_c4.x:+.0f},{_c4.y:+.0f}) "
                                  f"{p.area:.0f} m² ident="
                                  f"{_fi:.2f} belt={_fbe:.2f}"
                                  f" clu={_fcl:.2f} mem="
                                  f"{_fme:.2f} protect="
                                  f"{_fp:.2f}"
                                  f" bank={int(_fb)} floor="
                                  f"{_ff:.2f}")
                        if _fi > 0.10:
                            stats["v4_g_ident"] = stats.get(
                                "v4_g_ident", 0) + 1
                            out.append((k, p))
                            continue
                        if _fp > 0.02:
                            stats["v4_g_protect"] = \
                                stats.get("v4_g_protect",
                                          0) + 1
                            out.append((k, p))
                            continue
                        if _fb:
                            stats["v4_g_bank"] = stats.get(
                                "v4_g_bank", 0) + 1
                            out.append((k, p))
                            continue
                        if _ff >= 0.5:
                            stats["v4_g_floor"] = stats.get(
                                "v4_g_floor", 0) + 1
                            out.append((k, p))
                            continue
                        # 语境门（不用 v2 的 stage 交
                        # 叠：stage 不含 veg_fight、宿
                        # 主面自身不在舞台内，≥25% 门
                        # 对 410 宿主几乎必挂——r111
                        # 首渲实证目标面全灭）：改查
                        # 公园语境（主体∪邻园，与场
                        # 语境门同口径）覆盖 ≥50%。
                        if _ctx4 is not None \
                                and p.intersection(
                                    _ctx4).area \
                                < 0.5 * p.area:
                            out.append((k, p))
                            continue
                        dm = mean_of(p, D1)
                        mm = mean_of(p, M1)
                    except Exception:
                        out.append((k, p))
                        continue
                    # 门标定（r111 两渲实测修正）：
                    # S27 面均不分离（fin 点屏块自
                    # 身块均 S27 0.22–0.32，与实填
                    # 块重叠）——弃 S 门；分离量是
                    # M（林下连续度）：点屏块 M 中
                    # 位 0.15 vs 西林实填 0.52。
                    stats["v4_seen"] = stats.get(
                        "v4_seen", 0) + 1
                    if dm is not None \
                            and mm is not None \
                            and 0.30 <= dm < 0.90 \
                            and mm < 0.30:
                        conv_polys.append(p)
                        conv_ids.add(id(p))
                        stats["conv4faces"] = \
                            stats.get("conv4faces", 0) \
                            + 1
                        stats["conv4_area"] = \
                            stats.get("conv4_area",
                                      0.0) \
                            + float(p.area)
                        out.append(("veg_slow", p))
                    else:
                        if dm is None or mm is None:
                            stats["v4_no_data"] = \
                                stats.get(
                                    "v4_no_data", 0) + 1
                        elif not (0.30 <= dm < 0.90):
                            stats["v4_no_d"] = \
                                stats.get(
                                    "v4_no_d", 0) + 1
                        else:
                            stats["v4_no_m"] = \
                                stats.get(
                                    "v4_no_m", 0) + 1
                        out.append((k, p))
                return out

            areas = _convert4(areas)
            canopy = _convert4(canopy)
            if stats.get("conv4faces"):
                print(f"  [r111 转换v4] 东坡型 410 面 "
                      f"{stats['conv4faces']} 面/"
                      f"{stats['conv4_area']:.0f} m² "
                      f"→ 浅绿＋点屏（M27<0.30 ∧ "
                      f"D27∈[0.30,0.90)，F1）")
            if stats.get("v4_seen"):
                print(f"  [r111 转换v4] 候选 "
                      f"{stats['v4_seen']} 面：D 门拒 "
                      f"{stats.get('v4_no_d', 0)}、M 门"
                      f"拒 {stats.get('v4_no_m', 0)}、"
                      f"无数据 "
                      f"{stats.get('v4_no_data', 0)}"
                      f"（整面门未过的走面内分出 v4b）")
            if any(stats.get(_gk) for _gk in (
                    "v4_g_ident", "v4_g_protect",
                    "v4_g_bank", "v4_g_floor")):
                print(f"  [r112 转换v4] 护栏拒：身份 "
                      f"{stats.get('v4_g_ident', 0)}、保护 "
                      f"{stats.get('v4_g_protect', 0)}、陡岸 "
                      f"{stats.get('v4_g_bank', 0)}、崖下 "
                      f"{stats.get('v4_g_floor', 0)}")

        # 转换 v3（面内细胞级，实测补刀）：整面 M 均值过门
        # 的 406/408 面，其内部 M27<0.40（fin 401 区中位
        # 0.30 一侧）∧ D27≥0.35 的连通域 ≥150 m² 者分出
        # 作浅绿＋点屏（机制同花园镶嵌的面内分出；余部保
        # 原级）。REST 实测：我方 408 面内 fin 401 区占
        # 45–57%、其 M 中位 0.30——整面门太粗，面内分出
        # 才对得上成图的斑块粒度。
        tr_en, W_en = _en_transform(grid)

        def _carve(lst):
            out = []
            for k, p in lst:
                if k not in ("veg_slow", "veg_walk") \
                        or p is None or p.is_empty \
                        or p.area < 400.0 or _probe_hit(p) \
                        or id(p) in conv_ids:
                    out.append((k, p))
                    continue
                try:
                    if ident_u is not None \
                            and not ident_u.is_empty and \
                            p.intersection(ident_u).area \
                            > 0.10 * p.area:
                        out.append((k, p))
                        continue
                    if protect_u is not None \
                            and not protect_u.is_empty and \
                            p.intersection(protect_u).area \
                            > 0.02 * p.area:
                        out.append((k, p))
                        continue
                    pe = grid.poly_to_en(p)
                    m = rasterize([(pe, 1)],
                                  out_shape=(W_en, W_en),
                                  transform=tr_en, fill=0)
                    sub = (m > 0) & (M1 < 0.40) & (D1 >= 0.35)
                    comp, n = ndimage.label(
                        sub, structure=np.ones((3, 3)))
                    parts_en = []
                    if n:
                        sizes = ndimage.sum(
                            sub, comp, range(1, n + 1))
                        for i in range(n):
                            if sizes[i] < 150.0:
                                continue
                            cm = (comp == i + 1).astype(
                                np.int16)
                            for geom, _v in shapes(
                                    cm, mask=cm > 0,
                                    transform=tr_en):
                                from shapely.geometry import \
                                    shape as _sh2
                                for part in _parts(_sh2(geom)):
                                    if part.area >= 150.0:
                                        parts_en.append(part)
                    if not parts_en:
                        out.append((k, p))
                        continue
                    parts_xy = []
                    for part in parts_en:
                        q = grid.poly_to_xy(part)
                        for r in _parts(q):
                            if not r.is_valid or r.is_empty:
                                continue
                            try:
                                r = r.intersection(p)
                            except Exception:
                                continue
                            for rr in _parts(r):
                                if rr.area >= 150.0:
                                    parts_xy.append(rr)
                    if not parts_xy:
                        out.append((k, p))
                        continue
                    sub_u = unary_union(parts_xy)
                    rem = p.difference(sub_u)
                    for part in _parts(rem):
                        if part.area >= 25.0:
                            out.append((k, part))
                    for part in parts_xy:
                        out.append(("veg_slow", part))
                        conv_polys.append(part)
                        conv_ids.add(id(part))
                        stats["carvefaces"] = \
                            stats.get("carvefaces", 0) + 1
                        stats["carve_area"] = \
                            stats.get("carve_area", 0.0) \
                            + float(part.area)
                except Exception:
                    out.append((k, p))
            return out

        areas = _carve(areas)
        canopy = _carve(canopy)
        if stats.get("carvefaces"):
            print(f"  [r107 转换v3] 面内低 M 区 "
                  f"{stats['carvefaces']} 块/"
                  f"{stats['carve_area']:.0f} m² → "
                  f"浅绿＋点屏（M27<0.40 ∧ D27≥0.35）")

        # 转换 v4b（r111 F1 面内分出）：整面门未过的
        # veg_fight 大面（面均被密部稀释），其内部
        # M27<0.30 ∧ D27≥0.35 的连通域 ≥150 m² 者
        # 分出作浅绿＋点屏（机制同 v3 分出；余部保
        # 410）。护栏同 v4（身份/保护/陡岸/崖下域）。
        if os.environ.get("ORIMAP_R111_F1", "1") != "0":

            def _carve4(lst):
                out = []
                for k, p in lst:
                    if k != "veg_fight" \
                            or p is None or p.is_empty \
                            or p.area < 400.0 \
                            or _probe_hit(p) \
                            or id(p) in conv_ids:
                        out.append((k, p))
                        continue
                    try:
                        _fi = (p.intersection(_ident_g).area
                               / p.area) if (
                                _ident_g is not None
                                and not _ident_g.is_empty) \
                            else 0.0
                        _fp = (p.intersection(protect_u).area
                               / p.area) if (
                                protect_u is not None
                                and not protect_u.is_empty) \
                            else 0.0
                        _fb = bool(bank_u is not None
                                   and p.intersects(bank_u))
                        _ff = (p.intersection(_floor_u).area
                               / p.area) if (
                                _floor_u is not None) \
                            else 0.0
                        if _diag112:
                            _c4 = p.centroid
                            _fbe = (p.intersection(
                                belt_u).area / p.area) if (
                                belt_u is not None
                                and not belt_u.is_empty) \
                                else 0.0
                            _fcl = (p.intersection(
                                clu_u).area / p.area) if (
                                clu_u is not None
                                and not clu_u.is_empty) \
                                else 0.0
                            print(f"  [r112v4b] "
                                  f"({_c4.x:+.0f},{_c4.y:+.0f}) "
                                  f"{p.area:.0f} m² ident="
                                  f"{_fi:.2f} belt={_fbe:.2f}"
                                  f" clu={_fcl:.2f} protect="
                                  f"{_fp:.2f}"
                                  f" bank={int(_fb)} floor="
                                  f"{_ff:.2f}")
                        if _fi > 0.10:
                            stats["v4b_g_ident"] = stats.get(
                                "v4b_g_ident", 0) + 1
                            out.append((k, p))
                            continue
                        if _fp > 0.02:
                            stats["v4b_g_protect"] = \
                                stats.get("v4b_g_protect",
                                          0) + 1
                            out.append((k, p))
                            continue
                        if _fb:
                            stats["v4b_g_bank"] = stats.get(
                                "v4b_g_bank", 0) + 1
                            out.append((k, p))
                            continue
                        if _ff >= 0.5:
                            stats["v4b_g_floor"] = stats.get(
                                "v4b_g_floor", 0) + 1
                            out.append((k, p))
                            continue
                        pe = grid.poly_to_en(p)
                        m = rasterize(
                            [(pe, 1)],
                            out_shape=(W_en, W_en),
                            transform=tr_en, fill=0)
                        sub = (m > 0) & (M1 < 0.30) \
                            & (D1 >= 0.35)
                        comp, n = ndimage.label(
                            sub, structure=np.ones(
                                (3, 3)))
                        parts_en = []
                        if n:
                            sizes = ndimage.sum(
                                sub, comp,
                                range(1, n + 1))
                            for i in range(n):
                                if sizes[i] < 150.0:
                                    continue
                                cm = (comp == i + 1) \
                                    .astype(np.int16)
                                for geom, _v in shapes(
                                        cm, mask=cm > 0,
                                        transform=tr_en):
                                    from shapely.geometry \
                                        import shape \
                                        as _sh4
                                    for part in _parts(
                                            _sh4(geom)):
                                        if part.area \
                                                >= 150.0:
                                            parts_en.append(
                                                part)
                        if not parts_en:
                            out.append((k, p))
                            continue
                        parts_xy = []
                        for part in parts_en:
                            q = grid.poly_to_xy(part)
                            for r in _parts(q):
                                if not r.is_valid \
                                        or r.is_empty:
                                    continue
                                try:
                                    r = r.intersection(
                                        p)
                                except Exception:
                                    continue
                                for rr in _parts(r):
                                    if rr.area >= 150.0:
                                        parts_xy.append(
                                            rr)
                        if not parts_xy:
                            out.append((k, p))
                            continue
                        sub_u = unary_union(parts_xy)
                        rem = p.difference(sub_u)
                        for part in _parts(rem):
                            if part.area >= 25.0:
                                out.append((k, part))
                        for part in parts_xy:
                            out.append(
                                ("veg_slow", part))
                            conv_polys.append(part)
                            conv_ids.add(id(part))
                            stats["carve4faces"] = \
                                stats.get(
                                    "carve4faces",
                                    0) + 1
                            stats["carve4_area"] = \
                                stats.get(
                                    "carve4_area",
                                    0.0) \
                                + float(part.area)
                    except Exception:
                        out.append((k, p))
                return out

            areas = _carve4(areas)
            canopy = _carve4(canopy)
            if stats.get("carve4faces"):
                print(f"  [r111 转换v4b] 410 面内低 M "
                      f"区 {stats['carve4faces']} 块/"
                      f"{stats['carve4_area']:.0f} m² "
                      f"→ 浅绿＋点屏（M27<0.30 ∧ "
                      f"D27≥0.35 面内分出，F1）")
            if any(stats.get(_gk) for _gk in (
                    "v4b_g_ident", "v4b_g_protect",
                    "v4b_g_bank", "v4b_g_floor")):
                print(f"  [r112 转换v4b] 护栏拒：身份 "
                      f"{stats.get('v4b_g_ident', 0)}、保护 "
                      f"{stats.get('v4b_g_protect', 0)}、陡岸 "
                      f"{stats.get('v4b_g_bank', 0)}、崖下 "
                      f"{stats.get('v4b_g_floor', 0)}")

    # 等高线避让点集（1 m 加密）
    contour_tree = None
    if contour_pack and contour_pack.get("lines"):
        cpts = []
        for _lv, _coords in contour_pack["lines"]:
            _pts = [tuple(map(float, c)) for c in _coords]
            for (_x1, _y1), (_x2, _y2) in zip(_pts, _pts[1:]):
                _seg = float(np.hypot(_x2 - _x1, _y2 - _y1))
                _nn = max(1, int(_seg // 1.0))
                for _k in range(_nn + 1):
                    cpts.append((_x1 + (_x2 - _x1) * _k / _nn,
                                 _y1 + (_y2 - _y1) * _k / _nn))
        if cpts:
            contour_tree = cKDTree(np.array(cpts))

    # 面手术：场内 408 实填面撤填回落（探针面整面豁免）。
    # r108 追加 A（Lijian 2026-11-21，详细则重申）：原生
    # 406 面豁免手术——406 是林分内部镶嵌的最浅一级
    # （fin 三片茂盛林分都保留成片 406 斑块），点屏场
    # 扩大后手术曾把 SW 林分 406 斑块 15→0 整类吞掉
    # （等级种数 5→4）。保细化：406 实填不撤、其上不
    # 布点（见布点域扣除）；转屏面（conv）不在此列。
    # 布点保护集随后扩到全部原生植被实填（veg_slow/
    # under_slow/under_fight/veg_fight——fin 的点屏只
    # 落开阔地面，实填斑块上无点；NORTH/SW 真斑块
    # 曾因 under 层未保护被点毯吞掉大半）。
    _kept_slow = [p for lst in (areas, canopy)
                  for k, p in lst
                  if k in ("veg_slow", "under_slow",
                           "under_fight", "veg_fight")
                  and p is not None
                  and not p.is_empty
                  and id(p) not in conv_ids]
    kept_slow_u = unary_union(_kept_slow) if _kept_slow \
        else None

    # M 高 408 宿主保护（r111 F3 定版作用域）：西林
    # fin 408 像元 M 中位 0.52——林下连续的实填本
    # 体不容点屏在其上手术/布点（D-V3 误点屏
    # 1,032 m² 的两条通道）。作用域粒度经两渲标
    # 定：掩膜级（r111 首渲）殃及 fin 406/408 块
    # 场覆盖、面均级（r111b）被宿主面稀释打不中
    # ——定版为栅格局部级：veg_walk 面内 M27≥阈
    # 的连通区（≥150 m²）划为保护区，手术命中区
    # 与布点域都扣除之；M 低的 408 区（东坡点屏
    # 区 0.15）照常手术/布点。
    _mhigh_u = None
    if _M1 is not None and os.environ.get(
            "ORIMAP_R111_F3S", "1") != "0":
        try:
            _walk_ps = [p for _lst in (areas, canopy)
                        for _k, p in _lst
                        if _k == "veg_walk"
                        and p is not None
                        and not p.is_empty
                        and id(p) not in conv_ids]
            if _walk_ps:
                _wu = unary_union(_walk_ps)
                _tr3, _W3 = _en_transform(grid)
                _wm = rasterize(
                    [(grid.poly_to_en(_wu), 1)],
                    out_shape=(_W3, _W3),
                    transform=_tr3, fill=0) > 0
                _hm = _wm & (_M1 >= _mthr)
                _comp3, _n3 = ndimage.label(
                    _hm, structure=np.ones((3, 3)))
                _zones = []
                if _n3:
                    _sz3 = ndimage.sum(
                        _hm, _comp3,
                        range(1, _n3 + 1))
                    for _i3 in range(_n3):
                        if _sz3[_i3] < 150.0:
                            continue
                        _cm = (_comp3 == _i3 + 1) \
                            .astype(np.int16)
                        for _geom, _v in shapes(
                                _cm, mask=_cm > 0,
                                transform=_tr3):
                            from shapely.geometry \
                                import shape as _sh3
                            for _part in _parts(
                                    _sh3(_geom)):
                                if _part.area >= 150.0:
                                    _zones.append(
                                        grid.poly_to_xy(
                                            _part))
                if _zones:
                    _mhigh_u = unary_union(_zones)
                    stats["mhigh_zones"] = len(_zones)
                    print(f"  [r111 点屏] M 高 408 局部"
                          f"保护区 {len(_zones)} 处"
                          f"（面内 M27≥{_mthr} 连通区，"
                          f"手术/布点扣除，F3）")
        except Exception:
            _mhigh_u = None

    # r121 点屏域：手术切区登记为布点域（自由场不再布点，见下）。
    surg_polys = []

    def _surgery(lst):
        out = []
        new_bases = []
        for k, p in lst:
            if k != "veg_walk" or p is None \
                    or p.is_empty or _probe_hit(p) \
                    or id(p) in conv_ids:
                out.append((k, p))
                continue
            rem = p
            hit = None
            for fp in field_polys:
                try:
                    inter = rem.intersection(fp)
                except Exception:
                    continue
                if inter is None or inter.is_empty \
                        or inter.area < 25.0:
                    continue
                hit = inter if hit is None else \
                    unary_union([hit, inter])
                try:
                    rem = rem.difference(fp)
                except Exception:
                    pass
            if hit is not None \
                    and _mhigh_u is not None:
                try:
                    _h2 = hit.difference(_mhigh_u)
                    if _h2 is None or _h2.is_empty \
                            or _h2.area < 25.0:
                        out.append((k, p))
                        continue
                    hit = _h2
                    rem = p.difference(hit)
                except Exception:
                    pass
            if hit is None:
                out.append((k, p))
                continue
            stats["converted"] += 1
            stats["conv_area"] += float(hit.area)
            for part in _parts(rem):
                if part.area >= 25.0:
                    out.append((k, part))
            for part in _parts(hit):
                if part.area >= 25.0:
                    new_bases.append(("park", part))
                    surg_polys.append(part)
        return out, new_bases

    areas, bases_a = _surgery(areas)
    canopy, bases_c = _surgery(canopy)
    areas = areas + bases_a + bases_c

    # 布点：4.5 m 错行格，场内缩 1.0 m，避等高线 1.2 m
    # r121（Lijian 2026-11-22 点名点屏胡椒粉）：自由密度场
    # 不再布点——标定（calib_dots.py，r121a 诊断场）证明任何
    # (D,S,TD31) 门都选不出成图点屏（最好变体精度 0.12；
    # 成图点屏内 D 中位 0.90、S 中位 0.294，门上限 D<0.85/
    # S<0.30 反把成图点屏本身挡在外面；r108 注记的「D 中位
    # 0.588/S 0.10」已证伪）。点只落在转换面（F1/v2/v4，
    # conv_polys）与手术切区（veg_walk→黄底，surg_polys）——
    # 按面身份的画法选择，非密度场。场仍计算（手术切的命中
    # 检验用），只不再是布点域。
    # 点色按证据分流（2026-11-25 合规批 V-A4）：ISSprOM
    # 402 的点是图案——白点＝散树、绿点（60%）＝散灌。
    # 转换面（conv：密冠层压干净地面，证据本体是树冠）
    # → 白点 dot402w；手术切区（surg：veg_walk 灌木面
    # 撤实填回黄底，证据本体是灌）→ 绿点 dot402。两路
    # 均为图案布点（规则格网），不逐株定位；逐株显著
    # 单体走 points 层的 417/418，两条通道就此分开。
    dot_polys = []
    for sp in surg_polys:
        r = sp
        try:
            if cut_u is not None:
                r = r.difference(cut_u)
        except Exception:
            continue
        for rr in _parts(r):
            if rr.area >= 100.0:
                dot_polys.append((rr, "dot402"))
    for cp in conv_polys:
        r = cp
        try:
            if cut_u is not None:
                r = r.difference(cut_u)
        except Exception:
            continue
        for rr in _parts(r):
            if rr.area >= 100.0:
                dot_polys.append((rr, "dot402w"))
    new_points = list(points or [])
    for fp, _dk in dot_polys:
        inner = fp.buffer(-1.0)
        if inner is None or inner.is_empty:
            inner = fp
        minx, miny, maxx, maxy = fp.bounds
        row = 0
        y = miny + DOT_SPACING * 0.5
        while y < maxy:
            off = (DOT_SPACING * 0.5) if (row % 2) else 0.0
            x = minx + DOT_SPACING * 0.5 + off
            while x < maxx:
                pt = Point(x, y)
                ok = False
                try:
                    ok = inner.contains(pt)
                except Exception:
                    ok = False
                if ok and contour_tree is not None:
                    d, _ = contour_tree.query([x, y])
                    if d < 1.2:
                        ok = False
                if ok:
                    new_points.append((x, y, _dk))
                    stats["dots"] += 1
                    stats["dots_" + _dk] = \
                        stats.get("dots_" + _dk, 0) + 1
                x += DOT_SPACING
            y += DOT_SPACING
            row += 1
    # 草坪硬锁·按点过滤（r121）：v3/v4b 面内分出未逐块
    # 守卫，此处兜底——锁内的 402 点一律滤除（草坪上
    # 的树只许真实单树点/树群斑块，不许按密度铺点屏）。
    if turf_lock_u is not None \
            and not turf_lock_u.is_empty:
        try:
            from shapely.geometry import Point as _Pt_tl
            _kept_pts = []
            _n_drop = 0
            for _pt in new_points:
                if len(_pt) >= 3 and _pt[2] in ("dot402",
                                                "dot402w") \
                        and turf_lock_u.contains(
                            _Pt_tl(_pt[0], _pt[1])):
                    _n_drop += 1
                    continue
                _kept_pts.append(_pt)
            if _n_drop:
                stats["dots"] -= _n_drop
                print(f"  [r107 点屏] 草坪锁滤除 {_n_drop} 点"
                      f"（锁内不布点）")
            new_points = _kept_pts
        except Exception:
            pass
    print(f"  [r107 点屏] 场片 {stats['fields']} 片/"
          f"{stats['field_area']:.0f} m²（r121 起场仅供手术切"
          f"命中检验，不布点），撤实填转 402 "
          f"{stats['converted']} 面/{stats['conv_area']:.0f} m²，"
          f"布点 {stats['dots']}（仅转换面＋手术切区）")
    return areas, canopy, new_points, stats


# ---------------- 2. 花园镶嵌质地 ----------------

def garden_mosaic(areas, grid, protect_u):
    stats = {"faces": 0, "parts": 0, "area": 0.0}
    if grid is None:
        return areas, stats
    D1, _S1, _mo = _fields(grid)
    tr, W = _en_transform(grid)
    out = []
    for k, p in areas:
        if k != "garden" or p is None or p.is_empty \
                or p.area < 900.0 or _probe_hit(p):
            out.append((k, p))
            continue
        try:
            pe = grid.poly_to_en(p)
            m = rasterize([(pe, 1)], out_shape=(W, W),
                          transform=tr, fill=0)
            sub = (m > 0) & (D1 >= 0.35)
            comp, n = ndimage.label(sub,
                                    structure=np.ones((3, 3)))
            parts_en = []
            if n:
                sizes = ndimage.sum(sub, comp, range(1, n + 1))
                for i in range(n):
                    if sizes[i] < 150.0:
                        continue
                    cm = (comp == i + 1).astype(np.int16)
                    for geom, _v in shapes(cm, mask=cm > 0,
                                           transform=tr):
                        from shapely.geometry import shape as _sh
                        g = _sh(geom)
                        for part in _parts(g):
                            if part.area >= 150.0:
                                parts_en.append(part)
            if not parts_en:
                out.append((k, p))
                continue
            parts_xy = []
            for part in parts_en:
                q = grid.poly_to_xy(part)
                for r in _parts(q):
                    if r.is_valid and not r.is_empty:
                        parts_xy.append(r)
            if not parts_xy:
                out.append((k, p))
                continue
            sub_u = unary_union(parts_xy)
            rem = p.difference(sub_u)
            stats["faces"] += 1
            for part in _parts(rem):
                if part.area >= 25.0:
                    out.append((k, part))
            for part in parts_xy:
                try:
                    part = part.intersection(p)
                except Exception:
                    continue
                for q in _parts(part):
                    if q.area >= 150.0:
                        out.append(("veg_slow", q))
                        stats["parts"] += 1
                        stats["area"] += float(q.area)
        except Exception:
            out.append((k, p))
    if stats["faces"]:
        print(f"  [r107 镶嵌] garden 大面 {stats['faces']} 个，"
              f"分出浅绿种植块 {stats['parts']} 块/"
              f"{stats['area']:.0f} m²")
    return out, stats


# ---------------- 3. 紫格床补画 ----------------

def restore_beds(areas, proj, blockers_u, path_u, protect_u):
    stats = {"audited": 0, "rows": []}
    if proj is None or abs(proj.lat0 - QE_LAT) > 0.001 \
            or abs(proj.lon0 + 123.11240) > 0.001:
        return areas, stats
    # r121：覆盖率只认 flowerbed 面（有格网的床面），不认
    # garden 遮盖——园面盖住床不等于床已在图上（r120 采石场
    # 花园：园面整张盖住床形，审计误判 present，床从未恢复；
    # 恢复时 subbed 环本就把床形从 garden 面切出）。
    grid_faces = [p for k, p in areas
                  if k in ("flowerbed",)
                  and p is not None and not p.is_empty]
    grid_u = unary_union(grid_faces) if grid_faces else None
    # 切割只认床物理上不能在的硬表面（水面/屋顶）＋裁
    # 决保护（r121 修正）：铺装/校园不得切床——采石床
    # 的基底本身就是山顶铺装巨面（重叠 97%），用铺装
    # 切等于拿床自己的基底差分床（v6.56 紫床教训同源；
    # 床 4 亦被铺装切掉 40%）。床内小径不切床（r106）。
    hard_ps = [p for k, p in areas
               if k in ("water", "roof")
               and p is not None and not p.is_empty]
    cuts = []
    if hard_ps:
        cuts.append(unary_union(hard_ps))
    if protect_u is not None and not protect_u.is_empty:
        cuts.append(protect_u)
    cut_u = unary_union(cuts) if cuts else None
    out = list(areas)
    for bed in BEDS:
        poly = Polygon(bed["coords"])
        stats["audited"] += 1
        cov = 0.0
        if grid_u is not None:
            try:
                cov = poly.intersection(grid_u).area / poly.area
            except Exception:
                cov = 0.0
        row = {"centroid": bed["centroid"], "area": bed["area"],
               "fill": bed["fill"], "coverage": round(cov, 2)}
        if cov >= 0.5:
            row["action"] = "present" if cov >= 0.9 else \
                "present-partial"
            stats["rows"].append(row)
            continue
        q = poly
        try:
            if cut_u is not None:
                q = q.difference(cut_u)
        except Exception:
            pass
        # 床下既有植被/地面面减床形，免叠画（探针面豁免）
        subbed = []
        for k, p in out:
            if k in ("park", "open", "forest", "veg_slow",
                     "veg_walk", "veg_fight", "under_slow",
                     "under_fight", "garden") \
                    and p is not None and not p.is_empty \
                    and not _probe_hit(p):
                try:
                    inter = p.intersection(poly)
                except Exception:
                    inter = None
                if inter is not None and not inter.is_empty \
                        and inter.area >= 1.0:
                    try:
                        rem = p.difference(poly)
                    except Exception:
                        subbed.append((k, p))
                        continue
                    for part in _parts(rem):
                        if part.area >= 1.0:
                            subbed.append((k, part))
                    continue
            subbed.append((k, p))
        out = subbed
        fill = bed["fill"]
        added = []
        for part in _parts(q):
            if part.area < 25.0:
                continue
            if fill[0] > 230 and fill[2] > 230:
                added.append(("bed_lav", part))
            else:
                added.append(("park", part))
                added.append(("flowerbed", part))
        out = out + added
        row["action"] = "restored"
        row["added"] = [(k, round(p.area, 1)) for k, p in added]
        stats["rows"].append(row)
    for row in stats["rows"]:
        print(f"  [r107 紫格审计] 床 {row['centroid']} "
              f"{row['area']:.0f} m² 底 {row['fill']}："
              f"既有格网覆盖 {row['coverage']:.0%} → "
              f"{row['action']}")
    return out, stats


# ---------------- 4. 小色斑清理 ----------------

_SPECK_SET = {"forest": 1, "veg_slow": 2, "veg_walk": 3,
              "veg_fight": 4, "under_slow": 5, "under_fight": 6,
              "park": 7, "open": 8}
_SPECK_SURROUND = dict(_SPECK_SET)
_SPECK_SURROUND["garden"] = 9
_CODE2KIND = {v: k for k, v in _SPECK_SURROUND.items()}


def clean_specks(areas, canopy, half_w, half_h, ident_u):
    stats = {"n": 0, "area": 0.0, "items": []}
    ext = 30.0
    x0, y0 = -half_w - ext, -half_h - ext
    W = int(round(2 * half_w + 2 * ext))
    H = int(round(2 * half_h + 2 * ext))
    tr = Affine(1.0, 0.0, x0, 0.0, -1.0, half_h + ext)
    lab = np.zeros((H, W), dtype=np.int16)
    OCC = 99

    def _burn(pairs, occ=False):
        nonlocal lab
        for k, p in pairs:
            if p is None or p.is_empty:
                continue
            try:
                m = rasterize([(p, 1)], out_shape=(H, W),
                              transform=tr, fill=0)
            except Exception:
                continue
            code = OCC if occ else _SPECK_SURROUND.get(k, OCC)
            lab = np.where(m > 0, code, lab)

    _burn([(k, p) for k, p in areas if k == "campus"], occ=True)
    _burn([(k, p) for k, p in areas if k == "forest"])
    _burn(list(canopy))
    rest = [(k, p) for k, p in areas
            if k not in ("forest", "campus")
            and p is not None and not p.is_empty]
    rest.sort(key=lambda kp: -kp[1].area)
    _burn(rest)
    # 纸面（无面覆盖）读作白林 405
    lab = np.where(lab == 0, _SPECK_SET["forest"], lab)

    def _process(lst):
        out = []
        for k, p in lst:
            if k not in _SPECK_SET or p is None or p.is_empty \
                    or p.area >= SPECK_MAX or _probe_hit(p):
                out.append((k, p))
                continue
            try:
                if ident_u is not None and not ident_u.is_empty \
                        and p.intersection(ident_u).area \
                        >= 0.5 * p.area:
                    out.append((k, p))
                    continue
                ring = p.buffer(2.5).difference(p)
                m = rasterize([(ring, 1)], out_shape=(H, W),
                              transform=tr, fill=0)
                vals = lab[m > 0]
                if len(vals) < 5:
                    out.append((k, p))
                    continue
                vals = vals[vals != _SPECK_SET[k]]
                if len(vals) == 0:
                    out.append((k, p))
                    continue
                codes, cnts = np.unique(vals, return_counts=True)
                j = int(np.argmax(cnts))
                dom_code = int(codes[j])
                share = float(cnts[j]) / float(len(vals))
                if share >= 0.90 and dom_code in _CODE2KIND:
                    nk = _CODE2KIND[dom_code]
                    stats["n"] += 1
                    stats["area"] += float(p.area)
                    c = p.centroid
                    stats["items"].append(
                        (round(c.x, 1), round(c.y, 1),
                         round(float(p.area), 1), k, nk))
                    out.append((nk, p))
                    continue
            except Exception:
                pass
            out.append((k, p))
        return out

    areas = _process(areas)
    canopy = _process(canopy)
    if stats["n"]:
        print(f"  [r107 色斑] 并入环绕类 {stats['n']} 处/"
              f"{stats['area']:.0f} m²（门槛 {SPECK_MAX:.0f} m²、"
              f"环绕单一类 ≥90%）")
    return areas, canopy, stats


# ---------------- 总入口 ----------------

def _member_union(belt_st, clu_st):
    """身份本体成员集（r112 ⑯）：两统合工序回传的
    member_u（带组员面／床簇植被·床种成员面）之并。
    任一缺失则用可得者；皆缺失返回 None（调用方回
    退冻结身份域口径）。"""
    ps = []
    for st in (belt_st, clu_st):
        mu = (st or {}).get("member_u")
        if mu is not None and not mu.is_empty:
            ps.append(mu)
    return unary_union(ps) if ps else None


def paved_scattered_trees(areas, points, evidence_xy=None,
                          scale=4000):
    """501.3 铺装地散树（2026-11-25 合规批新增出符路径，
    审计 R-C2）：铺装面（paved/campus）达条文最小尺寸
    （v6.66 item15 NC-6 补最小宽：2.2 mm＋6.25 mm²，
    road_standard.meets_5013，纸面量随 scale 换算；旧
    口径只查 ≥100 m²，窄长条会冒充 501.3 点屏而 .omap
    导出 501、两出口不一致）、面内有真实树位证据（points 层 tree/
    tree_dot）且过三关 → 面改判 paved_trees，绘制端走
    501.3（棕底＋白孔点图案 ø0.6 mm、距 0.75 mm CC＝
    3.0 m，图案点不逐株定位）；逐株 417 符号由 points
    层原位并存（条文允许面上另加单株符号）。无树位证
    据不臆造（守撒点废止令）。探针面豁免。
    证据口径（合规批2 修正）：树位证据取「真实树清单」
    （evidence_xy＝CoV 清单干位），不取选画门后的出符
    points——501.3 图案本就不逐株定位，其证据基础是实
    测树库存，与单株符号的取舍无关；批2 首渲曾因门后
    points 稀疏使本面（589 m²）静默消失，已改。
    三关（2026-11-25 首渲自查后收紧）：① 株数 ≥3 且密
    度上限 <1 株/25 m²（密则已是林地语义、非散树）；
    ② 密度下限 ≥1 株/500 m²（平均间距 ≲22 m——图案
    以 3 m 点距断言「散树质地」，树距过大时图案夸大
    其词；首渲实测：山顶停车系统 3.5 万 m² 仅约 30 株
    沿岛/缘分布亦被整面点毯，属误报）；③ 分布关：25 m
    格网与面相交的格中 ≥30% 有树（树须散布全场，沿边
    一排/一角一簇不算面级散树）。"""
    stats = {"faces": 0, "area": 0.0, "dots": 0}
    trees = [(x, y) for x, y, k in (points or [])
             if k in ("tree", "tree_dot")]
    if evidence_xy:
        _seen = {(round(x, 1), round(y, 1)) for x, y in trees}
        for _e in evidence_xy:
            _ex, _ey = _e[0], _e[1]
            if (round(_ex, 1), round(_ey, 1)) not in _seen:
                trees.append((_ex, _ey))
                _seen.add((round(_ex, 1), round(_ey, 1)))
    # 证据树须站在铺装面上：凡干位被其他面（花园/花坛/
    # 植被/水/建筑等）认领的清单树是床植/林植树，不是
    # 铺装面散树——采石场花园的床植树即此误报源（其地
    # 面巨面为 paved、内含大量床植清单树）。
    if trees and areas:
        try:
            _claim = [p for k, p in areas
                      if k not in ("paved", "campus",
                                   "paved_trees")
                      and p is not None and not p.is_empty]
            if _claim:
                _cu = unary_union(_claim)
                trees = [(x, y) for x, y in trees
                         if not _cu.contains(Point(x, y))]
        except Exception:
            pass
    if not trees:
        return areas, points, stats
    out = []
    new_points = list(points or [])
    import road_standard as _rs_tex
    for k, p in areas:
        if k in ("paved", "campus") and p is not None \
                and not p.is_empty \
                and _rs_tex.meets_5013(p, scale) \
                and not _probe_hit(p):
            try:
                inside = [(x, y) for x, y in trees
                          if p.contains(Point(x, y))]
            except Exception:
                inside = []
            _spread = False
            if len(inside) >= 3:
                _bx0, _by0, _bx1, _by1 = p.bounds
                _cells = set()
                _hit = set()
                _cx = _bx0
                while _cx < _bx1:
                    _cy = _by0
                    while _cy < _by1:
                        _cells.add((int(_cx // 25),
                                    int(_cy // 25)))
                        _cy += 25.0
                    _cx += 25.0
                for _tx, _ty in inside:
                    _hit.add((int(_tx // 25), int(_ty // 25)))
                _spread = bool(_cells) and \
                    len(_hit & _cells) >= 0.30 * len(_cells)
            if len(inside) >= 3 \
                    and len(inside) >= p.area / 500.0 \
                    and len(inside) < p.area / 25.0 \
                    and _spread:
                out.append(("paved_trees", p))
                stats["faces"] += 1
                stats["area"] += float(p.area)
                inner = p.buffer(-1.0)
                if inner is None or inner.is_empty:
                    inner = p
                minx, miny, maxx, maxy = p.bounds
                row = 0
                y = miny + 1.5
                while y < maxy:
                    off = 1.5 if (row % 2) else 0.0
                    x = minx + 1.5 + off
                    while x < maxx:
                        try:
                            if inner.contains(Point(x, y)):
                                new_points.append(
                                    (x, y, "dot501"))
                                stats["dots"] += 1
                        except Exception:
                            pass
                        x += 3.0
                    y += 3.0
                    row += 1
                continue
        out.append((k, p))
    if stats["faces"]:
        print(f"  [r107 501.3] 铺装散树面 {stats['faces']} 面/"
              f"{stats['area']:.0f} m² → 501.3（棕底＋白孔点 "
              f"{stats['dots']} 点，图案不逐株定位）")
    return out, new_points, stats


def apply_all(areas, canopy, points, grid, belt_st, clu_st,
              cov_xy, buildings, path_u, contour_pack, proj,
              style, half_w, half_h, park_body_u=None,
              park_nbr_u=None, golf_u=None, turf_lock_u=None,
              parking_u=None, scale=4000):
    stats = {}
    ident_u = _vx._identity_union(belt_st, clu_st)
    if os.environ.get("ORIMAP_R112_DUMP"):
        try:
            import pickle as _pk112
            with open(os.environ["ORIMAP_R112_DUMP"],
                      "wb") as _fh112:
                _pk112.dump({
                    "belt_domain": (belt_st or {}).get(
                        "domain"),
                    "clu_domain": (clu_st or {}).get(
                        "domain"),
                    "ident_u": ident_u,
                    "areas": [(k, p) for k, p in areas],
                    "canopy": [(k, p) for k, p in canopy]},
                    _fh112)
            print("  [r112] 身份域/面快照已导出 "
                  f"{os.environ['ORIMAP_R112_DUMP']}")
        except Exception as _de112:
            print(f"  [r112] 快照导出失败 {_de112}")
    protect_u = _vx._protect_discs()
    blockers_u = _vx._blockers(areas, buildings)
    if style == "sprint" and os.environ.get("ORIMAP_TEX402", "1") \
            != "0":
        areas, canopy, points, stats["dots"] = dot_screen(
            areas, canopy, points, grid, ident_u, protect_u,
            blockers_u, path_u, contour_pack, cov_xy,
            park_body_u=park_body_u, park_nbr_u=park_nbr_u,
            golf_u=golf_u,
            belt_u=(belt_st or {}).get("domain"),
            clu_u=(clu_st or {}).get("domain"),
            member_u=_member_union(belt_st, clu_st),
            turf_lock_u=turf_lock_u)
    elif style != "sprint":
        print("  [r107 点屏] 森林场地不启用（公园语境质地，"
              "森林帧另议）")
    if style == "sprint" and os.environ.get(
            "ORIMAP_TEX5013", "1") != "0":
        # 501.3 证据须剔除停车场本体地面上的设施树
        # （T-2 口径）：山顶停车系统的清单树（分隔带
        # 等）若全数计入，3.5 万 m² 停车面会误过散树
        # 门、被白点毯覆盖（批1 收紧关的正是此误报）。
        _ev501 = cov_xy
        if parking_u is not None and cov_xy:
            _ev501 = [_xy for _xy in cov_xy
                      if not parking_u.contains(
                          Point(_xy[0], _xy[1]))]
        areas, points, stats["paved_trees"] = \
            paved_scattered_trees(areas, points,
                                  evidence_xy=_ev501,
                                  scale=scale)
    # r108：花园镶嵌默认关（逐块台账＋裁图实证：镶嵌
    # 以 D27≥0.35 把碗缘冠层抹满全碗、生成 4,966 m²
    # 浅绿碗面；成图花园碗内是空地＋床、无浅绿面，
    # r107 的 WEST 桶增量是量测口径错觉）。显式
    # ORIMAP_TEXMOSAIC=1 才启用（A/B 复现用）。
    if os.environ.get("ORIMAP_TEXMOSAIC", "0") == "1":
        areas, stats["mosaic"] = garden_mosaic(
            areas, grid, protect_u)
    if os.environ.get("ORIMAP_BEDRESTORE", "1") != "0":
        areas, stats["beds"] = restore_beds(
            areas, proj, blockers_u, path_u, protect_u)
    if os.environ.get("ORIMAP_SPECK", "1") != "0":
        areas, canopy, stats["specks"] = clean_specks(
            areas, canopy, half_w, half_h, ident_u)
    return areas, canopy, points, stats
